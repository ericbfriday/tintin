"""VT map input after the renderer has published a complete room grid."""

from case_helpers import DONE, fixture, steps_for_ready


def mouse(x, y, button=35, end="M"):
    return f"\x1b[<{button};{x};{y}{end}".encode()


def typed(data):
    return ["type", data.hex()]


UPDATED = b"MAP_READY\x1b[0m\r\n"
MOVE = ["MAP REGION MOVED MOUSE", "MAP MOVED MOUSE", "MAP ROOM MOVED MOUSE"]
MOVE_KEYS = ["MAP REGION ", "MAP MOVED ", "MAP ROOM "]


def map_case(name, reports, events, expected, keys, *, mode="", cells=None, setup="", after=(), files=None):
    script = """#config mouse on
#config charset UTF-8
#event {SCREEN FOCUS} {#nop}
#map create 100
#map goto 1
#map dig n 2
#map dig e 3
#map dig w 4
#map dig s 5
""" + mode + """
#map offset 2 4 16 33
#map flag vtmap on
#event {MAP UPDATED VTMAP} {#line log events updated;#showme {MAP_READY}}
"""
    for event in events:
        args = "[%0][%1][%2][%3]" if event.startswith("LONG-") else "[%0][%1][%2][%3][%4][%5]"
        script += f"#event {{{event}}} {{#line log events {{{event}{args}}}}}\n"
    script += setup + "\n#alias done {" + DONE + "}\n#map update"
    return fixture("vtmap-" + name, script, suite="display", driver="pty", exact_files=True,
                   steps=[steps_for_ready("terminal", UPDATED), ["screen", ["grid", UPDATED.hex()]],
                          typed(reports), *after, typed(b"done\r")],
                   raw_pty=["grid"], screen_cells={"grid": cells or [[4, 17, "+"], [3, 17, "|"]]},
                   file_bytes={"work/events": "updated\n" + expected, **(files or {})},
                   counts={"#ERROR": 0, "#SYNTAX": 0},
                   covers=["event:MAP UPDATED VTMAP"] + ["event:" + key for key in keys])


def moved(x, y, room, part):
    # Region sees all cells. A room additionally reports its id and exit
    # before the room-specific callback gets the original coordinates.
    tail = f"[{y - 25}][{x - 81}][{room}][{part}]\n"
    position = f"[{y}][{x}]" + tail
    log = MOVE[0] + position
    if room:
        log += MOVE[1] + f"[{room}][{part}]" + tail + MOVE[2] + position
    return log


def map_mouse_fixtures():
    # Screen snapshots use zero-based coordinates. SGR reports below are
    # one-based and refer to the hit regions in the pinned map renderer.
    for name, mode, x, y, dx, dy, part, cells in (
        ("ascii", "", 18, 6, 6, 3, "RC", [[4, 17, "+"], [3, 17, "|"]]),
        ("unicode", "unicodegraphics on", 17, 9, 5, 2, "RC", [[7, 16, "‒"], [6, 16, "↑"], [8, 16, "↓"]]),
        ("blocks", "blockgraphics on", 16, 8, 5, 2, "", [[4, 15, "╔"], [5, 17, "╝"]]),
        ("mudfont", "mudfont on", 18, 8, 2, 1, "", [[5, 17, "⠰"], [5, 18, "⠆"]]),
        ("plain", "ascii off", 18, 8, 1, 1, "", [[5, 17, "⭑"], [6, 17, "‒"]]),
    ):
        rooms = [(x, y, 1), (x, y - dy, 2), (x + dx, y, 3), (x - dx, y, 4),
                 (x, y + dy, 5), (x + dx, y + dy, 0)]
        yield map_case(name, b"\x1b[6;16;8t" + b"".join(mouse(col, row) for col, row, _ in rooms),
                       MOVE, "".join(moved(col, row, room, part) for col, row, room in rooms),
                       MOVE_KEYS, mode="#map flag " + mode if mode else "", cells=cells)

    # The complete 6 by 3 ASCII tile includes stairs, diagonals and both
    # halves of the east connector. Reports outside the map must be silent.
    tile = ("nw 2 n u ne 6", "w RL RC RR e e", "sw d s 16 se 18")
    parts = [(16 + x, 5 + y, part) for y, row in enumerate(tile) for x, part in enumerate(row.split())]
    outside = mouse(1, 6) + mouse(40, 6) + mouse(18, 1) + mouse(18, 20)
    yield map_case("tile", outside + b"".join(mouse(x, y) for x, y, _ in parts), MOVE,
                   "".join(moved(x, y, 1, part) for x, y, part in parts), MOVE_KEYS)

    yield map_case("recenter", mouse(18, 6) + b"go\r", MOVE,
                   moved(18, 6, 1, "RC") + "updated\n" + moved(18, 6, 2, "RC") + moved(18, 9, 0, "RC"),
                   MOVE_KEYS, setup="#alias go {#map goto 2}", files={"home/.tintin/history.txt": "go\n"},
                   after=[steps_for_ready("terminal", UPDATED), typed(mouse(18, 6) + mouse(18, 9))])

    for name, reports, results, mode in (
        ("location", [(80, 136), (80, 184), (32, 32)], [(6, 18, "RC", 1), (6, 24, "RC", 3)], ""),
        ("half-cell", [(112, 128), (120, 128), (128, 128), (136, 128)],
         [(8, 17, "s", 2), (8, 17, "n", 1), (9, 17, "RC", 1), (9, 17, "RC", 1)],
         "#map flag unicodegraphics on"),
    ):
        data = b"\x1b[6;16;8t" + b"".join(f"\x1b[1;0;{h};{w}&w".encode() for h, w in reports)
        log = "".join(f"MAP MOUSE LOCATION[{y}][{x}][{part}][{y-25}][{x-81}][{room}]\n"
                      for y, x, part, room in results)
        yield map_case(name, data, ["MAP MOUSE LOCATION"], log, ["MAP MOUSE LOCATION"],
                       mode=mode, cells=[[6, 16, "↑"]] if mode else None)

    center = "[1][RC][-19][-63][1][RC]\n"
    for name, action, buttons in (
        ("wheel", "SCROLLED", [(64, "MOUSE WHEEL UP"), (65, "MOUSE WHEEL DOWN"),
                                (66, "MOUSE WHEEL LEFT"), (67, "MOUSE WHEEL RIGHT")]),
        ("modifiers", "PRESSED", [(1, "MOUSE BUTTON TWO"), (2, "MOUSE BUTTON THREE"),
                                   (4, "SHIFT MOUSE BUTTON ONE"), (8, "ALT MOUSE BUTTON ONE"),
                                   (16, "CTRL MOUSE BUTTON ONE"), (28, "CTRL ALT SHIFT MOUSE BUTTON ONE")]),
    ):
        events = [f"MAP {action} {button}" for _, button in buttons]
        yield map_case(name, b"".join(mouse(18, 6, code) for code, _ in buttons), events,
                       "".join(event + center for event in events), ["MAP " + action + " "])

    press, release = mouse(18, 6, 0), mouse(18, 6, 0, "m")
    actions = ["PRESSED", "RELEASED", "SHORT-CLICKED", "DOUBLE-CLICKED", "TRIPLE-CLICKED"]
    events = ["MAP " + action + " MOUSE BUTTON ONE" for action in actions]
    yield map_case("clicks", (press + release) * 3, events,
                   "".join(events[i] + center for i in (0, 1, 2, 0, 3, 1, 0, 4, 1)),
                   ["MAP " + action + " " for action in actions])
    # Start the timer inside the press callback so process startup and PTY
    # scheduling cannot shorten the required half-second hold.
    yield map_case("hold", press, ["LONG-CLICKED MOUSE BUTTON ONE", "MAP LONG-CLICKED MOUSE BUTTON ONE"],
                   "LONG-CLICKED MOUSE BUTTON ONE[6][18][-19][-63]\nMAP LONG-CLICKED MOUSE BUTTON ONE" + center,
                   ["LONG-CLICKED ", "MAP LONG-CLICKED "],
                   setup="#event {PRESSED MOUSE BUTTON ONE} {#delay 0.65 {#showme HELD}}",
                   after=[steps_for_ready("terminal", b"HELD\x1b[0m\r\n"), typed(release)])
