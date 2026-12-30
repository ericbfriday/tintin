"""Shared constructors for replayable parity cases."""

DONE = "#showme {PARITY_DONE};#end"


def fixture(id_, script=None, *, suite="core", driver="headless", **kwargs):
    return {"id": id_, "suite": suite, "driver": driver, "script": script, **kwargs}


def steps_for_ready(stream, token):
    return ["ready", [stream, token.hex()]]


def script_fixture(id_, body, lines, *, suite="scripts", controls="", **kwargs):
    # -H -G -T at 24x80. Include all control bytes and the final newline.
    # No output from the clients is used to build the expected state.
    reset = "\x1b[?1049l\x1b[?7787l\x1b[r\r\x1b[24;1H"
    startup = "\r\x1b[24;1H\x1b[?1000l\x1b[?1002l\x1b[?1006l\x1b[?1016l" + reset
    lines = [*lines, "PARITY_DONE"]
    binary = isinstance(controls, bytes) or any(isinstance(line, bytes) for line in lines)
    output = b"".join(b"\x1b[0m" + (line if isinstance(line, bytes) else line.encode()) + b"\x1b[0m\n"
                      for line in lines)
    control_bytes = controls if isinstance(controls, bytes) else controls.encode()
    raw = startup.encode() + control_bytes + output + reset.encode() + b"\nGoodbye from TinTin++\n\n"
    transcript = {"hex": raw.hex()} if binary else raw.decode()
    return fixture(id_, body + "\n" + DONE, suite=suite, stdout=transcript, stderr="",
                   exact_files=True, **kwargs)
