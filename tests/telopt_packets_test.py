"""Standalone telnet packet, MCCP and EOF regressions. Run after zig build with Python 3."""

import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import zlib

CLIENT = Path(os.environ.get("TT_BIN", Path(__file__).resolve().parents[1] / "zig-out/bin/tt++")).resolve()
IAC, DONT, DO, WILL, SB, SE = b"\xff", b"\xfe", b"\xfd", b"\xfb", b"\xfa", b"\xf0"
MCCP2, NEW_ENVIRON, UNKNOWN = b"\x56", b"\x27", b"\xc8"
START_MCCP2 = IAC + SB + MCCP2 + IAC + SE


def exchange(packets, setup="", replies=(), pause=0.2, settle=True):
    """Send paced TCP chunks and return output and replies. Reads may coalesce."""
    with tempfile.TemporaryDirectory() as directory, socket.socket() as listener:
        home = Path(directory)
        listener.settimeout(5)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        script = home / "telopt.tin"
        script.write_text(
            "#event {SESSION DISCONNECTED} {#gts #delay {0.2} {#end}}\n"
            f"#session {{probe}} {{127.0.0.1}} {{{listener.getsockname()[1]}}}\n{setup}\n"
        )
        with subprocess.Popen(
            [CLIENT, "-H", script], cwd=home, env={"HOME": str(home), "TERM": "xterm"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        ) as client:
            try:
                received = b""
                with listener.accept()[0] as peer:
                    peer.settimeout(5)
                    peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    time.sleep(pause)
                    for index, packet in enumerate(packets, 1):
                        peer.sendall(packet)
                        if settle or index < len(packets):
                            time.sleep(pause)
                    while not all(reply in received for reply in replies):
                        chunk = peer.recv(4096)
                        assert chunk, received
                        received += chunk
                output, _ = client.communicate(timeout=10)
                assert client.returncode == 0, (client.returncode, output[-2000:])
                output = output[output.index(b"TRYING TO CONNECT"):]  # Drop the random MUD banner.
                return re.sub(rb"\x1b\[[0-9;?]*[a-zA-Z]", b"", output).replace(b"\r", b""), received
            finally:
                if client.poll() is None:
                    client.kill()
                    client.wait()


def once(output, *lines):
    for line in lines:
        assert output.count(line) == 1, (line, output.count(line), output[-3000:])


def test_telnet_after_skipped_text():
    """Newline, CR, NUL and VT102 skips must not carry a following IAC into the text path."""
    for name, skipped in (("lf", b"\n"), ("lfcr", b"\n\r"), ("nul", b"\0"), ("vt", b"\x1b[5n")):
        output, _ = exchange(
            [b"head" + skipped + IAC + WILL + UNKNOWN + b"tail\n"], replies=[IAC + DONT + UNKNOWN])
        once(output, b"head", b"tail")
        assert IAC not in output and UNKNOWN not in output, (name, output)


def test_packet_boundary():
    """A skip that ends the packet must not run on into bytes left by an earlier, longer packet."""
    output, _ = exchange([b"STALE_LONG_LINE_0123456789\n", b"ab\n", b"cd\0", b"ef\n"])
    once(output, b"STALE_LONG_LINE_0123456789", b"ab\n", b"cd", b"ef\n")
    assert b"LE_LONG" not in output.replace(b"STALE_LONG_LINE_0123456789", b""), output


def test_split_encoded_text():
    """Packet patch must join multibyte text before decoding a MUD line."""
    for charset, raw, text in (
        ("UTF-8", "界😀".encode(), "界😀"),
        ("BIG5TOUTF8", b"\xa4\xa4", "中"),
        ("GBK1TOUTF8", b"\x81\x40", "丂"),
        ("CP949TOUTF8", b"\xb0\xa1", "가"),
    ):
        output, received = exchange(
            [b"encoded:" + raw[:1], raw[1:] + b":end\n"],
            setup=(f"#config {{charset}} {{{charset}}}\n#config {{packet patch}} {{9}}\n"
                   f"#send {{sent:{text}:end}}"),
            replies=[b":end\r\n"],
        )
        once(output, f"encoded:{text}:end".encode())
        once(received, b"sent:" + raw + b":end\r\n")


def test_invalid_encoded_text():
    output, _ = exchange(
        [b"bad:\x81;\x81\nnext:\xa4\xa4\n"],
        setup="#config {charset} {BIG5TOUTF8}",
    )
    once(output, "bad:�;�".encode(), "next:中".encode())


def test_split_telnet_command():
    output, _ = exchange(
        [b"one\n" + IAC, WILL, UNKNOWN + b"two\n"], replies=[IAC + DONT + UNKNOWN])
    once(output, b"one", b"two")
    assert IAC not in output and UNKNOWN not in output, output


def test_new_environ_consumes_every_variable():
    request = IAC + SB + NEW_ENVIRON + b"\x01\x00CLIENT_NAME\x00CLIENT_VERSION\x00MTTS" + IAC + SE
    output, _ = exchange([request + b"after\n"], replies=[b"\x00CLIENT_NAME\x01", b"\x00CLIENT_VERSION\x012.02.62b", b"\x00MTTS\x01"])
    once(output, b"after")
    assert b"MTTS" not in output, output


def test_msdp_oversize_is_reported():
    output, _ = exchange([IAC + SB + b"\x45\x01BIG\x02" + b"m" * 96000 + IAC + SE + b"\nafter\n"])
    once(output, b"MSDP: DATA EXCEEDS 95000 BYTES", b"after")


def test_mccp2_resize():
    """Output beyond the 16 KB inflate buffer needs several doublings from one packet."""
    text = b"".join(b"row %05d %s\n" % (i, b"x" * 40) for i in range(1300)) + b"LAST_ROW\n"
    output, _ = exchange([START_MCCP2 + zlib.compress(text) + b"PLAIN_AGAIN\n"])
    assert b"COMPRESSION ERROR" not in output, output[-2000:]
    rows = [int(row) for row in re.findall(rb"row (\d{5}) x{40}\n", output)]
    assert rows == list(range(1300)), (len(rows), output[-2000:])
    once(output, b"LAST_ROW", b"PLAIN_AGAIN")


def test_mccp2_exact_fill():
    packer = zlib.compressobj()
    text = b"x" * 63 + b"\n"
    first = packer.compress(text * 256) + packer.flush(zlib.Z_SYNC_FLUSH)
    second = packer.compress(b"STILL_COMPRESSED\n") + packer.flush(zlib.Z_SYNC_FLUSH)
    output, _ = exchange([START_MCCP2 + first, second])
    assert b"COMPRESSION ERROR" not in output and output.count(text) == 256, output[-400:]
    once(output, b"STILL_COMPRESSED")


def test_mccp2_split_start():
    packer = zlib.compressobj()
    compressed = packer.compress(b"AFTER_START\n") + packer.flush(zlib.Z_SYNC_FLUSH)
    output, _ = exchange([START_MCCP2[:3], START_MCCP2[3:] + compressed])
    once(output, b"AFTER_START")


def test_mccp2_inline_tail():
    output, _ = exchange([START_MCCP2 + zlib.compress(b"y" * 60 + b"\n") + b"AFTER_END\n"])
    once(output, b"y" * 60, b"AFTER_END")


def test_telnet_command_across_compression_end():
    compressed = zlib.compress(b"before\n" + IAC)
    output, _ = exchange([START_MCCP2 + compressed + WILL + UNKNOWN + b"after\n"],
                         replies=[IAC + DONT + UNKNOWN])
    once(output, b"before", b"after")


def test_mccp2_split_stream():
    packer = zlib.compressobj()
    first = packer.compress(b"alpha\nbeta\n") + packer.flush(zlib.Z_SYNC_FLUSH)
    second = packer.compress(b"gamma\n") + packer.flush(zlib.Z_SYNC_FLUSH)
    output, _ = exchange([START_MCCP2 + first[:7], first[7:], second])
    assert b"COMPRESSION ERROR" not in output, output
    once(output, b"alpha", b"beta", b"gamma")


def test_mccp4_exact_fill_and_tail():
    marker = IAC + SB + b"\x58\x02zstd" + IAC + SE
    row = b"z" * 63 + b"\n"
    # zstd.compress(row * 256), precomputed so the tests work on Python < 3.14.
    frame = bytes.fromhex("28b52ffd60003f8d0000207a7a0a7a03007e7f083c1890b0248005")
    output, _ = exchange([marker[:6], marker[6:] + frame + b"POST_ZSTD\n"])
    assert b"COMPRESSION ERROR" not in output and output.count(row) == 256, output[-400:]
    once(output, b"POST_ZSTD")


def test_eof_does_not_replay():
    output, _ = exchange([b"earlier\n", b"FINAL_LINE\n"])
    once(output, b"earlier", b"FINAL_LINE")


def test_eof_flushes_packet_patch():
    """The unterminated tail held back by packet patch is printed once, before disconnecting."""
    for packets in ([b"full\n", b"PARTIAL_TAIL"], [b"full\nPARTIAL_TAIL"]):
        for settle in (True, False):  # False closes at once, so data and EOF share one update.
            output, _ = exchange(packets, setup="#config {packet patch} {9}", settle=settle)
            once(output, b"full", b"PARTIAL_TAIL", b"'probe' DIED")
            assert output.index(b"PARTIAL_TAIL") < output.index(b"'probe' DIED"), output


if __name__ == "__main__":
    failed = 0
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print(name, "passed")
            except (AssertionError, OSError, subprocess.TimeoutExpired) as error:
                failed += 1
                print(name, "FAILED", repr(error)[:600])
    raise SystemExit(failed != 0)
