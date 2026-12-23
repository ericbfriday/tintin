"""Failures that must stay visible even on identical runs or saved replay."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cases import all_cases, fixture, generated_case
from driver import DriverError, Observation, execute, safe_path, snapshot
from run import Binary, classify, normalized, read_binary, shrink, violations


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
