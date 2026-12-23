#!/usr/bin/env python3
"""Build the pinned upstream C client in a new, independent source export."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = "f640973a11e6012dfcb5d27d25cc876618ea7c00"
LIBRARIES = ("libpcre2-8", "zlib", "libzstd", "gnutls")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def version(*args):
    try:
        return subprocess.check_output(args, stderr=subprocess.STDOUT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def host():
    return {
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "libc": platform.libc_ver(),
        "os_release": (Path("/etc/os-release").read_text()
                       if Path("/etc/os-release").is_file() else None),
        "dependencies": {name: version("pkg-config", "--modversion", name) for name in LIBRARIES},
    }


def linkage(binary):
    args = ("otool", "-L") if platform.system() == "Darwin" else ("ldd",)
    return version(*args, str(binary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="new directory for build and evidence")
    parser.add_argument("--source-repo", default=ROOT, type=Path, help="Git repository containing the pin")
    parser.add_argument("-j", "--jobs", default=4, type=int, choices=range(1, 5))
    parser.add_argument("--sanitize", action="store_true", help="C only, with ASan and UBSan")
    args = parser.parse_args()
    output = args.output.resolve()
    source_repo = args.source_repo.resolve()
    subprocess.run(["git", "-C", source_repo, "cat-file", "-e", REFERENCE + "^{commit}"], check=True)
    compiler = shutil.which(os.environ.get("CC", "cc"))
    if compiler is None:
        parser.error("CC must name a C compiler executable")
    make = shutil.which("gmake") or shutil.which("make")
    if make is None:
        parser.error("make is required")
    output.mkdir(parents=True, exist_ok=False)
    archive = output / "source.tar"
    with archive.open("wb") as stream:
        subprocess.run(["git", "-C", source_repo, "archive", "--format=tar", REFERENCE],
                       stdout=stream, check=True)
    source = output / "source"
    source.mkdir()
    subprocess.run(["tar", "-xf", archive, "-C", source], check=True)
    flags = ["-g", "-O2", "-Wall"]
    if args.sanitize:
        flags = ["-g", "-O1", "-Wall", "-fno-omit-frame-pointer",
                 "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        if platform.system() == "Linux":
            flags += ["-fno-pie", "-no-pie"]
    configure = ["./configure"]
    # Use the same compiler for configure and make. The makefile embeds
    # GCC-specific LTO flags, so supply a portable explicit compiler command.
    make_args = [make, f"-j{args.jobs}", f"CC={shlex.join([compiler, *flags])}"]
    build_env = {k: v for k, v in os.environ.items()
                 if k in ("PATH", "PKG_CONFIG_PATH", "PKG_CONFIG_LIBDIR", "SDKROOT",
                          "MACOSX_DEPLOYMENT_TARGET", "CPATH", "LIBRARY_PATH")}
    build_env.update({"LC_ALL": "C", "TZ": "UTC", "CC": compiler, "CONFIG_SITE": "/dev/null"})
    with tempfile.TemporaryDirectory(prefix="build-home-", dir=output) as home:
        build_env["HOME"] = home
        for label, command in (("configure", configure), ("make", make_args)):
            log = output / f"{label}.log"
            with log.open("wb") as stream:
                result = subprocess.run(command, cwd=source / "src", env=build_env,
                                        stdout=stream, stderr=subprocess.STDOUT)
            if result.returncode:
                raise SystemExit(f"{label} failed ({result.returncode}); see {log}")
    src = source / "src"
    binary = output / "tt++"
    shutil.copy2(src / binary.name, binary)
    config = src / "config.h"
    provenance = {
        **host(),
        "source_repo": str(source_repo),
        "source_commit": REFERENCE,
        "source_tree": version("git", "-C", str(source_repo), "rev-parse", REFERENCE + "^{tree}"),
        "source_tar_sha256": sha256(archive),
        "binary_sha256": sha256(binary),
        "configure": configure,
        "make": make_args,
        "compiler": version(compiler, "--version"),
        "build_environment": {k: v for k, v in build_env.items() if k != "HOME"},
        "config_sha256": sha256(config),
        "features": [line for line in config.read_text().splitlines() if line.startswith("#define ")],
        "linkage": linkage(binary),
        "sanitized": args.sanitize,
    }
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(binary)


if __name__ == "__main__":
    main()
