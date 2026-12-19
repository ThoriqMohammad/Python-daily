# Day 7 — better_errors

Better error messages for the Day 6 resolver. When resolution
fails, instead of "no satisfying version for X", the resolver
now reports a **`Conflict`**: which package couldn't be
resolved, which constraints were imposed (and by whom), and
which versions were available. This turns a generic failure
into a debuggable explanation.

## Build and run

```
pip install pytest
cd day-07-better-errors
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The problem with Day 6's errors

Day 6's resolver raised:

```
ResolutionError: no satisfying version for 'x'
```

That tells you *what* failed (package `x`) but not *why*.
Was `x` missing from the pool? Were there constraints on `x`
that no version satisfied? Which constraints? Who imposed
them?

### The fix: Conflict objects

Day 7 introduces two new types:

**`ConstraintSource`** — one constraint's origin: which
package imposed it, and what the constraint was.

```python
cs = ConstraintSource(requirer="app", constraint=Constraint.parse(">= 3.0"))
str(cs)  # "app requires >= 3.0"
```

**`Conflict`** — a single package's failure, with all the
constraints that were imposed on it and all the versions
that were available.

```python
conflict = Conflict(
    package="x",
    constraints=(
        ConstraintSource("app", Constraint.parse(">= 3.0")),
    ),
    available_versions=(Version.parse("1.0"), Version.parse("2.0")),
)
```

**`ConflictError`** — a subclass of `ResolutionError` that
carries a `Conflict`. Its `str()` calls `conflict.explain()`,
which produces a multi-line human-readable message.

### The explanation

`Conflict.explain()` produces:

```
cannot satisfy constraints on 'x'
  app requires >= 3.0
  available versions: 1.0, 2.0
  -> NO version satisfies 'app requires >= 3.0'
  -> NO version satisfies all constraints together
```

That's the message a user sees. It tells them:
- Which package failed (`x`)
- Which constraints were on it (`app requires >= 3.0`)
- Which versions were available (`1.0, 2.0`)
- Why nothing worked (both the per-constraint check
  and the all-together check)

### Example

Day 6 error (generic):
```
ResolutionError: no satisfying version for 'x'
```

Day 7 error (with conflict):
```
ConflictError: cannot satisfy constraints on 'x'
  app requires >= 3.0
  available versions: 1.0, 2.0
  -> NO version satisfies 'app requires >= 3.0'
  -> NO version satisfies all constraints together
```

For a multi-constraint conflict:

```
ConflictError: cannot satisfy constraints on 'x'
  app requires >= 2.0
  y requires < 2.0
  available versions: 1.0, 2.0
  -> NO version satisfies all constraints together
```

Here `>= 2.0` and `< 2.0` are individually satisfiable (by
2.0 and 1.0 respectively), but no single version satisfies
*both*. The message makes this clear.

## Tests

`pytest -v` runs 14 tests across six classes.

| Test | What it verifies |
|------|------------------|
| `test_conflict_with_unsatisfiable_constraint` | `ConflictError` raised, `package` and `requirer` correct |
| `test_conflict_explanation_mentions_versions` | Message includes "available versions" |
| `test_conflict_explanation_mentions_requirer` | Message includes the requirer's name |
| `test_two_conflicting_constraints` | Two requirers on same package both appear |
| `test_successful_resolution` | No error on successful resolution |
| `test_success_with_multiple_constraints` | Two constraints both satisfied by same version |
| `test_missing_root_gives_resolution_error` | Missing root raises `ResolutionError` |
| `test_missing_root_includes_requirer_context` | Message mentions the missing package name |
| `test_missing_dependency` | Missing dep message includes both dep and requirer |
| `test_backtrack_with_better_errors` | Backtracking still works |
| `test_str_with_constraint` | `ConstraintSource.__str__` includes requirer and constraint |
| `test_str_without_constraint` | Empty constraint shows "(no constraint)" |

The `test_two_conflicting_constraints` test is the
interesting one: it verifies that when two different
requirers impose incompatible constraints on the same
package, both appear in the conflict explanation.

## Implementation notes

- **`ConflictError` is a `ResolutionError` subclass.** Callers
  that catch `ResolutionError` (as Day 6 code does) still
  catch `ConflictError`. Callers that want the conflict
  detail catch `ConflictError` specifically. This is a
  backward-compatible extension.

- **Missing packages raise plain `ResolutionError`, not
  `ConflictError`.** If a package isn't in the pool at all
  (no versions to try), the failure is a "package missing"
  error, not a "constraint conflict." The message includes
  the requirer's name for context. A more granular design
  would have a `MissingPackageError` subclass; Day 7 keeps
  it as plain `ResolutionError`.

- **The conflict is built at the point where all versions
  of a package have been tried and failed.** The `_resolve`
  function records all constraints on `name` (from the
  `constraints` dict), builds a `Conflict`, and raises
  `ConflictError`. Earlier backtracking (deeper in the
  recursion) may have already raised `ConflictError` for
  other packages; the top-level conflict is the one that
  propagates to the caller.

- **Backtracking doesn't retry after a `ConflictError` at
  the same level.** Once a package's versions are all tried
  and failed, the resolver gives up (raises). This is
  correct: no version of that package works, so no
  backtracking at that level can help. Higher levels
  (callers of `_resolve`) catch `ConflictError` and try
  their next version.

- **`Conflict.explain()` reports both "per-constraint" and
  "all-together" failures.** If a single constraint rules
  out everything, the first check catches it. If each
  constraint individually has candidates but no version
  satisfies all of them, the second check catches it.
  Both messages appear (or only the relevant one).

- **The conflict includes ALL constraints on the package,
  not just the ones that failed.** If `x` has constraints
  from `app` (>= 2.0), `y` (< 2.0), and `z` (== 3.0),
  all three appear in the conflict explanation, even if
  only two of them were incompatible. This is more
  information than strictly needed, but it gives a
  complete picture of why `x` couldn't be resolved.

- **The `available_versions` in `Conflict` is the whole
  pool list, not the filtered-down candidates.** Day 6's
  resolver filters `pool[name]` against constraints; Day 7
  shows the *original* pool list so the user sees what
  versions exist. This is more useful for debugging
  ("I see 1.0 and 2.0 available, but I need 3.0 —
  that's why it failed").

- **No `__str__` on `Conflict` itself.** `Conflict.explain()`
  produces the multi-line message, and `ConflictError.__init__`
  calls `explain()` to populate the exception message.
  Calling `str(conflict)` returns the default dataclass
  repr, which is less readable. If you want `str(conflict)`
  to be the explanation, add a `__str__` method:

  ```python
  def __str__(self) -> str:
      return self.explain()
  ```

  Not done in Day 7 to keep the dataclass repr available
  for debugging; `explain()` is the explicit method.

- **`ConstraintSource` includes the requirer's name as a
  string, not a `PackageMetadata`.** This is simpler and
  allows building a conflict from constraint data alone
  (without holding references to `PackageMetadata` objects).
  If you need the full metadata, you'd need a lookup.

- **No conflict aggregation.** If multiple packages fail
  independently (e.g., `x` has no valid version AND `y`
  has no valid version), only one conflict is reported
  (whichever is found first during search). A
  better-resolution-experience resolver would collect all
  conflicts and report them together. Not implemented.

## What you can extend

- **`Conflict.__str__`**: add a method that returns
  `self.explain()`, so `str(conflict)` produces the
  explanation. Currently `ConflictError` has the message,
  but `Conflict` itself has the dataclass repr.
- **Include the resolution path**: when a conflict occurs
  at depth N (after assigning N-1 packages), report the
  full assignment path that led to it. This helps debugging
  complex resolutions.
- **`MissingPackageError`**: separate class for "package
  not in pool" vs. "constraints unsatisfiable." Different
  messages, different suggestions for the user.
- **Conflict aggregation**: collect all conflicts instead
  of stopping at the first. Useful for "here's everything
  that's broken" reports.
- **Version suggestion**: when no version satisfies,
  suggest the closest available. "No version satisfies
  >= 3.0; closest available is 2.0."
- **Full backtracking trace**: log every version tried
  and every conflict encountered. Useful for debugging
  why the resolver chose a specific version.
- **Conflict as structured data**: instead of
  `explain()` returning a string, return a list of
  structured items (dicts or objects) so callers can
  format the conflict however they want.
- **Better error for cycles**: if the pool has a
  dependency cycle, Day 6's resolver infinite-loops.
  Day 7 doesn't fix this (it's a separate issue), but
  adding cycle detection would be a natural extension.
- **Comparison with real resolvers**: pip's error
  messages are more sophisticated. Look at `pip install`
  output when a conflict occurs — it uses the
  `packaging` library's `SpecifierSet` and produces
  multi-line reports similar to Day 7's.

## Assumptions to verify

- **`ConflictError` subclasses `ResolutionError`.** This
  preserves backward compatibility with Day 6 callers
  (they catch `ResolutionError` and still work). If you
  want to distinguish "conflict" from "missing package"
  at the catch site, catch `ConflictError` specifically.
- **The conflict message is built at the point of failure.**
  `Conflict.explain()` is called inside `ConflictError.__init__`
  and the resulting string is the exception message.
  Subsequent modifications to the `Conflict` object
  (it's frozen, so none) wouldn't change the message.
- **The resolver stops at the first conflict.** If a
  conflict occurs deep in the search (after many
  backtracking steps), Day 7 reports that conflict,
  not a "here's everything that went wrong" summary.
  This is the same behavior as Day 6 (just with better
  detail per conflict).
- **Day 7 doesn't fix missing-package errors.** If a
  required package isn't in the pool, Day 7 raises
  `ResolutionError` (not `ConflictError`) with a
  message that includes the requirer's name. This is
  a small improvement over Day 6's message, but it's
  still a "missing package" error, not a "conflict."
- **The tests don't check the exact format of the
  message.** They check that the message includes
  specific substrings ("x", "available versions",
  "app"). If you change `explain()` to format
  differently (e.g., use "Versions:" instead of
  "available versions:"), the tests would fail.
  This is intentional — the format is part of the
  API, and the tests pin it down.
- **Python 3.9+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies.
- **No performance claims.** The resolver's complexity
  is unchanged from Day 6 (backtracking, O(versions^packages)
  worst case). Day 7 only adds conflict construction,
  which is O(constraints) per failure — negligible.

## Commit message

```
Day 7: better_errors — conflict reporting with requirer and version context
```
