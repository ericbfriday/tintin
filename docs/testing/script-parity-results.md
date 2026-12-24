# Script interpretation A/B results

**2026-12-23 · Linux x86_64 · 116/116 nightly scripts passed in all 11 comparisons.** The [full corpus](behavioral-parity-results.md#expanded-script-coverage) still has seven upstream failures outside scripting.

## Expanded script coverage

The [runner instructions](../../tests/parity/README.md#compare-script-interpretation) reproduce the suite. It keeps the original 59 nightly scripts unchanged and adds 33 fixed programs plus 24 generated programs. All 68 fixed programs run in the gate with four seeds per model, for 76 scripts. Nightly runs use 24 seeds per model.

- Arguments and aliases cover omitted and empty inputs, nested braces, whitespace, escaped separators, two-digit and escaped placeholders, forwarding through a redefined alias, and overlapping patterns with changed priorities.
- Functions and captures cover recursive locals, empty returns, nested calls with side effects, repeated capture destinations, delayed expansion inside a nested match, and successive replacements.
- Loops include singleton, empty, descending and zero-crossing ranges, with inner and outer control transfers across `#loop`, `#foreach` and `#parse`. List and variable cases check signed and missing indices, reverse ranges, mutations, numeric and case-sensitive keys, index values, and stable row ordering.
- File reads check mixed LF/CRLF, isolated CR, nested comments, braced literal comments, multiline folding, missing semicolons, invalid first bytes and final commands without newlines. Both a backslash before another line and a doubled backslash at EOF are required.
- The new calls model writes to a three-element list through a direct alias, a forwarding alias or a function. Every write compares the full ordered list with an independent Python model. Its 576 checkpoints join the existing 576 loop checkpoints per nightly execution. All 27 combinations of three invocation paths and nine argument spellings occur in the nightly seeds.

### Reproduced differences and repairs

The initial 31-case probe passed both C self-comparisons. Debug had eight mismatches. The completed 116-case selection against the saved pre-fix Debug binary produced 107 passes, eight mismatches and one timeout. The selections differ and the original `#replace` result depended on memory layout. Both observations are retained.

| Regression cases | Pinned behavior and Zig change |
| --- | --- |
| `script-replace-captures`, `script-replace-boundaries` | [Replacement](../../src/variable.zig#L8092) checks the first byte of the full match. Zig previously read a byte of the pointer. In the first probe both attempts left `abc axc ayyc` unchanged. In the expanded baseline the same binary replaced all three captures but timed out twice on the empty match `^`. The corrected loop stops on an empty match, respects the start anchor and expands captures before variables and functions. |
| `script-list-renumber`, `script-list-table`, `script-list-stable` | [ORDER and SORT](../../src/list.zig#L856) now reject unindexed nested rows, sort whole nodes with the existing numeric or string comparator and renumber keys from one. The tests verify unchanged rejected rows, key replacement, nested payloads and stable ties. |
| `script-regexp-syntax` | The [tokenizer](../../src/tokenize.zig#L8719) prints the pinned `#REGEX` syntax for both an absent and an empty body. |
| `script-alias-bounds`, `script-button-bounds`, `script-delay-name` | [Aliases](../../src/trigger.zig#L8924) and [buttons](../../src/trigger.zig#L8977) warn for supplied priorities below 1 or at least 10. [Named delays](../../src/trigger.zig#L8034) warn on numeric names. |
| `script-highlight-case` | [Color lookup](../../src/substitute.zig#L8388) warns on a case-insensitive fallback and retains the upstream one-hour warning interval. The test checks a single warning for two immediate fallbacks and both rendered colors. It does not wait for the interval to expire. |

### Verification

Zig 0.16.0 built Debug, ReleaseSafe and ReleaseFast with `-j4` from `a67e4af` plus these changes. Normal and ASan/UBSan C binaries matched their recorded hashes. Both source archives matched a fresh export of `f640973a11e6012dfcb5d27d25cc876618ea7c00`. The focused selection of 33 fixed programs and one calls seed passed C self, sanitized C self and C vs Debug.

Every expanded comparison used `--suite scripts --strict --nightly --repeat 2` and both C references used `--require-pin`. Each lane passed 116/116, including C self, sanitized C self, and each Zig build against itself and both C builds. The script runs had no raw or normalized differences, failed assertions, sanitizer errors, skips, exclusions, approvals, instability, crashes or timeouts. They verify these bounded headless inputs on Linux. They do not establish general interpreter equivalence.

Local evidence is under `zig-out/parity/script-edges.5nCsUN33/`. The original `probe-diff` manifest identifies the pre-fix Debug binary now saved in `Before-build/`. The `before-expanded` run uses that same binary hash with the final fixtures. Its checkout hashes describe the later working tree. The `verified-focus-*` and `scripts-*` directories hold the repaired comparisons, including raw attempts, fixture inputs, first differences, assertions and replay commands. Use `verify.sh`, `provenance.log` and `verified.log` for commands and checks.

## Earlier alias and escape fixes

- Alias argument forwarding still appends supplied arguments when substitution leaves a literal alias body unchanged. It warns only when that body ends in `;`, and the warning now matches the pinned C text. The last-byte check requires a nonempty body. [Alias expansion](../../src/trigger.zig#L8272)
- A terminal backslash encountered during escape substitution clears the newline flags and returns to the scanner's NUL handling. The unlabelled `continue` used to repeat the inner escape dispatch on the same NUL indefinitely. This fix covers `#read` and other callers of the shared substitution routine. [Escape substitution](../../src/substitute.zig#L9945)

The three original fixtures passed with two executions per side and zero raw or normalized differences. A separate Debug replay checked a semicolon-terminated alias called without arguments, a semicolon-terminated alias with an explicit placeholder, a trailing backslash on a line before another command, and a doubled backslash at EOF that prints a literal backslash.

### Earlier 59-script rerun

The earlier run used the 59-script corpus at `a67e4af`. Every lane used `--suite scripts --nightly --strict --repeat 2`, with two executions per side. C lanes also used `--require-pin`. Both C binaries and source archives matched their recorded SHA-256 digests, and the archives matched a fresh export of the pinned commit. Candidates used Zig 0.16.0 and `-j4`, built from `d8596e3d2600e785d42683d930fe54a53cfaa9d6` with the two Zig source fixes.

| Comparison | Pass | Mismatch | Timeout |
| --- | ---: | ---: | ---: |
| C self | 59 | 0 | 0 |
| C ASan/UBSan self | 59 | 0 | 0 |
| Zig self, each of Debug, ReleaseSafe and ReleaseFast | 59 | 0 | 0 |
| C vs Zig, each of Debug, ReleaseSafe and ReleaseFast | 59 | 0 | 0 |
| C ASan/UBSan vs Zig Debug | 59 | 0 | 0 |

No script cases were skipped, excluded, approved, unstable or classified as crashes. The rerun evidence is under `zig-out/parity/script-fix.yTW7oTvu/`, including `focused/`, `boundaries-Debug/`, the nine `scripts-*` lanes and `provenance-check.log`. Each lane has a manifest, summary and per-case inputs, raw observations, assertions and replay commands. See the [behavioral parity report](behavioral-parity-results.md#script-repair-rerun) for the full corpus and gate results.

### Baseline before the alias and escape fixes

Zig passed 56 of 59 nightly script cases. It printed two different alias diagnostics and timed out reading a final backslash. All three failures repeated in Debug, ReleaseSafe and ReleaseFast. The original assertions remain required in the PR gate.

The baseline used the same source pin and Zig revision before the two fixes. The strict nightly selection and repetition count were identical to the rerun.

| Comparison | Pass | Mismatch | Timeout |
| --- | ---: | ---: | ---: |
| C self | 59 | 0 | 0 |
| C ASan/UBSan self | 59 | 0 | 0 |
| Zig self, each of three builds | 56 | 2 | 1 |
| C vs Zig, each of three builds | 56 | 2 | 1 |
| C ASan/UBSan vs Zig Debug | 56 | 2 | 1 |

No script cases were skipped, excluded, approved, unstable or classified as crashes. The Zig self-comparisons repeated the same output but failed independent expectations. Raw and normalized differences were identical throughout. All 24 generated programs passed, covering 576 loop checkpoints per nightly execution. The remaining 35 programs exercised fixed syntax, substitutions, state, captures, control flow, math, file reads and diagnostics.

### Minimal reproductions

The corresponding fixed cases add a completion marker and `#end`. Offsets below count bytes from zero, including the terminal setup sequence.

- **`script-alias-forward`** defines `#alias a {#showme}` and calls `a x`. Both print `x`. Zig first prints a warning about missing argument placeholders. Stdout differs at byte 71.
- **`script-alias-trailing`** defines `#alias a {#nop;}` and calls `a #showme x`. Both print `x`. C's warning includes `ENDS WITH ';'`. The baseline Zig emits the generic warning. Stdout differs at byte 110. In the pinned C source, `src/trigger.c` lines 281–291 condition the warning on the trailing semicolon.
- **`script-read-escape-eof`** runs `#read {part.tin}` with exactly ten input bytes, hex `23 73 68 6f 77 6d 65 20 78 5c`. C prints `x`, reaches the marker and exits 0. The baseline Zig emits no captured stdout before the six-second deadline. The driver terminates it, accounting for exit status −9.

Local artifacts are under `zig-out/parity/scripts-d8596e3/`. Each of `Debug-diff`, `ReleaseSafe-diff` and `ReleaseFast-diff` contains a manifest, summary and per-ID inputs, assertions, raw observations and replay commands. Replaying all three failures in `Debug-diff` produced byte-identical `result.json` files. For a fresh run, append `--case` and any of the IDs above to the README command.

### Baseline gate

The workflow selected every script case through `--gate` or `--nightly`. The local Linux gate passed 94/94 for C self and 91/94 for both Zig Debug self and C vs Zig Debug. Of the 39 script cases in that gate, 36 passed. The seven [previously documented upstream failures](behavioral-parity-results.md) remain separate audit cases. All seven passed their independent Zig Debug checks. The 28 Python harness tests and `tests/validate_migration.sh -j4` passed, including 14 Zig unit and ABI checks. The regenerated inventory marks 111 entries partially covered and 909 as gaps.

## Scope

The script comparisons exercise the supplied headless programs on Linux x86_64. Arbitrary scripts, larger nesting depths, interactive script input and other operating systems remain outside this verification.
