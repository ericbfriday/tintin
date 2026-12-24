# Script interpretation A/B results

**2026-12-23 · Linux x86_64 · All 59 nightly script cases passed after the fixes.** The exact-output comparisons cover Zig Debug, ReleaseSafe and ReleaseFast against C at `f640973a11e6012dfcb5d27d25cc876618ea7c00`.

## Fixes and focused verification

- Alias argument forwarding still appends supplied arguments when substitution leaves a literal alias body unchanged. It warns only when that body ends in `;`, and the warning now matches the pinned C text. The last-byte check requires a nonempty body. [Alias expansion](../../src/trigger.zig#L8265)
- A terminal backslash encountered during escape substitution clears the newline flags and returns to the scanner's NUL handling. The unlabelled `continue` used to repeat the inner escape dispatch on the same NUL indefinitely. This fix covers `#read` and other callers of the shared substitution routine. [Escape substitution](../../src/substitute.zig#L9937)

The three original fixtures passed with two executions per side and zero raw or normalized differences. A separate Debug replay checked a semicolon-terminated alias called without arguments, a semicolon-terminated alias with an explicit placeholder, a trailing backslash on a line before another command, and a doubled backslash at EOF that prints a literal backslash.

## Script rerun

The [runner instructions](../../tests/parity/README.md#compare-script-interpretation) reproduce the comparisons. Every lane used `--suite scripts --nightly --strict --repeat 2`, with two executions per side. C lanes also used `--require-pin`. Both C binaries and source archives matched their recorded SHA-256 digests, and the archives matched a fresh export of the pinned commit. Candidates used Zig 0.16.0 and `-j4`, built from `d8596e3d2600e785d42683d930fe54a53cfaa9d6` with the two Zig source fixes.

| Comparison | Pass | Mismatch | Timeout |
| --- | ---: | ---: | ---: |
| C self | 59 | 0 | 0 |
| C ASan/UBSan self | 59 | 0 | 0 |
| Zig self, each of Debug, ReleaseSafe and ReleaseFast | 59 | 0 | 0 |
| C vs Zig, each of Debug, ReleaseSafe and ReleaseFast | 59 | 0 | 0 |
| C ASan/UBSan vs Zig Debug | 59 | 0 | 0 |

No script cases were skipped, excluded, approved, unstable or classified as crashes. The rerun evidence is under `zig-out/parity/script-fix.yTW7oTvu/`, including `focused/`, `boundaries-Debug/`, the nine `scripts-*` lanes and `provenance-check.log`. Each lane has a manifest, summary and per-case inputs, raw observations, assertions and replay commands. See the [behavioral parity report](behavioral-parity-results.md#script-repair-rerun) for the full corpus and gate results.

## Baseline before the fixes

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

The existing workflow selects every script case through `--gate` or `--nightly`. The local Linux gate passed 94/94 for C self and 91/94 for both Zig Debug self and C vs Zig Debug. Of the 39 script cases in that gate, 36 passed. The seven [previously documented upstream failures](behavioral-parity-results.md) remain separate audit cases. All seven passed their independent Zig Debug checks. The 28 Python harness tests and `tests/validate_migration.sh -j4` passed, including 14 Zig unit and ABI checks. The regenerated inventory marks 111 entries partially covered and 909 as gaps.

## Scope

The script comparisons exercise the supplied headless programs on Linux x86_64. Arbitrary scripts, larger nesting depths, interactive script input and other operating systems remain outside this verification.
