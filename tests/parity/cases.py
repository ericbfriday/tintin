"""Versioned fixtures and bounded stateful generators for the parity runner."""

from functools import cache
from pathlib import Path
import random
import re
import subprocess
import zlib

from case_helpers import DONE, fixture, script_fixture, steps_for_ready
from chat_cases import chat_peer_fixtures
from calendar_cases import calendar_fixtures
from command_cases import command_fixtures
from daemon_cases import daemon_fixtures
from output_cases import output_fixtures
from display_cases import display_fixtures
from mapper_cases import mapper_fixtures
from port_cases import port_fixtures
from protocol_cases import protocol_fixtures, subnegotiation, telnet_fixture
from terminal_cases import terminal_fixtures

TESTS = Path(__file__).resolve().parents[1]
MODEL_VERSION = 2
SEEDS = (23, 62, 973, 2026)
LEGACY = {
    "smoke_test": ["SMOKE TEST STARTING...", "SMOKE TEST SUCCESS"],
    "list_test": ["LIST 1: a ; b ; c", "LIST 2 SIZE: 13", "LIST REFINE: 2,20,2"],
    "sort_test": ["NUM256 OK", "NUMREV OK", "NUMSORT OK", "NUM40 OK", "NUMDUP OK",
                  "NUMTINY OK", "STR64 OK"],
    "string_regression": ["FORMAT 1: '     hello'", "FORMAT 2: 'world     '", "FORMAT 5: 'tru'"],
    "variadic_test": ["VARIADIC FORMAT: value+42", "VARIADIC EVENT OK", "VARIADIC DELAY OK"],
    "parse_test": ["UNKNOWN TINTIN COMMAND 'connect'", "LAST RETURN: LFP"],
    "vt102_test": ["VT102 STRLEN: 13", "VT102 CSILEN: 5", "VT102 OSCLEN: 8"],
    "trigger_mask_test": ["MASK ACTION RAW OK", "MASK ACTION CAPTURE OK", "MASK GAG DONE", "SUBBED word"],
    "ignore_flush_test": ["IGN BASE OK", "IGN EVENT RESTORE OK", "FLUSH BATCHED OK", "FLUSH PULSE OK"],
    "math_format_test": ["FORMAT_SURVIVED", "DIV[0]", "MATCH_OK", "TIME[90]"],
    "event_chunk10_test": ["+ [RECEIVED INPUT", "- [RECEIVED INPUT"],
    "buffer_clear_test": ["CLEAR1: b=", "CLEAR2: t=", "e=[]"],
    "list_variable_test": ["TAB SIMPLE: {a}{b}{c} {a}{b}{c} 3", "ADD NOVALUE: {x}{y} 2"],
}


def legacy_fixtures():
    for name, checks in LEGACY.items():
        script = (TESTS / (name + ".tin")).read_text()
        script, replacements = re.subn(r"(?<!\w)#end\b", DONE, script)
        if replacements != 1:
            raise ValueError(f"expected one #end in {name}")
        yield fixture(name.replace("_", "-"), script, expect=checks)


def tcp(id_, script, steps, expect, *, host="127.0.0.1", **kwargs):
    kwargs.setdefault("once", expect)
    return fixture(id_, script, suite="network", driver="tcp", steps=steps, expect=expect,
                   host=host, **kwargs)


# Match complete command names so e.g. ELSEIF cannot satisfy ELSE. The other
# articles have no matching signature and use a distinctive body fragment.
HELP_COMMANDS = """
ACTION ALIAS ALL BELL BREAK BUFFER BUTTON CASE CAT CHAT CLASS COMMANDS
CONTINUE CR DAEMON DEBUG DEFAULT DELAY DRAW ECHO EDIT ELSE ELSEIF END
EVENT FOREACH FUNCTION GAG GREP HELP HIGHLIGHT HISTORY IF IGNORE INFO
KILL LINE LIST LOCAL LOG LOOP MACRO MAP MATH MESSAGE NOP PARSE PATH PATHDIR
PORT PROMPT READ REGEXP REPLACE RETURN RUN SCAN SCREEN SCRIPT SEND SESSION SHOWME SNOOP SPLIT
SSL SUBSTITUTE SWITCH SYSTEM TAB TEXTIN TICKER VARIABLE WHILE WRITE ZAP
""".split()
HELP_ARTICLES = {
    "CHARACTERS": "following special characters",
    "COLORS": "VT100 code",
    "CONFIG": "configure various settings",
    "COORDINATES": "When the 0,0 coordinate",
    "CURSOR": "Typing #cursor",
    "EDITING": "cursor backward word",
    "ESCAPE CODES": "use the escape character",
    "FORMAT": "C's sprintf",
    "GREETING": "T I N T I N + +   2.02.62b",
    "INDEX": "████████┐██████┐",
    "INTRODUCTION": "introduction to using TinTin++",
    "KEYPAD": "When TinTin++ starts up",
    "LISTS": "different types of lists",
    "MAPPING": "powerful automapper",
    "MATHEMATICS": "Number operations",
    "METRIC SYSTEM": "1K, 1M, 1m",
    "MOUSE": "xterm mouse tracking",
    "MSDP": "Mud Server Data Protocol",
    "MSLP": "Mud Server Link Protocol",
    "PCRE": "regular expression, regex",
    "REPEAT": "repeat the same command multiple times",
    "SCREEN READER": "Screen reader mode",
    "SESSIONNAME": "[sessionname]",
    "SPEEDWALK": "SPEEDWALK V1",
    "STATEMENTS": "knows the following statements",
    "SUBSTITUTIONS": "will perform various types",
    "SUSPEND": "#cursor suspend",
    "TIME": "%t format specifier",
    "TRIGGERS": "All available triggers",
}


def help_fixtures():
    anchors = dict(HELP_ARTICLES)
    # Include the header so a command mentioned in an example cannot match.
    header = "\x1b[24;1H\x1b[1;37mCommand\x1b[22;37m: #"
    aliases = {"REGEXP": "regex", "SHOWME": "show"}
    for topic in HELP_COMMANDS:
        end = "\n" if topic in ("BREAK", "CONTINUE", "CR", "MAP") else " "
        anchors[topic] = header + aliases.get(topic, topic.lower()) + end
    for topic, anchor in sorted(anchors.items()):
        footer = "Igor van den Hoven" if topic == "GREETING" else "\x1b[1;37mRelated"
        yield fixture("help-" + topic.lower().replace(" ", "-"), f"#help {{{topic}}}\n" + DONE,
                      suite="help", help_topic=topic, expect=[anchor, footer], stderr="", exact_files=True)


def negotiation_cases(*, high_bits=False):
    # A signed 1 << 31 in the C client's bitmap is undefined. Exercise those
    # slots in maintained_regressions, outside the differential oracle.
    groups = ([range(31, 256, 32)] if high_bits else
              [range(start, start + 31) for start in range(0, 256, 32)])
    supported = {1, 3, 24, 25, 31, 32, 39, 42, 86, 88}
    will, wont, do, dont = 251, 252, 253, 254
    for name, offer, reset, accept, refuse in (("will", will, wont, do, dont),
                                               ("do", do, dont, will, wont)):
        for options in groups:
            payload, replies = bytearray(), bytearray()
            for option in options:
                for verb in (offer, offer, reset, offer):
                    payload.extend([255, verb, option])
                answer = bytes([255, accept if option in supported else refuse, option])
                if offer == will and option == 70:
                    continue  # MSSP announcements are silent.
                if offer == will and option in (86, 87, 88):
                    # With compression disabled every offer gets a refusal.
                    replies.extend(bytes([255, dont, option]) * 3)
                elif offer == do and option == 87:
                    replies.extend(answer)  # MCCP3's DONT handler keeps the bit set.
                elif offer == do and option == 31:
                    size = subnegotiation(31, b"\x00\x50\x00\x18")
                    replies.extend(answer + size + size + answer + size)
                else:
                    replies.extend(answer * 2)
            group = "high-bits" if high_bits else str(options.start)
            yield telnet_fixture(f"{name}-{group}", payload, replies, options,
                                 setup="#config {mccp} {off}")


def telnet_fixtures():
    yield from negotiation_cases()
    yield from protocol_fixtures()
    controls = b"".join(bytes([255, command]) for command in range(241, 249))
    yield telnet_fixture("controls", b"LEFT" + controls + b"RIGHT\r\n", b"", [],
                         events=["LEFTRIGHT"])
    yield telnet_fixture("prompts", b"\xff\xf9\xff\xef", b"", [],
                         setup="#event {IAC GA} {#showme {GOT_GA}}\n#event {IAC EOR} {#showme {GOT_EOR}}",
                         events=["GOT_GA", "GOT_EOR"])
    legacy = subnegotiation(85, b"") + zlib.compress(b"LEGACY_ZLIB\n")
    yield telnet_fixture("mccp1", legacy, b"", [85], events=["LEGACY_ZLIB"], compression="mccp1")
    send_type = subnegotiation(24, b"\x01")
    request = b"\xff\xfd\x18" + send_type
    first = b"\xff\xfb\x18" + subnegotiation(24, b"\x00TINTIN++")
    yield telnet_fixture("terminal-type", request + b"\xff\xfe\x18" + request + send_type,
                         first + first + subnegotiation(24, b"\x00xterm"), [24])
    yield telnet_fixture("speed", subnegotiation(32, b"\x01"),
                         subnegotiation(32, b"\x0038400,38400"), [32])
    yield telnet_fixture("charset", subnegotiation(42, b"\x01;ASCII") + subnegotiation(42, b"\x01;UTF-8"),
                         subnegotiation(42, b"\x03") + subnegotiation(42, b"\x02UTF-8"), [42])
    for option, event, data, args, values in (
        (69, "MSDP", b"\x01HP\x0242\x01MP\x027", "[%0][%1][%2]", ["[HP][42][42]", "[MP][7][7]"]),
        (70, "MSSP", b"\x01NAME\x02Cafe\x01PLAYERS\x027", "[%0][%1]", ["[NAME][Cafe]", "[PLAYERS][7]"]),
        (93, "ZMP cmd", b"cmd\x00one\x00two\x00", "[%0]", ["[one]", "[two]"]),
        (201, "GMCP", b'Char.Vitals {"hp":42,"mp":7}', "[%0][%1][%2]",
         ['[Char.Vitals][{hp}{42}{mp}{7}][Char.Vitals {"hp":42,"mp":7}]']),
    ):
        yield telnet_fixture(event.split()[0].lower(), subnegotiation(option, data), b"", [option],
                             setup=f"#event {{IAC SB {event}}} {{#showme {{DATA{args}}}}}",
                             events=["DATA" + value for value in values])


def network_fixtures(nightly):
    setup = (
        "#event {SESSION DISCONNECTED} {#gts #delay {0.05} {" + DONE + "}}\n"
        "#session {probe} {@HOST@} {@PORT@}\n"
        "#send {CLIENT_READY}\n"
    )
    ready = steps_for_ready("client-to-server", b"CLIENT_READY")
    eof = ["eof", None]
    unsupported = b"\xff\xfb\xc8"
    refusal = b"\xff\xfe\xc8"
    transport = unsupported + b"NET_PAYLOAD\r\n"
    for host, name in (("127.0.0.1", "ipv4"), ("::1", "ipv6")):
        yield tcp(f"tcp-{name}", setup, [ready, ["send", transport.hex()],
                  steps_for_ready("client-to-server", refusal), eof], ["NET_PAYLOAD"],
                  host=host, reply=refusal.hex())
    if nightly:
        # These are ordered writes without a promised relationship to TCP reads.
        for split in range(1, len(unsupported)):
            yield tcp(f"tcp-atcp-write-split-{split}", setup, [
                ready, ["send", unsupported[:split].hex()], ["send", (transport[split:]).hex()],
                steps_for_ready("client-to-server", refusal), eof,
            ], ["NET_PAYLOAD"], reply=refusal.hex())
    request = b"\xff\xfa\x27\x01\x00CLIENT_NAME\x00CLIENT_VERSION\x00MTTS\xff\xf0"
    version = b"CLIENT_VERSION\x012.02.62b"
    yield tcp("tcp-environment", setup, [ready, ["send", (request + b"ENV_DONE\n").hex()],
              steps_for_ready("client-to-server", version), eof], ["ENV_DONE"], reply=version.hex())
    yield tcp("tcp-session-isolation", """#session {probe} {@HOST@} {@PORT@}
#var {local} {ONE}
#alias {emitone} {#send {FIRST_$local}}
#session {other} {@HOST@} {@PORT@}
#var {local} {TWO}
#probe {emitone}
#other {#send {SECOND_$local}}
#delay {0.2} {""" + DONE + "}", [
        steps_for_ready("client-to-server", b"FIRST_ONE"),
        steps_for_ready("second-to-server", b"SECOND_TWO"),
    ], [], second_session=True, exact_files=True, stderr="",
        **{"client-to-server": "FIRST_ONE\r\n", "second-to-server": "SECOND_TWO\r\n"})
    yield tcp("tcp-nvt", setup, [ready, ["send", (b"CR\r\0NEXT\r\nIAC\xff\xffEND\n" + unsupported).hex()],
              steps_for_ready("client-to-server", refusal), eof],
              ["CR", "NEXT", "IAC", "END"], once=["NEXT", "IAC"], reply=refusal.hex())
    negotiation = b"\xff\xfb\x56"
    accepted = b"\xff\xfd\x56"
    marker = b"\xff\xfa\x56\xff\xf0"
    compressed = marker + zlib.compress(b"ZIPPED_PAYLOAD\n")
    yield tcp("mccp2-stream", setup, [
        ready, ["send", negotiation.hex()], steps_for_ready("client-to-server", accepted),
        ["send", compressed.hex()], eof,
    ], ["ZIPPED_PAYLOAD"], compression="mccp2", reply=accepted.hex())
    for condition, encoded, expected in (
        ("corrupt", b"333", "#COMPRESSION ERROR, DISABLING MCCP2"),
        ("truncated", zlib.compress(b"KEEP_ME\n")[:-3], "KEEP_ME"),
    ):
        yield tcp(f"mccp2-{condition}", setup, [
            ready, ["send", negotiation.hex()], steps_for_ready("client-to-server", accepted),
            ["send", (marker + encoded).hex()], eof,
        ], [expected], compression="mccp2", stream_state=condition, reply=accepted.hex())
    if nightly:
        for split in (*range(1, len(marker)), 7, 12, len(compressed) - 1):
            yield tcp(f"mccp2-write-split-{split}", setup, [
                ready, ["send", negotiation.hex()], steps_for_ready("client-to-server", accepted),
                ["send", compressed[:split].hex()], ["send", compressed[split:].hex()], eof,
            ], ["ZIPPED_PAYLOAD"], compression="mccp2", reply=accepted.hex())
    # Precomputed Zstandard frames so saved inputs are independent of the encoder.
    zstd_marker = bytes.fromhex("fffa58027a737464fff0")
    zstd_reply = bytes.fromhex("fffd58fffa58017a737464fff0")
    for name, frame, row, count in (
        ("stream", "28b52ffd20094900005a5354445f524f570a", "ZSTD_ROW", 1),
        ("exact-fill", "28b52ffd60003f8d0000207a7a0a7a03007e7f083c1890b0248005", "z" * 63, 256),
    ):
        yield tcp(f"mccp4-{name}", setup, [
            ready, ["send", "fffb58"], steps_for_ready("client-to-server", zstd_reply),
            ["send", (zstd_marker + bytes.fromhex(frame) + b"RAW_TAIL\n").hex()], eof,
        ], [row, "RAW_TAIL"], counts={row: count}, once=["RAW_TAIL"], compression="mccp4",
            reply=zstd_reply.hex(), **({"audit_only": "upstream mishandles exact fill with a tail"}
                                       if count == 256 else {}))
    interaction = setup.replace("#send", """#config {charset} {UTF-8}
#action {^CAP %1$} {#var {saved} {%1};#line log {capture.log} {$saved};#send {CAPTURE_ACK}}
#send""")
    payload = "\x1b[31mCAP café\x1b[0m\n".encode()
    yield tcp("mccp2-trigger-log", interaction, [
        ready, ["send", negotiation.hex()], steps_for_ready("client-to-server", accepted),
        ["send", (marker + zlib.compress(payload)).hex()],
        steps_for_ready("client-to-server", b"CAPTURE_ACK"), eof,
    ], ["CAP café"], compression="mccp2", reply=accepted.hex(), file_bytes={"work/capture.log": "café\n"})
    # f640973 src/main.c initializes gtd->mccp_len to 16384.
    for size in (16383, 16384, 16385):
        row = b"x" * 63 + b"\n"
        payload = row * 255 + b"z" * (size - 255 * len(row) - 1) + b"\n"
        yield tcp(f"mccp2-fill-{size}", setup, [
            ready, ["send", negotiation.hex()], steps_for_ready("client-to-server", accepted),
            ["send", (marker + zlib.compress(payload)).hex()], eof,
        ], ["z" * (size - 255 * len(row) - 1)], counts={"x" * 63: 255},
            compression="mccp2", reply=accepted.hex())
    yield tcp("mccp2-inline-tail", setup, [
        ready, ["send", negotiation.hex()], steps_for_ready("client-to-server", accepted),
        ["send", (marker + zlib.compress(b"y" * 60 + b"\n") + b"PLAIN_TAIL\n").hex()], eof,
    ], ["y" * 60, "PLAIN_TAIL"], once=["PLAIN_TAIL"],
        audit_only="upstream drops a plain tail after MCCP2", compression="mccp2", reply=accepted.hex())
    yield tcp("tcp-immediate-eof", setup, [ready, eof], [])
    yield tcp("tcp-partial-final-line", setup, [ready, ["send", b"FINAL_PARTIAL".hex()], eof],
              ["FINAL_PARTIAL"])


def files_fixtures():
    yield fixture("variable-save-reload", """#variable {sample} {{inner}{value}}
#write {saved.tin}
#unvariable {sample}
#read {saved.tin}
#showme {RELOADED[$sample[inner]]}
""" + DONE, suite="files", expect=["RELOADED[value]"], present=["work/saved.tin"])
    yield fixture("log-move-and-reopen", """#line log {old.log} {first}
#log move {old.log} {moved.log}
#line log {old.log} {second}
""" + DONE, suite="files", audit_only="C crashes after reopening a moved log", file_bytes={"work/old.log": "second\n", "work/moved.log": "first\n"})
    yield fixture("log-failed-open-recovery", """#line log {first.log} {first}
#line log {missing/bad.log} {bad}
#line log {first.log} {second}
""" + DONE, suite="files", audit_only="C crashes while retrying a failed log open", expect=["COULDN"], file_bytes={"work/first.log": "first\nsecond\n"})
    large = "q" * 90000
    yield fixture("large-variable", "#var big {" + large + "}\n#line log large.log {$big}\n" + DONE,
                  suite="files", file_bytes={"work/large.log": large + "\n"})
    yield fixture("read-missing", "#read absent.tin\n" + DONE, suite="files",
                  expect=["#READ {absent.tin}: FILE NOT FOUND."])
    yield fixture("log-append", "#line log {append.log} {one}\n#line log {append.log} {two}\n" + DONE,
                  suite="files", files={"append.log": "before\n"},
                  file_bytes={"work/append.log": "before\none\ntwo\n"})
    yield fixture("mapper-inverse", """#map create 100
#map goto 1
#map dig n 2
#map move n
#map link s 1
#map get roomvnum room
#showme {NORTH[$room]}
#map move s
#map get roomvnum room
#showme {BACK[$room]}
""" + DONE, suite="files", expect=["NORTH[2]", "BACK[1]"])
    maps = (TESTS / "map_cleanup.sh").read_text()
    rooms, bad = re.findall(r"<<'MAP'\n(.*?)^MAP$", maps, re.S | re.M)
    yield fixture("mapper-cleanup", """#map read rooms.map
#map goto 1
#map roomflag path on
#map roomflag path get flag
#showme {FLAG $flag}
#map write before.map
#map destroy area doomed
#map write after.map
""" + DONE, suite="files", files={"rooms.map": rooms}, expect=["FLAG 64"],
                  audit_only="C keeps the second adjacent stale exit",
                  map_exits={"work/before.map": [2, 3, 4], "work/after.map": [4]})
    yield fixture("mapper-malformed", "#map read bad.map\n" + DONE, suite="files",
                  audit_only="C reports rejected vnum 500 instead of resetting to zero",
                  files={"bad.map": bad}, expect=["MAP CREATE_ROOM 500: INVALID VNUM",
                                                  "MAP CREATE_EXIT 0: INVALID VNUM"])
    yield fixture("mapper-save-reload", """#map create {100}
#map goto {1}
#map dig {north} {2}
#map write {first.map}
#map destroy world
#map info save
#map read {first.map}
#map goto {1}
#map write {second.map}
""" + DONE, suite="files", expect=["#MAP DESTROY WORLD: DELETED 2 ROOMS.",
                                       "#MAP {INFO}: SESSION HAS NO MAP. USE #MAP CREATE TO CREATE A MAP."],
                  map_rooms={"work/first.map": [1, 2]}, map_exits={"work/first.map": [2]},
                  file_equal=[["work/first.map", "work/second.map"]])


def chat_fixtures():
    # These never run outside a fresh Linux network namespace (see driver).
    for cancel in (False, True):
        action = "#chat accept Bob"
        if cancel:
            action += ";#chat cancelfile Bob"
        result = "Okay, file transfer canceled" if cancel else "Transfer of payload completed"
        receiver = """#chat init 43101
#chat name Alice
#event {CHAT MESSAGE} {
    #if {"%1" == "%*File transfer from Bob%*"} {#delay 0.05 {@ACTION@}};
    #if {"%1" == "%*@RESULT@%*"} {#delay 0.2 {#chat message Bob RECEIVED_OK}};
    #if {"%1" == "%*END_TRANSFER%*"} {#delay 0.4 {@DONE@}}
}
#delay 4 {#showme {CHAT_DEADLINE};#end}
""".replace("@ACTION@", action).replace("@RESULT@", result).replace("@DONE@", DONE)
        sender = """#chat init 43102
#chat name Bob
#event {CHAT MESSAGE} {
    #if {"%1" == "%*Connection made to Alice%*"} {#delay 0.4 {#chat sendfile Alice payload}};
    #if {"%1" == "%*RECEIVED_OK%*"} {#chat message Alice END_TRANSFER;#delay 0.05 {#showme {SENDER_DONE};#end}}
}
#delay 0.2 {#chat call 127.0.0.1 43101}
#delay 4 {#showme {CHAT_DEADLINE};#end}
"""
        # Fail early if initialization never produced its CHAT MESSAGE.
        def checked_init(script):
            return ("#event {CHAT MESSAGE} {#var chatready yes}\n" +
                    script.replace("#chat name", "#if {&{chatready} == 0} {#showme {CHAT_INIT_FAILED};#end}\n#chat name"))
        yield fixture("chat-cancel" if cancel else "chat-transfer", suite="chat", driver="chat",
                      files={"receiver/case.tin": checked_init(receiver), "sender/case.tin": checked_init(sender),
                             "sender/payload": "a" * 703},
                      file_equal=[] if cancel else [["work/sender/payload", "work/receiver/payload"]],
                      expect=["Initialized chat on port 43101.", "Connected to Bob",
                              "File transfer from Bob, file: payload, size: 703.", result,
                              "Bob chats to you", "PARITY_DONE", "Initialized chat on port 43102.",
                              "Connection made to Alice", "Alice chats to you", "SENDER_DONE"],
                      once=["SENDER_DONE", "File cancel request received." if cancel else
                            "File transfer completion acknowledged."],
                      counts={"error: memory_stack leak detected.": 0})


def pty_fixtures():
    def terminal_line(text):
        return b"\x1b[0m" + text + b"\x1b[0m\r\n"

    first = b"PTY_VALUE_1\x1b[0m\x1b[0m\r\n"
    second = b"PTY_VALUE_2\x1b[0m\x1b[0m\r\n"
    yield fixture("pty-edit-history-resize", """#config {charset} {utf-8}
#alias {record} {#math {pty_count} {$pty_count+1};#showme {<118>PTY_VALUE_$pty_count<088>}}
#variable {pty_count} {0}
#event {SCREEN RESIZE} {#showme {PTY_RESIZED}}
#alias {parityquit} {""" + DONE + """}
#showme {TERMINAL_READY}
""", suite="terminal", driver="pty",
                  raw_pty=["ready", "edited", "history"],
                  required_bytes=[(b"\x1b[18;1H" + terminal_line(b"PTY_RESIZED")).hex(),
                                  b"\x1b[64X".hex()],
                  counts={"\x1b[?7727h": 1, "\x1b[?7727l": 1},
                  expect=["TERMINAL_READY", "PTY_VALUE_1", "PTY_RESIZED", "PTY_VALUE_2"],
                  steps=[
                      steps_for_ready("terminal", terminal_line(b"TERMINAL_READY")),
                      ["screen", ["ready", terminal_line(b"TERMINAL_READY").hex()]],
                      ["type", b"recordx\x7f\r".hex()],
                      steps_for_ready("terminal", first),
                      ["screen", ["edited", first.hex()]],
                      ["resize", [18, 64]],
                      steps_for_ready("terminal", terminal_line(b"PTY_RESIZED")),
                      ["type", b"\x1b[A\r".hex()],
                      steps_for_ready("terminal", second),
                      ["screen", ["history", second.hex()]],
                      ["type", b"parityquit\r".hex()],
                  ])


def list_fixtures():
    yield script_fixture("script-list-explode", """#list v explode {::} {::café::::世界::}
#list v length n
#showme {parts[$n][$v]}
#list v collapse {|}
#showme {joined[$v]}""",
                         ["parts[4][{1}{}{2}{café}{3}{}{4}{世界}]", "joined[|café||世界]"])
    yield script_fixture("script-list-copy", """#var a {{one}{{key}{café}}{two}{{key}{blue}}}
#list b create {{old}{stuff}}
#list b copy a
#var a[one][key] changed
#list b copy b
#showme {values[$a[one][key]][$b[one][key]][$b[two][key]]}
#list b numerate
#list b reverse
#showme {values[$b[1][key]][$b[2][key]]}
#list b clear
#list b size length
#list a clr
#showme {cleared[$a][$b][$length]}""",
                         ["values[changed][café][blue]", "values[blue][café]", "cleared[][][0]"])
    yield script_fixture("script-list-filter", """#list v create {{red}{reed}{green}{red}{blue}{read}}
#list v filter {r%*} {reed}
#list v fnd read idx
#showme {found[$idx][$v]}
#list v filter {} {r%*}
#list v size n
#showme {none[$n][$v]}""",
                         ["found[3][{1}{red}{2}{red}{3}{read}]", "none[0][]"])
    yield script_fixture("script-list-refine", """#list v create {{-2}{0}{1}{2}{3}{4}}
#list v refine {&0 >= 0} {&0 == 2}
#showme {kept[$v]}
#list v reverse
#list v simplify
#showme {flat[$v]}""",
                         ["kept[{1}{0}{2}{1}{3}{3}{4}{4}]", "flat[4;3;1;0]"])
    yield script_fixture("script-list-truth", """#list v create {{-0.5}{0}{0.25}{4294967296}}
#list v refine {&0}
#showme {nonzero[$v]}
#list v refine {} {&0}
#showme {none[$v]}""",
                         ["nonzero[{1}{-0.5}{2}{0.25}{3}{4294967296}]", "none[]"])
    yield script_fixture("script-list-shuffle", """#config {random seed} {23}
#list v create {{d}{c}{a}{b}{a}}
#list v shuffle
#showme {shuffled[$v]}
#list v srt
#showme {sorted[$v]}""",
                         ["shuffled[{1}{a}{2}{a}{3}{c}{4}{d}{5}{b}]",
                          "sorted[{1}{a}{2}{a}{3}{b}{4}{c}{5}{d}]"])


def path_fixtures():
    yield script_fixture("script-path-save", """#path insert {n}
#path insert {open gate} {close gate} {0.5}
#path insert {w}
#path save forwards a
#path save backwards b
#path save both c
#showme {route[$a][$b]}
#showme {saved[$c]}
#path destroy
#path load c
#path swap
#path save forwards d
#path save backwards e
#showme {return[$d][$e]}""",
                         ["route[n;open gate;w][e;close gate;s]",
                          "saved[;{n}{s}{0};{open gate}{close gate}{0.5};{w}{e}{0}]",
                          "return[e;close gate;s][n;open gate;w]"])
    yield script_fixture("script-path-zip", """#path unzip {3n2e1s}
#path save forwards f
#path save backwards b
#showme {expanded[$f][$b]}
#path zip
#path save forwards z
#path save backwards r
#showme {zipped[$z][$r]}
#path unzip z
#path save forwards f
#showme {restored[$f]}""",
                         ["expanded[n;n;n;e;e;s][n;w;w;s;s;s]",
                          "zipped[3n2e1s][1n2w3s]",
                          "restored[n;n;n;e;e;s]"])
    yield script_fixture("script-path-mapping", """#alias check {#path get mapping m;#path get length n;#showme {state[$m][$n]}}
#path new
#path insert {n}
#path new
check
#path end
check
#path start
check
#path stop
check
#path create
check
#path destroy
check""",
                         ["state[1][1]",
                          "state[0][1]",
                          "state[1][1]",
                          "state[0][1]",
                          "state[1][0]",
                          "state[0][0]"])
    yield script_fixture("script-path-position", """#path load {n;e;w}
#alias check {#path get position p;#showme {pos[$p]}}
#path goto start
check
#path move backward
check
#path goto 2
check
#path move forward
check
#path goto end
check
#path delete
check
#path save forwards f
#showme {left[$f]}""",
                         ["pos[1]", "pos[1]", "pos[2]", "pos[3]", "pos[4]", "pos[3]", "left[n;e]"])
    yield script_fixture("script-path-walk", """#event {END OF RUN} {#showme {RUN_DONE}}
#event {END OF PATH} {#showme {PATH_DONE}}
#path insert {#showme {F1}} {#showme {B1}}
#path insert {#showme {F2}} {#showme {B2}}
#path goto start
#path walk forwards
#path walk forwards
#path walk backwards
#path walk backwards
#path run
#path start
#path undo
#path get length n
#showme {remaining[$n]}""",
                         ["F1", "F2", "PATH_DONE", "B2", "B1", "F1", "F2", "RUN_DONE", "B2", "remaining[1]"],
                         covers=["event:END OF PATH"])
    yield script_fixture("script-path-display", """#path load {n;n;e}
#path goto 2
#path map
#path show
#path describe""",
                         ["#PATH:  n [n] e",
                          "#PATH:  n [n] e",
                          "The path is 3 rooms long and the destination lies 1 rooms to the northeast from\n\x1b[0myou at the same level.",
                          "You've traversed 1 out of 3 steps of the path."])
    yield script_fixture("script-path-empty", """#path delete
#path save forwards f
#path run
#path walk backwards
#path walk forwards""",
                         ["#PATH DELETE: NO MOVES LEFT.",
                          "#PATH SAVE: LOAD OR CREATE A PATH FIRST.",
                          "#PATH RUN: #END OF PATH.",
                          "#PATH WALK: #START OF PATH.",
                          "#PATH WALK: #END OF PATH."])


def script_fixtures():
    yield from list_fixtures()
    yield from path_fixtures()
    yield script_fixture("script-separators", r"""#showme {literal {inner;{deep}} end};#showme {esc \{a\} \\}
#showme tail\;more;#nop {unused;#showme BAD};#showme {  spaces  }""",
                         ["literal {inner;{deep}} end", "esc {a} \\", "tail;more", "  spaces  "])
    yield script_fixture("script-escape-substitution", r"""#var name {value}
#function wrap {#return {(%1)}}
#showme {lit[\$name][$$name][\@wrap{x}][@@wrap{x}][@wrap{$name}]}""",
                         ["lit[$name][$name][@wrap{x}][@wrap{x}][(value)]"])
    yield script_fixture("script-alias-args", """#alias {arg} {#showme {[%0][%1][%2][%3]}}
arg {} {two words} fine
arg hi {two words}
arg {}
arg""", ["[{} {two words} fine][][two words][fine]", "[hi {two words}][hi][two words][]",
         "[{}][][][]", "[][][][]"])
    yield script_fixture("script-alias-forward", "#alias a {#showme}\na x", ["x"])
    # The semicolon warning wraps at column 80 without a reset before the newline.
    yield script_fixture("script-alias-trailing", "#alias a {#nop;}\na #showme x", [
        "#WARNING: #ALIAS {a} CONTAINS NO %0-%99, ENDS WITH ';', AND IS CALLED WITH\n"
        "\x1b[0mARGUMENT {#showme x}.", "x",
    ])
    yield script_fixture("script-alias-chain", r"""#alias {emit} {#showme {%1}}
#alias {relay} {emit {%2:%1}}
relay A {B C}
#alias {emit} {#showme {got[%1]}}
emit hi\;you;emit {a;b}
relay {a b} {c d}""", ["B C:A", "got[hi;you]", "got[a;b]", "got[c d:a b]"])
    yield script_fixture("script-alias-captures", """#alias {^take %1 from %2$} {#showme {[%0][%1][%2]}}
take red ball from bag""", ["[take red ball from bag][red ball][bag]"])
    yield script_fixture("script-alias-recursion", """#alias count {
    #showme {down:%1};
    #if {%1 > 0} {#math next {%1-1};count $next};
    #showme {up:%1}
}
count 3""", ["down:3", "down:2", "down:1", "down:0", "up:0", "up:1", "up:2", "up:3"])
    yield script_fixture("script-abbreviations", "#va name short\n#sh {name:$name}\n#sho {name:$name}",
                         ["name:short", "name:short"])
    yield script_fixture("script-substitution", """#var x old
#var saved {$x}
#var deferred {$$x}
#alias {later} {#showme {at:$x [%1]}}
#var x new
later $x
#showme {value:$saved:$deferred:$x}
#line substitute {variables} {#showme {double:$deferred}}""",
                         ["at:new [new]", "value:old:$x:new", "double:new"])
    yield script_fixture("script-unset-empty", """#var empty {}
#showme {present=[$empty][&empty]}
#unvar empty
#showme {absent=[$empty][&empty]}""", ["present=[][1]", "absent=[$empty][&empty]"])
    yield script_fixture("script-event-order", """#var x 1
#event {VARIABLE UPDATED x} {#showme {changed[%0][%1][%2][$x]}}
#math x {$x+1}
#var x 3
#unevent {VARIABLE UPDATED x}
#var x 4
#showme {final:$x}""", ["changed[x][2][x][2]", "changed[x][3][x][3]", "final:4"])
    yield script_fixture("script-nested-keys", """#var tree {{a}{1}{b}{{x}{2}{y}{3}}}
#var branch b
#var key y
#math tree[$branch][$key] {$tree[$branch][$key] + 4}
#showme {tree:$tree[b][y]:&tree[b][]:*tree[b][]:$tree[b][]}
#unvar tree[b][x]
#showme {post:$tree[b][y]:&tree[b][]:*tree[b][]:$tree[b][]}""",
                         ["tree:7:2:{x}{y}:{2}{7}", "post:7:1:{y}:{7}"])
    yield script_fixture("script-list-order", """#list items create {{red}{green}{blue}}
#var i 2
#var saved {$items[$i]}
#list items insert 2 {gold}
#list items delete 1
#showme {state:$saved:$items[$i]:$items[-1]:$items[1..3]:&items[]}
#list items set 2 {violet}
#showme {state:$saved:$items[$i]:$items[-1]:$items[3..1]:&items[]}""",
                         ["state:green:green:blue:{gold}{green}{blue}:3",
                          "state:green:violet:blue:{blue}{violet}{gold}:3"])
    yield script_fixture("script-function-args", """#function args {#return {[%0][%1][%2][%3]}}
#showme {@args{one;two;three}}
#showme {@args{one}}
#showme {@args{one;;three}}
#showme {@args{{a;b};c}}
#showme {@args{}}""", ["[one;two;three][one][two][three]", "[one][one][][]",
                       "[one;;three][one][][three]", "[{a;b};c][a;b][c][]", "[][][][]"])
    yield script_fixture("script-function-scope", """#function inner {#local x {local-%1};#return {$x}}
#function outer {#local x {outer-%1};#local y {@inner{%2}};#return {$x|$y|%1|%2}}
#var x global
#showme {result:@outer{a;b}:$x}""", ["result:outer-a|local-b|a|b:global"])
    yield script_fixture("script-function-order", """#var n 1
#function step {#math n {$n+1};#return {$n}}
#showme {order=[$n][@step{}][$n][@step{}][$n]}
#showme {final=$n}""", ["order=[1][2][2][3][3]", "final=3"])
    yield script_fixture("script-return", """#function first {
    #foreach {%1} {el} {#if {"$el" == "b"} {#return {hit-$el}}};
    #return miss
}
#showme {ret:@first{{a;b;c}}:@first{{x;y}}}""", ["ret:hit-b:miss"])
    yield script_fixture("script-regexp", """#regexp {red:42} {^%1:%2$} {#showme {match[&0][&1][&2]}} {#showme miss}
#regexp {blue} {^%1:%2$} {#showme bad} {#showme miss}""", ["match[red:42][red][42]", "miss"])
    yield script_fixture("script-action", """#action {^TAG %1:%2$} {#showme {got[%0][%1][%2]};#var last {%2}}
#showme {TAG a:one}
#showme {TAG b:two}
#showme {last=$last}""", ["got[TAG a:one][a][one]", "TAG a:one", "got[TAG b:two][b][two]",
                          "TAG b:two", "last=two"])
    yield script_fixture("script-branches", """#loop 1 3 i {
    #if {$i==1} {#showme one};#elseif {$i==2} {#showme two};#else {#showme other};
    #switch {$i} {#case 1 {#showme A};#case 2 {#showme B};#default {#showme C}}
}""", ["one", "A", "two", "B", "other", "C"])
    yield script_fixture("script-nested-loop", """#var summary {}
#loop 1 3 i {
    #loop 1 4 j {
        #if {$j == 2} {#continue};
        #if {$i == 2 && $j == 3} {#break};
        #cat summary {$i$j,}
    }
}
#showme {summary=[$summary]}""", ["summary=[11,13,14,21,31,33,34,]"])
    yield script_fixture("script-while", """#var i 0
#var sum 0
#while {$i < 7} {
    #math i {$i+1};
    #if {$i == 2} {#continue};
    #if {$i == 5} {#break};
    #math sum {$sum+$i}
}
#showme {i=$i sum=$sum}""", ["i=5 sum=8"])
    yield script_fixture("script-iteration", """#foreach {{one two};three;{four;five}} word {#showme {word=[$word]}}
#parse {a b} ch {#showme {ch=[$ch]}}""",
                         ["word=[one two]", "word=[three]", "word=[four;five]", "ch=[a]", "ch=[ ]", "ch=[b]"])
    yield script_fixture("script-math-format", """#math a {2+3*4}
#math b {(2+3)*4}
#math c {8-3-2}
#math d {10/4}
#math e {10.00/4}
#math f {2**3}
#math g {11%4}
#showme {math=$a,$b,$c,$d,$e,$f,$g}
#format line {%04d|%-6s|%.2f|%%} {$a} {x y} {$e}
#showme {line=[$line]}
#format line {%M|%M|%M|%M|%.3f|%9.4f} {15750} {-0.00035} {123} {-2368} {-5.125} {7/8.000}
#showme {values=[$line]}""", ["math=14,20,3,2,2.50,8,3", "line=[0014|x y   |2.50|%]",
                              "values=[15.7K|-0.35m| 123 |-2.36K|-5.125|   0.8750]"])
    yield script_fixture("script-log-order", """#alias logit {#line log {state.txt} {%1=$i};#showme {%1=$i}}
#loop 3 1 i {logit step}""", ["step=3", "step=2", "step=1"],
                         file_bytes={"work/state.txt": "step=3\nstep=2\nstep=1\n"})
    yield script_fixture("script-read-multiline", """#var n 0
#read {outer.tin}
advance 2
#showme {final:$n}""", ["low:1", "high:3", "final:3"], files={
        "outer.tin": "#read {defs.tin}\n/* ignored\n#var n 100\n*/\nadvance 1\n",
        "defs.tin": """#alias {advance}
{
    #math n {$n + %1};
    #if {$n > 2}
    {
        #showme {high:$n}
    };
    #else
    {
        #showme {low:$n}
    }
}
""",
    })
    for suffix, newline in (("lf", "\n"), ("crlf", "\r\n"), ("eof", "")):
        yield script_fixture(f"script-read-{suffix}", "#var n start\n#read {part.tin}\n#showme {after:$n}",
                             ["one", "after:tail"], files={
                                 "part.tin": "#showme {one}" + (newline or "\n") + "#var n tail" + newline,
                             })
    yield script_fixture("script-read-escape-eof", "#read {part.tin}", ["x"],
                         files={"part.tin": "#showme x\\"})
    for suffix, tail, diagnostic in (
        ("brace", "#showme {unbalanced\n", "MISSING 1 '}' BETWEEN LINE 1 AND 4."),
        ("comment", "/* unterminated\n", "MISSING 1 '*/'"),
    ):
        yield script_fixture(f"script-read-bad-{suffix}", "#var n start\n#read {part.tin}\n#showme {after:$n}",
                             [f"#ERROR: #READ {{part.tin}}: {diagnostic}", "after:start"],
                             files={"part.tin": "#showme {BEFORE}\n#var n bad\n" + tail})
    yield script_fixture("script-unknown", """#nosuchcmd
#connect foo bar
#read {not-here.tin}
#showme {recovered}""", ["#ERROR: UNKNOWN TINTIN COMMAND 'nosuchcmd'.",
                         "#ERROR: UNKNOWN TINTIN COMMAND 'connect'. SUGGESTION: 'session' OR 'run'.",
                         "#READ {not-here.tin}: FILE NOT FOUND.", "recovered"])
    yield script_fixture("script-invalid", """#math
#list items create {{a}{b}}
#list items bogus
#list items delete 5
#showme {after:$items[]}""", ["#SYNTAX: #MATH <VARIABLE> <EXPRESSION>",
                              "#ERROR: #LIST {items} {bogus}: INVALID LIST OPTION.",
                              "#LIST {items} DELETE: INVALID INDEX {5}.", "after:{a}{b}"])


def script_edges():
    yield script_fixture("script-alias-braces", r"""#alias put {#showme {[%0]|[%1]|[%2]|[%3]}}
put {{a;b} c} {d {e}} {}
put a\;b {c\;d} {e\\f}
put   x   y   z
put { } {} {{}}""", ["[{{a;b} c} {d {e}} {}]|[{a;b} c]|[d {e}]|[]",
                       r"[a;b {c;d} {e\f}]|[a;b]|[c;d]|[e\f]",
                       "[  x   y   z]|[x]|[y]|[z]", "[{ } {} {{}}]|[ ]|[]|[{}]"])
    yield script_fixture("script-alias-digits", """#alias view {#showme {[%1][%01][%9][%10][%11][%99][%%1][%%%1]}}
view a b c d e f g h i j k
view next
view""", ["[a][a][i][j][k][][%1][%%1]", "[next][next][][][][][%1][%%1]", "[][][][][][][%1][%%1]"])
    yield script_fixture("script-alias-redefine", """#alias emit {#showme {[%0][%1][%2]}}
#alias f {emit}
f {} {a b}
f
#alias f {emit {%2} {%1};}
f red blue
#alias f {emit fixed}
f next
#alias f {#showme literal;}
f
#alias f {#showme {%%1};}
f y""", ["[{} {a b}][][a b]", "[][][]", "[{blue} {red}][blue][red]", "[fixed next][fixed][next]",
         "literal", "%1"])
    yield script_fixture("script-alias-priority", """#alias {^go %1$} {#showme {any:%1}} {3}
#alias go {#showme {word:%1}} {2}
go red
#alias go {#showme {later:%1}} {4}
go blue
#unalias go
go yellow""", ["word:red", "any:blue", "any:yellow"])
    yield script_fixture("script-function-separators", r"""#function parts {#return {[%0]|[%1]|[%2]|[%3]|[%4]}}
#showme {@parts{;b;;}}
#showme {@parts{{};{a;{b;c}};{ };t}}
#showme {@parts{x\;y;z}}
#showme {@parts{{{{nested}}}}}
#showme {@parts{one;two;}}
#showme {@parts{}}""", ["[;b;;]|[]|[b]|[]|[]", "[{};{a;{b;c}};{ };t]|[]|[a;{b;c}]|[ ]|[t]",
                       "[x;y;z]|[x;y]|[z]|[]|[]", "[{{{nested}}}]|[{{nested}}]|[]|[]|[]",
                       "[one;two;]|[one]|[two]|[]|[]", "[]|[]|[]|[]|[]"])
    yield script_fixture("script-return-empty", """#var x root
#function inner {#local x I%1;#if {%1 == 0} {#return {}};#return {$x}}
#function middle {#local x M%1;#local a {@inner{%1}};#return {$x:[$a]:@inner{0}:$x}}
#function outer {#local x O%1;#return {$x:@middle{%1}:$x}}
#showme {[@outer{2}][$x][@outer{0}][$x]}""", ["[O2:M2:[I2]::M2:O2][root][O0:M0:[]::M0:O0][root]"])
    yield script_fixture("script-return-recursive", """#var label root
#function rec {
    #local label L%1;
    #if {%1 == 0} {#return {$label}};
    #local n 0;#math n {%1 - 1};
    #local child {@rec{$n}};
    #return {$label($child)$label}
}
#showme {@rec{3}:$label:&{child}:&{n}}""", ["L3(L2(L1(L0)L1)L2)L3:root:0:0"])
    yield script_fixture("script-substitution-order", """#var x old
#function setx {#var x {%1};#return {$x}}
#function pair {#return {(%1,%2)}}
#showme {[$x][@pair{@setx{one};$x}][$x][@pair{$x;@setx{two}}][$x]}
#showme {[$x][@@setx{later}][$$x]}""", ["[old][(one,one)][one][(one,two)][two]", "[two][@setx{later}][$x]"])
    # A repeated destination overwrites &1 twice. &2 still holds the earlier x
    # until the next match explicitly assigns it an empty capture.
    yield script_fixture("script-regexp-remap", """#regexp {ab:cd:ef} {^%1:%2:%3$} {#showme {A[&0][&1][&2][&3]}}
#regexp {x:y} {^%2:%1$} {#showme {B[&0][&1][&2][&3]}}
#regexp {q:r} {^%1:%1$} {#showme {C[&0][&1][&2][&3]}}
#regexp {u:} {^%1:%2$} {#showme {D[&0][&1][&2][&3]}}""",
                         ["A[ab:cd:ef][ab][cd][ef]", "B[x:y][y][x][]", "C[q:r][r][x][]", "D[u:][u][][]"])
    yield script_fixture("script-regexp-nested", """#regexp {a:b} {^%1:%2$} {
    #showme {before:&1:&2};
    #regexp {c:d} {^%1:%2$} {#showme {inner:&&1:&&2}};
    #showme {after:&1:&2}
}""", ["before:a:b", "inner:c:d", "after:a:b"])
    yield script_fixture("script-replace-captures", """#var t {abc axc ayyc}
#replace t {a%1c} {<&1>}
#showme {$t}""", ["<b> <x> <yy>"])
    yield script_fixture("script-replace-boundaries", r"""#var t {abc abc}
#replace t {^} {BAD}
#showme {empty:$t}
#replace t {\Aabc} {one}
#showme {first:$t}
#var prefix P
#function wrap {#return {(%1)}}
#replace t {a%1c} {$prefix@wrap{&1}}
#showme {suffix:$t}""", ["empty:abc abc", "first:one abc", "suffix:one P(b)"])
    yield script_fixture("script-loop-boundaries", """#loop 0 0 i {#showme {once:$i}}
#loop -2 2 i {#if {$i==0} {#continue};#showme {up:$i}}
#loop 2 -2 i {#if {$i==-1} {#break};#showme {down:$i}}
#showme {last:$i}
#foreach {} w {#showme BAD}
#parse {} ch {#showme BAD}
#while 0 {#showme BAD;#break}""", ["once:0", "up:-2", "up:-1", "up:1", "up:2",
                                    "down:2", "down:1", "down:0", "last:-1"])
    yield script_fixture("script-loop-foreach", """#loop 2 0 i {
    #foreach {a;b;c} w {
        #if {"$w"=="b"} {#continue};
        #if {$i==1} {#break};
        #showme {$i.$w}
    };
    #if {$i==1} {#continue};
    #showme {end:$i}
}""", ["2.a", "2.c", "end:2", "0.a", "0.c", "end:0"])
    yield script_fixture("script-loop-parse", """#loop 1 2 i {
    #parse {abc} ch {
        #if {"$ch"=="a"} {#continue};
        #if {"$ch"=="c"} {#break};
        #showme {$i.$ch}
    };
    #showme {end:$i}
}""", ["1.b", "end:1", "2.b", "end:2"])
    yield script_fixture("script-list-signed", """#list v create {{a}{b}{c}}
#list v get 0 zero
#list v get 4 high
#list v get -3 first
#list v get -1 last
#list v get -4 low
#showme {get:$low,$first,$zero,$last,$high}
#showme {var:[$v[0]][$v[4]][$v[-4]][$v[-3]][$v[-1]]}
#showme {ranges:$v[-1..-3]:$v[2..2]:$v[3..1]:$v[2..-1]}""",
                         ["get:0,a,0,c,0", "var:[][][][a][c]", "ranges:{c}{b}{a}:{b}:{c}{b}{a}:{b}{c}"])
    yield script_fixture("script-list-mutate", """#list v create {{a}{b}{c}}
#list v insert -1 tail
#list v insert -2 mid
#showme {ins:$v[]}
#list v set -1 end
#list v swap 1 -2
#showme {swap:$v[]}
#list v delete -2
#list v find end pos
#list v find gone miss
#showme {del:$v[]:*v[]:&v[]:$pos:$miss}""",
                         ["ins:{a}{b}{c}{mid}{tail}", "swap:{mid}{b}{c}{a}{end}",
                          "del:{mid}{b}{c}{end}:{1}{2}{3}{4}:4:4:0"])
    yield script_fixture("script-key-order", """#var t {{a b}{space}{10}{ten}{2}{two}{A}{upper}{a}{lower}{none}{}}
#var k {a b}
#showme {[$t[$k]][$t[none]][&{t[none]}][&{t[miss]}]}
#showme {keys:*t[]:$t[]}
#showme {bykey:$t[2],$t[10],$t[A],$t[a],$t[-1]}
#var t[$k] changed
#unvar t[A]
#showme {keys:*t[]:$t[]}""", ["[space][][4][0]", "keys:{A}{a}{a b}{none}{2}{10}:{upper}{lower}{space}{}{two}{ten}",
                             "bykey:two,ten,upper,lower,ten", "keys:{a}{a b}{none}{2}{10}:{lower}{changed}{}{two}{ten}"])
    yield script_fixture("script-list-renumber", """#var v {{z}{3}{y}{1}{x}{11}}
#list v order
#showme {ordered:*v[]:$v[]}
#var w {{z}{3}{y}{1}{x}{11}}
#list w sort
#showme {sorted:*w[]:$w[]}""", ["ordered:{1}{2}{3}:{1}{3}{11}", "sorted:{1}{2}{3}:{1}{11}{3}"])
    yield script_fixture("script-list-table", """#var v {{1}{{k}{2}{tag}{z}}{2}{{k}{10}{tag}{a}}}
#list v order
#list v sort
#showme {rows:$v[1][tag],$v[2][tag]}
#list v indexate k
#list v sort
#showme {alpha:$v[1][tag],$v[2][tag]}
#list v order
#showme {num:$v[1][tag],$v[2][tag]}""", ["#ERROR: #LIST {v} ORDER: LIST IS NOT INDEXED.",
                                        "#ERROR: #LIST {v} SORT: LIST IS NOT INDEXED.",
                                        "rows:z,a", "alpha:a,z", "num:z,a"])
    yield script_fixture("script-list-stable", """#var v {{r}{{k}{2}{tag}{z}}{q}{{k}{10}{tag}{a}}{s}{{k}{2}{tag}{b}}}
#list v indexate k
#list v sort
#showme {alpha:*v[]:$v[1][tag],$v[2][tag],$v[3][tag]}
#list v order
#showme {num:*v[]:$v[1][tag],$v[2][tag],$v[3][tag]}""", ["alpha:{1}{2}{3}:a,z,b", "num:{1}{2}{3}:z,b,a"])
    for suffix, part, lines in (
        ("mixed", "#var n a\r\n\n/* outer /* inner */ #cat n bad */\r\n#cat n {/* literal */}\n#cat n c",
         ["end:a/* literal */c"]),
        ("cr", "#showme a\r#showme b\r", ["a#showme b", "end:start"]),
        ("crlf-body", "#alias a\r\n{\r\n #cat n {one\r\n  two};\r\n #showme {$n}\r\n}\r\na",
         ["startone two", "end:startone two"]),
        ("escape-lines", "#showme a\\\n#showme b\n#showme c\\\\", ["a", "b", "c\\", "end:start"]),
        ("semicolon", "#alias a {\n #var n ok\n #showme x\n}\na\n",
         ["#WARNING: #READ {part.tin}: MISSING SEMICOLON ON LINE 2.", "end:ok #showme x"]),
        ("bad-start", "plain\n#var n bad\n", ["#ERROR: #READ {part.tin}: INVALID START OF FILE 'p'.", "end:start"]),
    ):
        yield script_fixture(f"script-read-{suffix}", "#var n start\n#read {part.tin}\n#showme {end:$n}",
                             lines, files={"part.tin": part})
    yield script_fixture("script-invalid-index", """#list v create {{a}{b}}
#list v insert 0 x
#list v set -3 x
#list v get 2
#list v find a
#showme {end:$v[]}""", ["#LIST INSERT: INVALID INDEX {0}.", "#LIST {v} SET: INVALID INDEX {-3}.",
                       "#SYNTAX: #LIST <VARIABLE> GET <INDEX> <VARIABLE>",
                       "#SYNTAX: #LIST <VARIABLE> FIND <TEXT> <VARIABLE>", "end:{a}{b}"])
    yield script_fixture("script-regexp-syntax", """#regexp {a} {b}
#regex {a} {b} {}
#regexp {a} {a} {#showme good}""", ["#SYNTAX: #REGEX <TEXT> <EXPRESSION> <TRUE> [FALSE]"] * 2 + ["good"])
    yield script_fixture("script-alias-bounds", """#alias a {#showme {low:%1}} {0}
a x
#alias a {#showme {ok:%1}} {1}
a y
#alias a {#showme {frac:%1}} {9.999}
a z
#alias a {#showme {high:%1}} {10}
a q""", ["#WARNING: #ALIAS {a} {..} {0} SHOULD HAVE A PRIORITY BETWEEN 1.000 and 9.999.",
         "low:x", "ok:y", "frac:z", "#WARNING: #ALIAS {a} {..} {10} SHOULD HAVE A PRIORITY BETWEEN 1.000 and 9.999.",
         "high:q"])
    yield script_fixture("script-button-bounds", """#button {1 1 2 2} {#nop} {10}
#button {1 1 2 2} {#nop} {9.5}
#button {0 1 2 2} {#nop} {1}""", ["#WARNING: #BUTTON {1 1 2 2} {..} {10} SHOULD HAVE A PRIORITY BETWEEN 1.000 and\n"
                                 "\x1b[0m9.999.", "#ERROR: #BUTTON {0 1 2 2} IS NOT A VALID SQUARE COORDINATE."])
    yield script_fixture("script-delay-name", """#delay {7} {#showme BAD} {60}
#delay {later} {#showme BAD} {60}
#undelay {later}
#showme done""", ["#WARNING: #DELAY {7}. A NAMED DELAY SHOULD NOT HAVE A NUMERIC NAME.", "done"])
    yield script_fixture("script-highlight-case", """#highlight {foo} {RED}
#highlight {bar} {Blue}
#showme {foo bar}""", ["#WARNING: #HIGHLIGHT COLOR {RED} SHOULD BE CHANGED TO {red}.",
                       "\x1b[22;38;5;124mfoo\x1b[0m\x1b[0m \x1b[22;38;5;21mbar\x1b[0m\x1b[0m"])


# Independent encoders for the wire samples. Both CP437 spellings convert
# incoming data only. The client sends UTF-8 in those two modes.
WIRE_SAMPLES = {
    "UTF-8": ("utf-8", "é中😀"),
    "BIG5TOUTF8": ("big5", "中文"),
    "CP437TOUTF8": ("cp437", "│é"),
    "FANSITOUTF8": ("cp437", "Ç─"),
    "CP1251TOUTF8": ("cp1251", "Я€"),
    "CP949TOUTF8": ("cp949", "한글"),
    "EUCKRTOUTF8": ("euc_kr", "한국"),
    "GBK1TOUTF8": ("gbk", "简体"),
    "ISO1TOUTF8": ("latin1", "café"),
    "ISO2TOUTF8": ("iso8859-2", "Ąą"),
    "KOI8TOUTF8": ("koi8-r", "Ая"),
}

# Feed #read the original file bytes, including aliases and a four-byte
# GB18030 character. ASCII mode treats UTF-8 as individual bytes.
RAW_SAMPLES = {
    "ASCII": ("utf-8", "é"),
    "BIG5": ("big5", "中"),
    "BIG-5": ("big5", "文"),
    "CP949": ("cp949", "한"),
    "EUC-KR": ("euc_kr", "국"),
    "GBK-1": ("gbk", "简"),
    "GB18030": ("gb18030", "😀"),
}


def wire_fixture(charset, raw, text, reply, *, partition=False):
    script = (
        "#event {SESSION DISCONNECTED} {#gts #delay {0.05} {" + DONE + "}}\n"
        "#session {probe} {@HOST@} {@PORT@}\n"
        f"#config {{charset}} {{{charset}}}\n"
        "#config {packet patch} {5}\n"
        "#action {^FROM %1$} {#line log {echo.log} {%1};#send {BACK %1}}\n"
        "#send {CLIENT_READY}\n"
    )
    ready = b"CLIENT_READY\r\n"
    steps = [steps_for_ready("client-to-server", ready)]
    # Send an ASCII line after the encoded one. Both acknowledgements must
    # be observed before EOF, even when their prefixes are identical.
    for value in (raw, b"AFTER"):
        line = b"FROM " + value + b"\r\n"
        chunks = [line[i:i + 1] for i in range(len(line))] if partition else [line]
        steps.extend(["send", chunk.hex()] for chunk in chunks)
        steps.append(steps_for_ready("client-to-server", b"BACK "))
    steps.append(["eof", None])
    id_ = "encoding-wire-" + charset.lower() + ("-partition" if partition else "")
    return fixture(id_, script, suite="encoding", driver="tcp", steps=steps,
                   expect=["FROM " + text, "FROM AFTER"], once=["FROM " + text, "FROM AFTER"],
                   stderr="", file_bytes={"work/echo.log": text + "\nAFTER\n"},
                   **{"client-to-server": {"hex": (ready + b"BACK " + reply + b"\r\nBACK AFTER\r\n").hex()}})


@cache
def host_char_signed():
    # %H adds plain C char values. getconf reports the host ABI used by
    # both native builds, including unsigned-char targets.
    return int(subprocess.check_output(["getconf", "CHAR_MIN"], timeout=5)) < 0


def hash_fixture():
    signed = host_char_signed()
    source = bytearray()
    results = []
    for data in (b"abc", "é".encode(), "界".encode(), b"\x80", b"\xff", "café猫😀".encode() * 3):
        source.extend(b"#format out {%H} {" + data + b"}\n#showme {$out}\n")
        value = 4321
        for byte in data:
            value = 33 * value + (byte - 256 if signed and byte >= 128 else byte)
        results.append(str((value + len(data)) % (1 << 64)))
    return script_fixture("encoding-hash", "#read source.tin", results, suite="encoding",
                          covers=["command:format", "command:read"], files={"source.tin": {"hex": source.hex()}})


def single_byte_fixtures():
    # Cover every high byte, including 0xff escaped on the Telnet wire.
    # Send 0xff separately so the echo checks never transmit a bare IAC.
    script = """#event {SESSION DISCONNECTED} {#gts #delay {0.05} {""" + DONE + """}}
#session {probe} {@HOST@} {@PORT@}
#config charset MODE
#action {^FROM %1$} {#line log echo.log {%1};#send {BACK %1};#send {EXTRA 猫😀}}
#action {^LAST %1$} {#line log echo.log {%1};#send DONE}
#send READY"""
    for name, (codec, _) in WIRE_SAMPLES.items():
        if codec not in ("cp437", "cp1251", "latin1", "iso8859-2", "koi8-r"):
            continue
        text = bytes(range(128, 256)).decode(codec, errors="replace")
        # TinTin's tables have two exceptions to the Python codecs.
        if codec == "cp1251":
            text = text.replace("�", "\ufffe")
        if codec == "cp437":
            text = text[:-1] + "ÿ"
        steps = [steps_for_ready("client-to-server", b"READY\r\n")]
        log = ""
        replies = b"READY\r\n"
        for low in range(128, 255, 32):
            data = bytes(range(low, min(255, low + 32)))
            decoded = text[low - 128:low - 128 + len(data)]
            log += decoded + "\n"
            # Both CP437 aliases only convert incoming text.
            reply = decoded.encode() if codec == "cp437" else data
            extra = "猫😀".encode() if codec == "cp437" else b"??"
            response = b"BACK " + reply + b"\r\nEXTRA " + extra + b"\r\n"
            replies += response
            steps.extend([["send", (b"FROM " + data + b"\r\n").hex()], steps_for_ready("client-to-server", response)])
        steps.extend([["send", b"LAST \xff\xff\r\n".hex()], steps_for_ready("client-to-server", b"DONE\r\n"), ["eof", None]])
        counts = {"#ERROR": 0, "#SYNTAX": 0, "did not find unicode index": 0 if codec == "cp437" else 8}
        if codec != "cp437":
            counts.update({"unicode index '0x732b'": 4, "unicode index '0x1f600'": 4})
        yield fixture("encoding-sweep-" + name.lower(), script.replace("MODE", name), suite="encoding", driver="tcp",
                      exact_files=True, file_bytes={"work/echo.log": log + text[-1] + "\n"}, stderr="", steps=steps,
                      covers=["charset:" + name], counts=counts,
                      **{"client-to-server": {"hex": (replies + b"DONE\r\n").hex()}})


def double_byte_fixtures():
    # Fixed pairs span the lower and upper trail ranges. GBK trail 0x40
    # has its own maintained test because C leaves those bytes undecoded.
    for name, pairs in (
        ("BIG5TOUTF8", "a140 a141 a15a a161 a17e a1a1 b040 b041 b05a b061 b07e b0a1 b0fe "
                       "e040 e041 e05a e061 e07e e0a1 e0fe f940 f941 f95a f961 f97e f9a1"),
        ("GBK1TOUTF8", "a1a1 a1fe b041 b05a b061 b07e b080 b081 b0a1 b0fe c841 c85a c861 c87e c880 c881 "
                       "c8a1 c8fe e041 e05a e061 e07e e080 e081 e0a1 e0fe f941 f95a f961 f97e f980 f981"),
        ("CP949TOUTF8", "a141 a15a a161 a181 a1a1 a1fe b041 b05a b061 b081 b0a1 b0fe c8a1 c8fe e0a1 e0fe f9a1 f9fe"),
        ("EUCKRTOUTF8", "a1a1 a1fe b0a1 b0fe c8a1 c8fe e0a1 e0fe f9a1 f9fe"),
    ):
        raw = bytes.fromhex(pairs)
        text = raw.decode(WIRE_SAMPLES[name][0])
        if name == "BIG5TOUTF8":
            # The pinned mapping for B0 5A uses the compatibility ideograph.
            text = text.replace("\u8c48", "\uf900")
        case = wire_fixture(name, raw, text, raw)
        case.update(id="encoding-pairs-" + name.lower(), exact_files=True, covers=["charset:" + name])
        yield case


def encoding_fixtures(nightly):
    yield from double_byte_fixtures()
    yield hash_fixture()
    yield from single_byte_fixtures()
    for charset, (codec, text) in WIRE_SAMPLES.items():
        raw = text.encode(codec)
        reply = text.encode() if codec == "cp437" else raw
        yield wire_fixture(charset, raw, text, reply)
        if nightly:
            yield wire_fixture(charset, raw, text, reply, partition=True)

    for charset, (codec, text) in RAW_SAMPLES.items():
        raw = text.encode(codec)
        tokens = [raw[:1], raw[1:]] if charset == "ASCII" else [raw]
        source = b"#list ch tokenize {A" + raw + b"B}\n#line log {chars.log} {&ch[]:$ch[]}\n"
        cells = [b"A", *tokens, b"B"]
        expected = str(len(cells)).encode() + b":" + b"".join(b"{" + c + b"}" for c in cells) + b"\n"
        yield script_fixture("encoding-read-" + charset.lower(),
                             f"#config {{charset}} {{{charset}}}\n#read {{raw.tin}}", [], suite="encoding",
                             files={"raw.tin": {"hex": source.hex()}},
                             file_bytes={"work/chars.log": {"hex": expected.hex()}})

    yield script_fixture("encoding-columns", """#config {charset} {UTF-8}
#format out {%6s|%-6s|%.3s} {A中} {é中} {é中😀}
#showme {[$out]}
#format widths {%L:%L:%L:%L} {é} {é} {界} {A😀界}
#showme {[$widths]}""", ["[   A中|é中   |é中]", "[1:1:2:5]"], suite="encoding")
    yield script_fixture("encoding-escapes", r"""#config {charset} {UTF-8}
#showme {ESC[\u{e9}\u{7ff}\u1000\u20ac\u{1f600}\U010348]}
#format out {%x:%x:%x:%x} {7fF} {1000} {ffff} {10ffff}
#showme {[$out]}""", ["ESC[é\u07ff\u1000€😀𐍈]", "[\u07ff:\u1000:\uffff:\U0010ffff]"], suite="encoding")

    ready = b"\x1b[0mREADY\x1b[0m\r\n"
    edited = "EDIT[é中X😀]\x1b[0m\r\n".encode()
    yield fixture("encoding-pty-wide", """#config {charset} {UTF-8}
#alias {editprobe} {#showme {EDIT[%0]}}
#alias {parityquit} {""" + DONE + """}
#showme {READY}
""", suite="encoding", driver="pty", raw_pty=["edited"],
                  required_bytes=[b"\x1b[2D".hex()], once=["EDIT[é中X😀]"],
                  screen_cells={"edited": [[22, 5, "é"], [22, 6, "中"], [22, 7, ""],
                                           [22, 8, "X"], [22, 9, "😀"], [22, 10, ""], [22, 11, "]"]]},
                  steps=[steps_for_ready("terminal", ready),
                         ["type", ("editprobe é中😀".encode() + b"\x1b[DX\r").hex()],
                         steps_for_ready("terminal", edited), ["screen", ["edited", edited.hex()]],
                         ["type", b"parityquit\r".hex()]])


# Explicit column widths for a stable subset of the pinned terminal tables.
# No platform wcwidth or client output is involved in the model.
GLYPH_WIDTHS = {"a": 1, "é": 1, "Ω": 1, "Я": 1, "\u07ff": 1, "\u0800": 1, "\u0fff": 1,
                "\u1000": 1, "€": 1, "中": 2, "한": 2, "😀": 2, "𐍈": 1, "\u0301": 0,
                "\ufffd": 1, "\U0010ffff": 1}


def encoding_commands(operations):
    yield "#config {charset} {UTF-8};#var word {}", None
    word = ""
    for glyph in operations:
        word += glyph
        command = ("#var word {${word}" + glyph + "};#list ch tokenize {$word};"
                   "#format info {%L:%A:%X} {$word} {$ch[-1]} {$ch[-1]}")
        width = sum(GLYPH_WIDTHS[ch] for ch in word)
        yield command, ("[$word][&ch[]][$info]", f"[{word}][{len(word)}][{width}:{ord(glyph)}:{ord(glyph):X}]")


def math_tree(rng, depth):
    if not depth:
        return rng.randrange(10)
    return [math_tree(rng, depth - 1), rng.choice(("+", "*")), math_tree(rng, rng.randrange(depth))]


def evaluate(tree):
    if isinstance(tree, int):
        return str(tree), tree
    left, op, right = tree
    a, x = evaluate(left)
    b, y = evaluate(right)
    return f"({a}{op}{b})", x + y if op == "+" else x * y


def simpler(tree):
    if isinstance(tree, list):
        left, op, right = tree
        yield left
        yield right
        for child in simpler(left):
            yield [child, op, right]
        for child in simpler(right):
            yield [left, op, child]
    elif tree:
        yield 0


def lifetime_commands(operations):
    """Model a variable, its observer and a separate class-owned variable."""
    yield "#var hits 0", None
    watching = member = False
    value = None
    hits = 0
    for action, operand in operations:
        if action == "set":
            value = operand
            hits += int(watching)
            command = f"#var subject {value}"
        elif action == "unset" and value is not None:
            value = None
            command = "#unvar subject"
        elif action == "watch" and not watching:
            watching = True
            command = "#event {VARIABLE UPDATED subject} {#math {hits} {$hits+1}}"
        elif action == "unwatch" and watching:
            watching = False
            command = "#unevent {VARIABLE UPDATED subject}"
        elif action == "create" and not member:
            member = True
            command = "#class shelf open;#var member yes;#class shelf close"
        elif action == "destroy" and member:
            member = False
            command = "#class shelf kill"
        else:
            raise ValueError("invalid lifetime transition")
        # Unset references are displayed literally by TinTin++.
        expected = f"[{value or '$subject'}][{'yes' if member else '$member'}][{hits}]"
        yield command, ("[$subject][$member][$hits]", expected)


def flow_commands(operations):
    """Render loop bodies three ways and model the visited indices independently."""
    yield "#var total 0;#var visits 0", None
    yield "#alias bump {#math total {$total + %1 * %2}}", None
    yield "#function plus {#local v 0;#math v {%1 + %2 * %3};#return {$v}}", None
    total = visits = 0
    for start, stop, control, pivot, form, weight in operations:
        update = {
            "direct": f"#math total {{$total + $idx * {weight}}}",
            "alias": f"bump $idx {weight}",
            "function": f"#var total {{@plus{{$total;$idx;{weight}}}}}",
        }[form]
        command = (f"#loop {start} {stop} idx {{#if {{$idx == {pivot}}} {{#{control}}};"
                   + update + ";#math visits {$visits+1}}")
        step = 1 if start <= stop else -1
        indices = list(range(start, stop + step, step))
        if control == "break":
            indices = indices[:indices.index(pivot)]
        else:
            indices.remove(pivot)
        visits += len(indices)
        total += weight * sum(indices)
        yield command, ("[$total][$visits]", f"[{total}][{visits}]")


# Each spelling and its display value are specified independently of the clients.
# None omits the argument, while {} passes an explicit empty one.
CALL_ARGUMENTS = {
    None: "", "{}": "", "word": "word", "{a b}": "a b", "{ }": " ",
    "{a;b}": "a;b", r"a\;b": "a;b", "{{a;b} c}": "{a;b} c", "$word": "value",
}


def call_commands(operations):
    """Mix argument syntax and invocation paths while checking every signed write."""
    yield "#list cells create {{a}{b}{c}};#var word value", None
    yield "#alias store {#list cells set %1 {x%2}};#alias relay {store}", None
    yield "#function wrapped {#return {x%1}}", None
    cells = ["a", "b", "c"]
    for form, index, spelling in operations:
        if form == "function":
            command = f"#list cells set {index} {{@wrapped{{{spelling or ''}}}}}"
        else:
            command = f"{form} {index}" + ("" if spelling is None else f" {spelling}")
        cells[index - 1 if index > 0 else index] = "x" + CALL_ARGUMENTS[spelling]
        expected = "".join("{" + cell + "}" for cell in cells)
        yield command, ("$cells[]", expected)


def commands(operations, kind):
    if kind == "encoding":
        yield from encoding_commands(operations)
    elif kind == "flow":
        yield from flow_commands(operations)
    elif kind == "calls":
        yield from call_commands(operations)
    elif kind == "lifetime":
        yield from lifetime_commands(operations)
    elif kind == "math":
        for tree in operations:
            expression, result = evaluate(tree)
            yield f"#math {{number}} {{{expression}}}", ("[$number]", f"[{result}]")
    else:
        values = []
        for action, value in operations:
            if action == "add":
                values.append(value)
                command = f"#list {{model}} {{add}} {{{value}}}"
            elif action == "delete" and values:
                values.pop(0)
                command = "#list {model} {delete} {1}"
            else:
                raise ValueError("invalid list transition")
            query = "[&model[]]" + "".join(f"[$model[{i+1}]]" for i in range(len(values)))
            expected = f"[{len(values)}]" + "".join(f"[{v}]" for v in values)
            yield command, (query, expected)


def generated_case(id_, seed, operations, kind):
    script, expectations = [], []
    for command, checkpoint in commands(operations, kind):
        script.append(command)
        if checkpoint:
            query, expected = checkpoint
            prefix = f"MODEL[{len(expectations)}]="
            script.append(f"#showme {{{prefix}{query}}}")
            expectations.append(prefix + expected)
    generation = {"version": MODEL_VERSION, "seed": seed, "kind": kind, "operations": operations}
    if kind == "encoding":
        return script_fixture(id_, "\n".join(script), expectations, generation=generation, suite="encoding")
    if kind in ("flow", "calls"):
        return script_fixture(id_, "\n".join(script), expectations, generation=generation)
    return fixture(id_, "\n".join([*script, DONE]), suite="generated", model=expectations,
                   generation=generation)


def generated_fixtures(nightly):
    seeds = (*SEEDS, *range(20)) if nightly else SEEDS
    for seed in seeds:
        glyphs = random.Random(seed).sample(list(GLYPH_WIDTHS), len(GLYPH_WIDTHS) if nightly else 10)
        yield generated_case(f"encoding-seed-{seed}", seed, glyphs, "encoding")
        rng = random.Random(seed)
        expressions = [math_tree(rng, rng.randint(1, 3)) for _ in range(14 if nightly else 7)]
        yield generated_case(f"math-seed-{seed}", seed, expressions, "math")
        operations, size = [], 0
        for i in range(25 if nightly else 11):
            # Keep every value visible within a single 80-column checkpoint.
            add = not size or size < 10 and rng.choice((True, True, False))
            operations.append(["add" if add else "delete", f"v{i}"])
            size += 1 if add else -1
        yield generated_case(f"list-seed-{seed}", seed, operations, "list")
        actions = ["watch", "create", "set", "destroy", "unwatch", "set", "unset"]
        watching = member = defined = False
        for _ in range(20 if nightly else 7):
            choices = ["set", "unwatch" if watching else "watch", "destroy" if member else "create"]
            action = rng.choice(choices + (["unset"] if defined else []))
            actions.append(action)
            if action in ("watch", "unwatch"):
                watching = not watching
            elif action in ("create", "destroy"):
                member = not member
            else:
                defined = action == "set"
        operations = [[action, f"v{i}"] for i, action in enumerate(actions)]
        yield generated_case(f"lifetime-seed-{seed}", seed, operations, "lifetime")
        # Independent random stream so changes to other generators cannot perturb these programs.
        flow = random.Random(seed)
        operations = []
        for _ in range(24 if nightly else 10):
            limit = flow.randint(2, 6)
            start, stop = flow.choice(((1, limit), (limit, 1)))
            operations.append([start, stop, flow.choice(("break", "continue")), flow.randint(1, limit),
                               flow.choice(("direct", "alias", "function")), flow.randint(1, 5)])
        yield generated_case(f"script-flow-seed-{seed}", seed, operations, "flow")

        calls = random.Random(seed)
        operations = [[calls.choice(("store", "relay", "function")), calls.choice((-3, -2, -1, 1, 2, 3)),
                       calls.choice(tuple(CALL_ARGUMENTS))] for _ in range(24 if nightly else 10)]
        yield generated_case(f"script-calls-seed-{seed}", seed, operations, "calls")


def all_cases(nightly=False):
    yield from encoding_fixtures(nightly)
    yield from calendar_fixtures()
    yield from daemon_fixtures()
    yield from command_fixtures()
    yield from display_fixtures()
    yield from mapper_fixtures()
    yield from port_fixtures()
    yield from legacy_fixtures()
    yield from script_fixtures()
    yield from script_edges()
    yield fixture("banner-suppressed", DONE, counts={"T I N T I N": 0, "To connect to": 0})
    yield fixture("parser-separators", "#showme {A;B};#showme {nested {x} end}\n" + DONE,
                  expect=["A;B", "nested {x} end"])
    yield fixture("timer-cancel", """#showme {START_TIMER}
#delay {cancelme} {#showme {CANCELED_TIMER_FIRED}} {0.05}
#undelay {cancelme}
#delay {0.15} {""" + DONE + "}", expect=["START_TIMER"], counts={"CANCELED_TIMER_FIRED": 0},
                  min_elapsed=0.10)
    yield fixture("class-destroy-event", """#event {CLASS DESTROYED} {#showme {DESTROYED[%0]}}
#class {probe} {open}
#alias {class_alias} {#nop}
#class {probe} {kill}
#class {probe} {kill}
""" + DONE, expect=["DESTROYED[probe]"], once=["DESTROYED[probe]"],
                  audit_only="upstream fires CLASS DESTROYED twice")
    nest = (TESTS / "nest_class_test.tin").read_text().split("#nop destroy_class:", 1)[0]
    yield fixture("nest-queries", nest + DONE, expect=["SIZE ROOT: 3", "SIZE NESTED: 2",
                                                       "VAL NESTED: 8", "CAT NESTED: r%%"])
    yield fixture("parser-malformed", "#read {broken.tin}\n" + DONE,
                  files={"broken.tin": "#showme {BEFORE_BAD_BRACE}\n#showme {unterminated\n"},
                  expect=["MISSING 1 '}' BETWEEN LINE 1 AND 3."])
    # Validator tests 4.1–4.4 assume two startup lines in scrollback.
    yield fixture("validator-local", "#showme {PRE1}\n#showme {PRE2}\n#test validate\n#showme {ERRORS[$error]}\n" + DONE,
                  files={"validate.h": (TESTS.parent / "src/validate.h").read_text()},
                  expect=["PRE1", "PRE2", "ERRORS[0]"])
    yield from files_fixtures()
    yield from help_fixtures()
    yield from telnet_fixtures()
    yield from output_fixtures()
    yield from network_fixtures(nightly)
    yield from pty_fixtures()
    yield from terminal_fixtures()
    yield from chat_fixtures()
    yield from chat_peer_fixtures()
    yield from generated_fixtures(nightly)
