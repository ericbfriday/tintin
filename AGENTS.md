# TinTin++ Zigified Project Context

The `zigified` branch builds the TinTin++ command-line MUD client in Zig.
`master` follows [upstream TinTin++](https://github.com/scandum/tintin).
The behavioral reference is 2.02.62 at `f640973`. See COPYING for this fork's license.

## Getting started

Use Zig **0.16.x or 0.17.x** on PATH. Install a C compiler for configure,
pkg-config, PCRE2 (8-bit), zlib, zstd and GnuTLS development headers and libraries.
The tests also use Bash, Python 3.10+, OpenSSL, GNU timeout and loopback networking.
On Linux the interactive checks require a PTY, pidfds, iproute2, util-linux and
unprivileged user and network namespaces to isolate wildcard listeners.

On Ubuntu or Debian, install Zig separately and run

```bash
sudo apt-get install build-essential pkg-config libpcre2-dev zlib1g-dev libzstd-dev libgnutls28-dev python3 openssl coreutils iproute2 util-linux
```

On macOS, install the command line developer tools, then run

```bash
brew install pcre2 zlib zstd gnutls zig@0.16 coreutils pkgconf
export PATH="$(brew --prefix zig@0.16)/bin:$(brew --prefix coreutils)/libexec/gnubin:$PATH"
```

From the repository root of a fresh clone, select the port and build

```bash
git switch zigified
zig version
(cd src && ./configure)
zig build -j4
zig build test -j4
bash tests/run_tests.sh
./zig-out/bin/tt++ -H tests/smoke_test.tin </dev/null
```

Run `./zig-out/bin/tt++` interactively. Repeat configure when changing hosts
or system dependencies. The generated `src/config.h` is ignored by Git.

On WSL2 use an ext4 checkout outside `/mnt` so Zig can rename cache entries.
Remove Windows directories from PATH to avoid a WindowsApps pkg-config shim.
Keep the selected Zig installation in PATH.

## Validation

`tests/validate_migration.sh -j4` configures a missing header, builds and runs
the unit, black-box, loopback, packet and Linux interactive tests. Unset
`TT_BIN` first. Use these commands to repeat individual checks after building.

```bash
bash tests/run_tests.sh
python3 tests/scan_metadata.py
python3 tests/network_loopback.py
python3 tests/telopt_packets_test.py
python3 tests/client_runtime.py  # Linux only
```

The black-box suites check list expansion, substitution, hostname resolution,
file and log I/O, directory traversal and 2.02.62 behavior. The Python checks
exercise IPv4, IPv6, TLS, Telnet, MCCP2/4, EOF, input editing, split-screen
resize, chat, port and daemon attach. See [tests/parity/README.md](tests/parity/README.md)
for differential tests, additional dependencies and known upstream failures.

## Zig conversion and regeneration

All implementation objects come from Zig. `build.zig` runs `translate-c` on
`src/tintin.h`, `src/native.h` and `src/dict.h` for the selected target and
caches the generated bindings. This replaces the old checked-in binding files.
Both supported Zig versions use the same build steps. A normal build needs
no upstream checkout. The client links libc and system libraries.

To verify the committed inputs, export the pinned sources into scratch space.
This works with a single-branch clone and does not require a configured upstream remote.

```bash
pin=f640973a11e6012dfcb5d27d25cc876618ea7c00
git cat-file -e "$pin^{commit}" || git fetch --no-tags https://github.com/scandum/tintin.git "$pin"
ref=$(mktemp -d)
git archive "$pin" src | tar -x -C "$ref"
tools/gen.sh "$ref/src" --check
bash tests/generator_test.sh "$ref/src"
```

Run `tools/gen.sh "$ref/src" --out "$ref/preview"` to preview regeneration.
After reviewing upstream changes, omit `--out` to update the tracked headers,
validation data, version and port manifest in `src/`. Check the diff before
committing. The manifest records the upstream object list, a digest of those
C sources, Zig exports and shared structure names. A changed digest requires
a semantic review of the upstream diff. Regeneration alone cannot port function bodies.

* Maintain Zig implementations in place. The tree combines translated modules
  with handwritten code such as dict, list, math, memory, missing_sort, string
  and utils. Translation can omit macros, variadics and functions with goto.
  The missing_goto and missing_variadics modules implement those paths in Zig.
  Keep variadic wrappers in `src/variadics.zig` consistent with their exports.
* `tools/overlay/` preserves the fork's header preambles and script types.
  Apply additional ABI or prototype changes in `tools/gen.py` and rerun generation.
  Keep the terminal storage padding in sync with private translated struct copies.
  Use native header types for OS interfaces. The non-Darwin shim supplies
  symbols still referenced by the older translations.
* `zig build test` references each listed Zig export and on Linux compares
  shared struct sizes, alignments and field offsets against the translated
  header. Regenerate the manifest after changing exports. Keep `pub export fn`
  signatures, header prototypes and consuming extern declarations aligned.

## Project structure

* `src/` contains the Zig client and headers. The build links per-module objects.
* `tools/` maintains upstream inputs and the generated build and test inventory.
* `tests/` contains scripts, integration drivers and the behavioral parity harness.
* `docs/agents/migration-plan.md` records the port history and outstanding checks.
  `docs/agents/port-2.02.62.md` is the historical release manifest.
* `docs/` also contains user manuals. `mods/` contains upstream release notes.

## Architecture & Key Concepts

### Core Data Structures (`src/tintin.h`)

*   **`struct session`**: one MUD connection; linked list via `next`/`prev`.
*   **`struct listroot` / `struct listnode`**: the generic list backing aliases, actions, variables, etc.
*   **`struct tintin_data` (`gtd`)**: the global client state, defined in `main.zig`.

### Execution Flow

Entry point is `pub fn main` in `src/main.zig` (there is no `main.c`). After `init_tintin`, the file/`-e` command runs, then `mainloop()` in `src/update_a.zig` drives the pulse-based event loop (input, sessions, delays, tickers, chat, port).

## Common Terms

*   **Mud**: Multi-User Dungeon (the game server).
*   **Trigger/Action**: A script that runs automatically when specific text is received from the server.
*   **Alias**: A shortcut command defined by the user.
*   **Tick**: A periodic timer event.

## Agent skills

### Issue tracker

Issues and PRDs are tracked in GitHub Issues for this repo. See `docs/agents/issue-tracker.md`.

### Triage labels

This repo uses the default five-role triage label vocabulary. See `docs/agents/triage-labels.md`.

### Domain docs

This repo uses a single-context domain docs layout. See `docs/agents/domain.md`.
