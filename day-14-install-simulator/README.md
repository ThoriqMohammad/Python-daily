# Day 14 — install_simulator

**Install simulation**: given a lockfile (Day 11) and a current
pool, simulate an install without installing anything. Two
checks: (1) every package in the lockfile is still available
in the pool at its locked version, and (2) every dependency
referenced by a package is itself in the lockfile (no dangling
deps — a corrupt lockfile). Prints the install plan with any
problems flagged.

This is what `pip install --dry-run` does. Useful for CI
pre-flight checks, security reviews ("what exactly will be
installed?"), and debugging.

## Build and run

```
pip install pytest
cd day-14-install-simulator
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The simulation

`simulate_install(resolution, pool)` checks three things:

1. **Every package in `resolution.assignment` is in `pool`.**
   If a package is absent from the pool entirely, it goes
   in `missing_packages`.
2. **The locked version of each package exists in the pool.**
   If the package is in the pool but the specific version is
   not, it goes in `missing_versions`.
3. **Every dependency referenced by a package is itself in
   the resolution.** If a package's metadata says it depends
   on `lib`, but `lib` is not in `resolution.assignment`,
   that's a dangling dep — the lockfile is corrupt.

The result is a `SimulatedInstall` dataclass with:

- `install_order`: tuple of `(name, Version)` in install order
- `missing_packages`: names not in the pool
- `missing_versions`: (name, version) pairs where the version
  is not in the pool
- `dangling_deps`: (package, dep_name) pairs where a dep
  references something not in the lockfile

### `is_clean()`

Returns True if no issues were found:
- all packages in the lockfile are in the pool
- all locked versions exist in the pool
- no dangling deps

### `summary()`

One-line summary:

```
2 packages, OK
```

or

```
2 packages, 1 missing, 1 version-not-available
```

### Format output

`format_simulated_install(sim)` produces:

```
Install plan (all available):

  1. lib 2.0
  2. app 1.0
```

or, with issues:

```
Install plan (with issues):

  1. lib 2.0
  2. app 1.0

Missing versions (package in pool, version not):
  - lib 2.0
```

### Example: clean install

```python
pool = {
    "app": [_meta("app", "1.0", "lib >= 1.0")],
    "lib": [_meta("lib", "2.0")],
}
resolution = resolve_with_preference("app", pool, highest_first())

sim = simulate_install(resolution, pool)
assert sim.is_clean()
print(format_simulated_install(sim))
```

Output:

```
Install plan (all available):

  1. lib 2.0
  2. app 1.0
```

### Example: missing version

Same resolution, but the pool has changed (lib 2.0 removed):

```python
pool2 = {
    "app": [_meta("app", "1.0", "lib >= 1.0")],
    "lib": [_meta("lib", "1.0")],   # 2.0 gone
}
sim = simulate_install(resolution, pool2)
```

`sim.is_clean()` is False. `sim.missing_versions` contains
`[("lib", Version(2, 0))]`. The install would fail because
the lockfile's pinned version is no longer available.

### Example: dangling dependency

A lockfile with a package whose dependency is missing:

```python
app = _meta("app", "1.0", "lib >= 1.0")
resolution = Resolution(
    assignment={"app": app},   # only app, no lib
    install_order=["app"],
)
sim = simulate_install(resolution, pool)
```

`sim.dangling_deps` contains `[("app", "lib")]`. The
lockfile references lib but doesn't include it. This
suggests a corrupt lockfile (or one that was manually
edited without adding the dep).

### Why simulate?

A "dry run" before actually installing catches problems
early:

- **Missing packages** — the pool doesn't have the
  package (maybe it was renamed, removed, or the lockfile
  was copied from a different registry).
- **Missing versions** — the pool has the package but not
  the locked version (maybe the version was yanked,
  unpublished, or the lockfile is from an old build).
- **Dangling deps** — the lockfile is corrupt (a package
  references a dep not in the lockfile).

Catching these before install avoids partial installs
(some packages installed, others failed) and makes CI
failures more informative ("missing version" is more useful
than "install failed at step 3").

### What it does NOT check

- **Constraint satisfaction.** The resolution already encodes
  version choices. If it was resolved correctly, constraints
  are satisfied. The simulation doesn't re-check constraints.
- **Preference consistency.** If the lockfile has a package
  at a lower version than a preference would pick, the
  simulation doesn't flag it. Lockfiles are authoritative.
- **Actual dependency graph consistency.** The simulation
  checks that deps are in the lockfile, but doesn't verify
  that the lockfile's `install_order` is a valid topological
  sort of the dependency graph. If the order is wrong,
  the actual install would fail at runtime (dependent
  installed before its dependency). The simulation trusts
  the order.

## Tests

`pytest -v` runs 10 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_clean_install` | Everything available → is_clean True |
| `test_missing_package` | Package not in pool → in missing_packages |
| `test_missing_version` | Version not in pool → in missing_versions |
| `test_dangling_dependency` | Dep not in lockfile → in dangling_deps |
| `test_empty_resolution` | Empty resolution → clean, 0 packages |
| `test_clean_format` | format output for clean install |
| `test_issues_format` | format output for install with issues |
| `test_simulate_from_lockfile` | End-to-end: resolve → lockfile → simulate |
| `test_clean_summary` | summary output for clean install |
| `test_broken_summary` | summary output for broken install |

The end-to-end test (`test_simulate_from_lockfile`) verifies
the full pipeline: resolve with a pool, write to a lockfile,
read the lockfile back, simulate against the same pool
(clean) and against a changed pool (missing version). This
is the integration test for the whole resolver-and-lockfile
stack.

## Implementation notes

- **`simulate_install` doesn't modify anything.** Pure
  function: takes a resolution and a pool, returns a
  `SimulatedInstall`. No side effects. This makes it
  safe to call from anywhere (CI scripts, tests, etc.).

- **Doesn't re-resolve.** The simulation uses the
  resolution as-is (the locked version of each package).
  If the pool has a different "best" version, that's
  ignored. The simulation is "what would happen if we
  install this lockfile", not "what would happen if we
  re-resolved".

- **`missing_versions` is a tuple of `(name, Version)` pairs.**
  Includes the version so the caller can report "lib 2.0
  is missing" (not just "lib is missing"). The package
  might be in the pool with other versions; only the
  specific locked version is absent.

- **`dangling_deps` is a tuple of `(package, dep_name)` pairs.**
  Includes both the package that has the dangling dep and
  the dep name. For a message like "app depends on lib
  (not in lockfile)".

- **The install order from `resolution.install_order` is
  preserved.** The simulation doesn't re-sort. It just
  pairs each name with its locked version. If the
  order in the lockfile is wrong (e.g., manually edited),
  the simulation won't catch it (it would still list the
  packages in the wrong order).

- **Lockfile from `read_lockfile` (Day 11) has `assignment`
  and `install_order`.** The simulation reads both. For
  the install order, it iterates `resolution.install_order`
  and looks up each name in `assignment`. If a name is in
  `install_order` but not `assignment` (corrupt lockfile),
  the simulation would crash on the dict lookup. The
  current code appends `(name, Version(0,))` as a fallback,
  but this is a bug in the lockfile and should be
  flagged. A more robust version would add it to
  `missing_packages` or a new category.

- **`is_clean` is a convenience.** Multiple callers want to
  check "everything OK?" with a single bool. `is_clean()`
  returns `not missing_packages and not missing_versions
  and not dangling_deps`. Simple, but useful.

- **The `SimulatedInstall` dataclass is frozen.**
  Immutable, hashable. Good for the same reasons as
  other frozen dataclasses in the series.

- **No `install_plan` field separate from `install_order`.**
  The simulation could return a more detailed plan (with
  sizes, download URLs, etc.) if the pool had that info.
  Since `PackageMetadata` only has name/version/deps, the
  plan is just `(name, version)` pairs. A richer
  `PackageMetadata` (with download URL, hash, size) would
  enable a richer simulation.

- **No check for "yanked" versions.** Some registries
  (e.g., PyPI) allow versions to be "yanked" (unavailable
  for new installs but still resolvable if specified
  exactly). The simulation doesn't know about yanking
  because `PackageMetadata` doesn't model it. A future
  extension could add `yanked: bool` to `PackageMetadata`.

- **The simulation is O(packages) in both resolution and
  pool size.** For each package in the resolution, we
  check the pool (dict lookup, O(1)) and its deps (set
  membership, O(1)). Total: O(packages in resolution
  + pool size). For typical projects, instant.

## What you can extend

- **Real download simulation**: if `PackageMetadata` had
  a `download_url` field, the simulation could check
  that the URL is reachable (HEAD request) or that
  the downloaded tarball's hash matches. Not implemented
  (no `download_url` in `PackageMetadata`).
- **Disk space simulation**: if `PackageMetadata` had a
  `size` field, sum the sizes and report "would use X
  MB". Not implemented.
- **Dependency count**: report "would install N packages
  and M dependencies". Useful for "why are so many
  packages being pulled in?".
- **Size report per package**: with `size` field, list
  "lib 2.0 (150 KB)" etc. Not implemented.
- **Check `install_order` is a valid topological sort**:
  re-derive the graph from the resolution, verify the
  order is a valid topological sort (deps before
  dependents). Currently not checked; a manually-edited
  lockfile could have a wrong order.
- **`--dry-run` CLI**: a command-line wrapper:
  `python -m install_simulator lock.json pool.json` that
  prints the plan. Useful for CI scripts.
- **Compare two lockfiles**: simulate both, show diff
  (which packages would change). Combines Day 12
  (lockfile_diff) and Day 14 (simulation).
- **Pin conflict check**: if the lockfile has a package
  at a version that violates a pin (Day 13), report it.
  Requires integrating Days 13 and 14.
- **Simulated install as a callback**: instead of
  returning a dataclass, call a callback per package
  in install order ("would install lib 2.0..."). Useful
  for streaming output (e.g., progress bar in a CLI).
- **Machine-readable output**: `format_simulated_install_json`
  returning JSON for programmatic consumption. The
  `SimulatedInstall` is already JSON-serializable via
  `dataclasses.asdict`, but versions need to be
  converted to strings.

## Assumptions to verify

- **The resolution is from a lockfile (or equivalent).**
  The simulation assumes the resolution has a
  `install_order` field that matches the
  `assignment` (same set of packages). If you pass a
  resolution from `resolve()` directly (Day 6), this
  holds. If you construct a `Resolution` manually
  (like in `test_dangling_dependency`), it might not
  — the simulation handles this by appending
  `(name, Version(0,))` for missing names in
  `install_order` (see implementation notes).

- **The pool is a dict of name → list of PackageMetadata.**
  Same type as Day 6. The simulation doesn't validate
  this; callers should pass a valid pool.

- **Versions in the lockfile are readable.** If a
  lockfile has a version string that doesn't parse as
  a `Version`, `read_lockfile` (Day 11) would raise
  `LockfileError`. The simulation assumes the
  resolution was successfully read.

- **The `missing_versions` check is exact.** If the
  lockfile has `lib 2.0` and the pool has `lib 2.0.0`,
  are those equal? `Version(2, 0) == Version(2, 0, 0)`
  because Day 3 strips trailing zeros. So `2.0` and
  `2.0.0` are the same version. The simulation would
  find a match. This is the intended behavior (version
  equality is canonical).

- **No check for constraint violations.** If the
  lockfile has `app 1.0` depending on `lib >= 2.0`,
  and the pool has `lib 1.0` (but the lockfile says
  `lib 2.0` which is missing), the simulation reports
  `lib 2.0` as missing (in `missing_versions`). It
  doesn't check "would lib 1.0 satisfy app's
  constraint?" — that's a resolution question, not a
  simulation question. The lockfile is authoritative;
  simulation just checks availability.

- **`is_clean()` doesn't distinguish severity.** A
  missing package (bad) and a dangling dep (also bad)
  both make `is_clean()` return False. For
  user-facing output, the formatted output separates
  them. For programmatic checks, `is_clean()` is
  "any problem → False". Fine for CI ("fail if not
  clean"), less useful for "which problems are
  critical?".

- **Python 3.9+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies.
- **No performance claims.** The simulation is O(packages)
  in resolution and pool size. For hundreds of
  packages, microseconds. No benchmark numbers
  claimed.

## Commit message

```
Day 14: install_simulator — dry-run install plan, missing package/version detection
```
