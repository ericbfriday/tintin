#!/usr/bin/env python3
"""Reconcile pinned C tables, help topics, and port manifest with the corpus."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import subprocess

from build_reference import REFERENCE, ROOT
from cases import RAW_SAMPLES, WIRE_SAMPLES, all_cases

# These names come from the pinned event table. Keep them separate from
# the similarly named callbacks the corresponding C code actually emits.
GAP_NOTES = {
    "event:MAP LOCATION": "The pinned mapper dispatches MAP MOUSE LOCATION.",
    "event:SCREEN FILL": "The pinned split handler dispatches SCREEN SPLIT FILL.",
    "event:SIGHUB": "The pinned signal handler dispatches SIGHUP.",
    "event:SYSTEM CRASH": "Fatal signal handling needs a separate crash recovery check.",
    "iac_client:client_recv_do_naws": "Only intercepted DO offers are compared. Window reports have independent Zig checks.",
}

TABLES = {
    "command": ("command.c", "command_table", "Command variants, invalid inputs, and interactions need cases."),
    "charset": ("tables.c", "charset_table", "Character repertoire, malformed input and mode changes need broader cases."),
    "config": ("config.c", "config_table", "Option values, defaults, and transitions need cases."),
    "event": ("tables.c", "event_table", "Triggers, arguments, ordering, and lifecycle need cases."),
    "telopt": ("tables.c", "telopt_table", "Option support, direction, and negotiation state need cases."),
    "iac_client": ("telopt_client.c", "iac_client_table", "Exact parser chunks and supported branches need cases."),
    "iac_server": ("telopt_server.c", "iac_server_table", "More malformed frames and compression transitions need cases."),
    "help": ("help.c", "help_table", "Abbreviations, cross-references and documented examples need more cases."),
    "list": ("list.c", "array_table", "List index, value, and malformed variants need cases."),
    "class": ("class.c", "class_table", "Class persistence, lifecycle, and callback cases are incomplete."),
    "line": ("line.c", "line_table", "Command wrappers and flag interactions need cases."),
    "log": ("log.c", "log_table", "Log modes, recovery, and permissions need cases."),
    "map": ("tables.c", "map_table", "Route selection, edits, and malformed maps need cases."),
    "path": ("tables.c", "path_table", "Walking, reversal, and serialization need cases."),
    "buffer": ("tables.c", "buffer_table", "Scrollback, rendering, and boundary variants need cases."),
    "chat": ("tables.c", "chat_table", "Multiple peers, partial frames and file transfer retries need cases."),
    "daemon": ("tables.c", "daemon_table", "Multiple daemons, stale sockets and partial input need more cases."),
    "port": ("tables.c", "port_table", "Multiple peers, reconnects and outbound connections need cases."),
    "cursor": ("tables.c", "cursor_table", "Wrapped input and interactions between modes need more cases."),
    "edit": ("tables.c", "edit_table", "Editor lifecycle and persistence need cases."),
    "history": ("tables.c", "history_table", "History persistence and special keys need cases."),
    "draw": ("draw.c", "draw_table", "Rendering and screen-cell cases are incomplete."),
    "scan": ("scan.c", "scan_table", "Input formats, EOF, and malformed files need cases."),
    "screen": ("screen.c", "screen_table", "Terminal state and rendering need cases."),
    "msdp": ("msdp.c", "msdp_table", "Dynamic updates, configurable values and simultaneous subscribers need cases."),
    "telcmd": ("tables.c", "telcmds", "Command state handling and directional coverage need cases."),
}

# Only link direct observations. A case link means partial coverage of the named entry.
LINKS = {
    "command:help": ["help-action", "help-escape-codes", "help-index"],
    "command:path": ["script-path-mapping", "script-path-save", "script-path-walk", "script-path-empty"],
    "event:END OF RUN": ["script-path-walk"],
    "config:RANDOM SEED": ["script-list-shuffle"],
    "config:MCCP": ["telnet-will-64"],
    "event:IAC ": ["telnet-msdp", "telnet-mssp", "telnet-zmp", "telnet-gmcp", "telnet-prompts"],
    "command:chat": ["chat-transfer", "chat-cancel"],
    "chat:INITIALIZE": ["chat-transfer"], "chat:CALL": ["chat-transfer"],
    "chat:SENDFILE": ["chat-transfer"], "chat:ACCEPT": ["chat-transfer"],
    "chat:CANCELFILE": ["chat-cancel"], "chat:MESSAGE": ["chat-cancel"],
    "event:CHAT MESSAGE": ["chat-transfer"], "event:VARIABLE UPDATED ": ["lifetime-seed-23", "script-event-order"],
    "event:RECEIVED INPUT": ["event-chunk10-test"],
    "class:CLOSE": ["lifetime-seed-23"], "map:GET": ["mapper-inverse"],
    "map:ROOMFLAG": ["mapper-cleanup"], "map:LINK": ["mapper-inverse"],
    "map:MOVE": ["mapper-inverse"], "command:draw": ["parse-test"],
    "draw:TABLE": ["parse-test"],
    "command:function": ["parse-test", "script-function-args", "script-function-order",
                         "script-function-separators", "script-substitution-order", "script-calls-seed-23"],
    "command:local": ["script-function-scope", "script-return-empty", "script-return-recursive"],
    "command:regexp": ["script-regexp", "script-regexp-remap", "script-regexp-nested", "script-regexp-syntax"],
    "command:return": ["parse-test", "script-return", "script-return-empty", "script-return-recursive"],
    "command:loop": ["parse-test", "script-flow-seed-23", "script-loop-boundaries"],
    "command:parse": ["parse-test", "script-iteration", "script-loop-parse"],
    "command:foreach": ["parse-test", "script-iteration", "script-loop-foreach"],
    "command:break": ["script-nested-loop", "script-while", "script-loop-foreach", "script-loop-parse"],
    "command:continue": ["script-nested-loop", "script-while", "script-loop-foreach", "script-loop-parse"],
    "command:while": ["script-while"], "command:elseif": ["script-branches"], "command:else": ["script-branches"],
    "command:switch": ["script-branches"], "command:case": ["script-branches"], "command:default": ["script-branches"],
    "command:nop": ["script-separators"],
    "telopt:NEW-ENVIRON": ["tcp-environment"], "iac_client:client_recv_sb_new_environ": ["tcp-environment"],
    "command:action": ["trigger-mask-test", "script-action"],
    "command:alias": ["class-destroy-event", "pty-edit-history-resize", "script-alias-args", "script-alias-forward",
                      "script-alias-trailing", "script-alias-chain", "script-alias-captures",
                      "script-alias-recursion", "script-alias-braces", "script-alias-digits",
                      "script-alias-redefine", "script-alias-priority", "script-alias-bounds",
                      "script-calls-seed-23"],
    "command:button": ["script-button-bounds"], "command:unalias": ["script-alias-priority"],
    "command:replace": ["script-replace-captures", "script-replace-boundaries"],
    "command:buffer": ["buffer-clear-test"],
    "command:cat": ["nest-queries"], "command:class": ["class-destroy-event"],
    "command:config": ["pty-edit-history-resize"], "command:delay": ["variadic-test", "script-delay-name"],
    "command:end": ["smoke-test"], "command:event": ["event-chunk10-test", "class-destroy-event"],
    "command:format": ["math-format-test", "string-regression", "script-math-format", "encoding-columns",
                       "encoding-escapes", "encoding-seed-23"],
    "command:gag": ["trigger-mask-test"],
    "command:highlight": ["trigger-mask-test", "script-highlight-case"],
    "command:if": ["math-format-test", "script-branches"],
    "command:line": ["ignore-flush-test", "log-failed-open-recovery"],
    "command:list": ["list-test", "list-seed-23", "script-list-signed", "script-list-mutate",
                     "script-list-renumber", "script-list-table", "script-list-stable", "script-invalid-index",
                     "script-calls-seed-23"],
    "command:log": ["log-move-and-reopen"], "command:map": ["mapper-save-reload"],
    "command:math": ["math-seed-23", "math-format-test", "script-math-format", "script-invalid"],
    "command:read": ["parser-malformed", "variable-save-reload", "script-read-multiline", "script-read-lf",
                     "script-read-crlf", "script-read-eof", "script-read-escape-eof", "script-read-bad-brace",
                     "script-read-bad-comment", "script-unknown", "script-read-mixed", "script-read-cr",
                     "script-read-crlf-body", "script-read-escape-lines", "script-read-semicolon",
                     "script-read-bad-start"],
    "command:send": ["tcp-ipv4"], "command:session": ["tcp-ipv4", "tcp-ipv6"],
    "command:showme": ["smoke-test", "script-abbreviations", "script-escape-substitution"],
    "command:substitute": ["trigger-mask-test"], "command:unevent": ["event-chunk10-test"],
    "command:unvariable": ["variable-save-reload", "script-unset-empty", "script-key-order"],
    "command:variable": ["nest-queries", "list-variable-test", "script-nested-keys", "script-key-order"],
    "command:write": ["variable-save-reload"],
    "config:CHARSET": ["pty-edit-history-resize", "encoding-columns", "encoding-read-big5",
                       "encoding-wire-gbk1toutf8"],
    **{f"charset:{name}": [f"encoding-read-{name.lower()}"] for name in RAW_SAMPLES},
    **{f"charset:{name}": [f"encoding-wire-{name.lower()}"] for name in WIRE_SAMPLES},
    "cursor:BACKWARD": ["encoding-pty-wide"],
    "cursor:BACKSPACE": ["pty-edit-history-resize"],
    "cursor:HISTORY PREV": ["pty-edit-history-resize"],
    "event:CLASS DESTROYED": ["class-destroy-event"], "event:PROGRAM START": ["variadic-test"],
    "event:SESSION DISCONNECTED": ["tcp-immediate-eof"], "event:SCREEN RESIZE": ["pty-edit-history-resize"],
    "command:undelay": ["timer-cancel"], "command:test": ["validator-local"],
    "telopt:MCCP4": ["mccp4-stream", "mccp4-exact-fill"],
    "iac_client:client_recv_will_mccp4": ["mccp4-stream"],
    "iac_client:client_init_mccp4": ["mccp4-stream"],
    "telopt:MCCP2": ["mccp2-stream", "mccp2-inline-tail"],
    "telopt:ATCP": ["tcp-ipv4"],
    "iac_client:client_recv_will_mccp2": ["mccp2-stream"],
    "iac_client:client_init_mccp2:TELOPT_MCCP2": ["mccp2-stream"],
    "telcmd:SB": ["mccp2-stream"], "telcmd:SE": ["mccp2-stream"],
    "telcmd:WILL": ["tcp-ipv4", "mccp2-stream"], "telcmd:DONT": ["tcp-ipv4"],
    "telcmd:DO": ["mccp2-stream", "telnet-do-0"], "telcmd:WONT": ["telnet-will-0"],
    "telcmd:IAC": ["tcp-nvt"], "telcmd:GA": ["telnet-prompts"], "telcmd:EOR": ["telnet-prompts"],
    **{f"telcmd:{name}": ["telnet-controls"] for name in "NOP DMARK BRK IP AO AYT EC EL".split()},
    "iac_client:client_mark_prompt:GA": ["telnet-prompts"],
    "iac_client:client_mark_prompt:EOR": ["telnet-prompts"],
    "iac_client:client_init_mccp2:TELOPT_MCCP1": ["telnet-mccp1"],
    "iac_client:client_recv_do_sga": ["telnet-do-0"],
    "iac_client:client_recv_will_sga": ["telnet-will-0"],
    "iac_client:client_recv_do_echo": ["telnet-do-0"],
    "iac_client:client_recv_will_echo": ["telnet-will-0"],
    "iac_client:client_recv_wont_echo": ["telnet-will-0"],
    "iac_client:client_recv_will_mccp3": ["telnet-will-64"],
    "iac_client:client_recv_dont_mccp3": ["telnet-do-64"],
    "iac_client:client_recv_will_mssp": ["telnet-will-64"],
    "iac_client:client_recv_dont_ttype": ["telnet-terminal-type"],
    "iac_client:client_recv_sb_ttype": ["telnet-terminal-type"],
    "iac_client:client_recv_sb_tspeed": ["telnet-speed"],
    **{f"iac_client:client_recv_sb_{name}": [f"telnet-{name}"]
       for name in ("msdp", "mssp", "gmcp", "zmp", "charset")},
    "class:OPEN": ["class-destroy-event"], "class:KILL": ["class-destroy-event"],
    **{f"path:{op}": ["script-path-" + case] for case, ops in (
        ("mapping", "NEW END START STOP CREATE DESTROY GET"),
        ("save", "LOAD SAVE INSERT SWAP"), ("zip", "ZIP UNZIP"),
        ("position", "MOVE GOTO DELETE"), ("walk", "WALK RUN UNDO"),
        ("display", "MAP SHOW DESCRIBE"),
    ) for op in ops.split()},
    **{f"list:{op}": ["script-list-" + case] for case, ops in (
        ("explode", "EXPLODE LENGTH COLLAPSE"), ("copy", "COPY NUMERATE CLEAR CLR SIZE"),
        ("filter", "FILTER FND"), ("shuffle", "SHUFFLE SRT"), ("refine", "REVERSE SIMPLIFY"),
    ) for op in ops.split()},
    "list:REFINE": ["script-list-refine", "script-list-truth", "list-test"],
    "list:ADD": ["list-variable-test", "list-seed-23"], "list:DELETE": ["list-seed-23", "script-list-mutate"],
    "list:TABULATE": ["list-variable-test"], "list:TOKENIZE": ["list-test", "encoding-seed-23", "encoding-read-gb18030"],
    "list:INSERT": ["script-list-order", "script-list-mutate", "script-invalid-index"],
    "list:CREATE": ["script-list-order"],
    "list:SET": ["script-list-order", "script-list-mutate", "script-invalid-index", "script-calls-seed-23"],
    "list:SWAP": ["script-list-mutate"], "list:FIND": ["script-list-mutate", "script-invalid-index"],
    "list:GET": ["script-list-signed", "script-invalid-index"],
    "list:ORDER": ["script-list-renumber", "script-list-table", "script-list-stable"],
    "list:SORT": ["script-list-renumber", "script-list-table", "script-list-stable"],
    "list:INDEXATE": ["script-list-table", "script-list-stable"],
    "line:SUBSTITUTE": ["script-substitution"],
    "line:IGNORE": ["ignore-flush-test"], "line:LOG": ["log-failed-open-recovery", "script-log-order"],
    "log:MOVE": ["log-move-and-reopen"], "map:CREATE": ["mapper-save-reload"],
    "map:DESTROY": ["mapper-save-reload"], "map:DIG": ["mapper-save-reload"], "map:GOTO": ["mapper-save-reload"],
    "map:READ": ["mapper-save-reload"], "map:WRITE": ["mapper-save-reload"],
    "buffer:CLEAR": ["buffer-clear-test"], "buffer:GET": ["buffer-clear-test"],
}

MANIFEST = {
    1: ([], "Existing Linux ABI test covers selected modules; frozen copies and target matrix need auditing."),
    2: (["trigger-mask-test", "script-regexp-remap", "script-regexp-nested", "script-replace-captures"],
        "Capture budget and broader matching state combinations need boundary cases."),
    3: (["trigger-mask-test", "script-alias-priority", "script-alias-bounds"],
        "Priority ties, recursive matches, and edits during callbacks need cases."),
    4: (["mccp2-stream", "mccp2-inline-tail", "mccp4-exact-fill", "encoding-wire-big5toutf8"],
        "Server, additional character combinations and exact parser chunks need cases."),
    5: (["ignore-flush-test", "log-failed-open-recovery"], "Log mode and timing combinations need cases."),
    6: (["parse-test", "parser-malformed", "script-unknown", "script-read-multiline", "script-alias-recursion"],
        "Deeper recursion, substitution limits and prompt timing need cases."),
    7: (["vt102-test", "pty-edit-history-resize", "encoding-pty-wide", "terminal-wide-position", "terminal-updates"],
        "Screen modes, additional Unicode rendering, mouse, and OSC need cases."),
    8: (["mapper-save-reload"], "Lifecycle repetition, sanitizers, and malformed inputs need broader cases."),
    9: (["banner-suppressed", "help-greeting", "help-index"], "Help examples, banner variants, and validator parity need more evidence."),
    10: (["chat-transfer", "chat-cancel", "nest-queries", "class-destroy-event", "event-chunk10-test", "list-variable-test"],
         "Simultaneous chat peers, TCP keepalive timing and TLS cleanup need more cases."),
}

TOKEN = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]', re.S)


def c_source(repo, filename):
    return subprocess.check_output(["git", "-C", repo, "show", f"{REFERENCE}:src/{filename}"], text=True)


def entries(source, table, category):
    declaration = re.search(rf"\b{table}\s*\[[^\]]*\]\s*=\s*\{{", source)
    if declaration is None:
        raise ValueError(f"pinned table missing: {table}")
    depth = 1
    for match in TOKEN.finditer(source, declaration.end()):
        token = match.group()
        if token == "{":
            depth += 1
            if depth == 2:
                row_start = match.end()
        elif token == "}":
            if depth == 2:
                row = source[row_start:match.start()]
                line = source.count("\n", 0, row_start) + 1
                if category.startswith("iac_"):
                    handler = re.search(r"&([a-zA-Z_]\w*)", row)
                    if handler:
                        yield handler[1], line, " ".join(row.split())
                else:
                    name = re.match(r'\s*"([^"]*)"', row)
                    if name and name[1]:
                        yield name[1], line, None
            depth -= 1
            if depth == 0:
                return
        elif depth == 1 and category == "telcmd" and token.startswith('"'):
            yield token[1:-1], source.count("\n", 0, match.start()) + 1, None
    raise ValueError(f"unterminated table: {table}")


def require_gate_coverage(rows, gate_ids):
    missing = [row["key"] for row in rows if row["key"].startswith(("command:", "daemon:", "telopt:", "iac_client:"))
               and gate_ids.isdisjoint(row["cases"])]
    if missing:
        raise ValueError(f"missing PR gate coverage: {sorted(missing)}")


def inventory(repo):
    rows = []
    sources = {}
    supported_case_ids = set()
    direct, options = defaultdict(list), defaultdict(list)
    for case in all_cases(nightly=True):
        supported_case_ids.add(case["id"])
        if "help_topic" in case:
            direct["help:" + case["help_topic"]].append(case["id"])
        for key in case.get("covers", []):
            direct[key].append(case["id"])
        for option in case.get("telnet_options", []):
            options[option].append(case["id"])
    commands = set()
    for category, (filename, table, gap) in TABLES.items():
        if filename not in sources:
            sources[filename] = c_source(repo, filename)
        data = list(entries(sources[filename], table, category))
        if not data:
            raise ValueError(f"zero rows from {table}")
        alternate_mccp4 = None
        if category == "telopt":
            mccp4 = [row for row in data if row[0] == "MCCP4"]
            if len(mccp4) != 2 or len(data) != 257:
                raise ValueError("expected one option per byte and the conditional MCCP4 row")
            alternate_mccp4 = mccp4[1][1]
            data.remove(mccp4[1])
        for index, (name, line, detail) in enumerate(data):
            key = f"{category}:{name}"
            if category == "iac_client" and name in ("client_init_mccp2", "client_mark_prompt"):
                key += ":" + re.search(r"{IAC,\s*(?:SB,\s*)?(\w+)", detail)[1]
            links = LINKS.get(key, []) + direct.pop(key, [])
            if category == "telopt":
                links = links + options.pop(index, [])
            row = {"key": key, "source": f"src/{filename}:{line}", "cases": links,
                   "disposition": "partial" if links else "gap", "gap": GAP_NOTES.get(key, gap)}
            if category == "command":
                commands.add(name)
            if category == "help":
                row["matching_command"] = name.lower() if name.lower() in commands else None
            if category == "telopt":
                row["option"] = index
                if index % 32 == 31:
                    row["gap"] = ("The pinned C bitmap uses a signed shift into bit 31. "
                                  "The gate intercepts offers before this shift. Zig also checks replies and resets.")
                if name == "MCCP4":
                    row["without_zstd"] = f"src/{filename}:{alternate_mccp4}"
            if detail:
                row["dispatch"] = detail
            rows.append(row)
    if direct or options:
        raise ValueError(f"unknown coverage links or Telnet options: {sorted(direct)} {sorted(options)}")
    manifest = (ROOT / "docs/agents/port-2.02.62.md").read_text()
    headings = re.findall(r"^### Chunk (\d+)\s+—\s+(.+)$", manifest, re.M)
    if {int(number) for number, _ in headings} != MANIFEST.keys():
        raise ValueError("port manifest chunk headings changed")
    for number, title in headings:
        cases, gap = MANIFEST[int(number)]
        rows.append({"key": "manifest:" + number, "source": "docs/agents/port-2.02.62.md",
                     "title": title, "cases": cases, "disposition": "partial" if cases else "gap", "gap": gap})
    duplicates = [key for key, count in Counter(row["key"] for row in rows).items() if count > 1]
    if duplicates:
        raise ValueError(f"ambiguous inventory entries: {duplicates}")
    unknown_keys = LINKS.keys() - {row["key"] for row in rows}
    unknown_cases = {case for row in rows for case in row["cases"]} - supported_case_ids
    if unknown_keys or unknown_cases:
        raise ValueError(f"stale inventory links: {sorted(unknown_keys)} {sorted(unknown_cases)}")
    require_gate_coverage(rows, {case["id"] for case in all_cases() if "audit_only" not in case})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-repo", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = inventory(args.source_repo)
    counts = Counter(row["disposition"] for row in rows)
    categories = Counter(row["key"].split(":", 1)[0] for row in rows)
    report = {
        "upstream_commit": REFERENCE, "counts": counts, "categories": categories,
        "help_topics_without_same_name_command": sum(
            row.get("matching_command", False) is None for row in rows
        ),
        "rows": rows,
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"{len(rows)} rows: {dict(counts)}; {args.output}")


if __name__ == "__main__":
    main()
