"""Output events after Telnet decoding, before and after line processing."""

from case_helpers import DONE, fixture, steps_for_ready


EVENTS = """#event {RECEIVED OUTPUT} {#line log ev {O[%0][%1]}}
#event {RECEIVED LINE} {#line log ev {L[%0][%1]}}
#event {RECEIVED PROMPT} {#line log ev {P[%0][%1][%2][%3]}}
#event {PACKET PATCH} {#line log ev PATCH;#send PATCHED}
#event {PROCESSED LINE} {#line log ev {D[%0][%1][%2]};#send DONE}"""
READY = b"READY\r\n"
PATCH = b"PATCHED\r\n"
ACK = b"DONE\r\n"


def exchange(name, packets, log, *, setup="", events=(), counts=None):
    script = """#event {SESSION DISCONNECTED} {#gts #delay {0.05} {""" + DONE + """}}
#session {probe} {@HOST@} {@PORT@}
#config charset UTF-8
""" + EVENTS + "\n" + setup + "\n#send READY"
    steps = [steps_for_ready("client-to-server", READY)]
    replies = READY
    for data, response in packets:
        steps.append(["send", data.hex()])
        steps.append(steps_for_ready("client-to-server", response))
        replies += response
    steps.append(["eof", None])
    return fixture("output-" + name, script, suite="telnet", driver="tcp", steps=steps,
                   covers=["event:RECEIVED OUTPUT", *("event:" + key for key in events)],
                   exact_files=True, file_bytes={"work/ev": {"hex": log.hex()}}, stderr="", counts=counts or {},
                   **{"client-to-server": {"hex": replies.hex()}})


def fields(raw, plain=None):
    return b"[" + raw + b"][" + (raw if plain is None else plain) + b"]"


def output(raw, plain=None):
    return b"O" + fields(raw, plain) + b"\n"


def line(raw, plain=None, *, prompt=False):
    plain = raw if plain is None else plain
    pair = fields(raw, plain)
    log = b"L" + pair + b"\n"
    if prompt and plain:
        log += b"P" + pair + b"[%d][%d]\n" % (len(raw), len(plain))
    return log + b"D" + pair + b"[%d]\n" % prompt


def output_fixtures():
    for name, data, raw, plain in (
        ("nvt", b"a\x00b\rc\r\n", b"ab\rc", b"abc"),
        ("literal", b"A;{B}$x%1@foo#end\n", b"A;{B}$x%1@foo#end", b"A;{B}$x%1@foo#end"),
        ("color", b"ab\x1b[31mcd\x1b[0m\n", b"ab\x1b[31mcd\x1b[0m", b"abcd"),
    ):
        yield exchange(name, [(data, ACK)], output(raw + b"\n", plain + b"\n") + line(raw, plain),
                       events=["RECEIVED LINE", "PROCESSED LINE"])
    text = "é\n\n猫".encode()
    yield exchange("mixed", [("é\r\n\n猫".encode(), ACK * 3)],
                   output(text) + line("é".encode()) + line(b"") + line("猫".encode(), prompt=True),
                   events=["RECEIVED LINE", "RECEIVED PROMPT", "PROCESSED LINE"])

    for name, raw, plain in (
        ("unicode", "\x1b[31mé猫😀\x1b[0m>".encode(), "é猫😀>".encode()),
        ("combining", "e\u0301>".encode(), "e\u0301>".encode()),
        ("only-color", b"\x1b[31m\x1b[0m", b""),
        ("incomplete", b"\xf0\x9f\x8c", b"\xf0\x9f\x8c"),
    ):
        yield exchange("prompt-" + name, [(raw, ACK)], output(raw, plain) + line(raw, plain, prompt=True),
                       events=["RECEIVED PROMPT"])

    # A callback must acknowledge every pending fragment before the next
    # write. Adjacent TCP writes alone cannot force distinct client reads.
    for name, parts in (
        ("ascii", [b"one", b"two"]),
        ("latin", [b"caf\xc3", b"\xa9"]),
        ("cjk", [b"\xe7", b"\x8c", b"\xab"]),
        ("emoji", [b"\xf0", b"\x9f", b"\x98", b"\x80"]),
        ("interrupted", [b"\xe2\x82", "猫".encode()]),
        ("surrogate", [b"\xed", b"\xa0\x80", b"ok"]),
        ("overlong", [b"\xc0", b"\xaf", b"ok"]),
        ("range", [b"\xf4", b"\x90\x80\x80", b"ok"]),
    ):
        tail = parts[-1] + b"\n"
        packets = [(part, PATCH) for part in parts[:-1]] + [(tail, ACK)]
        log = b"".join(output(part) + b"PATCH\n" for part in parts[:-1])
        yield exchange("patch-" + name, packets, log + output(tail) + line(b"".join(parts)),
                       setup="#config {packet patch} 2", events=["PACKET PATCH", "RECEIVED LINE"])

    # Leading LF completes the saved line before the new output callback.
    yield exchange("patch-newline", [(b"a", PATCH), (b"\nnext\n", ACK * 2)],
                   output(b"a") + b"PATCH\n" + line(b"a") + output(b"\nnext\n", b"next\n") + line(b"next"),
                   setup="#config {packet patch} 2", events=["PACKET PATCH"])
    yield exchange("patch-expire", [(b"wait", PATCH + ACK)],
                   output(b"wait") + b"PATCH\n" + line(b"wait", prompt=True),
                   setup="#config {packet patch} 0.1", events=["PACKET PATCH", "RECEIVED PROMPT"])
    yield exchange("patch-ga", [(b"ready\xff\xf9", ACK)], output(b"ready") + line(b"ready", prompt=True),
                   setup="#config {packet patch} 2", events=["PACKET PATCH", "RECEIVED PROMPT"])

    yield exchange("rewrite", [(b"old\n", ACK)],
                   b"O[old\n][old\n]\nL[old][old]\nfired\nD[new][new][0]\n",
                   setup="#action {old} {#line log ev fired}\n#substitute {old} {new}",
                   events=["RECEIVED LINE", "PROCESSED LINE"], counts={"old": 0, "new": 1})
    stages = ["RECEIVED OUTPUT", "RECEIVED LINE", "RECEIVED PROMPT", "PROCESSED LINE"]
    log = b""
    for stage, event, suffix in zip("OLPD", stages, (b"", b"", b"[7][7]", b"[1]")):
        log += stage.encode() + b"[blocked][blocked]" + suffix + b"\n"
        response = (ACK if stage == "D" else b"") + b"STOP\r\n"
        yield exchange("catch-" + event.lower().replace(" ", "-"), [(b"blocked", response)],
                       log + b"C[blocked][blocked]\n", events=[] if stage == "O" else [event],
                       setup=f"#event {{CATCH {event}}} {{#line log ev {{C[%0][%1]}};#send STOP}}",
                       counts={"blocked": 0})

    yield from terminal_queries()


def terminal_queries():
    # The pinned client checks the VT100 or TELNET flag before dispatching
    # these CATCH handlers. Register an ordinary event to enable each group.
    enable = "#event {VT100 CPR} {#nop}\n#event {IAC WILL ECHO} {#nop}\n"
    tail = output(b"Q\n") + line(b"Q")
    yield exchange("dsr", [(b"\x1b[5nQ\n", b"\x1b[0n" + ACK)], tail, events=["VT100 DSR"])
    for name, data, setup, expected, keys in (
        ("attributes", b"\x1b[c\x1b[1c", "#event {CATCH VT100 DA} {#line log ev {DA[%0]}}",
         b"DA[0]\nDA[1]\n", ["VT100 DA"]),
        ("identify", b"\x1bZ", "#event {CATCH VT100 DECID} {#line log ev DECID}", b"DECID\n", ["VT100 DECID"]),
        ("enquiry", b"\x05", "#event {CATCH VT100 ENQ} {#line log ev {ENQ[%0]}}", b"ENQ[xterm]\n", ["VT100 ENQ"]),
        ("catch-dsr", b"\x1b[5n", "#event {CATCH VT100 DSR} {#line log ev DSR}", b"DSR\n", ["VT100 DSR"]),
        ("cursor", b"\x1b[5;7H\x1b[2;3f", "#event {CATCH VT100 CURSOR H} {#line log ev {H[%0][%1]}}",
         b"H[5][7]\nH[2][3]\n", []),
        ("title", "\x1b]0;café猫\x07".encode(), "#event {CATCH VT100 OSC} {#line log ev {OSC[%0]}}",
         "OSC[0;café猫]\n".encode(), []),
    ):
        yield exchange(name, [(data + b"Q\n", ACK)], expected + tail, setup=enable + setup, events=keys)
