# Day 11 — lockfile

Lockfile support for the resolver. Write a resolved
assignment to a `lock.json` file, then read it back to install
without re-resolving. This gives **reproducible installs**:
the same lockfile produces the same version assignment,
regardless of what's in the pool (which might have changed).

## Build and run

```
pip install pytest
cd day-11-lockfile
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The problem

Day 6's resolver picks versions based on the current pool.
If you resolve today and the pool has `lib 2.0` as the highest
version, you get `lib 2.0`. Tomorrow, if `lib 3.0` is
published, the resolver picks `lib 3.0` — a different result.
The install is not reproducible.

Lockfiles fix this: after resolution, write the exact chosen
versions to a file. Future installs read the lockfile and use
those exact versions, ignoring what's currently in the pool.

Real package managers use lockfiles:

| Tool | Lockfile |
|------|----------|
| npm | `package-lock.json` |
| yarn | `yarn.lock` |
| pip-tools | `requirements.txt` (with `==` pins) |
| poetry | `poetry.lock` |
| cargo | `Cargo.lock` |
| go modules | `go.sum` (partial) |

### The format

```json
{
  "version": 1,
  "root": "app",
  "packages": {
    "app": {
      "version": "1.0",
      "dependencies": ["lib >= 1.0"]
    },
    "lib": {
      "version": "2.0",
      "dependencies": []
    }
  },
  "install_order": ["lib", "app"]
}
```

Fields:

- **`version`**: lockfile format version (currently 1).
  Allows future changes to the format without confusing old
  lockfiles.
- **`root`**: the entry point package name. Informational —
  useful for `install_from_lockfile` to know what's being
  installed.
- **`packages`**: the resolved assignment. Each package has
  its chosen version (as a string) and its dependencies
  (serialized as `"name [constraint]"` strings).
- **`install_order`**: the topological order, precomputed.
  Makes install trivial (just iterate).

### Writing a lockfile

```python
resolution = resolve_with_preference("app", pool, highest_first())
write_lockfile(resolution, "app", "lock.json")
```

The `packages` dict is built from `resolution.assignment`
(each `PackageMetadata` has `name`, `version`, `dependencies`).
The `install_order` comes from `resolution.install_order`.

Dependencies are serialized with `str(dep)` — the same format
as metadata files (`"lib >= 1.0"`). This makes them
round-trippable: `read_lockfile` parses them back to
`Dependency` objects via the same `_parse_dependency`
function used by metadata parsing.

### Reading a lockfile

```python
resolution = read_lockfile("lock.json")
```

The parser:

1. Reads JSON, checks for `version` field (must be 1).
2. Checks for `packages` and `install_order` fields.
3. Reconstructs `PackageMetadata` objects: name (from dict
   key), version (parsed with `Version.parse`), dependencies
   (parsed with `_parse_dependency`).
4. Returns a `Resolution` (same type as `resolve` returns).

Errors are `LockfileError` (malformed lockfile) or `OSError`
(file not found / unreadable).

### Installing from a lockfile

```python
order = install_from_lockfile("lock.json")
```

Reads the lockfile, prints the install order, and returns the
list. In a real package manager, "installing" means
downloading and unpacking packages. For the demo, it just
prints.

### Reproducibility example

```python
# Day 1: pool has lib 1.0 and 2.0
pool_v1 = {"app": [...], "lib": [lib 1.0, lib 2.0]}
res1 = resolve_with_preference("app", pool_v1, highest_first())
# res1: lib = 2.0 (highest)
write_lockfile(res1, "app", "lock.json")

# Day 2: pool has lib 1.0, 2.0, 3.0 (new release)
pool_v2 = {"app": [...], "lib": [lib 1.0, lib 2.0, lib 3.0]}
res2 = resolve_with_preference("app", pool_v2, highest_first())
# res2: lib = 3.0 (highest in new pool)

# But install from lockfile gives lib = 2.0 (locked)
locked = read_lockfile("lock.json")
# locked: lib = 2.0
```

That's the reproducibility guarantee: the lockfile pins the
versions, so re-installing gives the same result even when
the pool changes.

## Tests

`pytest -v` runs 12 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_write_single_package` | Write a single-package resolution; JSON has expected fields |
| `test_write_with_dependencies` | Dependencies serialized correctly; install order preserved |
| `test_round_trip` | Write then read: same assignment, same install order |
| `test_read_preserves_constraints` | Dependency constraints survive round-trip |
| `test_missing_file` | Nonexistent lockfile raises OSError |
| `test_invalid_json` | Malformed JSON raises `LockfileError` |
| `test_missing_version_field` | Missing `version` raises `LockfileError` |
| `test_wrong_version_field` | Unsupported version raises `LockfileError` |
| `test_missing_packages_field` | Missing `packages` raises `LockfileError` |
| `test_install_returns_order` | `install_from_lockfile` returns correct order |
| `test_same_lockfile_same_result` | Lockfile pins versions; re-reading gives same result despite pool changes |

The last test (`test_same_lockfile_same_result`) is the
reproducibility test: it verifies the whole point of lockfiles
— that a locked resolution doesn't change when the pool does.

## Implementation notes

- **JSON format.** The lockfile is plain JSON (no comments,
  no trailing commas). This is the most portable format —
  JSON is readable, parseable from any language, and
  diff-friendly (one line per field). Alternative formats
  (TOML, YAML) have tradeoffs; JSON is the simplest.

- **Format version field.** The `"version": 1` field allows
  future changes (e.g., adding a new field, changing how
  versions are serialized). A reader that encounters
  version 2 would refuse (raise `LockfileError`). Version 0
  or missing version would also fail (unsupported).

- **Dependencies are serialized as strings, not objects.**
  `"dependencies": ["lib >= 1.0"]` rather than
  `"dependencies": [{"name": "lib", "op": ">=", "version": "1.0"}]`.
  This matches the metadata format (Day 5) and makes the
  lockfile human-readable. The tradeoff: parsing needs the
  constraint parser, which can fail on malformed strings.
  A structured representation would be more robust but
  less readable.

- **`install_order` is precomputed, not recomputed on read.**
  The lockfile stores the topological order. `read_lockfile`
  trusts it (doesn't re-run the topological sort). This
  means:
  - Fast read (no graph traversal)
  - Trust the writer (if the writer computed it correctly,
    the order is valid)
  - But: if the lockfile is manually edited, the order might
    not match the package dependencies. A reader could
    verify (recompute `to_graph` and `_topological_order`,
    compare to `install_order`) but the demo trusts the file.

- **`root` is informational.** `install_from_lockfile` prints
  it; `read_lockfile` returns the `Resolution` but doesn't
  expose the root (the `Resolution` dataclass doesn't have
  a `root` field). If you want to inspect it, you'd read the
  JSON directly. Adding `root` to `Resolution` would be a
  small change but not needed for the current API.

- **No lockfile verification.** The demo doesn't check that
  the lockfile's versions are still available in the pool
  (they might have been deleted). Real package managers do
  check this and refuse if the pinned versions are no longer
  available. The demo assumes the lockfile is authoritative.

- **No dependency graph verification.** `read_lockfile` returns
  `install_order` from the JSON, but doesn't verify that
  the order is consistent with the packages' dependencies.
  If someone manually edits the lockfile to put `app`
  before `lib`, the install would fail (app's install
  would need lib). The demo doesn't catch this — it trusts
  the lockfile.

- **`install_from_lockfile` is a mock.** It prints the
  install order but doesn't actually install anything.
  A real package manager would download packages, extract
  files, etc. For the demo, printing is enough.

- **No checksum.** Real lockfiles include checksums
  (SHA-256 of the package tarball) to detect tampering or
  corruption. The demo doesn't — a lockfile could be
  edited to point to a different package. Adding checksums
  is a security extension.

- **No "frozen" mode.** Some package managers have a
  "frozen" mode: if the lockfile exists, use it and refuse
  to re-resolve (even if the pool has changed). The demo's
  `read_lockfile` always uses the lockfile if present. A
  "frozen" mode would be at the CLI level (e.g., `pip
  install --frozen`), not the library level.

- **`write_lockfile` creates the file but doesn't create
  parent directories.** If you pass `"foo/bar/lock.json"`
  and `foo/bar` doesn't exist, `open()` fails with
  `FileNotFoundError`. A more robust implementation would
  create parent dirs. Not needed for the demo.

- **The `write_lockfile` output uses `indent=2`.** The JSON
  file is readable (not minified). For large lockfiles,
  this makes the file bigger (whitespace), but it's
  more diff-friendly and human-inspectable. Package
  managers with large lockfiles (npm, yarn) sometimes
  minify to save space; others (cargo, poetry) use pretty
  printing. The demo uses pretty for readability.

## What you can extend

- **Checksums**: add `"sha256": "abc123..."` to each package
  entry. Verify on read. Detects tampering.
- **Signature**: sign the lockfile with a private key so
  it can be verified before use. Prevents tampering.
- **Frozen mode**: a flag to `install_from_lockfile` that
  refuses to fall back to re-resolving if a package is
  missing.
- **Diff-friendly output**: sort the `packages` dict by
  name before writing, so lockfile diffs are minimal
  when packages are added/removed. Currently, the dict
  order depends on resolution order (which is stable but
  not alphabetical).
- **Version 2 format**: add `"requires_python"` or
  `"platform"` fields to each package (extract from
  metadata). Version 2 lockfiles could be selectively
  enabled.
- **Lockfile diff**: a tool that compares two lockfiles
  and reports added/removed/upgraded packages. Useful
  for CI (PR checks, dependency updates).
- **`update` command**: re-resolve a single package while
  keeping the rest locked. Like `npm update foo` or
  `cargo update -p foo`.
- **Multiple lockfiles**: one per target platform, or one
  per Python version (if dependencies vary). E.g.,
  `lock-py39.json` and `lock-py311.json`.
- **Integration with `read_metadata`**: instead of storing
  dependencies inline in the lockfile, reference them by
  package version (look them up in the pool). Saves
  space for large projects.
- **`install_from_lockfile` simulation**: simulate the
  install by checking that all packages exist in the
  pool at the locked versions. Raise if not.
- **CLI**: a `python -m resolver install` or `python -m
  resolver resolve` command that reads/writes lockfiles
  from the command line.

## Assumptions to verify

- **The `Resolution` class is from Day 6.** It has
  `assignment` (dict) and `install_order` (list). The
  lockfile round-trip preserves both.
- **`write_lockfile` writes `str(version)` for each
  version.** `Version.__str__` (Day 3) produces a
  canonical form (`"1.0"` for `1.0`, `"1.0.0"` becomes
  `"1.0"` after trailing-zero stripping). This is
  round-trippable: `Version.parse("1.0")` gives the same
  `Version` as the original.
- **Dependencies serialize as `str(dep)`.** Day 4's
  `Dependency.__str__` produces `"name"` (no constraint)
  or `"name constraint"` (with constraint). This matches
  the metadata format for round-tripping.
- **JSON serialization is deterministic.** `json.dump`
  with the same dict produces the same output. However,
  dict iteration order in Python is insertion order
  (3.7+), so the order of packages in `"packages"` depends
  on `resolution.assignment` insertion order. Two
  resolutions with the same packages but different
  insertion orders produce different lockfiles. For
  reproducibility *of the resolution*, this doesn't
  matter (the lockfile reads back to the same
  `Resolution`). But for byte-identical lockfiles,
  sort the packages by name before writing.
- **The lockfile is not encrypted or signed.** Anyone
  with read access can edit it. A malicious actor could
  change a version to a "backdoored" release. Real
  lockfiles often include checksums (which detect
  modifications if the checksum is computed against a
  trusted source). The demo doesn't.
- **No checks for version consistency.** If someone edits
  the lockfile to set `app` to `version: 99.0` (which
  doesn't exist), `read_lockfile` would accept it
  (doesn't check against a pool). A real package manager
  would either reject or attempt to download 99.0
  (which would fail). The demo just trusts the lockfile.
- **`read_lockfile` doesn't validate the dependency
  graph.** It trusts the `dependencies` and
  `install_order` fields. A manipulated lockfile could
  have inconsistent data. `install_from_lockfile` prints
  the order and returns it — no validation.
- **Python 3.9+.** Uses `dict[str, ...]` etc.
- **`pytest` is installed.** No other third-party
  dependencies (uses `json`, `os`, `tempfile` from stdlib).
- **No performance claims.** JSON serialization/parsing
  is O(size of lockfile). For a project with hundreds
  of packages, the lockfile might be a few KB; parsing
  is instant. No benchmark numbers claimed.

## Commit message

```
Day 11: lockfile — write/read lockfiles for reproducible installs
```
