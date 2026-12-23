"""Standalone session and TLS regression checks. Run after zig build with Python 3 and openssl."""

import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile

CLIENT = Path(os.environ.get("TT_BIN", Path(__file__).resolve().parents[1] / "zig-out/bin/tt++")).resolve()


def exchange(home, listener, tls=None):
    host, port = listener.getsockname()[:2]
    script = home / "loop.tin"
    command = "ssl" if tls else "session"
    script.write_text(f"#{command} {{probe}} {{{host}}} {{{port}}}\n#send {{LOOPBACK_OK}}\n#end\n")
    with subprocess.Popen(
        [CLIENT, "-H", script], cwd=home, env={"HOME": str(home), "TERM": "xterm"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    ) as client:
        try:
            with listener.accept()[0] as peer:
                peer.settimeout(5)
                with tls.wrap_socket(peer, server_side=True) if tls else peer as stream:
                    received = b""
                    while b"LOOPBACK_OK" not in received:
                        chunk = stream.recv(4096)
                        if not chunk:
                            raise AssertionError(received)
                        received += chunk
            output, _ = client.communicate(timeout=5)
            assert client.returncode == 0 and b"CONNECTED TO" in output, output
            return output
        finally:
            if client.poll() is None:
                client.kill()
                client.wait()


def check(home, host, family):
    with socket.socket(family) as listener:
        listener.settimeout(5)
        listener.bind((host, 0))
        listener.listen()
        exchange(home, listener)
        print(host, "session passed")
        if family != socket.AF_INET:
            return
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-keyout", "key.pem", "-out", "cert.pem",
        ], cwd=home, check=True, stderr=subprocess.PIPE)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(home / "cert.pem", home / "key.pem")
        exchange(home, listener, tls)
        port = listener.getsockname()[1]
        pin, = home.rglob(f"127_0_0_1_{port}.crt")
        legacy = pin.with_name(f"127.0.0.1_{port}.crt")
        pin.rename(legacy)
        output = exchange(home, listener, tls)
        assert legacy.exists() and not pin.exists() and b"FIRST TIME" not in output, output
        print(host, "TLS and legacy certificate lookup passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), "127.0.0.1", socket.AF_INET)
        if socket.has_ipv6:
            check(Path(directory), "::1", socket.AF_INET6)
