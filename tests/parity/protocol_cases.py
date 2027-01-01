"""Telnet options, event dispatch and fragmented subnegotiations."""

from case_helpers import DONE, fixture, steps_for_ready


def telnet_fixture(name, payload, replies, options, *, setup="", events=(), compression=None, **kwargs):
    script = (
        "#event {SESSION DISCONNECTED} {#gts #delay {0.05} {" + DONE + "}}\n"
        "#session {probe} {@HOST@} {@PORT@}\n"
        "#config {charset} {UTF-8}\n"
        "#action {^END_INPUT$} {#send {END_ACK}}\n"
        + setup + "\n#send {READY}\n"
    )
    # Require the text after the last IAC to reach an action before closing.
    steps = [steps_for_ready("client-to-server", b"READY\r\n"),
             ["send", (payload + b"END_INPUT\r\n").hex()],
             steps_for_ready("client-to-server", b"END_ACK\r\n"), ["eof", None]]
    output = [*events, "END_INPUT"]
    return fixture("telnet-" + name, script, suite="telnet", driver="tcp", steps=steps,
                   telnet_options=list(options), compression=compression, expect=output, once=output,
                   stderr="", exact_files=True, **kwargs,
                   **{"client-to-server": {"hex": (b"READY\r\n" + replies + b"END_ACK\r\n").hex()}})


def subnegotiation(option, data):
    return bytes([255, 250, option]) + data + b"\xff\xf0"


def option_events():
    # These bit positions would trigger a signed 1 << 31 in C. Intercept
    # before the bitmap access. Full negotiation runs separately on Zig.
    options = range(31, 256, 32)
    for verb, code in (("WILL", 251), ("DO", 253)):
        for observe in (False, True):
            setup, log = [], []
            payload = bytearray()
            for option in options:
                label = "NAWS" if option == 31 else str(option)
                event = f"IAC {verb} {label}"
                callbacks = []
                if observe:
                    setup.append(f"#event {{{event}}} {{#line log ev {{{event}}}}}")
                    callbacks.append(event)
                # The special NAWS handler dispatches both callbacks. For a
                # generic offer an ordinary event short-circuits the catch.
                setup.append(f"#event {{CATCH {event}}} {{#line log ev {{CATCH {event}}}}}")
                if not observe or (option == 31 and verb == "DO"):
                    callbacks.append("CATCH " + event)
                log.extend(callbacks * 2)
                payload.extend([255, code, option] * 2)
            covers = ["event:CATCH "] if not observe else ["event:IAC "]
            if verb == "DO":
                covers.append("iac_client:client_recv_do_naws")
            kind = "observe" if observe else "catch"
            yield telnet_fixture(f"{kind}-{verb.lower()}", payload, b"", options, setup="\n".join(setup),
                                 covers=covers, file_bytes={"work/ev": "\n".join(log) + "\n"})

    # Both directions share the option bit. Reset it in the opposite
    # direction and verify that the next offer is answered again.
    for name, verbs, answers in (("will", [251, 253, 254, 251], [253, 253]),
                                 ("do", [253, 251, 252, 253], [251, 251])):
        for option in (42, 100):
            payload = b"".join(bytes([255, v, option]) for v in verbs)
            replies = b"".join(bytes([255, v if option == 42 else v + 1, option]) for v in answers)
            yield telnet_fixture(f"mixed-{name}-{option}", payload, replies, [option])


def charset_events():
    # The first supported offer wins. Events retain the original spelling,
    # including empty fields, while ACCEPTED carries the uppercase alias.
    setup = """#event {IAC SB CHARSET} {#line log ev {[%0][%1]}}
#event {IAC SB CHARSET IAC SE} {#line log ev end}"""
    for charset, aliases in (
        ("UTF-8", "UTF-8"), ("ASCII", ""),
        ("BIG5", "BIG5 BIG-5"), ("BIG-5", "BIG-5 BIG5"), ("BIG5TOUTF8", "BIG5 BIG-5"),
        ("CP437TOUTF8", "CP437 FANSI"), ("FANSITOUTF8", "FANSI CP437"),
        ("CP1251TOUTF8", "CP1251"), ("KOI8TOUTF8", "KOI8-R"),
        ("CP949", "CP949 EUC-KR"), ("EUC-KR", "EUC-KR CP949"),
        ("CP949TOUTF8", "CP949 EUC-KR"), ("EUCKRTOUTF8", "EUC-KR CP949"),
        ("GBK-1", "GBK GB2312 GB18030"), ("GB18030", "GB18030 GBK"),
        ("GBK1TOUTF8", "GB2312 GBK GB18030"),
        ("ISO1TOUTF8", "LATIN-1 ISO-8859-1"), ("ISO2TOUTF8", "ISO-8859-2 LATIN-2"),
    ):
        names = aliases.split()
        offers = ["UNSUPPORTED", "", *(a.lower() for a in names), "ASCII"]
        requests = [(";", ["unknown", ""]), ("|", offers)]
        requests.extend((",", [alias]) for alias in names[1:])
        payload = replies = b""
        log = ""
        for separator, words in requests:
            payload += subnegotiation(42, b"\x01" + (separator + separator.join(words)).encode())
            match = next((word.upper() for word in words if word.upper() in names), None)
            replies += subnegotiation(42, b"\x02" + match.encode() if match else b"\x03")
            log += "".join(f"[REQUEST][{word}]\n" for word in words) + "end\n"
        yield telnet_fixture("offers-" + charset.lower(), payload, replies, [42],
                             setup="#config charset " + charset + "\n" + setup,
                             covers=["charset:" + charset, "event:IAC ", "iac_client:client_recv_sb_charset"],
                             file_bytes={"work/ev": log})
    yield telnet_fixture("charset-responses", subnegotiation(42, b"\x02UTF-8") + subnegotiation(42, b"\x03"),
                         b"", [42], setup=setup, file_bytes={"work/ev": "[ACCEPTED][UTF-8]\nend\n[REJECTED][]\nend\n"})


def mtts_responses(value):
    return [subnegotiation(24, b"\x00" + text) for text in (b"TINTIN++", b"xterm", f"MTTS {value}".encode())]


def split_frame(name, option, data, responses, *, setup="", log=None):
    # An action on the preceding line acknowledges each prefix, forcing
    # distinct reads even if TCP would otherwise coalesce the writes.
    frame = subnegotiation(option, data)
    steps = []
    replies = bytearray()
    for cut in range(1, len(frame)):
        for packet, ack in ((b"part\r\n" + frame[:cut], b"PART\r\n"), (frame[cut:] + b"ok\r\n", b"OK\r\n")):
            steps.extend([["send", packet.hex()], steps_for_ready("client-to-server", ack)])
        replies += b"PART\r\n" + responses[min(cut, len(responses)) - 1] + b"OK\r\n"
    script = "#action {^part$} {#send PART}\n#action {^ok$} {#send OK}\n" + setup
    script += "\n#event {RECEIVED LINE} {#line log ev {line[%0]}}"
    cycle = b"line[part]\n" + (log or b"") + b"line[ok]\n"
    files = {"work/ev": {"hex": (cycle * (len(frame) - 1) + b"line[END_INPUT]\n").hex()}}
    case = telnet_fixture("split-" + name, b"", replies, [option], setup=script, file_bytes=files,
                          counts={"#ERROR": 0, "#SYNTAX": 0})
    case["steps"][1:1] = steps
    return case


def protocol_fixtures():
    yield from option_events()
    yield from charset_events()
    send = subnegotiation(24, b"\x01")
    # TTYPE cycles into MTTS and remains there even after DONT / DO.
    for name, setup, flags in (
        ("true", "", 2831), ("off", "#config color off", 2566),
        ("reader", "#config {color mode} ansi\n#config {screen reader} on", 2631),
        ("legacy", "#config charset CP1251TOUTF8", 2827),
    ):
        first, second, mtts = mtts_responses(flags)
        yield telnet_fixture("mtts-" + name, b"\xff\xfd\x18" + send * 4 + b"\xff\xfe\x18\xff\xfd\x18" + send,
                             b"\xff\xfb\x18" + first + second + mtts * 2 + b"\xff\xfb\x18" + mtts, [24],
                             setup=setup, covers=["iac_client:client_recv_sb_ttype", "iac_client:client_recv_dont_ttype"])
    yield split_frame("ttype", 24, b"\x01", mtts_responses(2831))
    yield split_frame("tspeed", 32, b"\x01", [subnegotiation(32, b"\x0038400,38400")])
    yield split_frame("charset", 42, b"\x01;utf-8", [subnegotiation(42, b"\x02UTF-8")],
                      setup="#event {IAC SB CHARSET} {#line log ev {[%0][%1]}}", log=b"[REQUEST][utf-8]\n")
    yield split_frame("gmcp", 201, 'M {"a":"猫"}'.encode(), [b""],
                      setup="#event {IAC SB GMCP} {#line log ev {[%0][%1]}}", log="[M][{a}{猫}]\n".encode())
