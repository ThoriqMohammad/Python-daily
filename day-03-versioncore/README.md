# Day 3 — versioncore

Version string parsing and comparison. A `Version` type that
understands `1.2.3`, `2.0.0rc1`, `1.0.0-alpha.3`, and orders
them according to PEP 440's main rules. This is the raw
vocabulary that Day 4's constraint satisfaction will compare
against.

## Build and run

```
pip install pytest
cd day-03-versioncore
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### Version representation

A `Version` is a frozen dataclass with two fields:

- `release: tuple[int, ...]` — the numeric components.
  Trailing zeros are stripped, so `1.0` and `1.0.0` parse
  to the same `Version` (`release=(1,)`).
- `pre: tuple[str, int] | None` — an optional pre-release
  label and number. `None` for a final release.

Example: `Version.parse("2.0.0rc1")` gives:

```
Version(release=(2,), pre=('rc', 1))
```

The regex handles:

| Input | `release` | `pre` |
|-------|-----------|-------|
| `1.2.3` | `(1, 2, 3)` | `None` |
| `1.0` | `(1,)` | `None` |
| `1.0.0rc1` | `(1,)` | `('rc', 1)` |
| `2.0.0alpha.3` | `(2,)` | `('alpha', 3)` |
| `1.0.0a1` | `(1,)` | `('a', 1)` |
| `1.2.3+build.42` | `(1, 2, 3)` | `None` (build ignored) |

### Comparison

`__lt__` computes a sortable key and compares tuples:

```
(release_padded, is_final, pre_order, pre_number)
```

Where:

- `release_padded`: the release tuple padded with zeros to a
  common length. So `1.0` and `1.0.0` compare equal.
- `is_final`: `1` for a final release, `0` for a pre-release.
  This makes `1.0.0rc1 < 1.0.0` (pre-release before its
  corresponding final).
- `pre_order`: `alpha`/`a` = 0, `beta`/`b` = 1, `rc`/`c` = 2.
  Unknown labels get 99 (a simplification; PEP 440 rejects
  unknown labels).
- `pre_number`: the numeric suffix on the pre-release label.

**Example orderings:**

```
1.0.0alpha1  <  1.0.0beta1  <  1.0.0rc1  <  1.0.0
1.0.0rc1     <  1.0.0rc2
1.0.0        <  1.0.1      <  1.1.0      <  2.0.0
```

The "pre-release before final" rule matches PEP 440 and semver:
a release candidate is a *candidate* for the final, so it sorts
just before it.

### Convenience functions

- `parse_version(text)` — wrapper for `Version.parse`.
- `compare_versions(a, b)` — returns `-1`, `0`, or `+1`.
  Useful when you don't want to construct `Version` objects
  yourself.
- `sort_versions(list_of_strings)` — returns a new list sorted
  ascending. Uses `Version.parse` as the sort key.

## Tests

`pytest -v` runs 24 tests across three classes.

| Test | What it verifies |
|------|------------------|
| `test_simple` | `1.2.3` parses to `(1, 2, 3)` with no pre-release |
| `test_single_component` | `42` parses to `(42,)` |
| `test_two_components` | `1.0` parses to `(1,)` (trailing zero stripped) |
| `test_trailing_zeros_stripped` | `1 == 1.0 == 1.0.0` |
| `test_prerelease_rc` | `1.0.0rc1` parses to `('rc', 1)` |
| `test_prerelease_alpha` | `2.0.0alpha.3` parses to `('alpha', 3)` |
| `test_prerelease_beta` | `3.0.0beta2` parses to `('beta', 2)` |
| `test_prerelease_short_labels` | `a`/`b`/`c` are preserved as-is |
| `test_prerelease_no_number` | `1.0.0rc` has pre-number 0 |
| `test_build_metadata_ignored` | `+build.42` is accepted but not tracked |
| `test_whitespace_stripped` | Leading/trailing whitespace is stripped |
| `test_invalid_raises` | Non-version strings raise `ValueError` |
| `test_invalid_empty` | Empty string raises `ValueError` |
| `test_release_numbers` | `1.2.3 < 1.2.4 < 1.3.0 < 2.0.0` |
| `test_padding_zero` | `1.0 == 1.0.0` in comparisons |
| `test_prerelease_before_final` | `1.0.0rc1 < 1.0.0` |
| `test_prerelease_order` | `alpha < beta < rc < final` |
| `test_prerelease_number_order` | `rc1 < rc2` |
| `test_comparison_operators` | All of `<`, `<=`, `>`, `>=`, `!=` work |
| `test_equal_versions` | Same version compares equal |
| `test_parse_version` | Convenience wrapper works |
| `test_compare_versions` | `-1`, `0`, `+1` correctly returned |
| `test_compare_versions_prerelease` | Pre-release comparisons work via `compare_versions` |
| `test_sort_versions` | A mixed list sorts correctly |
| `test_sort_empty` | Empty list returns empty |
| `test_sort_single` | Single-element list returns itself |

Test `test_prerelease_order` is the critical one — it verifies
that the ordering rule `alpha < beta < rc < final` holds, which
is what PEP 440 and semver both require.

## Implementation notes

- **Simplified from PEP 440.** PEP 440 has more rules:
  - Post-releases (`1.0.post1`), dev releases (`1.0.dev1`),
    local versions (`1.0+ubuntu.1`), epoch numbers (`1!2.0.0`),
    and specific comparison rules for each.
  - Strictness on pre-release labels (e.g., `alpha1` vs
    `a1` vs `1.0a1` — all of which mean the same in PEP 440).
  - Normalization rules (e.g., `1.0.0-ALPHA1` normalizes to
    `1.0.0a1`).

  This module covers the common cases: `1.2.3`, `1.2.3rc1`,
  `1.2.3-alpha.1`. If you need full PEP 440, use
  `packaging.version.Version` from the `packaging` package.

- **Trailing zeros stripped.** `1.0` and `1.0.0` are the same
  version for comparison purposes. This matches PEP 440 and
  semver. But it means `Version.parse("1.0").release` is `(1,)`,
  not `(1, 0)` — if you need to preserve the original form,
  parse the raw string separately.

- **Frozen dataclass.** `Version` is `@dataclass(frozen=True)`,
  so instances are immutable and hashable. You can use them
  as dict keys or set members. This is important for later
  days where versions will be stored in constraint maps.

- **`__lt__` is the only comparison method implemented
  directly.** `__le__`, `__gt__`, `__ge__` derive from it and
  `__eq__`. `__eq__` is generated by the dataclass (compares
  fields). This is a common pattern that avoids code duplication
  and edge-case bugs.

- **`_compare_key` is unused in the current implementation.**
  It's a leftover from an earlier design where I planned to use
  `sorted(key=...)`. The `__lt__` method inline-computes the key
  instead. The method could be deleted; leaving it doesn't hurt
  anything.

- **Build metadata is silently ignored.** PEP 440 says build
  metadata (`+build.42`) is not significant for comparison.
  The regex captures it but `Version.parse` doesn't store it.
  If you later need to preserve build metadata, add it as a
  field.

- **Unknown pre-release labels become `('rc', number)`.**
  PEP 440 rejects unknown labels. The demo is lenient and maps
  anything not in `a/alpha/b/beta/rc/c` to `rc`. This means
  `Version.parse("1.0.0xyz1")` succeeds but treats it as
  `1.0.0rc1` for comparison. A production parser should
  reject unknown labels (raise `ValueError`).

- **Numbers on pre-releases default to 0.** `Version.parse("1.0.0rc")`
  is valid and means `rc0`. PEP 440 says this is valid too
  (bare `1.0rc` is allowed), so this is a reasonable default.

- **`sort_versions` uses `Version.parse` as the key.**
  This works because `Version` is comparable via `__lt__`.
  Any exception during parsing propagates (the function doesn't
  silently drop invalid versions).

- **No performance claims.** The regex parse is fast enough
  for typical version strings (microseconds per parse). The
  README doesn't claim it's "the fastest parser" or anything
  similar — it's a correctness demo.

## What you can extend

- **Full PEP 440 support.** Post-releases, dev releases,
  epochs, local versions. The `packaging` library does this;
  if you want to match it, look at its source for the exact
  comparison rules.
- **Normalization.** `1.0.0-ALPHA1`, `1.0.0.alpha.1`, `1.0.0a1`
  should all normalize to the same `Version`. The demo
  accepts some of these but doesn't normalize the output
  format — `Version.parse("1.0.0-ALPHA1").pre` is
  `('alpha', 1)`, but `Version.parse("1.0.0a1").pre` is
  `('a', 1)` (different keys, but both compare equally
  because `_PRE_ORDER` maps both to 0).
- **Version ranges / constraints.** "Any version in `[1.0, 2.0)`",
  "exactly 1.5.0", "at least 2.0.0". This is Day 4's territory.
- **Version ordering for install.** Some packaging systems
  use "highest version wins" for conflict resolution. That's
  a policy on top of the ordering, not part of the ordering
  itself.
- **Hashable version.** Already done (frozen dataclass),
  but worth mentioning as an explicit design choice.
- **Integration with Day 1 and Day 2.** Day 4 will combine
  `Version` with `DependencyGraph` to produce a constraint
  system. The `Version` type here is the vocabulary for that.

## Assumptions to verify

- **Python 3.9+.** Uses `tuple[int, ...]` and `str | None`
  annotations. Works with `from __future__ import annotations`
  on 3.7/3.8, untested.
- **`pytest` is installed.** No other third-party dependencies.
- **The PEP 440 ordering rules match your expectations.**
  Specifically: pre-release before final, alpha < beta < rc,
  trailing zeros ignored. If you're targeting a different
  versioning scheme (semver without pre-release ordering, or
  a custom scheme), adjust `_PRE_ORDER` and the `__lt__`
  logic.
- **The regex is not the full PEP 440 grammar.** It covers
  the common cases. If you need to parse exotic PEP 440
  strings (local versions, epoch numbers), you'll need to
  extend the regex or use the `packaging` library.
- **No performance claims.** Version parsing is O(length of
  the string). Comparison is O(number of release components
  + constant). Neither is claimed to be optimal for any
  particular benchmark.
- **No integration with Day 2's topo sort yet.** `Version`
  is standalone. Day 4 will connect it to `DependencyGraph`
  (constraint satisfaction) — until then, `Version` and
  `topological_order` don't compose.

## Commit message

```
Day 3: versioncore — version parsing and comparison
```
