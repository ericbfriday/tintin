"""Screen output bytes, scrollback state, and reports from a 24x80 PTY."""

from case_helpers import DONE, fixture, script_fixture, steps_for_ready
from map_mouse_cases import map_mouse_fixtures

HIDE = "\x1b[?25l"
RESTORE = "\r\x1b[24;1H\x1b[?25h"


def screen_fixtures():
    rows = range(1, 25)
    for name, commands, controls in (
        ("cursor", ["cursor hide", "cursor bar", "cursor blink", "cursor steady",
                    "cursor underline", "cursor block", "cursor show"],
         "\x1b[?;25l\x1b[;6 q\x1b[?;12h\x1b[?;12l\x1b[;4 q\x1b[;2 q\x1b[?;25h"),
        ("window", ["blur", "focus", "fullscreen on", "fullscreen off", "maximize on",
                    "maximize horizontally", "maximize vertically", "maximize off",
                    "minimize on", "minimize off"],
         "\x1b[6t\x1b[5t\x1b[10;1t\x1b[10;0t\x1b[9;1t\x1b[9;3t\x1b[9;2t\x1b[9;0t\x1b[2t\x1b[1t"),
        ("geometry", ["move 30 50", "rescale 600 800", "resize 24 80", "scrollbar hide", "scrollbar show"],
         "\x1b[3;50;30t\x1b[4;600;800t\x1b[8;24;80t\x1b[?;30l\x1b[?;30h"),
        ("expressions", ["move {12.125} {2+4}", "move {5.5} {7.125}", "move {3*4} {11-2}"],
         "\x1b[3;6;12.125t\x1b[3;7.125;5.5t\x1b[3;9;12t"),
        ("titles", ["save both", "set title {café}", "set label {猫}", "load both"],
         "\x1b[22;0t\x1b]2;café\x07\x1b]1;猫\x07\x1b[23;0t"),
        ("queries", ["raise {screen desktop dimensions}", "raise {screen location}",
                     "raise {screen size}", "raise {screen dimensions}", "raise {screen minimized}"],
         "\x1b[15t\x1b[13t\x1b[18t\x1b[14;2t\x1b[11t"),
        ("print", ["print"], "".join(f"\x1b[{row}H{row:02d}" for row in rows)),
        ("dump", ["dump"], HIDE + "\x1b[2J" + "".join(f"\r\x1b[{row};1H" for row in rows) + RESTORE),
        ("clear", ["clear square 2 2 3 4"], HIDE + "\r\x1b[2;2H" + "\x1b[3X\x1b[B" * 2 + RESTORE),
        ("fill", ["fill scroll X"], HIDE + "".join(f"\r\x1b[{row};1H" + "X" * 80 for row in rows) + RESTORE),
    ):
        script = "\n".join("#screen " + command for command in commands)
        covers = sorted({"screen:" + command.split()[0].upper() for command in commands})
        yield script_fixture("screen-" + name, script, [], suite="display", controls=controls, covers=covers)

    yield script_fixture("screen-state", """#screen get rows r
#screen get cols c
#screen info save
#showme {size[$r][$c][$info[SCREEN][SCROLLMODE]]}""", ["size[24][80][0]"],
                         suite="display", covers=["command:screen", "screen:GET", "screen:INFO"])

    for command, output in (
        ("line 2 2 2 6", "\r\x1b[2;2H─────"),
        ("box 3 2 5 6", "\r\x1b[3;2H┌───┐\r\x1b[4;2H│\r\x1b[4;6H│\r\x1b[5;2H└───┘"),
        ("tile 2 2 4 6 {猫}", "\r\x1b[2;2H猫   \r\x1b[3;2H     \r\x1b[4;2H     "),
        ("bar 2 2 2 6 {50;100}", "\r\x1b[2;2H██▌  "),
        ("map 2 2 4 8", "\r\x1b[2;2H\x1b[0m       \r\x1b[3;2H\x1b[0m\x1b[0m \x1b[1;37m["
                        "\x1b[22;35m+\x1b[1;37m]   \r\x1b[4;2H\x1b[0;1;37m\x1b[0m       "),
    ):
        name = command.split()[0]
        setup = "#map create 100\n#map goto 1\n" if name == "map" else ""
        yield script_fixture("draw-" + name, setup + "#draw " + command, [], suite="display",
                             controls=HIDE + output + "\x1b[0m" + RESTORE, covers=["draw:" + name.upper()])


def region_fixtures():
    handlers = """#event {SCREEN SPLIT} {#line log events {split[%0][%1][%2][%3]}}
#event {SCREEN SPLIT FILL} {#line log events {fill[%0][%1][%2][%3]}}
#event {SCREEN UNSPLIT} {#line log events {unsplit}}
#event {VT100 SCROLL REGION} {#line log events {region[%0][%1][%2][%3]}}
"""
    events = ["event:SCREEN SPLIT", "event:SCREEN SPLIT FILL", "event:SCREEN UNSPLIT",
              "event:VT100 SCROLL REGION"]
    for name, commands, covers, log, controls in (
        ("swap", "#split 2 3\n#screen swap", ["screen:SWAP", "command:split", "command:unsplit"],
         "region[3][20][24][80]\nfill[3][1][20][80]\nsplit[3][1][20][80]\n"
         "region[3][4][24][80]\nfill[3][1][4][80]\nsplit[3][1][4][80]\n",
         ["\x1b[3;20r", "\x1b[3;4r"]),
        ("regions", "#screen scrollregion 2 1 20 80\n#screen inputregion 21 1 24 80\n#screen refresh",
         ["screen:SCROLLREGION", "screen:INPUTREGION", "screen:REFRESH"],
         "region[2][20][24][80]\nfill[2][1][20][80]\nsplit[2][1][20][80]\n",
         ["\x1b[2;20r", "\r\x1b[21;1H", "\r\x1b[24;1H\x1b[1G\x1b[80X"]),
    ):
        yield fixture("screen-" + name, handlers + commands + "\n#unsplit\n" + DONE, suite="display",
                      covers=events + covers, expect=controls, stderr="", counts={"#ERROR": 0, "#SYNTAX": 0},
                      exact_files=True, file_bytes={"work/events": log + "unsplit\n"})


def buffer_fixtures():
    yield script_fixture("buffer-search", """#buffer clear
#showme {first red}
#showme {blue}
#showme {last red}
#buffer find 1 {red} a
#buffer find -1 {red} b
#buffer find 9 {red} c
#showme {found[$a][$b][$c]}""", ["first red", "blue", "last red", "#BUFFER FIND: NO MATCHES FOUND.",
                                 "found[1][3][$c]"], suite="display", covers=["buffer:FIND"])

    yield script_fixture("buffer-grep", """#buffer clear
#showme {needle red}
#showme {blue}
#showme {needle café}
#grep {needle}""", ["needle red", "blue", "needle café", " GREPPING PAGE 1 FOR needle ".center(80, "#"),
                    "\x1b[0mneedle red\x1b[0m", "\x1b[0mneedle café\x1b[0m", "#" * 80],
                         suite="display", covers=["command:grep"])

    for mode in ("plain", "raw"):
        lines = ["αβ", "中", "café"]
        contents = "".join((line if mode == "plain" else f"\x1b[0m{line}\x1b[0m") + "\n" for line in lines)
        yield script_fixture("buffer-write-" + mode, f"""#config {{log mode}} {mode}
#buffer clear
#showme αβ
#showme 中
#showme café
#buffer write lines""", lines, suite="display", covers=["buffer:WRITE"], file_bytes={"work/lines": contents})

    yield fixture("buffer-navigation", """#buffer clear
#loop 1 30 i {#showme {L$i}}
#alias check {#buffer info save b;#line log out {[$b[BASE]][$b[LINE]][$b[USED]]}}
check
#buffer lock on
check
#buffer home
check
#buffer down 2
check
#buffer up 1
check
#buffer jump 15
check
#buffer refresh
check
#buffer lock off
check
#buffer home
#buffer end
check
""" + DONE, suite="display", stderr="", exact_files=True,
                  covers=["buffer:" + op for op in "INFO LOCK HOME DOWN UP JUMP REFRESH END".split()],
                  file_bytes={"work/out": "".join(f"[0][{line}][31]\n" for line in (-1, 30, 23, 25, 24, 15, 15, -1, -1))})


def terminal_report(name, reports, handlers, expected, *, setup="", covers=None):
    script = ""
    if setup:
        script += setup + "\n"
    for key, count in handlers:
        args = "".join(f"[%{n}]" for n in range(count))
        script += f"#event {{{key}}} {{#line log events {{{key}{args}}}}}\n"
    script += "#alias {parityquit} {" + DONE + "}\n#showme {PTY_READY}\n"
    return fixture("terminal-" + name, script, suite="display", driver="pty", exact_files=True,
                   steps=[steps_for_ready("terminal", b"PTY_READY\x1b[0m\r\n"),
                          ["type", reports.hex()], ["type", b"parityquit\r".hex()]],
                   covers=covers or ["event:" + key for key, _ in handlers],
                   file_bytes={"work/events": expected})


def report_fixtures():
    # The pinned input parser commits parameters on semicolons. The last
    # parameter before R is omitted, so a two-field report passes column 0.
    yield terminal_report("cursor-position", b"\x1b[12;34R\x1b[1;2R", [("CATCH VT100 CPR", 2)],
                          "CATCH VT100 CPR[12][0]\nCATCH VT100 CPR[1][0]\n",
                          setup="#event {VT100 CPR} {#nop}", covers=["event:VT100 CPR"])

    yield terminal_report("focus", b"\x1b[O\x1b[2t\x1b[1t\x1b[I", [("SCREEN FOCUS", 1), ("SCREEN MINIMIZED", 1)],
                          "SCREEN FOCUS[0]\nSCREEN MINIMIZED[1]\nSCREEN MINIMIZED[0]\nSCREEN FOCUS[1]\n")

    # Report character height and width before the pixel coordinates.
    yield terminal_report("geometry", b"\x1b[6;16;8t\x1b[3;80;32t\x1b[4;384;640t\x1b[5;1080;1920t"
                          b"\x1b[8;24;80t\x1b[9;67;240t\x1b[7t", [
                              ("SCREEN LOCATION", 4), ("SCREEN DIMENSIONS", 2), ("SCREEN DESKTOP DIMENSIONS", 2),
                              ("SCREEN SIZE", 2), ("SCREEN DESKTOP SIZE", 2), ("SCREEN REFRESH", 4),
                          ], """SCREEN LOCATION[2][10][32][80]
SCREEN DIMENSIONS[384][640]
SCREEN DESKTOP DIMENSIONS[1080][1920]
SCREEN SIZE[24][80]
SCREEN DESKTOP SIZE[67][240]
SCREEN REFRESH[24][80][1][1]
""")
    yield terminal_report("scrollbar", b"\x1b[2;8;9#d\x1b[65;5;7#e",
                          [("SCROLLBAR POSITION", 3), ("SCROLLBAR MOVE", 3)],
                          "SCROLLBAR POSITION[2][8][9]\nSCROLLBAR MOVE[65][5][7]\n",
                          setup="#event {CATCH SCROLLBAR POSITION} {#nop}\n#event {CATCH SCROLLBAR MOVE} {#nop}")

    # A screen event enables the CSI report parser for the mouse location reply.
    yield terminal_report("mouse-location", b"\x1b[6;16;8t\x1b[1;0;32;80&w", [("SCREEN MOUSE LOCATION", 9)],
                          "SCREEN MOUSE LOCATION[3][11][-22][-70][1][1][-16][-8][1]\n",
                          setup="#event {SCREEN FOCUS} {#nop}")

    buttons = ["PRESSED", "RELEASED", "SHORT-CLICKED", "DOUBLE-CLICKED", "TRIPLE-CLICKED"]
    yield terminal_report("gestures", b"\x1b[<0;7;5M\x1b[<0;7;5m" * 3 +
                          b"\x1b[<64;5;3M\x1b[<35;8;2M\x1b[<0;10;10M\x1b[<0;25;10m",
                          [(k + " MOUSE BUTTON ONE", 4) for k in buttons] +
                          [("SCROLLED MOUSE WHEEL UP", 4), ("MOVED MOUSE", 4), ("SWIPED", 4)],
                          """PRESSED MOUSE BUTTON ONE[5][7][-20][-74]
RELEASED MOUSE BUTTON ONE[5][7][-20][-74]
SHORT-CLICKED MOUSE BUTTON ONE[5][7][-20][-74]
PRESSED MOUSE BUTTON ONE[5][7][-20][-74]
DOUBLE-CLICKED MOUSE BUTTON ONE[5][7][-20][-74]
RELEASED MOUSE BUTTON ONE[5][7][-20][-74]
PRESSED MOUSE BUTTON ONE[5][7][-20][-74]
TRIPLE-CLICKED MOUSE BUTTON ONE[5][7][-20][-74]
RELEASED MOUSE BUTTON ONE[5][7][-20][-74]
SCROLLED MOUSE WHEEL UP[3][5][-22][-76]
MOVED MOUSE[2][8][-23][-73]
PRESSED MOUSE BUTTON ONE[10][10][-15][-71]
RELEASED MOUSE BUTTON ONE[10][25][-15][-56]
SWIPED[E][MOUSE BUTTON ONE][10][10]
""", setup="#config mouse on", covers=["event:" + key for key in (
        "PRESSED ", "RELEASED ", "SHORT-CLICKED", "DOUBLE-CLICKED ", "TRIPLE-CLICKED", "SCROLLED ", "MOVED ", "SWIPED")])

    # Limit each callback to the Unicode characters, excluding erase and quit.
    for name, keys, erase, expected in (
        ("utf8-keys", "猫é", b"\x7f\x7f",
         "key[171]\nchar[猫][29483][3][2]\ndone[29483][1][3]\n"
         "key[169]\nchar[é][233][2][1]\ndone[233][1][4]\n"),
        ("combining-keys", "e\u0301😀", b"\x15",
         "key[101]\nchar[e][101][1][1]\ndone[101][1][2]\n"
         "key[129]\nchar[\u0301][769][2][0]\ndone[769][1][2]\n"
         "key[128]\nchar[😀][128512][4][2]\ndone[128512][1][4]\n"),
    ):
        callbacks = {
            "RECEIVED KEYPRESS": "key[%1]",
            "RECEIVED INPUT CHARACTER": "char[%0][%1][%2][%3]",
            "PROCESSED KEYPRESS": "done[%1][%2][%3]",
        }
        setup = ["#config charset UTF-8"]
        for event, message in callbacks.items():
            handler = f"#event {{{event}}} {{#line log events {{{message}}}}}"
            setup.append(f"#line multishot {len(keys)} {{{handler}}}")
        yield terminal_report(name, keys.encode() + erase, [], expected, setup="\n".join(setup),
                              covers=["event:" + event for event in callbacks])


def drawing_fixtures():
    yield script_fixture("bell-controls", """#bell
#bell ring
#bell flash on
#bell flash off
#bell focus on
#bell focus off
#bell margin on
#bell margin off
#bell volume {2+4}""", [], suite="display", covers=["command:bell"],
                         controls="\a\a\x1b[?1042h\x1b[?1042l\x1b[?1043h\x1b[?1043l\x1b[?44h\x1b[?44l\x1b[ 6t")
    yield script_fixture("bell-invalid", "#bell volume NO\n#bell flash no\n#bell unknown",
                         ["#SYNTAX: #BELL VOLUME {1-8}", "#SYNTAX: #BELL FLASH {ON|OFF}",
                          "#SYNTAX: #BELL {FLASH|FOCUS|MARGIN|RING|VOLUME} {ARGUMENT}"],
                         suite="display", covers=["command:bell"])

    for flags, glyph in (("top left", "┌"), ("top right", "┐"), ("bottom left", "└"),
                         ("bottom right", "┘"), ("ascii top right", "+")):
        yield script_fixture("draw-corner-" + flags.replace(" ", "-"), f"#draw {flags} corner 2 3 2 3",
                             [], suite="display", covers=["draw:CORNER"],
                             controls=HIDE + "\r\x1b[2;3H" + glyph + "\x1b[0m" + RESTORE)
    for side, output in (("top", "\r\x1b[2;3H┌────┐"), ("bottom", "\r\x1b[4;3H└────┘"),
                         ("left", "\r\x1b[2;3H│\r\x1b[3;3H│\r\x1b[4;3H│"),
                         ("right", "\r\x1b[2;8H│\r\x1b[3;8H│\r\x1b[4;8H│")):
        yield script_fixture("draw-side-" + side, f"#draw {side} side 2 3 4 8", [], suite="display",
                             covers=["draw:SIDE"], controls=HIDE + output + "\x1b[0m" + RESTORE)

    # Seven columns of scrollback. Each CJK character occupies two cells.
    lines = ["\x1b[0m" + text + "\x1b[0m" for text in ("ONE", "猫", "三")]
    output = "".join(line + "\n" for line in lines) + HIDE
    output += "\x1b[0m[3] (3) ({}" + "".join("{" + line + "}" for line in lines) + ")\x1b[0m\n"
    output += "\r\x1b[2;3H" + lines[0] + "    "
    output += "\r\x1b[3;3H\x1b[0m" + lines[1] + "     "
    output += "\r\x1b[4;3H\x1b[0m" + lines[2] + "     "
    yield script_fixture("draw-buffer", "#showme ONE\n#showme 猫\n#showme 三\n#draw buffer 2 3 4 9",
                         [], suite="display", covers=["draw:BUFFER"], controls=output + "\x1b[0m" + RESTORE)


def rain_case(name, legend, second, third, setup=""):
    # At seed 42 the four columns start at offsets 0, 0, 1, 0. Three
    # briefly show a preview before recording their first character.
    def frame(symbols):
        rows = (2, 2, 3, 2)
        body = b"".join(f"\r\x1b[{row};{col}H".encode() + glyph
                        for col, (row, glyph) in enumerate(zip(rows, symbols), 3))
        return HIDE.encode() + body + ("\x1b[0m" + RESTORE).encode()

    source = (b"#loop 1 3 i {#draw rain 2 3 4 6 rain 100 100 {" + legend +
              b"};#line log state {[$i][$rain[]]}}\n")
    state = (b"[1][{}{}{ }{}]\n[2][{}{}{ " + second[2] + b"}{}]\n[3][{" + third[0] +
             b"}{" + third[1] + b"}{ " + third[2] + b"}{" + third[3] + b"}]\n")
    return script_fixture("draw-rain-" + name, "#config {random seed} 42\n" + setup + "\n#read rain.tin",
                          [], suite="display", covers=["draw:RAIN"], files={"rain.tin": {"hex": source.hex()}},
                          controls=frame([]) + frame(second) + frame(third), file_bytes={"work/state": {"hex": state.hex()}})


def rain_fixtures():
    for name, legend, preview, stored, setup in (
        ("mixed", "Aλ猫😀", "😀😀猫λ", "A猫猫A", ""),
        ("default", "", "ｼﾋ8ﾑ", "ﾛｹ8ﾅ", ""),
        ("braille", "", "⢂⢊⡈⡎", "⠱⠃⡈⠊", "#config {screen reader} on"),
        ("scalar", "猫", "猫猫猫猫", "猫猫猫猫", "#variable rain plain"),
        # Only the first 400 symbols are eligible, independent of byte length.
        ("limit", "".join(chr(0x4e00 + i) for i in range(401)), "亇亏伒乵", "乨亢伒仸", ""),
    ):
        yield rain_case(name, legend.encode(), [s.encode() for s in preview], [s.encode() for s in stored], setup)

    # Drawing more columns than the initial variable list capacity forces
    # the renderer to keep using the live list after it grows.
    wide = "".join(f"\r\x1b[2;{col}H猫" for col in range(3, 23))
    yield script_fixture("draw-rain-grow", """#config {random seed} 42
#loop 1 2 i {#draw rain 2 3 2 22 rain 100 100 {猫};#line log state {$rain[]}}""",
                         [], suite="display", covers=["draw:RAIN"],
                         controls=HIDE + "\x1b[0m" + RESTORE + HIDE + wide + "\x1b[0m" + RESTORE,
                         file_bytes={"work/state": "{}" * 20 + "\n" + "{猫}" * 20 + "\n"})

    frames = ["", "\r\x1b[2;3Hλ\r\x1b[3;4Hλ", "\r\x1b[2;3Hλ\r\x1b[3;4H😀",
              "\r\x1b[3;3H猫\r\x1b[4;4H猫", "\r\x1b[2;3H\r\x1b[3;3H猫\r\x1b[3;4H😀\r\x1b[4;4H猫",
              "\r\x1b[4;3H猫\r\x1b[5;4H猫"]
    yield script_fixture("draw-rain-falling", """#config {random seed} 42
#loop 1 6 i {#draw rain 2 3 11 4 rain 100 1 {猫λ😀};#line log state {$rain[]}}""",
                         [], suite="display", covers=["draw:RAIN"],
                         controls="".join(HIDE + frame + "\x1b[0m" + RESTORE for frame in frames),
                         file_bytes={"work/state": "{}{ }\n" * 2 + "{λ}{ 😀}\n" * 2 + "{λ猫}{ 😀猫}\n" * 2})

    # The order in which C evaluates the random RGB channels varies by
    # compiler. Compare the full stream on the same host and independently
    # check the bright head, symmetric trail color and every stored frame.
    yield fixture("draw-rain-color", """#config {random seed} 42
#loop 1 7 i {#draw green rain 2 3 11 4 rain 100 1 {猫λ😀};#line log state {$rain[]}}
""" + DONE, suite="display", covers=["draw:RAIN"], exact_files=True,
                  expect=["\x1b[22;38;5;231mλ", "\x1b[22;38;5;77mλ", "\x1b[22;38;5;231m😀"],
                  file_bytes={"work/state": "{}{ }\n" * 2 + "{λ}{ 😀}\n" * 2 + "{λ猫}{ 😀猫}\n" * 2 +
                              "{λ猫😀}{ 😀猫猫}\n"})

    # An exhausted one-cell trail clears the display twice, resets its
    # stored value, and starts again on the next cycle.
    controls = ""
    state = ""
    for i in range(1, 21):
        glyph = "" if i in (1, 19) else " " if i in (17, 18) else "猫"
        controls += HIDE + ("\r\x1b[2;3H" + glyph if glyph else "") + "\x1b[0m" + RESTORE
        state += f"[{i}]" + ("[{}]\n" if i in (1, 18, 19) else "[{猫}]\n")
    yield script_fixture("draw-rain-restart", """#config {random seed} 42
#loop 1 20 i {#draw rain 2 3 2 3 rain 100 100 {猫};#line log state {[$i][$rain[]]}}""",
                         [], suite="display", covers=["draw:RAIN"], controls=controls, file_bytes={"work/state": state})
    error = "\x1b[0m#SYNTAX: #DRAW <COLOR> RAIN 2 3 4 6 <VARIABLE> [SPAWN] [FADE] [LEGEND]\x1b[0m\n"
    yield script_fixture("draw-rain-invalid", "#draw rain 2 3 4 6", [], suite="display", covers=["draw:RAIN"],
                         controls=HIDE + error + "\x1b[0m" + RESTORE)


def rain_regressions():
    # Each malformed byte is a single choice. A following valid character
    # must stay intact, both on screen and in the persistent column list.
    for name, symbols, indices in (
        ("stray", [b"\x80"], "00000000"),
        ("overlong", [b"\xc0", b"\xaf"], "11010000"),
        ("surrogate", [b"\xed", b"\xa0", b"\x80"], "22000200"),
        ("range", [b"\xf4", b"\x90", b"\x80", b"\x80"], "33210220"),
        ("interrupted", [b"\xf0", b"\x9f", "猫".encode()], "22000200"),
    ):
        expected = [symbols[int(i)] for i in indices]
        yield rain_case(name, b"".join(symbols), expected[:4], expected[4:])


def display_fixtures():
    yield from drawing_fixtures()
    yield from rain_fixtures()
    yield from screen_fixtures()
    yield from region_fixtures()
    yield from buffer_fixtures()
    yield from report_fixtures()
    yield from map_mouse_fixtures()
