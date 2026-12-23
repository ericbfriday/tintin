# Behavioral parity testing design

Status: proposed design, 2026-12-23. This document records research and repository inspection, not an executed parity certification.

## Claim and reference

Use differential execution: run the same scenario against independently built C and Zig clients and compare their observable behavior. Finite tests cannot prove universal equivalence. A defensible release claim is equivalence over a versioned feature inventory, corpus, environments and schedules, with explicit intentional differences and known gaps.

Pin the C reference to `f640973a11e6012dfcb5d27d25cc876618ea7c00`, the migration plan's target, rather than moving upstream/master. Build it from an isolated source export with its own headers and configure output. Never build original C using the fork's ABI padding. Record source and binary hashes, configure flags, OS, architecture, libc, compiler, dependency versions and enabled features. Use Zig 0.16.x per AGENTS.md; older migration log references to 0.17 are historical.

Compare C and Zig on the same OS and dependency versions first. Compare each implementation across platforms separately so platform differences are not misclassified as migration defects. A second upstream release can be a diagnostic oracle, never silently replace the pinned reference.

## Existing evidence and gaps

Repository inspection found:

- `tests/validate_migration.sh` aggregates build, unit/ABI checks, script tests, loopback and packet tests.
- `tests/run_tests.sh` exercises parser, variables/lists, sort, strings, variadic bridge, triggers, math/format, classes, mapper cleanup, events, logs, scrollback and a 90,000-byte value. Many assertions check output substrings; these can miss additional output, duplication and incorrect ordering.
- Shell helpers and both Python network suites hardcode the Zig binary. They need a common executable override before reuse against C.
- `tests/telopt_packets_test.py` covers important compression, Telnet and EOF boundaries, but uses sleeps and strips ANSI/CR. Its comment promising separate reads cannot be guaranteed by separate TCP sends, even with TCP_NODELAY.
- Migration notes identify intentional upstream divergences for packet loss and log recovery. They also identify terminal, chat transfer, keepalive and macOS verification gaps.
- Current ABI tests cover selected structs/modules, not every frozen translate-c copy.

Existing regressions remain valuable independent assertions. Preserve them while adding comparisons; equal behavior can still mean both clients are wrong.

## Harness architecture

Implement a Python process-level runner under `tests/parity/`, with a common executable override in existing runners. Proposed interface (not implemented):

```text
python3 tests/parity/run.py --reference /absolute/c/tt++ --candidate /absolute/zig/tt++ --suite core --artifacts /absolute/results
```

Each case declares: stable ID, feature/subcommand, input fixture, driver (headless, TCP, PTY, filesystem), environment, capabilities, checkpoints, comparison rules, timeout, resource bounds and optional divergence ID.

Run each binary in a fresh temporary HOME and working directory populated from the same fixture. Fix locale, timezone, TERM, dimensions and startup configuration. Use controlled loopback services, never live MUDs. Record ephemeral port/path mappings. Limit generated script side effects to the temporary tree and controlled child programs. Bound process groups, output, memory and runtime; kill and reap children on timeout.

Capture separate stdout/stderr where pipes permit, exit status/signal, complete network streams in both directions, file tree changes and checkpoint state. PTYs merge output channels; record that explicitly. Observe state using stable script queries and serialized artifacts, not pointer values or raw structs.

For each case:

1. Validate prerequisites and record missing capabilities as skips, not passes.
2. Execute the reference and candidate with the same semantic stimulus and fresh state.
3. Check independent expectations (completion, no loss/duplication, expected state).
4. Compare raw and explicitly normalized observations.
5. Classify pass, approved divergence, mismatch, crash, timeout, flaky/inconclusive, or skip.
6. Save fixtures, generator seed/version, transcript, raw and normalized results, first differing offset/checkpoint and a replay command.

Before trusting results, run reference-versus-itself and candidate-versus-itself repeatedly. Deliberately inject a missing line, duplicate event, changed file byte, terminal attribute and negotiation reply into comparator fixtures: every injection must fail the appropriate comparison. Missing completion markers and empty transcripts must fail closed.

## Equivalence rules

| Observation | Required comparison |
| --- | --- |
| Script results and diagnostics | Exact bytes and order within deterministic checkpoints; check multiplicity and completion |
| Network | Concatenated byte stream plus decoded protocol transitions; never compare TCP packet boundaries |
| Compressed traffic | Negotiation, decoded payload, stream completion and trailing bytes; compressed representation only when explicitly contractual |
| Files | Relative names, bytes, presence/absence; permissions when part of the command contract |
| Terminal | Raw control stream where contractual, plus screen cells, attributes, cursor and modes at checkpoints |
| Events | Counts, payloads, causal ordering and session identity |
| Timing | Declared deadline windows and causal ordering; elapsed runtime is a separate performance signal |
| Process | Success/failure, signal, timeout and cleanup behavior |

Normalize only declared volatile fields: temporary root, assigned port, identified timestamp or random startup banner. Keep raw evidence. Do not globally strip ANSI, whitespace, CR, diagnostics or sort output: these can be precisely the behavior under test. Test banners separately. Reject unexpected text outside explicitly excluded regions. If randomness cannot be seeded identically, test its documented invariants separately rather than suppress arbitrary differences.

## Feature inventory and edge cases

Generate the inventory from the pinned command/subcommand, event, configuration and Telnet tables, then reconcile help and the port manifest. Every entry must map to tests or an explicit gap. For each feature require normal, empty/missing, invalid, boundary, lifecycle and interaction cases where applicable. Derive actual buffer limits from source; test N-1, N, N+1 rather than guessed constants.

| Area | High-value scenarios |
| --- | --- |
| Parsing/substitution | Nested and unmatched braces, escaped separators, empty versus absent arguments, multiline input, substitution depth/order, recursive aliases, unknown/abbreviated commands, trailing escape and EOF |
| Variables/lists/classes | Nested keys, numeric-looking keys, insertion/display order, wildcard deletion, zero/negative/range indices, duplicate keys, empty tables, delete while iterating, class destruction callbacks, session isolation |
| Math/format/strings | Precedence, signed boundaries, division by zero diagnostics, floating formatting, malformed width/precision, missing variadic arguments, large values, bytes versus character/display width |
| Regex/triggers | Raw versus stripped input, case folding, capture-budget boundaries, empty matches, multiline prompts, priority ties, gag/substitute/highlight order, callback edits and recursive matches overwriting shared captures |
| Network/session | IPv4/IPv6, refusal, reconnect, half-close, immediate EOF, partial final line, backpressure, multiple sessions and disconnect during callbacks; established TLS library interoperability and certificate persistence |
| Telnet/compression | Escaped IAC, CR-NUL/CR-LF, every split of short negotiations, repeated/unknown options, incomplete SB, NAWS resize, supported MSDP/GMCP/environment options, MCCP start/end/tail, exact output-buffer fill, corrupt/truncated streams |
| Terminal/input | Real PTY input, arrow/function keys, history search, paste, UTF-8 split sequences, combining/wide/invalid text, ANSI/OSC, narrow windows, resize storms, split-screen redraw, mouse events and terminal restoration on exit/signals |
| Files/logging | Read/write round trips, append versus truncate, ANSI/plain/HTML modes as supported, flush before exit, failed open then retry, rename/reopen, long filenames, permissions and malformed persisted data |
| Mapper/path | Empty map, add/delete room and exit, cycles, unreachable paths, equal-cost routes, flags, stale references, undo, serialization/reload and malformed maps |
| Events/timers | Registration/removal within callback, one-shot cleanup, equal deadlines, cancellation, nested event suppression/restoration, disconnect while delayed work is pending |
| Chat/port/process | Two local clients, file transfer and interruption, reconnect, served Telnet negotiation, subprocess I/O and exit, history/config persistence, daemon attach/detach where supported |
| ABI/platform | Size/alignment/offsets across all distinct struct copies, signed char and integer conversions, varargs/null forwarding, termios and socket layouts on each supported target |

Prioritize interactions: compressed Unicode text → ANSI stripping → regex captures → action → variable mutation → log flush; class deletion inside a trigger; resize while a prompt and user input are partially displayed; EOF during compression with pending events.

## Generative and stateful testing

Use bounded grammar generation for valid scripts, then a separate malformed-input corpus. Generate ASTs so shrinking can remove statements, simplify expressions and reduce nesting without destroying the failure. Persist the actual minimized input; seeds alone are insufficient across generator versions.

Use a small independent state model for list operations, variable lifetime, class membership and event registration. Execute operation sequences against both clients and check state after each step. Preconditions should keep valid-operation tests valid; deliberately invalid transitions belong in their own cases. Hypothesis supports generation of stateful sequences and reduction to reproducible failures ([documentation](https://hypothesis.readthedocs.io/en/latest/stateful.html)).

Add metamorphic checks with explicit preconditions: save/reload preserves supported state; an invertible path followed by its inverse returns to its start; independent session operations do not alter each other; different transport chunking yields identical final decoded payload when prompt/timing semantics do not apply. Do not assume arbitrary whitespace, reordered commands or chunking preserves all TinTin behavior.

For transport boundaries, exhaust every split position of short protocol sequences and sample partitions of longer ones. TCP sleeps do not force read boundaries. A parser-level adapter that feeds exact chunks is required for deterministic boundary coverage; retain process-level tests to verify integration. Use readiness/acknowledgment barriers in network tests and distinguish timing-sensitive prompt behavior. Any fake-clock adapter should be optional and paired with real-clock integration tests.

Start fuzzing through bounded subprocess scenarios. Later add isolated parser/VT/Telnet entrypoints with explicit state reset for coverage-guided fuzzing. Instrument the C oracle with ASan/UBSan in a separate lane; compare normal builds too. Verify supported Zig instrumentation before claiming sanitizer coverage, and retain Debug/ReleaseSafe checks. Coverage-guided fuzzing expands a corpus by observed execution coverage, but instrumentation and resets must actually work ([LLVM documentation](https://llvm.org/docs/LibFuzzer.html)).

## Intentional differences and triage

Never use a broad expected-failure flag. Store an exception per minimized fixture with upstream commit, rationale, exact expected reference behavior, exact required Zig behavior, affected observations and review owner. Both sides must meet their separate expectations; an unexpected reference pass or candidate failure requires review. Packet-loss and log-recovery fixes should become the first entries, after reproduction against the pinned binary.

For a mismatch, first repeat each client independently, minimize the fixture, then distinguish port regression, upstream defect/undefined behavior, intentional fix, environmental mismatch or harness defect. A sanitizer failure in C invalidates it as an oracle for that case; do not reproduce memory corruption for parity. Add a specification/property assertion and retain evidence of the reference failure. Never auto-regenerate goldens from a failing candidate.

## CI and rollout

1. **Foundation:** pin/build C; parameterize executable paths; implement capture/comparison and artifacts; establish self-comparison stability; classify existing upstream differences. Completion: current portable scripts run against both, all mismatches explained.
2. **Core gate:** inventory commands and add deterministic script/file comparisons plus integration network transcripts. Completion: every migrated semantic change maps to a test or named gap, and full-output checks catch injected comparator faults.
3. **Interaction gate:** PTY, mapper, chat, multi-session and stateful generation with shrinking. Completion: prioritized features have lifecycle and boundary coverage and all failing cases replay from artifacts.
4. **Release qualification:** Linux and macOS with matched dependencies, Zig Debug/ReleaseSafe and production optimization, C sanitizer lane, bounded fuzz campaigns, longer timer/keepalive and resource-stability runs. Report unavailable combinations explicitly.

PR CI: existing validation, fixed deterministic corpus, all minimized regressions and a small fixed-seed generated budget. Nightly: broader generation, chunk partitions, PTY/platform jobs, sanitizers and corpus growth. Release: full matrix and reviewed coverage/gap report. Set time budgets after measuring the harness; a test-count target alone is not evidence of adequacy.

Release acceptance: no unexplained deterministic differences, crashes or hangs; every exception satisfies both specified outcomes; required jobs have no silent skips; all failures have replay artifacts; every command/subcommand/event has a coverage disposition; high-risk boundary and interaction cases pass. Report feature coverage, branch coverage where supported, distinct schedules/seeds, skips, flakes and divergences separately. Code coverage and elapsed fuzz time are supporting evidence, not proof of parity.

Suggested release wording: “Behaviorally equivalent to C f640973 for corpus X on environments Y, except reviewed differences Z; untested areas W.”

## Research basis

Differential testing uses disagreement as an oracle without requiring hand-authored expected output for every generated input; Csmith demonstrates this approach and the importance of avoiding undefined reference behavior ([Csmith](https://github.com/csmith-project/csmith)). It informs the methodology here, not the TinTin input generator.

The official feature overview confirms that parity includes terminal, scripting, network and external-process behavior, not just command return values ([TinTin++ features](https://tintin.sourceforge.io/features.php)). The pinned source remains authoritative for version-specific inventory.

Use the Telnet specification as an independent source for negotiation and NVT byte handling, alongside compatibility expectations from C ([RFC 854](https://datatracker.ietf.org/doc/html/rfc854)). Protocol conformance and upstream compatibility should be reported separately when they disagree.
