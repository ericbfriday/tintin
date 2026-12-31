#!/usr/bin/env python3
"""Run the same bounded TinTin++ scenario against two local clients."""

import argparse
from dataclasses import dataclass
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys

from build_reference import REFERENCE, ROOT, host, linkage, sha256, version
from cases import all_cases, generated_case, simpler
from driver import DAEMON_NAMESPACE, MARKER, execute, fixture_bytes, json_bytes, safe_path, script_text

SUITES = ("all", "calendar", "daemon", "core", "commands", "scripts", "files", "network", "chat", "terminal", "generated",
          "encoding", "help", "telnet", "mapper", "display", "port")
PASS = ("pass", "approved divergence")
RESULT_VERSION = 1


def capability(case):
    if case["driver"] == "clock":
        if sys.platform != "linux":
            return "calendar scenarios require Linux time interposition"
        if not shutil.which("cc"):
            return "calendar scenarios require a C compiler"
    if case.get("compression") == "mccp4":
        try:
            from compression import zstd
        except ImportError:
            return "MCCP4 decoding requires Python 3.14 with compression.zstd"
    if case["driver"] in ("chat", "port", "daemon"):
        if sys.platform != "linux":
            namespaces = "PID" if case["driver"] == "daemon" else "network"
            return f"{case['driver']} scenarios require Linux user and {namespaces} namespaces"
        if case["driver"] == "daemon":
            command = [*DAEMON_NAMESPACE, "true"]
            resource = "private PID namespace"
        else:
            command = ["unshare", "-Urn", "ip", "link", "set", "lo", "up"]
            resource = "isolated loopback"
        try:
            probe = subprocess.run(command, capture_output=True, timeout=3)
            if probe.returncode:
                return f"{resource} unavailable: {probe.stderr.decode(errors='replace')}"
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"{resource} unavailable: {exc}"
    if case["driver"] == "pty" and importlib.util.find_spec("pyte") is None:
        return "pyte is required for PTY screen observations"
    if case.get("host") == "::1":
        try:
            with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
                probe.bind(("::1", 0))
        except OSError as exc:
            return f"IPv6 loopback unavailable: {exc}"
    return None


def port_output(case, outcome):
    data = bytes(outcome.streams["server-to-client"])
    if case.get("chat_ping"):
        # Only accept the clock value in a single correctly framed ping.
        match = re.fullmatch(rb"YES:Alice\n\x1a([1-9][0-9]{0,18})\xff", data)
        if match and outcome.ids.get("start_us", 0) <= int(match[1]) <= outcome.ids.get("end_us", 0):
            data = data[:match.start(1)] + b"@PING@" + data[match.end(1):]
    if case.get("mssp"):
        # The server publishes its actual start second. Mask only that value,
        # and only when it falls within this process's recorded lifetime.
        match = re.search(rb"\x01UPTIME\x02([1-9][0-9]{0,10})\x01PORT\x02", data)
        if match and outcome.ids.get("start_second", 0) <= int(match[1]) <= outcome.ids.get("end_second", 0):
            data = data[:match.start(1)] + b"@UPTIME@" + data[match.end(1):]
    return data


def normalized(case, outcome):
    views = outcome.views()
    if case["driver"] == "port":
        views["server-to-client"] = port_output(case, outcome)
    if case["driver"] == "chat":
        # Keep raw per-client logs. Only these two rate fields vary with elapsed time.
        for key in ("stdout", "tree/work/sender/stdout", "tree/work/receiver/stdout"):
            if key in views:
                views[key] = re.sub(
                    rb"(<CHAT> (?:Transfer of payload completed, size: 703, speed: |"
                    rb"File transfer: payload, to Alice completed at ))[0-9]+\.[0-9]+ KB/s\.",
                    rb"\g<1>@RATE@ KB/s.", views[key])
    if "chat_rate" in case:
        prefix = re.escape(("<CHAT> " + case["chat_rate"]).encode())
        views["stdout"] = re.sub(b"(" + prefix + rb")[0-9]+\.[0-9] KB/s\.",
                                 rb"\g<1>@RATE@ KB/s.", views["stdout"])
    if outcome.port is not None:
        # Replace only the declared variable at a known prompt or in the
        # materialized input. Protocol streams and other file bytes are exact.
        port = str(outcome.port).encode()
        ip = case.get("host", "127.0.0.1").encode()
        for stream in ("stdout", "stderr"):
            views[stream] = re.sub(
                rb"(?m)(#(?:TRYING TO CONNECT '(?:probe|other)' TO|SESSION '(?:probe|other)' CONNECTED TO) '"
                + re.escape(ip) + rb"' PORT ')" + port + rb"(')",
                rb"\g<1>@PORT@\2", views[stream],
            )
        template = case.get("script", "").replace("@HOST@", ip.decode()).encode()
        if views.get("tree/work/case.tin") == template.replace(b"@PORT@", port):
            views["tree/work/case.tin"] = template
    return views


def violations(case, outcome):
    errors = []
    if outcome.elapsed < case.get("min_elapsed", 0):
        errors.append("timer fired before its minimum elapsed time")
    if outcome.error is not None:
        errors.append(outcome.error)
    if outcome.returncode != 0:
        errors.append(f"expected successful exit, got {outcome.returncode}")
    if outcome.timed_out:
        errors.append("process exceeded deadline")
    stream = "terminal" if case["driver"] == "pty" else "stdout"
    output = bytes(outcome.streams[stream])
    if "chat_rate" in case and normalized(case, outcome)["stdout"] == output:
        errors.append("missing or invalid chat transfer rate")
    if not output:
        errors.append(f"empty {stream} transcript")
    # Terminal input can appear in the raw display. The marker is emitted
    # by the script and is never typed into a parity PTY.
    if output.count(MARKER) != 1:
        errors.append(f"expected exactly one completion marker in {stream}")
    for name in ("stdout", "stderr", "client-to-server", "second-to-server"):
        if name in case:
            expected = fixture_bytes(case[name])
            for delta in differences({name: expected}, {name: bytes(outcome.streams.get(name, b""))}):
                errors.append(f"{name} differs at byte {delta['offset']}: "
                              f"expected {delta['reference_context_hex']}, got {delta['candidate_context_hex']}")
    # Order is independent of equality across two implementations.
    offset = 0
    for check in case.get("expect", []):
        token = check.encode()
        index = output.find(token, offset)
        if index < 0:
            errors.append(f"expected ordered output token: {check}")
        else:
            offset = index + len(token)
    for hex_bytes in case.get("required_bytes", []):
        if bytes.fromhex(hex_bytes) not in output:
            errors.append(f"missing required {stream} bytes: {hex_bytes}")
    for checkpoint in case.get("raw_pty", []):
        screen = outcome.checkpoints.get(checkpoint, {})
        if not screen.get("cells") or screen.get("kernel_size") != screen.get("size"):
            errors.append(f"missing screen or unexpected kernel size at {checkpoint}")
        if screen.get("tty_echo") is not False or screen.get("tty_canonical") is not False:
            errors.append(f"expected noncanonical input with kernel echo disabled at {checkpoint}")
    for checkpoint, expected in case.get("screen_cursor", {}).items():
        if outcome.checkpoints.get(checkpoint, {}).get("cursor", [])[:2] != expected:
            errors.append(f"expected cursor at {expected} in {checkpoint}")
    for checkpoint, expected in case.get("screen_cells", {}).items():
        cells = outcome.checkpoints.get(checkpoint, {}).get("cells", [])
        for row, col, value in expected:
            if row >= len(cells) or col >= len(cells[row]) or cells[row][col].get("data") != value:
                errors.append(f"expected {value!r} at {checkpoint} cell ({row}, {col})")
    for name, exits in case.get("map_exits", {}).items():
        observed = re.findall(rb"^E \{([0-9]+)\}", outcome.files.get(name, b""), re.M)
        if name not in outcome.files or list(map(int, observed)) != exits:
            errors.append(f"expected exits {exits} in {name}")
    for name, rooms in case.get("map_rooms", {}).items():
        observed = re.findall(rb"^R \{([0-9]+)\}", outcome.files.get(name, b""), re.M)
        if name not in outcome.files or list(map(int, observed)) != rooms:
            errors.append(f"expected rooms {rooms} in {name}")
    for check, count in case.get("counts", {}).items():
        if output.count(check.encode()) != count:
            errors.append(f"expected {count} occurrences of {check}")
    for check in case.get("once", []):
        if output.count(check.encode()) != 1:
            errors.append(f"expected exactly one output token: {check}")
    if "model" in case:
        observed = re.findall(rb"MODEL\[[0-9]+\]=[^\x1b\r\n]*", output)
        # Do not decode with replacement. A malformed byte is distinct from U+FFFD.
        expected = b"\n".join(check.encode() for check in case["model"])
        for delta in differences({"model": expected}, {"model": b"\n".join(observed)}):
            errors.append(f"state model differs at byte {delta['offset']}")
    if "reply" in case:
        reply = bytes.fromhex(case["reply"])
        if outcome.streams["client-to-server"].count(reply) != 1:
            errors.append(f"expected exactly one negotiation reply: {reply.hex()}")
    if case.get("compression"):
        sent = outcome.protocol.get("sent", {})
        state = ("corrupt" if "error" in sent else "complete" if sent.get("stream_complete")
                 else "truncated" if "decoded" in sent else "absent")
        if state != case.get("stream_state", "complete"):
            errors.append(f"unexpected compression fixture state: {state}")
    if case["driver"] == "port":
        sent = b"".join(bytes.fromhex(data) for action, data in case["steps"] if action == "send")
        if outcome.streams["client-to-server"] != sent:
            errors.append("peer bytes differ from port schedule")
        if outcome.trace != case["steps"]:
            errors.append("incomplete port schedule")
        expected = fixture_bytes(case["server-to-client"])
        observed = port_output(case, outcome)
        if case.get("chat_ping") and observed == outcome.streams["server-to-client"]:
            errors.append("missing or invalid chat ping timestamp")
        if case.get("mssp") and observed == outcome.streams["server-to-client"]:
            errors.append("missing or invalid MSSP start second")
        for delta in differences({"reply": expected}, {"reply": observed}):
            errors.append(f"port reply differs at byte {delta['offset']}: "
                          f"expected {delta['reference_context_hex']}, got {delta['candidate_context_hex']}")
    if case["driver"] == "tcp":
        for name in ("client-to-server", "second-to-server"):
            if name in outcome.streams and not outcome.streams[name]:
                errors.append(f"empty {name} transcript")
        sent = b"".join(bytes.fromhex(data) for action, data in case["steps"] if action == "send")
        if outcome.streams["server-to-client"] != sent:
            errors.append("server bytes differ from TCP schedule")
        if outcome.trace != case["steps"]:
            errors.append("incomplete TCP schedule")
    if case["driver"] == "clock" and outcome.trace != case["steps"]:
        errors.append("incomplete clock schedule")
    if case["driver"] == "pty":
        steps = case.get("steps", [])
        typed = b"".join(bytes.fromhex(data) for action, data in steps if action == "type")
        if outcome.streams["terminal-input"] != typed:
            errors.append("terminal input differs from PTY schedule")
        if outcome.trace != steps:
            errors.append("incomplete PTY schedule")
        if any(action == "resume" for action, _ in steps) and not outcome.checkpoints.get("suspended"):
            errors.append("PTY settings were not restored during suspension")
        if not outcome.checkpoints.get("termios_restored"):
            errors.append("PTY termios settings were not restored")
    for name in case.get("present", []):
        if name not in outcome.files:
            errors.append(f"missing file: {name}")
    expected_files = dict(case.get("file_bytes", {}))
    if case.get("exact_files"):
        expected_files["work/case.tin"] = script_text(case, outcome.port)
        expected_files.update({"work/" + name: data for name, data in case.get("files", {}).items()})
        for name in sorted(outcome.files.keys() - expected_files.keys()):
            errors.append(f"unexpected file: {name}")
    for name, contents in expected_files.items():
        if outcome.files.get(name) != fixture_bytes(contents):
            errors.append(f"incorrect file bytes: {name}")
    for first, second in case.get("file_equal", []):
        if first not in outcome.files or outcome.files[first] != outcome.files.get(second):
            errors.append(f"file round trip changed bytes: {first} -> {second}")
    return errors


def differences(left, right):
    changes = []
    for name in sorted(left.keys() | right.keys()):
        a, b = left.get(name), right.get(name)
        if a == b:
            continue
        offset = next((i for i, (x, y) in enumerate(zip(a or b"", b or b"")) if x != y),
                      min(len(a or b""), len(b or b"")))
        changes.append({
            "observation": name, "offset": offset,
            "reference_size": len(a) if a is not None else None,
            "candidate_size": len(b) if b is not None else None,
            "reference_context_hex": a[max(0, offset - 32):offset + 96].hex() if a is not None else None,
            "candidate_context_hex": b[max(0, offset - 32):offset + 96].hex() if b is not None else None,
        })
    return changes


@dataclass(frozen=True)
class Binary:
    path: Path
    provenance: dict

    @property
    def sanitized(self):
        return self.provenance.get("sanitized", False)


def classify(case, runs, checks, allow_reviewed=True):
    raw = {side: [run.views() for run in repetitions] for side, repetitions in runs.items()}
    views = {side: [normalized(case, run) for run in repetitions] for side, repetitions in runs.items()}
    ref, cand = views["reference"][0], views["candidate"][0]
    diff = differences(ref, cand)
    unstable = {side: [differences(first, next_run) for next_run in series[1:]]
                for side, series in views.items() for first in series[:1]}
    all_runs = runs["reference"] + runs["candidate"]
    result = {
        "raw_differences": differences(raw["reference"][0], raw["candidate"][0]),
        "differences": diff, "self_differences": unstable, "assertions": checks,
    }
    if any(run.timed_out for run in all_runs):
        status = "timeout"
    elif any((run.returncode is not None and run.returncode < 0 and not run.killed_by_driver)
             or any(pattern in data for pattern in (b"FATAL ERROR", b"AddressSanitizer", b"runtime error:")
                    for data in (run.streams["stderr"], run.streams["stdout"], run.streams["terminal"]))
             for run in all_runs):
        status = "crash"
    elif any(any(series) for series in unstable.values()) or any(
        any(first != later for later in series[1:]) for series in checks.values() for first in series[:1]
    ):
        status = "flaky/inconclusive"
    elif allow_reviewed and (approval := approved(case, ref, cand, diff, checks)):
        status = "approved divergence"
        result["divergence"] = approval
    elif diff or any(any(series) for series in checks.values()) or (allow_reviewed and "divergence" in case):
        status = "mismatch"
        if allow_reviewed and "divergence" in case:
            result["divergence_error"] = "approved fixture did not produce both exact outcomes"
    else:
        status = "pass"
    result["status"] = status
    return result


def approved(case, reference, candidate, diff, checks):
    """Require precise, reviewed observations and separate assertions for each side."""
    if "divergence" not in case or any(checks["candidate"]):
        return None
    rule = case["divergence"]
    if rule["upstream_commit"] != REFERENCE or not all(rule[key] for key in ("owner", "rationale", "id")):
        return None
    expected = rule["observations"]
    if not expected or set(expected) != {item["observation"] for item in diff}:
        return None
    for name, hashes in expected.items():
        if any(name not in view or hashlib.sha256(view[name]).hexdigest() != hashes[side]
               for side, view in (("reference", reference), ("candidate", candidate))):
            return None
    if any(errors != rule["assertions"][side] for side, repetitions in checks.items()
           for errors in repetitions):
        return None
    return rule["id"]


def save_views(path, views):
    for name, data in views.items():
        target = path / safe_path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def run_case(case, binaries, repeat, directory, *, allow_reviewed):
    directory.mkdir()
    fixture_path = directory / "fixture.json"
    fixture_path.write_bytes(json_bytes(case))
    replay = [sys.executable, str(Path(__file__).resolve()), "--reference",
              str(binaries["reference"].path), "--candidate", str(binaries["candidate"].path),
              "--repeat", str(repeat), "--replay", str(fixture_path),
              "--artifacts", str(directory / "replay")]
    if binaries["reference"].provenance.get("source_commit") == REFERENCE:
        replay.append("--require-pin")
    if not allow_reviewed:
        replay.append("--strict")
    (directory / "replay.txt").write_text(shlex.join(replay) + "\n")
    missing = capability(case)
    if missing:
        return {"status": "skip", "reason": missing}
    runs = {side: [] for side in binaries}
    checks = {side: [] for side in binaries}
    # Interleave repetitions so wall-clock environment drift is observable.
    for count in range(1, repeat + 1):
        for side, binary in binaries.items():
            result = execute(case, binary.path, sanitized=binary.sanitized)
            runs[side].append(result)
            checks[side].append(violations(case, result))
            attempt = directory / f"{side}-{count}"
            save_views(attempt / "raw", result.views())
            save_views(attempt / "normalized", normalized(case, result))
            (attempt / "execution.json").write_bytes(json_bytes({
                "root": result.root, "port": result.port, "elapsed": result.elapsed,
                "steps": result.trace, **result.ids,
            }))
    return classify(case, runs, checks, allow_reviewed)


def shrink(case, binaries):
    """Try deletions and simpler operands, with a fixed evaluation budget."""
    generation = case["generation"]
    operations = generation["operations"]
    kind = generation["kind"]
    remaining = 24

    def reproduces(trial):
        nonlocal remaining
        if not trial or trial == operations or not remaining:
            return False
        remaining -= 1
        try:
            reduced = generated_case(case["id"], generation["seed"], trial, kind)
        except ValueError:  # Deleting a prerequisite invalidated a later step.
            return False
        # Keep independent-model failure on the same side(s) if one was involved.
        runs = {side: [execute(reduced, binary.path, sanitized=binary.sanitized)]
                for side, binary in binaries.items()}
        checks = {side: [violations(reduced, series[0])] for side, series in runs.items()}
        reproduction = classify(reduced, runs, checks, False)
        return (reproduction["status"] == "mismatch" and
                {item["observation"] for item in reproduction["differences"]} == wanted and
                {side for side, series in checks.items() if series[0]} == failed_sides)

    initial = {side: [execute(case, binary.path, sanitized=binary.sanitized)]
               for side, binary in binaries.items()}
    checks = {side: [violations(case, series[0])] for side, series in initial.items()}
    result = classify(case, initial, checks, False)
    wanted = {item["observation"] for item in result["differences"]}
    failed_sides = {side for side, series in checks.items() if series[0]}
    if result["status"] != "mismatch":
        return case
    span = max(1, len(operations) // 2)
    while span and remaining:
        for index in range(0, len(operations), span):
            trial = operations[:index] + operations[index + span:]
            if reproduces(trial):
                operations = trial
                break
        else:
            span //= 2
    if kind == "math":
        for index in range(len(operations)):
            for expression in simpler(operations[index]):
                trial = [*operations[:index], expression, *operations[index + 1:]]
                if reproduces(trial):
                    operations = trial
                    break
    return generated_case(case["id"], generation["seed"], operations, kind)


def read_binary(path):
    path = path.resolve(strict=True)
    manifest = path.parent / "provenance.json"
    actual_sha = sha256(path)
    provenance = json.loads(manifest.read_bytes()) if manifest.is_file() else {}
    if provenance and actual_sha != provenance["binary_sha256"]:
        raise ValueError(f"binary does not match its provenance: {path}")
    provenance.update(path=str(path), binary_sha256=actual_sha, runtime_linkage=linkage(path))
    return Binary(path, provenance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--suite", choices=SUITES, default="all")
    parser.add_argument("--case", action="append", help="run a stable case ID (repeatable)")
    parser.add_argument("--artifacts", type=Path, required=True, help="new evidence directory")
    parser.add_argument("--repeat", type=int, choices=range(1, 6), default=2)
    parser.add_argument("--replay", type=Path, help="run a trusted saved fixture, without regenerating it")
    parser.add_argument("--nightly", action="store_true")
    parser.add_argument("--gate", action="store_true", help="run the PR corpus; report audit-only cases separately")
    parser.add_argument("--strict", action="store_true", help="disable reviewed divergences")
    parser.add_argument("--allow-skips", action="store_true", help="keep skips in the report and exit successfully")
    parser.add_argument("--minimize", action="store_true", help="shrink deterministic generated mismatches")
    parser.add_argument("--require-pin", action="store_true")
    parser.add_argument("--zig-optimization", choices=("Debug", "ReleaseSafe", "ReleaseFast", "ReleaseSmall"))
    args = parser.parse_args()

    directories = args.artifacts.resolve()
    binaries = {"reference": read_binary(args.reference), "candidate": read_binary(args.candidate)}
    pinned = binaries["reference"].provenance.get("source_commit") == REFERENCE
    if args.require_pin and not pinned:
        parser.error("reference provenance does not identify the required upstream pin")
    if args.replay and (args.case or args.nightly or args.gate or args.suite != "all"):
        parser.error("--replay cannot be combined with suite selection")
    cases = ([json.loads(args.replay.read_bytes())] if args.replay else
             [case for case in all_cases(args.nightly) if args.suite in ("all", case["suite"])])
    if args.case:
        selected = [case for case in cases if case["id"] in args.case]
        if missing := set(args.case) - {case["id"] for case in selected}:
            parser.error("unknown case(s): " + ", ".join(sorted(missing)))
        cases = selected
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("empty suite or duplicate case IDs")
    excluded = {case["id"]: case["audit_only"] for case in cases if args.gate and "audit_only" in case}
    cases = [case for case in cases if case["id"] not in excluded]
    if not cases:
        parser.error("gate selection contains only audit cases")
    if excluded:
        print("Excluded from gate (still required for qualification):", ", ".join(sorted(excluded)))
    directories.mkdir(parents=True, exist_ok=False)
    (directories / "run.json").write_bytes(json_bytes({
        "format_version": RESULT_VERSION, "host": host(), "repeat": args.repeat,
        "binaries": {side: binary.provenance for side, binary in binaries.items()},
        "harness_sha256": {path.name: sha256(path) for path in sorted(Path(__file__).parent.iterdir())
                           if path.suffix in (".py", ".sh", ".c")},
        "python": sys.version, "strict": args.strict, "require_pin": args.require_pin,
        "candidate_source_head": version("git", "-C", str(ROOT), "rev-parse", "HEAD"),
        "candidate_worktree": version("git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"),
        "candidate_source_sha256": {str(path.relative_to(ROOT)): sha256(path) for path in
                                    [ROOT / "build.zig", *sorted((ROOT / "src").glob("*.zig")),
                                     *sorted((ROOT / "src").glob("*.h"))]},
        "candidate_features": [line for line in (ROOT / "src/config.h").read_text().splitlines()
                               if line.startswith("#define ")] if (ROOT / "src/config.h").is_file() else None,
        "candidate_config_sha256": sha256(ROOT / "src/config.h") if (ROOT / "src/config.h").is_file() else None,
        "zig": version("zig", "version"), "zig_optimization_requested": args.zig_optimization,
        "pty_decoder": version(sys.executable, "-c", "from importlib.metadata import version; print(version('pyte'))")
        if importlib.util.find_spec("pyte") else None,
        "suite": args.suite, "nightly": args.nightly, "case_count": len(cases), "excluded_from_gate": excluded,
    }))
    summary = {}
    cross_binary = binaries["reference"].provenance["binary_sha256"] != binaries["candidate"].provenance["binary_sha256"]
    for case in cases:
        id_ = case["id"]
        if not re.fullmatch("[a-z0-9][a-z0-9-]*", id_):
            parser.error(f"invalid case ID {id_!r}")
        directory = directories / id_
        outcome = run_case(case, binaries, args.repeat, directory, allow_reviewed=pinned and cross_binary and not args.strict)
        (directory / "result.json").write_bytes(json_bytes(outcome))
        if args.minimize and "generation" in case and outcome["status"] == "mismatch":
            minimized = shrink(case, binaries)
            replay = run_case(minimized, binaries, args.repeat, directory / "minimized", allow_reviewed=False)
            (directory / "minimized/result.json").write_bytes(json_bytes(replay))
        summary[id_] = outcome["status"]
        print(f"{outcome['status']:20} {id_}", flush=True)
    counts = {status: list(summary.values()).count(status) for status in sorted(set(summary.values()))}
    (directories / "summary.json").write_bytes(json_bytes({"counts": counts, "cases": summary, "excluded_from_gate": excluded}))
    print(json.dumps(counts, sort_keys=True))
    allowed = set(PASS)
    if args.allow_skips and any(status in PASS for status in summary.values()):
        allowed.add("skip")
    return int(not set(summary.values()) <= allowed)


if __name__ == "__main__":
    sys.exit(main())
