#!/usr/bin/env bash
# Pack and unpack write files in the current directory. Isolate them from src/.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
client="${TT_BIN:-$repo/zig-out/bin/tt++}"
[[ $client == /* ]] || client="$PWD/$client"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export HOME="$work"
cd "$work"

run_client() {
    if ! timeout -k 2 15 "$client" -H "$@" </dev/null >output 2>&1; then
        cat output
        exit 1
    fi
}

run_client -l validate
grep -Fq 'Invalid: zero' output || { cat output; exit 1; }

cp "$repo/src/validate.h" .
printf '#test unpack\n#end\n' >unpack.tin
printf '#test pack\n#end\n' >pack.tin
run_client pack.tin
cmp "$repo/src/validate.h" validate.h
run_client unpack.tin
test -s validate.tin
mv validate.tin validate
run_client pack.tin
run_client unpack.tin
# The line logger adds a trailing newline on each unpack.
test "$(cat validate)" = "$(cat validate.tin)"
printf '#test validate\n#showme {VALIDATION_ERRORS=$error}\n#end\n' >check.tin
run_client check.tin
grep -Fq 'VALIDATION_ERRORS=0' output || { cat output; exit 1; }

# A malformed local file must not silently fall back to the packaged tests.
printf 'char *tt_valid = "invalid";\n' >validate.h
if timeout -k 2 15 "$client" -H -l validate </dev/null >output 2>&1; then
    echo "Malformed validator unexpectedly succeeded"
    exit 1
fi
grep -Fq 'Validation did not produce an error count' output || { cat output; exit 1; }
