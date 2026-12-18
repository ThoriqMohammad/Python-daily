# Day 1 — depgraph

The foundation of a dependency resolver: a directed graph
of package dependencies plus a parser for a simple
`package: dep1, dep2` text format. Later days will add
topological sort (install order), cycle detection with
path reporting, version constraints, and package metadata.

## Build and run

Requires Python 3.9+ (uses `from __future__ import annotations`
plus `dict[str, ...]` and `set[str]` in annotations, which
work from 3.9 onward). Tested pattern uses `pytest`.

```
pip install pytest
pytest test_depgraph.py -v
```

To import in a REPL or another module:

```python
from depgraph import DependencyGraph, parse

g = parse("""
a: b, c
b: d
c: d
d:
""")
print(g.packages())              # {'a', 'b', 'c', 'd'}
print(g.direct_dependencies("a")) # {'b', 'c'}
```

## How it works

`DependencyGraph` holds two dicts / sets:

- `_deps: dict[str, set[str]]` — for each declared package,
  the set of names it depends on.
- `_all_nodes: set[str]` — every name mentioned, whether as
  a dependent or as a dependency.

An edge `a -> b` in the graph means "a depends on b" — that
is, b must be installed before a. This convention will be
used for topological sort in Day 2.

`parse(text)` walks the input line by line, skipping blanks
and comments, splitting on the first `:`, and splitting the
right side on commas. Each declaration updates the graph.

**Example.** Given:

```
app: libA, libB
libA: libC
libB: libC
libC:
```

the resulting graph has these dependencies:

- `app` -> `{libA, libB}`
- `libA` -> `{libC}`
- `libB` -> `{libC}`
- `libC` -> `{}`

`direct_dependencies("app")` returns `{"libA", "libB"}`.

## Tests

`pytest test_depgraph.py -v` runs 16 tests covering the
graph class and the parser.

| Test | What it verifies |
|------|------------------|
| `test_empty_graph` | New graph has no packages |
| `test_add_single_package_no_deps` | Adding a leaf works |
| `test_add_package_with_deps` | Dependencies are recorded and discoverable |
| `test_add_package_incremental_union` | Re-declaring a package unions deps |
| `test_add_package_rejects_empty_name` | Empty/whitespace names raise `ValueError` |
| `test_direct_dependencies_unknown_returns_empty` | Unknown names return empty set |
| `test_direct_dependencies_returns_copy` | Mutating the returned set doesn't affect the graph |
| `test_contains` | `in` operator checks membership |
| `test_parse_empty` | Empty input yields empty graph |
| `test_parse_comments_and_blank_lines` | `#` comments and blanks are skipped |
| `test_parse_no_deps` | `pkg:` with nothing after colon is valid |
| `test_parse_whitespace_around_names` | Leading/trailing whitespace is stripped |
| `test_parse_multiple_packages` | Multi-line input produces correct edges |
| `test_parse_malformed_missing_colon` | Missing `:` raises `ValueError` |
| `test_parse_malformed_empty_name` | Empty left side raises `ValueError` |
| `test_parse_duplicate_declarations_union` | Duplicate declarations union deps |

## Implementation notes

- **No cycle detection yet.** Day 1 builds the graph; a
  declaration like `a: b` and `b: a` will be accepted
  without complaint. Cycle detection arrives in Day 2.
- **No topological sort yet.** `direct_dependencies` gives
  only immediate edges. Install order comes later.
- **Package names are strings, not validated against any
  registry.** No version syntax, no source/URL fields.
- **Duplicate declarations union their dependencies.** This
  is deliberate — real-world metadata is sometimes split
  across files. If you want "reject duplicates" semantics,
  change `add_package` to assign rather than update.
- **`parse` splits on the first `:`.** A dependency name
  containing a colon (unusual, but possible in some package
  ecosystems) is not supported. A real resolver would
  likely use a stricter grammar.
- **Order of dependencies in a set is not preserved.**
  `direct_dependencies` returns a `set`, so order is
  undefined. Topological sort (Day 2) will impose order.
- **Type hints use built-in generic syntax** (`dict[str, ...]`,
  `set[str]`). Requires Python 3.9+ at runtime; the
  `from __future__ import annotations` import makes the
  annotations lazy, so a 3.7/3.8 interpreter can import
  the module as long as it doesn't call `typing.get_type_hints`.

## What you can extend

- **Day 2: topological sort.** Return a valid install order,
  or raise on cycles. Kahn's algorithm or DFS-based
  post-order both work.
- **Day 3: cycle reporting.** When a cycle exists, return
  the full path (e.g., `a -> b -> c -> a`) rather than
  just "cycle detected." Useful for user-facing errors.
- **Day 4: version constraints.** Parse `pkg >= 1.2, < 2.0`
  and resolve. Introduces a version type and constraint
  satisfaction.
- **Day 5: package metadata.** Read a simple
  `METADATA`/`pyproject.toml`-style file with name,
  version, and dependencies.
- **Reverse graph.** Add a `dependents(name)` method
  that returns who depends on `name` (needed for
  "what will break if I uninstall X?").
- **Equality/hashing.** Make `DependencyGraph` comparable
  and hashable, so tests can assert on graph structure.
- **Richer errors.** Introduce `PackageNotFound` and
  `MalformedDeclaration` exception classes instead of
  bare `ValueError`.

## Assumptions to verify

- **Python 3.9+.** Uses `dict[str, ...]` and `set[str]`
  in annotations. Should also run under 3.7/3.8 with
  `from __future__ import annotations` in effect, but
  this has not been tested.
- **`pytest` is installed.** No other third-party
  dependencies are used.
- **Input is well-formed enough to parse.** The parser
  raises `ValueError` on missing colons or empty names;
  it does not attempt to recover from malformed input.
- **No file I/O in Day 1.** `parse` takes a string.
  Reading from files arrives in a later day.

## Commit message

```
Day 1: depgraph — dependency graph and parser (foundation for resolver)
```
