"""Isolated port server, served Telnet and MSDP/GMCP wire contracts."""

import zlib

from case_helpers import fixture, steps_for_ready

# WILL MCCP4, DO TTYPE/NAWS/NEW-ENVIRON, WILL CHARSET/MSDP/MSSP/MCCP2/3/GMCP.
HELLO = bytes.fromhex("fffb58 fffd18 fffd1f fffd27 fffb2a fffb45 fffb46 fffb56 fffb57 fffbc9")
DO = b"\xff\xfd"
WILL = b"\xff\xfb"
END = b"\xff\xf0"


def sb(option, payload):
    return bytes([255, 250, option]) + payload + END


def send(data):
    return ["send", data.hex()]


def reply(data):
    return steps_for_ready("server-to-client", data)


def port(name, data, response=b"", *, setup="", connect="", events="", expect=(), covers=(),
         steps=None, telnet=True, **checks):
    # Defer shutdown until the disconnect callback has returned. No timing
    # assumptions about socket reads are needed to end the scenario.
    script = """#event {PORT INITIALIZED} {#showme {INIT[%0][%1]}}
#event {PORT UNINITIALIZED} {#showme {CLOSED[%0][%1]}}
#event {PORT DISCONNECTION} {#showme {BYE[%0][%1][%2]};#delay 0.05 {#showme {PARITY_DONE};#end}}
#event {PORT RECEIVED MESSAGE} {#showme {MSG[%3][%4]}}
#event {PORT CONNECTION} {#port name %0 peer;#showme {JOIN[%1][%2]}""" + connect + """}
#port initialize srv 4050
"""
    script += events + "\n" + setup + "\n#showme {PORT_READY}"
    if steps is None:
        steps = [send(data), ["eof", None]]
    wire = (HELLO if telnet else b"") + response
    return fixture("port-" + name, script, suite="port", driver="port", steps=steps,
                   expect=["INIT[srv][4050]", "PORT_READY", "JOIN[127.0.0.1][0]", *expect,
                           "BYE[peer][127.0.0.1][0]", "PARITY_DONE", "CLOSED[srv][4050]"],
                   stderr="", exact_files=True, covers=list(covers), **{"server-to-client": {"hex": wire.hex()}},
                   **checks)


def peer_cases():
    yield port("lifecycle", "Café 猫\r\n".encode(),
               events="#event {PORT MESSAGE} {#showme {OUT[%1]}}",
               expect=["MSG[Café 猫][Café 猫]", "OUT[<PORT> Café 猫]", "<PORT> Café 猫"],
               covers=["command:port", "port:INITIALIZE", "port:UNINITIALIZE", "port:NAME",
                       "event:PORT INITIALIZED", "event:PORT CONNECTION", "event:PORT MESSAGE",
                       "event:PORT RECEIVED MESSAGE", "event:PORT DISCONNECTION", "event:PORT UNINITIALIZED"])

    yield port("line-endings", b"A\r\nB\n\rC\r\0D\n\nunfinished",
               expect=["MSG[A][A]", "MSG[B][B]", "MSG[C][C]", "MSG[D][D]", "MSG[][]", "<PORT> \x1b[0m"],
               counts={"MSG[": 5, "unfinished": 0}, covers=["event:PORT RECEIVED MESSAGE"])
    yield port("ansi", "a\x1b[31m猫\x1b[0m😀\n".encode(),
               expect=["MSG[a\x1b[31m猫\x1b[0m😀][a猫😀]"], covers=["event:PORT RECEIVED MESSAGE"])
    yield port("plain", b"hello\n", setup="#config telnet off", telnet=False,
               expect=["MSG[hello][hello]"], covers=["config:TELNET"])

    # The raw and ANSI-stripped event fields must both preserve malformed
    # bytes. A valid wide glyph and a second line check parser recovery.
    for name, raw in (("overlong", b"\xc0\xaf"), ("surrogate", b"\xed\xa0\x80"),
                      ("out-of-range", b"\xf4\x90\x80\x80"), ("interrupted", b"\xf0\x9f"),
                      ("stray", b"\x80"), ("literal-iac", b"\xff")):
        line = raw + "猫!".encode()
        payload = line.replace(b"\xff", b"\xff\xff") + b"\nnext\n"
        event = b"MSG[" + line + b"][" + line + b"]"
        yield port("raw-" + name, payload, required_bytes=[event.hex()], expect=["MSG[next][next]"],
                   counts={"MSG[": 2}, covers=["event:PORT RECEIVED MESSAGE"])

    # The acknowledgement is emitted on receipt of data, before line parsing.
    # It makes each cut a real read boundary, even on a fast loopback socket.
    for name, parts, text in (
        ("utf8", [b"a\xe7", b"\x8c", b"\xab!\n"], "a猫!"),
        ("emoji", [b"\xf0\x9f", b"\x98\x80", b"e\xcc\x81\r", b"\n"], "😀e\u0301"),
        ("negotiation", [b"pre\xff", b"\xfd", b"*post\n"], "prepost"),
        ("subnegotiation", [b"a\xff\xfa\x1f\x00", b"P\x00\x18\xff", b"\xf0b\n"], "ab"),
    ):
        steps = []
        for part in parts:
            steps.extend([send(part), reply(b"ACK\n")])
        extra = sb(42, b"\x01 UTF-8") if name == "negotiation" else b""
        yield port("split-" + name, None, b"ACK\n" * len(parts) + extra,
                   steps=steps + [["eof", None]], events="#event {PORT RECEIVED DATA} {#port send all ACK}",
                   expect=[f"MSG[{text}][{text}]"], counts={"MSG[": 1},
                   covers=["event:PORT RECEIVED DATA", "port:SEND"])

    yield port("settings", b"hello\n", setup="""#port flag private on
#port flag dnd on
#port info
#port flag dnd off
#port color red
#port prefix {庭> }
#port info""", once=["Remote connections are no longer accepted.", "DND                  : On",
                     "DND                  : Off", "Prefix               : 庭> ", r"Color                : \e[22;38;5;124m"],
               expect=["庭> hello"], covers=["port:FLAG", "port:INFO", "port:COLOR", "port:PREFIX"])
    yield port("group", b"hey\n", "café\n".encode(),
               connect=";#port group peer guild;#port send guild {café};#port who;#port group",
               expect=["You set peer's group to 'guild'", "001            peer", "000 peer", "guild", "MSG[hey][hey]"],
               covers=["port:GROUP", "port:WHO", "port:SEND"])
    yield port("ignore", b"ignored\n", "Café\n世界\n".encode(),
               connect=";#port ignore peer;#port send peer {Café};#port send all {世界}",
               expect=["You are now ignoring peer.", "MSG[ignored][ignored]"],
               counts={"<PORT> ignored": 0}, covers=["port:IGNORE", "port:SEND"])
    yield port("proxy", b"ok\n", connect=";#port proxy peer missing",
               expect=["The session 'missing' could not be found.", "MSG[ok][ok]"], covers=["port:PROXY"])
    yield port("call-refused", b"ok\n", setup="#port call 127.0.0.1 4051",
               events="#event {SYSTEM ERROR} {#showme {ERR[%0][%1][%2][%3]}}",
               once=["ERR[(srv)][port_call: connect][111][Connection refused]", "Failed to connect to 127.0.0.1:4051"],
               expect=["MSG[ok][ok]"], covers=["port:CALL", "event:SYSTEM ERROR"])
    yield port("zap", None, connect=";#delay 0.03 {#port zap peer}",
               steps=[steps_for_ready("stdout", b"BYE[")], covers=["port:ZAP"])
    yield port("rank", b"ok\n", connect=";#port rank all spy;#port rank",
               expect=["You set everyone's rank to 'SPY'", "000 peer", "SPY", "MSG[ok][ok]"], covers=["port:RANK"])


def telnet_cases():
    def negotiation(name, request, response, messages, handlers):
        return port(name, request + b"tail\n", response, setup="#config telnet debug",
                    expect=[*messages, "MSG[tail][tail]"], covers=["iac_server:process_" + key for key in handlers])

    yield negotiation("ttype", WILL + b"\x18" + sb(24, b"\0VT100") + WILL + b"\x18",
                      sb(24, b"\x01") * 3 + b"\xff\xfe\x18", ["TTYPE RCVD VAL VT100."],
                      ["will_ttype", "sb_ttype_is"])
    for name, payload, rows, cols in (
        ("normal", b"\x00\x50\x00\x18", 24, 80),
        ("wide", b"\x02\x01\x01\x03", 259, 513),
        ("escaped", b"\x00\xff\xff\x01\x03", 259, 255),
        ("maximum", b"\xff" * 8, 65535, 65535),
    ):
        yield negotiation("naws-" + name, sb(31, payload), b"",
                          [f"NAWS RCVD ROWS {rows} COLS {cols}"], ["sb_naws"])
    yield negotiation("environment", WILL + b"'" + sb(39, b"\0\0SYSTEMTYPE\x01UNIX"),
                      sb(39, b"\x01\0SYSTEMTYPE") + sb(39, b"\x01"),
                      ["NEW-ENVIRON RCVD VAR KEY SYSTEMTYPE VAL UNIX"], ["will_new_environ", "sb_new_environ"])
    yield negotiation("charset", DO + b"*" + sb(42, b"\x02UTF-8"), sb(42, b"\x01 UTF-8"),
                      ["CHARSET RCVD ACCEPED VAL UTF-8"], ["do_charset", "sb_charset"])
    yield negotiation("eor", DO + b"\x19", b"", ["RCVD IAC DO EOR"], ["do_eor"])
    yield port("controls", b"a\xff\xec" b"b\xff\xed" b"c\xff\xee" b"d\n",
               setup="#config telnet debug", expect=["RCVD IAC EOF", "RCVD IAC SUSP", "RCVD IAC ABORT", "MSG[abcd][abcd]"],
               covers=["telcmd:EOF", "telcmd:SUSP", "telcmd:ABORT"])
    yield negotiation("mccp4-unsupported", DO + b"X" + sb(88, b"\x07"), sb(88, b"\xfc\x07"),
                      ["RCVD IAC DO MCCP4", "RCVD IAC SB MCCP4"], ["do_mccp4", "sb_mccp4"])
    yield port("mccp3", DO + b"W" + sb(87, b"") + zlib.compress("Café\n".encode()),
               events="#event {PORT LOG MESSAGE} {#showme {LOG[%0][%1][%4]}}",
               expect=["LOG[peer][127.0.0.1]", "MCCP3: Compression end", "MSG[Café][Café]"],
               covers=["iac_server:process_do_mccp3", "iac_server:process_sb_mccp3", "event:PORT LOG MESSAGE"])
    # A DO followed immediately by DONT produces a complete empty zlib stream.
    yield port("mccp2-stop", DO + b"V\xff\xfeVok\n", sb(86, b"") + bytes.fromhex("48c7030000000001"),
               expect=["MSG[ok][ok]"], covers=["iac_server:process_do_mccp2", "iac_server:process_dont_mccp2"])
    status = (b"\x01NAME\x02TINTIN COMMANDER\x01PLAYERS\x021\x01UPTIME\x02@UPTIME@\x01PORT\x024050"
              b"\x01CODEBASE\x02TinTin++\x01WEBSITE\x02https://tintin.sourceforge.io"
              b"\x01FAMILY\x02TINTIN\x01INTERMUD\x02Arachnos\x01ANSI\x021\x01MCCP\x021\x01MSDP\x021"
              b"\x01UTF-8\x021\x01VT100\x021\x01XTERM 256 COLORS\x021")
    yield port("mssp", DO + b"F", sb(70, status), mssp=True, covers=["iac_server:process_do_mssp"])


def msdp(command, *values):
    return sb(69, b"\x01" + command.encode() + b"".join(b"\x02" + value.encode() for value in values))


def listing(name, values):
    items = b"".join(b"\x02" + value.encode() for value in values)
    return sb(69, b"\x01" + name.encode() + b"\x02\x05" + items + b"\x06")


def fields(pairs):
    return sb(69, b"".join(f"\x01{name}\x02{value}".encode() for name, value in pairs))


# Ordered by the pinned table. The server initializes screen dimensions
# before a terminal reports character dimensions, which start out empty.
SCREEN = {
    "SCREEN_CHARACTER_HEIGHT": "", "SCREEN_CHARACTER_WIDTH": "",
    "SCREEN_COLS": "80", "SCREEN_FOCUS": "1", "SCREEN_HEIGHT": "384",
    "SCREEN_LOCATION_HEIGHT": "0", "SCREEN_LOCATION_WIDTH": "0", "SCREEN_MINIMIZED": "0",
    "SCREEN_ROWS": "24", "SCREEN_WIDTH": "800",
}
COMMANDS = ["LIST", "REPORT", "RESET", "SEND", "UNREPORT"]
LISTS = {
    "COMMANDS": COMMANDS,
    "CONFIGURABLE_VARIABLES": ["ARACHNOS_DEVEL", "ARACHNOS_MUDLIST", "MAP_ROOM_INFO"],
    "LISTS": ["COMMANDS", "CONFIGURABLE_VARIABLES", "LISTS", "REPORTABLE_VARIABLES",
              "REPORTED_VARIABLES", "SENDABLE_VARIABLES"],
    "REPORTABLE_VARIABLES": ["ARACHNOS_DEVEL", "MAP_ROOM_INFO", *SCREEN],
    "REPORTED_VARIABLES": [],
    "SENDABLE_VARIABLES": [*SCREEN, "SPECIFICATION"],
}
SPEC = "http://tintin.sourceforge.net/msdp"


def exchange(name, pairs, covers):
    # Require a complete reply before the next request. In particular, the
    # pulse loop batches updates to reported variables before transmission.
    steps = []
    expected = bytearray()
    for request, response in pairs:
        steps.extend([send(request), reply(response)])
        expected.extend(response)
    return port(name, None, expected, steps=steps + [["eof", None]], covers=covers)


def subscription(command, target, remaining):
    initial = fields([("SCREEN_COLS", "80"), ("SCREEN_ROWS", "24")])
    listed = msdp("LIST", "REPORTED_VARIABLES")
    return exchange(command.lower() + "-" + target.lower().replace("_", "-"), [
        (DO + b"E" + msdp("REPORT", "SCREEN_ROWS", "SCREEN_COLS"), initial),
        (listed, listing("REPORTED_VARIABLES", ["SCREEN_COLS", "SCREEN_ROWS"])),
        (msdp(command, target) + listed, listing("REPORTED_VARIABLES", remaining)),
        (msdp("REPORT", "SCREEN_ROWS"), fields([("SCREEN_ROWS", "24")])),
        (listed, listing("REPORTED_VARIABLES", [*remaining, "SCREEN_ROWS"])),
    ], ["msdp:REPORT", "msdp:" + command, "msdp:REPORTED_VARIABLES"])


def msdp_cases():
    handlers = ["iac_server:process_do_msdp", "iac_server:process_sb_msdp"]
    for name, values in LISTS.items():
        covers = ["msdp:LIST", "msdp:" + name, *handlers]
        if name == "CONFIGURABLE_VARIABLES":
            covers.extend("msdp:" + item for item in values)
        yield exchange("list-" + name.lower().replace("_", "-"),
                       [(DO + b"E" + msdp("LIST", name), listing(name, values))], covers)

    yield exchange("screen-values", [(DO + b"E" + msdp("SEND", *reversed(SCREEN)), fields(SCREEN.items()))],
                   ["msdp:SEND", *("msdp:" + name for name in SCREEN)])
    yield exchange("specification", [(DO + b"E" + msdp("SEND", "SPECIFICATION"),
                                     fields([("SPECIFICATION", SPEC)]))], ["msdp:SPECIFICATION"])
    yield exchange("unknown-variable", [(DO + b"E" + msdp("SEND", "MISSING", "SCREEN_ROWS", "SCREEN_ROWS"),
                                        fields([("SCREEN_ROWS", "24")]))], ["msdp:SEND"])
    yield exchange("array-request", [(DO + b"E" + sb(69, b"\x01SEND\x02\x05\x02SCREEN_ROWS\x02SCREEN_COLS\x06"),
                                     fields([("SCREEN_COLS", "80"), ("SCREEN_ROWS", "24")]))], ["msdp:SEND"])
    yield subscription("UNREPORT", "SCREEN_ROWS", ["SCREEN_COLS"])
    yield subscription("RESET", "REPORTABLE_VARIABLES", [])
    yield exchange("gmcp-list", [(DO + b"\xc9" + sb(201, b'MSDP {"LIST":"COMMANDS"}'),
                                 sb(201, b'MSDP {"COMMANDS":["LIST","REPORT","RESET","SEND","UNREPORT"]}'))],
                   ["iac_server:process_do_gmcp", "iac_server:process_sb_gmcp"])


def port_fixtures():
    yield from peer_cases()
    yield from telnet_cases()
    yield from msdp_cases()


def port_regressions():
    # Pinned C indexes past the two rank names for SCOUT, drops the final
    # JSON quote for scalars and mutates the table when resetting this list.
    yield port("scout", b"ok\n", connect=";#port rank peer scout;#port rank;#port rank all spy;#port rank",
               expect=["YOU SET peer'S RANK TO 'SCOUT'", "000 peer", "SCOUT",
                       "You set everyone's rank to 'SPY'", "000 peer", "SPY", "MSG[ok][ok]"], covers=["port:RANK"])
    yield exchange("gmcp-values", [(DO + b"\xc9" + sb(201, b'MSDP {"SEND":["SCREEN_ROWS","SCREEN_COLS"]}'),
                                   sb(201, b'MSDP {"SCREEN_COLS":"80","SCREEN_ROWS":"24"}'))],
                   ["iac_server:process_sb_gmcp"])
    yield subscription("RESET", "REPORTED_VARIABLES", [])
    yield port("short-naws", None, steps=[
        send(sb(31, b"\x00\x50") + b"ok\n"), steps_for_ready("stdout", b"MSG[ok][ok]"),
        send(sb(31, b"\x00\x51\x00\x19") + b"end\n"), ["eof", None],
    ], setup="#config telnet debug", expect=["MSG[ok][ok]", "NAWS RCVD ROWS 25 COLS 81", "MSG[end][end]"],
               counts={"NAWS RCVD ROWS": 1}, covers=["iac_server:process_sb_naws"])
    yield port("escaped-se", sb(31, b"\x00\xff\xff\xf0\x01") + b"end\n",
               setup="#config telnet debug", expect=["NAWS RCVD ROWS 61441 COLS 255", "MSG[end][end]"],
               covers=["iac_server:process_sb_naws"])
    # A false terminator would expose the rest of the frame as a message.
    # Make the peer wait at exactly that boundary before sending the tail.
    for name, option, prefix in (
        ("unknown", 100, b""), ("ttype", 24, b"\0"), ("environment", 39, b"\0\0NAME\x01"),
        ("charset", 42, b"\x02"), ("msdp", 69, b"\x01TEST\x02"), ("gmcp", 201, b"M "),
    ):
        frame = sb(option, prefix + b"x\xff\xff\xf0hidden\xff\xff")
        cut = frame.index(b"hidden")
        yield port("escaped-" + name, None, steps=[
            send(b"part\n" + frame[:cut]), steps_for_ready("stdout", b"MSG[part][part]"),
            send(frame[cut:] + b"end\n"), ["eof", None],
        ], expect=["MSG[part][part]", "MSG[end][end]"], counts={"MSG[": 2, "hidden": 0})
