#!/usr/bin/env bash
# Exercise regeneration against the same C archive as the parity runner.
set -euo pipefail
cd "$(dirname "$0")/.."
upstream=${1:?supply the pinned upstream src directory}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
tools/gen.sh "$upstream" --check
tools/gen.sh "$upstream" --out "$work/out"
tools/gen.sh "$upstream" --out "$work/out" --check
for file in "$work"/out/*; do
    cmp "$file" "src/${file##*/}"
done

printf 'drift\n' >"$work/out/version.zig"
rm "$work/out/tintin.h"
if tools/gen.sh "$upstream" --out "$work/out" --check 2>"$work/errors"; then
    echo "Check missed stale or missing files" >&2
    exit 1
fi
grep -Fq 'version.zig' "$work/errors"
grep -Fq 'tintin.h' "$work/errors"
test "$(cat "$work/out/version.zig")" = drift
test ! -e "$work/out/tintin.h"

# A change confined to a C body must also prompt a port review.
cp -R "$upstream" "$work/upstream"
printf '\n/* new release */\n' >>"$work/upstream/main.c"
if tools/gen.sh "$work/upstream" --check 2>"$work/errors"; then
    echo "Check missed upstream drift" >&2
    exit 1
fi
grep -Fq 'port_manifest.zig' "$work/errors"
echo "Generator checks passed"
