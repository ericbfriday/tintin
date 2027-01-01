"""Focused functional checks for the maintained client, using disposable loopback fixtures.

Run with Python 3.14, --binary PATH and --artifacts NEW_DIRECTORY.
This suite deliberately accepts one maintained binary and never selects upstream C.
"""
import argparse
import copy
import json
from pathlib import Path
from compression import zstd
import zlib

from cases import (DONE, TESTS, all_cases, fixture, negotiation_cases, script_fixture,
                   steps_for_ready, wire_fixture)
from chat_cases import chat_regressions
from daemon_cases import daemon_fixtures
from display_cases import rain_regressions, terminal_report
from port_cases import port_regressions
from protocol_cases import split_frame
from terminal_cases import terminal_regressions
from run import read_binary, run_case

SEVEN = {
    "log-move-and-reopen", "log-failed-open-recovery", "class-destroy-event",
    "mapper-cleanup", "mapper-malformed", "mccp2-inline-tail", "mccp4-exact-fill",
}


def encoding_regressions():
    # The pinned client cannot provide the oracle for these corrected paths.
    script = (TESTS / "encoding_test.tin").read_text(encoding="utf-8").rstrip()
    if not script.endswith("\n#end"):
        raise ValueError("expected final #end in encoding_test.tin")
    yield script_fixture("encoding-corrected-format", script.removesuffix("\n#end"), [
        "ESCAPES:é|\u0800|\u0fff|€|😀|🙂", "INVALID:�|�|�", "TOKENS:4:é:界:😀",
        "VALUES:é:\u0800:😀:233:128512", "RANGE:�:�:�:�", "REVERSE:e\u0301😀界éA",
    ], suite="encoding")
    for charset in ("BIG5TOUTF8", "CP949TOUTF8", "GBK1TOUTF8"):
        case = wire_fixture(charset, b"\x81!\x81", "�!�", b"??!??")
        case["id"] += "-malformed"
        yield case
    for charset, raw, text in (("BIG5TOUTF8", b"\x81@", "\ueeb8"),
                               ("GBK1TOUTF8", b"\x81@\x80", "丂€")):
        case = wire_fixture(charset, raw, text, raw)
        case["id"] += "-boundary"
        yield case

    # Each malformed byte occupies one token. The following valid character
    # and the final delimiter must survive the read and the log write.
    for name, raw in (("overlong", b"\xc0\xaf"), ("surrogate", b"\xed\xa0\x80"),
                      ("out-of-range", b"\xf4\x90\x80\x80"), ("truncated", b"\xf0\x9f")):
        source = b"#list ch tokenize {" + raw + "界!}\n#line log {tokens.log} {&ch[]:$ch[]}\n".encode()
        tokens = b"".join(b"{" + bytes([byte]) + b"}" for byte in raw)
        expected = str(len(raw) + 2).encode() + b":" + tokens + "{界}{!}\n".encode()
        yield script_fixture("encoding-read-" + name, "#config {charset} {UTF-8}\n#read {raw.tin}", [],
                             suite="encoding", files={"raw.tin": {"hex": source.hex()}},
                             file_bytes={"work/tokens.log": {"hex": expected.hex()}})


def escaped_frames():
    # The pinned client mistakes the second byte of IAC IAC followed by
    # data 0xf0 for a terminator. Verify the decoded value AND both text
    # boundaries independently for every possible two-read partition.
    # A final literal IAC also puts IAC IAC directly before IAC SE.
    value = b"x\xff\xf0y\xff"
    for name, option, prefix, suffix, args, expected in (
        ("MSSP", 70, b"\x01NAME\x02", b"", "[%0][%1]", b"[NAME][%s]"),
        ("MSDP", 69, b"\x01VAR\x02", b"", "[%0][%1][%2]", b"[VAR][%s][%s]"),
        ("GMCP", 201, b'M {"a":"', b'"}', "[%0][%1][%2]", b'[M][{a}{%s}][M {"a":"%s"}]'),
        ("ZMP cmd", 93, b"cmd\0", b"\0", "[%0]", b"[%s]"),
        ("100", 100, b"", b"", "[%0]", b"[%s]"),
        ("NEW-ENVIRON", 39, b"\x00\x00NAME\x01", b"", "[%0][%1][%2][%3]",
         b"[IS][VAR][NAME][]\n[IS][VAL][NAME][%s]"),
        ("CHARSET", 42, b"\x02", b"", "[%0][%1]", b"[ACCEPTED][%s]"),
    ):
        setup = f"#event {{IAC SB {name}}} {{#line log ev {{{args}}}}}"
        data = prefix + value.replace(b"\xff", b"\xff\xff") + suffix
        yield split_frame("escaped-" + name.split()[0].lower(), option, data, [b""],
                          setup=setup, log=expected.replace(b"%s", value) + b"\n")


def regressions():
    # The C client sends SIGTSTP to a descriptor mistaken for a PID.
    # Even when they coincide, takeover must not signal the daemon.
    takeover = next(case for case in daemon_fixtures() if case["mode"] == "takeover")
    yield dict(takeover, id="daemon-takeover-fd3", mode="takeover-fd3")
    yield from escaped_frames()
    yield from encoding_regressions()
    yield from port_regressions()
    yield from chat_regressions()
    yield from terminal_regressions()
    yield from rain_regressions()
    # An unavailable dimension must not replace a valid cell size. Follow it
    # with a valid change to check that subsequent reports still take effect.
    yield terminal_report("invalid-cell-size",
                          b"\x1b[6;16;8t\x1b[6;0;4t\x1b[3;80;32t\x1b[6;32;0t\x1b[3;80;32t"
                          b"\x1b[6;8;4t\x1b[3;80;32t", [("SCREEN LOCATION", 4)],
                          "SCREEN LOCATION[2][10][32][80]\n" * 2 + "SCREEN LOCATION[4][20][32][80]\n")
    yield from negotiation_cases(high_bits=True)
    originals = {case["id"]: case for case in all_cases() if case["id"] in SEVEN}
    yield from originals.values()
    for command in ("log", "logverbatim"):
        for deferred in (False, True):
            for operation in ("move", "failed-open"):
                def line(path, text):
                    if deferred:
                        return f"#line {command} {{{path}}}\n#showme {{{text}}}\n"
                    return f"#line {command} {{{path}}} {{{text}}}\n"
                script = line("first.log", "first")
                if operation == "move":
                    script += "#log move {first.log} {moved.log}\n"
                    expected = {"work/moved.log": "first\n", "work/first.log": "second\n"}
                else:
                    script += line("missing/bad.log", "bad")
                    expected = {"work/first.log": "first\nsecond\n"}
                script += line("first.log", "second")
                yield fixture(f"log-{command}-{deferred}-{operation}".lower(),
                              script + DONE, file_bytes=expected)
    yield fixture("class-close-fallback", """#event {CLASS DESTROYED} {#showme {DESTROYED[%0]}}
#event {CLASS ACTIVATED} {#showme {ACTIVE[%0]}}
#class keep open
#class probe open
#class probe close
#class probe open
#class probe kill
#class probe kill
#alias owned {#showme OWNED}
#class keep kill
owned
""" + DONE, counts={"DESTROYED[probe]": 1, "DESTROYED[keep]": 1,
                   "ACTIVE[keep]": 3, "OWNED": 0})
    case = copy.deepcopy(originals["mapper-cleanup"])
    case["id"] = "mapper-room-membership"
    case["map_rooms"] = {"work/before.map": [1, 2, 3, 4], "work/after.map": [1, 4]}
    yield case
    bad = originals["mapper-malformed"]["files"]["bad.map"]
    room = "R {1}{0}{}{}{ }{}{}{}{}{}{1.000}{}\n"
    yield fixture("mapper-rejected-room-state",
                  "#map read bad.map\n#map write checked.map\n" + DONE,
                  files={"bad.map": bad.replace("C 100\n\n", "C 100\n\n" + room)},
                  present=["work/checked.map"], map_exits={"work/checked.map": []},
                  map_rooms={"work/checked.map": [1]},
                  expect=["MAP CREATE_ROOM 500: INVALID VNUM", "MAP CREATE_EXIT 0: INVALID VNUM"])
    for protocol, source in (("mccp2", "mccp2-inline-tail"), ("mccp4", "mccp4-exact-fill")):
        for size in (16383, 16384, 16385):
            for tail in ("inline", "empty", "separate"):
                case = copy.deepcopy(originals[source])
                case["id"] = f"{protocol}-boundary-{size}-{tail}"
                row = b"x" * 63 + b"\n"
                last = b"z" * (size - 255 * len(row) - 1)
                payload = row * 255 + last + b"\n"
                encoded = zlib.compress(payload) if protocol == "mccp2" else zstd.compress(payload)
                marker = bytes.fromhex("fffa56fff0" if protocol == "mccp2" else "fffa58027a737464fff0")
                case["script"] = case["script"].replace("#send {CLIENT_READY}",
                    "#action {^" + last.decode() + "$} {#send {DECODED_ACK}}\n#send {CLIENT_READY}")
                case["steps"] = case["steps"][:3] + [["send", (marker + encoded +
                    (b"PLAIN_TAIL\n" if tail == "inline" else b"")).hex()]]
                if tail == "separate":
                    case["steps"] += [steps_for_ready("client-to-server", b"DECODED_ACK"),
                                      ["send", b"PLAIN_TAIL\n".hex()]]
                case["steps"] += [["eof", None]]
                case["expect"] = [last.decode()] + (["PLAIN_TAIL"] if tail != "empty" else [])
                case["once"] = [last.decode()] + (["PLAIN_TAIL"] if tail != "empty" else [])
                case["counts"] = {"x" * 63: 255, "COMPRESSION ERROR": 0,
                                  **({"PLAIN_TAIL": 0} if tail == "empty" else {})}
                yield case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--artifacts", type=Path, required=True)
    args = parser.parse_args()
    binary = read_binary(args.binary)
    args.artifacts.mkdir(parents=True, exist_ok=False)
    (args.artifacts / "binary.json").write_text(json.dumps(binary.provenance, indent=2))
    summary = {}
    for case in regressions():
        result = run_case(case, {"reference": binary, "candidate": binary}, 2,
                          args.artifacts / case["id"], allow_reviewed=False)
        (args.artifacts / case["id"] / "result.json").write_text(json.dumps(result, indent=2))
        summary[case["id"]] = result["status"]
        print(result["status"], case["id"], flush=True)
    (args.artifacts / "summary.json").write_text(json.dumps(summary, indent=2))
    return int(any(status != "pass" for status in summary.values()))


if __name__ == "__main__":
    raise SystemExit(main())
