"""Keyboard, completion and terminal lifecycle checks against real PTYs."""

from case_helpers import DONE, fixture, steps_for_ready


def ready(text):
    return steps_for_ready("terminal", text.encode() + b"\x1b[0m\r\n")


def keys(data):
    return ["type", (data.encode() if isinstance(data, str) else data).hex()]


def terminal(name, setup, steps, covers, files=None, **kwargs):
    return fixture("terminal-" + name, setup + "\n#showme PTY_READY", suite="terminal", driver="pty",
                   steps=[ready("PTY_READY"), *steps], covers=covers, file_bytes=files or {},
                   exact_files=True, counts={"#ERROR": 0, "#SYNTAX": 0, "error: cursor_check_line": 0,
                                             "debug: cursor_redraw_line": 0}, **kwargs)


def submitted(name, typed, expected, *operations, setup="", charset="UTF-8", files=None,
              before=(), covers=(), **kwargs):
    # Catch the line before command parsing. Keep the log byte-exact even
    # when the input cannot be decoded, or when keystroke echo is disabled.
    script = f"""#config charset {charset}
#event {{CATCH RECEIVED INPUT}} {{#line log out {{[%0]}};#showme {{GOT[%0]}};{DONE}}}
{setup}"""
    line = ({"hex": (b"[" + expected + b"]\n").hex()} if isinstance(expected, bytes)
            else "[" + expected + "]\n")
    return terminal(name, script, [*before, keys(typed)],
                    ["cursor:" + op for op in operations] + list(covers),
                    {"work/out": line, **(files or {})}, **kwargs)


def completions():
    for name, typed, result in (
        ("first", "q\t", "quantum"), ("next", "q\t\t", "quartz"),
        ("reverse", "q\x1b[Z", "quokka"), ("restore", "q\t\x1b[Z", "q"),
        ("exhaust", "q\t\t\t\t", "q"), ("miss", "xyz\t", "xyz"),
        ("scrollback", "say quo\x1b[Z", "say quokka"),
    ):
        operations = []
        if "\t" in typed:
            operations.append("TAB L S FORWARD")
        if "\x1b[Z" in typed:
            operations.append("TAB L S BACKWARD")
        yield submitted("tab-" + name, typed + "\r", result, *operations,
                        setup="#tab quantum\n#tab quartz\n#showme {skip [quokka!]}")

    # All three sources share the same prefix. Searching a specific source
    # must skip unrelated words and honor the requested direction.
    for mode, prefix, answer in (
        ("list forward", "z", "zebra"), ("list backward", "z", "zulu"),
        ("list caseless forward", "Z", "zebra"),
        ("scrollback forward", "z", "zoom"), ("scrollback backward", "z", "zop"),
        ("input forward", "z", "zenith"), ("input backward", "z", "zither"),
    ):
        yield submitted("tab-" + mode.replace(" ", "-"), "say " + prefix + "~\r",
                        "say " + answer, "TAB", setup="""#tab zebra
#tab zulu
#showme {unrelated [zoom] zebra. zop}
#history insert seed
#history insert {walk zenith zither}
#macro {~} {#cursor tab """ + mode + "}",
                        files={"home/.tintin/history.txt": "seed\nwalk zenith zither\n"})


def terminal_fixtures():
    yield from completions()
    for name, typed, expected in (
        ("latest", "\x12ca", "cat 猫"), ("earlier", "\x12ca\x10", "call me"),
        ("miss", "keep\x12zz\x12", "keep"), ("edit", "\x12ca\x12X", "cat 猫X"),
    ):
        yield submitted("search-" + name, typed + "\r", expected, "HISTORY SEARCH",
                        setup="#history insert {call me}\n#history insert {cat 猫}",
                        files={"home/.tintin/history.txt": "call me\ncat 猫\n"}, expect=["(search)"])

    for name, command, expected, operation in (
        ("preserve", "macro preserve", "OK!", "MACRO"),
        ("reset", "macro preserve;#cursor macro reset", "b!", "MACRO"),
        ("legacy-preserve", "{preserve macro} preserve", "OK!", "PRESERVE MACRO"),
        ("legacy-reset", "macro preserve;#cursor {reset macro} reset", "b!", "RESET MACRO"),
    ):
        yield submitted("macro-" + name, "ab!\r", expected, operation,
                        setup="#macro {a} {#cursor " + command + "}\n#macro {ab} {#cursor set {OK}}")

    text = "a猫😀".encode()
    back = b"\x1b[2D"
    yield submitted("wide-position", "!\r", "a猫!😀", "BACKWARD",
                    before=[keys(text), steps_for_ready("terminal", text), ["screen", ["typed", text.hex()]],
                            keys("\x02"), steps_for_ready("terminal", back), ["screen", ["moved", back.hex()]]],
                    raw_pty=["typed", "moved"], screen_cursor={"typed": [23, 5], "moved": [23, 3]},
                    screen_cells={"moved": [[23, 0, "a"], [23, 1, "猫"], [23, 3, "😀"]]})
    yield submitted("no-echo", "a猫X\r", "a猫X", "ECHO", setup="#cursor echo off", once=["a猫X"])
    yield submitted("overwrite", "a猫X\x01\x06é\r", "aéX", "FLAG", setup="#cursor flag INSERT ON")
    yield submitted("insert", "a猫X\x01\x06é\r", "aé猫X", "FLAG", setup="#cursor flag INSERT OFF")
    yield submitted("ctrl-delete-wide", "a猫X\x01\x06\x04\r", "aX", "CTRL DELETE")
    yield submitted("ctrl-delete-combining", "a\u0301b\x01\x04!\r", "!b", "CTRL DELETE")
    yield submitted("backspace-combining", "e\u0301\x7f!\r", "!", "BACKSPACE")
    yield submitted("backspace-wide", "a猫😀\x02\x7fX\r", "aX😀", "BACKSPACE", "BACKWARD")
    yield terminal("ctrl-delete-empty", "#showme PARITY_DONE", [keys("\x04")],
                   ["cursor:CTRL DELETE"], expect=["PTY_READY", "Goodbye from TinTin++"])
    for charset, raw in (("BIG5", b"\xa4\x40"), ("CP949", b"\xb0\xa1"), ("GBK-1", b"\xbc\xf2")):
        yield submitted("insert-" + charset.lower(), b"a" + raw + b"\x02!\r", b"a!" + raw,
                        "BACKWARD", charset=charset, covers=["config:CHARSET"])

    yield submitted("enter", "abc~", "abc", "ENTER", setup="#macro {~} {#cursor enter}")
    yield submitted("soft-enter", "abcd\x1b[13;2u", "abcd", "SOFT ENTER")
    yield submitted("escape-enter", r"a\n#b\tc{q\n#d}" + "\x1b[13;5u", "a;#b\tc{q#d}", "ESCAPE ENTER")
    yield terminal("edit-split", """#config charset UTF-8
#edit create {draft} {first} {second}
#event {EDIT FINISHED} {#line log edit {[%0][%1][%2][%3]};""" + DONE + "}",
                   [keys("a猫X\x02\x1b[13;2uB\r")], ["event:EDIT FINISHED", "cursor:SOFT ENTER"],
                   {"work/edit": "[draft][3][17][a猫\nBXfirst\nsecond\n]\n"})
    yield terminal("convert-meta", """#event {RECEIVED INPUT CHARACTER} {
#line log chars {[%1][%2][%3]};#if {%1==97} {""" + DONE + "}}",
                   [keys("\x16\x01")], ["cursor:CONVERT META", "event:RECEIVED INPUT CHARACTER"],
                   {"work/chars": "[92][1][1]\n[99][1][1]\n[97][1][1]\n"})

    yield fixture("terminal-info", "#cursor set {a界é😀}\n#cursor backward\n#cursor info\n" + DONE,
                  suite="terminal", covers=["cursor:INFO"], exact_files=True,
                  expect=[f"{'input->' + field + ':':32}{value:10d}" for field, value in
                          (("raw_len", 10), ("str_len", 6), ("raw_pos", 6), ("str_pos", 4))])
    yield fixture("terminal-page", """#loop 1 40 i {#showme {row$i}}
#alias snap {#buffer info save state;#line log ev {[$state[LINE]][$state[USED]]}}
#cursor page home;snap
#cursor page down;snap
#cursor page up;snap
#cursor page end;snap
""" + DONE, suite="terminal", covers=["cursor:PAGE"], exact_files=True,
                  file_bytes={"work/ev": "[23][41]\n[-1][41]\n[17][41]\n[-1][41]\n"})
    yield from lifecycle()


def lifecycle():
    yield submitted("suspend", "c\r", "abc", "SUSPEND", before=[
        keys("ab\x1a"), ["resume", None], ready("#RETURNING BACK TO TINTIN++.")])
    yield submitted("child-lock", "cat\x1a!\r", "cat!", "SUSPEND", setup="#config {child lock} on",
                    covers=["config:CHILD LOCK"])
    yield submitted("sigusr", "ok\r", "ok", setup="#event {SIGUSR} {#line log ev {sig[%0]};#showme {SIGNAL_%0}}",
                    before=[["sigusr", 1], ready("SIGNAL_1"), ["sigusr", 2], ready("SIGNAL_2")],
                    files={"work/ev": "sig[1]\nsig[2]\n"}, covers=["event:SIGUSR"])
    events = ("RESIZE", "ROTATE PORTRAIT", "ROTATE LANDSCAPE")
    setup = "\n".join(f"#event {{SCREEN {event}}} {{#line log ev {{{event}[%0][%1][%2][%3]}};"
                      f"#showme {{DIR_{event}}}}}" for event in events)
    yield submitted("rotate", "ok\r", "ok", setup=setup, covers=["event:SCREEN " + e for e in events],
                    before=[["resize", [36, 48]], ready("DIR_ROTATE PORTRAIT"),
                            ["resize", [24, 80]], ready("DIR_ROTATE LANDSCAPE")],
                    files={"work/ev": "RESIZE[36][48][0][0]\nROTATE PORTRAIT[36][48][0][0]\n"
                                      "RESIZE[24][80][0][0]\nROTATE LANDSCAPE[24][80][0][0]\n"})
    yield fixture("terminal-updates", """#event {BUFFER UPDATE} {#line log ev buffer}
#line oneshot {#event {DISPLAY UPDATE} {#line log ev display}}
#event {SCROLLBAR UPDATE} {#line log ev {scroll[%0][%1]};#delay 0.05 {""" + DONE + """}}
#screen scrollbar on
#showme {x}""", suite="terminal", exact_files=True,
                  covers=["event:BUFFER UPDATE", "event:DISPLAY UPDATE", "event:SCROLLBAR UPDATE"],
                  file_bytes={"work/ev": "buffer\ndisplay\nscroll[1][2]\n"})


def terminal_regressions():
    # The pinned client can wait indefinitely for a continuation. Verify
    # both character callbacks and the submitted line on maintained builds.
    for name, raw in (("stray", b"\x80"), ("overlong", b"\xc0\xaf"), ("surrogate", b"\xed\xa0\x80"),
                      ("range", b"\xf4\x90\x80\x80"), ("incomplete", b"\xf0\x9f")):
        line = raw + "猫!".encode()
        events = b"".join(bytes([value]) + f":{value}:1:1\n".encode() for value in raw)
        events += "猫:29483:3:2\n!:33:1:1\n".encode()
        yield submitted("malformed-" + name, line + b"\r", line,
                        setup="#event {RECEIVED INPUT CHARACTER} {#line log chars {%0:%1:%2:%3}}",
                        files={"work/chars": {"hex": events.hex()}})

    # Interrupt each possible prefix length at the limits of the UTF-8
    # ranges. Reuse one line so a stale prefix affects the next character.
    prefixes = []
    for scalar in (0x80, 0x7ff, 0x800, 0xd7ff, 0xe000, 0xffff, 0x10000, 0x10ffff):
        encoded = chr(scalar).encode()
        prefixes.extend(encoded[:i] for i in range(1, len(encoded)))
    interrupted = b"".join(prefix + b"\x15" for prefix in prefixes)
    events = "".join(f"{value}:1:1\n" for prefix in prefixes for value in prefix)
    yield submitted("prefix-boundaries", interrupted + "猫!\r".encode(), "猫!",
                    setup="#event {RECEIVED INPUT CHARACTER} {#line log chars {%1:%2:%3}}",
                    files={"work/chars": events + "29483:3:2\n33:1:1\n"})

    for name, charset, prefix, suffix, expected in (
        ("submit", "UTF-8", b"\xf0\x9f\x98", b"", b"a\xf0\x9f\x98"),
        ("erase", "UTF-8", b"\xe2\x82", b"\x7fX", b"a\xe2X"),
        ("left", "UTF-8", b"\xe2\x82", b"\x1b[DX", b"a\xe2X\x82"),
        ("clear", "UTF-8", b"\xf0\x9f", b"\x15X", b"X"),
        ("home", "UTF-8", b"\xc2", b"\x01X", b"Xa\xc2"),
        ("big5", "BIG5", b"\xa4", b"\x7fX", b"aX"),
        ("cp949", "CP949", b"\xb0", b"\x01X", b"Xa\xb0"),
        ("gbk1", "GBK-1", b"\x810\x81", b"\x15X", b"X"),
    ):
        typed = b"a" + prefix + suffix
        if name in ("left", "home", "cp949"):
            # The submitted log can be correct even if the redraw failed.
            # Wait for the edited bytes on the terminal before pressing Enter.
            yield submitted("interrupted-" + name, b"\r", expected, charset=charset,
                            before=[keys(typed), steps_for_ready("terminal", b"\x1b[80X" + expected)])
        else:
            yield submitted("interrupted-" + name, typed + b"\r", expected, charset=charset)

    edited = b"\xed\xa0\x80Xb"
    yield submitted("surrogate-edit", b"\r", edited,
                    before=[keys(b"\xed\xa0\x80b\x1b[DX"), steps_for_ready("terminal", b"\x1b[80X" + edited)])

    yield submitted("interrupted-reset", b"a\xf0\x9f\x98\x7fX\r", "aX",
                    setup="#event {RECEIVED INPUT CHARACTER} {#line log chars {[%1]};#cursor macro reset}",
                    files={"work/chars": "[97]\n[240]\n[88]\n"})
    # Pinned C splits a four-byte GB18030 character in half on Left.
    four = b"\x81\x30\x81\x30"
    yield submitted("gb18030-left", b"a" + four + b"\x02!\r", b"a!" + four, charset="GB18030")
    yield submitted("gb18030-erase", b"a" + four + b"\x7f!\r", b"a!", charset="GB18030")
