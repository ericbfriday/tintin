#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
TT_BIN="${TT_BIN:-$PWD/zig-out/bin/tt++}"
[[ $TT_BIN == /* ]] || TT_BIN="$PWD/$TT_BIN"
TEST_TIN="$PWD/tests/line_log_test.tin"
WORKDIR=$(mktemp -d)
trap 'rm -rf "$WORKDIR"' EXIT
cd "$WORKDIR"
output=$(timeout -k 2 15 "$TT_BIN" -H "$TEST_TIN" </dev/null 2>&1) || { echo "$output"; exit 1; }
clean=$(printf '%s\n' "$output" | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g')
for expected in '#ERROR: #LINE LOG {nosuchdir/bad.log}: COULDN' \
    '#ERROR: #LINE LOGVERBATIM {nosuchdir/bad.log}: COULDN' \
    'NEXT MARKER' 'LINE LOG END'; do
    if [[ "$clean" != *"$expected"* ]]; then
        echo "Missing #line log result $expected"
        echo "$output"
        exit 1
    fi
done
[[ $(printf '%s\n' "$output" | grep -c 'NEXT MARKER') -eq 1 ]]
diff <(printf 'third\n') line.log
diff <(printf 'first\nsecond\nfourth\n') moved.log
diff <(printf 'NEXT MARKER\n') next.log
diff <(printf 'vfirst\nvsecond\n') verb.log
diff <(printf 'VERBATIM MARKER\n') nextverb.log
