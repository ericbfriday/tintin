#!/usr/bin/env python3
"""Headless regressions shared by the Zig client and the pinned C reference."""

import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLIENT = Path(os.environ.get("TT_BIN", ROOT / "zig-out/bin/tt++")).resolve()
CONTROL = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")


def run(home, name, *args):
    script = ROOT / "tests" / f"{name}_test.tin"
    result = subprocess.run(
        ["timeout", "-k", "2", "10", CLIENT, "-G", "-T", "-H", *args, script],
        cwd=home, env={**os.environ, "HOME": str(home), "TERM": "xterm"},
        stdin=subprocess.DEVNULL, capture_output=True,
    )
    if result.returncode or result.stderr:
        reason = {124: "timeout", 139: "segmentation fault"}.get(result.returncode, "failure")
        raise AssertionError(f"{name}: {reason}, exit {result.returncode}, "
                             f"stdout={result.stdout!r}, stderr={result.stderr!r}")
    return CONTROL.sub(b"", result.stdout).decode().splitlines()


def expect(lines, prefix, expected):
    markers = [line for line in lines if line.startswith(prefix)]
    if markers != expected or any("#SYSTEM ERROR" in line or "#ERROR:" in line for line in lines):
        raise AssertionError(f"expected {expected!r}, got {lines!r}")


def list_expansion(home):
    values = "{1}{3}{2}{1}{3}{2}"
    expect(run(home, "list_expand"), "P7", [
        f"P7: &{values}", "P7 CONTINUED", f"P7a: &{values}", f"P7b: &{values},",
        f"P7c: [&{values}]", f"P7d: &{values}", f"P7e: {values}", f"P7f: *{values}",
    ])


def substitution(home):
    expect(run(home, "substitution"), "T2 ", [
        "T2 INDEX: 1", "T2 BRACE: 3", "T2 BRACEIDX: 1", "T2 STAR: {1}{2}{3}",
        "T2 VAR: hello", "T2 VARBRACE: hello", "T2 MATH: 14", "T2 FORMAT: a=42",
        "T2 ACTION: fired a goblin", "T2 IF: true", "T2 ELSE: ok",
        "T2 LOOP: 1", "T2 LOOP: 2", "T2 LOOP: 3", "T2 DONE",
    ])


def hostname_connect(home):
    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(3)
        port = listener.getsockname()[1]
        lines = run(home, "hostname_connect", "-e", f"#variable {{port}} {{{port}}}")
        if not any("CONNECTED TO" in line and str(port) in line for line in lines):
            raise AssertionError(lines)
        # TCP queues this short exchange until the headless client finishes.
        with listener.accept()[0] as peer:
            peer.settimeout(3)
            with peer.makefile("rb") as stream:
                if stream.readline(1024).rstrip(b"\r\n") != b"HOSTNAME_CONNECT_OK":
                    raise AssertionError("listener did not receive the client's line")


def libc_layout(home):
    (home / "sub").mkdir()
    for name in ("alpha.txt", "sub/alpha.txt"):
        (home / name).write_bytes(b"hello\n")
    (home / "sub/beta.txt").write_bytes(b"abc\n")
    expect(run(home, "libc_layout"), "T4 ", [
        "T4 READBACK: [written by the first run] [y]", "T4 LOGGED LINE",
        "T4 NOT LOGGED", "T4 APPENDED LINE", "T4 SCAN COUNT: 4",
        "T4 SCAN ALPHA: 1 6", "T4 SCAN BETA: 1 4", "T4 SCAN DOT: 0",
        "T4 SCAN FILE: 1 6", "T4 DONE",
    ])
    logged = CONTROL.sub(b"", (home / "plain.log").read_bytes()).splitlines()
    if logged != [b"T4 LOGGED LINE", b"T4 APPENDED LINE"]:
        raise AssertionError(logged)


def release_2_02_62(home):
    expect(run(home, "release_2_02_62"), "T5 ", [
        "T5 TABULATE: {a}{b}{c} 3 {a}{b}{c}", "T5 IGNORED",
        "T5 ACTION FIRED", "T5 WAITING", "T5 TIME SECOND",
    ])


if __name__ == "__main__":
    for suite in (list_expansion, substitution, hostname_connect, libc_layout, release_2_02_62):
        with tempfile.TemporaryDirectory() as work:
            suite(Path(work))
        print(f"PASS {suite.__name__}", flush=True)
