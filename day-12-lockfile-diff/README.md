# Day 12 — lockfile_diff

Compare two lockfiles and report what changed: added packages,
removed packages, upgraded packages, downgraded packages.
Useful for CI (PR checks: "what dependencies changed?") and
for humans reviewing dependency updates.

## Build and run

```
pip install pytest
cd day-12-lockfile-diff
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The three change categories

Given an old resolution and a new resolution, the diff
classifies each package into one of four buckets:

| Change | Symbol | Meaning |
|--------|--------|---------|
| **added** | `+` | Package is in new, not old |
| **removed** | `-` | Package is in old, not new |
| **upgraded** | `~` | Version increased (e.g., 1.0 → 2.0) |
| **downgraded** | `~` | Version decreased (e.g., 2.0 → 1.0) |

"Unchanged" packages (same name, same version) are omitted
from the diff — no need to mention them.

### The `PackageChange` type

Each change is a `PackageChange`:

```python
@dataclass(frozen=True)
class PackageChange:
    name: str
    kind: str   # "added" | "removed" | "upgraded" | "downgraded"
    old_version: Version | None
    new_version: Version | None
```

- `added`: `old_version = None`, `new_version = None` (the
  change kind is what matters; both versions are absent
  since only the new resolution has the package)
- `removed`: `old_version = None`, `new_version = None`
- `upgraded`/`downgraded`: both `old_version` and
  `new_version` are set

The dataclass is frozen (immutable) and hashable, like other
types in the series.

### The `LockfileDiff` type

`LockfileDiff` is the full diff:

```python
@dataclass(frozen=True)
class LockfileDiff:
    added: tuple[str, ...]           # package names
    removed: tuple[str, ...]         # package names
    changed: tuple[PackageChange, ...]  # upgraded/downgraded
```

- `added` and `removed` are tuples of package names (not
  `PackageChange` objects — the kind is implicit).
- `changed` is a tuple of `PackageChange` objects with kind
  `"upgraded"` or `"downgraded"`.

The split is a design choice: `added` and `removed` are
simple name lists (no version info to include), while
`changed` needs both old and new versions (hence the
full `PackageChange`).

### `compute_diff(old, new)`

```python
diff = compute_diff(old_resolution, new_resolution)
```

Compares the `assignment` dicts of both resolutions:

```python
old_names = set(old.assignment.keys())
new_names = set(new.assignment.keys())

added = new_names - old_names
removed = old_names - new_names
common = old_names & new_names

for name in common:
    if old.version != new.version:
        kind = "upgraded" if new.version > old.version else "downgraded"
        changed.append(PackageChange(name, kind, old.version, new.version))
```

Returns a `LockfileDiff`.

### `format_diff(diff)`

```python
print(format_diff(diff))
```

Produces:

```
+ foo (added)
- bar (removed)
~ baz 1.0 -> 2.0 (upgraded)
~ qux 2.0 -> 1.5 (downgraded)
```

Prefixes:

- `+` — added
- `-` — removed
- `~` — version changed

This matches the conventions used by `npm diff`, `cargo update`,
and similar tools (roughly). Order: added first, then
removed, then changed. Within each bucket, alphabetical by
package name.

If no changes: returns `"(no changes)"`.

### `format_diff_summary(diff)`

```python
print(format_diff_summary(diff))
```

One-line summary:

```
1 added, 1 removed, 1 upgraded, 1 downgraded
```

Only includes categories with nonzero counts. Empty diff
returns `"no changes"`.

### `LockfileDiff.all_changes()`

```python
all_changes = diff.all_changes()
```

Returns a single tuple of `PackageChange` objects, one for
each change (including `added` and `removed`, which get
`old_version=None` or `new_version=None`). Sorted by package
name.

Useful for iterating over all changes uniformly. The
`format_diff` function does its own iteration (prefixed
output, buckets in specific order), but `all_changes()` is
available for callers who want a flat list.

## Tests

`pytest -v` runs 17 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_no_changes` | Identical lockfiles → empty diff |
| `test_added_package` | New package → in `added` |
| `test_removed_package` | Missing package → in `removed` |
| `test_upgraded_package` | Version increased → kind="upgraded" |
| `test_downgraded_package` | Version decreased → kind="downgraded" |
| `test_mixed_changes` | Combined added/removed/upgraded/downgraded |
| `test_empty_diff` | `format_diff` returns "(no changes)" |
| `test_added_format` | `+ name (added)` format |
| `test_removed_format` | `- name (removed)` format |
| `test_upgraded_format` | `~ name 1.0 -> 2.0 (upgraded)` format |
| `test_downgraded_format` | `~ name 2.0 -> 1.0 (downgraded)` format |
| `test_empty` | `format_diff_summary` returns "no changes" |
| `test_only_added` | Summary with 1 added |
| `test_mixed` | Summary with all four categories |
| `test_all_changes_returns_all` | `all_changes()` includes all packages |
| `test_all_changes_sorted` | `all_changes()` sorted by name |

The `test_mixed_changes` test is the most comprehensive:
it uses two pools with overlapping but different packages,
verifying that the diff correctly categorizes all four change
types.

## Implementation notes

- **No `PackageChange` for unchanged packages.** If a package
  has the same version in both lockfiles, it's not in the
  diff at all. This is intentional — diffs are supposed to
  show *changes*, not everything.

- **The diff operates on `Resolution` objects, not raw
  lockfiles.** `compute_diff` takes two `Resolution`s. If
  you have lockfile paths, `read_lockfile(path)` gives you
  a `Resolution`. This composition is clean: lockfile
  reading is Day 11's job, diffing is Day 12's.

- **Version comparison uses `Version.__lt__` (Day 3).**
  "Upgraded" means `new.version > old.version`. This
  respects the pre-release ordering (`1.0 > 1.0rc1`) and
  trailing-zero stripping (`1.0 == 1.0.0`, no change).
  
  Edge case: `1.0` vs `1.0.0` — both parse to `Version(release=(1,))`,
  so they compare equal. The diff would say "no change" (which
  is technically correct — they're the same version).
  
  Edge case: `1.0` vs `1.0.1` — the new is higher, so
  "upgraded". Correct.

- **`added` and `removed` are name-only tuples.** We don't
  include the version in the `added` or `removed` buckets.
  `format_diff` prints `+ foo (added)` — the version is
  implied by the resolution. For `removed`, we could print
  the old version (`- bar 0.9.0 (removed)`) but the current
  format doesn't. If you want the version in the output,
  change `format_diff` to look up the version from the
  resolution (needs to be passed in) or store the version
  in the `added`/`removed` tuples. Not done for simplicity.

- **`format_diff` produces no output for empty diffs except
  a placeholder.** `format_diff(empty_diff)` returns
  `"(no changes)"`, not an empty string. This is because
  printing empty output might be confusing ("did the diff
  fail?"). The placeholder makes it clear there are no
  changes.

- **The prefix characters (`+`, `-`, `~`) are a convention.**
  Not universal — different tools use different prefixes.
  `npm diff` uses `+` for added, `-` for removed, but
  `~` for version changes. `cargo update` output is
  different. The demo's choice (`+`/`-`/`~`) is readable
  and standard-ish. If you're integrating with another
  tool's output format, adjust the prefixes.

- **No dependency change detection.** The diff compares
  package versions, not package dependencies. If a package's
  version is the same but its dependencies changed (unusual
  but possible), the diff wouldn't notice. A more thorough
  diff would also compare `dependencies` fields.

- **No graph-level diff.** The demo compares package-by-package,
  not graph structure. If the new resolution has a different
  dependency graph (e.g., a new transitive dependency
  introduced by an upgraded package), the new packages are
  in `added` (good), but the "why did this change?" isn't
  captured. A more sophisticated diff would say "foo 1.0
  -> 2.0 added a new dependency on bar 1.0". Not implemented.

- **`LockfileDiff.all_changes()` returns a flat tuple.** If
  you want to know "which packages were *upgraded*" (vs.
  added/removed), filter by `c.kind == "upgraded"`. The
  method doesn't separate kinds into sub-tuples (that's
  what the `changed` field already does for upgrades/
  downgrades; `added` and `removed` are separate fields).

- **No sorting by version.** Changes are sorted by package
  name (alphabetical). A "sort by version" option (e.g.,
  show all upgrades first, then downgrades, then adds) is
  possible but not implemented. `format_diff` uses the
  hardcoded order (added, then removed, then changed).

- **`LockfileDiff` is frozen.** Can be used as dict key or in
  a set. `PackageChange` is also frozen. This matches the
  convention from earlier days.

## What you can extend

- **Dependency change detection**: if a package's version
  changed AND its dependencies changed, report that too.
  "foo 1.0 -> 2.0 (upgraded; added dependency on bar)". A
  richer diff.
- **CLI**: a command-line tool `lockfile-diff old.json new.json`
  that prints the diff. Useful for CI scripts.
- **Exit code**: CLI exits 0 if no changes, 1 if changes.
  CI pipelines use this to gate on dependency changes
  (e.g., "fail the PR if any deps changed").
- **Markdown output**: format the diff as markdown for
  PR comments. "### Dependencies changed\n\n- **foo**
  1.0 -> 2.0 (upgraded)\n\n...".
- **Group by change type**: instead of a flat list with
  prefixes, group into sections ("Added", "Removed",
  "Upgraded", "Downgraded"). More readable for human review.
- **Pin suggestions**: when a package is upgraded, suggest
  `pip install "package==new_version"` as a copy-pasteable
  command.
- **JSON output**: `format_diff_json(diff)` that returns
  JSON (useful for programmatic consumption). The
  `LockfileDiff` dataclass is already JSON-serializable
  via `dataclasses.asdict`, but versions need to be
  converted to strings.
- **Compare by dependency graph**: a "graph diff" that
  shows structural changes (new edges, removed edges,
  changed constraints). More informative than version-only
  diff for large graphs.
- **Historical diff**: given N lockfiles (one per day for a
  week), show the aggregate diff. Or "what's different
  between lockfiles 1 and 7?"
- **Rollback**: given a diff, generate the old lockfile
  from the new one (apply the reverse diff). Requires
  keeping the old lockfile or storing enough info in the
  diff. Not needed for a diff-only tool.

## Assumptions to verify

- **The input `Resolution` objects are valid.** `compute_diff`
  assumes both are well-formed (valid `assignment` dicts,
  correct `install_order`). If a lockfile was read that has
  corrupt data, the diff might produce nonsense (e.g.,
  comparing a version against a non-Version object). The
  demo assumes valid inputs from Day 11's `read_lockfile`
  (which validates the JSON structure).

- **The diff operates on package names as the identity key.**
  Two packages with the same name in different resolutions
  are "the same package" (just different versions). This
  matches how package managers work (a package's identity
  is its name; the version is what changes).

- **Version comparison is total.** `Version.__lt__` (Day 3)
  gives a total order on `Version` objects (with `1.0 ==
  1.0.0`, `1.0rc1 < 1.0`, etc.). Two versions are either
  equal, one less than the other, or one greater. No "incomparable"
  case. This is required for the "upgraded vs. downgraded"
  classification.

- **Added packages have no version in the diff output.**
  The `format_diff` output for `added` is `+ foo (added)`,
  not `+ foo 2.0 (added)`. The package's version is implicit
  in the resolution (which we're not printing). If you want
  the version in the output, you'd need to modify
  `format_diff` to accept the resolutions (not just the
  diff) — or change `LockfileDiff` to include versions in
  its added/removed fields. Not done to keep the diff
  struct minimal.

- **No dependency-graph comparison.** The diff compares
  package versions only. If a package's version is
  unchanged but its dependencies changed (e.g., a
  package was re-released with different deps but the
  same version number, which is bad practice but possible),
  the diff won't notice. A "structural diff" would
  compare dependency graphs.

- **The diff is order-independent.** Two resolutions with the
  same packages but different `install_order` (due to
  topological sort tie-breaking) would show no differences
  in the version-level diff. The `install_order` field
  isn't compared. If you want to detect order changes,
  you'd compare `install_order` lists separately.

- **Python 3.9+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies (uses `json`, `os`, `tempfile` from stdlib
  via Day 11's lockfile module).
- **No performance claims.** Diff is O(n) in the number of
  packages (set operations, one pass over common names).
  For 100 packages, microseconds. No benchmark numbers
  claimed.

## Commit message

```
Day 12: lockfile_diff — compare two lockfiles, report added/removed/upgraded/downgraded
```
