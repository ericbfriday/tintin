"""Small, deterministic room graphs with observable state and event order."""

from case_helpers import DONE, fixture, script_fixture

ONE_WAY = "#map create 100\n#map goto 1\n#map dig n 2\n"
PAIRED = ONE_WAY + "#map at 2 {#map link s 1}\n"


def graph(name, commands, body, lines, *, setup=ONE_WAY, events=(), **kwargs):
    covers = ["map:" + command for command in commands.split()]
    handlers = ""
    for event, arity in events:
        covers.append("event:MAP " + event)
        args = "".join(f"[%{i}]" for i in range(arity))
        handlers += f"#event {{MAP {event}}} {{#showme {{{event}{args}}}}}\n"
    return script_fixture("mapper-" + name, handlers + setup + body, lines, suite="mapper",
                          covers=covers, **kwargs)


def mapper_fixtures():
    yield graph("edit-events", "UNLINK LINK DELETE", """#map unlink n both
#map link n 2 both
#map delete n""", [
        "CREATE ROOM[1]", "CREATE ROOM[2]", "CREATE EXIT[1][n][n][2]",
        "DELETE EXIT[1][n][n][2]", "CREATE EXIT[1][n][n][2]", "CREATE EXIT[2][s][s][1]",
        "DELETE ROOM[2]", "DELETE EXIT[2][s][s][1]", "DELETE EXIT[1][n][n][2]",
    ], events=[("CREATE ROOM", 1), ("DELETE ROOM", 1), ("CREATE EXIT", 4), ("DELETE EXIT", 4)])

    # No backlink. Moving south after returning creates a new room.
    yield graph("reenter", "MOVE LEAVE RETURN", """#map move n
#map leave
#map return
#map move s""", [
        "ENTER MAP[1]", "ENTER ROOM[1][0][]", "FOLLOW MAP[1][2][n][1]",
        "EXIT ROOM[1][2][n]", "ENTER ROOM[2][1][n]", "EXIT MAP[0]", "ENTER MAP[2]",
        "ENTER ROOM[2][0][n]", "EXIT ROOM[2][3][s]", "ENTER ROOM[3][2][s]",
    ], events=[("ENTER MAP", 1), ("EXIT MAP", 1), ("ENTER ROOM", 3),
               ("EXIT ROOM", 3), ("FOLLOW MAP", 4)])

    yield graph("room-fields", "NAME SET AT GET", """#map name {Café}
#map set roomarea {South}
#map at 2 {#map set roomname {庭};#map get roomvnum there}
#map get all r
#showme {room[$r[name]][$r[area]][$r[vnum]][$there]}
#map get roomname other 2
#showme {other[$other]}""", ["room[Café][South][1][2]", "other[庭]"])

    yield graph("exit-fields", "EXIT ENTRANCE EXITFLAG", """#map exit n command {go north}
#map exit n setdata {locked}
#map exit n getdata raw
#map exit n save e
#map entrance n save back
#showme {out[$e[command]][$e[name]][$e[destination]][$raw]}
#showme {back[$back[command]][$back[destination]]}
#map exitflag n hide on
#map exitflag n hide get a
#map exitflag n hide off
#map exitflag n hide get b
#showme {hide[$a][$b]}""", ["out[go north][n][2][locked]", "back[s][1]", "hide[1][0]"],
                setup=PAIRED)

    yield graph("resize", "FLAG RESIZE INFO", """#map flag static on
#map resize 200
#map info save
#showme {map[$info[MAP][ROOMS]][$info[MAP][ROOMS_MAX]][$info[MAP][EXITS]][$info[MAP][FLAGS][STATIC]]}""",
                ["map[2][200][1][1]"])

    for name, setup, lines in (
        ("paired", PAIRED, ["next[3][2]"]),
        ("one-way", ONE_WAY, ["#MAP UNINSERT: UNABLE TO FIND BACKLINK EXIT.", "next[3][3]"]),
    ):
        yield graph("insert-" + name, "INSERT UNINSERT", """#map insert n
#map exit n save a
#map uninsert n
#map exit n save b
#showme {next[$a[destination]][$b[destination]]}""", lines, setup=setup)

    yield graph("renumber", "VNUM", """#map move n
#map vnum 42
#map get roomvnum r
#map move s
#map exit n save e
#showme {changed[$r][$e[destination]]}""", ["#MAP VNUM: MOVED ROOM 2 TO 42.", "changed[42][42]"],
                setup=PAIRED)

    yield graph("coordinates", "LIST JUMP UNDO", """#map at 2 {#map dig e 3}
#map list {variable} {r}
#showme {pos[$r[3][distance]][$r[3][x]][$r[3][y]][$r[3][z]]}
#map jump {1 1 0}
#map get roomvnum a
#map undo
#map get roomvnum b
#showme {jump[$a][$b]}""", ["pos[5.000][1][1][0]", "jump[3][1]"], setup=PAIRED)

    yield graph("weighted-diamond", "FIND EXIT", """#map at 2 {#map dig e 3}
#map dig e 4
#map at 4 {#map link n 3}
#map exit n weight 10
#map find 3
#path save forwards a
#path save backwards ar
#map exit e weight 25
#map find 3
#path save forwards b
#path save backwards br
#showme {choice[$a][$ar][$b][$br]}""", ["choice[e;n][s;w][n;e][w;s]"])

    yield graph("explore", "EXPLORE", """#map at 2 {#map dig n 3}
#map explore n
#path save forwards f
#showme {explore[$f]}""", ["explore[n]"])

    for command, target, direction in (("run", "3", "e"), ("travel", "n", "n")):
        yield graph(command, command.upper(), f"""#event {{CATCH SEND OUTPUT}} {{#line log moves {{%0}}}}
#event {{END OF RUN}} {{#showme {{ran}}}}
#map at 2 {{#map dig {direction} 3}}
#map {command} {target}
#path get position p
#showme {{index[$p]}}""", ["ran", "index[3]"], setup=PAIRED,
                    file_bytes={"work/moves": f"n\r\n\n{direction}\r\n\n"})

    yield graph("global", "GLOBAL", """#map at 2 {#map dig e 3}
#map global 2
#map move e
#map get roomvnum a
#showme {global[$a]}""", ["FOLLOW GLOBAL[1][3][e][1]", "global[3]"],
                setup=PAIRED, events=[("FOLLOW GLOBAL", 4)])

    yield graph("landmark", "LANDMARK UNLANDMARK", """#map landmark garden 2
#map goto garden
#map get roomvnum a
#map goto 1
#line verbose {#map unlandmark garden}
#line verbose {#map goto garden}
#map get roomvnum b
#showme {landmark[$a][$b]}""", ["#OK: {garden} IS NO LONGER A LANDMARK.",
                                "#MAP GOTO: COULDN'T FIND ROOM OR EXIT {garden}.", "landmark[2][1]"])

    yield graph("terrain", "TERRAIN UNTERRAIN", """#line verbose {#map terrain grove G}
#map set roomterrain grove
#map get roomterrain terrain
#showme {terrain[$terrain]}
#line verbose {#map unterrain grove}""", ["#OK: TERRAIN {grove} HAS BEEN SET TO {G} {}.",
                                         "terrain[grove]", "#OK: {grove} IS NO LONGER A TERRAIN."])

    yield graph("viewport", "CENTER COLOR OFFSET", """#line verbose {#map center 1 2 0}
#line verbose {#map color room red}
#line verbose {#map offset 2 3 4 5}""", ["#MAP CENTER SET TO {1} {2} {0}.",
                                       "#MAP COLOR: {ROOMS} SET TO {red}.",
                                       "#MAP OFFSET: SQUARE {2, 3, 4, 5} ROWS {2} COLS {2}"])

    yield graph("color-reset", "COLOR MAP", """#map color room red
#map color user green
#map map 3 7 list r
#showme {custom[$r[2]]}
#map color user reset
#map map 3 7 list r
#showme {partial[$r[2]]}
#map color reset
#map map 3 7 list r
#showme {default[$r[2]]}""", [
        "custom[\x1b[0m \x1b[22;38;5;124m[\x1b[22;38;5;34m+\x1b[22;38;5;124m]  ]",
        "partial[\x1b[0m \x1b[22;38;5;124m[\x1b[22;35m+\x1b[22;38;5;124m]  ]",
        "default[\x1b[0m \x1b[1;37m[\x1b[22;35m+\x1b[1;37m]  ]",
    ], setup="#map create 100\n#map goto 1\n")

    yield graph("render", "LEGEND MAP UPDATE", """#map legend 1 X
#map legend 1
#line verbose {#map update}
#map map 3 7 list result
#showme {size[&result[]][$result[2]]}""", [
        " [ASCII NESW LINE       ] [N                   ] [  1] [            X ] [ X ]",
        "#MAP UPDATE: VTMAP FLAG NOT SET.",
        "size[3][\x1b[0m \x1b[1;37m[\x1b[22;35m+\x1b[1;37m]  ]",
    ])

    yield graph("undo-stack", "DEBUG", "#map debug undo", [
        "max spatial grid x: 255", "max spatial grid y: 101", "     max undo size: 2",
        "           in room: 1", "           at room: 0", "         last room: 0",
        "             stamp: 1", "            length: 0.000000", "          nofollow: 0",
        "    1     0 1", "    2     1 6",
    ])

    yield fixture("mapper-sync", ONE_WAY + """#map name Old
#map at 2 {#map name 庭}
#map write world.map
#map delete n
#map name New
#map sync world.map
#map goto 1
#map get roomname a
#map get roomname b 2
#map info save
#showme {sync[$a][$b][$info[MAP][ROOMS]][$info[MAP][EXITS]]}
""" + DONE, suite="mapper", covers=["map:SYNC"], once=["sync[New][庭][2][1]"],
                  map_rooms={"work/world.map": [1, 2]}, map_exits={"work/world.map": [2]})
