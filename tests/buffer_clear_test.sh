#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
TT_BIN="${TT_BIN:-$PWD/zig-out/bin/tt++}"
output=$(timeout -k 2 15 "$TT_BIN" -H tests/buffer_clear_test.tin </dev/null 2>&1)
clean=$(printf '%s\n' "$output" | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g')
for expected in 'CLEAR1: b=L0L1L2L3L4L5 m=L0L1L4L5' 'CLEAR2: t=L0L1L4 r=L4 e=[]'; do
    if [[ "$clean" != *"$expected"* ]]; then
        echo "Missing #buffer clear result $expected"
        echo "$output"
        exit 1
    fi
done
if printf '%s\n' "$clean" | grep -aq 'FATAL ERROR'; then
    echo "$output"
    exit 1
fi
