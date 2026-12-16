# Day 5 — metadata

Package metadata parsing. Reads a simple `key: value` format
and produces structured objects: package name, `Version`
(Day 3), and a set of `Dependency` declarations (each with a
`Constraint` from Day 4). This closes the loop: Day 1's graph
+ Day 2's sort + Day 3's versions + Day 4's constraints +
Day 5's metadata = a complete, if minimal, dependency resolver
input pipeline.

## Build and run

```
pip install pytest
cd day-05-metadata
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The metadata format

A package's metadata is a text block:

```
name: example
version: 1.2.3
depends: foo >= 1.0, bar < 2.0, baz
```

Each line is `key: value`. Recognized keys:

| Key | Type | Notes |
|-----|------|-------|
| `name` | string | Required. Package name. |
| `version` | version string | Required. Parsed via Day 3's `Version`. |
| `depends` | comma-separated dependency declarations | Optional. |

Each dependency declaration is `dep_name [constraint]`:

- `foo` — unconstrained dependency on package `foo`
- `foo >= 1.0` — dependency with a version constraint
- `foo >= 1.0, < 2.0` — dependency with a range constraint
  (parsed by Day 4's `Constraint.parse`)

Unknown keys (e.g., `description`, `homepage`) are ignored —
the parser is forward-compatible with richer metadata formats.

### The parsed structure

A `PackageMetadata` holds:

- `name: str` — the package name
- `version: Version` — a Day 3 `Version`
- `dependencies: tuple[Dependency, ...]` — each `Dependency`
  has `name: str` and `constraint: Constraint`

`to_graph(packages)` builds a `DependencyGraph` from a
collection of `PackageMetadata`: each package becomes a node,
each dependency an edge. This is what Day 2's `topological_order`
takes as input.

### Example

```python
from metadata import parse_metadata, to_graph
from toposort import topological_order

metas = [
    parse_metadata("""
        name: app
        version: 1.0.0
        depends: lib >= 1.0
    """),
    parse_metadata("""
        name: lib
        version: 1.5.0
    """),
]

# Inspect the parsed metadata
print(metas[0].name)            # "app"
print(metas[0].version)         # Version(release=(1,))
print(metas[0].dependencies)    # (Dependency(name='lib', constraint=...),)

# Build a graph and sort
g = to_graph(metas)
print(topological_order(g))     # ['lib', 'app'] (or ['app', 'lib']?)
```

The `topological_order` output places `lib` before `app` because
`app` depends on `lib`. The order is a valid install order
for the given packages.

## Tests

`pytest -v` runs 15 tests across three classes.

| Test | What it verifies |
|------|------------------|
| `test_basic` | `name` and `version` parsed; no dependencies |
| `test_comments_and_blanks_ignored` | `#` comments and blank lines skipped |
| `test_with_dependencies` | Two unversioned dependencies parsed |
| `test_with_versioned_dependencies` | Constraints parsed and checkable |
| `test_mixed_versioned_and_unversioned` | One constrained + one unconstrained |
| `test_missing_name_raises` | Missing `name` → `MetadataError` |
| `test_missing_version_raises` | Missing `version` → `MetadataError` |
| `test_invalid_version_raises` | Invalid version string → `MetadataError` |
| `test_missing_colon_raises` | Missing `:` → `MetadataError` |
| `test_duplicate_key_raises` | Duplicate key → `MetadataError` |
| `test_unknown_keys_ignored` | Extra keys ignored |
| `test_whitespace_around_values` | Whitespace stripped from values |
| `test_empty` | `to_graph([])` gives empty graph |
| `test_single_package` | `to_graph([meta])` has one node |
| `test_two_packages_with_dep` | Edge `app -> lib` present |
| `test_transitive_chain` | Edges `a -> b -> c` present |
| `test_metadata_plus_toposort` | End-to-end: metadata → graph → sort |

The `test_with_versioned_dependencies` and
`test_metadata_plus_toposort` tests are the most important:
they verify that metadata parsing composes correctly with
Day 4's constraints and Day 2's topological sort.

## Implementation notes

- **The parser is lenient on unknown keys.** A metadata file
  can contain extra fields (`description`, `homepage`,
  `license`, etc.) without failing. This is forward-compatible:
  if a later day adds support for `depends-dev` or
  `recommends`, existing metadata files still parse.

- **Duplicate keys are rejected.** A metadata file with two
  `version:` lines is ambiguous; the parser raises
  `MetadataError`. A production parser might take "last wins"
  or "first wins" instead, but strictness catches typos.

- **Dependency names are parsed as the first whitespace-delimited
  token.** This means a dependency like `foo>=1.0` (no space)
  is parsed as name `foo>=1.0` (which is invalid — no
  constraint recognized) rather than name `foo` with
  constraint `>=1.0`. Real parsers (pip, PEP 508) require
  whitespace between name and constraint. The demo follows
  this convention. If you want to accept `foo>=1.0` too,
  you'd need a more sophisticated name/constraint splitter.

- **The `depends:` field is comma-separated.** Each comma-separated
  piece is one dependency. A dependency with a range
  constraint like `foo >= 1.0, < 2.0` would be split into
  two pieces (`foo >= 1.0` and `< 2.0`), which would be
  parsed as two dependencies: `foo` with constraint `>= 1.0`,
  and `< 2.0` as a name (invalid). To support range
  constraints, the parser would need to distinguish
  "comma separating dependencies" from "comma inside a
  constraint". One convention: use `;` for dependency
  separator (`depends: foo >= 1.0, < 2.0; bar`), or
  require quotes. This is a design decision for a later
  day; the current demo uses comma as the dependency
  separator and doesn't support per-dependency ranges.

- **`MetadataError` is distinct from `ConstraintError`.**
  A dependency with a malformed constraint raises
  `MetadataError` (wrapping the `ConstraintError`), so
  callers can catch one exception type for all metadata
  problems.

- **`to_graph` returns a `DependencyGraph` but doesn't
  attach constraints to the edges.** The graph is the
  Day 1 graph (`dict[name, set[name]]`) — constraints are
  on the `Dependency` objects, not on the graph. This
  means `topological_order` from Day 2 can sort the graph
  without knowing about constraints. A full resolver would
  need a richer graph that carries constraints on edges
  (e.g., `dict[name, dict[name, Constraint]]`). That's
  the "resolver" step (Day 6+).

- **The end-to-end test (`test_metadata_plus_toposort`)**
  imports `topological_order` from `toposort.py`. Since
  the demo is copy-per-day, `toposort.py` is a copy from
  Day 2, not an import from `day-02-toposort/`. The test
  currently says `from toposort import topological_order`
  — if `toposort.py` isn't in `day-05-metadata/`, this
  test will fail with `ImportError`. To make it work under
  copy-per-day, either (a) copy `toposort.py` into
  `day-05-metadata/`, or (b) adjust the test to not
  depend on `toposort`. **This is an open decision** —
  see "Assumptions to verify".

- **No performance claims.** Parsing is O(length of text).
  `to_graph` is O(number of packages × avg deps). The
  README doesn't claim any benchmark numbers.

- **The `PackageMetadata` dataclass is frozen.** Instances
  are immutable and hashable. Useful for storing in sets
  or as dict keys.

- **`Dependency` is also frozen.** Immutable, comparable
  (by name and constraint). Sortable, if you add ordering.

## What you can extend

- **Per-dependency ranges**: change the `depends:` separator
  to `;` (semicolon) so `depends: foo >= 1.0, < 2.0; bar`
  parses as two dependencies, one with a range and one
  without.
- **Read metadata from a file**: `parse_metadata_file(path)`
  that reads from disk instead of taking a string.
- **PEP 508-style requirements**: `foo[extra1,extra2] >= 1.0,
  < 2.0; python_version >= "3.8"`. Extras and environment
  markers are common in real Python packaging.
- **`pyproject.toml` parsing**: use `tomllib` (3.11+) or a
  hand-rolled parser to read the `[project]` table.
  `dependencies = ["foo>=1.0", "bar<2.0"]`.
- **Multiple metadata files**: read a directory of
  `METADATA` files (each package's metadata as its own
  file), build a graph from all of them.
- **Constraint checking**: given a graph with constraints
  and a candidate set of available versions per package,
  find an install order + version assignment that
  satisfies all constraints. This is the "resolver"
  proper — the next layer after metadata.
- **Error messages with line numbers**: the current
  `MetadataError` includes the line number for the
  syntax errors, but constraint errors don't carry
  line numbers through. Adding context (line number
  + original text) would improve error reporting.
- **Comments in the middle of lines**: `name: foo  # comment`
  would currently treat `# comment` as part of the value.
  A proper parser would strip comments even mid-line.
  This is a small extension.

## Assumptions to verify

- **`toposort.py` must be present in `day-05-metadata/`**
  for `test_metadata_plus_toposort` to work. Under
  copy-per-day, `toposort.py` is copied from Day 2
  (which itself includes Day 1's code). If it's not
  copied, the test fails with `ImportError`.
  **Decision needed**: copy `toposort.py` into
  `day-05-metadata/`, or drop the end-to-end test.

- **The metadata format is a simplified, custom format.**
  It is NOT PEP 508, NOT `pyproject.toml`, NOT
  `METADATA` (the file format from wheel/PyPI). It's
  a demo format designed for this series. If you need
  real packaging, use the `packaging` library or read
  `pyproject.toml` via `tomllib`.

- **Unknown keys are ignored, duplicate keys raise.**
  This is a design choice. Some metadata formats allow
  duplicate keys (with "last wins" or "append" semantics).
  The strict behavior here catches typos.

- **Dependency separator is comma.** Ranges within a single
  dependency (`foo >= 1.0, < 2.0`) are not supported;
  each comma-separated piece is a separate dependency. If
  you want range constraints, either change the format
  (use `;` between dependencies) or add a smarter splitter.

- **The `depends` value is split on commas only, not
  other whitespace.** A dependency `foo,   bar` (with
  extra spaces) is parsed as `foo` and `bar` after
  stripping. A dependency `foo bar` (no comma) is
  parsed as a single dependency named `foo bar` — which
  contains a space in the name, which is unusual. Real
  packaging systems would reject this. The demo doesn't
  validate package names; consider adding a name validator
  if you extend.

- **No performance claims.** The parser is O(n) in input
  length. No benchmark numbers are claimed.

- **No integration with Day 2's cycle detection in the
  tests.** If a metadata set declares a cycle
  (`app depends: lib` and `lib depends: app`), `to_graph`
  will build the graph, but `topological_order` from
  Day 2 would raise `CycleError`. The end-to-end test
  doesn't test cycles. A comprehensive test would check
  that cyclic metadata is detected.

- **Python 3.9+.** Uses modern generic type syntax.
  `from __future__ import annotations` allows running
  on 3.7/3.8 (untested).

## Commit message

```
Day 5: metadata — package metadata parsing, graph integration
```
