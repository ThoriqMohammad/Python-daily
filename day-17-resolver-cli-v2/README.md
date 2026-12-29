# Day 17 — resolver_cli_v2

**CLI v2**, refactored to use Day 16's `pool_loader` module.
Same subcommands as Day 15 (`resolve`, `diff`, `simulate`,
`pin`), plus a new `load-pool` subcommand for inspecting a
pool without resolving. The `--pool` flag now accepts text,
JSON, or a directory — auto-detected by `load_pool`.

## Build and run

```
pip install pytest
cd day-17-resolver-cli-v2
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

### CLI usage

```
python resolver_cli_v2.py resolve --root app --pool pool.txt
python resolver_cli_v2.py resolve --root app --pool pool.json
python resolver_cli_v2.py resolve --root app --pool pool/
python resolver_cli_v2.py load-pool pool.txt
python resolver_cli_v2.py diff old.json new.json
python resolver_cli_v2.py simulate lock.json pool.txt
python resolver_cli_v2.py pin lock.json lib 1.0
```

## How it works

### What changed from Day 15

Day 15's CLI had an inline `_load_pool` function that only
handled the text-block format. Day 17 replaces it with
`load_pool` from Day 16, which supports:

- **Text-block format** (`pool.txt`)
- **JSON format** (`pool.json`)
- **Directory of metadata files** (`pool/`)
- **Duplicate detection** (same `(name, version)` twice
  → error)
- **Source-aware errors** (which file/block/item failed)

The CLI's `--pool` flag can now take any of the three
formats. The loader auto-detects (directory → load from
directory; file starting with `[` → JSON; otherwise →
text-block).

### New: `load-pool` subcommand

```
$ python resolver_cli_v2.py load-pool pool.txt
Loaded 2 packages (3 versions) from pool.txt

  app: 1.0
  lib: 1.0, 2.0
```

This loads the pool (validating its format, checking for
duplicates) and prints a summary. Useful for:

- **Validating a pool file** before resolving ("is this
  file well-formed?").
- **Inspecting available versions** without running a
  resolution.
- **Debugging** ("why does resolution say 'lib not found'?
  Let me check the pool.").

### `resolve` with multiple formats

```
# Text-block format
$ python resolver_cli_v2.py resolve --root app --pool pool.txt
Resolved 2 packages:
  1. lib 2.0
  2. app 1.0

# JSON format (same result)
$ python resolver_cli_v2.py resolve --root app --pool pool.json
Resolved 2 packages:
  1. lib 2.0
  2. app 1.0

# Directory of metadata files (same result)
$ python resolver_cli_v2.py resolve --root app --pool pool/
Resolved 2 packages:
  1. lib 2.0
  2. app 1.0
```

The format is transparent — the loader handles it, the
resolver sees the same `pool` dict regardless.

### Error handling

The loader raises `PoolLoadError` with source/location
info. The CLI catches and prints it:

```
$ python resolver_cli_v2.py resolve --root app --pool invalid.txt
Error loading pool: block 1 in invalid.txt: missing 'version' field
```

Compare to Day 15's generic error (which was a
`MetadataError` wrapped in the CLI's own `_load_pool`
try/except). Day 17's errors include the source and
location (block number, item index, file path).

### `simulate` and `pin`

Both use `load_pool` for the pool (when needed) and
`read_lockfile` for the lockfile. Same behavior as Day 15,
but with the format-flexible loader.

`pin` doesn't need a pool (it modifies the lockfile
directly). `simulate` does (to check that the locked
versions exist in the pool).

## Tests

`pytest -v` runs 8 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_load_text` | `load-pool` on text format |
| `test_load_json` | `load-pool` on JSON format |
| `test_load_directory` | `load-pool` on directory |
| `test_load_nonexistent` | Error handling for missing path |
| `test_resolve_text` | `resolve` with text-block pool |
| `test_resolve_json` | `resolve` with JSON pool |
| `test_resolve_directory` | `resolve` with directory pool |
| `test_simulate_clean` | `simulate` with text pool |
| `test_diff_identical` | `diff` of identical lockfiles |
| `test_pin_changes_version` | `pin` modifies lockfile |

The three `test_resolve_*` tests verify that the CLI
produces the **same** resolution regardless of pool format.
The loader is format-agnostic; the resolver sees the
same dict.

## Implementation notes

- **The CLI is a thin wrapper over the library.** All
  logic is in `load_pool`, `resolve_with_preference`,
  `write_lockfile`, `compute_diff`, `simulate_install`,
  etc. The CLI just parses args, calls the library,
  and prints results. This is standard: CLIs should
  delegate to the library, not reimplement.

- **The `--pool` flag description** says "pool file or
  directory (auto-detected format)". The auto-detection
  is in `load_pool` (Day 16). The CLI doesn't need to
  know which format; it passes the path to the loader.

- **`load-pool` exits 0 on success, 1 on error.** The
  `format_pool_summary` output goes to stdout; errors go
  to stderr. Standard CLI convention.

- **The CLI doesn't validate that the `--root` package
  exists in the pool before resolving.** It calls
  `resolve_with_preference`, which raises
  `ResolutionError` if the root is missing. The CLI
  catches and prints the error. A pre-check would give
  a cleaner message ("root not in pool") but the
  resolution error is already informative.

- **`pin` doesn't use the loader** (it modifies the
  lockfile directly). If the lockfile references packages
  not in the pool, `pin` doesn't care — it just changes
  the version in the lockfile. A subsequent `simulate`
  would flag missing versions.

- **No `--pool` for `pin`.** The pin command doesn't
  need a pool because it doesn't re-resolve. It only
  changes the lockfile's version strings. This is
  a simplification (see Day 15's README for why
  "pin" here is more like "edit the lockfile" than
  "pin in the resolver sense").

- **`simulate` needs both lockfile and pool.** The
  lockfile provides the "what to install", the pool
  provides the "what's available". The simulation
  compares them. If the pool is in a different format
  (JSON vs. text vs. directory), the loader handles
  it transparently.

- **The `resolve` subcommand's exit code is 0 even if
  resolution succeeds but produces a suboptimal result.**
  "Suboptimal" isn't a concept in this resolver —
  there's no "better" choice among valid resolutions
  (the preference determines which version is chosen,
  but any valid resolution is a success). If you want
  to flag "this resolution is not the highest possible",
  that's a different feature (not implemented).

- **No `--json` output flag.** The CLI prints
  human-readable text. For programmatic consumption,
  `--json` would output JSON (e.g., the resolution as
  a JSON object). Not implemented.

- **The `load-pool` command prints to stdout** (the
  summary) and errors to stderr. If stdout is
  redirected (`load-pool pool.txt > summary.txt`),
  errors still go to the terminal. Standard behavior.

- **No logging.** The CLI is silent on success except
  for the summary output. No `--verbose` or `--debug`
  flags. A production CLI would add these.

- **The CLI's `argparse` setup is identical to Day 15's,
  plus the `load-pool` subcommand.** The only significant
  change is that `_cmd_resolve`, `_cmd_simulate` use
  `load_pool` (Day 16) instead of the inline
  `_load_pool` (Day 15). The rest is unchanged.

- **The `_cmd_resolve` handles `PoolLoadError` separately
  from `ResolutionError`/`CycleError`.** Pool errors
  (malformed file) print "Error loading pool: <msg>"
  and return 1. Resolution errors (no satisfying
  version) print "Resolution failed: <msg>" and
  return 1. Different messages, same exit code.

- **The `_cmd_simulate` catches three exception types:**
  `OSError` (from file reading), `LockfileError` (from
  lockfile parsing), `PoolLoadError` (from pool
  loading). All print "Error loading files: <msg>" and
  return 1. If the simulation runs but finds issues,
  it prints the simulation output and returns 1
  (issues found, not "command error"). The distinction
  between "command failed" and "command ran but found
  problems" is both exit code 1 — a more sophisticated
  CLI might use exit 2 for "ran but found issues".

## What you can extend

- **`--json` output**: for resolve, load-pool,
  simulate — output JSON for programmatic
  consumption. E.g.,
  `resolve --json` prints the resolution as JSON;
  `load-pool --json` prints the pool dict as JSON.
- **`--verbose` / `--quiet`**: control output verbosity.
- **`load-pool --check`**: validate a pool file
  (parse-only, no printing) and return exit code 0/1.
  Useful for CI ("is this pool file valid?").
- **`resolve --dry-run`**: same as `resolve` but don't
  print the resolution (just verify it succeeds).
  Useful for testing.
- **`resolve --show-pool`**: print the pool summary
  before resolving. Combines `load-pool` + `resolve`.
- **`diff --json`**: output diff as JSON.
- **`simulate --allow-issues`**: exit 0 even with
  issues (informational).
- **Config file**: read `--pool` and `--root` from a
  `.resolver.json` in the current directory.
- **TAB completion**: generate shell completions
  via `argcomplete`.
- **`install` command**: actually install packages.
  This would be a much larger project (download,
  extract, verify checksums, manage dependencies).
  For the demo, `simulate` is the closest.
- **`update` command**: re-resolve with new constraints,
  write a new lockfile, diff against the old. Combines
  `resolve` + `diff`.
- **`unpin` command**: remove a pin from the lockfile.
- **`list` command**: show the current lockfile's
  packages and versions without a pool.
- **`verify` command**: verify a lockfile is internally
  consistent (all deps present, install_order matches
  assignment). Useful as a pre-flight check.
- **`convert` command**: convert a pool between
  formats (text → JSON, JSON → directory, etc.).
  Useful for migrating pool files.
- **`from-directory` / `to-directory`**: load a pool
  from a directory, write to a lockfile. Or vice
  versa.

## Assumptions to verify

- **The `--pool` flag accepts any of the three formats.**
  Auto-detection is via `load_pool` (Day 16): directory
  → directory loader; file starting with `[` → JSON;
  otherwise → text. If your pool file is in an unusual
  format (e.g., starts with `[` but is text), the
  detection could misclassify. Very rare in practice.

- **Pool files with the same content in different formats
  produce the same resolution.** The tests verify this
  for resolve (text, JSON, directory all give "2
  packages: lib 2.0, app 1.0"). If they didn't,
  there'd be a bug in one of the loaders.

- **`load-pool` doesn't resolve.** It only loads and
  prints. Even if the pool has a cycle or
  unsatisfiable constraints, `load-pool` succeeds
  (loading doesn't require resolution). A separate
  `resolve` would fail on cycles or unsatisfiable
  constraints.

- **`simulate` uses the loader for its pool.** The
  Day 15 CLI's `simulate` used the inline `_load_pool`
  (text only). Day 17 uses `load_pool` (all formats).
  The behavior is compatible (text files still work),
  plus JSON and directory support.

- **`pin` doesn't use the loader.** Pin modifies the
  lockfile directly, not the pool. It doesn't need to
  load a pool at all. So `pin` works regardless of
  what pool format the user has.

- **The CLI returns exit code 1 on any error.** No
  distinct exit codes for different error types
  (pool load error vs. resolution error vs. lockfile
  error). A production CLI might use different exit
  codes (e.g., 1 for general errors, 2 for usage
  errors, 3 for "ran but found issues"). The demo
  uses 1 for everything.

- **No `SIGINT` handling.** Ctrl+C during a long
  resolve prints a traceback. Not handled.

- **No `BrokenPipeError` handling.** Piping to `head`
  would raise. Not handled.

- **Python 3.9+.** Uses modern generic type syntax.
  `argparse`, `json`, `os`, `sys` are stdlib.

- **`pytest` is installed.** No other third-party
  dependencies.

- **No performance claims.** The CLI is O(pool size)
  for loading, O(packages) for resolution. For
  typical pools (hundreds of packages), execution
  is sub-second. No benchmark numbers claimed.

## Commit message

```
Day 17: resolver_cli_v2 — CLI using pool_loader (text, JSON, directory)
```
