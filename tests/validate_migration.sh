#!/usr/bin/env bash
# Run the full native Zig migration checks from any working directory.
set -euo pipefail
cd "$(dirname "$0")/.."

version=$(zig version)
if [[ $version != 0.16.* && $version != 0.17.* ]]; then
    echo "Expected Zig 0.16.x or 0.17.x on PATH, found $version" >&2
    exit 1
fi
for tool in python3 openssl timeout; do
    command -v "$tool" >/dev/null || { echo "Missing $tool on PATH" >&2; exit 1; }
done
if [[ ! -f src/config.h ]]; then
    (cd src && ./configure)
fi

echo "Validating TinTin++ on $(uname -sm) with Zig $version"
zig build "$@"
zig build test --summary all "$@"
bash tests/run_tests.sh </dev/null
python3 tests/scan_metadata.py
python3 tests/network_loopback.py
python3 tests/telopt_packets_test.py
if [[ $(uname -s) == Linux ]]; then
    python3 tests/client_runtime.py
fi
echo "All automated migration checks passed."
