"""Command state, event ordering and persistence against the pinned client."""

from case_helpers import DONE, fixture, script_fixture, steps_for_ready


def command(name, body, lines, covers, **kwargs):
    return script_fixture(name, body, lines, suite="commands", covers=covers, **kwargs)


def config_fixtures():
    # A rejected write must neither emit CONFIG nor alter the subsequent read.
    boolean = (
        "CHILD LOCK", "COLOR PATCH", "COMMAND ECHO", "COMPACT", "CONVERT META",
        "DEBUG TELNET", "HIBERNATE", "INHERITANCE", "REPEAT ENTER", "SCREEN READER",
        "SCROLL LOCK", "SPEEDWALK", "VERBATIM", "VERBOSE", "WORDWRAP",
    )
    settings = []
    for name in boolean:
        value = "off" if name in ("CONVERT META", "VERBOSE") else "on"
        settings.append((name, value, value.upper(), "{ON|OFF}"))
    settings.extend([
        ("AUTO TAB", "999999", "999999", None),
        ("BUFFER SIZE", "100", "100", "<NUMBER>"),
        ("COLOR MODE", "ansi", "ANSI", "{ON|OFF|ANSI|256|TRUE}"),
        ("CONNECT RETRY", "2.5", "2.0", "<NUMBER>"),
        ("HISTORY SIZE", "10", "10", "<NUMBER>"),
        ("LOG MODE", "plain", "PLAIN", "{HTML|PLAIN|RAW}"),
        ("LOG LEVEL", "low", "LOW", "{LOW|HIGH}"),
        ("MOUSE", "off", "OFF", "{ON|OFF|DEBUG|INFO|PIXELS}"),
        ("PACKET PATCH", "0.25", "0.25", "<NUMBER>"),
        ("REPEAT CHAR", "!", "!", None),
        ("TAB WIDTH", "16", "16", "<NUMBER>"),
        ("TELNET", "info", "DEBUG", "{ON|OFF|DEBUG|INFO}"),
        ("TINTIN CHAR", "#", "#", None),
        ("VERBATIM CHAR", "~", "~", None),
    ])
    for name, supplied, stored, syntax in settings:
        body = f"""#event {{CONFIG}} {{#showme {{CFG[%0][%1]}}}}
#config {{{name.lower()}}} {{{supplied}}}
#config {{{name}}} {{bad}}
#line verbose {{#config {{{name}}}}}"""
        if syntax:
            error = f"#SYNTAX: #CONFIG {{{name}}} {syntax}"
        elif name == "AUTO TAB":
            error = "#ERROR: #CONFIG {AUTO TAB} {bad}: PROVIDE A NUMBER BETWEEN 1 and 999999."
        else:
            error = f"#ERROR: #CONFIG {{{name}}}: INVALID CHARACTER {{b}}."
        case = command("config-" + name.lower().replace(" ", "-"), body,
                       [f"CFG[{name}][{stored}]", error, f"#CONFIG {{{name}}} IS SET TO {{{stored}}}."],
                       ["config:" + name, "event:CONFIG", "line:VERBOSE"])
        if name == "MOUSE":
            # Disabling tracking writes terminal controls before dispatching CONFIG.
            controls = "\x1b[?1000l\x1b[?1002l\x1b[?1006l\x1b[?1016l"
            case["stdout"] = case["stdout"].replace("\x1b[0mCFG", controls + "\x1b[0mCFG")
        yield case
    yield command("config-command-color", r"""#event {CONFIG} {#showme {CFG[%0][%1]}}
#config {command color} {<123>}
#line verbose {#config {command color}}""",
                  ["CFG[COMMAND COLOR][\x1b[1;32;43m]", r"#CONFIG {COMMAND COLOR} IS SET TO {\e[1;32;43m}."],
                  ["config:COMMAND COLOR", "event:CONFIG"])
    yield command("config-range", """#config {tab width} {1}
#config {tab width} {0}
#config {tab width} {17}
#line verbose {#config {tab width}}
#config {history size} {10000}
#config {packet patch} {10.01}
#config {auto tab} {1000000}""",
                  ["#ERROR: #CONFIG {TAB WIDTH}: PROVIDE A NUMBER BETWEEN 1 and 16."] * 2 + [
                      "#CONFIG {TAB WIDTH} IS SET TO {1}.",
                      "#ERROR: #CONFIG {HISTORY SIZE}: PROVIDE A NUMBER BETWEEN 0 and 9999.",
                      "#ERROR: #CONFIG {PACKET PATCH}: PROVIDE A NUMBER BETWEEN 0.00 and 10.",
                      "#ERROR: #CONFIG {AUTO TAB} {1000000}: PROVIDE A NUMBER BETWEEN 1 and 999999."],
                  ["config:TAB WIDTH", "config:HISTORY SIZE", "config:PACKET PATCH", "config:AUTO TAB"])


def scan_fixtures():
    # Scans suppress normal display, so accumulate fields in the event handlers.
    for kind, sep, quoted, expected in (
        ("CSV", ",", '"Zoë, A","a""b"', 'a"b'),
        ("TSV", "\t", 'Zoë, A\t"a"', '"a"'),
    ):
        rows = (f"id{sep}name{sep}note\r\n1{sep}{quoted}\r\n2{sep}{sep}café\n"
                f"3{sep}中\n\n4{sep}fin{sep}")
        yield command("scan-" + kind.lower(), f"""#event {{SCAN {kind} HEADER}} {{#cat rows {{H[%1][%2][%3]}}}}
#event {{SCAN {kind} LINE}} {{#cat rows {{L[%1][%2][%3]}}}}
#scan {kind} rows.txt
#showme {{$rows}}""",
                      [f"H[id][name][note]L[1][Zoë, A][{expected}]L[2][][café]L[3][中][]L[][][]L[4][fin][]"],
                      ["command:scan", "scan:" + kind, f"event:SCAN {kind} HEADER", f"event:SCAN {kind} LINE"],
                      files={"rows.txt": rows})
    yield command("scan-abort", """#event {SCAN CSV LINE} {#cat rows {stop[%1]};#scan abort}
#scan csv one
#event {SCAN CSV LINE} {#cat rows {next[%1]}}
#scan csv two
#showme {$rows}""", ["stop[a]next[d]next[e]"], ["scan:ABORT", "scan:CSV"],
                  files={"one": "h\na\nb\nc", "two": "h\nd\ne\n"})
    yield command("scan-file", """#scan file note {#showme {size[&2][&3][&4]}}
#scan dir {input} {items}
#showme {file[$items[café.txt][FILE]][$items[café.txt][SIZE]][&items[missing]]}""",
                  ["size[14][14][3]", "file[1][6][0]"], ["scan:FILE", "scan:DIR"],
                  files={"note": "café\n中\nlast", "input/café.txt": "猫abc"})
    yield command("scan-text", """#event {RECEIVED LINE} {#cat rows {RX[%1]}}
#event {PROCESSED LINE} {#cat rows {END[%1][%2]}}
#scan txt note
#showme {$rows}""", ["RX[café]END[café][0]RX[中]END[中][0]RX[last]END[last][0]"],
                  ["scan:TXT", "event:RECEIVED LINE", "event:PROCESSED LINE"],
                  files={"note": "café\r\n中\nlast"})
    yield command("scan-json", """#scan json data.json doc
#line json doc {#line log out {&0}}
#showme {fields[$doc[name]][$doc[stats][hp]][$doc[tags][2]]}
#var doc 世界
#line json doc {#line log out {&0}}
#line json missing {#showme {missing[&0]}}""",
                  ["fields[café][42][猫]", "#LINE JSON {missing}: VARIABLE NOT FOUND.", "missing[]"],
                  ["scan:JSON", "line:JSON"],
                  files={"data.json": '{"name":"café","stats":{"hp":42},"tags":["one","猫"]}'},
                  file_bytes={"work/out": (
                      '{\n    "name" : "café",\n    "stats" : \n    {\n        "hp" : "42"\n    },\n'
                      '    "tags" : \n    {\n        "1" : "one",\n        "2" : "猫"\n    }\n}\n\n'
                      '"世界"\n\n')})
    yield command("scan-missing", """#scan abort
#scan csv gone
#scan txt missing
#scan file note {#showme {size[&2][&3][&4]}}""",
                  ["#SCAN ABORT: NOT CURRENTLY SCANNING.", "#ERROR: #SCAN {CSV} FILE {gone} NOT FOUND.",
                   "#ERROR: #SCAN {TXT} FILE {missing} NOT FOUND.", "size[0][0][0]"],
                  ["scan:ABORT", "scan:CSV", "scan:TXT", "scan:FILE"], files={"note": ""})
    # Capture bytes before any Python decoding. Each damaged row is followed
    # by a valid one to check that parsing resumes at the next line.
    for name, data, expected in (
        ("invalid", b"id,val\r\n1,\xc3x\n2,\xf0\x9f\n3,ok",
         b"header[id][val]\nrow[1][\xc3x]\nrow[2][\xf0\x9f]\nrow[3][ok]\n"),
        ("controls", b"id,val\n1,abc\x00discard\n2,end\rleft\n3,done",
         b"header[id][val]\nrow[1][abc]\nrow[2][end]\nrow[3][done]\n"),
        ("quotes", b'id,val\n1,"unfinished\n2,"a""b"\n3,after',
         b'header[id][val]\nrow[1][unfinished]\nrow[2][a"b]\nrow[3][after]\n'),
        ("bom", b"\xef\xbb\xbfid,name\r\n01,Zo\xc3\xab\n02,ok\n",
         b"header[\xef\xbb\xbfid][name]\nrow[01][Zo\xc3\xab]\nrow[02][ok]\n"),
    ):
        yield command("scan-csv-" + name, """#config {charset} {UTF-8}
#event {SCAN CSV HEADER} {#line log out {header[%1][%2]}}
#event {SCAN CSV LINE} {#line log out {row[%1][%2]}}
#scan csv input""", [], ["scan:CSV", "event:SCAN CSV HEADER", "event:SCAN CSV LINE"],
                      files={"input": {"hex": data.hex()}}, file_bytes={"work/out": {"hex": expected.hex()}})
    yield command("scan-text-invalid", """#config {charset} {UTF-8}
#event {RECEIVED LINE} {#line log out {[%1]}}
#scan txt input""", [], ["scan:TXT", "event:RECEIVED LINE"],
                  files={"input": {"hex": b"ab\xc3d\n\xed\xa0\x80\nz\n".hex()}},
                  file_bytes={"work/out": {"hex": b"[ab\xc3d]\n[\xed\xa0\x80]\n[z]\n".hex()}})
    yield from forward_fixtures()


def forward_fixtures():
    # Use a single session for the event log so independent file buffers
    # cannot reorder writes during disconnect.
    events = {
        "SESSION CREATED": "create[%0]", "SESSION CONNECTED": "connect[%0]",
        "SESSION DEACTIVATED": "off[%0][%1]", "SESSION ACTIVATED": "on[%0][%1]",
        "SESSION DESTROYED": "destroy[%0]", "SEND OUTPUT": "send[%1]", "SENT OUTPUT": "sent[%1]",
    }
    script = "".join(f"#event {{{key}}} {{#gts #line log events {{{value}}}}}\n"
                     for key, value in events.items())
    script += ("#event {SESSION DISCONNECTED} {#gts #line log events {close[%0]};"
               "#gts #delay {0.05} {" + DONE + "}}\n"
               "#session {probe} {@HOST@} {@PORT@}\n#config {charset} {UTF-8}\n#scan forward data\n")
    wire = "café\r\n中\r\nlast\r\n"
    yield fixture("scan-forward", script, driver="tcp", suite="commands", stderr="",
                  files={"data": "café\n中\nlast"}, steps=[
                      steps_for_ready("client-to-server", b"last\r\n"), ["eof", None]],
                  file_bytes={"work/events": (
                      "create[probe]\nconnect[probe]\nsend[7]\nsent[7]\nsend[5]\nsent[5]\nsend[6]\nsent[6]\n"
                      "close[probe]\ndestroy[probe]\noff[probe][gts]\non[gts][gts]\n")},
                  covers=["scan:FORWARD", "event:SESSION DISCONNECTED", *("event:" + k for k in events)],
                  **{"client-to-server": wire})


def command_fixtures():
    yield from catalog_fixtures()
    yield from process_fixtures()
    yield from list_control_fixtures()
    yield from external_text_fixtures()
    yield from session_fixtures()
    yield from config_fixtures()
    yield from scan_fixtures()
    yield from state_fixtures()
    yield from editor_fixtures()
    yield from removal_fixtures()


def state_fixtures():
    yield command("class-activation", """#event {CLASS CREATED} {#showme {create[%0]}}
#event {CLASS ACTIVATED} {#showme {on[%0]}}
#event {CLASS DEACTIVATED} {#showme {off[%0]}}
#class first open
#class second open
#class second close
#class first close""",
                  ["create[first]", "on[first]", "create[second]", "off[first]", "on[second]",
                   "off[second]", "on[first]", "off[first]"],
                  ["command:class", "class:OPEN", "class:CLOSE", "event:CLASS CREATED",
                   "event:CLASS ACTIVATED", "event:CLASS DEACTIVATED"])
    yield command("class-snapshot", """#class test assign {#alias abc {#showme {alpha}};#action {xyz} {#nop}}
#class test size n
#class test save
#class test clear
#class test size m
#class test load
#class test size o
#class test write save.tin
#showme {counts[$n][$m][$o]}
abc""", ["counts[2][0][2]", "alpha"],
                  ["class:" + op for op in ("ASSIGN", "SIZE", "SAVE", "CLEAR", "LOAD", "WRITE")],
                  file_bytes={"work/save.tin": (
                      "#CLASS {test} OPEN\n\n#ACTION {xyz}\n{\n    #nop\n}\n\n"
                      "#ALIAS {abc}\n{\n    #showme {alpha}\n}\n\n\n#CLASS {test} CLOSE\n")})
    yield command("class-read", """#event {READ FILE} {#showme {read[%0]}}
#class test read data.tin
#line verbose {#class test debug ON}
#line verbose {#class test debug OFF}
#class test list
abc""", ["read[data.tin]", "#CLASS {test} IS NOW BEING DEBUGGED.",
          "#CLASS {test} IS NO LONGER BEING DEBUGGED.", " test ".center(80, "#"),
          "\x1b[38;5;184m#\x1b[38;5;044mALIAS \x1b[38;5;164m{\x1b[38;5;188mabc"
          "\x1b[38;5;164m} {\x1b[38;5;188m#showme {alpha}\x1b[38;5;164m}", "alpha"],
                  ["class:READ", "class:LIST", "class:DEBUG", "event:READ FILE"],
                  files={"data.tin": "#alias abc {#showme {alpha}}\n"})
    yield command("history-bounds", """#event {HISTORY UPDATE} {#showme {H[%0]}}
#history insert red
#history insert café
#history insert blue
#history get first -99
#history get last 99
#history get slice 1 -1
#showme {get[$first][$last][$slice]}
#history delete
#history write out
#history list {r%*}""",
                  ["H[red]", "H[café]", "H[blue]", "get[red][blue][{1}{café}{2}{blue}]",
                   "\x1b[38;5;184m#\x1b[38;5;044mHISTORY \x1b[38;5;164m{\x1b[38;5;188mred\x1b[38;5;164m}"],
                  ["command:history", "event:HISTORY UPDATE", "history:INSERT", "history:GET",
                   "history:DELETE", "history:WRITE", "history:LIST"],
                  file_bytes={"work/out": "red\ncafé\n", "home/.tintin/history.txt": "red\ncafé\n"})
    yield command("history-read", """#history read data
#history get all 0 -1
#showme {read[$all]}
#history write out""", ["read[{1}{a}{2}{café}{3}{last}{4}{}]"], ["history:READ", "history:WRITE"],
                  files={"data": "a\r\ncafé\nlast"}, file_bytes={"work/out": "a\ncafé\nlast\n\n"})
    yield command("log-lifecycle", """#log make logs
#config {log mode} plain
#log timestamp {STAMP}
#log overwrite logs/out
#showme {café}
#log off
#log append logs/out
#showme {中}
#log off
#log info
#line log logs/temp {data}
#log remove logs/temp""",
                  ["café", "中", "#LOG INFO: FILE  = ", "#LOG INFO: LEVEL = HIGH", "#LOG INFO: MODE  = PLAIN",
                   "#LOG INFO: LINE  = ", "#LOG INFO: NEXT  = ", "#LOG INFO: STAMP = STAMP"],
                  ["command:log", "log:MAKE", "log:TIMESTAMP", "log:OVERWRITE", "log:OFF",
                   "log:APPEND", "log:INFO", "log:REMOVE"],
                  file_bytes={"work/logs/out": "STAMPcafé\nSTAMP中\n"})
    yield command("line-logging", """#var x blue
#line logmode plain {#line log out {<123>red<088>}}
#line logverbatim raw {$x}
#line log out {$x}""", [], ["line:LOGMODE", "line:LOGVERBATIM"],
                  file_bytes={"work/out": "red\nblue\n", "work/raw": "$x\n"})
    yield command("line-capture", """#line capture v {#showme {one};#showme {two}}
#showme {got[$v]}
#line quiet {#showme {hidden};#var quiet yes}
#showme {quiet[$quiet]}
#line strip {#showme {<123>café<088>}}""",
                  ["one", "two", "got[{1}{\x1b[0mone\x1b[0m}{2}{\x1b[0mtwo\x1b[0m}]", "quiet[yes]", "café"],
                  ["line:CAPTURE", "line:QUIET", "line:STRIP"])
    yield command("line-shots", """#line oneshot {#action {^ONE$} {#showme {hit1}}}
#line multishot 2 {#action {^TWO$} {#showme {hit2}}}
#showme ONE;#showme ONE;#showme TWO;#showme TWO;#showme TWO""",
                  ["hit1", "ONE", "ONE", "hit2", "TWO", "hit2", "TWO", "TWO"],
                  ["line:ONESHOT", "line:MULTISHOT"])
    yield command("line-scope", """#line local {#local tmp inner;#showme {local[$tmp]};#unlocal tmp;#showme {clear[$tmp]}}
#line gag 2
#showme hidden
#showme hidden
#line background {#var step valid}
#echo {step=%s} {$step}""", ["local[inner]", "clear[$tmp]", "step=valid"],
                  ["line:LOCAL", "command:unlocal", "line:GAG", "line:BACKGROUND", "command:echo"])
    yield command("event-offline", """#event {SEND OUTPUT} {#showme {tx[%1]}}
#event {CATCH SEND OUTPUT} {#showme {catch[%1]}}
#send café
#cr
#line verbatim {a;b}
#unevent {CATCH SEND OUTPUT}
#event {NO SESSION ACTIVE} {#showme {offline[%1]}}
#event {GAG NO SESSION ACTIVE} {#showme {gag}}
#send hello""", ["tx[7]", "catch[7]", "tx[2]", "catch[2]", "tx[5]", "catch[5]", "tx[7]", "offline[7]", "gag"],
                  ["event:SEND OUTPUT", "event:CATCH ", "event:NO SESSION ACTIVE", "event:GAG ",
                   "command:cr", "line:VERBATIM"])
    yield command("event-errors", """#event {READ ERROR} {#showme {file[%0]}}
#read missing.tin
#event {UNKNOWN COMMAND} {#showme {unknown[%0]}}
#unknown_cmd {thing}
#event {GAG UNKNOWN COMMAND} {#showme {gag[%0]}}
#unknown_cmd {thing}""",
                  ["file[missing.tin]", "#READ {missing.tin}: FILE NOT FOUND.",
                   "#ERROR: UNKNOWN TINTIN COMMAND 'unknown_cmd'.", "unknown[unknown_cmd]", "gag[unknown_cmd]"],
                  ["event:READ ERROR", "event:UNKNOWN COMMAND", "event:GAG "])
    yield command("event-variable", """#event {PROGRAM TERMINATION} {#line log end {done}}
#event {VARIABLE UPDATE x} {#showme {before[%0][%1][$x]}}
#event {VARIABLE UPDATED x} {#showme {after[%0][%1][$x]}}
#var x red
#var x blue""", ["before[x][red][$x]", "after[x][red][red]", "before[x][blue][red]", "after[x][blue][blue]"],
                  ["event:VARIABLE UPDATE ", "event:VARIABLE UPDATED ", "event:PROGRAM TERMINATION"],
                  file_bytes={"work/end": "done\n"})
    yield command("line-diagnostics", """#line benchmark
#line debug {#nop}
#line convert {#showme {<123>café<088>}}
#showme {normal}""",
                  ["#SYNTAX: #LINE {BENCHMARK} <COMMAND>",
                   "    \x1b[38;5;184m#\x1b[38;5;044mnop \x1b[38;5;188m\x1b[0m\x1b[0m\n"
                   r"\e[0m\e[1;32;43mcafé\e[0m\e[0m\n" "\n\x1b[0mnormal"],
                  ["line:BENCHMARK", "line:DEBUG", "line:CONVERT"])
    yield command("line-msdp", """#line msdp {#showme {HP}{42}{NAME}{café}}
#line msdp {#showme {LIST}{a;b};#showme done}
#line msdp {#showme {EMPTY}{}{FLAG}}
#line msdp {#showme {A}{;中;;}}""",
                  [b"\xff\xfaE\x01HP\x0242\x01NAME\x02caf\xc3\xa9\xff\xf0",
                   b"\xff\xfaE\x01LIST\x02a\x02b\xff\xf0", "done",
                   b"\xff\xfaE\x01EMPTY\x02\x01FLAG\xff\xf0",
                   b"\xff\xfaE\x01A\x02\x02\xe4\xb8\xad\x02\x02\xff\xf0"], ["line:MSDP"])


def removal_fixtures():
    for kind, arguments in (
        ("action", "{#nop}"), ("function", "{#return {ok}}"), ("gag", ""),
        ("substitute", "{x}"), ("highlight", "{red}"), ("tab", ""), ("macro", "{#nop}"),
        ("prompt", "{x} {1}"), ("pathdir", "{other} {1}"), ("button", "{#nop}"),
        ("ticker", "{#nop} {3600}"),
    ):
        key = "1 1 1 1" if kind == "button" else "t"
        remove = f"#line verbose {{#un{kind} {{{key}}}}}"
        name = kind.upper()
        label = "UNTICK" if kind == "ticker" else "UN" + name
        ok = "#OK." if kind == "pathdir" else "#OK:"
        yield command("remove-" + kind, f"#{kind} {{{key}}} {arguments}\n{remove}\n{remove}",
                      [f"{ok} {{{key}}} IS NO LONGER A {name}.",
                       f"#{label}: NO MATCHES FOUND FOR {name} {{{key}}}."],
                      ["command:" + kind, "command:un" + kind])


def editor(name, body, files_out, covers, **kwargs):
    # Terminal redraws remain byte-for-byte differential observations. Check
    # the buffer separately so an identical editing error also fails self runs.
    return fixture(name, body + "\n" + DONE, suite="commands", stderr="", exact_files=True,
                   counts={"#ERROR": 0, "#SYNTAX": 0}, file_bytes=files_out, covers=covers, **kwargs)


def cursor_steps(name, steps, *, setup="", files=None):
    lines = [setup] if setup else []
    states = []
    covers = ["command:cursor", "cursor:GET"]
    for operation, expected in steps:
        key, _, arg = operation.partition(":")
        lines.append(f"#cursor {{{key}}}" + (" {" + arg + "}" if arg else ""))
        lines.append("#cursor get buf;#line log states {[$buf]}")
        states.append(f"[{expected}]\n")
        covers.append("cursor:" + key.upper())
    return editor("cursor-" + name, "\n".join(lines), {"work/states": "".join(states), **(files or {})},
                  list(dict.fromkeys(covers)))


def editor_fixtures():
    yield cursor_steps("wide", [
        ("set:a界éZ", "a界éZ"), ("home", "a界éZ"), ("forward", "a界éZ"),
        ("delete", "aéZ"), ("end", "aéZ"), ("backspace", "aé"),
    ])
    yield cursor_steps("clipboard", [
        ("set:ab界cd", "ab界cd"), ("position:3", "ab界cd"), ("clear right", "ab"),
        ("home", "ab"), ("paste buffer", "界cdab"), ("end", "界cdab"), ("backward", "界cdab"),
        ("clear left", "b"), ("clear line", ""), ("paste buffer", "b"),
    ])
    yield cursor_steps("words", [
        ("set:one two three", "one two three"), ("home", "one two three"),
        ("next word", "one two three"), ("delete word right", "one three"),
        ("end", "one three"), ("prev word", "one three"), ("delete word left", "three"),
    ])
    yield cursor_steps("braces", [
        ("brace:open", "{"), ("set:café", "{café"), ("brace:close", "{café}"),
        ("redraw input", "{café}"), ("clear", ""), ("paste buffer", "{café}"),
    ])
    yield cursor_steps("history", [
        ("history prev", "two"), ("history prev", "one"), ("history next", "two"), ("history next", ""),
    ], setup="#history insert {one}\n#history insert {two}", files={"home/.tintin/history.txt": "one\ntwo\n"})
    yield cursor_steps("vertical", [
        ("set:X", "Xfirst"), ("down", "second"), ("set:Y", "sYecond"),
        ("up", "Xfirst"), ("end", "Xfirst"), ("set:Z", "XfirstZ"),
    ], setup="#edit create {draft} {first} {second}")
    yield editor("cursor-modified", """#event {MODIFIED INPUT} {#cursor get buf;#line log out {[$buf]}}
#cursor set {abc}
#cursor home
#cursor delete
#cursor end
#cursor backspace""", {"work/out": "[abc]\n[bc]\n[b]\n[b]\n"}, ["event:MODIFIED INPUT"])
    yield editor("edit-read", """#event {EDIT STARTED} {#line log events {start[%0][%1]}}
#event {EDIT SUSPENDED} {#line log events {suspend[%0]}}
#event {EDIT RESUMED} {#line log events {resume[%0]}}
#edit read in
#edit suspend
#edit resume
#edit save rows
#edit write out
#showme {lines[$rows]}""",
                 {"work/out": "café\n中\nlast\n", "work/events": "start[in][3]\nsuspend[in]\nresume[in]\n"},
                 ["command:edit", "edit:READ", "edit:SUSPEND", "edit:RESUME", "edit:SAVE", "edit:WRITE",
                  "event:EDIT STARTED", "event:EDIT SUSPENDED", "event:EDIT RESUMED"],
                 files={"in": "café\n中\nlast"}, once=["lines[{0}{café}{1}{中}{2}{last}]"])
    yield command("edit-missing", "#edit load absent", ["#EDIT LOAD: VARIABLE {absent} NOT FOUND."],
                  ["edit:LOAD"])
    yield editor("edit-table", """#edit create {draft} {discard}
#var source {{café}{aaa}{猫}{bbb}{abc}{ccc}}
#edit load source
#edit write out""", {"work/out": "abc\ncafé\n猫\n"}, ["edit:CREATE", "edit:LOAD", "edit:WRITE"])


def list_control_fixtures():
    flags = ["command:" + name for name in ("debug", "message", "info", "ignore")]
    changes = ("debug aliases on", "message aliases on", "info aliases on", "ignore aliases on",
               "ignore aliases off", "message aliases", "debug aliases", "info aliases")
    yield command("list-control", "#line verbose {#" + ";#".join(changes) + "}",
                  [f"#OK: #{item.split()[0].upper()} STATUS FOR ALIASES HAS BEEN SET TO: "
                   + ("ON." if i < 4 else "OFF.") for i, item in enumerate(changes)], flags)
    yield command("ignore-multiple", """#alias test {#showme active}
#line verbose {#ignore {actions aliases} on}
test
#ignore aliases off
test""", ["#OK: #IGNORE STATUS FOR ACTIONS HAS BEEN SET TO: ON.",
          "#OK: #IGNORE STATUS FOR ALIASES HAS BEEN SET TO: ON.",
          "#NO SESSION ACTIVE. USE: #session {name} {host} {port} TO START ONE.", "active"],
                  ["command:ignore", "command:alias"])

    errors = ["#SYNTAX: #DEBUG {aliases} [ON|OFF|LOG]", "#SYNTAX: #IGNORE {aliases} [ON|OFF]",
              "#SYNTAX: #MESSAGE {aliases} [ON|OFF]", "#SYNTAX: #INFO {aliases} [ON|OFF|LIST|SAVE]",
              "#ERROR: #KILL {unknown} {item}: UNKNOWN LIST."]
    yield command("list-control-invalid", """#event {RECEIVED ERROR} {#line log errors {[%0]}}
#debug aliases NO
#ignore aliases NO
#message aliases NO
#info aliases NO
#kill unknown item
#line verbose {#kill alias missing}""", errors + ["#KILL: NO MATCHES FOUND FOR ALIAS {missing}."],
                  flags + ["command:kill", "event:RECEIVED ERROR"],
                  file_bytes={"work/errors": "".join(f"[{message}]\n" for message in errors)})

    yield command("kill-pattern", """#alias alfa one
#alias bravo two
#alias apple three
#variable keep café
#kill alias {a%*}
#info aliases save
#showme {left[&info[ALIASES][]][$info[ALIASES][1][arg1]][$info[ALIASES][1][arg2]]}
#line verbose {#kill aliases all}
#info aliases save
#showme {cleared[&info[ALIASES][]][$keep]}""",
                  ["left[1][bravo][two]", "#OK: #ALIAS LIST CLEARED.", "cleared[0][café]"],
                  ["command:info", "command:kill"])
    for name, cmd, lines in (("kill", "#kill all", []),
                             ("killall", "#killall", ["\x1b[1;31m#NOTICE: PLEASE CHANGE #KILLALL TO #KILL ALL."])):
        yield command(name + "-lists", "#variable key 1\n#alias foo test\n" + cmd +
                      "\n#info aliases save\n#showme {[$key][&info[ALIASES][]]}",
                      lines + ["[$key][0]"], ["command:" + name, "command:info"])


def external_text_fixtures():
    # All shell commands are fixed. The fixture bytes are only read as data
    # except for the explicit, trusted TinTin commands in script-execute.
    yield command("script-execute", "#script {cat in}\n#showme {[$ok]}", ["hello", "[猫]"],
                  ["command:script"], files={"in": "#variable ok 猫\n#showme {hello}"})
    for name, data, rows in (
        ("lines", b"\xef\xbb\xbfa\r\nA;B\n\ncaf\xc3\xa9\n9\x00Q\ntail",
         [b"\xef\xbb\xbfa\r", b"A;B", b"", b"caf\xc3\xa9", b"9", b"tail"]),
        ("invalid", b"a\xc3x\n\xed\xa0\x80\n\xe7\x8c\xab\n", [b"a\xc3x", b"\xed\xa0\x80", "猫".encode()]),
        ("literal", b"#showme {hello}\n#end\n", [b"#showme {hello}", b"#end"]),
    ):
        log = b"[" + b"".join(b"{" + row + b"}" for row in rows) + b"]\n"
        yield command("script-capture-" + name,
                      "#variable rows stale\n#script rows {cat in}\n#line log ev {[$rows[]]}", [],
                      ["command:script"], files={"in": {"hex": data.hex()}}, file_bytes={"work/ev": {"hex": log.hex()}})
    data = {"hex": b"\xef\xbb\xbfA\r\n\x00\xc3x\nlast".hex()}
    yield command("system-redirect", "#system {cat in > out}\n#showme complete", ["complete"],
                  ["command:system"], files={"in": data}, file_bytes={"work/out": data})
    yield command("external-errors", "#script\n#system\n#textin missing",
                  ["#SYNTAX: #SCRIPT <VARIABLE> <SHELL COMMAND>", "#SYNTAX: #SYSTEM <COMMAND>",
                   "#ERROR: #TEXTIN {missing}: FILE NOT FOUND."],
                  ["command:script", "command:system", "command:textin"])

    # Label every byte so a dropped or repeated row is unambiguous. NUL
    # truncates one row and LF splits one row into two. Keep CR intact.
    sweep = [f"{i:02X}=".encode() + bytes([i]) + b"!" for i in range(256)]
    expected = sweep.copy()
    expected[0] = b"00="
    expected[10:11] = [b"0A=", b"!"]
    for name, data, rows in (
        ("all-bytes", b"\n".join(sweep), expected),
        ("empty", b"", []),
        ("endings", b"aa\nbb\r\n\nend", [b"aa", b"bb\r", b"", b"end"]),
        ("nul", b"before\x00after\n\x00hidden\nnext\n", [b"before", b"", b"next"]),
        ("unicode", "\ufeffcafé\n猫😀\ne\u0301".encode(), ["\ufeffcafé".encode(), "猫😀".encode(), "e\u0301".encode()]),
        ("literal", b"#showme {hi};$x%1\n#end", [b"#showme {hi};$x%1", b"#end"]),
        ("invalid", b"\x80\xed\xa0\x80\n\xe7\x8c\xab\n\xf0\x9f", [b"\x80\xed\xa0\x80", "猫".encode(), b"\xf0\x9f"]),
    ):
        script = """#event {SESSION DISCONNECTED} {#gts #delay {0.05} {""" + DONE + """}}
#session {probe} {@HOST@} {@PORT@}
#config charset UTF-8
#event {SENT OUTPUT} {#line log ev {sent[%0][%1]}}
#textin in
#send READY"""
        writes = [row + b"\r\n" for row in [*rows, b"READY"]]
        log = b"".join(b"sent[" + row + b"][%d]\n" % len(row) for row in writes)
        yield fixture("textin-" + name, script, suite="commands", driver="tcp", stderr="", exact_files=True,
                      steps=[steps_for_ready("client-to-server", writes[-1]), ["eof", None]],
                      covers=["command:textin", "event:SENT OUTPUT"], files={"in": {"hex": data.hex()}},
                      file_bytes={"work/ev": {"hex": log.hex()}}, **{"client-to-server": {"hex": b"".join(writes).hex()}})


def session_fixtures():
    yield command("session-absent", "#all {hi}\n#snoop absent\n#zap absent",
                  ["#ALL: THERE AREN'T ANY SESSIONS.", "#SNOOP: THERE'S NO SESSION NAMED {absent}.",
                   "#ZAP: THERE'S NO SESSION NAMED {absent}"], ["command:all", "command:snoop", "command:zap"])
    # Log both callbacks through gts so session buffer flush order cannot
    # substitute for the order in which #all actually visits the sessions.
    setup = """#session {probe} {@HOST@} {@PORT@}
#alias emit {#send left;#gts #line log ev first}
#session {other} {@HOST@} {@PORT@}
#alias emit {#send right;#gts #line log ev second}
#all emit
"""
    for name, body, counts, extra in (
        ("snoop", "#snoop probe on\n#probe {#showme watched}\n#snoop probe off\n#probe {#showme hidden}",
         {"[probe] \x1b[0mwatched": 1, "hidden": 0}, False),
        ("zap", "#zap probe\n#all emit", {"#SESSION 'probe' DIED.": 1}, True),
    ):
        right = b"right\r\n" * (2 if extra else 1)
        yield fixture("session-" + name, setup + body + "\n" + DONE, suite="commands", driver="tcp",
                      second_session=True, exact_files=True, stderr="", counts=counts,
                      steps=[steps_for_ready("client-to-server", b"left\r\n"), steps_for_ready("second-to-server", right)],
                      file_bytes={"work/ev": "first\nsecond\n" + ("second\n" if extra else "")},
                      covers=["command:all", "command:" + name],
                      **{"client-to-server": "left\r\n", "second-to-server": right.decode()})


def catalog_fixtures():
    # A filtered listing fills rows left to right, with a different colour
    # for flow control statements. The screen reader keeps column padding.
    for name, prefix, words, border in (
        ("mixed", "S", "scan screen script send session showme snoop split ssl substitute switch system", "#"),
        ("partial", "b", "banner bell break buffer button", "#"),
        ("none", "bob", "", "#"),
        ("reader", "z", "zap", " "),
    ):
        cells = [("\x1b[38;5;040m" if word in ("break", "switch") else "\x1b[38;5;044m") + word.ljust(20)
                 for word in words.split()]
        rows = ["".join(cells[i:i + 4]) for i in range(0, len(cells), 4)]
        setup = "#config {screen reader} on\n" if name == "reader" else ""
        yield command("commands-" + name, setup + "#commands " + prefix,
                      [" COMMANDS ".center(80, border), *rows, border * 80], ["command:commands"])

    banners = (
        ("Carrion Fields", "carrionfields.net 4449"),
        ("Kallisti MUD", "kallistimud.com 4000"),
        ("Legends of Kallisti", "legendsofkallisti.com 4000"),
        ("New Worlds Ateraan", "ateraan.com 4002"),
        ("Northern Crossroads", "ncmud.org 9000"),
        ("RetroMUD", "96.126.116.118 3000"),
    )
    yield command("banner-list", "#banner help\n#banner list",
                  ["#SYNTAX: #BANNER {INIT|LIST|RANDOM|SAVE|TEST}", " BANNERS ".center(80, "#"),
                   *(f"[{name:<30}]  {address}" for name, address in banners), "#" * 80], ["command:banner"])

    for name, text, displayed, missing in (
        ("case", "hello xyzzq WORLD cat a zoo tin zzz", "hello xyzzq WORLD cat a zoo tin zzz", {"xyzzq", "zzz"}),
        ("mixed", "a cat! foo-bar café déjà 猫 naïve 123 😀 ZIG", "a cat! foo-bar café déjà naïve ZIG", set()),
    ):
        lines = [("\x1b[1;31m" if word in missing else "\x1b[1;32m") + word for word in displayed.split()]
        yield command("dictionary-" + name, "#dictionary {" + text + "}", lines, ["command:dictionary"])

    yield command("daemon-errors", "#daemon unknown\n#daemon input\n#daemon input café\n#daemon list",
                  ["#ERROR: #DAEMON {unknown}: INVALID DAEMON OPTION.", "#SYNTAX: #DAEMON INPUT <TEXT>",
                   "#DAEMON INPUT: YOU MUST BE ATTACHED TO A DAEMON TO SEND INPUT.",
                   "#THESE DAEMONS HAVE BEEN DEFINED:"], ["command:daemon", "daemon:INPUT", "daemon:LIST"])
    yield command("write-errors", """#event {WRITE ERROR} {#showme {bad[%0][%1]}}
#write
#write {café.map}
#write {missing/猫.tin}""",
                  ["bad[][INVALID FILE NAME]", "#SYNTAX: #WRITE <FILENAME> [FORCE]",
                   "bad[café.map][INVALID FILE EXTENSION]", "#WRITE {café.map}: USE {FORCE} TO OVERWRITE .map FILES.",
                   "bad[missing/猫.tin][FAILED TO OPEN]", "#ERROR: #WRITE: COULDN'T OPEN {missing/猫.tin} TO WRITE."],
                  ["command:write", "event:WRITE ERROR"], files={"café.map": "untouched\n"})
    yield command("reformat-missing", """#event {REFORMAT #ERROR: #TEXTIN {%s}: FILE NOT FOUND.} {#variable result {missing %s}}
#textin café
#unevent {REFORMAT #ERROR: #TEXTIN {%s}: FILE NOT FOUND.}
#textin café""", ["missing café", "#ERROR: #TEXTIN {café}: FILE NOT FOUND."],
                  ["command:textin", "command:unevent", "event:REFORMAT "])
    yield command("reformat-syntax", """#run probe
#ssl probe
#event {REFORMAT #SYNTAX: #RUN <NAME> <SHELL COMMAND>} {#variable result {missing command}}
#run
#ssl""", ["#SYNTAX: #RUN <NAME> <SHELL COMMAND>", "#SYNTAX: #SSL <NAME> <HOST> <PORT>",
          "missing command", "#SYNTAX: #SSL <NAME> <HOST> <PORT>"],
                  ["command:run", "command:ssl", "event:REFORMAT "])


def process_fixtures():
    for command_name in ("session", "ssl"):
        script = """#config {connect retry} 0
#event {SESSION TIMED OUT} {#if {%3 == @PORT@} {#gts #line log ev {timeout[%0][%1][%2]}}}
#event {SESSION DESTROYED} {#gts #line log ev {end[%0]}}
#""" + command_name + " probe {@HOST@} {@PORT@}\n" + DONE
        yield fixture(command_name + "-refused", script, suite="commands", driver="refused",
                      covers=["command:" + command_name, "event:SESSION TIMED OUT", "event:SESSION DESTROYED"],
                      stderr="", exact_files=True, file_bytes={"work/ev": "timeout[probe][127.0.0.1][]\nend[probe]\n"},
                      expect=["Connection refused", "#SESSION 'probe' FAILED TO CONNECT.", "#SESSION 'probe' TIMED OUT."])

    # #run reads a real child PTY. Check both callback arguments before
    # session destruction, including the final line if it lacks a newline.
    script = """#event {SESSION DESTROYED} {#gts #line log ev {end[%0]};#gts #delay {0.05} {#showme PARITY_DONE;#end}}
#event {RECEIVED LINE} {#gts #line log ev {line[%0][%1]}}
#run probe {cat in}"""
    for name, data, rows in (
        ("empty", b"", []),
        ("utf8", "café\n猫😀\r\n".encode(), [("café".encode(),) * 2, ("猫😀".encode(),) * 2]),
        ("ansi", b"\x1b[31mred\x1b[0m\nlast", [(b"\x1b[31mred\x1b[0m", b"red"), (b"last", b"last")]),
        ("invalid", b"\x80bad\n\xed\xa0\x80\n\xf0\x9f\n", [(row, row) for row in (b"\x80bad", b"\xed\xa0\x80", b"\xf0\x9f")]),
    ):
        log = b"".join(b"line[%s][%s]\n" % row for row in rows) + b"end[probe]\n"
        yield fixture("run-" + name, script, suite="commands", files={"in": {"hex": data.hex()}},
                      covers=["command:run", "event:RECEIVED LINE", "event:SESSION DESTROYED"],
                      stderr="", exact_files=True, file_bytes={"work/ev": {"hex": log.hex()}},
                      expect=["#TRYING TO LAUNCH 'probe' RUNNING 'cat in'.", "#SESSION 'probe' DIED.",
                              "#SESSION 'gts' ACTIVATED."])
