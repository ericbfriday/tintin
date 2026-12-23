"""Versioned fixtures and bounded stateful generators for the parity runner."""

from pathlib import Path
import random
import re
import zlib

TESTS = Path(__file__).resolve().parents[1]
DONE = "#showme {PARITY_DONE};#end"
MODEL_VERSION = 2
SEEDS = (23, 62, 973, 2026)
LEGACY = {
    "smoke_test": ["SMOKE TEST STARTING...", "SMOKE TEST SUCCESS"],
    "list_test": ["LIST 1: a ; b ; c", "LIST 2 SIZE: 13"],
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


def fixture(id_, script=None, *, suite="core", driver="headless", **kwargs):
    return {"id": id_, "suite": suite, "driver": driver, "script": script, **kwargs}


def legacy_fixtures():
    for name, checks in LEGACY.items():
        script = (TESTS / (name + ".tin")).read_text()
        script, replacements = re.subn(r"(?<!\w)#end\b", DONE, script)
        if replacements != 1:
            raise ValueError(f"expected one #end in {name}")
        yield fixture(name.replace("_", "-"), script, expect=checks)


def steps_for_ready(stream, token):
    return ["ready", [stream, token.hex()]]


def tcp(id_, script, steps, expect, *, host="127.0.0.1", **kwargs):
    kwargs.setdefault("once", expect)
    return fixture(id_, script, suite="network", driver="tcp", steps=steps, expect=expect,
                   host=host, **kwargs)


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
    ], [], second_session=True)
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
#map destroy
#map read {first.map}
#map goto {1}
#map write {second.map}
""" + DONE, suite="files", present=["work/first.map", "work/second.map"],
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


def commands(operations, kind):
    if kind == "lifetime":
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
    return fixture(id_, "\n".join([*script, DONE]), suite="generated", model=expectations,
                   generation={"version": MODEL_VERSION, "seed": seed, "kind": kind,
                               "operations": operations})


def generated_fixtures(nightly):
    seeds = (*SEEDS, *range(20)) if nightly else SEEDS
    for seed in seeds:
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


def all_cases(nightly=False):
    yield from legacy_fixtures()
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
    yield from network_fixtures(nightly)
    yield from pty_fixtures()
    yield from chat_fixtures()
    yield from generated_fixtures(nightly)
