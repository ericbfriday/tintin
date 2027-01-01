import copy
import hashlib
import unittest

from build_reference import REFERENCE
from driver import Observation, telnet, wire_view
from run import classify, differences, normalized, violations


class ComparatorTests(unittest.TestCase):
    def setUp(self):
        self.case = {"driver": "headless"}
        self.good = Observation(returncode=0)
        self.good.streams["stdout"].extend(b"FIRST\nEVENT one\nPARITY_DONE\n")
        self.good.streams["client-to-server"].extend(bytes.fromhex("fffec8"))
        self.good.files["work/test.log"] = b"abc"
        self.good.checkpoints["ready"] = {"cells": [{"text": "A", "fg": "red"}]}
        self.assertEqual(self.compare(self.good)["status"], "pass")

    def compare(self, altered, *, case=None, both=False):
        case = case or self.case
        left = altered if both else self.good
        runs = {"reference": [left, left], "candidate": [altered, altered]}
        checks = {side: [violations(case, item) for item in outcomes] for side, outcomes in runs.items()}
        return classify(case, runs, checks)

    def assert_fault(self, change, field, offset=None):
        altered = copy.deepcopy(self.good)
        change(altered)
        result = self.compare(altered)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual([item["observation"] for item in result["differences"]], [field])
        if offset is not None:
            self.assertEqual(result["differences"][0]["offset"], offset)

    def test_bad_bytes_are_not_replacement_characters(self):
        case = dict(self.case, model=["MODEL[0]=�"])
        self.good.streams["stdout"] = bytearray("MODEL[0]=�\nPARITY_DONE\n".encode())
        self.assertEqual(self.compare(self.good, case=case)["status"], "pass")
        self.good.streams["stdout"] = bytearray(b"MODEL[0]=\xff\nPARITY_DONE\n")
        result = self.compare(self.good, case=case, both=True)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["assertions"]["candidate"][0], ["state model differs at byte 9"])

    def test_shared_tcp_errors_fail_independent_byte_checks(self):
        case = {"driver": "tcp", "steps": [["send", "c3"], ["send", "a9"]],
                "client-to-server": {"hex": "e90d0a"}}
        self.good.trace = case["steps"]
        self.good.streams["client-to-server"] = bytearray(b"\xe9\r\n")
        self.good.streams["server-to-client"].extend("é".encode())
        self.assertEqual(violations(case, self.good), [])
        for stream, wrong in (("client-to-server", b"\xc3\xa9\r\n"),
                              ("client-to-server", b"\xe9\r\n\xe9\r\n"),
                              ("server-to-client", b"\xc3")):
            with self.subTest(stream=stream, wrong=wrong):
                altered = copy.deepcopy(self.good)
                altered.streams[stream] = bytearray(wrong)
                result = self.compare(altered, case=case, both=True)
                self.assertEqual(result["status"], "mismatch")
                self.assertEqual(result["differences"], [])
                self.assertTrue(result["assertions"]["reference"][0])

    def test_shared_wrong_screen_cells_fail(self):
        case = {"driver": "pty", "screen_cells": {"edited": [[0, 0, "中"], [0, 1, ""], [0, 2, "X"]]}}
        self.good.streams["terminal"].extend(b"PARITY_DONE")
        self.good.checkpoints["termios_restored"] = True
        self.good.checkpoints["edited"] = {"cells": [[{"data": ch} for ch in ["中", "", "X"]]]}
        self.assertEqual(violations(case, self.good), [])
        for row in (["中", "X", ""], ["中", " ", "X"], ["中", ""], []):
            with self.subTest(row=row):
                self.good.checkpoints["edited"]["cells"] = [[{"data": ch} for ch in row]]
                self.assertEqual(self.compare(self.good, case=case, both=True)["status"], "mismatch")

    def test_missing_map_is_not_a_map_without_exits(self):
        case = dict(self.case, map_exits={"work/empty.map": []})
        self.assertTrue(violations(case, self.good))
        self.good.files["work/empty.map"] = b"R {1}{}\n"
        self.assertEqual(violations(case, self.good), [])

    def test_map_room_membership(self):
        case = {"driver": "headless", "map_rooms": {"work/map": [1, 4]}}
        self.good.files["work/map"] = b"R {1}{}\nR {4}{}\n"
        self.assertEqual(violations(case, self.good), [])
        self.good.files["work/map"] += b"R {500}{}\n"
        self.assertIn("expected rooms [1, 4] in work/map", violations(case, self.good))
        del self.good.files["work/map"]
        self.assertIn("expected rooms [1, 4] in work/map", violations(case, self.good))

    def test_missing_line(self):
        self.assert_fault(lambda run: run.streams["stdout"].__delitem__(slice(0, 6)), "stdout", 0)

    def test_duplicate_event(self):
        self.assert_fault(lambda run: run.streams["stdout"].__setitem__(
            slice(6, 6), b"EVENT one\n"), "stdout", 16)

    def test_changed_file_byte(self):
        self.assert_fault(lambda run: run.files.update({"work/test.log": b"axc"}), "tree/work/test.log", 1)

    def test_terminal_attribute(self):
        self.assert_fault(lambda run: run.checkpoints["ready"]["cells"][0].update(fg="blue"), "terminal.json")

    def test_negotiation_reply(self):
        self.assert_fault(lambda run: run.streams["client-to-server"].__setitem__(1, 253), "client-to-server", 1)

    def test_fail_closed_with_both_sides_missing_completion(self):
        for stream in (b"", b"EVENT one\n", b"PARITY_DONE\nPARITY_DONE\n"):
            with self.subTest(stream=stream):
                altered = copy.deepcopy(self.good)
                altered.streams["stdout"] = bytearray(stream)
                self.assertEqual(self.compare(altered, both=True)["status"], "mismatch")

    def test_repetition_catches_instability(self):
        altered = copy.deepcopy(self.good)
        altered.streams["stdout"].extend(b"extra")
        result = classify(self.case, {"reference": [self.good, altered], "candidate": [self.good, self.good]},
                          {"reference": [[], []], "candidate": [[], []]})
        self.assertEqual(result["status"], "flaky/inconclusive")

    def test_crash_and_timeout_never_pass_when_both_match(self):
        for timeout, status in ((False, "crash"), (True, "timeout")):
            with self.subTest(status=status):
                altered = copy.deepcopy(self.good)
                altered.returncode = -9
                altered.timed_out = timeout
                self.assertEqual(self.compare(altered, both=True)["status"], status)

    def test_rejects_unexpected_extra_and_preserves_ansi(self):
        self.assert_fault(lambda run: run.streams["stdout"].extend(b"\x1b[5m\r "), "stdout")

    def test_port_normalization_limited_to_connection_diagnostics(self):
        self.good.streams["stdout"] = bytearray(
            b"#TRYING TO CONNECT 'probe' TO '127.0.0.1' PORT '12345'.\nOTHER '12345'\n")
        self.good.port = 12345
        self.assertEqual(normalized(self.case, self.good)["stdout"],
                         b"#TRYING TO CONNECT 'probe' TO '127.0.0.1' PORT '@PORT@'.\nOTHER '12345'\n")

    def test_missing_file_differs_from_empty_file(self):
        self.assertEqual(differences({}, {"a": b""})[0]["offset"], 0)

    def test_reviewed_divergence_requires_both_exact_outcomes(self):
        changed = copy.deepcopy(self.good)
        changed.streams["stdout"].extend(b"extra")
        digest = lambda outcome: hashlib.sha256(outcome.streams["stdout"]).hexdigest()
        rule = {
            "id": "sample", "owner": "fixture owner", "rationale": "test",
            "upstream_commit": REFERENCE,
            "observations": {"stdout": {"reference": digest(self.good), "candidate": digest(changed)}},
            "assertions": {"reference": [], "candidate": []},
        }
        case = dict(self.case, divergence=rule)
        self.assertEqual(self.compare(changed, case=case)["status"], "approved divergence")
        self.assertEqual(self.compare(self.good, case=case)["status"], "mismatch")
        changed.streams["stdout"].extend(b"!")
        self.assertEqual(self.compare(changed, case=case)["status"], "mismatch")

    def test_decodes_telnet_without_packet_boundaries(self):
        view = telnet(bytearray(bytes.fromhex("41ffff42fffbc8fffa270100ff")))
        self.assertEqual(view, {"text": "41ff42", "transitions": [
            {"text_offset": 3, "bytes": "fffbc8", "complete": True},
            {"text_offset": 3, "bytes": "fffa270100ff", "complete": False},
        ]})

    def test_escaped_iac_before_se_does_not_terminate_a_frame(self):
        message = b"\xff\xfa\xc9x\xff\xff\xf0y\xff\xf0"
        for cut in range(2, len(message)):
            self.assertFalse(telnet(message[:cut])["transitions"][0]["complete"])
        self.assertEqual(telnet(message + b"ok"), {
            "text": "6f6b", "transitions": [{"text_offset": 0, "bytes": message.hex(), "complete": True}]})

    def test_compression_reports_completed_stream_and_tail(self):
        import zlib

        for kind, option in (("mccp1", 85), ("mccp2", 86)):
            with self.subTest(kind=kind):
                marker = bytes([255, 250, option, 255, 240])
                data = marker + zlib.compress(b"sample\r\n") + b"tail\n"
                view = wire_view(data, kind)
                self.assertTrue(view["stream_complete"])
                self.assertEqual(view["decoded"]["text"], b"sample\r\n".hex())
                self.assertEqual(view["trailing"]["text"], b"tail\n".hex())


if __name__ == "__main__":
    unittest.main()
