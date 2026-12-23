#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
TT_BIN="${TT_BIN:-$PWD/zig-out/bin/tt++}"
output=$(timeout -k 2 15 "$TT_BIN" -H tests/event_chunk10_test.tin </dev/null)
[[ $(printf '%s\n' "$output" | grep -c '+ \[RECEIVED INPUT  *\]') -eq 1 ]]
[[ $(printf '%s\n' "$output" | grep -c -- '- \[RECEIVED INPUT  *\]') -eq 1 ]]
