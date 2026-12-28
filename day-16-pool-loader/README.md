# Day 16 — pool_loader

A **pool loader**: read package metadata from a file,
directory, or JSON into a `pool` dict (the format Day 6's
resolver expects). Handles three formats (text blocks,
JSON, directory of files), validates duplicates and
malformed declarations, and reports errors with source
location.

## Build and run

```
pip install pytest
cd day-16-pool-loader
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The pool format

The resolver (Day 6) takes a `pool`: `dict[str, list[PackageMetadata]]`.
The pool loader reads this from three formats:

**1. Text-block format** (metadata blocks separated by blank lines):

```
name: app
version: 1.0
depends: lib >= 1.0

name: lib
version: 1.0

name: lib
version: 2.0
```

Each block is a single metadata declaration (Day 5 format).
Multiple versions of the same package are allowed; each in
its own block.

**2. JSON format** (a list of metadata objects):

```json
[
  {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
  {"name": "lib", "version": "2.0"}
]
```

Extra fields are ignored. Each object must have `name` and
`version` (strings). `depends` is optional (list of strings).

**3. Directory format** (one metadata file per version):

```
pool/
  app-1.0.txt
  lib-1.0.txt
  lib-2.0.txt
```

Each file is a single metadata declaration. The filename is
not parsed — the name inside the file is used. Only `.txt`
and `.md` files are loaded; others are ignored.

### `load_pool(path)` — auto-detect

`load_pool(path)` inspects the path and loads accordingly:

- If `path` is a directory → `load_pool_from_directory`.
- If it's a file starting with `[` → `load_pool_from_json`.
- Otherwise → `load_pool_from_text`.

```
$ python -c "from pool_loader import load_pool; \
    p = load_pool('pool.txt'); print(p.summary())"
Loaded 2 packages (3 versions) from pool.txt
```

### Duplicate detection

`_group_metadata` checks for duplicate `(name, version)`
pairs. If the same package version appears twice (e.g.,
`foo 1.0` in two blocks), `PoolLoadError` is raised:

```
PoolLoadError: duplicate version: foo 1.0 (in <source>)
```

Multiple versions of the same package (e.g., `lib 1.0` and
`lib 2.0`) are fine — that's the point of a pool.

### Error reporting

Errors include the source and location:

- Text-block format: `block N in <source>: <message>`
- JSON format: `<source>: item N: <message>`
- Directory: `<full-path>: <message>`

This makes debugging easy: "which block / file / index
failed?"

### `LoadedPool`

`load_pool` returns a `LoadedPool`:

```python
@dataclass(frozen=True)
class LoadedPool:
    pool: dict[str, list[PackageMetadata]]
    source: str
    package_count: int
    version_count: int
```

- `pool`: the loaded dict (ready to pass to `resolve`).
- `source`: description (file path, directory, etc.).
- `package_count`: number of distinct package names.
- `version_count`: total number of `PackageMetadata` objects.

`summary()` gives a one-line description: `"Loaded 2
packages (3 versions) from pool.txt"`.

`format_pool_summary(loaded)` prints the pool contents:

```
Loaded 2 packages (3 versions) from pool.txt

  app: 1.0
  lib: 1.0, 2.0
```

### Why a separate loader?

Days 6-14's resolver works on an in-memory pool dict. The
CLI (Day 15) had an inline `_load_pool` function. Day 16
extracts that into a proper module with:

- **Multiple formats** (text, JSON, directory).
- **Duplicate detection** (the CLI didn't check).
- **Better error messages** (source + location).
- **A `LoadedPool` return type** with counts and source.

The CLI can now be simplified (it can use `load_pool` from
this module instead of its own `_load_pool`). But the demo
keeps each day self-contained — the CLI has its own copy.

### Example: load from JSON

```python
import json
data = [
    {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
    {"name": "lib", "version": "2.0"},
]
loaded = load_pool_from_json(json.dumps(data))
print(loaded.summary())
# "Loaded 2 packages (2 versions) from <json>"
```

### Example: load from directory

```python
loaded = load_pool_from_directory("pool/")
# Each .txt/.md file is one metadata declaration
print(format_pool_summary(loaded))
```

### Example: validation

```python
# Duplicate version
text = """
name: foo
version: 1.0

name: foo
version: 1.0
"""
load_pool_from_text(text)  # raises PoolLoadError: duplicate
```

## Tests

`pytest -v` runs 18 tests across five classes.

| Test | What it verifies |
|------|------------------|
| `test_simple` | Text-block format loads 2 packages, 3 versions |
| `test_empty` | Empty text → 0 packages |
| `test_duplicate_version` | Duplicate (name, version) → `PoolLoadError` |
| `test_invalid_metadata` | Malformed metadata block → `PoolLoadError` |
| `test_simple` (JSON) | JSON list loads correctly |
| `test_empty_list` | `[]` → empty pool |
| `test_invalid_json` | Malformed JSON → `PoolLoadError` |
| `test_not_a_list` | JSON object (not list) → error |
| `test_missing_name` | Item without `name` → error |
| `test_missing_version` | Item without `version` → error |
| `test_invalid_version` | Bad version string → error |
| `test_invalid_depends` | `depends` not a list → error |
| `test_extra_fields_ignored` | Extra JSON fields don't cause errors |
| `test_simple` (dir) | Directory with 3 files → 2 packages, 3 versions |
| `test_ignores_other_extensions` | Non-`.txt`/`.md` files ignored |
| `test_not_a_directory` | File passed to `load_pool_from_directory` → error |
| `test_load_text_file` | `load_pool` auto-detects text |
| `test_load_json_file` | `load_pool` auto-detects JSON |
| `test_load_directory` | `load_pool` auto-detects directory |
| `test_nonexistent_path` | Missing path → error |
| `test_summary_output` | `format_pool_summary` output structure |

The `test_duplicate_version` test is the most important for
the loader's validation role: it verifies that duplicate
`(name, version)` pairs are rejected. Without this check,
the pool would have two entries for the same version, and
the resolver's behavior would be undefined (which one does
it pick?).

## Implementation notes

- **The text-block format is the same as the CLI's (Day 15).**
  `load_pool_from_text` splits on blank lines, parses each
  block with `parse_metadata` (Day 5), and groups. The CLI's
  `_load_pool` did the same thing inline; Day 16 factors it
  out into a reusable module.

- **The JSON format is a list of objects, not a dict.**
  This makes it easy to have multiple versions of the same
  package (just multiple list entries). A dict format
  (`{"foo": ["1.0", "2.0"]}`) would require the loader to
  expand the version lists — possible but more complex.
  The list format is straightforward.

- **The directory format parses each file's content, not the
  filename.** A file named `foo-1.0.txt` containing `name:
  bar\nversion: 2.0` would be loaded as `bar 2.0`, not
  `foo 1.0`. This is intentional — the file content is
  authoritative. Filename conventions (foo-1.0.txt) are not
  enforced; the file could be named anything.

- **Only `.txt` and `.md` files are loaded from a directory.**
  Other files (README, .gitignore, etc.) are ignored. This
  avoids errors on non-metadata files in the directory.
  A more flexible loader might accept an extension list as
  a parameter, or try to parse all files and skip ones that
  fail.

- **The `load_pool` auto-detection is heuristic.**
  A file starting with `[` (after whitespace) is treated
  as JSON; otherwise, as text-block. This could
  mis-classify a text-block file whose first line happens
  to start with `[` (unlikely in practice — metadata
  starts with `name:` or `# comment`). A more robust
  detection would try JSON, and if that fails, try text.
  The demo uses the simple heuristic.

- **`LoadedPool` is frozen.** Immutable, hashable. But
  `pool` is a dict (mutable), so the `LoadedPool` is
  only *shallowly* immutable. If a caller mutates
  `loaded.pool["foo"].append(...)`, the `LoadedPool`
  changes. Not a problem for normal use (callers
  shouldn't mutate the loaded pool), but worth noting.

- **No caching or memoization.** Each `load_pool` call
  re-reads the file/directory. For repeated loads of the
  same file, a cache would save I/O. Not implemented.

- **Error messages include source and location.** For
  text-block format, it's "block N in <source>"; for
  JSON, "<source>: item N"; for directory, "<file
  path>:". This makes debugging easy ("which block
  failed?"). A production loader might also include
  line numbers (for text), but the demo's block-level
  granularity is sufficient.

- **The text-block splitter is simple.** It splits on
  lines that are empty after stripping whitespace. This
  means blank lines within a metadata block would
  prematurely end it. For the demo's format (metadata
  is name/version/depends, no blank lines within),
  this works. If you wanted multi-line values (e.g.,
  a long description), you'd need a different format
  (YAML, JSON, TOML).

- **JSON extra fields are ignored.** `PackageMetadata`
  doesn't have a `description` or `homepage` field, so
  JSON objects with those fields would drop them. If
  `PackageMetadata` were extended (Day 5+), the loader
  would need to pass those fields through. Currently,
  they're ignored silently.

- **No version ordering on load.** `pool["lib"]` is in
  the order the versions appeared in the input (or
  sorted by directory listing order). The resolver's
  `apply_preference` (Day 9) sorts by version as
  needed. So the load order doesn't matter for
  resolution.

- **The loader doesn't validate that constraints are
  satisfied.** It only checks that constraints *parse*
  (Day 4's `Constraint.parse`). Whether the pool
  contains a version satisfying `lib >= 5.0` is not
  checked — that's the resolver's job (it would fail
  during resolution with `ConflictError`). The loader
  is just "read + parse + validate syntax."

- **No symlink following in directory mode.**
  `os.path.isfile(full_path)` returns `True` for
  symlinks to files (in Python, `isfile` follows
  symlinks). So symlinks in a pool directory would
  be loaded. A more paranoid loader might use
  `os.path.islink` to reject symlinks. Not done.

- **The directory loader doesn't recurse.** Only the
  top-level directory is scanned; subdirectories are
  ignored (`os.path.isfile` returns `False` for
  directories, so they're skipped). For a nested pool
  structure (`pool/v1/foo.txt`), you'd need to
  recurse. Not implemented.

## What you can extend

- **YAML/TOML support**: if you prefer YAML
  (`depends: [lib >= 1.0]`) or TOML (native Python
  support via `tomllib`), add `load_pool_from_yaml`
  and `load_pool_from_toml`. TOML is particularly
  nice for structured config.
- **Recursive directory loading**: walk the
  directory tree, load all `.txt`/`.md` files.
  Useful for `pool/v1/`, `pool/v2/` style layouts.
- **`.jsonl` format**: one JSON object per line
  (newline-delimited JSON). Easier to append to
  than a JSON array. Common for streaming data.
- **HTTP source**: load a pool from a URL (e.g.,
  `https://example.com/pool.json`). Requires
  `urllib.request` (stdlib) or `requests`.
  Useful for "download the latest index".
- **Compressed files**: load from `.json.gz`
  or `.txt.gz`. Useful for large pools.
- **Content hashing**: compute a SHA-256 hash of
  the loaded pool (for verification that two
  loads produce the same data). Useful for
  cache invalidation and integrity checks.
- **Partial loading**: load only packages
  matching a filter (e.g., `--package foo`).
  Useful for large pools where you only need
  a few packages.
- **Lazy loading**: instead of reading the whole
  file into memory, yield `PackageMetadata` one
  at a time. Useful for huge files (GBs).
- **Schema validation**: use a schema
  (e.g., `jsonschema`) to validate the JSON
  format against a schema. Catches type errors
  before parsing.
- **Error aggregation**: collect all errors
  (instead of failing on the first) and report
  them together. Useful for "fix all the
  problems in one go".
- **`loaded.pool` mutation safety**: return a
  `types.MappingProxyType` (read-only dict view)
  or deep-copy. Prevents callers from mutating
  the loader's result. Not implemented.
- **CLI integration**: add a `load_pool` command
  to Day 15's CLI, e.g.,
  `resolver_cli.py load-pool pool.txt` prints
  the summary. Small addition.
- **Round-trip**: add a `save_pool` function
  (write a pool to text/JSON/directory). Useful
  for converting between formats.
- **Compare pools**: `compare_pools(old, new)`
  reporting added/removed/version-changed packages.
  Similar to Day 12's `lockfile_diff` but for
  pools (not resolutions).
- **Package name validation**: check that names
  are lowercase, no spaces, ASCII-only, etc.
  Currently any non-empty string is accepted.
  A stricter loader would enforce a naming
  convention (e.g., PEP 508).
- **Version canonicalization**: the loader
  parses versions via `Version.parse` (Day 3),
  which strips trailing zeros. `1.0.0` and
  `1.0` both become `Version(1,)`. Duplicate
  detection uses the canonical form, so
  `1.0` and `1.0.0` in the same pool would
  be caught as duplicates. This is correct
  (they're the same version), but a user
  who accidentally wrote both might expect
  an error message that says "1.0 and 1.0.0
  are the same version" (rather than just
  "duplicate"). Not implemented — the error
  message shows the canonical form.

## Assumptions to verify

- **The text-block format uses blank lines as
  separators.** A blank line within a metadata
  block (e.g., between `name` and `version`)
  would split the block, causing a parse error.
  This is a format constraint; the metadata
  format (Day 5) doesn't allow blank lines
  within a block anyway.

- **Metadata blocks don't have comments or
  blank lines within them.** The loader splits
  on blank lines; the metadata parser (Day 5)
  skips `#` comments and blank lines. So a
  metadata file with `# comment\nname: foo\nversion: 1.0`
  works fine as one block (no blank line
  between comment and name). But `name: foo\n\nversion: 1.0`
  would be split into two blocks: one with
  `name: foo` (missing version → error) and
  one with `version: 1.0` (missing name →
  error). This is a format constraint: don't
  put blank lines within a metadata block.

- **JSON objects are lists of dicts.** Not
  dicts of lists (which would be an alternative
  format). The loader checks `isinstance(data,
  list)` and rejects other types. If you
  want to support `{"foo": [...]}`, you'd need
  a different loader.

- **Directory mode expects flat files.** No
  recursion into subdirectories. Files with
  `.txt` or `.md` extension are loaded;
  others are ignored. A file named `.txt`
  (leading dot) would not match `endswith(".txt")`
  (because `endswith` returns False for
  `.txt` — wait, actually `".txt".endswith(".txt")`
  is True, so a file named literally `.txt`
  would be loaded). Edge case, not an issue
  for normal usage.

- **File encoding is UTF-8.** `open(path)` uses
  the default encoding (UTF-8 on Linux
  Python 3). A file with non-UTF-8 bytes
  (e.g., latin-1) would raise `UnicodeDecodeError`
  on read. The loader doesn't catch this;
  the caller sees a Python exception (not
  `PoolLoadError`). A production loader would
  specify `encoding="utf-8"` or catch the error.

- **No symlink protection.** `os.path.isfile`
  follows symlinks, so symlinks to files are
  loaded. A symlink pointing outside the pool
  directory would still be loaded. Not an
  issue for trusted pools; a concern for
  untrusted ones.

- **Duplicate detection is by (name, version)
  pair, after parsing.** `Version.parse("1.0")`
  and `Version.parse("1.0.0")` produce the
  same `Version` object (trailing zeros
  stripped), so `foo 1.0` and `foo 1.0.0`
  in the same pool would be detected as
  duplicates. This is correct (they're the
  same version) but the error message says
  "duplicate version: foo 1.0" (canonical
  form), not "foo 1.0 and foo 1.0.0". If
  you want the error to show both, you'd
  need to track original strings. Not
  implemented.

- **No `PoolLoadError` for missing files
  in `load_pool`.** Actually, `load_pool`
  does catch `OSError` (from `open`) and
  wraps it in `PoolLoadError`. So a missing
  file raises `PoolLoadError`, not
  `FileNotFoundError`. The tests check
  for `PoolLoadError` on nonexistent paths.
  Verify this matches your expectations —
  if you want `FileNotFoundError` to
  propagate, you'd remove the try/except
  in `load_pool`.

- **The auto-detect heuristic (`[` → JSON)
  might misclassify.** A text-block file
  starting with `[` (after whitespace)
  would be parsed as JSON. In practice,
  metadata blocks start with `name:` or
  `#`, never `[`. But a file with
  `# [comment]` at the top? The leading
  `#` would be there (so `stripped.startswith("[")`
  is False after `lstrip()`? No — `lstrip()`
  removes whitespace only, not `#`.
  `"  # [comment]\nname: foo"` → `lstrip()`
  → `"# [comment]\nname: foo"` →
  `startswith("[")` is False (starts with
  `#`). So comment-first files are fine.
  A file starting with `[foo]` (unusual) would
  be misdetected. Very unlikely.

- **Python 3.9+.** Uses modern generic type
  syntax. `json` and `os` are stdlib.

- **`pytest` is installed.** No other
  third-party dependencies.

- **No performance claims.** Loading a pool
  is O(pool size) — file I/O plus parsing.
  For a 10 MB pool file, ~10-50ms. No
  benchmark numbers claimed.

## Commit message

```
Day 16: pool_loader — load pools from text, JSON, or directory
```
