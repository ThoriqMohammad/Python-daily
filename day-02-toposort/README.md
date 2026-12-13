# Day 2 — toposort

Topological sort and cycle detection on Day 1's dependency
graph. `topological_order(graph)` returns a valid install
order (dependencies first) or raises `CycleError`;
`find_cycle(graph)` returns the nodes in a cycle, or `None`
if the graph is acyclic.

## Build and run

```
pip install pytest
cd day-02-toposort
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### Topological order (Kahn's algorithm)

Kahn's algorithm repeatedly picks a node with no remaining
dependencies, appends it to the output, and decrements the
in-degree of every node that depends on it.

```
in_degree[pkg] = number of dependencies of pkg
ready = deque of nodes with in_degree 0
order = []
while ready:
    pkg = ready.popleft()
    order.append(pkg)
    for dependent in reverse[pkg]:
        in_degree[dependent] -= 1
        if in_degree[dependent] == 0:
            ready.append(dependent)
if len(order) != number of nodes:
    raise CycleError
```

The cycle check is the final comparison: if the algorithm
processed all nodes, the graph is acyclic; if some nodes
never reached in-degree 0, they're in a cycle (or depend
on one).

**Example.** Given:

```
a: b, c
b: d
c: d
d:
```

The in-degrees are: `a`=2 (b, c), `b`=1 (d), `c`=1 (d),
`d`=0. Start with `ready = [d]`. Pop `d`, add to order,
decrement `b` and `c` to 0, append both to ready. Pop `b`,
decrement `a` to 1. Pop `c`, decrement `a` to 0, append `a`.
Pop `a`. Result: `[d, b, c, a]` (or `[d, c, b, a]` — both
are valid; the order within `{b, c}` is unspecified).

### Cycle detection (iterative DFS)

`find_cycle` uses DFS with three colors:

- **White**: not yet visited
- **Gray**: on the current DFS path
- **Black**: fully explored

A back edge (an edge to a gray node) indicates a cycle. The
cycle is the portion of the current path from the gray node
onward, plus that node again to close it.

**Example.** Given `a: b, b: c, c: a`:

```
DFS(a): path=[a], mark a gray
  dep b: white -> mark b gray, path=[a,b]
    dep c: white -> mark c gray, path=[a,b,c]
      dep a: gray -> cycle = path[0:] + [a] = [a,b,c,a]
```

The returned cycle is `['a', 'b', 'c', 'a']` — starting and
ending at the same node.

The DFS is iterative (explicit stack, no recursion) to avoid
Python's recursion limit on deep chains.

### Reverse graph

Kahn's algorithm needs "who depends on this package" (the
reverse of Day 1's `_deps`). `_dependents(graph)` builds this
on demand by scanning every edge once, O(n + e). It reaches
into `graph._deps` directly, a deliberate choice for Day 2
to avoid modifying Day 1's public API; a later day could
promote this to `DependencyGraph.dependents()`.

## Tests

`pytest -v` runs 18 tests across two classes.

| Test | What it verifies |
|------|------------------|
| `test_empty_graph` | Empty graph returns `[]` |
| `test_single_package` | Single node returns `["a"]` |
| `test_linear_chain` | Chain `c -> b -> a` gives `c, b, a` order |
| `test_diamond` | Diamond gives `d` before `b, c` before `a` |
| `test_disconnected_components` | Two independent chains both appear |
| `test_all_packages_present` | No packages dropped or duplicated |
| `test_deterministic` | Same graph gives same order twice |
| `test_cycle_raises` | Two-node cycle raises `CycleError` |
| `test_self_cycle_raises` | Self-loop raises `CycleError` |
| `test_three_node_cycle_raises` | Three-node cycle raises `CycleError` |
| `test_cycle_error_contains_cycle` | `CycleError.cycle` has the cycle nodes |
| `test_acyclic_returns_none` | `find_cycle` on acyclic graph returns `None` |
| `test_empty_graph_returns_none` | `find_cycle` on empty graph returns `None` |
| `test_two_node_cycle` | `find_cycle` returns `[a, b, a]` or `[b, a, b]` |
| `test_self_cycle` | `find_cycle` returns `[a, a]` |
| `test_three_node_cycle` | `find_cycle` returns all three nodes |
| `test_cycle_with_tail` | Tail node excluded from reported cycle |
| `test_cycle_amid_acyclic_parts` | Cycle identified even with unrelated acyclic parts |

## Implementation notes

- **Kahn's algorithm requires a reverse graph.** Day 1's
  `DependencyGraph` stores `dependents -> dependencies`.
  Kahn's algorithm needs both directions (decrement the
  in-degree of every dependent of a just-processed node).
  `_dependents()` builds the reverse on each call, O(n + e).

- **`topological_order` is deterministic but not canonical.**
  For a given graph, the same sequence is returned every
  time (Python's set iteration is stable for the same graph
  object). But different valid orders may exist for the
  same graph — `a: b, c` could give `[b, c, a]` or
  `[c, b, a]`. The function doesn't promise any particular
  one. This is fine for install order (both are valid).

- **`find_cycle` returns *a* cycle, not the shortest.**
  DFS finds cycles in the order it explores the graph. If a
  graph has multiple cycles, or a cycle that could be
  expressed in multiple ways, `find_cycle` returns whichever
  DFS happens to find first. For user-facing error messages,
  any cycle is sufficient.

- **Self-loops are reported as `[a, a]`.** The cycle `a -> a`
  has one node, repeated. The returned list has length 2,
  with `cycle[0] == cycle[-1] == 'a'`.

- **No recursion.** Both algorithms are iterative. Kahn's
  uses a deque; the DFS uses an explicit stack of
  `(node, iterator)` pairs. Python's default recursion
  limit is 1000, which a deep dependency chain could
  exceed.

- **`CycleError` carries the cycle.** The exception has a
  `.cycle` attribute (a `list[str]`) plus a formatted
  message in `str(e)`. Callers can inspect either.

- **The `_dependents` cache is not persisted.** Each call
  to `topological_order` rebuilds the reverse graph. For
  a single call this is fine (O(n + e) is dominated by
  the sort itself). A future day might cache it on the
  graph, but the copy-per-day convention discourages
  modifying Day 1's class mid-series.

- **Empty graph is handled.** `topological_order(empty)`
  returns `[]` without raising. `find_cycle(empty)` returns
  `None`.

- **Disconnected components are handled.** The DFS in
  `find_cycle` iterates over all nodes, restarting DFS
  from any unvisited node, so cycles in disconnected
  components are found.

## What you can extend

- **`DependencyGraph.dependents()`** — promote
  `_dependents()` to a method on Day 1's class, so future
  days don't need to reach into `_deps`.
- **Cycle prioritization** — if a graph has multiple cycles,
  return the shortest, or all of them. Requires finding
  all cycles, not just one (Tarjan's SCC algorithm).
- **Install order with constraints** — some systems
  prefer "alphabetical within the same level" or "known
  critical packages first." Neither is required for
  correctness, but ordering preferences are a real
  packaging concern.
- **`topological_order` returning a generator** — for very
  large graphs, yielding nodes lazily would save memory.
  Day 2 returns a list; easy to change later.
- **Cycle detection with a witness edge** — instead of
  just the cycle nodes, return the specific edge that
  closes the loop, and the path that led to it. More
  actionable for debugging.

## Assumptions to verify

- **Python 3.9+.** Uses `dict[str, ...]` and `set[str]`
  annotations. Works with `from __future__ import
  annotations` on 3.7/3.8, untested.
- **`pytest` is installed.** No other third-party
  dependencies.
- **The DFS cycle-reporting format is acceptable.** The
  cycle is returned with the first node repeated at the
  end (`['a', 'b', 'c', 'a']`), not as a bare list of
  distinct nodes. This is a common convention (e.g.,
  the way some compilers print cycle diagnostics) but
  not universal. If you prefer `['a', 'b', 'c']`, adjust
  `find_cycle`.
- **Day 1's `depgraph.py` is imported correctly.** Under
  copy-per-day, `toposort.py` contains a verbatim copy
  of Day 1's code, so there's no import dependency. If
  you later switch to single-source, `toposort.py` would
  need `from day_01_depgraph.depgraph import ...` or
  `PYTHONPATH` adjustments.
- **No performance claims beyond algorithmic complexity.**
  Both algorithms are O(V + E) in the number of vertices
  and edges. The README doesn't claim specific
  performance on specific graphs.

## Commit message

```
Day 2: toposort — Kahn's algorithm and DFS cycle detection
```
