# Day 6 — resolver

The **resolver proper**: given a set of packages with version
metadata and constraints, find a version assignment that
satisfies all constraints. This is the capstone of the
five-layer roadmap, using Day 1 (graph), Day 2 (toposort),
Day 3 (version), Day 4 (constraint), and Day 5 (metadata)
together.

## Build and run

```
pip install pytest
cd day-06-resolver
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The problem

Given:
- A **pool** of available packages: for each package name,
  a list of `PackageMetadata` (each with a version and
  its own dependency constraints).
- A **root** package to resolve.

Find:
- A version for every package in the transitive closure of
  the root that satisfies **all** constraints on that
  package (from any package that depends on it).
- A valid **install order** (dependencies before dependents).

### The algorithm

Backtracking search:

```
resolve(root):
    if root is already assigned:
        return success
    if root not in pool:
        raise ResolutionError
    for meta in pool[root]:
        if meta.version doesn't satisfy all constraints on root:
            continue
        assign root = meta
        add meta's constraints on its dependencies
        try:
            for dep in meta.dependencies:
                resolve(dep.name)
            return success
        except ResolutionError:
            # backtrack
            unassign root
            remove meta's constraints
    # no version worked
    raise ResolutionError
```

Key details:

- **Backtracking on failure.** If a chosen version of a
  package leads to a contradiction downstream (a later
  package can't satisfy all constraints), the resolver
  unassigns and tries the next version.
- **Constraints accumulate.** If two packages both depend
  on `x`, both constraints apply. The resolver tracks
  constraints per package name.
- **Order matters.** The first version that works (in
  pool order) is picked. Different pool orders can
  produce different assignments — both valid, but
  different. This is why the tests sometimes check
  "version >= X" rather than an exact version.

### Example

Given:

```python
pool = {
    "app": [
        parse_metadata("name: app\nversion: 2.0\ndepends: x >= 3.0"),
        parse_metadata("name: app\nversion: 1.0\ndepends: x >= 1.0"),
    ],
    "x": [
        parse_metadata("name: x\nversion: 1.0"),
        parse_metadata("name: x\nversion: 2.0"),
    ],
}
```

Resolution:
1. Try `app = 2.0` (first in pool order).
2. Its dependency: `x >= 3.0`. No x version satisfies.
3. Backtrack. Try `app = 1.0`.
4. Its dependency: `x >= 1.0`. Try `x = 1.0` — succeeds.
5. Assignment: `{app: 1.0, x: 1.0}`.

Install order: `[x, app]` (x before app).

## Tests

`pytest -v` runs 12 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_single_package_no_deps` | Single package, no dependencies |
| `test_single_package_pick_highest` | Picks first version in pool (not necessarily highest) |
| `test_two_packages_with_dep` | `app -> lib` resolves correctly |
| `test_three_package_chain` | `a -> b -> c` installs in `[c, b, a]` order |
| `test_diamond_dependency` | Diamond `app -> {x, y} -> z` resolves correctly |
| `test_constraint_filters_versions` | `>= 2.0` excludes 1.0 |
| `test_constraint_forces_backtrack` | First version fails, second succeeds |
| `test_multiple_constraints_same_package` | Two constraints on `x` both applied |
| `test_unsatisfiable_constraints` | Raises `ResolutionError` when nothing fits |
| `test_backtrack_to_alternative_app_version` | Backtrack to app 1.0 when app 2.0 fails |
| `test_missing_root_in_pool` | Raises `ResolutionError` for missing root |
| `test_missing_dependency_in_pool` | Raises `ResolutionError` for missing dep |
| `test_install_order_is_valid_toposort` | Install order is a valid topological sort |

The `test_backtrack_to_alternative_app_version` test is the
most important: it verifies that the resolver backtracks
correctly when a constraint can't be satisfied with the
first version tried.

## Implementation notes

- **The resolver picks the first version that works.**
  `pool[name]` is iterated in order, and the resolver
  returns the first version that leads to a valid
  complete assignment. This is NOT "pick the highest
  version" — it's "pick the first version in the pool
  that works." To get "pick highest first", sort each
  pool list in descending version order before calling
  `resolve`.

- **No preference for newer versions.** Real package
  managers (pip, cargo) prefer the newest version
  that satisfies constraints. The demo doesn't — it
  takes the first working version. Adding "sort pool
  by version descending" would change this behavior.
  The `test_single_package_pick_highest` test
  explicitly verifies the current behavior (first in
  pool, not highest version).

- **Backtracking is exhaustive but not optimized.**
  The resolver tries versions in pool order. If the
  first fails, it tries the next. This works for small
  pools; for large pools with many interdependent
  packages, a smarter search order (conflict-driven
  clause learning, SAT solver, dependency-directed
  backtracking) would be much faster. Not needed for
  the demo.

- **No cycle detection in the resolver itself.** If
  the package graph has a cycle (`a depends: b` and
  `b depends: a`), the resolver's `_resolve` function
  would loop infinitely. The `test_install_order_is_valid_toposort`
  test doesn't have a cycle. A production resolver
  would detect cycles early (using Day 2's `find_cycle`
  or a visited-set) and raise an error. This demo
  assumes acyclic graphs — the tests all use acyclic
  inputs. Adding cycle detection is a small extension
  (check `find_cycle` on the pool before resolving,
  or track visited packages during recursion).

- **The `_topological_order` helper is a copy of Day 2's.**
  It's not imported from `day-02-toposort/` because
  the copy-per-day convention makes each folder
  self-contained. If you want to avoid duplication,
  you'd switch to single-source (which would require
  PYTHONPATH setup). The current approach is simpler
  but duplicates ~30 lines of code.

- **Constraints on a package are checked against all
  constraints accumulated so far.** The `_satisfies_all`
  helper iterates `constraints.get(name, [])` and checks
  each. This is O(number of constraints on that package)
  per version tried.

- **Backtracking removes the failed assignment AND
  the constraints it added.** This is important: if
  `app = 2.0` adds `x >= 3.0` and fails, we need to
  remove that constraint before trying `app = 1.0`
  (which adds `x >= 1.0`). The code does this in
  reverse order (LIFO) to maintain constraint stack
  consistency.

- **The `Resolution` dataclass includes both the
  assignment and the install order.** The assignment
  is a dict mapping name to `PackageMetadata` (so you
  can inspect the chosen version and its dependencies).
  The install order is a list of names in dependency
  order (for actually installing).

- **`ResolutionError` is a single exception type for
  all resolution failures.** Missing root, missing
  dependency, unsatisfiable constraints — all raise
  `ResolutionError`. A more granular design would
  have separate exceptions for "missing package" vs
  "unsatisfiable constraints" (which are different
  failure modes with different user-facing messages).
  Not needed for the demo.

- **The resolver doesn't handle "extras" or "optional
  dependencies."** Some package systems allow a package
  to declare optional dependencies that are only
  installed if requested (e.g., `pip install foo[all]`).
  Not implemented.

- **The resolver doesn't handle "conflicts" directly.**
  A conflict (two packages requiring incompatible
  versions of a third) is detected implicitly when
  no version of the third satisfies both constraints.
  The error message is generic ("no satisfying version
  for X"), not specific ("X 1.0 conflicts with Y").
  Better error messages are a future extension.

- **No performance claims.** The resolver's complexity
  is O(versions^packages) worst case (backtracking
  search). For small graphs (the tests have 2-4 packages
  with 1-3 versions each), it's instant. For larger
  graphs, exponential blowup is possible. The README
  doesn't claim any performance properties.

## What you can extend

- **Version preference**: sort pool by version descending,
  so "highest version that works" is picked. This matches
  what pip and cargo do.
- **Cycle detection**: check the pool for cycles before
  resolving, and raise `ResolutionError` (or a
  `CycleInDependenciesError`) if one is found.
- **Better error messages**: when backtracking fails,
  report which constraints conflicted. E.g., "x 1.0
  requires y >= 2.0, but x 2.0 requires y < 2.0; no
  y version satisfies both."
- **Conflict-driven clause learning (CDCL)**: when a
  conflict is detected, learn a clause from it and
  use it to prune future searches. This is what modern
  SAT-based resolvers do (PubGrub, libsolv).
- **Version ranges with preferences**: sometimes "use
  1.x if available, else 2.x" (not just "highest").
  Requires a preference function.
- **Multiple root packages**: resolve a set of roots
  simultaneously, not just one. Slightly more complex
  backtracking.
- **Integration with real package managers**: read
  `pyproject.toml` from installed packages, build the
  pool from a directory of metadata files.
- **Lockfile output**: write the resolved assignment
  to a `lock.json` or `package-lock.json`-style file,
  so future installs use the same versions.
- **Install simulation**: actually run `pip install`
  on the resolved set (in a subprocess), or print
  the `pip install` command.
- **Incremental resolution**: if you add one new
  package to the roots, reuse the existing assignment
  rather than re-resolving from scratch.

## Assumptions to verify

- **The pool is acyclic.** If a cycle exists in the pool
  (some package depends transitively on itself), the
  resolver's recursion will infinite-loop. The tests
  are all acyclic, but the code doesn't check. Add
  cycle detection before trusting it on arbitrary
  input.
- **Constraints are correctly propagated.** Every
  package's constraints are added when it's assigned
  and checked before any version of a dependent
  package is chosen. The tests verify this on small
  graphs; a larger test (with more packages and
  constraints) would catch subtle bugs.
- **Install order is a valid topological sort.**
  The `_topological_order` helper uses Kahn's
  algorithm (copied from Day 2). The `test_install_order_is_valid_toposort`
  test verifies this on a diamond graph. If a bug
  is introduced in the copy, this test should catch it.
- **No performance claims beyond "instant for test
  cases".** Resolution complexity is exponential in
  the worst case. The tests use small pools.
- **Python 3.9+.** Uses modern generic type syntax.
  `from __future__ import annotations` allows running
  on 3.7/3.8 (untested).
- **`pytest` is installed.** No other third-party
  dependencies.
- **The copy-per-day convention is followed.** The file
  `resolver.py` includes inlined copies of Days 1-5.
  If you find a bug in an inlined copy (e.g., a version
  comparison bug from Day 3), you'd need to fix it in
  multiple places. The tests are the first line of
  defense; a bug that breaks a test would be caught.

## Commit message

```
Day 6: resolver — backtracking version assignment satisfying all constraints
```
