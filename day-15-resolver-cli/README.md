# Day 15 — resolver_cli

A **command-line interface** for the resolver library. Wraps
the Days 1-14 stack in `argparse` subcommands:
`resolve`, `diff`, `simulate`, `pin`. This is the
user-facing capstone of the series — the library becomes
a tool you can actually use from a terminal.

## Build and run

```
pip install pytest
cd day-15-resolver-cli
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed. No third-party dependencies beyond
pytest (uses `argparse` from stdlib).

### CLI usage

```
python resolver_cli.py resolve --root app --pool pool.txt
python resolver_cli.py resolve --root app --pool pool.txt --write-lock lock.json
python resolver_cli.py diff old.json new.json
python resolver_cli.py simulate lock.json pool.txt
python resolver_cli.py pin lock.json lib 1.0
```

## How it works

### The subcommands

**`resolve`** — resolve a pool starting from a root:

```
$ python resolver_cli.py resolve --root app --pool pool.txt
Resolved 2 packages:
  1. lib 2.0
  2. app 1.0
```

Options:
- `--root NAME`: root package (required).
- `--pool PATH`: pool file (required).
- `--write-lock PATH`: write the resolution as a lockfile.
- `--prefer highest|lowest`: version preference (default: highest).

**`diff`** — diff two lockfiles:

```
$ python resolver_cli.py diff old.json new.json
~ lib 1.0 -> 2.0 (upgraded)

Summary: 1 upgraded
```

**`simulate`** — simulate an install against a pool:

```
$ python resolver_cli.py simulate lock.json pool.txt
Install plan (all available):

  1. lib 2.0
  2. app 1.0

Summary: 2 packages, OK
```

Exit code 0 if all packages available, 1 if any issues.

**`pin`** — change a package's version in a lockfile:

```
$ python resolver_cli.py pin lock.json lib 1.0
Pinned lib: 2.0 -> 1.0
```

Modifies the lockfile in place. Prints the old and new
version. Errors if the package is not in the lockfile, or
the version is malformed.

### The pool file format

`pool.txt` is a concatenation of metadata declarations
(Day 5 format), one per version, separated by blank lines:

```
name: app
version: 1.0
depends: lib >= 1.0

name: lib
version: 1.0

name: lib
version: 2.0
```

Each block is parsed with `parse_metadata` (Day 5) and
grouped by package name into a pool (dict of name →
list of versions). Multiple versions of the same package
are allowed (each in its own block).

`_parse_metadata_pool` splits on blank lines, parses each
block, and groups by `meta.name`.

### Why a CLI?

The library (Days 1-14) is Python-callable but not
terminal-friendly. A CLI makes it:

- **Inspectable**: "what would this resolve to?" without
  writing Python.
- **Scriptable**: shell scripts can call
  `resolver_cli.py resolve ...` and parse the output.
- **CI-friendly**: `simulate` returns exit code 1 on
  issues, so a CI script can gate on it ("fail if any
  locked package is missing from the pool").
- **Debuggable**: `resolve` prints the resolution;
  `diff` shows what changed.

Real package managers (pip, npm, cargo) all have CLIs
with similar commands. The demo's commands are a minimal
subset.

### Exit codes

- **0**: success.
- **1**: error (resolution failed, missing file, parse
  error, or simulation found issues).

For `simulate`, exit code 1 means "the lockfile can't be
installed against this pool" — useful for CI
("simulate and fail if issues"). For `resolve`, exit
code 1 means "resolution failed" (ConflictError,
ResolutionError, or CycleError).

## Tests

`pytest -v` runs 11 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_parse_simple` | `_parse_metadata_pool` groups by name correctly |
| `test_parse_single_block` | Single block parsed |
| `test_parse_empty` | Empty input → empty pool |
| `test_resolve_basic` | `resolve` subcommand prints expected output |
| `test_resolve_lowest` | `--prefer lowest` picks lowest version |
| `test_resolve_write_lock` | `--write-lock` creates a lockfile |
| `test_resolve_missing_root` | Missing root → exit code 1 |
| `test_diff_identical` | Same lockfiles → "(no changes)" |
| `test_diff_changed` | Different lockfiles → diff shows change |
| `test_simulate_clean` | Clean simulation → exit 0 |
| `test_simulate_missing_version` | Missing version → exit 1 |
| `test_pin_changes_version` | Pin modifies lockfile |
| `test_pin_same_version` | Pin to same version → "already at" |
| `test_pin_unknown_package` | Pin unknown package → exit 1 |

The tests use `capsys` (pytest fixture) to capture stdout
and stderr, then assert on the output. This is a standard
pattern for CLI testing — verify that the CLI prints
expected messages and returns expected exit codes.

## Implementation notes

- **`argparse` from stdlib.** No third-party CLI library
  (no `click`, no `typer`). argparse is more verbose but
  comes with Python. For a demo, argparse is fine; for a
  production CLI, `click` or `typer` gives nicer syntax
  and more features (auto-completion, colored output,
  progress bars).

- **Subcommands via `add_subparsers`.** Each subcommand is
  a separate parser with its own arguments and a `func`
  attribute (set via `set_defaults`). `main` calls
  `args.func(args)` to dispatch. This is the standard
  argparse pattern for multi-command CLIs.

- **The `--prefer` flag** maps to `highest_first()` or
  `lowest_first()` (Day 9). The CLI only exposes these
  two preferences; a custom preference isn't possible
  from the CLI (would need a Python extension).

- **The `pin` command modifies the lockfile directly.**
  It changes the version of the named package in the
  lockfile's `packages` dict, without re-resolving.
  This is a simplification: real pins (Day 13) go
  through `resolve_with_pins`, which re-resolves with
  the pinned version forced. The CLI's `pin` is more
  like "edit the lockfile by hand" — it doesn't
  verify that the new version's dependencies are
  consistent, or that other packages' constraints
  are satisfied. A more thorough `pin` would call
  `resolve_with_pins` on the lockfile's implied
  pool (which the CLI doesn't have — it only has the
  lockfile).

  In practice, a user who wants a real pin would use
  `resolve` with a pin (or use the library's
  `resolve_with_pins`). The CLI's `pin` is a
  convenience for "change this version in the
  lockfile" without re-resolution.

- **`_load_pool` uses `open(path).read()`** (whole file
  into memory). For very large pools (thousands of
  versions), this is fine (a few MB). For huge pools
  (GB+), a streaming parser would be needed.
  Not implemented.

- **`sys.exit(main())`** in the `if __name__ == "__main__"`
  block. This makes `python resolver_cli.py ...` return
  the exit code from `main`. Also works via
  `python -m resolver_cli` (if renamed to a package
  with `__main__.py`). For the demo, the file is a
  single module; `python resolver_cli.py` runs `main`.

- **No error handling for `BrokenPipeError`** (writing
  to a closed pipe, e.g., `resolver_cli ... | head -1`).
  If the user pipes to `head` and the pipe closes
  before all output is written, Python raises
  `BrokenPipeError`. A production CLI would catch
  and exit cleanly (exit code 0 or 141). Not
  implemented.

- **No colored output.** All output is plain text.
  A production CLI would add ANSI colors (green for
  added, red for removed, yellow for upgraded) and
  maybe check if `sys.stdout.isatty()` to disable
  colors when piped.

- **The `resolve` output is not machine-readable.**
  It's human-readable text (`Resolved 2 packages:...`).
  For programmatic consumption, a `--json` flag
  outputting JSON would be better. Not implemented.

- **The `diff` output matches `format_diff` from Day 12.**
  Prefixes (`+`, `-`, `~`) and formatting are reused.
  Consistent with the library's API.

- **The `simulate` command exits 1 on issues** (as opposed
  to 0 with a warning). This is a design choice:
  "simulate" in CI should fail the build if the
  lockfile can't be installed. A `--allow-issues` flag
  could change this to exit 0 with a warning, for
  informational simulations. Not implemented.

- **The CLI doesn't have a `--version` flag.** For a
  library demo, not needed. A production CLI would
  have `--version` printing the package version.

- **No logging.** The CLI prints to stdout (normal
  output) and stderr (errors). A production CLI would
  have a `--verbose` flag adding debug output, and
  maybe `--quiet` to suppress normal output.

## What you can extend

- **`--json` flag**: for resolve, diff, simulate —
  output JSON instead of human-readable text. For
  programmatic consumption.
- **`--version` flag**: print the CLI version.
- **Colored output**: ANSI colors for diff (green
  added, red removed, yellow upgraded). Use
  `sys.stdout.isatty()` to enable only on terminals.
- **`--allow-issues` for simulate**: exit 0 even with
  issues. For informational simulations.
- **`install` command**: actually install (in a real
  package manager). For the demo, this would print
  a list of `pip install` commands or similar.
- **`update` command**: re-resolve with new constraints,
  write a new lockfile, diff against the old. Combines
  resolve + diff.
- **`unpin` command**: remove a pin from the lockfile.
- **`list` command**: show the current lockfile's
  packages and versions. Simpler than `simulate`
  (no pool needed).
- **Config file**: read `--pool` and `--root` from a
  `.resolver.json` in the current directory. Like
  `.npmrc` or `pyproject.toml`. Not implemented.
- **Tab completion**: generate shell completions via
  `argcomplete`. Not implemented.
- **A proper package**: turn `resolver_cli.py` into
  a Python package (`resolver/__main__.py`) so
  `python -m resolver` works. Currently it's a
  script (run with `python resolver_cli.py`).
- **`--pool -`**: read pool from stdin. Useful for
  piping (`cat pool.txt | resolver_cli.py resolve
  --root app --pool -`). Not implemented.
- **`--lockfile -`**: read/write lockfile from
  stdin/stdout. Useful for piping between commands.
- **Subcommand `check`**: verify a lockfile is valid
  (parse-check, version consistency, no dangling
  deps). A precursor to `simulate` (which also needs
  a pool).
- **Subcommand `graph`**: print the dependency graph
  (as text, DOT, or JSON) from a lockfile. Useful
  for visualization.
- **Exit code table**: document exit codes for each
  subcommand (0 success, 1 error, 2 for "issues
  found" vs. "command error"). Some CLIs use 2 for
  "partial success". Not implemented.
- **`--quiet` / `--verbose`**: control output
  verbosity. Not implemented.

## Assumptions to verify

- **The pool file format is custom (metadata blocks
  separated by blank lines).** This is NOT a standard
  format. It's the demo's convention. Real package
  managers have their own pool formats:
  - pip: index URLs (JSON/PEP 503 simple API)
  - npm: package.json + registry
  - cargo: `Cargo.lock` + crates.io registry
  - apt: `/var/lib/apt/lists/*Packages`

  The demo's format is "concatenated metadata blocks" —
  parseable by `parse_metadata` (Day 5) with a
  block-splitter. Users of the CLI would need to
  produce this format (e.g., from a script that
  exports package metadata).

- **The `pin` command doesn't re-resolve.** See
  "Implementation notes". It modifies the lockfile
  directly. If the new version's dependencies
  don't match what's in the lockfile, `simulate`
  would flag dangling deps. A real `pin` should
  re-resolve with the pinned version forced.

- **The `resolve` command uses `highest_first` by
  default.** This matches the library's default
  (`resolve_with_preference` defaults to
  `highest_first`). The `--prefer` flag allows
  `lowest`.

- **The `simulate` command's exit code (1 on issues)
  might surprise users.** It's standard for CI
  ("fail if issues"), but some CLIs use exit 0
  and just print warnings. The demo chose exit
  1 for consistency with "issues are errors".

- **The CLI's argument parsing uses argparse.**
  This is portable and available everywhere.
  argparse's help output is standard and
  understandable. Some users prefer `--flag`
  conventions, others prefer `-f`; argparse
  supports both (if you add both).

- **No `SIGINT` handling.** If the user presses
  Ctrl+C during a long resolve, Python raises
  `KeyboardInterrupt` which propagates to the
  top level and prints a traceback. A production
  CLI would catch it and exit cleanly (with a
  message like "Interrupted"). Not implemented.

- **No `SIGPIPE` handling.** If the user pipes
  output to `head`, `BrokenPipeError` is raised
  when the pipe closes. A production CLI would
  catch and exit cleanly. Not implemented.

- **The output is English-only.** No
  internationalization. Standard for a demo.

- **No configuration file / environment
  variables.** The pool path, root, and lockfile
  path are all on the command line. A
  production CLI might read defaults from
  `.resolverrc` or `RESOLVER_POOL` environment
  variable. Not implemented.

- **Python 3.9+.** Uses modern generic type syntax.
  `argparse` is stdlib (available in all Python 3
  versions).

- **`pytest` is installed.** No other third-party
  dependencies.

- **No performance claims.** The CLI is O(pool size)
  for parsing, O(packages) for resolution. For
  typical pools (hundreds of packages), execution
  is sub-second. No benchmark numbers claimed.

## Commit message

```
Day 15: resolver_cli — CLI for the resolver (resolve, diff, simulate, pin)
```
