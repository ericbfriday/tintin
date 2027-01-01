# TinTin++ behavioral comparisons

The [design](../../docs/testing/behavioral-parity.md) defines the acceptance criteria. See the [execution report](../../docs/testing/behavioral-parity-results.md) for measured results, failing cases and gaps. A green PR gate covers a subset.

## Compare script interpretation

The [script report](../../docs/testing/script-parity-results.md) covers argument parsing, substitution, control flow, list state, file handling and diagnostics. Every fixed script regression runs in the PR gate. To run only the headless script comparisons, use Python 3.10+, Zig 0.16.x and the native build dependencies below. This selection needs no PTY decoder, network namespace or live MUD.

From the repository root run

```bash
set -e
pin=f640973a11e6012dfcb5d27d25cc876618ea7c00
git cat-file -e "$pin^{commit}" || git fetch --no-tags --depth=1 https://github.com/scandum/tintin.git "$pin"
mkdir -p zig-out
out=$(mktemp -d "$PWD/zig-out/script-parity.XXXXXXXX")
echo "$out"
test -f src/config.h || (cd src && ./configure)
zig build -j4 -Doptimize=Debug --prefix "$out/Debug"
python3 tests/parity/build_reference.py -j4 --output "$out/c"
ref="$out/c/tt++"
zig="$out/Debug/bin/tt++"
status=0
compare_scripts() {
    local name=$1 left=$2 right=$3
    shift 3
    python3 tests/parity/run.py --suite scripts --strict --repeat 2 \
        --reference "$left" --candidate "$right" --artifacts "$out/$name" "$@" || status=1
}
compare_scripts c-self "$ref" "$ref" --require-pin
compare_scripts Debug-self "$zig" "$zig" --zig-optimization Debug
compare_scripts Debug-diff "$ref" "$zig" --require-pin --zig-optimization Debug --minimize
echo "Combined failure status $status"
test "$status" -eq 0
```

The default selection runs 89 scripts. It includes 81 fixed programs plus four seeds each for two models, with ten operations per seed. Nightly runs use 24 seeds per model and 24 operations per seed, for 129 scripts and 1,152 modeled checkpoints.

- Six list programs check nested copy isolation, repeated and trailing delimiters, filtering, numeric truth, reversal and seeded shuffling. Seven path programs check mapping state, cursor boundaries, saving and loading reverse commands and delays, compression, walking, undo, display and empty paths.
- `script-flow-seed-23` illustrates loops with different directions, bounds, break/continue and direct, alias or function updates. Python computes the cumulative weighted sum and visit count after every loop.
- `script-calls-seed-23` illustrates signed writes to a three-element list via an alias, a forwarding alias or a function. The generator pairs argument spellings with their expected values, including omitted, empty, nested, escaped and variable arguments. Python tracks all three values after every write. Both models save operations for replay and shrinking.

To run the expanded script matrix after the commands above, use the same shell and output root. Each comparison writes to a fresh subdirectory. Append `--case script-replace-captures` or another ID to focus an individual comparison.

```bash
python3 tests/parity/build_reference.py -j4 --sanitize --output "$out/asan"
asan="$out/asan/tt++"
compare_scripts nightly-c-self "$ref" "$ref" --require-pin --nightly
compare_scripts nightly-asan-self "$asan" "$asan" --require-pin --nightly
for opt in Debug ReleaseSafe ReleaseFast; do
    zig build -j4 -Doptimize="$opt" --prefix "$out/$opt"
    candidate="$out/$opt/bin/tt++"
    compare_scripts "nightly-$opt-self" "$candidate" "$candidate" --nightly --zig-optimization "$opt"
    compare_scripts "nightly-$opt-diff" "$ref" "$candidate" --nightly --require-pin --zig-optimization "$opt"
    compare_scripts "nightly-asan-$opt" "$asan" "$candidate" --nightly --require-pin --zig-optimization "$opt"
done
test "$status" -eq 0
```

Each program declares its exact stdout, including diagnostics, control bytes, line order, repetitions and completion, plus empty stderr, exit 0 and the names and contents of all regular files. The runner also compares the full file tree and modes across attempts and clients. No script output is normalized. Identical wrong output fails even on a self-comparison.

## Reproduce locally

Use the native dependencies in [AGENTS.md](../../AGENTS.md), Zig 0.16.x, Git, a C compiler, Make, tar, pkg-config, getconf, GNU timeout and OpenSSL. Use Python 3.14 with compression.zstd for the complete corpus. Python 3.10–3.13 can run the other cases. Install pyte 0.8.2 for PTY decoding. The chat and port suites and the Linux interactive migration checks require iproute2, util-linux and working unprivileged user and network namespaces. The daemon suite requires private Linux user, PID and mount namespaces. The calendar suite uses Linux dynamic linking and a C compiler. The interactive checks also use pidfds. The parity commands below use Zig 0.16 optimization names. The migration runner accepts both 0.16.x and 0.17.x.

From the repository root, with a fresh output directory and the correct Zig on PATH, run

```bash
set -e
unset TT_BIN
pin=f640973a11e6012dfcb5d27d25cc876618ea7c00
git cat-file -e "$pin^{commit}" || git fetch --no-tags --depth=1 https://github.com/scandum/tintin.git "$pin"
mkdir -p zig-out
out=$(mktemp -d "$PWD/zig-out/parity-run.XXXXXXXX")
python3.14 -m venv "$out/venv"
source "$out/venv/bin/activate"
python3 -m pip install pyte==0.8.2
python3 -m unittest discover -s tests/parity -v
tests/validate_migration.sh -j4
python3 tests/parity/build_reference.py -j4 --output "$out/c"
python3 tests/parity/inventory.py --output "$out/inventory.json"
ref="$out/c/tt++"
zig="$PWD/zig-out/bin/tt++"
python3 tests/parity/run.py --reference "$ref" --candidate "$zig" --require-pin \
  --gate --repeat 2 --strict --zig-optimization Debug --artifacts "$out/gate"
```

Use a directory under ignored `zig-out/` or outside the checkout for large local runs. If the upstream Git object is in a separate repository, supply `--source-repo /path/to/repo` to both the reference builder and inventory. The builder exports the pinned Git tree into a new directory, runs its own configure and Make, and saves the source archive, logs, executable and provenance. Use `--sanitize` with another output directory for an independent ASan/UBSan build. Leak detection is disabled. Sanitizer failures disqualify C as an oracle for those cases.

Run each full comparison even when another returns nonzero. With the shell variables above, for example

```bash
status=0
python3 tests/parity/run.py --strict --nightly --reference "$ref" --candidate "$ref" \
  --require-pin --artifacts "$out/c-self" || status=1
python3 tests/parity/run.py --strict --nightly --reference "$zig" --candidate "$zig" \
  --zig-optimization Debug --artifacts "$out/zig-self" || status=1
python3 tests/parity/run.py --strict --nightly --reference "$ref" --candidate "$zig" \
  --require-pin --zig-optimization Debug --minimize --artifacts "$out/differential" || status=1
echo "Combined failure status $status"
```

The runner fails on mismatches, crashes, timeouts, instability and missing capabilities. `--allow-skips` is for local diagnostics and still fails an entirely skipped selection. No divergence is approved. An eventual review rule must identify the exact fixture, pin, rationale, owner, affected observations, per-side normalized digests and independent assertion results. Crashes, unstable results, timeouts and candidate assertion failures cannot be approved. `--strict` disables the review mechanism. Self-comparisons always enforce independent assertions, even on byte-identical runs.

## Compare command state and file handling

Run all 119 command cases against the pinned client after the local setup.

```bash
python3 tests/parity/run.py --suite commands --strict --repeat 2 --require-pin \
  --reference "$ref" --candidate "$zig" --artifacts "$out/commands"
```

- 31 configuration cases check canonical values, CONFIG events, rejection of invalid writes and subsequent reads. The range case checks numeric boundaries.
- 13 scan cases exercise all eight scan modes. The CSV and text cases preserve malformed input and expected output as hex. They check byte-order marks, embedded NULs, lone carriage returns, incomplete UTF-8, surrogate encodings, unmatched quotes, short rows and a valid row after malformed data. The forwarding case checks exact CRLF bytes over loopback and session event ordering.
- 10 cursor and editor cases check input after individual edits, including movement across wide characters, word deletion, cut and paste, history, multiline navigation and saved files. The editor load case expects the table keys in stored order, as in the pinned client.
- 15 class, history, log, line and event cases check state transitions, saved data, command captures, raw MSDP bytes and callback order. The BENCHMARK check covers the missing argument diagnostic. It makes no timing assertion.
- 11 removal cases create a named entry, remove it and check the diagnostic on a second removal.
- Six list cases exercise `#debug`, `#message`, `#info`, `#ignore`, `#kill`
  and `#killall`. They check saved list contents and distinguish an unknown
  list from a missing entry. The error callback must exclude ordinary messages.
- Thirteen file and shell cases check `#script` execution and capture,
  `#system` redirection, diagnostics and `#textin` forwarding. The shell
  commands use fixed filenames inside each temporary directory. The tests
  compare literal command text, blank lines, byte-order marks, invalid UTF-8,
  NULs and unterminated final rows. Each forwarded row has an exact byte
  count and a corresponding `SENT OUTPUT` event. The `textin-all-bytes`
  fixture sends every byte value with a two-digit hex label. It verifies
  the truncated NUL row and both halves of the LF row independently.
- Three session cases check missing sessions, broadcast order, snooping
  and removing one of two sessions. The driver checks each connection's
  full transcript and the script with its assigned loopback endpoint.
  The two sessions share a log through `#gts` to record callback order.
- Eleven cases check filtered command listings, screen reader padding,
  banner addresses, dictionary colours, daemon errors, diagnostic reformatting
  and the three `WRITE ERROR` paths. A rejected map overwrite must leave
  the original bytes intact.
- Four `#run` cases launch a local `cat` process on a PTY. They check raw
  and stripped lines, ANSI colours, malformed UTF-8, a final line without
  a newline, and destruction of an empty session.
- Two connection failures use a reserved loopback port with no listener.
  Both `#session` and `#ssl` must report the assigned port in the timeout
  callback before session destruction. Refusal happens before TLS negotiation.
  The migration loopback tests cover successful TLS connections.

Each case declares the pinned inventory entries that it exercises in `covers`.
The inventory rejects unknown keys and requires a gate case for every
command, daemon operation, Telnet option and client Telnet handler. A link
indicates partial coverage of the named behavior. To isolate a failure, add `--case scan-csv-invalid`,
`--case line-msdp` or another case ID. All command cases run in the gate
and nightly selections.

## Compare calendar and daemon events

After the local setup, run either suite on Linux or select a single case
such as `calendar-fall` or `daemon-takeover` with `--case`.

```bash
for suite in calendar daemon; do
  python3 tests/parity/run.py --suite "$suite" --strict --repeat 2 --require-pin \
    --reference "$ref" --candidate "$zig" --artifacts "$out/$suite"
done
```

The eleven calendar cases advance three seconds of input one tick at a
time. The runner builds [clock.c](clock.c) in a temporary directory and
preloads it only in the test client. Its `time()` reads a fixture file's
modification time. The client acknowledges each change before the runner
advances again. Pulse timers and driver deadlines use real time. Expected
callback names, order and seven arguments come from explicit local times
and UTC offsets. The cases cover leap days, 2100, Sunday, New Year, the
signed 32-bit epoch boundary and both US daylight-saving transitions.

The five daemon cases use [a Unix socket peer](daemon_peer.py) in a fresh
working directory with a private HOME and Linux PID namespace. The peer
runs as PID 1 and reaps the detached child. The driver checks namespace
availability before launching either client. It never falls back to host
PIDs. Cases check list and kill filters, exact input bytes and line endings,
the attach timeout callback, detach and reconnect, and a second viewer
taking over an active connection. Both lifecycle cases check saved UTF-8
text, history and callback order. The peer saves each viewer's entire
display stream through EOF and checks its exact bytes, client exit status
and socket removal. The launcher reserves descriptor 3 because C uses a
descriptor as a PID during takeover and the daemon has PID 3 in this
namespace. The viewer test must accept and half-close its socket within
the C client's 100 ms attach deadline. A heavily delayed peer can miss
that deadline. The runner reports the failure without retrying.

## Compare chat behavior

On Linux, use the [local setup](#reproduce-locally) and run

```bash
python3 tests/parity/run.py --suite chat --strict --repeat 2 --require-pin \
    --reference "$ref" --candidate "$zig" --artifacts "$out/chat"
```

The suite includes the paired transfer and cancellation tests plus 45
[scripted peer cases](chat_cases.py). All 47 run in the gate, nightly
comparisons and maintained client push checks. Each attempt gets a private
network namespace. The scripted peer uses the port driver's loopback
socket and waits for the chat handshake before sending commands.

- Eight handshake cases check the 20-byte name limit, ANSI stripping,
  reserved names, renaming and duplicate version announcements.
- Sixteen text cases cover message channels, replies, pastes, whitespace,
  terminal controls and a raw send with a multibyte character crossing
  the old formatting limit. Six malformed UTF-8 cases check the original
  bytes and a following valid message.
- Thirteen command cases check chat settings, visibility, forwarding,
  ignore, discovery, ping and disconnect. The ping timestamp must fall
  within the process lifetime in microseconds. The comparison replaces
  it only in a complete, correctly framed response.
- Eight file cases cover rejected offers, cancellation and binary transfers
  of 499 and 501 bytes. The peer waits for each block request. In
  `chat-receive-499-split` it waits for the fragmentation diagnostic before
  sending the rest of the block. A final control frame checks that the
  parser resumes after the padding.

The runner checks both directions byte for byte, the order of messages,
shutdown and all regular files. A transfer completion line must contain a
numeric rate. Only the rate varies in that line. Raw output and wire bytes
remain available for replay. See the [maintained regressions](#maintained-client-recovery-regressions)
for cases where upstream cannot supply a stable or correct result.

## Compare the port server

On Linux, run the 47 port cases after the local setup. They are part of
the PR gate, the nightly corpus and the maintained client push checks.

```bash
python3 tests/parity/run.py --suite port --strict --repeat 2 --require-pin \
  --reference "$ref" --candidate "$zig" --artifacts "$out/port"
```

Each attempt starts TinTin++ in a fresh user and network namespace with
only loopback enabled. The launcher passes a socket from that namespace
to the driver. After a readiness marker, the driver connects to the
isolated listener on port 4050. Port 4051 is unused for the refused-call
case. The driver records both directions and checks the scheduled input,
complete server reply, event order, disconnect and shutdown.

- 21 peer cases cover port commands, lifecycle events, line endings,
  ANSI stripping and byte preservation. The malformed UTF-8 cases require
  the original bytes, a following wide character and the next line.
  Four cases wait for a receipt acknowledgment before sending each next
  fragment of a character, negotiation or subnegotiation.
- 13 Telnet cases check terminal type, environment, window dimensions,
  charset, control commands, compression and server status. The MSSP
  start second must fall within the recorded process lifetime. Only that
  value is normalized. The raw reply remains available in the artifacts.
- 13 MSDP and GMCP cases check capability lists, requested values,
  subscriptions, resets, duplicate or unknown fields and array encoding.
  The driver waits for each full subscription reply before sending the
  next command. Configurable variable names are checked through discovery.
  Their side effects need separate tests.

## Compare mapper and display behavior

After the local setup, run either suite with the pinned C reference. The
display suite needs pyte 0.8.2 and a PTY. The mapper suite runs headless.

```bash
for suite in mapper display; do
    python3 tests/parity/run.py --suite "$suite" --strict --repeat 2 --require-pin \
        --reference "$ref" --candidate "$zig" --artifacts "$out/$suite"
done
```

The 21 mapper cases exercise small room graphs. They check room and exit
events in order, one-way and paired edits, saved metadata, coordinates,
undo, landmarks, terrain, color resets and synchronization. In
`mapper-weighted-diamond`, changing the cost of the east exit must switch
both the route and its reverse. The run and travel cases capture the
actual commands and line endings. The separate `mapper-save-reload` file
case checks that the world was destroyed before reading the saved rooms.

The 66 display cases check control bytes, drawing, split regions,
scrollback navigation, search and raw and plain file output. Twenty-one run in
a PTY. They deliver terminal reports, mouse gestures and UTF-8 keystrokes
after a readiness marker and compare the callback logs byte for byte.
`terminal-combining-keys` checks that a combining mark consumes two UTF-8
bytes and zero columns, then an emoji consumes four bytes and two columns.
The runner also checks the input bytes, completed steps and restored
terminal settings for every PTY case.

The `terminal-cursor-position` case sends two cursor position reports.
The pinned parser passes the row and a zero column to `CATCH VT100 CPR`
because it commits parameters only at semicolons. The fixture records
this behavior for comparison with the port.

The [VT map cases](map_mouse_cases.py) wait for `MAP UPDATED VTMAP` before
taking a screen snapshot or sending mouse input. They check ASCII, Unicode,
block, mudfont and plain rendering, all 18 parts of an ASCII room tile,
empty cells, modifier keys, scrolling and repeated clicks. The held-click
case starts a timer in the press callback before sending the release.
The recenter case waits for a second map update and checks that the same
screen location now reports a different room.

The [drawing cases](display_cases.py) check the control sequences for
corners, sides, buffer contents and digital rain. A fixed random seed
makes the rain frames reproducible. Tests compare the emitted glyphs and
the stored values for each column, including previews, fading, reuse,
the 400-symbol limit and screen reader mode. The colored rain case
compares raw ANSI bytes. C leaves function argument evaluation order
unspecified. Linux follows the GCC reference's right-to-left channel
order. A Linux reference built with Clang may select different colors.

Both suites run in the PR gate and nightly comparisons. The Zig 0.17
compatibility job also compares Debug and ReleaseFast display output,
decimal formatting, metric suffixes, connection retry and packet timing.
The inventory links each mapper, screen, draw and buffer operation to at least one case.
These links represent partial coverage of the operation and its arguments.

## Compare terminal editing

After setup, install `pyte==0.8.2` in the active Python environment and run

```bash
python3 tests/parity/run.py --suite terminal --strict --repeat 2 --require-pin \
    --reference "$ref" --candidate "$zig" --artifacts "$out/terminal"
```

The 47 terminal cases include the original history and resize scenario
and [46 additional cases](terminal_cases.py). All run in the gate. They
exercise every cursor operation that previously lacked a case.

- Tab and Shift-Tab select, cycle and exhaust matches across the tab list,
  scrollback and input history. The tests include unrelated words, punctuation,
  reversed searches and a missing prefix.
- Keyboard cases compare the submitted line before command parsing. They
  check the exact bytes for UTF-8, Big5, CP949 and GBK-1, including insert,
  overwrite, deletion, combining marks and wide characters. In
  `terminal-wide-position` the cursor starts at column 5 after typing
  `a猫😀` and moves to column 3 before inserting `!` (zero-based columns).
- History search, overlapping macros, Ctrl-V, echo, page navigation and
  three forms of Enter have independent expectations. The multiline editor
  must report its name, line count, byte count and complete text.
- The driver waits for the child process to stop on SIGSTOP after Ctrl-Z.
  It compares terminal settings with the initial state before sending
  SIGCONT, then finishes the interrupted command. Other cases check child
  lock, both SIGUSR callbacks, portrait and landscape resizes, and the
  order of buffer, display and scrollbar updates.

## Compare help and Telnet

After the local setup, run either suite by name or select a case such as
`--case telnet-charset` or `--case help-escape-codes`.

```bash
for suite in help telnet; do
    python3 tests/parity/run.py --suite "$suite" --strict --repeat 2 --require-pin \
      --reference "$ref" --candidate "$zig" --artifacts "$out/$suite"
done
```

- Each of the 104 help topics runs in isolation. The runner requires the expected command heading or a distinctive body fragment followed by the footer. It compares all output bytes, including colors and line breaks. It does not execute the examples.
- Sixteen Telnet cases check both WILL and DO for 248 options. Each sends the offer twice, resets it with WONT or DONT, then repeats the offer. Expected replies account for duplicate suppression, silent MSSP and the special compression handlers with MCCP disabled. For the remaining eight options the C client would shift a signed integer into bit 31. The [maintained suite](#maintained-client-recovery-regressions) exercises the full handshake for those options.
- Ten additional Telnet cases exercise inline controls, GA and EOR events, the legacy MCCP1 marker, terminal type and speed, rejected and accepted charset requests, and MSDP, MSSP, ZMP and GMCP events. Every case checks the exact client stream and requires an action to acknowledge text after the final command before EOF.

The [protocol fixtures](protocol_cases.py) add 35 cases.

- Four intercept repeated WILL and DO offers for options 31, 63, 95, 127, 159, 191, 223 and 255. They check the exact event order, including the special DO NAWS handler, and require silence on the wire. Interception happens before the unsafe C bitmap operation.
- Four mix WILL and DO for supported and refused options, reset in the opposite direction and check the next reply.
- Nineteen check CHARSET requests across all 18 configurations, plus ACCEPTED and REJECTED events. They verify aliases, original spelling, first match, empty fields, separators and recovery after rejection.
- Four request terminal type repeatedly, through the MTTS capability report and a DONT/DO cycle. Four more split TTYPE, TSPEED, CHARSET and UTF-8 GMCP frames at every internal byte boundary. The peer waits for an acknowledgment between writes at each of the 38 cuts. Exact logs and replies check the event and surrounding lines.

The 92 Telnet cases include 31 [output scenarios](output_cases.py).
They compare callback order, raw and stripped text, prompt byte lengths,
actions, substitutions and cancellation at four stages. The tests also
cover device queries, cursor moves, window titles and the exact reply
to a device status request. The pinned client prints flag diagnostics
for some VT100 catch handlers. Those remain in the compared streams.

For example, `--case output-patch-emoji` sends one byte of a four-byte
character at a time. Before sending each subsequent fragment, the driver
waits for the client to acknowledge `PACKET PATCH`. This makes the split
observable even if the network stack coalesces writes. The log checks
the incomplete bytes at each step and the complete line after reassembly.
Other fixtures cover patch expiry, a leading newline that completes a
pending line and Telnet GA bypassing the delay.

## Compare text encodings

After the local setup above, use the pinned reference and a fresh output directory.

```bash
python3 tests/parity/run.py --suite encoding --strict --repeat 2 --require-pin \
  --reference "$ref" --candidate "$zig" --artifacts "$out/encoding"
```

The gate runs 36 encoding cases. Add `--nightly` for 67. The inventory links all
18 names in the pinned `charset_table`, including aliases, to direct observations.

- Six `encoding-sweep-*` cases cover bytes 0x80 through 0xff in each single-byte conversion mode. TinTin++ maps CP1251 byte 0x98 to U+FFFE and CP437 byte 0xff to U+00FF. The tests check exact UTF-8 logs, echoes through 0xfe, and the bytes and diagnostics for unmappable characters. They receive 0xff as a separate doubled IAC without echoing a bare Telnet command.
- Four `encoding-pairs-*` cases check 86 fixed pairs across Big5, GBK, CP949 and EUC-KR, including a Big5 compatibility ideograph. Each checks both directions against independently derived text and bytes.
- `encoding-hash` reads binary script arguments and checks `#format %H` for ASCII, UTF-8, individual high bytes and 64-bit wraparound. The model uses `getconf CHAR_MIN` to determine native C char signedness.
- Seven `encoding-read-*` fixtures read scripts as raw bytes and check token boundaries and exact log bytes. The ASCII case expects one token per byte. GB18030 includes a four-byte character.
- Eleven `encoding-wire-*` fixtures use Python codecs to construct server bytes and expected client replies. Each checks the trigger capture, UTF-8 log, full client stream including CRLF, and a second ASCII exchange. The two CP437 modes convert incoming text only. Nightly repeats each exchange with one byte per write. TCP may coalesce those writes.
- Two formatting scripts check Unicode escapes, padding, truncation and display widths. The PTY case edits next to a wide emoji and checks the cursor movement and decoded character cells, including the second column of each wide glyph.
- Four seeded scripts check 40 intermediate states in the gate. Nightly runs 24 seeds with 16 steps each. The model tracks the accumulated string, token count, column width and last character in decimal and hexadecimal. Run `--case encoding-seed-23 --minimize` to reduce a mismatch.

Fixture file contents and expected byte streams accept UTF-8 strings or a JSON
object such as `{"hex": "81ff"}`. The latter preserves arbitrary bytes through
recording and replay. Repeated readiness checks consume separate occurrences
in stream order. Screen snapshots end at the last matched terminal checkpoint.

The [maintained-client suite](#maintained-client-recovery-regressions) separately
checks corrected encoding behavior where the C client is an unreliable oracle.
Push CI runs the default encoding, scripts, commands, calendar, daemon, mapper, display, port,
chat, terminal, help and telnet suites against the maintained binary on each supported Zig
version. PR and nightly jobs compare those cases against C.

## Selection and evidence

- The default runs the fixed corpus including audit cases. The Linux PR gate includes PTY editing and resize, chat sessions and file transfers, and port server sessions. `--gate` excludes the seven upstream failures listed in the run manifest and summary. PR CI runs their Zig regression properties separately. Scheduled and manual workflows run the full strict corpus, which currently fails release qualification.
- Select `--suite encoding`, `scripts`, `commands`, `calendar`, `daemon`, `mapper`, `display`, `help`, `telnet`, `core`, `files`, `network`, `port`, `terminal`, `chat` or `generated`. Repeat `--case ID` for individual cases. `--nightly` increases seed count and sequence length and adds network write partitions. `--repeat N` means N interleaved executions **per side**, default 2, maximum 5.
- `run.json` identifies binaries, dependencies, host, checkout inputs and harness hashes. C provenance is checked against its binary hash and `--require-pin` requires the pinned source identity. The Zig optimization label is supplied by the caller. The checkout hashes describe local sources at run time and cannot authenticate an arbitrary external executable.
- Each case contains the materialized `fixture.json`, a shell-quoted `replay.txt`, `result.json` with assertions, raw and normalized first differences and self-differences, and separate per-side attempts. Inspect `execution.json` for the actual environment, steps, paths, port and elapsed time. Each attempt keeps raw and normalized streams, file contents and modes, process status, protocol and screen observations. PTYs merge stdout and stderr. Chat records each client's separate logs and statuses plus the received file. Its combined output is in receiver then sender order, independent of scheduling.
- Replay a trusted local artifact with `bash "$out/differential/CASE/replay.txt"` once. Output goes to a new nested directory. For another destination or a downloaded artifact, pass `--replay /path/to/fixture.json` with local binary paths and a fresh `--artifacts`. Replays use the saved script, model and schedule. The original binary hashes are in the parent manifest. Use the same revisions. Inputs are executable TinTin programs. Never run untrusted fixtures or replay commands.
- Generated failures can be reduced with `--minimize`. A bounded search deletes operations and simplifies arithmetic trees while preserving the mismatching observations and failing sides. The runner saves a separate reduced fixture, replay and result under `minimized/`. Check its result before promoting it. Reduction does not guarantee global minimality.

## Boundaries and interpretation

Each attempt gets a fresh HOME and working tree, C locale, UTC, xterm and 24 × 80 initial dimensions. Startup uses `-G -T` to suppress the random advertisement and title. Bytes, order, diagnostics, CR and ANSI are significant. Normalization covers assigned ports in specific connection messages, an unchanged materialized input script, numeric chat transfer rates, validated chat ping timestamps and the validated MSSP start second. Compressed input is a fixed fixture. The decoder also retains negotiation, decoded content, end state and trailing bytes. TCP writes can coalesce. A write partition is not a claim about exact parser reads.

The runner uses a process group, six-second default deadline with a 15-second ceiling, eight CPU seconds, 4 MiB combined streams, 4 MiB file snapshot, 128 entries, 4 MiB decoded payload and 4,096 Telnet transitions. Linux ordinary builds have a 1 GiB address-space limit. ASan reserves a large virtual region and Darwin has no equivalent enforced cap here. The chat and port drivers use a network namespace because the clients bind wildcard addresses. On macOS and on Linux hosts without working unprivileged namespaces, the runner reports chat and port cases as unsupported and strict runs fail. Other network cases use local loopback listeners. Temporary directories and limits are not a sandbox for arbitrary programs.

Use `TT_BIN=/absolute/path/to/tt++` to run the existing shell and Python regressions separately. Those tests assert Zig-specific fixes, so C can fail. The aggregate migration validation should run with TT_BIN unset to validate its own build.

## Maintained-client recovery regressions

Run `python3 tests/parity/maintained_regressions.py --binary zig-out/bin/tt++ --artifacts zig-out/maintained-regressions`
with Python 3.14 and a freshly built maintained client. The artifact directory
must be new. This suite includes the seven documented regressions, deferred
and verbatim log recovery, class close and fallback, mapper room membership
and rejected-room state, and MCCP2/MCCP4 complete frames of 16383, 16384 and
16385 bytes with inline, empty and separately delivered plain tails.
Ten encoding cases check corrected Unicode formatting and reversal,
overlong, surrogate, out-of-range and interrupted UTF-8 input, invalid legacy
pairs, and Big5 and GBK conversion boundaries. These cases use independent
byte expectations and leave strict C comparisons unchanged.
Two more cases exercise WILL and DO for options 31, 63, 95, 127, 159, 191,
223 and 255. These include exact NAWS reports for an 80 × 24 terminal.
Seven escaped subnegotiation cases check GMCP, MSSP, MSDP, NEW-ENVIRON,
CHARSET, ZMP and an unknown option at 111 two-read partitions. The event
must preserve literal 0xff and 0xf0 bytes, including a final escaped
0xff immediately before the terminator. A wire sequence of `ff ff f0`
means two data bytes. A peer that sends a bare 0xff immediately before
`ff f0` leaves the frame open until a real terminator or the buffer limit.
The C client ends the frame early and can display the rest as text.

The PTY case `terminal-invalid-cell-size` requires pyte. A report with
zero height or width must preserve the last valid pair. A later valid
report must update the conversion from pixels to rows and columns.

Five digital rain regressions read binary scripts containing a stray
continuation byte, overlong sequence, surrogate, out-of-range scalar or
interrupted prefix followed by a valid glyph. Each checks the original
bytes in both the rendered output and the saved variable after each frame.

Eighteen more PTY regressions exercise the keyboard decoder. Malformed UTF-8
must preserve each original byte and its character event, then accept a
valid character. Backspace, Left, Home, Ctrl-U and Enter must still work
after incomplete input. Four edit cases wait for the redrawn bytes before
sending Enter, including a UTF-8 surrogate sequence. The tests also reject
cursor redraw diagnostics. One case interrupts 16 prefixes at the UTF-8 range
boundaries on the same line. A macro reset in a character callback must discard
the pending bytes without emitting NUL events. Legacy cases include
interrupted Big5, CP949 and GBK-1 and editing a four-byte GB18030 character
as a single unit. The C reference can stall on incomplete input or split
the GB18030 character, so these cases use explicit byte expectations.

Thirteen chat regressions require Linux network namespaces. They check
overlong handshake refusal, negative and unrepresentable file sizes,
declining an offer and refusing a competing offer, cancellation during a partial
block, receiving exact multiples of 500 bytes, a block split across five
reads and sending 499, 500, 501 and 1,000 bytes with zero padding where
needed. The checks compare file contents and the full block stream.

A separate Linux daemon takeover leaves descriptor 3 free so the socket
descriptor can coincide with the daemon PID. Both viewer transcripts must
remain identical to the ordinary takeover, with no SIGTSTP notification.

Eleven port regressions require the same Linux isolation as the port suite.
They check the SCOUT rank and its displayed name, a scalar GMCP reply,
listing subscriptions after RESET, a short window-size frame followed by
a valid one, and an escaped IAC adjacent to a byte equal to SE. Six cases
stop at that false terminator in TTYPE, NEW-ENVIRON, CHARSET, MSDP, GMCP
and unknown frames. A payload marker must stay out of the message stream
and the following line must arrive intact. These checks use independent
expectations because the pinned client mishandles
those inputs.

The driver uses disposable files, limits each process to at most 15 seconds,
and binds test-owned loopback listeners. Separate-tail schedules wait for a
decoded-line acknowledgment before sending the tail. It accepts one maintained
or corrected binary and performs two repetitions per side with independent
assertions. It does not select the pinned upstream executable. See
[the remediation report](../../docs/testing/upstream-remediation-plan.md).
