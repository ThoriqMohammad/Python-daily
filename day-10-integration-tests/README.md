# Day 10 — integration_tests

End-to-end integration tests for the resolver. The feature
series (Days 1-9) is complete; Day 10 exercises *combinations*
of the features on realistic multi-package scenarios.

Six scenarios cover the full range: simple diamond, backtracking
on version conflict, unsatisfiable conflict with good error
messages, cycle detection, preference differences, and a
realistic 7-package "web framework" stack.

## Build and run

```
pip install pytest
cd day-10-integration-tests
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### What integration tests add

Unit tests (Days 1-9) verify each feature in isolation:

- Day 3: "does `Version.parse('1.2.3')` work?"
- Day 4: "does `Constraint.parse('>= 1.0')` work?"
- Day 6: "does `resolve` find a valid assignment?"
- Day 8: "does `check_no_cycles` detect cycles?"

Integration tests verify that the features **compose**:

- Day 6 + Day 9: "does highest-first preference interact
  correctly with backtracking?"
- Day 7 + Day 6: "does conflict reporting include the
  requirer's name?"
- Day 8 + Day 6: "does the cycle pre-pass catch cycles
  before resolution?"
- Day 5 + Day 3 + Day 4: "does parsing metadata produce
  versions and constraints that the resolver can use?"

The scenarios in this file exercise these combinations.

### The six scenarios

**1. `simple_diamond`**

```
app → web → util
    → db  → util
```

`util` has versions 1.0 and 2.0. With `highest_first`,
`util = 2.0` should be chosen. `util` must come before
`web` and `db` in the install order.

**2. `backtrack_on_conflict`**

```
app → x >= 2.0
    → y
y → x < 3.0
```

`x` has versions 1.0, 2.0, 3.0. With `highest_first`,
tries `x = 3.0` first. Fails `x < 3.0` constraint from `y`.
Backtracks to `x = 2.0`. Satisfies both `>= 2.0` and `< 3.0`.

**3. `unsatisfiable_conflict`**

```
app → x >= 5.0
```

`x` has versions 1.0 and 2.0. No version satisfies `>= 5.0`.
Should raise `ConflictError` with a message mentioning `x`,
`app`, and `>= 5` (requirer name, package name, constraint).

**4. `cycle_detection`**

```
a → b → c → a
```

The cycle pre-pass should raise `CycleError` with the
cycle's nodes.

**5. `preference_difference`**

```
foo: versions 1.0, 2.0, 3.0
```

Same pool, two preferences. With `highest_first`, chooses
`3.0`. With `lowest_first`, chooses `1.0`.

**6. `realistic_web_stack`**

A 7-package pool with multiple versions, transitive
constraints, and preference interactions:

```
webapp → framework >= 2.0, orm >= 1.0
framework 1.0 → http, template
framework 2.0 → http >= 2.0, template, router >= 1.0
framework 2.1 → http >= 2.0, template, router >= 1.0
http: 1.0, 2.0
template: 1.0, 2.0
router 1.0 → http >= 2.0
orm 1.0 → util >= 1.0
util: 1.0, 2.0
```

With `highest_first`, the resolver should pick:
- `webapp = 1.0`
- `framework = 2.1` (highest satisfying `>= 2.0`)
- `http = 2.0` (required by framework 2.x)
- `template = 2.0` (highest compatible)
- `router = 1.0` (only version, requires `http >= 2.0`)
- `orm = 1.0` (only version)
- `util = 2.0` (highest compatible with `>= 1.0`)

Install order: dependencies before dependents
(`http`, `template`, `router` before `framework`;
`util` before `orm`; both `framework` and `orm` before
`webapp`).

### Running scenarios

`run_scenarios()` returns a list of `ScenarioResult` objects.
Each has:

- `name`: scenario identifier
- `passed`: True if the scenario asserted correctly
- `detail`: human-readable detail (for logging)

The `test_all_scenarios_pass` test verifies that all six
scenarios pass. Individual tests verify each scenario
independently.

## Tests

`pytest -v` runs 8 tests across two classes.

| Test | What it verifies |
|------|------------------|
| `test_all_scenarios_pass` | All 6 scenarios pass |
| `test_scenario_count` | Exactly 6 scenarios are defined |
| `test_simple_diamond` | Scenario 1 passes |
| `test_backtrack_on_conflict` | Scenario 2 passes |
| `test_unsatisfiable_conflict` | Scenario 3 passes |
| `test_cycle_detection` | Scenario 4 passes |
| `test_preference_difference` | Scenario 5 passes |
| `test_realistic_web_stack` | Scenario 6 passes |

The individual tests are redundant with `test_all_scenarios_pass`
but provide per-scenario failure visibility. If one scenario
fails, `test_all_scenarios_pass` reports it (with the list of
failed scenario names), while the individual test pinpoints
which one.

## Implementation notes

- **Scenarios are wrapped in try/except.** Each scenario
  catches exceptions and converts them into a
  `ScenarioResult(passed=False, detail=str(e))`. This
  means the test suite reports "scenario X failed" with
  the exception message, rather than crashing at the first
  failure. It's a soft-fail pattern: all scenarios run,
  then the test suite checks that all passed.

- **Scenario 3 (unsatisfiable) expects a `ConflictError`.**
  The try/except catches it, inspects the message for
  expected substrings ("x", "app", ">= 5"), and records
  the result. If the resolver *doesn't* raise (a bug),
  the scenario fails with "expected ConflictError, got
  success". If it raises the wrong exception type (e.g.,
  `ResolutionError` instead of `ConflictError`),
  `test_unsatisfiable_conflict` will fail with the
  exception message.

- **Scenario 4 (cycle) expects a `CycleError`.** Similar
  pattern: catch, inspect, record. If no cycle is
  detected, the scenario fails. If `CycleError` has an
  empty `.cycle`, the check fails.

- **Scenario 6 is the most complex.** It verifies both
  the chosen versions AND the install order. The
  `deps_ok` check verifies that every package's
  dependencies appear before it in `install_order`.
  This is a stronger check than "the resolver succeeded"
  — it verifies the *quality* of the result.

- **The scenarios use `_meta` helper** which constructs
  `PackageMetadata` from a name, version, and optional
  `depends` string. This is the same helper as Days 6-9.
  It's defined in the Day 10 module (not imported from
  a previous day) because of the copy-per-day convention.

- **The scenarios are not exhaustive.** They cover the
  common combinations, not every possible interaction.
  For example:
  - Nested cycles (cycle inside a cycle)
  - Self-cycles (`a depends: a`)
  - Very deep dependency chains (10+ levels)
  - Conflicting preferences (e.g., highest-first picks
    one version that's incompatible with another
    package's highest-first choice)
  - Multiple conflicts in one pool
  Each of these could be a scenario. The six here cover
  the most common and most important cases.

- **The scenario results are not (yet) integrated with
  pytest's failure reporting.** `test_all_scenarios_pass`
  fails with a message listing failed scenario names
  (not the full detail). The `detail` field is available
  in each `ScenarioResult` for manual inspection. A
  future improvement could use pytest parametrization
  to run each scenario as a separate test case with its
  own failure detail.

- **No test for `install_order` stability.** The install
  order depends on the order dependencies are added to
  the graph and processed by Kahn's algorithm. Different
  valid orders are possible for the same graph. The
  scenarios check "dependencies come before dependents"
  (the correctness condition), not "the order is exactly
  this list" (which would be fragile).

## What you can extend

- **Pytest parametrization**: run each scenario as a
  separate parametrized test case. This gives pytest's
  full failure reporting (each failure shows its own
  detail) instead of the "one big test" approach.
- **Additional scenarios**: more complex interactions
  (nested cycles, deep chains, multiple conflicts).
  The current six are minimal.
- **Property-based tests**: use `hypothesis` to generate
  random pools and verify invariants (e.g., "if resolution
  succeeds, the install order is a valid topological
  sort"). Requires the `hypothesis` package (not in
  the current dependency set — this would be a
  new dependency).
- **Performance benchmarks**: measure resolution time
  on large pools (100+ packages) to find algorithmic
  issues. Not currently a goal; the scenarios are for
  correctness.
- **CI integration**: run `pytest` on every commit.
  The `run_tests.sh` script from the root README is
  meant for this, but a proper CI setup (GitHub Actions
  or similar) would be more reliable.
- **Fuzzing the resolver**: generate random pools with
  random constraints and verify the resolver doesn't
  crash (only raises `ConflictError` or succeeds).
  A simple fuzz test: for 1000 random pools, try
  `resolve_with_preference` and check that either it
  succeeds or raises a `ResolutionError`/`CycleError`.
- **Lockfile-style output**: after resolution, produce
  a `package-lock.json`-style lockfile listing the exact
  versions chosen. Verify that re-resolving with the
  lockfile gives the same result.
- **Comparison with pip**: install packages with `pip
  --dry-run` (or `pip download`) and compare the chosen
  versions to the resolver's output. This would catch
  behavioral differences (e.g., pip preferring stable
  over pre-release).

## Assumptions to verify

- **The scenarios are self-contained.** Each scenario
  builds its own pool, runs its own checks, and
  returns a `ScenarioResult`. They don't share state
  or interfere with each other. Order of execution
  doesn't matter.
- **The scenarios don't require network access.**
  They operate on in-memory pools, not real package
  repositories. No external dependencies.
- **The `_meta` helper is local to Day 10.** It
  constructs `PackageMetadata` from metadata text
  (same format as Day 5). If the metadata format
  changes in a later day, all scenarios would need
  to be updated (the helper would fail to parse
  new syntax).
- **The expected versions in Scenario 6 are correct.**
  Let me double-check:
  - `webapp 1.0` requires `framework >= 2.0`, `orm >= 1.0`.
  - `framework 2.1` requires `http >= 2.0`, `template`,
    `router >= 1.0`.
  - `http` has 1.0, 2.0. Highest = 2.0. Satisfies `>= 2.0`. ✓
  - `template` has 1.0, 2.0. Highest = 2.0. ✓
  - `router` has 1.0. Satisfies `>= 1.0`. ✓
  - `orm 1.0` requires `util >= 1.0`.
  - `util` has 1.0, 2.0. Highest = 2.0. Satisfies `>= 1.0`. ✓
  
  The expected versions are correct.
  
  BUT: `framework 2.0` also requires `http >= 2.0`.
  `framework 2.1` (higher version) is chosen by
  `highest_first`, so 2.0's constraints don't matter.
  And `framework 2.0` itself is skipped (because
  `highest_first` tries 2.1 first, which succeeds).
  So the expected answer is: framework 2.1, http 2.0,
  template 2.0, router 1.0, orm 1.0, util 2.0. ✓

- **The `deps_ok` check in Scenario 6 is correct.**
  The install order must satisfy:
  - `http` before `framework` (framework depends on http)
  - `template` before `framework`
  - `router` before `framework`
  - `util` before `orm` (orm depends on util)
  - `orm` before `webapp`
  - `framework` before `webapp`
  
  The `deps_ok` expression checks all six conditions.
  If any is false, the scenario fails.

- **The scenarios don't test "no cycles" indirectly.**
  Scenario 4 tests `check_no_cycles` directly. But the
  other scenarios don't call `check_no_cycles` — they
  assume the pool is acyclic. If a later day adds
  cycles to one of the scenario pools (accidentally),
  `resolve_with_preference` would infinite-loop (or
  hit Python's recursion limit). This is a known
  limitation — the scenarios assume their pools are
  valid. A more defensive test suite would call
  `check_no_cycles` on every pool before resolving.

- **Python 3.9+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies.
- **No performance claims.** The scenarios are small
  (5-7 packages, 2-3 versions each). Resolution is
  instant. No benchmark numbers are claimed.
- **The scenario results are checked with substring
  matching on error messages.** This is brittle —
  if the message format changes (e.g., "can't satisfy"
  instead of "cannot satisfy"), tests could fail.
  The substring checks are minimal ("x", "app", ">= 5"
  in Scenario 3), which are unlikely to change. But
  a more robust approach would check structured
  data (e.g., `exc_info.value.conflict.package == "x"`)
  instead of string matching.

## Bugs found by integration tests

Three latent bugs surfaced only when features composed.
Earlier days are left untouched, per the copy-per-day
convention; the fixes live in this day's copy.

1. **Already-assigned packages were never re-checked.**
   If `x` was resolved before a later requirer added a
   constraint on it, the new constraint was silently
   ignored (`x=3` survived `x < 3.0`).
2. **The resolver could not backtrack to a sibling
   choice.** The old depth-first walk finished `x`
   before visiting `y`, so when `y` failed there was
   no way to retry `x` with a lower version. The
   search now picks one unassigned required package
   at a time and recurses, so failure unwinds to the
   most recent choice.
3. **Conflict errors were masked by the parent.**
   When a dependency failed, the parent caught the
   `ConflictError`, exhausted its own candidates, and
   raised a fresh conflict about itself, losing the
   original requirer info.

A fourth, smaller find: `Version.parse("5.0")` renders
as `5`, so Scenario 3 checks for `">= 5"` in the error
message, not `"5.0"`.

## Commit message

```
Day 10: integration_tests — end-to-end scenarios; fix sibling backtracking and masked conflicts
```
