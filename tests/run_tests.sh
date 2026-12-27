#!/bin/bash

# Simple automated testing framework for TinTin++ Zigified

cd "$(dirname "$0")/.." || exit 1
export TT_BIN="${TT_BIN:-$PWD/zig-out/bin/tt++}"
[[ $TT_BIN == /* ]] || TT_BIN="$PWD/$TT_BIN"
SMOKE_TEST="tests/smoke_test.tin"

if [ ! -x "$TT_BIN" ]; then
    echo "Error: TinTin++ binary not found at $TT_BIN. Run 'zig build' first."
    exit 1
fi

run_headless_script() {
    local status=0
    OUTPUT=$(timeout -k 2 "$1" "$TT_BIN" -H "$2" </dev/null 2>&1) || status=$?
    if (( status != 0 )); then
        echo "$OUTPUT" >&2
        echo "$2 failed with exit status $status (124 = timeout, 139 = segmentation fault)" >&2
        exit "$status"
    fi
}

echo "Running smoke test..."
run_headless_script 15 "$SMOKE_TEST"

if echo "$OUTPUT" | grep -q "SMOKE TEST SUCCESS"; then
    echo "Smoke test passed!"
else
    echo "Smoke test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running list tokenize and refine test..."
run_headless_script 15 "tests/list_test.tin"

if echo "$OUTPUT" | grep -q "LIST 1: a ; b ; c" &&
   echo "$OUTPUT" | grep -q "LIST 2 ITEMS 1,2,7,8: { a } {" &&
   echo "$OUTPUT" | grep -q "LIST REFINE: 2,20,2"; then
    echo "List tokenize and refine test passed!"
else
    echo "List tokenize and refine test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running sort regression test..."
run_headless_script 15 "tests/sort_test.tin"

if echo "$OUTPUT" | grep -q "NUM256 OK" \
&& echo "$OUTPUT" | grep -q "NUMREV OK" \
&& echo "$OUTPUT" | grep -q "NUMSORT OK" \
&& echo "$OUTPUT" | grep -q "NUM40 OK" \
&& echo "$OUTPUT" | grep -q "NUMDUP OK" \
&& echo "$OUTPUT" | grep -q "NUMTINY OK" \
&& echo "$OUTPUT" | grep -q "STR64 OK"; then
    echo "Sort regression test passed!"
else
    echo "Sort regression test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

# Add more tests here as they are developed
echo "Running string regression test..."
run_headless_script 15 "tests/string_regression.tin"

if echo "$OUTPUT" | grep -q "FORMAT 1: '     hello'" && echo "$OUTPUT" | grep -q "FORMAT 2: 'world     '" && echo "$OUTPUT" | grep -q "FORMAT 3: '    center'" && echo "$OUTPUT" | grep -q "FORMAT 5: 'tru'"; then
    echo "String regression test passed!"
else
    echo "String regression test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running encoding regression test..."
run_headless_script 15 "tests/encoding_test.tin"
for expected in 'ESCAPES:é|ࠀ|࿿|€|😀|🙂' 'INVALID:�|�|�' 'TOKENS:4:é:界:😀' \
                'VALUES:é:ࠀ:😀:233:128512' 'RANGE:�:�:�:�' 'REVERSE:é😀界éA'; do
    if [[ $OUTPUT != *"$expected"* ]]; then
        printf 'Missing %s in encoding test output\n%s\n' "$expected" "$OUTPUT" >&2
        exit 1
    fi
done
echo "Encoding regression test passed!"

echo "Running variadic bridge test..."
run_headless_script 15 "tests/variadic_test.tin"

if echo "$OUTPUT" | grep -q "VARIADIC FORMAT: value+42" && echo "$OUTPUT" | grep -q "VARIADIC EVENT OK" && echo "$OUTPUT" | grep -q "VARIADIC DELAY OK"; then
    echo "Variadic test passed!"
else
    echo "Variadic test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running parser regression test..."
run_headless_script 15 "tests/parse_test.tin"

if echo "$OUTPUT" | grep -q "UNKNOWN TINTIN COMMAND 'connect'. SUGGESTION: 'session' OR 'run'" \
&& echo "$OUTPUT" | grep -q "UNKNOWN TINTIN COMMAND 'forall'. SUGGESTION: 'foreach'" \
&& echo "$OUTPUT" | grep -q "UNKNOWN TINTIN COMMAND 'trigger'. SUGGESTION: 'action' OR 'info'" \
&& echo "$OUTPUT" | grep -q "UNKNOWN TINTIN COMMAND 'nosuchcmd'." \
&& echo "$OUTPUT" | grep -q "LAST RETURN: LFP" \
&& echo "$OUTPUT" | grep -q "1;4H" \
&& echo "$OUTPUT" | grep -q "1;7H" \
&& echo "$OUTPUT" | grep -q "7;4H" \
&& echo "$OUTPUT" | grep -q "1;6H" \
&& echo "$OUTPUT" | grep -q "6;6H"; then
    echo "Parser regression test passed!"
else
    echo "Parser regression test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running vt102 regression test..."
run_headless_script 15 "tests/vt102_test.tin"

if echo "$OUTPUT" | grep -q "VT102 STRLEN: 13" \
&& echo "$OUTPUT" | grep -q "VT102 CSILEN: 5" \
&& echo "$OUTPUT" | grep -q "VT102 OSCLEN: 8" \
&& echo "$OUTPUT" | grep -q "VT102 STACKLEN: 3" \
&& echo "$OUTPUT" | grep -q "VT102 PRIVLEN: 1" \
&& echo "$OUTPUT" | grep -q $'\e\[1;31mRed\e\[0m plain \e\[32mGreen\e\[0m'; then
    echo "Vt102 regression test passed!"
else
    echo "Vt102 regression test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running trigger mask pre-filter test..."
run_headless_script 15 "tests/trigger_mask_test.tin"

if echo "$OUTPUT" | grep -q "MASK ACTION PLAIN OK" \
&& echo "$OUTPUT" | grep -q "MASK ACTION BRACE OK" \
&& echo "$OUTPUT" | grep -q "MASK ACTION RAW OK" \
&& echo "$OUTPUT" | grep -q "MASK ACTION CASELESS OK" \
&& echo "$OUTPUT" | grep -q "MASK ACTION CAPTURE OK" \
&& echo "$OUTPUT" | grep -q "MASK ACTION REJECT OK" \
&& echo "$OUTPUT" | grep -q "MASK ACTION MULTI OK" \
&& echo "$OUTPUT" | grep -q '38;5;124mMask highlighted' \
&& ! echo "$OUTPUT" | grep -q "Mask gagged" \
&& echo "$OUTPUT" | grep -q "MASK GAG DONE" \
&& echo "$OUTPUT" | grep -q "SUBBED word"; then
    echo "Trigger mask test passed!"
else
    echo "Trigger mask test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running ignore/flush test..."
run_headless_script 15 "tests/ignore_flush_test.tin"

if echo "$OUTPUT" | grep -q "IGN BASE OK" \
&& echo "$OUTPUT" | grep -q "IGN BARE OK" \
&& echo "$OUTPUT" | grep -q "IGN ACTION OK" \
&& echo "$OUTPUT" | grep -q "IGN LIST OK" \
&& echo "$OUTPUT" | grep -q "IGN OTHER OK" \
&& echo "$OUTPUT" | grep -q "IGN RESTORE OK" \
&& echo "$OUTPUT" | grep -q "IGN EVENT OK" \
&& echo "$OUTPUT" | grep -q "IGN EVENT RESTORE OK" \
&& echo "$OUTPUT" | grep -q "UNKNOWN LISTNAME {nosuchlist}" \
&& echo "$OUTPUT" | grep -q "FLUSH BATCHED OK" \
&& echo "$OUTPUT" | grep -q "FLUSH PULSE OK"; then
    echo "Ignore/flush test passed!"
else
    echo "Ignore/flush test failed. Output:"
    echo "$OUTPUT"
    exit 1
fi

echo "Running math and format regression test..."
run_headless_script 10 tests/math_format_test.tin
for expected in 'UNKNOWN ARGUMENT {%64}' FORMAT_SURVIVED 'DIV[0]' MATCH_OK 'TIME[90]'; do
    if [[ "$OUTPUT" != *"$expected"* ]]; then
        echo "Missing math/format result $expected"
        echo "$OUTPUT"
        exit 1
    fi
done
echo "Math and format regression test passed!"

echo "Running upstream validator and pack/unpack regression test..."
bash tests/validate.sh || exit 1
echo "Upstream validation passed!"

echo "Running nest/class regression test..."
run_headless_script 10 tests/nest_class_test.tin
CLEAN=$(printf '%s' "$OUTPUT" | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g')
for expected in 'SIZE ROOT: 3' 'SIZE NESTED: 2' 'SIZE LEAF: 0' 'SIZE REGEX: 3' 'SIZE RANGE: 2' \
    'INDEX B: 2' 'INDEX MISSING: 0' 'KEYS ROOT: {a}{b}{c}' 'KEYS NESTED: {x}{y}' 'KEYS REGEX: {a}{b}{c}' \
    'KEYS RANGE: {a}{b}' 'KEYS REVRANGE: {c}{b}' 'KEY LEAF: b' 'VALS REGEX: {1}{2}' 'VALS RANGE: {2}{1}' \
    'VAL NESTED: 8' 'EMPTY SIZE: 0 RANGE: 0' 'LIST: a%sb|c%%d|e|f%dg SIZE 4' 'SET NESTED: 50%' \
    'CAT: p%sq%d' 'CAT NESTED: r%%' 'EVT DEACTIVATED dc' 'EVT DESTROYED dc3' '#ALIAS {after_kill} {nop}'; do
    if [[ "$CLEAN" != *"$expected"* ]]; then
        echo "Missing nest/class result $expected"
        echo "$OUTPUT"
        exit 1
    fi
done
if [[ $(grep -c '^EVT DESTROYED dc$' <<<"$CLEAN") != 1 ]]; then
    echo "CLASS DESTROYED dc must fire exactly once (killed class resurrected?)"
    echo "$OUTPUT"
    exit 1
fi
echo "Nest/class regression test passed!"

echo "Running map cleanup and critical diagnostics test..."
bash tests/map_cleanup.sh || exit 1
echo "map cleanup and critical diagnostics test passed!"

echo "Running event registration and removal test..."
bash tests/event_chunk10_test.sh || exit 1

echo "Running #buffer clear range regression test..."
bash tests/buffer_clear_test.sh || exit 1
echo "#buffer clear range regression test passed!"

echo "Running #line log regression test..."
bash tests/line_log_test.sh || exit 1
echo "#line log regression test passed!"

echo "Running list/variable regression test..."
run_headless_script 10 tests/list_variable_test.tin
CLEAN=$(printf '%s' "$OUTPUT" | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g')
for expected in 'TAB SIMPLE: {a}{b}{c} {a}{b}{c} 3' 'TAB NEST: {1}{2} {{v}{a}}{{v}{b}}' \
    '#ERROR: #LIST {bad} TABULATE: LIST IS NOT INDEXED.' '#LIST {nv} TABULATE: VARIABLE IS NOT A TABLE.' \
    'ADD NOVALUE: {x}{y} 2' '#ERROR: #LIST {l} ADD: INVALID LIST. INDEX 1 IS SET TO {x}.' 'ADD REJECTED: {x}{y} 2' \
    'ADD NUMERIC: {a}{b} 2' 'VAR SINGLE: [a%sb] MULTI: [a%sbc%d] SP: [ x ]' 'VAR TABLE: 1 1' \
    '#OK: VARIABLE {distinct} HAS BEEN SET TO {{z}{1}{a}{2}}.' \
    '#OK: VARIABLE {many} HAS BEEN SET TO {{a}{2}{z}{1}}.' \
    '#VARIABLE {p[a]}' '#WARNING: VARIABLE {1x}: VARIABLES SHOULD NOT START WITH A NUMBER.'; do
    if [[ "$CLEAN" != *"$expected"* ]]; then
        echo "Missing list/variable result $expected"
        echo "$OUTPUT"
        exit 1
    fi
done
if [[ $(grep -Fc '#ERROR: #LIST {l} ADD: INVALID LIST.' <<<"$CLEAN") != 1 ]]; then
    echo "Only ADD with a value should reject a non-numeric index"
    exit 1
fi
if [[ "$CLEAN" == *"INVALID LIST OPTION"* || "$CLEAN" == *"VALIDATE {"* ]]; then
    echo "List/variable regression produced a stale diagnostic"
    echo "$OUTPUT"
    exit 1
fi
echo "List/variable regression test passed!"

echo "Running large variable round-trip test..."
# Cross the old 50,000 byte boundary and remove terminal wrapping.
printf -v large '%090000d' 0
output=$(timeout -k 2 15 "$TT_BIN" -H -e "#var {big} {$large};#showme {BEGIN\$big END};#end" </dev/null) || exit 1
clean=$(printf '%s' "$output" | sed $'s/\033\\[[0-9;]*m//g' | tr -d '\r\n')
if [[ $clean != *"BEGIN$large END"* ]]; then
    echo "Large variable did not round-trip intact"
    exit 1
fi

python3 tests/runtime_suites.py || exit 1

echo "All tests completed successfully."
exit 0
