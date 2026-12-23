#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
TT_BIN="${TT_BIN:-$PWD/zig-out/bin/tt++}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Two adjacent invalid exits during load, followed by two exits to rooms
# destroyed together. The last exit must survive both cleanup passes.
cat > "$work/rooms.map" <<'MAP'
C 100

R {1}{0}{}{}{ }{}{}{}{}{}{1.000}{}
E {98}{u}{u}{16}{0}{}{1.000}{}{0.00}
E {99}{d}{d}{32}{0}{}{1.000}{}{0.00}
E {2}{n}{n}{1}{0}{}{1.000}{}{0.00}
E {3}{e}{e}{2}{0}{}{1.000}{}{0.00}
E {4}{w}{w}{8}{0}{}{1.000}{}{0.00}
R {2}{0}{}{}{ }{}{doomed}{}{}{}{1.000}{}
R {3}{0}{}{}{ }{}{doomed}{}{}{}{1.000}{}
R {4}{0}{}{}{ }{}{}{}{}{}{1.000}{}
MAP
cat > "$work/rooms.tin" <<TIN
#map read $work/rooms.map
#map goto 1
#map roomflag path on
#map roomflag path get flag
#showme {FLAG \$flag}
#map write $work/before.map
#map destroy area doomed
#map write $work/after.map
#end
TIN
timeout -k 2 15 "$TT_BIN" -H "$work/rooms.tin" </dev/null > "$work/output"
grep -aq 'FLAG 64' "$work/output"
[[ $(grep -c '^E ' "$work/before.map") == 3 ]]
[[ $(grep -c '^R ' "$work/after.map") == 2 ]]
[[ $(grep -c '^E ' "$work/after.map") == 1 ]]
grep -q '^E {4}{w}' "$work/after.map"

# An exit following a rejected room must never attach to another room.
cat > "$work/bad.map" <<'MAP'
C 100

R {500} {0} {} {} { } {} {} {} {} {} {1.0} {}
E {1}{n}{n}{1}{0}{}{1.000}{}{0.00}
MAP
printf '#map read %s/bad.map\n#showme {MAP DONE}\n#end\n' "$work" > "$work/bad.tin"
timeout -k 2 15 "$TT_BIN" -H "$work/bad.tin" </dev/null > "$work/output" 2>&1
grep -aq 'MAP CREATE_ROOM 500: INVALID VNUM' "$work/output"
grep -aq 'MAP CREATE_EXIT 0: INVALID VNUM' "$work/output"
grep -aq 'MAP DONE' "$work/output"
