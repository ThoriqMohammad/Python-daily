# Day 13 — version_pin

**Version pinning** for the resolver. A pin forces a specific
version of a package, overriding the normal resolution and
preference logic. Pins are a promise: if the pinned version
isn't available or conflicts with constraints, resolution
fails with a clear error instead of silently using a
different version.

## Build and run

```
pip install pytest
cd day-13-version-pin
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

Python 3.9+ is assumed.

## How it works

### The pin concept

A `Pin` is a `(package, version)` pair:

```python
@dataclass(frozen=True)
class Pin:
    package: str
    version: Version
```

Semantically, a pin says: "install this exact version of this
package." Unlike a constraint (which says "any version
satisfying these bounds"), a pin says "this one specific
version."

### `apply_pins(pool, pins)`

Takes a pool (dict of package → list of versions) and a list
of pins. Returns a **new pool** where each pinned package's
version list is restricted to just the pinned version:

```python
pool = {"foo": [foo_1.0, foo_2.0, foo_3.0]}
pins = [Pin("foo", Version.parse("2.0"))]
pinned = apply_pins(pool, pins)
# pinned["foo"] == [foo_2.0]  (only the pinned version)
```

If a pin references a package or version that isn't in the
pool, `apply_pins` raises `PinError` with a descriptive
message:

```
PinError: cannot pin 'foo' to 3.0: not available (available: 1.0, 2.0)
```

The original pool is not modified (apply_pins returns a new
dict). This is functional-style: callers can keep the
original and try different pin sets without corrupting
shared state.

### `resolve_with_pins(root, pool, pins, preference)`

Convenience wrapper: `apply_pins` then `resolve_with_preference`.
Pinned packages are guaranteed to be at their pinned version
(the pool has only that version), or `PinError` / `ConflictError`
is raised.

```python
result = resolve_with_pins("app", pool, pins, highest_first())
assert result.assignment["lib"].version == Version.parse("2.0")
```

### `check_pins(pool, pins)`

A pre-flight check: does each pin refer to a package and
version that exist in the pool? Returns a list of issue
messages (empty = all valid). Useful before resolution:

```python
issues = check_pins(pool, [Pin("foo", Version.parse("99.0"))])
if issues:
    print("Invalid pins:", issues)
    # don't try to resolve
```

Unlike `apply_pins` (which raises on the first bad pin),
`check_pins` collects all issues. Useful for showing
multiple errors at once.

### Why pins are strict

Two design choices for pins:

1. **Strict** (what this demo does): if the pinned version
   doesn't exist or can't satisfy constraints, FAIL with
   an error. The pin is a hard promise.

2. **Loose**: if the pin doesn't work, fall back to normal
   resolution. The pin is a preference.

Real package managers vary:

| Tool | Pin behavior |
|------|--------------|
| pip (`foo==1.5.0`) | Strict — must be installed exactly |
| npm `overrides` | Strict — must be installed exactly |
| yarn `resolutions` | Strict |
| Cargo (`foo = "=1.5.0"`) | Strict |

Strict is the more useful behavior: if you pin a version
because "1.4.0 has a critical bug we're avoiding" or "1.5.0
has the fix we need", you want a hard error if the pin can't
be honored (not silent use of 1.4.0 or 1.6.0). The demo uses
strict.

### Example: pinning a library

```python
pool = {
    "webapp": [parse_metadata("name: webapp\nversion: 1.0\ndepends: framework >= 2.0")],
    "framework": [
        parse_metadata("name: framework\nversion: 2.0\ndepends: lib >= 1.0"),
        parse_metadata("name: framework\nversion: 2.1\ndepends: lib >= 2.0"),
    ],
    "lib": [
        parse_metadata("name: lib\nversion: 1.0"),
        parse_metadata("name: lib\nversion: 2.0"),
        parse_metadata("name: lib\nversion: 3.0"),
    ],
}

# Without pins, highest_first resolves to lib 3.0 (via framework 2.1)
result = resolve_with_preference("webapp", pool, highest_first())
# result: framework=2.1, lib=3.0

# With a pin on lib, we force lib = 2.0
pins = [Pin("lib", Version.parse("2.0"))]
result = resolve_with_pins("webapp", pool, pins, highest_first())
# But framework 2.1 requires lib >= 2.0 (ok), framework 2.0 requires >= 1.0 (ok)
# framework 2.1 picks highest framework that works with lib=2.0
# result: framework=2.1, lib=2.0 (lib is pinned)
```

In this case the pin works (framework 2.1's constraint `lib >= 2.0`
is satisfied by `lib = 2.0`). If the pin were `lib = 1.0`,
framework 2.1 would fail (`1.0 >= 2.0` is false), so the resolver
would backtrack to framework 2.0 (which requires `lib >= 1.0`,
satisfied by `1.0`). If framework 2.0 also failed, resolution
would fail with `ConflictError`.

### When a pin causes a conflict

If the pinned version violates some constraint in the
dependency graph, `resolve_with_pins` raises `ConflictError`:

```python
pool = {
    "app": [_meta("app", "1.0", "lib >= 2.0")],
    "lib": [_meta("lib", "1.0"), _meta("lib", "2.0")],
}
pins = [Pin("lib", Version.parse("1.0"))]
resolve_with_pins("app", pool, pins, highest_first())
# ConflictError: app requires lib >= 2.0, but pinned lib is 1.0
```

The `Conflict` from Day 7 is what gets raised (via
`ConflictError`). The conflict's constraints list will
include the "requires >= 2.0" from app, and the available
versions will be `[1.0]` (only the pinned version, since
`apply_pins` restricted the pool). So the error message
shows:
- constraints: app requires >= 2.0
- available: 1.0
- conclusion: no version satisfies

That's a clear error message explaining the conflict: "you
pinned lib=1.0, but app requires lib >= 2.0, so the pin
can't be honored."

## Tests

`pytest -v` runs 13 tests across three classes.

| Test | What it verifies |
|------|------------------|
| `test_pin_single_package` | Pin restricts pool to 1 version |
| `test_pin_does_not_modify_original` | Original pool unchanged |
| `test_pin_missing_package_raises` | Missing package → `PinError` |
| `test_pin_missing_version_raises` | Missing version → `PinError` |
| `test_multiple_pins` | Multiple pins applied independently |
| `test_pin_picks_pinned_version` | Resolution picks pinned version (overrides highest_first) |
| `test_pin_in_dependency_chain` | Pin on transitive dependency works |
| `test_pin_conflicts_with_constraint` | Pin conflicting with constraint → `ConflictError` |
| `test_pin_missing_package_raises` | (in resolution context) |
| `test_all_pins_valid` | `check_pins` returns empty list for valid pins |
| `test_pin_version_missing` | `check_pins` reports missing version |
| `test_pin_package_missing` | `check_pins` reports missing package |
| `test_multiple_issues` | `check_pins` collects all issues |

The `test_pin_conflicts_with_constraint` test is the
important one: it verifies that a pin violating a constraint
causes a `ConflictError` (not silently falls back to a
different version). This is the "strict pin" behavior.

## Implementation notes

- **Pins are applied as a pool restriction, not a resolver
  change.** `apply_pins` produces a new pool where pinned
  packages have only one version. The resolver (Day 6-12)
  then runs unchanged on the restricted pool. This is the
  same "pre-processing" pattern as Day 9's `apply_preference`.
  Cleaner than threading a pin parameter through the
  resolver's recursion.

- **The pin's package must be in the pool.** If you pin
  `foo` to `1.0` but `foo` isn't in the pool, `apply_pins`
  raises `PinError`. This is a "you're trying to pin
  something that doesn't exist" error. A production
  implementation might silently skip the pin (treat as
  "no such package, no need to pin") or report it as a
  warning. The demo uses strict (raise).

- **The pinned version must be in the pool.** If you pin
  `foo` to `3.0` but the pool has `foo` at `1.0` and
  `2.0` only, `apply_pins` raises `PinError`. This means
  pins can't add new versions to the pool — they can only
  select from what's available. If you want to "pin to
  a version not in the pool", you need to add it first
  (change the pool to include it) — pins don't fetch
  packages.

- **Pins are immutable.** `Pin` is a frozen dataclass. Once
  created, the (package, version) pair can't be changed.
  This matches the other dataclasses in the series.

- **Strict pin behavior.** See "Why pins are strict" above.
  `resolve_with_pins` does NOT fall back to "use whatever
  version satisfies constraints" if the pin fails. It raises.

- **No version-format validation on pin creation.** `Pin("foo",
  Version.parse("1.0"))` requires a valid `Version` object.
  You can't pass a string directly — you'd need
  `Version.parse("1.0")`. A convenience constructor
  `Pin.from_str("foo==1.0")` would parse the string form
  (like pip's syntax). Not implemented.

- **`check_pins` returns all issues, not just the first.**
  This is more useful than fail-on-first because users can
  fix all problems at once instead of one at a time. The
  messages are descriptive ("available versions: 1.0, 2.0")
  so the user knows what's wrong.

- **No pin conflict detection.** If two pins conflict (e.g.,
  `Pin("foo", 1.0)` and `Pin("foo", 2.0)`), `apply_pins`
  would apply them in order, and the second would replace
  the first (or the first would restrict, then the second
  would fail because it's not in the restricted pool).
  Not explicitly tested but the behavior is deterministic:
  later pins win (last one restricts to its version).
  A more thorough implementation would detect conflicting
  pin sets and error. Not implemented.

- **Pins don't interact with preferences.** A pin overrides
  any preference (highest_first, lowest_first). `apply_pins`
  restricts the pool BEFORE `apply_preference` sorts it,
  so the pinned version is the only version available, and
  the preference has nothing to sort. This is correct:
  a pin is stronger than a preference.

- **No `unpin` / `remove_pin`.** Once pins are applied to
  a pool (via `apply_pins`), there's no way to "unpin" —
  you'd need to keep the original pool and re-apply
  fewer pins. Since `apply_pins` doesn't modify the input
  pool, this is straightforward: `apply_pins(original_pool,
  fewer_pins)`. No explicit `unpin` function needed.

## What you can extend

- **`Pin.from_str`**: parse `"foo==1.0"` or `"foo 1.0"` or
  `"foo@1.0"` into a `Pin`. The exact syntax is a choice
  (pip uses `==`, npm uses `@`). A helper that accepts
  any common form would be convenient.
- **Pin file format**: read pins from a text file (`pins.txt`
  with one `package==version` per line) or JSON. Then
  `apply_pins_from_file(pool, "pins.txt")`. Convenient for
  "here's our build's pinned versions".
- **Pin with a `reason` field**: `Pin("foo", 1.0, reason=
  "1.4.0 has CVE-2024-12345")`. Include the reason in
  error messages ("cannot honor pin foo=1.0: reason: ...").
  Useful for documentation.
- **Soft pins**: a separate `Prefer` type that says "use
  this version if possible, but fall back to normal
  resolution if not". Different semantics from `Pin`.
- **Pin conflict detection**: if two pins target the same
  package with different versions, raise a specific
  `PinConflictError`. Currently, later pins win
  (deterministic but perhaps surprising).
- **Pin graph visualization**: given a set of pins, show
  the resulting resolution graph (which packages are
  pinned, which are resolved normally, which are transitive
  dependencies of pinned packages). Useful for "why is
  this package installed?" debugging.
- **Lockfile integration**: "resolve with pins, write
  lockfile". The lockfile records the pinned resolution.
  Then "read lockfile, install" (Day 11) gives the same
  result even without the pins (since the lockfile has
  the exact versions). Pins and lockfiles are two
  mechanisms for the same goal (reproducibility), and
  they compose: pins select the initial resolution,
  lockfile records it.
- **Pin override config**: a `.pinrc` file in the project
  root that `resolve_with_pins` auto-loads. Like
  `.npmrc` overrides or `.cargo/config.toml`. Not
  implemented.
- **Pin inheritance**: if package A is pinned, and A's
  dependencies are also pinned, applying both pins
  must be consistent. The current implementation handles
  this correctly (both pins are applied, both packages
  are restricted to their pinned versions). But there's
  no "pin A and all its transitive deps" convenience.
- **Compare with pip's `==`**: `pip install "foo==1.5.0"`
  is essentially a pin (a constraint that's exactly
  one version). The demo's `Pin` is a separate type
  from `Constraint`, but functionally equivalent to
  `Constraint.parse("== 1.5.0")`. A future refactor
  could unify them (a `Pin` is just a specific kind of
  constraint). Not done here to keep the concepts
  separate.

## Assumptions to verify

- **A pin's version is a `Version` object, not a string.**
  The caller must call `Version.parse(...)` before
  constructing the `Pin`. A convenience `Pin.from_str`
  would accept strings. Not implemented.
- **The pool's version lists are not shared with the caller
  after `apply_pins`.** `apply_pins` returns a new dict,
  but the lists inside are new lists (created via
  `{name: list(versions) for ...}`). If a caller
  mutates the returned pool, the original isn't
  affected. This is a shallow copy but the values are
  lists (new lists), so mutation is safe.
- **`apply_pins` raises `PinError` on the first bad pin.**
  If you have 3 pins and the second is invalid, the
  exception is raised for that pin, and pins 1 and 3
  aren't applied. The caller can't tell which pins
  succeeded (since the exception aborts the whole call).
  For "collect all errors" use `check_pins` first, then
  apply (which will succeed or raise on the checked pins).
- **Pin resolution is deterministic.** Given the same pool
  and the same pins, `apply_pins` produces the same
  restricted pool. Then `resolve_with_preference`
  (with fixed preference) produces the same resolution.
  No randomness in the process.
- **Pins don't override the dependency graph.** If you
  pin `foo=1.0`, but `foo 1.0` has a dependency on `bar`
  that requires `bar >= 2.0`, and `bar` 2.0 doesn't exist
  in the pool, the resolution fails (bar's dependency can't
  be satisfied). Pins don't magically fix missing
  dependencies — they just restrict what versions can be
  chosen.
- **No performance claims.** `apply_pins` is O(pins ×
  pool_size) — for typical projects (hundreds of packages,
  few pins), instant. Resolution complexity is unchanged
  from Day 6 (backtracking).
- **Python 3.9+.** Uses modern generic type syntax.
- **`pytest` is installed.** No other third-party
  dependencies.

## Commit message

```
Day 13: version_pin — force specific versions, strict pins, check_pins
```
