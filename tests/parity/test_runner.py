"""Failures that must stay visible even on identical runs or saved replay."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cases import all_cases, fixture, generated_case, negotiation_cases, script_fixture, steps_for_ready
from display_cases import rain_regressions
from driver import DriverError, Observation, execute, fixture_bytes, safe_path, snapshot
from inventory import require_gate_coverage
from protocol_cases import option_events, split_frame
from run import Binary, capability, classify, normalized, read_binary, shrink, violations
from terminal_cases import terminal_regressions


class RunnerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def client(self, code):
        path = self.root / "fake client"
        path.write_text("#!" + sys.executable + "\n" + code)
        path.chmod(0o700)
        return path

    def test_binary_file_replay_and_exact_snapshot(self):
        client = self.client("""from pathlib import Path
Path("out").write_bytes(Path("raw").read_bytes())
print("PARITY_DONE")
""")
        data = {"hex": "00ff81c0800d0a"}
        case = fixture("binary", "original", files={"raw": data}, file_bytes={"work/out": data},
                       exact_files=True)
        result = execute(json.loads(json.dumps(case)), client)
        self.assertEqual(result.files["work/out"], b"\0\xff\x81\xc0\x80\r\n")
        self.assertEqual(violations(case, result), [])
        result.files["work/raw"] = b"changed"
        result.files["work/out"] = b""
        self.assertCountEqual(violations(case, result),
                              ["incorrect file bytes: work/raw", "incorrect file bytes: work/out"])
        for invalid in ({"hex": "f"}, {"hex": "gg"}, {"hex": "ff", "extra": "data"}, 42):
            with self.assertRaises(ValueError):
                fixture_bytes(invalid)

    def test_repeated_acknowledgements_consume_new_bytes(self):
        client = self.client("""import socket
from pathlib import Path
with socket.create_connection(('127.0.0.1', int(Path('case.tin').read_text()))) as peer:
    peer.sendall(b'ACK')
print('PARITY_DONE')
""")
        ready = steps_for_ready("client-to-server", b"ACK")
        case = fixture("two-acks", "@PORT@", driver="tcp", steps=[ready, ready])
        outcome = execute(case, client)
        self.assertEqual(outcome.streams["client-to-server"], b"ACK")
        self.assertIn("process exited before client-to-server checkpoint", outcome.error)
        self.assertFalse(outcome.timed_out)

    def test_encoding_selection_and_model(self):
        for nightly, count in ((False, 36), (True, 67)):
            cases = [case for case in all_cases(nightly) if case["suite"] == "encoding"]
            self.assertEqual(len({case["id"] for case in cases}), count)
            self.assertFalse(any("audit_only" in case for case in cases))
            for case in cases:
                if case["driver"] == "tcp":
                    self.assertTrue(case["client-to-server"]["hex"])
                    self.assertIn("work/echo.log", case["file_bytes"])
                elif case["driver"] == "headless":
                    self.assertTrue(case["exact_files"])
                    self.assertEqual(case["stdout"].count("PARITY_DONE"), 1)
                    self.assertEqual(case["stderr"], "")
                else:
                    self.assertTrue(case["screen_cells"])
        operations = ["é", "中", "\u0301", "😀"]
        case = generated_case("model", 1, operations, "encoding")
        self.assertIn("MODEL[2]=[é中\u0301][3][3:769:301]", case["stdout"])
        self.assertIn("MODEL[3]=[é中\u0301😀][4][5:128512:1F600]", case["stdout"])
        reduced = generated_case("model", 1, operations[1:], "encoding")
        self.assertIn("MODEL[2]=[中\u0301😀][3][4:128512:1F600]", reduced["stdout"])
        self.assertEqual(reduced["suite"], "encoding")

    def test_encoding_sweeps_reject_lost_iac_and_missing_diagnostics(self):
        sweeps = [case for case in all_cases() if case["id"].startswith("encoding-sweep-")]
        self.assertEqual(len(sweeps), 6)
        for case in sweeps:
            packets = [bytes.fromhex(data) for op, data in case["steps"] if op == "send"]
            self.assertEqual(b"".join(packet[5:-2] for packet in packets[:-1]), bytes(range(128, 255)))
            self.assertEqual(packets[-1], b"LAST \xff\xff\r\n")

        case = next(c for c in sweeps if c["id"] == "encoding-sweep-cp1251toutf8")
        result = Observation(returncode=0, trace=case["steps"], files={"work/case.tin": case["script"].encode()})
        result.streams["server-to-client"] = b"".join(
            bytes.fromhex(data) for op, data in case["steps"] if op == "send")
        result.streams["client-to-server"] = fixture_bytes(case["client-to-server"])
        result.streams["stdout"] = (b"did not find unicode index '0x732b'\n"
                                    b"did not find unicode index '0x1f600'\n") * 4 + b"PARITY_DONE\n"
        log = fixture_bytes(case["file_bytes"]["work/echo.log"])
        self.assertTrue(log.endswith("я\n".encode()))
        result.files["work/echo.log"] = log
        self.assertEqual(violations(case, result), [])
        result.files["work/echo.log"] = log.removesuffix("я\n".encode())
        result.streams["stdout"] = result.streams["stdout"].split(b"\n", 1)[1]
        self.assertCountEqual(violations(case, result), [
            "incorrect file bytes: work/echo.log", "expected 8 occurrences of did not find unicode index",
            "expected 4 occurrences of unicode index '0x732b'"])

    def test_clock_and_daemon_cases_are_gated_and_replayable(self):
        for suite, size in (("calendar", 11), ("daemon", 5)):
            cases = [c for c in all_cases() if c["suite"] == suite]
            self.assertEqual(len({c["id"] for c in cases}), size)
            self.assertEqual(json.loads(json.dumps(cases)), [c for c in all_cases(True) if c["suite"] == suite])
            for case in cases:
                self.assertNotIn("audit_only", case)
                self.assertTrue(case["exact_files"])
                self.assertTrue(case["covers"])
                self.assertEqual(case["stderr"], "")
            with patch("run.sys.platform", "darwin"):
                self.assertIn("Linux", capability(cases[0]))
        daemon = next(c for c in all_cases() if c["id"] == "daemon-kill")
        with patch("run.sys.platform", "linux"), patch("run.subprocess.run", side_effect=FileNotFoundError()):
            self.assertIn("private PID namespace unavailable", capability(daemon))

    def test_calendar_rejects_lost_tick_and_reordered_callbacks(self):
        case = next(c for c in all_cases() if c["id"] == "calendar-year")
        ticks = [value for op, value in case["steps"] if op == "clock"]
        self.assertEqual(ticks, [1704067199, 1704067200, 1704067201])
        events = case["file_bytes"]["work/events"].encode()
        midnight = b"[2024][01][1][01][00][00][00]\n"
        ordered = b"YEAR" + midnight + b"YEAR 2024" + midnight
        self.assertIn(ordered, events)
        result = Observation(returncode=0, trace=case["steps"].copy(),
                             files={"work/clock": b"", "work/events": events, "work/case.tin": case["script"].encode()})
        result.streams["stdout"] = "\n".join([*case["expect"], "PARITY_DONE"]).encode()
        self.assertEqual(violations(case, result), [])
        result.trace.pop()
        result.files["work/events"] = events.replace(ordered, b"YEAR 2024" + midnight + b"YEAR" + midnight)
        self.assertCountEqual(violations(case, result),
                              ["incomplete clock schedule", "incorrect file bytes: work/events"])

    def test_daemon_rejects_changed_wire_and_stale_history(self):
        case = next(c for c in all_cases() if c["id"] == "daemon-viewer")
        result = Observation(returncode=0, files={"work/case.tin": case["script"].encode(),
                                                  "work/wire": "hi café 猫\r\nend\r\n".encode()})
        result.streams["stdout"] = "\n".join([*case["expect"], "PARITY_DONE"]).encode()
        self.assertEqual(violations(case, result), [])
        result.files["work/wire"] = "hi café �\r\nend\r\n".encode()
        result.files["work/.tintin/history.txt"] = b"old command\n"
        self.assertCountEqual(violations(case, result),
                              ["incorrect file bytes: work/wire", "unexpected file: work/.tintin/history.txt"])

    def test_refused_connection_uses_reserved_loopback_port(self):
        client = self.client("""import errno, socket
from pathlib import Path
host, port = Path("case.tin").read_text().split()
with socket.socket() as peer:
    assert peer.connect_ex((host, int(port))) == errno.ECONNREFUSED
with socket.socket() as other:
    try:
        other.bind((host, int(port)))
    except OSError as exc:
        assert exc.errno == errno.EADDRINUSE
    else:
        raise RuntimeError("port was released")
print("PARITY_DONE")
""")
        case = fixture("refused", "@HOST@ @PORT@", driver="refused", exact_files=True)
        result = execute(case, client)
        self.assertEqual(violations(case, result), [])
        self.assertEqual(normalized(case, result)["tree/work/case.tin"], b"127.0.0.1 @PORT@")
        with self.assertRaisesRegex(ValueError, "loopback"):
            execute(dict(case, host="example.org"), client)

    def test_inventory_requires_gate_coverage_for_commands_and_telnet(self):
        rows = [{"key": "command:log", "cases": ["audit", "gate"]},
                {"key": "daemon:KILL", "cases": ["gate"]},
                {"key": "telopt:NAWS", "cases": ["gate"]},
                {"key": "iac_client:client_recv_do_naws", "cases": ["gate"]},
                {"key": "event:SYSTEM CRASH", "cases": []}]
        require_gate_coverage(rows, {"gate"})
        with self.assertRaises(ValueError) as error:
            require_gate_coverage(rows, {"other"})
        for row in rows[:-1]:
            self.assertIn(row["key"], str(error.exception))
        self.assertNotIn("event:SYSTEM CRASH", str(error.exception))

    def test_commands_are_required_and_replayable(self):
        cases = [case for case in all_cases() if case["suite"] == "commands"]
        self.assertEqual(len({case["id"] for case in cases}), 119)
        self.assertEqual(cases, json.loads(json.dumps(cases)))
        self.assertEqual(cases, [case for case in all_cases(True) if case["suite"] == "commands"])
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertNotIn("audit_only", case)
                self.assertTrue(case["covers"])
                self.assertEqual(len(case["covers"]), len(set(case["covers"])))
                self.assertEqual(case["stderr"], "")
                if case["driver"] == "tcp":
                    self.assertTrue(case["client-to-server"])
                else:
                    self.assertTrue(case["exact_files"])
                self.assertTrue(case.get("stdout") or case.get("file_bytes"))

    def test_binary_command_transcript_rejects_truncated_frame(self):
        case = next(case for case in all_cases() if case["id"] == "line-msdp")
        result = Observation(returncode=0, files={"work/case.tin": case["script"].encode()})
        raw = fixture_bytes(case["stdout"])
        self.assertEqual(raw.count(b"\xff\xfaE"), 4)
        self.assertEqual(raw.count(b"\xff\xf0"), 4)
        result.streams["stdout"] = raw
        self.assertEqual(violations(case, result), [])
        result.streams["stdout"] = raw.replace(b"\x01HP\x0242", b"\x01", 1)
        self.assertIn("stdout differs", violations(case, result)[0])

    def test_command_checks_reject_shared_state_errors(self):
        cases = {case["id"]: case for case in all_cases() if case["suite"] == "commands"}
        for name, path, original, wrong in (
            ("config-tab-width", "stdout", b"IS SET TO {16}", b"IS SET TO {8}"),
            ("cursor-wide", "work/states", "aéZ".encode(), b"aZ"),
            ("scan-csv-invalid", "work/out", b"\xc3x", "�x".encode()),
            ("edit-table", "work/out", "猫".encode(), b"bbb"),
        ):
            with self.subTest(case=name):
                case = cases[name]
                run = Observation(returncode=0, files={"work/case.tin": case["script"].encode()})
                run.streams["stdout"] = fixture_bytes(case.get("stdout", "PARITY_DONE\n"))
                for key in ("files", "file_bytes"):
                    for file, data in case.get(key, {}).items():
                        run.files[("work/" if key == "files" else "") + file] = fixture_bytes(data)
                self.assertEqual(violations(case, run), [])
                data = run.streams if path == "stdout" else run.files
                data[path] = data[path].replace(original, wrong, 1)
                checks = violations(case, run)
                self.assertTrue(checks)
                result = classify(case, {side: [run] for side in ("reference", "candidate")},
                                  {side: [checks] for side in ("reference", "candidate")})
                self.assertEqual(result["status"], "mismatch")
                self.assertEqual(result["differences"], [])

    def test_mapper_and_display_gate(self):
        for suite, count in (("mapper", 21), ("display", 66)):
            cases = [case for case in all_cases() if case["suite"] == suite]
            self.assertEqual(len({case["id"] for case in cases}), count)
            self.assertEqual(cases, json.loads(json.dumps(cases)))
            self.assertEqual(cases, [case for case in all_cases(True) if case["suite"] == suite])
            for case in cases:
                with self.subTest(case=case["id"]):
                    self.assertNotIn("audit_only", case)
                    self.assertTrue(case["covers"])
                    self.assertTrue(case.get("stdout") or case.get("file_bytes") or case.get("map_rooms"))

    def test_mapper_and_display_reject_shared_errors(self):
        cases = {case["id"]: case for case in all_cases() if case["suite"] in ("mapper", "display")}
        for name, original, wrong in (
            ("mapper-weighted-diamond", b"e;n", b"n;e"),
            ("mapper-color-reset", b"\x1b[22;35m+", b"+"),
            ("mapper-edit-events", b"DELETE EXIT[2][s][s][1]", b""),
            ("screen-titles", "猫".encode(), b"\xe7\x8c"),
            ("draw-tile", "猫   ".encode(), "猫    ".encode()),
        ):
            with self.subTest(case=name):
                case = cases[name]
                run = Observation(returncode=0, files={"work/case.tin": case["script"].encode()})
                raw = fixture_bytes(case["stdout"])
                run.streams["stdout"] = raw
                self.assertEqual(violations(case, run), [])
                run.streams["stdout"] = raw.replace(original, wrong, 1)
                self.assertIn("stdout differs", violations(case, run)[0])

    def test_vtmap_rejects_wrong_room_or_missing_rendered_symbol(self):
        case = next(c for c in all_cases() if c["id"] == "vtmap-recenter")
        cells = [[{"data": " "} for _ in range(80)] for _ in range(24)]
        cells[4][17]["data"] = "+"
        cells[3][17]["data"] = "|"
        grid = {"cells": cells, "size": [24, 80], "kernel_size": [24, 80],
                "tty_echo": False, "tty_canonical": False}
        run = Observation(returncode=0, trace=case["steps"],
                          checkpoints={"termios_restored": True, "grid": grid},
                          files={"work/case.tin": case["script"].encode()})
        run.files.update({name: fixture_bytes(data) for name, data in case["file_bytes"].items()})
        run.streams["terminal"] = b"PARITY_DONE\r\n"
        run.streams["terminal-input"] = b"".join(bytes.fromhex(data) for action, data in case["steps"]
                                                 if action == "type")
        self.assertEqual(violations(case, run), [])
        run.files["work/events"] = run.files["work/events"].replace(b"[2][RC]", b"[1][RC]")
        cells[4][17]["data"] = " "
        errors = violations(case, run)
        self.assertIn("incorrect file bytes: work/events", errors)
        self.assertIn("expected '+' at grid cell (4, 17)", errors)

    def test_rain_replay_checks_output_and_saved_bytes(self):
        cases = list(rain_regressions())
        self.assertEqual(len({case["id"] for case in cases}), 5)
        self.assertFalse({c["id"] for c in cases} & {c["id"] for c in all_cases(True)})
        for case in json.loads(json.dumps(cases)):
            with self.subTest(case=case["id"]):
                run = Observation(returncode=0, files={"work/case.tin": case["script"].encode()})
                run.files["work/rain.tin"] = fixture_bytes(case["files"]["rain.tin"])
                saved = fixture_bytes(case["file_bytes"]["work/state"])
                run.files["work/state"] = saved
                raw = fixture_bytes(case["stdout"])
                run.streams["stdout"] = raw
                self.assertEqual(violations(case, run), [])
                run.streams["stdout"] = raw.decode(errors="replace").encode()
                self.assertIn("stdout differs", violations(case, run)[0])
                run.streams["stdout"] = raw
                run.files["work/state"] = saved.decode(errors="replace").encode()
                self.assertEqual(violations(case, run), ["incorrect file bytes: work/state"])

    def test_pty_schedule_and_event_bytes(self):
        case = next(case for case in all_cases() if case["id"] == "terminal-combining-keys")
        log = fixture_bytes(case["file_bytes"]["work/events"])
        run = Observation(returncode=0, trace=case["steps"].copy(), checkpoints={"termios_restored": True},
                          files={"work/case.tin": case["script"].encode(), "work/events": log})
        run.streams["terminal"] = b"PARITY_DONE\r\n"
        run.streams["terminal-input"] = "e\u0301😀\x15parityquit\r".encode()
        self.assertEqual(violations(case, run), [])
        run.files["work/events"] = log.replace(b"[769][2][0]", b"[769][2][1]")
        run.trace.pop()
        run.streams["terminal-input"] = run.streams["terminal-input"][1:]
        errors = violations(case, run)
        self.assertIn("terminal input differs from PTY schedule", errors)
        self.assertIn("incomplete PTY schedule", errors)
        self.assertIn("incorrect file bytes: work/events", errors)

    def test_terminal_cases_are_gated_and_replayable(self):
        cases = [c for c in all_cases() if c["suite"] == "terminal"]
        self.assertEqual(len({c["id"] for c in cases}), 47)
        self.assertFalse(any("audit_only" in c for c in cases))
        self.assertEqual(json.loads(json.dumps(cases)), [c for c in all_cases(True) if c["suite"] == "terminal"])
        recovery = list(terminal_regressions())
        self.assertEqual(len({c["id"] for c in recovery}), 18)
        self.assertEqual(json.loads(json.dumps(recovery)), recovery)
        self.assertFalse({c["id"] for c in recovery} & {c["id"] for c in all_cases(True)})

    def test_malformed_keyboard_bytes_are_distinct_from_replacement_text(self):
        case = next(c for c in terminal_regressions() if c["id"] == "terminal-malformed-incomplete")
        run = Observation(returncode=0, trace=case["steps"], checkpoints={"termios_restored": True},
                          files={"work/case.tin": case["script"].encode()})
        run.streams["terminal"] = b"PARITY_DONE\r\n"
        run.streams["terminal-input"] = b"\xf0\x9f" + "猫!\r".encode()
        run.files.update({name: fixture_bytes(data) for name, data in case["file_bytes"].items()})
        self.assertEqual(violations(case, run), [])
        for name in ("work/out", "work/chars"):
            with self.subTest(file=name):
                original = run.files[name]
                run.files[name] = original.decode(errors="replace").encode()
                self.assertEqual(violations(case, run), ["incorrect file bytes: " + name])
                run.files[name] = original

    def test_resume_requires_a_stopped_client(self):
        client = self.client("print('#RETURNING BACK TO TINTIN++.'); print('PARITY_DONE')")
        case = fixture("no-stop", driver="pty", steps=[["resume", None]])
        outcome = execute(case, client)
        self.assertEqual(outcome.error, "client exited before suspension")
        self.assertEqual(outcome.returncode, 0)
        self.assertFalse(outcome.timed_out)

    def test_suspend_requires_restored_terminal_before_resume(self):
        case = next(c for c in all_cases() if c["id"] == "terminal-suspend")
        run = Observation(returncode=0, trace=case["steps"], checkpoints={"termios_restored": True},
                          files={"work/case.tin": case["script"].encode(), "work/out": b"[abc]\n"})
        run.streams["terminal"] = b"PARITY_DONE\r\n"
        run.streams["terminal-input"] = b"ab\x1ac\r"
        self.assertEqual(violations(case, run), ["PTY settings were not restored during suspension"])
        run.checkpoints["suspended"] = False
        self.assertEqual(violations(case, run), ["PTY settings were not restored during suspension"])
        run.checkpoints["suspended"] = True
        self.assertEqual(violations(case, run), [])

    def test_cursor_position_requires_cell_coordinates(self):
        case = fixture("cursor", driver="pty", screen_cursor={"typed": [23, 5]})
        run = Observation(returncode=0, checkpoints={"termios_restored": True})
        run.streams["terminal"] = b"PARITY_DONE\r\n"
        for cursor in ([], [23, 3, False], [23, 8, False]):
            run.checkpoints["typed"] = {"cursor": cursor}
            self.assertIn("expected cursor at [23, 5] in typed", violations(case, run))
        run.checkpoints["typed"] = {"cursor": [23, 5, False]}
        self.assertEqual(violations(case, run), [])

    def test_chat_peer_cases_are_replayable_and_isolated(self):
        def peers(nightly):
            return [c for c in all_cases(nightly) if c["suite"] == "chat" and c["driver"] == "port"]

        cases = peers(False)
        self.assertEqual(len({c["id"] for c in cases}), 45)
        self.assertEqual(json.loads(json.dumps(cases)), peers(True))
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertNotIn("audit_only", case)
                self.assertTrue(case["exact_files"])
                self.assertIn("server-to-client", case)
                self.assertEqual(case["steps"][-1], ["eof", None])
                if not case["id"].endswith("reserved-name"):
                    self.assertEqual(case["steps"][1], steps_for_ready("server-to-client", b"YES:Alice\n"))

    def test_chat_ping_requires_one_framed_timestamp_within_lifetime(self):
        case = next(c for c in all_cases() if c["id"] == "chat-ping")
        run = Observation(returncode=0, trace=case["steps"], files={"work/case.tin": case["script"].encode()},
                          ids={"start_us": 1000, "end_us": 1002})
        run.streams["stdout"] = "\n".join(case["expect"]).encode()
        run.streams["client-to-server"] = b"".join(bytes.fromhex(data) for op, data in case["steps"] if op == "send")
        expected = fixture_bytes(case["server-to-client"])
        for stamp in (b"999", b"1000", b"1001", b"1002", b"1003", b"@PING@", b"1001\xff\x1a1001", b"01001"):
            with self.subTest(stamp=stamp):
                wire = expected.replace(b"@PING@", stamp)
                run.streams["server-to-client"] = wire
                valid = stamp in (b"1000", b"1001", b"1002")
                self.assertEqual(violations(case, run) == [], valid)
                self.assertEqual(normalized(case, run)["server-to-client"], expected if valid else wire)
                self.assertEqual(run.streams["server-to-client"], wire)

    def test_chat_transfer_checks_file_bytes_independently_of_speed(self):
        case = next(c for c in all_cases() if c["id"] == "chat-receive-501")
        payload = fixture_bytes(case["file_bytes"]["work/sample"])
        self.assertEqual(payload[498:], "猫".encode())
        run = Observation(returncode=0, trace=case["steps"],
                          files={"work/case.tin": case["script"].encode(), "work/sample": payload})
        run.streams["client-to-server"] = b"".join(bytes.fromhex(data) for op, data in case["steps"] if op == "send")
        run.streams["server-to-client"] = fixture_bytes(case["server-to-client"])
        prefix = case["chat_rate"]
        output = "\n".join(case["expect"]).replace(prefix, "<CHAT> " + prefix + "42.5 KB/s.")
        run.streams["stdout"] = output.encode()
        self.assertEqual(violations(case, run), [])
        view = normalized(case, run)
        self.assertEqual(view["stdout"], output.replace("42.5", "@RATE@").encode())
        self.assertEqual(view["tree/work/sample"], payload)
        run.files["work/sample"] = payload[:-1]
        run.streams["stdout"] = output.replace("42.5", "@RATE@").encode()
        errors = violations(case, run)
        self.assertIn("incorrect file bytes: work/sample", errors)
        self.assertIn("missing or invalid chat transfer rate", errors)

    def test_port_cases_are_gated_and_replayable(self):
        cases = [case for case in all_cases() if case["suite"] == "port"]
        self.assertEqual(len({case["id"] for case in cases}), 47)
        self.assertEqual(cases, json.loads(json.dumps(cases)))
        self.assertEqual(cases, [case for case in all_cases(True) if case["suite"] == "port"])
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertNotIn("audit_only", case)
                self.assertEqual(case["driver"], "port")
                self.assertTrue(case["covers"])
                self.assertTrue(case["steps"])
                self.assertIn("server-to-client", case)
                self.assertTrue(case["exact_files"])
        # No fallback to a host listener if network isolation is unavailable.
        with patch("run.sys.platform", "darwin"):
            self.assertIn("network namespaces", capability(cases[0]))
        with patch("run.sys.platform", "linux"), patch("run.subprocess.run", side_effect=FileNotFoundError()):
            self.assertIn("isolated loopback unavailable", capability(cases[0]))

    def test_port_rejects_shared_wire_and_schedule_errors(self):
        case = next(case for case in all_cases() if case["id"] == "port-split-utf8")
        run = Observation(returncode=0, trace=case["steps"].copy(), files={"work/case.tin": case["script"].encode()})
        run.streams["stdout"] = "\n".join(case["expect"]).encode()
        run.streams["server-to-client"] = fixture_bytes(case["server-to-client"])
        run.streams["client-to-server"] = "a猫!\n".encode()
        self.assertEqual(violations(case, run), [])
        run.streams["client-to-server"] = "a�!\n".encode()
        run.streams["server-to-client"] = run.streams["server-to-client"][:-4]
        run.trace.pop()
        errors = violations(case, run)
        self.assertIn("peer bytes differ from port schedule", errors)
        self.assertIn("incomplete port schedule", errors)
        self.assertTrue(any("port reply differs" in error for error in errors))
        result = classify(case, {side: [run] for side in ("reference", "candidate")},
                          {side: [errors] for side in ("reference", "candidate")})
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["differences"], [])

    def test_mssp_normalizes_only_valid_creation_time(self):
        case = next(case for case in all_cases() if case["id"] == "port-mssp")
        run = Observation(returncode=0, trace=case["steps"], files={"work/case.tin": case["script"].encode()},
                          ids={"start_second": 1000, "end_second": 1001})
        run.streams["stdout"] = "\n".join(case["expect"]).encode()
        run.streams["client-to-server"] = b"\xff\xfdF"
        expected = fixture_bytes(case["server-to-client"])
        for stamp in (b"1000", b"1001", b"999", b"1002", b"@UPTIME@", b"0", b""):
            with self.subTest(stamp=stamp):
                wire = expected.replace(b"@UPTIME@", stamp)
                run.streams["server-to-client"] = wire
                valid = stamp in (b"1000", b"1001")
                self.assertEqual(normalized(case, run)["server-to-client"], expected if valid else wire)
                self.assertEqual(violations(case, run) == [], valid)
                self.assertEqual(run.streams["server-to-client"], wire)
        run.streams["server-to-client"] = expected.replace(b"@UPTIME@", b"1000").replace(b"4050", b"4051")
        self.assertTrue(violations(case, run))

    def test_help_topic_selection_and_wrong_article(self):
        cases = [case for case in all_cases() if case["suite"] == "help"]
        self.assertEqual(len(cases), 104)
        self.assertEqual(len({case["help_topic"] for case in cases}), 104)
        self.assertEqual(len({case["expect"][0] for case in cases}), 104)
        for case in cases:
            self.assertNotIn("audit_only", case)
            self.assertIn("#help {" + case["help_topic"] + "}", case["script"])
        case = next(case for case in cases if case["help_topic"] == "ELSE")
        run = Observation(returncode=0, files={"work/case.tin": case["script"].encode()})
        header, footer = case["expect"]
        for text in (header, header.replace("#else ", "#elseif ") + footer, footer + header):
            run.streams["stdout"] = (text + "\nPARITY_DONE\n").encode()
            self.assertTrue(violations(case, run))
        run.streams["stdout"] = (header + footer + "\nPARITY_DONE\n").encode()
        self.assertEqual(violations(case, run), [])

    def test_two_session_transcripts_and_script_are_independently_checked(self):
        case = next(c for c in all_cases() if c["id"] == "session-zap")
        materialized = case["script"].replace("@HOST@", "127.0.0.1").replace("@PORT@", "43210").encode()
        result = Observation(returncode=0, port=43210, trace=case["steps"],
                             files={"work/case.tin": materialized, "work/ev": b"first\nsecond\nsecond\n"})
        result.streams["stdout"] = b"#SESSION 'probe' DIED.\nPARITY_DONE\n"
        result.streams["client-to-server"] = b"left\r\n"
        result.streams["second-to-server"] = b"right\r\n" * 2
        self.assertEqual(violations(case, result), [])
        result.files["work/case.tin"] = materialized.replace(b"43210", b"43211")
        result.streams["second-to-server"] = b"right\r\n"
        errors = violations(case, result)
        self.assertIn("incorrect file bytes: work/case.tin", errors)
        self.assertTrue(any(e.startswith("second-to-server differs at byte 7") for e in errors))

    def test_output_events_preserve_fragment_bytes_and_callback_order(self):
        cases = {c["id"]: c for c in all_cases() if c["id"].startswith("output-")}
        self.assertEqual(len(cases), 31)
        self.assertEqual(cases, json.loads(json.dumps(cases)))
        for name, old, wrong in (
            ("patch-emoji", b"O[\xf0]", "O[�]".encode()),
            ("prompt-unicode", b"[19][10]", b"[9][4]"),
            ("catch-received-line", b"C[blocked][blocked]\n", b""),
            ("rewrite", b"fired\nD[new][new]", b"D[old][old]\nfired"),
        ):
            with self.subTest(name=name):
                case = cases["output-" + name]
                log = fixture_bytes(case["file_bytes"]["work/ev"])
                script = case["script"].replace("@HOST@", "127.0.0.1").replace("@PORT@", "43210")
                result = Observation(returncode=0, port=43210, trace=case["steps"],
                                     files={"work/case.tin": script.encode(), "work/ev": log})
                result.streams["stdout"] = b"new\nPARITY_DONE\n"
                result.streams["client-to-server"] = fixture_bytes(case["client-to-server"])
                result.streams["server-to-client"] = b"".join(
                    bytes.fromhex(data) for step, data in case["steps"] if step == "send")
                self.assertEqual(violations(case, result), [])
                result.files["work/ev"] = log.replace(old, wrong, 1)
                self.assertEqual(violations(case, result), ["incorrect file bytes: work/ev"])

    def test_intercepted_offers_cover_high_bits_without_resets(self):
        for case in option_events():
            if case["id"].startswith("telnet-mixed-"):
                continue
            verb = 253 if case["id"].endswith("-do") else 251
            offered = b"".join(bytes([255, verb, n]) * 2 for n in range(31, 256, 32))
            self.assertEqual(bytes.fromhex(case["steps"][1][1]), offered + b"END_INPUT\r\n")
            self.assertEqual(fixture_bytes(case["client-to-server"]), b"READY\r\nEND_ACK\r\n")
            if verb == 253:
                self.assertIn("#event {CATCH IAC DO NAWS}", case["script"])
                self.assertEqual(case["file_bytes"]["work/ev"].count("CATCH IAC DO NAWS\n"), 2)

    def test_split_frame_checks_all_cuts_and_raw_event_bytes(self):
        data = b"x\xff\xff\xf0y"
        case = split_frame("binary", 100, data, [b""], log=b"[x\xff\xf0y]\n")
        frame = b"\xff\xfa\x64" + data + b"\xff\xf0"
        expected = [steps_for_ready("client-to-server", b"READY\r\n")]
        for cut in range(1, len(frame)):
            expected.extend([["send", (b"part\r\n" + frame[:cut]).hex()],
                             steps_for_ready("client-to-server", b"PART\r\n"),
                             ["send", (frame[cut:] + b"ok\r\n").hex()],
                             steps_for_ready("client-to-server", b"OK\r\n")])
        self.assertEqual(case["steps"][:-3], expected)
        result = Observation(returncode=0, trace=case["steps"], files={"work/case.tin": case["script"].encode()})
        result.streams["stdout"] = b"END_INPUT\nPARITY_DONE\n"
        result.streams["server-to-client"] = b"".join(
            bytes.fromhex(data) for step, data in case["steps"] if step == "send")
        result.streams["client-to-server"] = b"READY\r\n" + b"PART\r\nOK\r\n" * (len(frame) - 1) + b"END_ACK\r\n"
        log = b"line[part]\n[x\xff\xf0y]\nline[ok]\n" * (len(frame) - 1) + b"line[END_INPUT]\n"
        result.files["work/ev"] = log
        self.assertEqual(violations(case, result), [])
        result.files["work/ev"] = log.replace(b"\xff\xf0y]\nline[ok]", b"]\nline[yok]", 1)
        self.assertEqual(violations(case, result), ["incorrect file bytes: work/ev"])

    def test_takeover_checks_both_display_streams(self):
        case = next(c for c in all_cases() if c["id"] == "daemon-takeover")
        result = Observation(returncode=0, files={"work/case.tin": case["script"].encode()})
        result.streams["stdout"] = b"PARITY_DONE\n"
        result.files.update({name: fixture_bytes(data) for name, data in case["file_bytes"].items()})
        self.assertEqual(violations(case, result), [])
        result.files["work/first.wire"] += b"\x1b[0m#SIGNAL: SIGTSTP\x1b[0m\n"
        result.files["work/second.wire"] = result.files["work/second.wire"].replace(b"finish", b"")
        self.assertCountEqual(violations(case, result),
                              ["incorrect file bytes: work/first.wire", "incorrect file bytes: work/second.wire"])

    def test_redraw_is_required_before_enter(self):
        case = next(c for c in terminal_regressions() if c["id"] == "terminal-surrogate-edit")
        self.assertEqual(case["steps"][-2:], [
            steps_for_ready("terminal", b"\x1b[80X\xed\xa0\x80Xb"), ["type", "0d"]])
        result = Observation(returncode=0, trace=case["steps"], checkpoints={"termios_restored": True},
                             files={"work/case.tin": case["script"].encode(), "work/out": b"[\xed\xa0\x80Xb]\n"})
        result.streams["terminal-input"] = b"\xed\xa0\x80b\x1b[DX\r"
        result.streams["terminal"] = b"debug: cursor_redraw_line: corrupted utf-8 detected\r\nPARITY_DONE\r\n"
        self.assertTrue(any("cursor_redraw_line" in error for error in violations(case, result)))

    def test_telnet_option_coverage_and_reset_sequence(self):
        gate = [case for case in all_cases() if case["suite"] == "telnet"]
        self.assertEqual(len(gate), 92)
        self.assertFalse(any("audit_only" in case for case in gate))
        for direction, verb in (("will", 251), ("do", 253)):
            seen = []
            for case in gate + list(negotiation_cases(high_bits=True)):
                if not case["id"].startswith(f"telnet-{direction}-"):
                    continue
                options = case["telnet_options"]
                for option in options:
                    self.assertEqual(option % 32 == 31, case["id"].endswith("high-bits"))
                seen.extend(options)
                payload = b"".join(bytes.fromhex(data) for step, data in case["steps"] if step == "send")
                expected = b"".join(bytes([255, command, opt]) for opt in options
                                    for command in (verb, verb, verb + 1, verb))
                self.assertEqual(payload, expected + b"END_INPUT\r\n")
            self.assertCountEqual(seen, range(256))

    def test_telnet_rejects_extra_and_missing_negotiations(self):
        case = next(case for case in all_cases() if case["id"] == "telnet-charset")
        run = Observation(returncode=0, trace=case["steps"], files={"work/case.tin": case["script"].encode()})
        run.streams["server-to-client"] = bytes.fromhex(case["steps"][1][1])
        run.streams["stdout"] = b"END_INPUT\nPARITY_DONE\n"
        reject = b"\xff\xfa\x2a\x03\xff\xf0"
        accept = b"\xff\xfa\x2a\x02UTF-8\xff\xf0"
        for replies in (reject + accept, accept, reject * 2 + accept, accept + reject):
            run.streams["client-to-server"] = b"READY\r\n" + replies + b"END_ACK\r\n"
            errors = violations(case, run)
            if replies == reject + accept:
                self.assertEqual(errors, [])
            else:
                self.assertTrue(any("client-to-server differs" in error for error in errors))

    def test_capture_and_isolation(self):
        client = self.client("""import os, sys
from pathlib import Path
assert Path('initial').read_bytes() == b'hello'
Path('initial').unlink()
(Path.home() / 'saved').write_bytes(b'new')
print('PARITY_DONE')
print('diagnostic', file=sys.stderr)
""")
        result = execute(fixture("test", files={"initial": "hello"}), client)
        self.assertFalse(Path(result.root).exists())
        self.assertIsNone(result.changes["work/initial"]["after"])
        self.assertEqual(result.files, {"home/saved": b"new"})
        self.assertEqual(result.streams["stderr"], b"diagnostic\n")
        self.assertEqual(result.returncode, 0)

    def test_timeout(self):
        result = execute(fixture("test", timeout=0.2), self.client("import signal; signal.pause()"))
        self.assertTrue(result.timed_out)
        self.assertTrue(result.killed_by_driver)
        self.assertLess(result.returncode, 0)

    def test_output_limit(self):
        with patch("driver.MAX_OUTPUT", 1024):
            result = execute(fixture("test"), self.client("import os; os.write(1, b'x' * 4096)"))
        self.assertIn("byte limit", result.error)
        self.assertEqual(len(result.streams["stdout"]), 1024)

    def test_fixture_and_file_limits(self):
        for name in ("", "/absolute", "../parent", "a/../b"):
            with self.assertRaises(ValueError):
                safe_path(name)
        (self.root / "link").symlink_to("/dev/null")
        manifest, files = snapshot(self.root)
        self.assertEqual(manifest["link"]["kind"], "symlink")
        self.assertEqual(files, {})
        with patch("driver.MAX_FILES", 0), self.assertRaises(DriverError):
            snapshot(self.root)

    def test_bad_manifest(self):
        client = self.client("pass")
        (self.root / "provenance.json").write_text('{"binary_sha256":"wrong"}')
        with self.assertRaises(ValueError):
            read_binary(client)

    def test_same_bad_model_fails(self):
        case = generated_case("model", 0, [[1, "+", 1]], "math")
        run = Observation(returncode=0)
        run.streams["stdout"].extend(b"MODEL[0]=[3]\nPARITY_DONE\n")
        errors = violations(case, run)
        self.assertTrue(errors)
        result = classify(case, {k: [run] for k in ("reference", "candidate")},
                          {k: [errors] for k in ("reference", "candidate")})
        self.assertEqual(result["status"], "mismatch")

    def test_no_input_overwrite_during_normalization(self):
        case = {"driver": "tcp", "script": "port @PORT@"}
        run = Observation(port=4567)
        run.files["work/case.tin"] = b"port 4567 modified"
        self.assertEqual(normalized(case, run)["tree/work/case.tin"], b"port 4567 modified")
        run.files["work/case.tin"] = b"port 4567"
        self.assertEqual(normalized(case, run)["tree/work/case.tin"], b"port @PORT@")

    def test_generator_repeatability_and_valid_reduction(self):
        self.assertEqual(list(all_cases(True)), list(all_cases(True)))
        with self.assertRaises(ValueError):
            generated_case("bad", 1, [["delete", ""]], "list")
        with self.assertRaises(ValueError):
            generated_case("bad", 1, [["destroy", ""]], "lifetime")

    def test_scripts_selection_and_gate(self):
        client = self.client("print('PARITY_DONE')")
        output = self.root / "scripts"
        args = [sys.executable, str(Path(__file__).with_name("run.py")), "--suite", "scripts",
                "--gate", "--repeat", "1", "--reference", str(client), "--candidate", str(client),
                "--artifacts", str(output)]
        wrong = subprocess.run([*args, "--case", "smoke-test"], capture_output=True, timeout=10)
        self.assertEqual(wrong.returncode, 2)
        self.assertIn(b"unknown case(s): smoke-test", wrong.stderr)
        result = subprocess.run([*args, "--case", "script-alias-forward", "--case", "script-flow-seed-23"],
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        summary = json.loads((output / "summary.json").read_text())
        self.assertEqual(summary["cases"], {"script-alias-forward": "mismatch", "script-flow-seed-23": "mismatch"})
        self.assertEqual(summary["excluded_from_gate"], {})

    def test_scripts_are_headless_and_required(self):
        for nightly, expected in ((False, 89), (True, 129)):
            scripts = [case for case in all_cases(nightly) if case["suite"] == "scripts"]
            self.assertEqual(len({case["id"] for case in scripts}), expected)
            for case in scripts:
                self.assertEqual(case["driver"], "headless")
                self.assertNotIn("audit_only", case)
                self.assertEqual(case["stdout"].count("PARITY_DONE"), 1)
                self.assertEqual(case["stderr"], "")
                self.assertTrue(case["exact_files"])

    def test_flow_checkpoints_and_reduction(self):
        operations = [[4, 1, "continue", 2, "alias", 3], [1, 3, "break", 3, "function", 4]]
        case = generated_case("flow", 1, operations, "flow")
        self.assertIn("MODEL[0]=[24][3]", case["stdout"])
        self.assertIn("MODEL[1]=[36][5]", case["stdout"])
        reduced = generated_case("flow", 1, operations[1:], "flow")
        self.assertIn("MODEL[0]=[12][2]", reduced["stdout"])
        self.assertNotIn("MODEL[1]", reduced["stdout"])
        self.assertEqual(reduced["suite"], "scripts")

    def test_call_arguments_and_reduction(self):
        operations = [["relay", -3, "{{a;b} c}"], ["function", 2, r"a\;b"],
                      ["store", -1, "{}"], ["relay", 1, None]]
        case = generated_case("calls", 1, operations, "calls")
        self.assertIn(r"#list cells set 2 {@wrapped{a\;b}}", case["script"])
        self.assertIn("store -1 {}\n", case["script"])
        self.assertIn("relay 1\n", case["script"])
        self.assertIn("MODEL[2]={x{a;b} c}{xa;b}{x}", case["stdout"])
        self.assertIn("MODEL[3]={x}{xa;b}{x}", case["stdout"])
        reduced = generated_case("calls", 1, operations[1:], "calls")
        self.assertIn("MODEL[0]={a}{xa;b}{c}", reduced["stdout"])
        self.assertNotIn("MODEL[3]", reduced["stdout"])
        self.assertEqual(reduced["suite"], "scripts")

    def test_scripts_reject_shared_errors(self):
        case = script_fixture("two", "#showme A;#showme B", ["A", "B"],
                              files={"part.tin": "original"}, file_bytes={"work/state": "AB"})
        for mutation in ("order", "duplicate", "stderr", "extra", "input", "output", "exit"):
            with self.subTest(mutation=mutation):
                run = Observation(returncode=0)
                run.streams["stdout"].extend(case["stdout"].encode())
                run.files = {"work/case.tin": case["script"].encode(), "work/part.tin": b"original",
                             "work/state": b"AB"}
                self.assertFalse(violations(case, run))
                if mutation == "order":
                    swapped = script_fixture("swapped", "", ["B", "A"])
                    run.streams["stdout"] = bytearray(swapped["stdout"].encode())
                elif mutation == "duplicate":
                    run.streams["stdout"][:0] = b"\x1b[0mA\x1b[0m\n"
                elif mutation == "stderr":
                    run.streams["stderr"].extend(b"warning")
                elif mutation == "extra":
                    run.files["work/unexpected"] = b""
                elif mutation == "input":
                    del run.files["work/part.tin"]
                elif mutation == "output":
                    run.files["work/state"] = b"BA"
                else:
                    run.returncode = 1
                errors = violations(case, run)
                sides = ("reference", "candidate")
                result = classify(case, {k: [run] for k in sides}, {k: [errors] for k in sides})
                self.assertEqual(result["status"], "mismatch")

    def test_shrink_real_clients(self):
        # A deterministic model failure with a recognizable, removable expression.
        client = self.client("""from pathlib import Path
for i, expr in enumerate(line for line in Path('case.tin').read_text().splitlines() if line.startswith('#math')):
    print(f'MODEL[{i}]=[0]')
print('PARITY_DONE')
""")
        binaries = {name: Binary(client, {}) for name in ("reference", "candidate")}
        case = generated_case("reduce", 0, [[0, "+", 0], [3, "+", 5], [0, "*", 0]], "math")
        reduced = shrink(case, binaries)
        self.assertEqual(len(reduced["generation"]["operations"]), 1)
        self.assertTrue(violations(reduced, execute(reduced, client)))

    def test_replay_and_nonzero_exit(self):
        saved = self.root / "saved.json"
        saved.write_text(json.dumps(fixture("replay", "original", expect=["original"])))
        client = self.client("print('PARITY_DONE')")
        output = self.root / "results"
        args = [sys.executable, str(Path(__file__).with_name("run.py")), "--replay", str(saved),
                "--reference", str(client), "--candidate", str(client), "--artifacts", str(output)]
        result = subprocess.run(args, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads((output / "summary.json").read_text())["cases"], {"replay": "mismatch"})
        self.assertEqual((output / "replay/candidate-1/raw/tree/work/case.tin").read_text(), "original")
        self.assertTrue((output / "replay/replay.txt").is_file())


if __name__ == "__main__":
    unittest.main()
