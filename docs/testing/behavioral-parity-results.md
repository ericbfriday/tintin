# Behavioral parity execution report

**2026-12-31 · Linux x86_64 · All 736 PR gate cases passed locally on Zig 0.16.0 and 0.17.1.** The full nightly comparison still fails on the [seven known upstream cases](#triage).

See the [design](behavioral-parity.md), [runner instructions](../../tests/parity/README.md) and [CI workflow](../../.github/workflows/behavioral-parity.yml).

## Telnet framing, encoding and terminal recovery

The gate grew by 46 cases. The [35 new Telnet cases](../../tests/parity/protocol_cases.py)
check event interception, negotiation in both directions, charset aliases,
MTTS flags and 38 forced read boundaries. The [11 new encoding cases](../../tests/parity/README.md#compare-text-encodings)
check all high bytes in six single-byte modes, 86 double-byte pairs and
`#format %H` on binary input. The hash now uses the target's plain C char
signedness. Unmappable characters produce the expected diagnostic and
replacement bytes.

Adversarial review exposed three gaps in the observations.

- An escaped IAC followed by a literal 0xf0 could expose the rest of a
  subnegotiation as text. Both the client and `#port` now locate the
  first unescaped terminator before decoding. Seven client cases verify
  event arguments and surrounding lines across 111 cuts. Six server cases
  failed before the fix when a payload marker leaked into a message.
  An unescaped 0xff just before IAC SE is ambiguous on the wire. Zig
  treats `ff ff f0` as data and waits for the next terminator. C ends
  the frame early, so these cases use independent expectations.
- A submitted line could be correct while the editor failed to redraw.
  Four PTY checks now require the edited bytes before Enter. Invalid
  UTF-8 bytes remain individually editable.
- The daemon driver now checks every byte delivered to both viewers.
  The C comparison reserves descriptor 3 to avoid a spurious SIGTSTP
  when C signals a descriptor as a PID. A separate Zig test leaves it
  available and requires the same transcripts.

The inventory requires a gate case for each of the 256 Telnet options
and 25 client handlers. For the eight options that would trigger an
undefined C bitmap shift, the gate checks intercepted offers. The full
reply and reset checks run on Zig. This brings partial coverage to
1,033 of 1,038 entries. Three event names differ from the emitted
names, and fatal signal recovery and the ABI manifest remain open.

The following runs used Linux x86_64 and the pinned C client at `f640973`.

| Strict comparison, two runs per side | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 Debug | 736 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 736 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 ReleaseFast | 736 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 883 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 Debug | 876 | 5 | 2 |
| Encoding, Telnet, port, terminal and daemon, ASan/UBSan C vs Zig 0.17.1 Debug | 227 | 0 | 0 |

Both Zig attempts passed the independent assertions on all 883 nightly
cases. The differences were the [seven known C failures](#triage).
All 104 maintained regressions passed on each of the three builds.
The 69 saved fixture replays, 72 harness tests, 31 Zig unit tests on
each compiler and Linux migration checks passed. This run did not
verify macOS.

## Calendar, daemon and command coverage

The gate grew by 33 cases. All 99 command names and five daemon operations
now have at least one gate case. Inventory generation checks this against
the pinned tables. Partial coverage increased from 998 to 1,024 of 1,038
entries. A link to a test does not establish equivalence for every argument
or failure path.

- The [calendar suite](../../tests/parity/README.md#compare-calendar-and-daemon-events)
  adds 11 cases. Each checks which callbacks fire, their order and their
  arguments. At the autumn clock change, local time moves from 01:59:59
  to 01:00:00. Both clients emit minute and second callbacks without an
  hour change. At the spring transition they skip directly to 03:00:00.
- Five daemon cases check input bytes, timeout, kill, reconnection and
  takeover using private Linux PID namespaces. The saved text and input
  history must survive the viewer change. Explicit detach emits a second
  detach event. Takeover goes directly to a second attach event.
- The [command suite](../../tests/parity/README.md#compare-command-state-and-file-handling)
  adds 17 cases. These cover listings, dictionary output, rejected writes,
  diagnostic replacement, failed loopback connections and child PTY input.
  The last group preserves malformed bytes in both line arguments and
  checks that colour escapes disappear only from the stripped argument.

These local comparisons used Linux x86_64 and the pinned C client at
`f640973`. Each row counts distinct fixtures across the selected suites.

| Strict comparison, two runs per side | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 Debug | 690 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 690 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 ReleaseFast | 690 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 837 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 Debug | 830 | 5 | 2 |
| Commands, calendar and daemon, ASan/UBSan C vs Zig 0.17.1 Debug | 135 | 0 | 0 |

Both Zig runs passed the independent assertions on all 837 nightly cases.
The [seven known C failures](#triage) remain visible. All 33 new saved
replays, 66 runner tests, 89 maintained regressions and the Linux migration
checks passed. The calendar and daemon drivers require Linux. This run
did not verify macOS.

At this stage 14 inventory gaps remained. The C event table lists `MAP LOCATION`,
`SCREEN FILL` and `SIGHUB`, while the corresponding handlers emit
`MAP MOUSE LOCATION`, `SCREEN SPLIT FILL` and `SIGHUP`. The inventory
keeps those names separate. Fatal signal recovery and the ABI manifest
entry also remain open. Eight Telnet options and the NAWS handler use
independent Zig checks because the C bitmap shift is undefined.

## Incoming text, command output and session coverage

The [Telnet suite](../../tests/parity/README.md#compare-help-and-telnet)
adds 31 output scenarios. The [command suite](../../tests/parity/README.md#compare-command-state-and-file-handling)
adds 22 cases and the display suite adds a cursor position report.
At that stage the inventory listed 998 of 1,038 entries with partial coverage.
The remaining 40 gaps included 19 events, six commands, five daemon
operations, eight Telnet options, the NAWS handler and one ABI check.
The eight options still have independent Zig tests.

- The output scenarios check raw and stripped bytes at every processing
  stage. They exercise split UTF-8, interrupted and malformed sequences,
  prompt lengths, packet patch expiry, catch handlers and VT100 queries.
  The callback acknowledgements force separate reads for split sequences.
- The file cases distinguish executing a script from capturing its output.
  They check every byte sent by `#textin`, including CR before CRLF and
  truncation at an embedded NUL followed by recovery on the next row.
  The byte sweep covers all 256 values, checking 1,798 wire bytes and
  258 send callbacks including the final acknowledgement.
- The session cases check both sockets independently and ensure a broadcast
  visits the surviving session after `#zap`. The runner now checks the
  materialized script and the complete second connection transcript.
- The port reported a failed search when `#kill` was given an unknown
  list. It now reports `UNKNOWN LIST` like the reference. An unmatched
  pattern in an existing list still produces a separate message.

Local comparisons used the pinned C client at `f640973` on Linux x86_64.
The totals count each distinct fixture once. After adding the byte sweep,
the full command suite ran again with the same binaries. The other
fixtures were unchanged.

| Strict comparison, two runs per side | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 Debug | 657 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 657 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 ReleaseFast | 657 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 804 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 Debug | 797 | 5 | 2 |
| Commands, Telnet and two focused cases, ASan/UBSan C vs Zig 0.17.1 Debug | 161 | 0 | 0 |
| Commands, Telnet and two focused cases, C vs Zig 0.17.1 ReleaseSafe | 161 | 0 | 0 |

Zig passed both runs of the independent assertions for all 804 cases.
The nightly differences were the [seven known C failures](#triage).
The two focused cases were `tcp-session-isolation` and
`terminal-cursor-position`. Both clients pass a zero column for the
two-field cursor position report and print flag diagnostics for some
VT100 catch handlers. The tests preserve those observations.

All 55 saved replays passed, covering the 54 new cases and the stricter
session isolation case. Twelve cases also passed five repetitions per
side. The 89 maintained regressions passed on both Debug builds and
Zig 0.17.1 ReleaseSafe. Both Zig versions passed 28 unit and ABI tests.
All 61 Python tests, generator checks and Zig 0.17.1 migration checks
passed. These local runs did not cover macOS or hosted CI.

## Map input and drawing coverage

The [display suite](../../tests/parity/README.md#compare-mapper-and-display-behavior)
adds 36 cases, including 13 interactive VT map scenarios. All ten draw
operations now have a direct check. The path walk case also verifies that
`END OF PATH` fires on the last forward step before walking back.
At that point, 977 of 1,038 entries had partial coverage.
The 61 gaps included 28 events and 18 commands. The pinned mouse handler
dispatches `MAP MOUSE LOCATION`. The separately listed `MAP LOCATION`
event remains untested.

The tests exposed three differences.

- The rain renderer indexed the address of the list pointer. Drawing even
  one frame could terminate Zig. It now reads the live column list after
  any insertion and advances by one complete UTF-8 symbol at a time.
  Five additional maintained regressions check malformed legends.
- Random colors depended on the order in which the C compiler evaluated
  the three channel arguments. The Linux implementation follows the GCC
  reference order. A separate comparison across 40 combinations of seeds,
  dimensions, legends and settings matched both Debug clients, Zig 0.17.1
  ReleaseFast and the sanitized and ordinary C builds.
- On Linux x86_64, Zig 0.17.1 ReleaseFast could format nonzero coordinates
  and direction codes as zero. The same bug turned decimal values into
  zero or `nan` with `#format`. The LLVM backend passed a pointer for a
  variadic long double. The formatting helper now places the value in
  the stack slot required by the platform ABI. The Zig 0.17 compatibility
  job compares Debug and ReleaseFast screen, map, script and configuration
  output.

The comparisons used C at `f640973`, Python 3.14.10 and pyte 0.8.2
on Linux x86_64. Strict parity runs each side twice.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 Debug | 603 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 603 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 ReleaseFast | 603 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 750 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 Debug | 743 | 5 | 2 |
| Display, ASan/UBSan C vs Zig 0.17.1 Debug | 65 | 0 | 0 |
| Display, C vs Zig 0.17.1 ReleaseSafe | 65 | 0 | 0 |
| Display, C vs Zig 0.16.0 ReleaseFast | 65 | 0 | 0 |
| Display, Zig 0.17.1 Debug vs ReleaseFast | 65 | 0 | 0 |

Zig passed the independent assertions in both runs of all 750 cases.
The five mismatches and two crashes were the [known C failures](#triage).
In one earlier run the reference timed out waiting for a signal callback.
All 20 additional runs of `terminal-sigusr` passed on each side.

All 89 maintained regressions passed on both Debug builds and on Zig
0.17.1 ReleaseSafe. The 59 Python runner tests, 28 Zig tests per version,
17 saved replays and Zig 0.17.1 migration checks passed. A separate
comparison covered 192 decimal expressions with varying precision,
field widths and metric suffixes. These results cover Linux PTYs.
The Clang color order and macOS behavior still need verification.

## Keyboard and terminal coverage

The [terminal suite](../../tests/parity/README.md#compare-terminal-editing)
adds 46 comparisons. All 41 cursor operations now have at least one
observation. Seven previously untested events cover editor completion,
user signals, orientation changes and display updates. At that point, 958 of
1,038 entries had partial coverage and 80 lacked a case. Wrapped editing,
combinations of input modes and testing on physical terminals still need
more work.

The new tests reproduced three problems on the previous Zig build.

- Tab and Shift-Tab could hang on an unrelated word in history or
  scrollback. The completion loop now advances past a rejected word
  before trying again.
- The client used Darwin signal numbers on Linux. Ctrl-Z failed to stop
  the process and SIGUSR1 terminated it. The client now uses the target
  platform's signal definitions. The driver verifies the actual stop
  and restored terminal settings before resuming the client.
- After an incomplete character, editing keys could become literal input.
  The keyboard decoder now delivers the pending bytes individually before
  dispatching the key. A callback can reset the pending input without
  producing extra NUL events.

Seventeen additional Zig regressions check malformed and interrupted UTF-8,
Big5, CP949 and GBK-1 input, including byte values, character widths and
the line submitted after editing. Pinned C can wait indefinitely for a
continuation or split a four-byte GB18030 character when moving left.
These cases use independent expectations in the maintained suite.

The comparisons used pinned C at `f640973`, Python 3.14.10 and pyte 0.8.2
on Linux x86_64, with strict checks and two runs per side.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 Debug | 567 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 567 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 714 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 Debug | 707 | 5 | 2 |
| Terminal, Zig 0.16.0 Debug self | 47 | 0 | 0 |
| Terminal, ASan/UBSan C vs Zig 0.17.1 Debug | 47 | 0 | 0 |
| Terminal, C vs Zig 0.17.1 ReleaseSafe | 47 | 0 | 0 |
| Terminal, C vs Zig 0.17.1 ReleaseFast | 47 | 0 | 0 |

The nightly differences were the [seven known upstream cases](#triage).
Zig passed the independent assertions in both runs of all 714 cases.
All 84 maintained regressions passed on both Debug builds and on Zig
0.17.1 ReleaseSafe. The 57 Python runner tests, 28 Zig tests on each
version, 13 saved terminal replays and Zig 0.17.1 migration checks passed.
The signal and resize results come from Linux PTYs. They do not establish
macOS or physical terminal behavior.

## Chat and file transfer coverage

The [chat suite](../../tests/parity/README.md#compare-chat-behavior) adds
45 scripted peer cases to the two existing paired-client tests. All 32
chat operations now have at least one direct observation. At that point, 934 of
1,038 inventory entries had partial coverage and 104 remained untested.
Chat still needs more tests with simultaneous peers, retries and text
frames split between socket reads.

The peer runs in a private Linux network namespace. Checks cover the
handshake, chat commands, event ordering, both byte streams, file contents
and shutdown. Six UTF-8 cases require the original malformed bytes and a
following valid message. The runner validates ping timestamps against
the observed process lifetime and checks transfer rate syntax before
normalizing those fields. Raw observations remain available for replay.

The comparisons exposed two differences from pinned C. An empty chat
message lost its prefix and event. A long raw send could use the intended
length of a formatted string after truncating the data at 33,332 bytes.
The [formatter](../../src/variadics.zig#L276) now allocates the complete
frame. The [parser](../../src/chat.zig#L10092) trims whitespace without
stepping before the start of an empty message.

Independent file checks reproduced data loss in both clients. Receiving
500 bytes saved an empty file and receiving 1,000 saved only 500. The
last block used the file size modulo 500, which is zero for a full block.
The [receiver](../../src/chat.zig#L10631) now counts wire bytes remaining
per peer and writes only the portion within the declared file size.
The [sender](../../src/chat.zig#L10607) finishes on the last advertised
block and zeroes unused padding. The tests include binary delimiters, NUL
and a UTF-8 character crossing the 500-byte boundary.

Thirteen additional Zig regressions check these boundaries, a block
delivered in five reads, cancellation during a partial block, invalid
sizes, competing and declined offers, and the frame terminator on an
overlong handshake refusal. Pinned C cannot supply reliable expectations
for those cases. The differential tests keep their strict comparisons.

Linux x86_64 comparisons used Python 3.14.10 and pinned C at `f640973`,
with strict checks and two repetitions per side.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 Debug | 521 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 521 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 668 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 Debug | 661 | 5 | 2 |
| Chat, ASan/UBSan C vs Zig 0.17.1 Debug | 47 | 0 | 0 |
| Chat, C vs Zig 0.17.1 ReleaseSafe | 47 | 0 | 0 |

The nightly differences match the [seven known upstream cases](#triage).
All 67 maintained regressions passed on both Debug builds and on Zig
0.17.1 ReleaseSafe. The 52 runner tests, 28 Zig tests on each version,
13 saved chat replays and Zig 0.17.1 migration checks passed.

## Port server coverage

The [port suite](../../tests/parity/README.md#compare-the-port-server)
adds 47 gate and nightly cases. They cover 72 previously untested inventory
entries. At that point, 908 of 1,038 entries had partial coverage and 130 remained
untested. All 15 port commands, 19 served Telnet handlers and 25 MSDP
table entries have direct observations. For configurable MSDP variables
the check covers discovery by name. Multiple simultaneous peers, updates
during a session and further compression transitions still need cases.
The largest gaps then were 49 events, 26 chat operations and 19 commands.

The tests run each server and its peer in a fresh Linux network namespace.
They compare the complete byte streams in both directions and verify
event arguments, ordering and shutdown. Receipt acknowledgments separate
UTF-8 and Telnet fragments across reads. Cases with malformed UTF-8
require the original bytes and the next valid message to survive.
The MSSP start timestamp is checked against the local process lifetime
before normalization.

Two differences surfaced against pinned C. The [window-size parser](../../src/telopt_server.zig#L8615)
read the wrong octets and failed to advance across both dimensions.
It now decodes four octets, recognizes doubled IAC bytes and waits for a
complete frame before updating the peer. [Port output](../../src/variadics.zig#L367)
also preserves the prefix and event for an empty line.

Five additional Linux cases use independent checks in the maintained
suite. They exercise paths where the pinned C behavior is unreliable.

- The [rank table](../../src/tables.zig#L10228) now has a slot for each
  rank ID, including SCOUT at index 2. Named rank changes print the
  rank's name instead of passing a structure to the formatter.
- [GMCP encoding](../../src/msdp.zig#L8090) closes the last scalar string
  before closing the JSON object. [MSDP RESET](../../src/msdp.zig#L7860)
  keeps shared list definitions intact so subscriptions can be listed again.
- Two window-size cases check recovery after a short frame and an escaped
  IAC followed by a data byte equal to the Telnet end marker.

Local Linux x86_64 Debug comparisons used C at `f640973` and Python
3.14.10 with two strict repetitions per side.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| Port, C self | 47 | 0 | 0 |
| Port, Zig 0.16.0 self | 47 | 0 | 0 |
| Port, C vs Zig 0.16.0 | 47 | 0 | 0 |
| Port, C vs Zig 0.17.1 | 47 | 0 | 0 |
| Port, ASan/UBSan C vs Zig 0.17.1 | 47 | 0 | 0 |
| PR gate, C vs Zig 0.16.0 | 476 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 | 476 | 0 | 0 |
| Nightly, Zig 0.17.1 self | 623 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 | 616 | 5 | 2 |

The seven nightly failures match the [known upstream cases](#triage).
All 54 maintained regressions passed on each Zig version. The 49 Python
runner tests and the Zig 0.17.1 migration checks passed. Replaying saved
cases for MSSP, split UTF-8, escaped window dimensions, MSDP subscriptions,
a UTF-8 surrogate, MCCP3 and disconnect also passed.

## Mapper and display coverage

The [mapper and display suites](../../tests/parity/README.md#compare-mapper-and-display-behavior)
add 50 cases to the gate and nightly runs. They cover 115 previously
untested inventory entries. At that point, 836 of 1,038 entries had partial coverage
and 202 remained untested. All mapper, screen and buffer operations have at
least one direct observation. The largest gaps then were 58 events,
26 chat operations and 25 MSDP entries.

The comparisons exposed a Zig 0.16.0 rendering difference. A color reset
stepped 528 bytes between rows in a matrix of 48-byte strings, overwriting
the grid dimensions and leaving the map blank. The [mapper](../../src/mapper.zig#L5907)
now accesses the color arrays through `map[0]`, as it already did for the
legend. Checks cover the initial grid dimensions, individual and full color
resets, rendered map bytes and drawing a map inside a rectangle.

The earlier save-and-reload case issued an incomplete destroy command.
It now requires the deleted-room count and confirms the session has no
map before reloading. The runner checks PTY input bytes and the recorded
schedule independently of client output. A maintained-client test also
checks [cell-size recovery](../../src/screen.zig#L7929). A zero dimension
leaves the last valid pair intact for subsequent pixel-to-cell conversion.

Linux x86_64 runs used C at `f640973`, Python 3.14.10 and pyte 0.8.2.
Strict comparisons ran twice per side. The only nightly differences were
the seven upstream cases in [triage](#triage).

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C self | 429 | 0 | 0 |
| PR gate, C vs Zig 0.16.0 Debug | 429 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 Debug | 429 | 0 | 0 |
| Nightly, Zig 0.16.0 Debug self | 576 | 0 | 0 |
| Nightly, Zig 0.17.1 Debug self | 576 | 0 | 0 |
| Nightly, C vs Zig 0.16.0 Debug | 569 | 5 | 2 |
| Nightly, C vs Zig 0.17.1 Debug | 569 | 5 | 2 |
| Mapper and display, ASan/UBSan C vs Zig 0.17.1 Debug | 50 | 0 | 0 |
| Mapper and display, C vs Zig 0.16.0 ReleaseSafe | 50 | 0 | 0 |

Zig 0.16.0 initially rejected glibc's optimized file-control wrappers
during translation of `native.h`. The [build](../../build.zig#L40) now
uses Debug mode for that header translation on Linux with glibc and Zig
0.16. The client objects retained ReleaseSafe optimization. Rebuilding
both Debug clients after this change produced byte-identical binaries.

Both Debug builds passed 28 unit and ABI tests and 49 maintained
regressions. All 46 Python harness tests and the Zig 0.17.1 migration
checks passed. Seven saved cases replayed successfully, including color
resets, weighted routing, save and reload, combining marks and gestures.
Local evidence is under `zig-out/parity-map.CDpaC624/`.

## Command state and file handling

The [command suite](../../tests/parity/README.md#compare-command-state-and-file-handling)
adds 80 gate and nightly cases. The 306 previous default fixtures and 446
previous nightly fixtures retained their inputs and expectations. The
inventory at that point linked 721 of 1,038 entries to direct observations. That
includes at least one case for every configuration, class, line, log,
scan, edit and history entry. Coverage is partial. Of the 317 remaining
gaps, 94 are events, 36 are mapper operations and 26 are chat operations.

Three differences surfaced during the new comparisons.

- [JSON conversion](../../src/line.zig#L7813) freed the address of a command
  capture slot and aborted. It now replaces the allocated string and uses
  a growable buffer for scalar output. A single test converts nested data,
  a UTF-8 scalar and a missing variable in sequence.
- [Editor loading](../../src/edit.zig#L449) treated the address of the list
  pointer as its entries. It now reads the keys in stored order. The test
  checks the bytes written after replacing an existing draft.
- [MSDP encoding](../../src/missing_phase8.zig#L7966) terminated the frame
  after the first opening brace. Tests check complete frames, empty and
  repeated values, UTF-8 and a following command. The encoder reserves
  six bytes for Telnet framing and the terminator. A Zig unit test checks
  the largest accepted input and rejection of the next byte.

Local Debug runs used C at `f640973`, Python 3.14.10 and pyte 0.8.2.
Strict comparisons ran twice per side. The nightly comparison reproduced
only the seven upstream failures documented below.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 | 379 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 | 379 | 0 | 0 |
| Nightly, Zig 0.17.1 self | 526 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 | 519 | 5 | 2 |
| Commands, ASan/UBSan C vs Zig 0.17.1 | 80 | 0 | 0 |
| Commands, Zig 0.16.0 self | 80 | 0 | 0 |

Both Zig versions passed 28 unit and ABI tests. All 43 harness tests,
48 maintained regressions and the full migration checks passed locally
with 0.17.1. Seven saved cases replayed successfully, including malformed
CSV, raw MSDP, editor loading and loopback forwarding. Local evidence is
under `zig-out/parity-next.86Et2DCP/`. Hosted CI and macOS were not verified.

## Help, Telnet, lists and paths

The [new comparisons](../../tests/parity/README.md#compare-help-and-telnet)
added 143 cases to both the gate and the nightly run. The inventory then linked
563 of 1,038 entries to direct observations, up from 141. All links indicate
partial coverage. The 475 remaining gaps include 124 event entries, 47
commands and 38 cursor operations.

- Each of the 104 help topics has its own case. Against the pinned output,
  each heading or body fragment and footer pair identified only its intended
  article. The comparisons retain ANSI sequences and the full body.
- The 26 Telnet cases cover 248 option numbers in both directions and 24 of
  25 client dispatch entries. UBSan reported an invalid signed shift at
  bit 31 in the C client's option bitmap, including NAWS. Two maintained
  regressions check the eight affected option numbers separately.
- Six list programs and seven path programs bring all 28 list and 22 path
  table entries into the inventory with direct checks. The existing list
  smoke test also runs both passes of REFINE.

The new REFINE case reproduced an invalid reallocation in the Zig client.
[The corrected implementation](../../src/list.zig#L647) replaces the command
capture with the same allocation convention used to initialize it. It tests
the numeric value directly for zero, preserving fractional values and
avoiding an integer conversion for large inputs.

Local Debug runs used Python 3.14.10, pyte 0.8.2 and C at `f640973`, with
two attempts per side in strict mode. The seven previously documented cases
remain in the nightly run. No new exclusions or approvals were added.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig 0.16.0 | 299 | 0 | 0 |
| PR gate, C vs Zig 0.17.1 | 299 | 0 | 0 |
| Nightly, Zig 0.17.1 self | 446 | 0 | 0 |
| Nightly, C vs Zig 0.17.1 | 439 | 5 | 2 |
| ASan/UBSan C vs Zig 0.17.1, scripts, help and Telnet | 259 | 0 | 0 |

All 40 harness tests passed. Both Zig builds passed the unit tests and all
48 maintained regressions. Full migration validation passed on 0.17.1.
Saved fixtures replayed successfully for numeric list filtering, path
walking, escape-code help, Telnet negotiation and MCCP1. Local evidence
is under `zig-out/parity-expansion.mZXfV8QV/`. Hosted CI and macOS were
not verified for this run.

## Encoding coverage

The [encoding suite](../../tests/parity/README.md#compare-text-encodings) adds
25 gate cases and 56 nightly cases. All 138 previous default fixtures and
247 previous nightly fixtures retained their inputs and expectations. The
inventory now includes all 18 charset names and aliases from the pinned C
table. At that point 141 entries had partial coverage and 897 were
gaps. The fixtures sample each charset and do not establish full repertoire
coverage.

The local run used Zig 0.17.1 Debug at `a1cecca`, Python 3.14.10, pyte 0.8.2
and pinned C `f640973`. Each strict comparison used two attempts per side.
All 56 encoding cases also passed against the ASan/UBSan reference. There
were no new exclusions, approved divergences, skips or unstable cases.

| Comparison | Passed | Mismatches | Crashes |
| --- | ---: | ---: | ---: |
| PR gate, C vs Zig | 156 | 0 | 0 |
| Nightly, Zig self | 303 | 0 | 0 |
| Nightly, C self | 296 | 5 | 2 |
| Nightly, C vs Zig | 296 | 5 | 2 |

All 37 harness tests and 46 maintained-client cases passed. The latter
include ten encoding regressions that use independent expectations for
corrected behavior. Saved fixtures replayed successfully for a partitioned
TCP exchange, raw GB18030 file, wide-character terminal edit, generated
Unicode sequence and malformed UTF-8 input. The local artifacts are under
`zig-out/encoding-parity.Lciz2NtH/`. Hosted CI and macOS were not verified
for this run.

## Zig compatibility and runtime checks

On 2026-12-23, Linux x86_64 Debug migration validation passed with Zig
0.16.0, 0.17.0 and 0.17.1 at `f5cd7ec`. Each run included 15 unit and ABI
tests, 23 black-box suites, file metadata, IPv4, IPv6, TLS, 14 packet checks
and four interactive groups. The 0.16 run used a separate clean checkout.
The generator test verified a clean regeneration and rejected a stale output,
a missing header and an upstream C-only change.

The five [headless runtime suites](../../tests/runtime_suites.py) also passed
against C at `f640973`. They assert the exact list expansion at a trailing
backslash, substitution and control flow, a message received from a session
opened by hostname, file and log contents, directory entries, tabulation,
trigger suppression and a SECOND event. A separate [metadata check](../../tests/scan_metadata.py)
compares the file mode, byte count and modification time to the filesystem.
Simulated exits 124 and 139 produced distinct failure diagnostics.

Zig 0.16.0 and 0.17.1 each passed 131/131 differential gate cases against
the pinned C client and 138/138 default self-comparison cases with
`--strict --repeat 2`. The self-comparisons include the seven cases omitted
from the C gate. Local evidence is in `zig-out/parity/final-diff-{16,171}`
and `zig-out/parity/self-closeout-{16,171}`.
The harness passed 29 unit tests. These are local Debug results. The nightly
matrix below describes the earlier run.

## Expanded script coverage

The nightly corpus grew from 190 to 247 cases, and the PR gate grew from 94 to 131. The added programs exercise argument syntax, substitutions and captures, function scope, control flow, list state, file parsing and command diagnostics. The [script report](script-parity-results.md#reproduced-differences-and-repairs) documents the Zig repairs. All 190 previous nightly fixtures and all 94 previous gate fixtures retained byte-identical inputs and expectations.

All comparisons used `--strict --repeat 2`. Nightly runs included every audit case. The gate excluded exactly the [seven documented upstream failures](#triage), which separately passed all seven independent Debug regression checks. C self, sanitized C self, Zig self and C vs Zig passed the full gate, with all three Zig optimization levels tested. Terminal resizing, chat transfer and chat cancellation passed throughout.

| Full nightly comparison | Pass | Mismatch | Crash |
| --- | ---: | ---: | ---: |
| C self | 240 | 5 | 2 |
| C ASan/UBSan self | 240 | 5 | 2 |
| Zig self, each of Debug, ReleaseSafe and ReleaseFast | 247 | 0 | 0 |
| C vs Zig, each of Debug, ReleaseSafe and ReleaseFast | 240 | 5 | 2 |
| C ASan/UBSan vs Zig Debug | 240 | 5 | 2 |

The two log crashes and five independent assertion failures reproduced in both C self-comparisons and every full differential comparison. All other cases passed. There were no skips, timeouts, unstable results or approved differences in the repaired runs.

The 29 harness tests and `tests/validate_migration.sh -j4` passed, including 14 Zig unit and ABI checks, shell tests, IPv4/IPv6, TLS and 14 packet checks. ReleaseSafe and ReleaseFast also passed 14/14 unit and ABI checks each. The [inventory](../../tests/parity/inventory.py) has 120 partially covered entries and 900 gaps. Newly linked entries include three commands and six list operations, bringing the totals to 50/99 commands and 13/28 list operations. These links record exercised behavior only.

Local evidence is in `zig-out/parity/script-edges.5nCsUN33/`. The `gate-*` and `full-*` directories include the manifests, summaries, assertions, raw and normalized observations and replays. See `verify.sh`, `status.log`, `check-evidence.py`, `verified.log` and `inventory.json`. The run used Zig 0.16.0 with `-j4` at `a67e4af` plus the working changes, and verified both pinned C binaries and their source archives. Hosted CI and macOS runtime remain unverified.

## Script repair rerun

The earlier nightly corpus included 190 cases, with 59 script cases added to the earlier 131. The rerun used `--strict --nightly --repeat 2`, with two executions per side. Evidence is under `zig-out/parity/script-fix.yTW7oTvu/`. The `full-*` directories contain manifests, summaries and raw and normalized observations, and `verify.sh` records the commands. The runs used Zig 0.16.0 and the verified pinned C and C ASan/UBSan binaries from `qualification/`.

| Nightly comparison | Pass | Mismatch | Crash |
| --- | ---: | ---: | ---: |
| C self | 183 | 5 | 2 |
| Zig self, each of Debug, ReleaseSafe and ReleaseFast | 190 | 0 | 0 |
| C vs Zig, each of Debug, ReleaseSafe and ReleaseFast | 183 | 5 | 2 |
| C ASan/UBSan vs Zig Debug | 183 | 5 | 2 |

All five mismatches and two upstream crashes reproduced in C self and every differential lane. The seven cases are documented under [Triage](#triage), and each passed its independent Zig Debug assertions. There were zero timeouts, skips, unstable results or approved differences. All three Linux gate runs (C self, Zig Debug self and C vs Zig Debug) passed 94/94.

The 28 Python harness tests and `tests/validate_migration.sh -j4` passed, including 14 Zig unit and ABI checks, the shell suite, loopback and all 14 packet cases. ReleaseSafe and ReleaseFast also passed 14/14 unit and ABI checks each. The regenerated inventory records 111 entries with partial coverage and 909 gaps. These runs cover the local Linux test environment. Hosted CI and macOS runtime remain unverified for this change.

## Terminal and chat repair

Previously, the PTY resize and both chat fixtures were brought into agreement with the pinned C reference. Across all three Zig optimization levels, passes rose from 121 to 124 of 131, mismatches fell from eight to five, and the same two upstream C log crashes reproduced. No divergence was approved.

The rerun evidence is in `zig-out/parity/platform-fix.OUa3nVuU/`. It reuses the pinned executable and verified provenance under `qualification/c/` and the sanitizer build under `qualification/asan/`. The `before` run reproduced all three mismatches with the original Zig Debug executable. The `validated/focused` run passed all three cases with two executions per side and no comparison differences.

- The terminal applies native termios flags, control-character indexes and resize requests while storing the native snapshots in the existing shared fields. The PTY fixture checks noncanonical input, disabled kernel echo, redraw at row 18 and width 64, mode 7727 enable and disable, and exact termios restoration on exit.
- Chat now uses native socket, resolver and file metadata definitions. Once the listeners started, the outgoing call exposed a Linux worker stack fault and a race over the client's script stack. The worker now resolves and connects, and the main loop registers peers and emits chat events. The transfer delivers 703 identical bytes and completion acknowledgments. The cancellation case checks the cancellation acknowledgment and messages in both directions afterward. The isolated `validated/chat-reinitialize` check also exercised reinitialization with an outstanding call.
- The modified terminal and chat modules cross-compiled to arm64 macOS objects with Zig 0.16.0. A macOS runtime was unavailable. The chat harness explicitly requires Linux user and network namespaces, so a strict run on macOS reports both chat cases as unsupported.

### Rerun results

Each nightly lane ran the full 131-case corpus with `--strict --nightly --repeat 2`. The paths are relative to `zig-out/parity/platform-fix.OUa3nVuU/`.

| Evidence directory | Reference | Candidate | Pass | Mismatch | Crash |
| --- | --- | --- | ---: | ---: | ---: |
| `c-self` | C | C | 124 | 5 | 2 |
| `validated/Debug` | C | Zig Debug | 124 | 5 | 2 |
| `validated/ReleaseSafe` | C | Zig ReleaseSafe | 124 | 5 | 2 |
| `validated/ReleaseFast` | C | Zig ReleaseFast | 124 | 5 | 2 |
| `validated/Sanitizer` | C ASan/UBSan | Zig Debug | 124 | 5 | 2 |
| `validated/Debug-self` | Zig Debug | Zig Debug | 131 | 0 | 0 |
| `validated/ReleaseSafe-self` | Zig ReleaseSafe | Zig ReleaseSafe | 131 | 0 | 0 |
| `validated/ReleaseFast-self` | Zig ReleaseFast | Zig ReleaseFast | 131 | 0 | 0 |

All four differential lanes failed on the same five upstream assertion mismatches and two upstream crashes as C self. Each Zig self-comparison passed. There were zero skips, timeouts, flaky classifications or approved differences. Each repaired fixture also passed in every nightly lane with zero normalized differences across binaries and repetitions.

The expanded PR gate passed 55/55 for C self, Zig Debug self and C versus Zig Debug. The seven upstream failures stay in the full nightly corpus and passed their independent Zig assertions in `validated/gate-regressions`. The 24 Python harness tests passed. The `validated/migration-validation.log` records the passing `tests/validate_migration.sh -j4` run, including 14 unit and ABI checks, the shell suite, loopback and all 14 packet cases. The ReleaseSafe and ReleaseFast unit and ABI runs also passed 14/14 each.

### Rerun commands

The final runs used Zig 0.16.0 and the same Python and native dependencies as the baseline. The commands below recreate the final candidate builds and repeated comparisons under a fresh directory. A nonzero comparison exit preserves the evidence for review and the remaining lanes still run.

```bash
P="$PWD/zig-out/parity/qualification"
V=$(mktemp -d "$PWD/zig-out/parity-rerun.XXXXXXXX")
ref="$P/c/tt++"
unset TT_BIN
tests/validate_migration.sh -j4
python3 -m unittest discover -s tests/parity -v
status=0
compare() {
    local name=$1 left=$2 right=$3
    shift 3
    python3 tests/parity/run.py --reference "$left" --candidate "$right" \
        --strict --repeat 2 --artifacts "$V/$name" "$@" || status=1
}
compare c-self "$ref" "$ref" --require-pin --nightly
compare gate-c-self "$ref" "$ref" --require-pin --gate
for opt in Debug ReleaseSafe ReleaseFast; do
    zig build -j4 -Doptimize="$opt" --prefix "$V/$opt-build"
    zig build test -j4 -Doptimize="$opt" --summary all
    candidate="$V/$opt-build/bin/tt++"
    compare "$opt" "$ref" "$candidate" --require-pin --nightly --minimize --zig-optimization "$opt"
    compare "$opt-self" "$candidate" "$candidate" --nightly --zig-optimization "$opt"
done
candidate="$V/Debug-build/bin/tt++"
compare focused "$ref" "$candidate" --require-pin --zig-optimization Debug \
    --case pty-edit-history-resize --case chat-transfer --case chat-cancel
compare gate-differential "$ref" "$candidate" --require-pin --gate --zig-optimization Debug
compare gate-zig-self "$candidate" "$candidate" --gate --zig-optimization Debug
compare gate-regressions "$candidate" "$candidate" --zig-optimization Debug \
    --case class-destroy-event --case mapper-cleanup --case mapper-malformed \
    --case log-move-and-reopen --case log-failed-open-recovery \
    --case mccp2-inline-tail --case mccp4-exact-fill
compare Sanitizer "$P/asan/tt++" "$candidate" --require-pin --nightly --minimize --zig-optimization Debug
echo "Combined comparison status $status"
```

## Baseline evidence

The local evidence root is `zig-out/parity/qualification/` in this checkout. It is gitignored. Each directory below contains `run.json`, `summary.json`, per-case results, raw observations, normalized observations and saved fixtures. All rows used `--strict --nightly --repeat 2`, or four executions per fixture across the two sides. All six full commands returned 1.

| Directory | Reference | Candidate | Pass | Mismatch | Crash |
| --- | --- | --- | ---: | ---: | ---: |
| c-self | C | C | 124 | 5 | 2 |
| zig-self | Zig Debug | Zig Debug | 128 | 3 | 0 |
| Debug | C | Zig Debug | 121 | 8 | 2 |
| ReleaseSafe | C | Zig ReleaseSafe | 121 | 8 | 2 |
| ReleaseFast | C | Zig ReleaseFast | 121 | 8 | 2 |
| Sanitizer | C ASan/UBSan | Zig Debug | 121 | 8 | 2 |

There were zero skips, timeouts, flaky classifications or approved differences in these runs. Both self-comparisons had zero normalized byte differences, including between repetitions. Their failures came from independent assertions and signals. The sanitizer traces contain different runtime addresses across repetitions on the two crashing cases. Those diagnostics are retained and crash classification takes precedence.

All ten Debug failures were rerun from the saved `replay.txt` commands. The fixture bytes, normalized differences, assertion results and classifications reproduced. See `Debug/<case>/replay/<case>/result.json`. Assigned TCP ports change in raw transcripts.

The baseline PR gate passed 52/52 for C self, Zig self and C versus Zig. See `gate-c-self`, `gate-zig-self` and `gate-differential`. Its summaries name ten exclusions. The seven cases below where the C oracle violates an expectation also passed as Zig-only checks in `gate-regressions`. The PTY and both chat fixtures now run in the Linux PR gate. Full scheduled and manual comparisons retain all fixtures. The workflow passed actionlint 1.7.9 and shell syntax checks during baseline qualification. Hosted CI was not run.

## Triage

The table records observed behavior against the pinned source. These entries are pending review and confer no waiver.

| Fixture | C evidence | Zig evidence and disposition |
| --- | --- | --- |
| `log-move-and-reopen` | SIGSEGV on logging to the original name after a move. Only moved.log contains the first line. | Writes first to moved.log and second to old.log. Keep the recovery assertion. |
| `log-failed-open-recovery` | SIGSEGV on retry after an intervening failed open. Only the first line survives. | Reports the failed open and writes both lines to first.log. Keep the recovery assertion. |
| `mccp2-inline-tail` | Emits 60 y characters, then 11 more y characters in place of the following plain line. | Emits PLAIN_TAIL exactly once. The independent inflater records a complete stream and the plain tail. |
| `mccp4-exact-fill` | Reports an unknown Zstandard frame descriptor and loses the output. | Delivers 256 rows plus RAW_TAIL once. The independent decoder confirms 16,384 decoded bytes plus the tail. |
| `class-destroy-event` | Killing the same open class twice emits CLASS DESTROYED twice. | Emits it once as required by the existing lifecycle regression. |
| `mapper-cleanup` | Leaves exit 99 after removing adjacent invalid exit 98. The first saved map contains exits 99, 2, 3, 4. | Reports both invalid exits and saves 2, 3, 4. Both retain exit 4 after area removal. |
| `mapper-malformed` | Reports CREATE_EXIT 500 after rejecting room 500. | Reports CREATE_EXIT 0, consistent with clearing the rejected room. |
| `pty-edit-history-resize` | Disables kernel echo and canonical mode. Redraw uses row 18 and width 64 after resize. | The baseline echoed input, redrew at 24 × 80 and omitted mode 7727 controls. The repaired client matches the terminal transcript and checkpoints. |
| `chat-transfer` | Transfers 703 bytes unchanged and exchanges acknowledgments. | Both baseline peers reported setsockopt error 92 and failed initialization. The repaired client matches the transfer transcript and file bytes. |
| `chat-cancel` | Cancels after acceptance, receives cancellation and exchanges subsequent messages. | The baseline failed initialization. The repaired client matches the cancellation and subsequent exchange. |

UBSan identifies the same null stream at pinned `src/log.c:294` in `fputs(out, file)`, called from `src/line.c:366` for both log failures. See `Sanitizer/log-*/reference-1/raw/stderr`. The crashing C implementation cannot define the required log behavior. The [migration log](../agents/migration-plan.md) records the log, packet and class fixes.

## Corpus, controls and gaps

The original 131-case nightly corpus included 20 core, 10 file, 26 TCP, one PTY, two chat and 72 generated cases. The generator used 24 seeds (0–19, 23, 62, 973, 2026) for nested arithmetic, list operations and variable/event/class lifetime. All generated models passed. A synthetic faulty client exercised reduction. TCP included 25 distinct action schedules, shared once by IPv4 and IPv6, and nine additional write partitions compared with the fixed corpus. Tests include a compressed UTF-8 colored line driving a capture, variable update, file log and acknowledgment. MCCP2 checks bracket the pinned 16,384-byte initial buffer at N−1, N and N+1 with complete frames. These differ from the existing ongoing-stream sync-flush test.

The original `inventory.json` maps 1,020 unique entries extracted from 25 pinned source tables and the ten port-manifest chunks. That baseline had 96 partial links and 924 explicit gaps. Partial links include 36/99 commands, 7/133 events, 1/33 configuration entries and 4/256 Telnet options. All 104 help topics are inventoried, with 26 lacking an identically named command. Links identify fixture intent, including failures. They do not measure branch coverage or full feature coverage. Dynamic subcommands and option combinations outside the extracted tables require manual reconciliation.

ReleaseSmall, cross-platform ABI audits of every frozen copy, Zig sanitizers, coverage-guided fuzzing, branch coverage, deterministic parser chunk injection, fake clocks, long keepalive and resource-stability campaigns remain unverified. TCP write splits can coalesce. The chat pair captures separate application transcripts and file bytes, without a wire proxy. Chat requires Linux namespace support, including in CI. Random banner content, terminal restoration after signals, complex interactive rendering, served Telnet and daemon behavior need additional tests. TLS and legacy certificate persistence are checked by the existing loopback suite outside the differential driver.

## Baseline build and validation record

- Source checkout `91ed763422f977764b69ac73907edc20e073c4b6` with uncommitted test and documentation work. The C pin is `f640973a11e6012dfcb5d27d25cc876618ea7c00`, tree `72c2b09bcfa99791c0e9890e0d68ad9215ac6f11`. The isolated source exports, configure flags, compiler, dependencies and SHA-256 hashes are in `c/provenance.json`, `asan/provenance.json` and each run manifest.
- Omarchy 4.6.1, Linux 7.3.10, glibc 2.44, GCC 16.2.1, Zig 0.16.0, Python 3.14.10, pyte 0.8.2, PCRE2 10.49, zlib 1.4, Zstandard 1.6.0 and GnuTLS 3.8.14.
- `tests/validate_migration.sh -j4` passed, including 14 Zig unit/ABI checks, shell regressions, IPv4/IPv6, TLS and all 14 packet tests. `zig build test -j4 -Doptimize=ReleaseSafe` and the corresponding ReleaseFast run each passed 14/14. The Python runner and fault-injection tests passed 24/24.
- With TT_BIN set to C, the legacy shell suite stopped at the bundled validator. C expects a local validate.h. With the same header and two controlled startup lines required by the buffer tests, the differential validator passed on both clients. The two-session fixture also needed an alias in the target session to avoid caller-side expansion. Both clients then sent the correct independent values.
- Separate C runs passed the buffer and event helpers. The mapper and log helpers failed as above. The TLS test reached a successful handshake but C failed the Zig-specific legacy filename lookup. Nine legacy packet tests passed. Exact MCCP2 sync-flush fill, split start, inline tail, negotiation spanning compression end and MCCP4 fill with tail failed. The negotiation test timed out awaiting its reply. See `c-legacy.txt` and the per-script logs. The paced legacy packet tests cannot isolate exact parser read boundaries.

The [runner instructions](../../tests/parity/README.md) reproduce the ordinary comparisons. The additional local commands used the following paths under a fresh evidence root. Failure exits are intentional evidence and should be retained.

```bash
P="$PWD/zig-out/parity/qualification"
python3 tests/parity/build_reference.py --output "$P/c"
python3 tests/parity/build_reference.py --output "$P/asan" --sanitize
tests/validate_migration.sh -j4
mkdir -p "$P/debug/bin"
cp zig-out/bin/tt++ "$P/debug/bin/tt++"
zig build -j4 -Doptimize=ReleaseSafe --prefix "$P/safe"
zig build -j4 -Doptimize=ReleaseFast --prefix "$P/fast"
python3 tests/parity/inventory.py --output "$P/inventory.json"
python3 -m unittest discover -s tests/parity -v
compare_build() {
    python3 tests/parity/run.py --reference "$P/$1/tt++" --candidate "$P/$2/bin/tt++" \
        --require-pin --strict --nightly --repeat 2 --minimize --zig-optimization "$3" --artifacts "$P/$4"
}
compare_build c debug Debug Debug
compare_build c safe ReleaseSafe ReleaseSafe
compare_build c fast ReleaseFast ReleaseFast
compare_build asan debug Debug Sanitizer
```
