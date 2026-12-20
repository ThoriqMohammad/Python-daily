# Day 8 — cycle_detection

Cycle detection in the resolver. Day 6's resolver assumes the
package pool is acyclic — a cycle (`a depends: b` and
`b depends: a`) would cause infinite recursion. Day 8 adds
a **pre-pass**: build a graph from the pool's dependencies,
check for cycles using Day 2's DFS-based `find_cycle`,
and raise `CycleError` before resolution if any cycle exists.

## Build and run

```
pip install pytest
cd day-08-cycle-detection
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.10+ is assumed.

## How it works

### The problem

Day 6's resolver recurses on dependencies:

```python
def _resolve(name):
    if name in assignment:
        return
    for meta in pool[name]:
        assignment[name] = meta
        for dep in meta.dependencies:
            _resolve(dep.name)
        ...
```

If the pool has a cycle (`a → b → a`), then:
- `_resolve("a")` assigns `a` and recurses on `b`.
- `_resolve("b")` assigns `b` and recurses on `a`.
- `_resolve("a")` sees `a` in `assignment` — wait, that
  returns.

Hmm, actually the `if name in assignment: return` check
prevents infinite recursion on *the same version*. But
if there are multiple versions in play, the resolver could
cycle between versions:

```python
# hypothetically:
pool = {
    "a": [_meta("a", "1.0", "b >= 2.0")],
    "b": [_meta("b", "2.0", "a >= 1.0")],
}
```

The resolver assigns `a = 1.0`, then recurses on `b`,
assigns `b = 2.0`, then recurses on `a`. But `a` is
already assigned — returns. So no infinite loop *here*.

But consider a different case: the resolver tries a
version, backtracks, tries another version, and the new
version has a different dependency that creates a cycle.
The recursion could go arbitrarily deep if the graph
allows it.

More importantly: **the `find_cycle` pre-pass produces a
much better error message**. Instead of "max recursion
depth exceeded" (which is what Day 6 would produce on
a genuine cycle), Day 8 raises `CycleError` with the
actual cycle path ("cycle detected: a -> b -> a"). That's
actionable.

### The pre-pass

`check_no_cycles(pool)` builds a `DependencyGraph` from
every package in the pool (unioning dependencies across
versions) and calls `find_cycle`:

```python
def check_no_cycles(pool):
    graph = DependencyGraph()
    for name, versions in pool.items():
        for meta in versions:
            graph.add_package(name, [d.name for d in meta.dependencies])
    cycle = find_cycle(graph)
    if cycle is not None:
        raise CycleError(cycle)
```

Then `resolve_with_cycle_check(root, pool)` runs
`check_no_cycles` first, and only calls `resolve` if no
cycle exists.

### The DFS

`find_cycle` uses iterative DFS with three colors
(white/gray/black):

- **White**: not visited.
- **Gray**: on the current DFS path.
- **Black**: fully explored.

An edge to a gray node indicates a cycle. The cycle is the
portion of the current path from that gray node onward,
plus the node again to close it.

```
DFS(a): path=[a], mark a gray
  dep b: white -> mark b gray, path=[a,b]
    dep c: white -> mark c gray, path=[a,b,c]
      dep a: gray -> cycle = path[0:] + [a] = [a,b,c,a]
```

The stack holds `(node, iterator over its dependencies)`.
When an iterator is exhausted, we pop and mark black.
This avoids recursion limits and is the same algorithm
as Day 2's `find_cycle`.

### Conservative check

`check_no_cycles` unions dependencies across all versions
of a package. If version 1.0 has a cycle but version 2.0
doesn't, `check_no_cycles` still raises (it inspects both).
This is a **conservative** check — it might report cycles
in versions that wouldn't actually be selected during
resolution.

More precise would be to check only the resolved graph.
But that requires resolving first, which requires
avoiding the cycle... chicken-and-egg. The conservative
check is correct (it never misses a real cycle) but
might produce false positives (flagging a cycle in an
unused version).

In practice, if any version of a package has a cycle,
that's usually a bug in the pool and should be
flagged regardless. So the conservative check is
appropriate.

## Tests

`pytest -v` runs 16 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_acyclic_returns_none` | `find_cycle` returns None on acyclic graph |
| `test_empty_returns_none` | Empty graph returns None |
| `test_two_node_cycle` | Two-node cycle returns `[a, b, a]` or similar |
| `test_self_cycle` | Self-loop returns `[a, a]` |
| `test_three_node_cycle` | Three-node cycle returns all three |
| `test_acyclic_pool_passes` | `check_no_cycles` passes on acyclic pool |
| `test_empty_pool_passes` | Empty pool passes |
| `test_two_package_cycle_raises` | Two-package cycle raises `CycleError` |
| `test_self_cycle_raises` | Self-loop raises `CycleError` |
| `test_three_package_cycle_raises` | Three-package cycle raises |
| `test_cycle_in_one_version_raises` | Conservative: any cycle in pool raises |
| `test_acyclic_pool_resolves` | `resolve_with_cycle_check` works on acyclic |
| `test_cyclic_pool_raises_before_resolution` | `resolve_with_cycle_check` raises `CycleError` |
| `test_self_cycle_raises` | Same, self-loop case |
| `test_cycle_error_has_cycle_attribute` | `CycleError.cycle` has the cycle |
| `test_cycle_error_str_mentions_nodes` | `str(CycleError)` includes node names |

The `test_cycle_in_one_version_raises` test verifies the
conservative behavior: if a cycle exists in *any* version,
`check_no_cycles` raises. This is intentional — see
"Conservative check" above.

## Implementation notes

- **Conservative check.** `check_no_cycles` unions
  dependencies across all versions of all packages. A
  cycle in any version (even one that wouldn't be
  selected) is flagged. This is correct (never misses)
  but might report unused cycles. If you want
  precise (only cycles in actually-resolved graphs)
  checking, you'd need to resolve first — which is
  what Day 6's resolver does, at the risk of
  infinite recursion on cycles.

- **Day 6's resolver doesn't crash on cycles (usually).**
  The `if name in assignment: return` check prevents
  most infinite recursion. What it *does* do is: try
  one version, recurse on its deps, and if a dep is
  already assigned, skip it. This terminates. But it
  might produce a wrong result (not actually resolving
  the cycle's constraints properly), or if there's
  version churn (trying version A, backtracking,
  trying version B, which has a different dep that
  recurses back to A's *unassigned* state), it can
  recurse deeply. The pre-pass catches this case
  cleanly.

- **Cycle message format.** `CycleError` carries a
  `.cycle` attribute with the list of nodes (first
  repeated at end to close the loop). `str(CycleError)`
  produces "cycle detected: a -> b -> c -> a". Callers
  can catch `CycleError` and inspect `.cycle` for
  structured access.

- **Day 8 imports from Days 1-7 inline.** Following the
  copy-per-day convention, `cycle_detector.py` includes
  copies of all prior code so the folder is
  self-contained. The `find_cycle` function is a copy
  of Day 2's version (also present in Day 7's
  `constraint_error.py`, though that copy might be
  re-exported differently).

- **No cycle in the *resolved* graph.** If `check_no_cycles`
  passes, the resolved graph is acyclic by construction
  (it's a subgraph of the pool's graph). So `_topological_order`
  inside `resolve` won't hit a `CycleError` — the
  pre-pass caught any potential cycles. This means
  `resolve` can assume acyclic input, and its internal
  `_topological_order` check becomes a defensive
  assertion (never fires if pre-pass ran).

- **`resolve_with_cycle_check` is the "safe" resolver.**
  It's a thin wrapper: check cycles, then resolve.
  Callers who want cycle protection should use this
  instead of `resolve` directly. Callers who want the
  fast path (assume acyclic) can use `resolve`.

- **No cycle detection during resolution.** The
  pre-pass runs once at the start. During resolution,
  if the pool is acyclic but the *resolution* somehow
  creates a cycle (impossible in this model, since
  resolution only assigns packages and their deps from
  the pool — all edges come from the pool), no runtime
  check is done. If you extend the resolver to add
  synthetic dependencies (e.g., from a lockfile merge),
  you'd want runtime cycle detection too.

- **Performance.** Building the graph is O(packages ×
  versions × deps) — same as `to_graph` from Day 5.
  `find_cycle` is O(V + E) — linear in the graph size.
  Both are negligible for typical pools (hundreds of
  packages). No performance claims beyond "fast".

## What you can extend

- **Precise (resolver-integrated) cycle detection**:
  instead of a pre-pass, detect cycles during
  resolution and report them precisely (the cycle
  that actually occurred in a candidate resolution).
  More complex because the cycle might only appear
  in one version path.
- **Conflict-driven cycle avoidance**: when a cycle
  is detected in one version, try a different version
  of the same package. This is what real resolvers do
  (they don't give up on the first cycle — they
  backtrack to a version without the cycle).
- **Cycle suggestion**: when a cycle is found, suggest
  a fix ("remove the dependency from a 1.0 to break
  the cycle"). Requires a deeper analysis.
- **Cycle detection in the resolved graph** (not just
  the pool): after resolution, check that no cycles
  exist in the final assignment. Redundant if
  `check_no_cycles` ran, but useful as an assertion.
- **Partial cycle reporting**: if the pool has multiple
  independent cycles, report all of them, not just
  the first. Requires finding all strongly connected
  components (Tarjan's algorithm).
- **Cycle through version constraints**: if
  `a 1.0 depends on b >= 2.0` and `b 2.0 depends on
  a >= 1.0`, and no other versions exist, the cycle
  is a hard error. If alternate versions exist, the
  resolver might be able to avoid the cycle by picking
  different versions. Day 8's pre-pass flags the cycle
  conservatively; a smarter resolver would try
  alternate versions.
- **Integration with Day 7's ConflictError**: when
  cycle detection fails, produce a message similar to
  Day 7's `Conflict.explain()` — mentioning the
  cycle's path and which packages are involved.

## Assumptions to verify

- **The pool is small.** Building the full dependency
  graph (all packages, all versions) and running DFS is
  O(V + E) — fine for hundreds of packages. For tens of
  thousands (like a full PyPI mirror), the check might
  be slow. The demo assumes small pools.
- **No cycles in the test pools except the specific
  ones tested.** The "acyclic" tests use graphs that
  genuinely have no cycles. The "cyclic" tests have
  specific cycle cases (self, 2-node, 3-node).
  No test has an accidental cycle elsewhere.
- **`find_cycle` returns *a* cycle, not the shortest.**
  DFS finds cycles in the order it explores the graph.
  If a graph has multiple cycles, only one is reported.
- **The pre-pass is conservative (reports cycles
  in any version).** This is intentional. If you want
  precise checking (only cycles in actually-used
  versions), you need a different algorithm.
- **Python 3.10+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies.
- **No performance claims.** The pre-pass is O(packages
  × versions × deps + graph traversal), which is
  negligible for test pools. No benchmark numbers are
  claimed.
- **The `resolve_with_cycle_check` wrapper is
  recommended.** Callers who don't want cycle
  protection should use `resolve` directly (Day 6).
  Callers who want safety should use
  `resolve_with_cycle_check`.
- **Cycle detection works on the *pool*, not on the
  *resolved* graph.** This is the design choice made
  in Day 8. If a cycle exists only in an unused
  version, it's still flagged. This is a conservative
  "fail early" strategy. See "Conservative check".

## Commit message

```
Day 8: cycle_detection — pre-pass cycle detection with clear error messages
```
