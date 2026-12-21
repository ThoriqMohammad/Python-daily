# Day 9 — version_preference

Version preference in the resolver. Day 6's resolver picks
the *first* version in the pool that works, not the *highest*.
Day 9 adds a `VersionPreference` policy: sort each package's
version list before resolution, so the resolver picks the
preferred version.

## Build and run

```
pip install pytest
cd day-09-version-preference
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The problem

Day 6's resolver:

```python
for meta in pool[name]:   # pool order matters
    if not satisfies_constraints(meta):
        continue
    # try this version
```

If `pool["foo"]` is `[1.0, 3.0, 2.0]` (arbitrary order), the
resolver picks `1.0` — the first that works. Not the highest,
not the lowest, just whatever comes first.

Real package managers pick the newest compatible version.
Given `foo >= 1.0` and versions `[1.0, 2.0, 3.0]`, pip
picks `3.0`, cargo picks `3.0`, npm picks `3.0`. Day 6's
resolver picks `1.0` because it's first in the list.

### The fix: sort the pool

`VersionPreference` is a small dataclass holding:

- `name`: descriptive name (for logs / repr)
- `key`: function returning the sort key (from a `PackageMetadata`)
- `reverse`: whether to sort descending

Two built-in preferences:

- **`highest_first()`**: `key=lambda m: m.version`, `reverse=True`.
  Sort descending. Resolver picks the highest version.
- **`lowest_first()`**: `key=lambda m: m.version`, `reverse=False`.
  Sort ascending. Resolver picks the lowest version.

`apply_preference(pool, pref)` returns a new pool with each
package's version list sorted. The original pool is not
modified.

`resolve_with_preference(root, pool, pref)` is the resolver
wrapper: sorts the pool, then calls Day 6's `resolve`. The
resolver itself doesn't change — the preference is applied
as a pre-processing step.

### Why this works

The resolver's algorithm iterates the pool in order and
returns the first version that leads to a valid complete
assignment. If the pool is sorted descending, the first
version tried is the highest — so the resolver picks the
highest. If that leads to a conflict downstream, it
backtracks to the next-highest, and so on.

This is exactly what pip does, modulo the specifics of
pip's resolution algorithm (which is more sophisticated
than Day 6's — it uses SAT-based resolution via resolvelib
for complex cases). For simple dependency graphs, "sort
descending then backtrack" is correct.

### Example

Given:

```python
pool = {
    "foo": [
        parse_metadata("name: foo\nversion: 1.0"),
        parse_metadata("name: foo\nversion: 3.0"),
        parse_metadata("name: foo\nversion: 2.0"),
    ]
}
```

Without preference:
```python
result = resolve("foo", pool)
result.assignment["foo"].version  # 1.0 (first in pool)
```

With `highest_first`:
```python
result = resolve_with_preference("foo", pool, highest_first())
result.assignment["foo"].version  # 3.0 (highest)
```

With `lowest_first`:
```python
result = resolve_with_preference("foo", pool, lowest_first())
result.assignment["foo"].version  # 1.0 (lowest)
```

### Backtracking with preference

If the highest version leads to a conflict, the resolver
backtracks to the next-highest. Given:

```
app depends: x >= 2.0, y
y depends:   x < 3.0
x versions:  1.0, 2.0, 3.0
```

`highest_first` sorts `x` as `[3.0, 2.0, 1.0]`. The resolver
tries 3.0 first:
- `3.0 >= 2.0` ✓ (app's constraint)
- `3.0 < 3.0` ✗ (y's constraint)

So `3.0` fails. Backtrack. Try `2.0`:
- `2.0 >= 2.0` ✓
- `2.0 < 3.0` ✓

`2.0` succeeds. The resolver picks `2.0`. This is the
"highest compatible version" — the highest that satisfies
ALL constraints, not just the highest overall.

## Tests

`pytest -v` runs 13 tests across three classes.

| Test | What it verifies |
|------|------------------|
| `test_highest_first_sorts_descending` | `highest_first()` has `reverse=True` |
| `test_lowest_first_sorts_ascending` | `lowest_first()` has `reverse=False` |
| `test_apply_preference_highest` | Sorts pool descending |
| `test_apply_preference_lowest` | Sorts pool ascending |
| `test_apply_preference_does_not_modify_original` | Original pool unchanged |
| `test_highest_first_picks_newest` | `resolve_with_preference` picks highest |
| `test_lowest_first_picks_oldest` | Picks lowest |
| `test_highest_first_respects_constraints` | Picks highest that satisfies constraints |
| `test_highest_first_backtracks_on_conflict` | Picks highest that satisfies ALL constraints |
| `test_default_preference_is_highest` | Default preference is `highest_first` |
| `test_highest_first_with_prerelease` | Pre-release ordering works correctly |
| `test_highest_first_unsatisfiable` | Raises `ConflictError` |
| `test_missing_package` | Raises `ResolutionError` |
| `test_without_preference_uses_pool_order` | Day 6 resolver still picks first-in-pool |
| `test_with_preference_uses_sorted_order` | Same pool, different preference = different result |

The `test_highest_first_backtracks_on_conflict` test is the
most important: it verifies that preference doesn't override
constraints. The resolver still respects constraints; it just
tries higher versions first.

## Implementation notes

- **Preference is applied as a pool sort, not a resolver
  modification.** This is a "pre-processing" approach:
  sort the pool, then run the unchanged resolver. It's
  simpler than threading a preference parameter through
  the resolver's recursion, and it has the same effect
  (the resolver iterates in sorted order).

- **A Day 6 bug surfaced here.** The copied resolver
  returned early for already-assigned packages without
  rechecking new constraints, and its recursion finished
  one dependency before starting the next, so a late
  constraint could not force an earlier choice to change.
  `test_highest_first_backtracks_on_conflict` caught it:
  `x = 3.0` was picked despite `x < 3.0`. The resolver
  here now processes a work list and rechecks assigned
  packages, so backtracking is truly chronological.

- **`apply_preference` returns a new pool.** The original
  is not modified. This is a functional-style design:
  the caller can hold the original pool and try different
  preferences without corrupting shared state.

- **`resolve_with_preference` defaults to `highest_first`**
  if no preference is passed. This matches pip/cargo/npm
  behavior. Callers who want Day 6's original behavior
  (first-in-pool) should call `resolve` directly, not
  `resolve_with_preference`.

- **The `VersionPreference` dataclass is frozen.** It
  could have been a function (higher-order) instead of
  a dataclass with a key function. The dataclass form is
  slightly more verbose but gives a name (for logging:
  "resolved using highest_first preference"), which is
  useful for debugging.

- **`key=lambda m: m.version` returns a `Version` object.**
  `Version` is comparable (via `__lt__` from Day 3), so
  `sorted(..., key=lambda m: m.version, reverse=True)`
  works. Python's sort compares the `Version` objects
  using their `__lt__` method.

- **Pre-release ordering works correctly.** Per Day 3,
  `1.0rc1 < 1.0` (pre-release before final). So sorting
  descending gives `[1.0, 1.0rc1, 0.9]` — the final
  release of 1.0 is "highest", followed by the release
  candidate, followed by 0.9. `test_highest_first_with_prerelease`
  verifies this.

- **No "prefer stable over pre-release" policy.** Some
  package managers (pip with `--pre` vs. default) prefer
  stable versions over pre-releases, even if a pre-release
  is "higher" (e.g., `2.0rc1` vs `1.9` — pip's default
  would pick `1.9` because `2.0rc1` is a pre-release).
  Day 9 doesn't implement this; `highest_first` picks
  `2.0rc1` because `2.0rc1 > 1.9`. A "stable_only"
  preference could be added: `key=lambda m: (0 if m.version.pre is not None else 1, m.version)` — this puts pre-releases before finals in the descending sort (so finals win).

- **No "prefer specified version" policy.** pip allows
  `pip install foo==1.5.0` to pin a version. Day 9's
  `highest_first` would still pick `1.5.0` if the
  constraint is `== 1.5.0` (the resolver filters out
  non-matching versions before picking). So exact-version
  pinning works via the constraint, not via the
  preference. A preference that prefers a specific
  version regardless of constraints is not implemented.

- **`resolve_with_preference` doesn't check cycles
  first.** It calls Day 6's `resolve` (not Day 8's
  `resolve_with_cycle_check`). If you want both cycle
  detection and preference, you'd need to compose:
  `check_no_cycles(pool); resolve_with_preference(...)`.
  Day 9 leaves composition to the caller.

- **Preference doesn't affect conflict messages.** If
  resolution fails, the `ConflictError` from Day 7
  reports the constraints and available versions
  (unsorted). The preference isn't mentioned in the
  error. A "which versions were tried?" message would
  be more informative with preference info. Not
  implemented.

- **The pool dict is not copied on each recursive call.**
  `apply_preference` creates a new dict (shallow copy of
  the top-level dict; the value lists are new sorted
  lists). The resolver recurses into the sorted pool.
  Memory cost is small (one new list per package).

## What you can extend

- **`stable_only` preference**: prefer non-pre-release
  versions over pre-releases. The key function would
  be `lambda m: (0 if m.version.pre else 1, m.version)`.
- **`prefer_specific(name, version)`**: prefer a specific
  version of a specific package (overrides highest/lowest).
  Useful for "I know 1.5.0 works, use that."
- **`prefer_by_age`**: track package "age" (release date)
  and prefer by recency. Not modeled in the current
  `PackageMetadata` (no date field). Would require
  extending `PackageMetadata`.
- **`prefer_pinned_from_lockfile`**: given a `package-lock.json`-style
  file, prefer the versions from the lockfile. Preserves
  reproducible builds across installs.
- **`no_preference`**: a preference that does nothing
  (returns the pool as-is). Useful as a default argument.
- **Composition**: `ComposePreferences` that chains
  multiple preferences (e.g., "highest first, but stable
  only, but prefer lockfile versions if present").
- **Conflict reporting with preference**: when resolution
  fails, show the preference order — "tried 3.0 (failed
  because < 3.0), tried 2.0 (succeeded)". Requires
  tracking the resolver's trace.
- **Preference-aware backtracking**: if the highest
  version of `x` fails, try to find a version of `y`
  that works with `x = highest`. This is "conflict-driven
  search" — try to resolve conflicts by adjusting the
  *other* package's version first, before downgrading
  `x`. More sophisticated than Day 9's simple backtrack.

## Assumptions to verify

- **`highest_first` picks the highest version that
  satisfies ALL constraints.** If the highest version
  fails a constraint (from some package), the resolver
  backtracks to the next-highest that satisfies. This
  is correct for most "pick newest" policies, but note
  that real resolvers might prefer to renegotiate
  *other* packages' versions before downgrading `x`.
  Day 9's resolver does not — it downgrades `x` first
  (because the backtracking order is: try x@highest,
  if fails, try x@next-highest). This is a valid but
  not necessarily optimal resolution strategy.
- **The default preference is `highest_first`.** This
  matches pip/cargo/npm. If you want Day 6's original
  "first-in-pool" behavior, call `resolve` directly
  (not `resolve_with_preference`).
- **`Version.__lt__` from Day 3 is used for sorting.**
  Pre-releases sort before finals (`1.0rc1 < 1.0`),
  trailing zeros are ignored (`1.0 == 1.0.0`), etc.
  The preference relies on these semantics.
- **No stable-only or pre-release filtering.** Pre-releases
  are candidates for "highest" — if `2.0rc1` is the highest
  version in the pool, `highest_first` picks it. A
  `stable_only` preference would exclude it. Not
  implemented.
- **The original pool is not modified.** `apply_preference`
  returns a new pool with sorted lists. Callers who hold
  a reference to the original pool see it unchanged.
  This is a "no surprise mutation" design.
- **Python 3.9+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies.
- **No performance claims.** Sorting is O(k log k) where
  k is the number of versions of a package. Backtracking
  complexity is unchanged from Day 6. The README doesn't
  claim any specific performance numbers.
- **The `VersionPreference.name` field is for logging, not
  uniqueness.** Two preferences with the same name but
  different key functions would be considered "the same
  preference" by any code that compares by name. Not
  currently used for comparison, but worth knowing.

## Commit message

```
Day 9: version_preference — highest-first and lowest-first policies for resolve
```
