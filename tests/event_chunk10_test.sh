#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
output=$(./zig-out/bin/tt++ -H tests/event_chunk10_test.tin </dev/null)
[[ $(printf '%s\n' "$output" | grep -c '+ \[RECEIVED INPUT  *\]') -eq 1 ]]
[[ $(printf '%s\n' "$output" | grep -c -- '- \[RECEIVED INPUT  *\]') -eq 1 ]]
