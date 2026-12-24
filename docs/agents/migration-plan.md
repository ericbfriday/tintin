# Zig Migration Plan — execution slices and waves

The implementation port is complete. Sections 1–4 record the original plan.
For current build instructions use [AGENTS.md](../../AGENTS.md). Chunk numbering and per-chunk
detail live in `docs/agents/port-2.02.62.md` (the 2.02.62 port manifest); this
file covers how the work is sliced across parallel agents, the merge protocol,
and the progress log.

## 1. State as of 2026-12-22 (commit 156c157)

* 69 Zig modules (raw `translate-c` output, C ABI between modules: `pub export fn` /
  `extern`), 3 C files left in `src/` (3,193 lines):
  `missing_variadics.c` (20 fns: 17 variadic + `get_regex_range`, `parse_script`,
  `searchgrid_find`, `searchgrid_walk`), `missing_goto.c` (5 fns, 10 simple gotos:
  `goto end/eof/start`), `darwin_shim.c` (`__error`, `__tolower`, `__toupper`,
  `__maskrune`; referenced by 57 translate-c modules, no `#ifdef` gate).
* Toolchain: builds, `zig build test`, and all 5 black-box suites are green on
  **Zig 0.17.1 / glibc 2.44** (156c157). Zig 0.16.0 still compiles all modules.
* Upstream: fork point 010881e (2.02.61). Manifest base a4710ab; **upstream/master is
  now f640973** (12 commits past a4710ab, 18 files / +210 −103 in `src/`).
  Notably `struct ttre_data` is now passed **by pointer** (`check_one_regex`,
  `check_all_*`), superseding the by-value design in the manifest §chunk 3.
  **All chunk work targets `upstream/master` (f640973), not a4710ab.**
* Manifest progress: chunk 1 (ABI headers, struct mirrors, zstd gate) done.

## 2. Definition of done

1. No `.c` files in `src/` (shims included) — `build.zig` compiles zero C sources.
2. Upstream parity: `git diff <fork>..upstream/master -- src/*.c` has no unported
   semantic change (license-header churn excluded).
3. `zig build`, `zig build test`, `bash tests/run_tests.sh` green on the project toolchain, Zig 0.16.x.
4. `AGENTS.md` "Remaining C / Remaining work" reflects the end state.

Idiomatic refactoring of the translate-c output (1.3M lines) is **out of scope**
here; it stays a separate incremental program per the conversion strategy.

## 3. Slicing rationale

The tree is a set of independent translation units glued by a C ABI, so every
slice must land **link-green on its own** (caller and callee modules updated in
the same commit). That makes the manifest's chunk boundaries the natural work
units: each chunk is self-contained once its prerequisites (chunk 1 ABI, and
chunk 2/6 for chunk 3) have landed.

Parallelism is bounded by **file overlap**, not by dependencies alone. Mapping the
chunks onto Zig files:

| Slice | Primary files | Overlaps with |
|---|---|---|
| Chunk 2 PCRE2 match_data | regex.zig, main.zig, missing_regex.zig | — |
| Chunk 4 MCCP4/telopt | mccp.zig, telopt_client/server.zig, session.zig, port.zig, msdp.zig, tables.zig (1 entry) | tables.zig |
| Chunk 6 skip_arg_* | parse.zig, tables.zig (suggestion_table), net.zig (−detect_prompt), help.zig | tables.zig, net.zig |
| Chunk 7 vt102 fast-paths | vt102_a/b.zig, text.zig, buffer.zig, net.zig (readmud), log.zig | net.zig |
| Chunk 8 leak/OOB | mapper.zig, history.zig, scan.zig, variable.zig | — |
| Port C→Zig | new darwin_shim.zig, missing_goto.zig, missing_variadics.zig; build.zig | build.zig |
| Chunk 3 mask engine | regex.zig, trigger.zig, data.zig, tables.zig, cursor.zig, parse.zig, text.zig | needs 2+6 |
| Chunk 5 line/log/ignore | line.zig, log.zig, update_a.zig, main.zig, text.zig, event.zig, substitute.zig | needs 3 |
| Chunk 9 tables/help/banner | tables.zig, help.zig, banner.zig, misc.zig | needs 3+6; disjoint from 5 |
| Chunk 10 mop-up | sweeps everything | last |

Overlaps inside wave 1 are in disjoint hunks (different tables / functions), so a
3-way merge resolves them; `build.zig` entries added by the port slices conflict
textually and are resolved by hand at merge.

## 4. Waves

```
Wave 1 (parallel, 7 worktrees)
  A1 chunk 2   A2 chunk 6   A3 chunk 7   A4 chunk 4   A5 chunk 8
  A6 port missing_variadics.c      A7 port missing_goto.c + darwin_shim.c
Wave 2 (after A1+A2 merged)        B1 chunk 3  (target upstream/master, ttre by pointer)
Wave 3 (after B1, parallel)        C1 chunk 5   C2 chunk 9
Wave 4 (after all)                 D1 chunk 10 + reconcile a4710ab..upstream/master drift
Wave 5                             review agent + docs
```

### Agent contract (every slice)

* Worktree has no `src/config.h`: run `cd src && ./configure` once before building.
* Zig on PATH is 0.17.1. Build with `zig build -j4` (several agents share the box);
  verify with `zig build test -j4` and `bash tests/run_tests.sh`. All three green
  before commit.
* Semantic source is `upstream/master`: `git show upstream/master:src/<file>.c`,
  `git diff 010881e..upstream/master -- src/<file>.c`. Never adopt license-header
  churn or `configure.ac`.
* Do not change struct layouts or move `zig_abi_pad_*` (chunk 1 froze them). New or
  renamed C-ABI functions: prototype in `src/tintin.h`, `extern` declarations in the
  consuming modules updated in the same commit. New C-ABI variadics: forwarding
  wrapper in `src/variadics.zig` + the module-local wrapper pattern.
* Match the surrounding style: raw translate-c modules stay translate-c style.
  No refactors beyond the slice.
* One commit on the worktree branch: `port(2.02.62): chunk N - <summary>` or
  `port: <file>.c -> <file>.zig`. Do not push.
* Report: files changed, verification output, anything deliberately skipped and why.

### Merge protocol (orchestrator)

After each slice completes: `git merge --no-ff <worktree-branch>` into `zigified`,
resolve conflicts (build.zig, tintin.h prototype blocks), rebuild + rerun all three
checks, then launch the next dependent wave. After waves touching struct mirrors
re-run the offsetof audit described in the manifest.

## 5. Progress log

* 2026-12-22 — 156c157: 0.17.1 + glibc 2.44 build fixed; baseline green. Plan written.
* Wave 1 complete (zigified e49f3c8), all merged link-green with the suites passing:
  * chunk 6 (skip_arg_* parser, suggestion_table, detect_prompt) — 0077a28
  * chunk 7 (vt102/text fast-paths, puts_stdout, lazy strip) — d6f07c1
  * `missing_variadics.c` → `missing_variadics.zig` — c8d0c2c
  * `missing_goto.c` → `missing_goto.zig`, `darwin_shim.c` → `darwin_shim.zig` — eb685da.
    **`src/` now has zero C files; build.zig compiles no C.** The Darwin shim's
    constructor entry lives in `.preinit_array` (ELF-only); the shim is still built
    unconditionally, so a macOS link needs checking (gate the module on non-Darwin).
  * chunk 2 (PCRE2 shared match_data, regex rename wave) — 0b2dbc7
  * chunk 8 (leak/OOB fixes) — 83a43cd
  * chunk 4 (MCCP4/zstd, telopt rework, msdp per-conn init) — e49f3c8
* Operational notes: the provider rate-limits at ~7 concurrent agents (429) and
  children stop at 100 requests per turn — cap concurrency at 4 and tell children
  to batch tool calls; resume a stopped child with a thread message rather than
  restarting (its worktree keeps the uncommitted work).

### Recovery and integration on Zig 0.16.0

* Wave 2 merged as `e6fc402`. Chunk 3 uses the pointer-based trigger mask API
  from `f640973`.
* `e150777` fixes Zig 0.16 array indexing through C pointers. On Linux the
  executable and test runner use LLVM with LLD to avoid the linker crash.
* `f95465e` integrates the first part of chunk 9, including the event table,
  `init_events` and command sort validation.
* `f5cac6d` raises the soft stack limit within the hard limit, sizes the
  startup argument buffer from argv, routes input through `puts_stdout` and
  excludes the ELF shim on Darwin. Linux smoke probes passed with 110 extra
  arguments and with one 52,000-byte argument. macOS remains untested.
* `06477b5` completes chunk 5. The new test covers per-list ignore masks,
  restoration, event suppression and flushing on the next pulse.
* `f144a23` ports the math changes and fixes the malformed `%64` format loop.
  Upstream pattern comparison uses `"abc" == "%*b%*"`. The previously reported
  `=~` and `!~` examples use unsupported syntax.
* At `f144a23`, `zig build`, `zig build test` and all ten scripts in
  `bash tests/run_tests.sh` pass on Linux with Zig 0.16.0.
* `3570d4f` merges chat cleanup, TCP keepalive tuning and TLS changes. The
  connection code now uses the target libc address layout and socket flags.
  Existing certificate files keep their old names. New files use the upstream
  naming convention. The Zig 0.16.0 build, compile/link tests and ten scripts
  passed on Linux. The standalone `python3 tests/network_loopback.py` test
  also passed for IPv4, IPv6, TLS and legacy certificate lookup. It needs
  Python 3 and OpenSSL and uses only local listeners and a temporary home.
  Chat transfers and keepalive timing still lack runtime coverage.

* `5cadd27` completes chunk 9 and restores the loop, list range, map legend,
  formatting and highlight behavior exercised by the upstream validator.
  `tt++ -H -l validate` reports zero failures on Linux. The validator uses
  a local `validate.h` if present and otherwise uses the bundled copy. Run it
  in a trusted directory because the validator is an executable TinTin script.
  `tests/validate.sh` runs both paths, checks pack/unpack and rejects malformed
  headers. All eleven suites and the loopback tests pass on Zig 0.16.0.
  The width of the interactive regex demo still needs comparison on a real terminal.

* `9e57931` ports the nested variable API and class lifecycle changes. Keep
  the bounded range parser and avoid recreating a removed class during
  destruction. The regression checks that CLASS DESTROYED fires once.
* `59de7c6` replaces old scratch buffer lengths with shared constants after
  the stack limit change. `efe8b0e` and `c82f0cb` merge the event, OSC,
  shell flush, diagnostic and formatting changes. The existing input_printf
  already matches the target's echo and redraw checks.
* `e544334` adds a 90,000-byte variable round trip and a Linux ABI check to
  `zig build test`. The latter compares size, alignment and field offsets
  against tintin.h for the nine manifest structs in the test runner's modules.
  All 15 black-box suites and the IPv4, IPv6 and TLS checks passed on Linux
  with Zig 0.16.0.

* `cb8773f` centralizes the client version and fixes two stale runtime
  strings in the startup banner and Telnet NEW-ENVIRON. The unit tests
  check the version against tintin.h.
* `62b8ce8` fixes the audit findings for broken loop cleanup, ROOMFLAG PATH
  and adjacent stale map exits. The malformed map test exposed a second
  issue in the variadic bridge. It now preserves null results. The test
  requires both diagnostics, the next script command and a successful exit.
  All 14 unit tests, 15 black-box suites and loopback checks pass on Linux.

* `3f16278` integrates the Telnet parser, MCCP2 retry, NEW-ENVIRON, MSDP
  and EOF fixes. Follow-up changes preserve bytes across split compression
  markers and stream endings and handle exact output buffer fills for
  zlib and Zstandard. These intentionally correct upstream packet loss.
  Run `python3 tests/telopt_packets_test.py` separately after building.
  All 14 local packet tests passed alongside the unit, script and TLS tests.

* `c666bf3` fixes scrollback compaction and requires a live stream before
  reusing a cached log filename. This prevents a crash after a failed open
  or log move, including a case still present upstream. The tests check
  surviving lines and the contents of immediate and next-line logs in both
  normal and verbatim modes. All 17 script suites, 14 unit tests, 14 packet
  tests and IPv4, IPv6 and TLS checks passed on Linux with Zig 0.16.0.

* `a02575e` integrates LIST TABULATE, ADD without a value, and variable
  display and parsing changes. The tests use LINE VERBOSE to check that
  a single argument preserves its original key order in the confirmation
  and multiple arguments display the merged table. The OSC R handling in
  vt102_a.zig already matches both upstream branches of the parser.

### Earlier verification status

All issues identified by the independent review against `f640973` have
been addressed. On Linux with Zig 0.16.0 the build, 14 unit tests including
the ABI check, 18 script suites including upstream validation, 14 packet
tests, and IPv4, IPv6 and TLS loopback checks passed. No C implementation
files remain under src. The Zig modules still use the C ABI and system
libraries.

The test results do not establish exhaustive behavioral parity. Interactive
terminal behavior, chat transfers, keepalive timing and macOS remain
unverified.

### 2026-12-23 — Issue closeout

The fork's master and the Zig reference now agree on upstream `f640973`.
The build translates host, dictionary and TinTin++ headers in the Zig cache.
The upstream check regenerates the headers with local overlays, validator,
version and port manifest. It records upstream implementation changes for
manual review. See the [regeneration procedure](../../AGENTS.md#zig-conversion-and-regeneration).

The build no longer depends on `@cImport`. Zig 0.17 caught an extra
list index when reading the OSC command information flag. A PTY test turns
on command diagnostics and checks the report. The indentation buffer uses
a sentinel array initialized with `@splat`. A unit test exercises empty and
mixed argument tuples through the variadic promotion bridge on both compiler
series. The Linux compatibility job runs alongside the 0.16 parity matrix.

The directory scan now uses the host's scandir and stat types. On Linux the
older layout removed the first two characters of names and read unrelated
bytes for file size. The metadata regression compares file type, size,
mode and modification time with the filesystem for a listing and a single
file. These observations also passed against the upstream client.

The Linux PTY tests uncovered Darwin socket constants and OS structure
layouts in the port and daemon paths. These now use host bindings.
The daemon gives an idle peer two seconds to answer attach and closes the
previous viewer's socket on takeover. The previous code passed a file
descriptor to kill as a process ID. Port calls resolve hostnames with the
native address layout and stop on a read timeout. Tests cover both directions
of chat and port traffic, daemon detach, list, attach, takeover and shutdown,
plus line editing and split-screen resize. The interactive tests isolate
wildcard listeners in a loopback-only network namespace.

The complete migration runner passed on Linux x86_64 with Zig 0.16.0,
0.17.0 and 0.17.1 at `f5cd7ec`. See the [verification report](../testing/behavioral-parity-results.md#zig-compatibility-and-runtime-checks)
for suite counts and comparison scope. The manual checks below remain useful
for real terminals, timing and platform-specific behavior.

### Validation checklist

From the repository root, put Zig 0.16.x or 0.17.x on PATH and install the native
dependencies in AGENTS.md. The full run also needs Python 3, OpenSSL,
GNU timeout and access to IPv4 and IPv6 loopback. Linux also needs iproute2, util-linux, pidfds and unprivileged namespaces. The runner generates
src/config.h if missing. It forwards the job limit to both Zig builds.

```bash
git status --short --branch
git rev-parse HEAD
tests/validate_migration.sh -j4
```

Record the commit, host OS, architecture, compiler version and any failing
test output. Compare behavior against upstream commit `f640973` using the
same inputs. The packet handling and log recovery fixes documented above
intentionally differ from upstream.

- [ ] In a real terminal, compare the regex demo width, resize the window
  and check input redraw and history search. Verify that quitting restores
  normal echo and cursor behavior.
- [ ] Use two local chat clients with separate temporary directories.
  Transfer a file, compare the bytes, then interrupt a second transfer
  and verify that both clients can still process commands.
- [ ] On a controlled idle connection, check for the first TCP keepalive
  after 300 seconds. With replies suppressed in an isolated test network,
  check the configured five probes at 10-second intervals.
- [ ] On macOS, run the automated checks and interactive smoke test.
  GNU coreutils provides timeout. The automated ABI comparison is Linux-only.
