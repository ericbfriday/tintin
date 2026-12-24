#!/usr/bin/env python3
"""Check SCAN DIR against the host filesystem, including its single-file path."""

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    client = Path(os.environ.get("TT_BIN", ROOT / "zig-out/bin/tt++")).resolve()
    with tempfile.TemporaryDirectory() as work:
        data = Path(work) / "data"
        (data / "subdir").mkdir(parents=True)
        probe = data / "file"
        probe.write_bytes(b"hello")
        probe.chmod(0o640)
        os.utime(probe, (1700000000, 1700000000))
        info = probe.stat()
        metadata = f"1:{info.st_size}:{info.st_mode}:{int(info.st_mtime)}"
        result = subprocess.run(
            [client, "-G", "-T", "-H", ROOT / "tests/scan_metadata.tin"],
            cwd=work, env={**os.environ, "HOME": work}, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=10, check=True,
        )
        for expected in (f"SCAN_FILE={metadata}", "SCAN_DIR=0", f"SCAN_SINGLE={metadata}"):
            if expected.encode() not in result.stdout:
                raise AssertionError(f"missing {expected!r} in {result.stdout!r}")
        if b"#SYSTEM ERROR" in result.stdout or result.stderr:
            raise AssertionError(f"unexpected diagnostics: {result!r}")
    print("SCAN DIR metadata passed")


if __name__ == "__main__":
    main()
