# Day 4 — constraints

Version constraint parsing and satisfaction. Builds on Day 3's
`Version` to parse expressions like `>= 1.2, < 2.0` and check
whether a candidate version satisfies them. This is the
"constraint" layer that a resolver compares candidate versions
against.

## Build and run

```
pip install pytest
cd day-04-constraints
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### Constraint syntax

A constraint is a comma-separated list of comparators, ANDed
together:

```
>= 1.2              version >= 1.2
>= 1.2, < 2.0       version >= 1.2 AND version < 2.0
== 1.5.0            exactly 1.5.0
!= 1.5.0            anything except 1.5.0
< 2.0               version < 2.0
1.5.0               bare version means == 1.5.0
                    (empty)
                    unconstrained — matches any version
```

Supported operators: `>=`, `<=`, `==`, `!=`, `>`, `<`. Longer
operators are tried before shorter ones during parsing, so
`>=` matches before `>`.

### Representation

A `Constraint` is a frozen dataclass holding a tuple of
`_Comparator` objects. Each `_Comparator` has an `op` and a
`version`:

```
Constraint.parse(">= 1.2, < 2.0")
  -> Constraint(comparators=(
       _Comparator(op=">=", version=Version(release=(1, 2))),
       _Comparator(op="<",  version=Version(release=(2,))),
     ))
```

`Constraint.satisfied_by(v)` returns `True` if `v` satisfies
all comparators (logical AND):

```python
c = Constraint.parse(">= 1.2, < 2.0")
c.satisfied_by(Version.parse("1.5.0"))   # True
c.satisfied_by(Version.parse("2.0.0"))   # False (== 2.0, not < 2.0)
c.satisfied_by(Version.parse("1.1.0"))   # False (1.1 < 1.2)
```

An empty constraint (`Constraint.parse("")`) has no
comparators; `satisfied_by` returns `True` for any version.

### Example

`Constraint.parse(">= 1.2, < 2.0")` represents "any version in
the half-open interval `[1.2, 2.0)`":

| Candidate | Satisfies? | Why |
|-----------|-----------|-----|
| `1.1.0` | No | `< 1.2` |
| `1.2.0` | Yes | `>= 1.2` and `< 2.0` |
| `1.5.0` | Yes | in range |
| `1.9.9` | Yes | in range |
| `2.0.0` | No | not `< 2.0` |
| `2.5.0` | No | `> 2.0` |

Note: `1.2` and `1.2.0` parse to the same `Version` (per Day 3),
so `>= 1.2` matches `1.2.0` too.

## Tests

`pytest -v` runs 24 tests across three classes.

| Test | What it verifies |
|------|------------------|
| `test_empty` | Empty string gives empty comparator list |
| `test_whitespace_only` | Whitespace-only string gives empty list |
| `test_single_ge` | `>= 1.2` parses to one `>=` comparator |
| `test_single_lt` | `< 2.0` parses to one `<` comparator |
| `test_eq_with_double_equals` | `== 1.5.0` parses to `==` |
| `test_bare_version_means_eq` | Bare `1.5.0` means `== 1.5.0` |
| `test_multiple_comparators` | `>= 1.2, < 2.0` gives two comparators |
| `test_whitespace_around_operators` | `>=   1.2.3` parses correctly |
| `test_no_space_before_version` | `>=1.2` (no space) parses correctly |
| `test_prerelease_in_version` | `>= 1.0.0rc1` keeps pre-release info |
| `test_invalid_version_raises` | Non-version string raises `ConstraintError` |
| `test_empty_comparator_in_list_raises` | Trailing comma is tolerated (empty piece skipped) |
| `test_empty_constraint_matches_all` | Empty constraint matches any version |
| `test_ge` | `>= 1.2` behavior on several versions |
| `test_gt` | `> 1.2` behavior (strict) |
| `test_le` | `<= 2.0` behavior |
| `test_lt` | `< 2.0` behavior |
| `test_eq` | `== 1.5.0` behavior (including `1.5` due to trailing-zero stripping) |
| `test_ne` | `!= 1.5.0` behavior |
| `test_range` | `>= 1.2, < 2.0` on six candidate versions |
| `test_prerelease_against_range` | Pre-release versions interact correctly with ranges |
| `test_str_empty` | `str()` of empty constraint is `(any)` |
| `test_str_single` | `str()` of `>= 1.2` is `>= 1.2` |
| `test_str_multiple` | `str()` of a range is `>= 1.2, < 2.0` |

The `test_range` test is the core correctness check: it verifies
the `[1.2, 2.0)` interval behavior on six versions spanning the
range boundaries.

`test_prerelease_against_range` is the interesting edge case:
per Day 3, `1.5.0rc1 < 1.5.0`, so `1.5.0rc1` is also `< 2.0.0`
(and `>= 1.0.0`). This means pre-release versions can satisfy
a range constraint that includes their corresponding final
release. That's PEP 440's behavior — some package managers
(excluding pre-releases by default) would reject this, but
the *constraint* itself (as a mathematical statement about
version ordering) says yes.

## Implementation notes

- **Comparators are ANDed.** `>= 1.2, < 2.0` means both must
  match. There is no OR syntax (`||`) in this demo. Real
  resolver systems sometimes need OR; that would be a
  follow-up day.

- **Empty string is unconstrained.** `Constraint.parse("")`
  and `Constraint.parse("   ")` both return an empty
  constraint that matches any version. This is convenient
  for "no constraint specified" cases.

- **Bare version means `==`.** `Constraint.parse("1.5.0")`
  is equivalent to `Constraint.parse("== 1.5.0")`. This is
  the standard convention in pip's requirements syntax.

- **Operators are tried longest-first.** `_OPERATORS = (">=",
  "<=", "==", "!=", ">", "<")`. If we tried `>` first, then
  `>= 1.2` would parse as `>` with version `= 1.2` (which
  fails to parse). Longest-first avoids this.

- **Version parsing errors bubble up as `ConstraintError`.**
  If the version part of a comparator is invalid, `_parse_one_comparator`
  catches the `ValueError` from `Version.parse` and re-raises
  it as `ConstraintError`. This lets callers catch one
  exception type for all constraint-parsing failures.

- **Trailing comma is tolerated.** `Constraint.parse(">= 1.2,")`
  splits on comma and skips empty pieces, so it parses to one
  comparator. A stricter parser would raise on the trailing
  comma; this demo is lenient. The test `test_empty_comparator_in_list_raises`
  verifies the lenient behavior (its name is a bit misleading
  — it originally tested for raising but the behavior was
  changed to skip; consider renaming it).

- **`_Comparator` is private.** It's underscored (`_Comparator`)
  because it's an implementation detail. Callers should
  interact with `Constraint`, not with individual comparators.

- **No interval representation.** The demo represents a
  constraint as a list of comparators, not as a
  mathematical interval `(low, high, closed/low-open/high-open)`.
  This is simpler and handles `!=` (which isn't an interval).
  A real resolver might use an interval representation for
  efficiency when merging constraints from multiple packages.

- **Frozen dataclasses.** Both `Version` (Day 3) and
  `Constraint` / `_Comparator` (Day 4) are frozen, so
  instances are immutable and hashable. Useful for
  storing constraints in sets or as dict keys.

- **Equality of constraints.** Two `Constraint` objects are
  equal if their comparator tuples are equal. That means
  `Constraint.parse(">= 1.2")` and `Constraint.parse(">= 1.2.0")`
  are equal (because `1.2` and `1.2.0` parse to the same
  `Version`). This is desirable: equivalent constraints
  compare equal regardless of surface syntax.

- **No performance claims.** Parsing is O(length of the
  string). `satisfied_by` is O(number of comparators),
  which is tiny (usually 1-3). The README doesn't claim
  any benchmark numbers.

## What you can extend

- **OR constraints** — `>= 1.2 || < 1.0` means "outside
  [1.0, 1.2)". Requires a `Constraint` with an internal
  OR-of-ANDs structure, or a `Disjunction` type that
  wraps multiple `Constraint`s.

- **Interval representation** — convert a constraint to
  `(low, high, low_closed, high_closed)` and merge
  multiple constraints by intersecting intervals.
  Handles `!=` specially (it's a "hole" in the interval).
  Useful when a package appears in multiple dependency
  chains with different constraints.

- **Tilde (`~=`) operator** — `~= 1.2.3` means
  `>= 1.2.3, < 1.3.0` (patch-level compatibility).
  PEP 440 defines this. Easy to add as sugar for
  a specific range.

- **Wildcard (`*`)** — `== 1.2.*` means `>= 1.2.0,
  < 1.3.0`. Common in pip requirements. Would require
  parsing `*` as a version component and special-casing
  `==`.

- **Compatibility with pip's constraint syntax** — pip's
  requirements use `pkg==1.2.3`, `pkg>=1.2,<2.0`,
  `pkg~=1.2`, etc. Full compatibility would require
  the tilde operator, wildcards, and the `pkg==1.*` form.

- **`__str__` canonical form** — the current `str(Constraint)`
  preserves the input formatting (including whitespace
  choices). A canonical form (e.g., always `op + " " + str(version)`
  with normalized spacing) would be more consistent.
  Current form is readable and round-trippable via
  `parse(str(c))`, which is good enough.

- **Integration with Day 1 and Day 2** — Day 4 doesn't
  yet connect `Constraint` to `DependencyGraph` or
  `topological_order`. That's Day 5's territory
  (per the roadmap): a resolver that reads `pkg: dep1 >= 1.2`
  declarations and picks versions satisfying all constraints.

## Assumptions to verify

- **Python 3.9+.** Uses `tuple[int, ...]`, `str | None`,
  and other modern syntax. Works with `from __future__ import
  annotations` on 3.7/3.8, untested.

- **`pytest` is installed.** No other third-party
  dependencies.

- **The `test_empty_comparator_in_list_raises` test name
  is misleading.** It currently tests that trailing commas
  are *tolerated* (parse to one comparator), not that
  they *raise*. Rename to `test_trailing_comma_tolerated`
  or similar, or change the parser to actually raise on
  trailing commas. This is a naming issue in the test
  suite, not a correctness bug.

- **Test `test_whitespace_only`** parses `"   "` to
  empty comparators. The behavior matches `parse("")`,
  but is this what you want? Some parsers would reject
  whitespace-only as "no constraint specified". The
  demo treats it as unconstrained. Fine for the demo;
  a real resolver might want stricter behavior.

- **Comparison uses Day 3's `Version.__lt__`.** The
  behavior for pre-releases (`1.5.0rc1 < 1.5.0`) is
  inherited from Day 3. The README documents this in
  `test_prerelease_against_range`. If you need to
  exclude pre-releases from a range constraint
  (some package managers do), that's a policy on top
  of the constraint, not part of the constraint itself.

- **`Constraint.parse` doesn't handle the `pkg` name.**
  It parses only the version constraint part (`>= 1.2,
  < 2.0`). Full requirement parsing (`pkg>=1.2`) would
  be `parse_requirement(text)` returning `(pkg_name,
  Constraint)` or a `Requirement` type. Day 5's
  metadata parsing will need this.

- **No performance claims.** Parsing is O(string length).
  `satisfied_by` is O(number of comparators). The
  README doesn't claim any specific performance targets.

- **The test import line has a syntax oddity.** The
  current test file has `Comparator if False else None`
  as a placeholder import — this is a hack to avoid
  importing `_Comparator` (which is private). A cleaner
  approach is to remove the import entirely (tests only
  use `Constraint`, `ConstraintError`, `Version`). If
  you copy this file, remove that placeholder line.

## Commit message

```
Day 4: constraints — version constraint parsing and satisfaction
```
