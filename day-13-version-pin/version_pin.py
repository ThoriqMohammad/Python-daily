"""Day 13: version pinning.

The resolver (Days 6-12) picks versions from a pool based
on constraints. Sometimes you want to PIN a specific version:
"install foo 1.5.0, no matter what the constraints say".
Real package managers support this via:

  - `== 1.5.0` constraints (in pip, npm, cargo)
  - Overrides / resolutions (npm `overrides`, yarn `resolutions`)
  - Preferences files (e.g., `.pip/preferences`)

Day 13 adds a pin concept:

  - A Pin is (package_name, pinned_version).
  - `apply_pins(pool, pins)`: for each pin, replace the
    pool entry for that package with a single-version list
    containing only the pinned version. If the pinned
    version isn't in the pool, raise PinError.

  - `verify_pins(pool, pins, root, preference)`: apply pins
    and resolve; verify that all pinned packages got the
    pinned version (i.e., the pins didn't cause a conflict
    that forced a different version).

Pins are a "hard override": if a pinned version conflicts
with constraints, the resolution FAILS (rather than silently
using a different version). This is the behavior most package
managers use — a pin is a promise that the specified version
will be used, and if that's impossible, it's an error.

Usage:

    pins = [Pin("lib", Version.parse("1.5.0"))]
    pinned_pool = apply_pins(pool, pins)
    result = resolve_with_preference("app", pinned_pool, highest_first())
    # result.assignment["lib"].version == 1.5.0 (guaranteed, or error)

Copy-per-day convention: this file is self-contained. It
includes copies of Day 1-12 code plus the new pin functions.
"""

from __future__ import annotations

import json
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator


# --- Day 1-12 code (copied; do not modify) ------------------------


@dataclass
class DependencyGraph:
    _deps: dict[str, set[str]] = field(default_factory=dict)
    _all_nodes: set[str] = field(default_factory=set)

    def add_package(self, name: str, deps: Iterable[str] = ()) -> None:
        if not name or not name.strip():
            raise ValueError("package name must be non-empty")
        self._all_nodes.add(name)
        self._deps.setdefault(name, set()).update(deps)
        self._all_nodes.update(deps)

    def direct_dependencies(self, name: str) -> set[str]:
        return set(self._deps.get(name, set()))

    def packages(self) -> set[str]:
        return set(self._all_nodes)

    def has_package(self, name: str) -> bool:
        return name in self._all_nodes

    def __len__(self) -> int:
        return len(self._deps)

    def __contains__(self, name: str) -> bool:
        return name in self._all_nodes


class CycleError(Exception):
    def __init__(self, cycle: list[str]):
        self.cycle = cycle
        if cycle:
            super().__init__("cycle detected: " + " -> ".join(cycle))
        else:
            super().__init__("cycle detected")


_PRE_ORDER = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2, "c": 2}

_VERSION_RE = re.compile(
    r"^(?P<release>\d+(?:\.\d+)*)"
    r"(?:[.\-]?(?P<prelabel>alpha|beta|rc|a|b|c)(?:[.\-]?(?P<prenum>\d+))?)?"
    r"(?:\+.*)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Version:
    release: tuple[int, ...]
    pre: tuple[str, int] | None = None

    @classmethod
    def parse(cls, text: str) -> "Version":
        text = text.strip()
        m = _VERSION_RE.match(text)
        if not m:
            raise ValueError(f"invalid version: {text!r}")
        parts = [int(p) for p in m.group("release").split(".")]
        while len(parts) > 1 and parts[-1] == 0:
            parts.pop()
        prelabel = m.group("prelabel")
        pre = None
        if prelabel:
            pre = (prelabel.lower(), int(m.group("prenum") or 0))
        return cls(release=tuple(parts), pre=pre)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        a, b = self.release, other.release
        n = max(len(a), len(b))
        a_pad = a + (0,) * (n - len(a))
        b_pad = b + (0,) * (n - len(b))
        ka = (a_pad, 1 if self.pre is None else 0,
              0 if self.pre is None else _PRE_ORDER.get(self.pre[0], 99),
              0 if self.pre is None else self.pre[1])
        kb = (b_pad, 1 if other.pre is None else 0,
              0 if other.pre is None else _PRE_ORDER.get(other.pre[0], 99),
              0 if other.pre is None else other.pre[1])
        return ka < kb

    def __le__(self, other: object) -> bool:
        return self == other or self < other

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return other < self

    def __ge__(self, other: object) -> bool:
        return self == other or self > other

    def __str__(self) -> str:
        s = ".".join(str(p) for p in self.release)
        if self.pre is not None:
            label, number = self.pre
            s += f"{label}{number}"
        return s


class ConstraintError(Exception):
    pass


_OPERATORS = (">=", "<=", "==", "!=", ">", "<")


@dataclass(frozen=True)
class _Comparator:
    op: str
    version: Version

    def matches(self, v: Version) -> bool:
        if self.op == ">=": return v >= self.version
        if self.op == "<=": return v <= self.version
        if self.op == "==": return v == self.version
        if self.op == "!=": return v != self.version
        if self.op == ">":  return v > self.version
        if self.op == "<":  return v < self.version
        raise ValueError(f"unknown operator: {self.op!r}")

    def __str__(self) -> str:
        return f"{self.op} {self.version}"


@dataclass(frozen=True)
class Constraint:
    comparators: tuple[_Comparator, ...] = ()

    @classmethod
    def parse(cls, text: str) -> "Constraint":
        text = text.strip()
        if not text:
            return cls(comparators=())
        comparators: list[_Comparator] = []
        for piece in text.split(","):
            piece = piece.strip()
            if not piece:
                continue
            comparators.append(_parse_one_comparator(piece))
        return cls(comparators=tuple(comparators))

    def satisfied_by(self, version: Version) -> bool:
        return all(c.matches(version) for c in self.comparators)

    def __str__(self) -> str:
        if not self.comparators:
            return "(any)"
        return ", ".join(str(c) for c in self.comparators)


def _parse_one_comparator(text: str) -> _Comparator:
    text = text.strip()
    if not text:
        raise ConstraintError("empty comparator")
    op = None
    version_str = text
    for candidate in _OPERATORS:
        if text.startswith(candidate):
            op = candidate
            version_str = text[len(candidate):].strip()
            break
    if op is None:
        op = "=="
        version_str = text
    try:
        version = Version.parse(version_str)
    except ValueError as e:
        raise ConstraintError(f"invalid version: {e}") from e
    return _Comparator(op=op, version=version)


class MetadataError(Exception):
    pass


@dataclass(frozen=True)
class Dependency:
    name: str
    constraint: Constraint

    def __str__(self) -> str:
        if self.constraint.comparators:
            return f"{self.name} {self.constraint}"
        return self.name


@dataclass(frozen=True)
class PackageMetadata:
    name: str
    version: Version
    dependencies: tuple[Dependency, ...] = ()


def parse_metadata(text: str) -> PackageMetadata:
    fields: dict[str, str] = {}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise MetadataError(f"line {lineno}: expected 'key: value'")
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key in fields:
            raise MetadataError(f"line {lineno}: duplicate key {key!r}")
        fields[key] = value
    if "name" not in fields:
        raise MetadataError("missing 'name' field")
    if "version" not in fields:
        raise MetadataError("missing 'version' field")
    try:
        version = Version.parse(fields["version"])
    except ValueError as e:
        raise MetadataError(f"invalid version: {e}") from e
    deps: list[Dependency] = []
    if "depends" in fields:
        for raw_dep in fields["depends"].split(","):
            raw_dep = raw_dep.strip()
            if not raw_dep:
                continue
            deps.append(_parse_dependency(raw_dep))
    return PackageMetadata(name=fields["name"], version=version,
                           dependencies=tuple(deps))


def _parse_dependency(text: str) -> Dependency:
    text = text.strip()
    if not text:
        raise MetadataError("empty dependency")
    parts = text.split(None, 1)
    name = parts[0]
    if len(parts) > 1:
        try:
            constraint = Constraint.parse(parts[1])
        except ConstraintError as e:
            raise MetadataError(f"invalid constraint: {e}") from e
    else:
        constraint = Constraint.parse("")
    return Dependency(name=name, constraint=constraint)


def to_graph(packages: Iterable[PackageMetadata]) -> DependencyGraph:
    g = DependencyGraph()
    for pkg in packages:
        g.add_package(pkg.name, [d.name for d in pkg.dependencies])
    return g


@dataclass(frozen=True)
class Resolution:
    assignment: dict[str, PackageMetadata]
    install_order: list[str]


class ResolutionError(Exception):
    pass


@dataclass(frozen=True)
class ConstraintSource:
    requirer: str
    constraint: Constraint

    def __str__(self) -> str:
        if self.constraint.comparators:
            return f"{self.requirer} requires {self.constraint}"
        return f"{self.requirer} (no constraint)"


@dataclass(frozen=True)
class Conflict:
    package: str
    constraints: tuple[ConstraintSource, ...]
    available_versions: tuple[Version, ...]

    def explain(self) -> str:
        lines = [f"cannot satisfy constraints on {self.package!r}"]
        if not self.constraints:
            lines.append("  (no constraints imposed)")
        else:
            for cs in self.constraints:
                lines.append(f"  {cs}")
        lines.append(
            f"  available versions: "
            f"{', '.join(str(v) for v in self.available_versions)}"
        )
        for cs in self.constraints:
            ok = [v for v in self.available_versions
                  if cs.constraint.satisfied_by(v)]
            if not ok:
                lines.append(
                    f"  -> NO version satisfies '{cs.requirer} requires "
                    f"{cs.constraint}'"
                )
        all_ok = [
            v for v in self.available_versions
            if all(cs.constraint.satisfied_by(v) for cs in self.constraints)
        ]
        if not all_ok:
            lines.append("  -> NO version satisfies all constraints together")
        return "\n".join(lines)


class ConflictError(ResolutionError):
    def __init__(self, conflict: Conflict):
        self.conflict = conflict
        super().__init__(conflict.explain())


def resolve(
    root: str,
    pool: dict[str, list[PackageMetadata]],
) -> Resolution:
    assignment: dict[str, PackageMetadata] = {}
    constraints: dict[str, list[ConstraintSource]] = {}

    def _satisfies_all(name: str, meta: PackageMetadata) -> bool:
        for cs in constraints.get(name, []):
            if not cs.constraint.satisfied_by(meta.version):
                return False
        return True

    def _resolve(name: str, stack: list[str]) -> None:
        if name in assignment:
            return
        if name not in pool:
            raise ResolutionError(
                f"no versions available for {name!r} "
                f"(required by {stack[-1] if stack else 'root'!r})"
            )
        for meta in pool[name]:
            if not _satisfies_all(name, meta):
                continue
            assignment[name] = meta
            added: list[tuple[str, int]] = []
            for dep in meta.dependencies:
                cs = ConstraintSource(requirer=name, constraint=dep.constraint)
                constraints.setdefault(dep.name, []).append(cs)
                added.append((dep.name, len(constraints[dep.name]) - 1))
            try:
                for dep in meta.dependencies:
                    _resolve(dep.name, stack + [name])
                return
            except ConflictError:
                del assignment[name]
                for dep_name, idx in reversed(added):
                    constraints[dep_name].pop(idx)
                    if not constraints[dep_name]:
                        del constraints[dep_name]
                continue
        all_constraints = tuple(constraints.get(name, []))
        all_versions = tuple(m.version for m in pool.get(name, []))
        raise ConflictError(Conflict(
            package=name,
            constraints=all_constraints,
            available_versions=all_versions,
        ))

    _resolve(root, [])
    graph = to_graph(assignment.values())
    order = _topological_order(graph)
    return Resolution(assignment=assignment, install_order=order)


def _topological_order(graph: DependencyGraph) -> list[str]:
    in_degree: dict[str, int] = {}
    for pkg in graph._all_nodes:
        in_degree[pkg] = len(graph._deps.get(pkg, set()))
    ready: deque[str] = deque(pkg for pkg, deg in in_degree.items() if deg == 0)
    reverse: dict[str, set[str]] = {}
    for pkg, deps in graph._deps.items():
        reverse.setdefault(pkg, set())
        for dep in deps:
            reverse.setdefault(dep, set()).add(pkg)
    order: list[str] = []
    while ready:
        pkg = ready.popleft()
        order.append(pkg)
        for dependent in reverse.get(pkg, set()):
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                ready.append(dependent)
    if len(order) != len(graph._all_nodes):
        raise CycleError([])
    return order


def find_cycle(graph: DependencyGraph) -> list[str] | None:
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = {pkg: WHITE for pkg in graph._all_nodes}
    for start in graph._all_nodes:
        if color[start] != WHITE:
            continue
        stack: list[tuple[str, Iterator[str]]] = [
            (start, iter(graph._deps.get(start, set())))
        ]
        path: list[str] = [start]
        color[start] = GRAY
        while stack:
            node, deps_iter = stack[-1]
            try:
                dep = next(deps_iter)
            except StopIteration:
                color[node] = BLACK
                stack.pop()
                path.pop()
                continue
            if color[dep] == GRAY:
                idx = path.index(dep)
                return path[idx:] + [dep]
            if color[dep] == WHITE:
                color[dep] = GRAY
                path.append(dep)
                stack.append((dep, iter(graph._deps.get(dep, set()))))
    return None


def check_no_cycles(pool: dict[str, list[PackageMetadata]]) -> None:
    graph = DependencyGraph()
    for name, versions in pool.items():
        for meta in versions:
            graph.add_package(name, [d.name for d in meta.dependencies])
    cycle = find_cycle(graph)
    if cycle is not None:
        raise CycleError(cycle)


@dataclass(frozen=True)
class VersionPreference:
    name: str
    key: Callable[[PackageMetadata], Version]
    reverse: bool


def highest_first() -> VersionPreference:
    return VersionPreference(
        name="highest_first",
        key=lambda m: m.version,
        reverse=True,
    )


def lowest_first() -> VersionPreference:
    return VersionPreference(
        name="lowest_first",
        key=lambda m: m.version,
        reverse=False,
    )


def apply_preference(
    pool: dict[str, list[PackageMetadata]],
    preference: VersionPreference,
) -> dict[str, list[PackageMetadata]]:
    return {
        name: sorted(versions, key=preference.key, reverse=preference.reverse)
        for name, versions in pool.items()
    }


def resolve_with_preference(
    root: str,
    pool: dict[str, list[PackageMetadata]],
    preference: VersionPreference | None = None,
) -> Resolution:
    if preference is None:
        preference = highest_first()
    sorted_pool = apply_preference(pool, preference)
    return resolve(root, sorted_pool)


class LockfileError(Exception):
    pass


LOCKFILE_FORMAT_VERSION = 1


def write_lockfile(resolution: Resolution, root: str, path: str) -> None:
    packages: dict[str, dict] = {}
    for name, meta in resolution.assignment.items():
        packages[name] = {
            "version": str(meta.version),
            "dependencies": [str(d) for d in meta.dependencies],
        }
    lock = {
        "version": LOCKFILE_FORMAT_VERSION,
        "root": root,
        "packages": packages,
        "install_order": list(resolution.install_order),
    }
    with open(path, "w") as f:
        json.dump(lock, f, indent=2)
        f.write("\n")


def read_lockfile(path: str) -> Resolution:
    try:
        with open(path) as f:
            lock = json.load(f)
    except json.JSONDecodeError as e:
        raise LockfileError(f"invalid JSON in lockfile: {e}") from e
    if "version" not in lock:
        raise LockfileError("lockfile missing 'version' field")
    if lock["version"] != LOCKFILE_FORMAT_VERSION:
        raise LockfileError(f"unsupported lockfile version {lock['version']}")
    if "packages" not in lock:
        raise LockfileError("lockfile missing 'packages' field")
    if "install_order" not in lock:
        raise LockfileError("lockfile missing 'install_order' field")
    assignment: dict[str, PackageMetadata] = {}
    for name, info in lock["packages"].items():
        if "version" not in info:
            raise LockfileError(f"package {name!r} missing 'version' field")
        try:
            version = Version.parse(info["version"])
        except ValueError as e:
            raise LockfileError(f"invalid version for {name!r}: {e}") from e
        deps: list[Dependency] = []
        for dep_str in info.get("dependencies", []):
            try:
                deps.append(_parse_dependency(dep_str))
            except MetadataError as e:
                raise LockfileError(f"invalid dependency in {name!r}: {e}") from e
        assignment[name] = PackageMetadata(name=name, version=version, dependencies=tuple(deps))
    return Resolution(assignment=assignment, install_order=list(lock["install_order"]))


def install_from_lockfile(path: str) -> list[str]:
    resolution = read_lockfile(path)
    print(f"Installing from {path}:")
    for i, name in enumerate(resolution.install_order, 1):
        meta = resolution.assignment[name]
        print(f"  {i}. {name} {meta.version}")
    return resolution.install_order


@dataclass(frozen=True)
class PackageChange:
    name: str
    kind: str
    old_version: Version | None
    new_version: Version | None


@dataclass(frozen=True)
class LockfileDiff:
    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: tuple[PackageChange, ...]

    def all_changes(self) -> tuple[PackageChange, ...]:
        changes: list[PackageChange] = []
        for name in self.added:
            changes.append(PackageChange(name=name, kind="added", old_version=None, new_version=None))
        for name in self.removed:
            changes.append(PackageChange(name=name, kind="removed", old_version=None, new_version=None))
        changes.extend(self.changed)
        return tuple(sorted(changes, key=lambda c: c.name))

    def is_empty(self) -> bool:
        return not self.added and not self.removed and not self.changed


def compute_diff(old: Resolution, new: Resolution) -> LockfileDiff:
    old_names = set(old.assignment.keys())
    new_names = set(new.assignment.keys())
    added = new_names - old_names
    removed = old_names - new_names
    common = old_names & new_names
    changed: list[PackageChange] = []
    for name in common:
        old_v = old.assignment[name].version
        new_v = new.assignment[name].version
        if old_v == new_v:
            continue
        kind = "upgraded" if new_v > old_v else "downgraded"
        changed.append(PackageChange(name=name, kind=kind, old_version=old_v, new_version=new_v))
    return LockfileDiff(
        added=tuple(sorted(added)),
        removed=tuple(sorted(removed)),
        changed=tuple(sorted(changed, key=lambda c: c.name)),
    )


def format_diff(diff: LockfileDiff, verbose: bool = False) -> str:
    if diff.is_empty():
        return "(no changes)"
    lines: list[str] = []
    for name in diff.added:
        lines.append(f"+ {name} (added)")
    for name in diff.removed:
        lines.append(f"- {name} (removed)")
    for change in diff.changed:
        old_s = str(change.old_version) if change.old_version else "?"
        new_s = str(change.new_version) if change.new_version else "?"
        lines.append(f"~ {change.name} {old_s} -> {new_s} ({change.kind})")
    return "\n".join(lines)


def format_diff_summary(diff: LockfileDiff) -> str:
    n_upgraded = sum(1 for c in diff.changed if c.kind == "upgraded")
    n_downgraded = sum(1 for c in diff.changed if c.kind == "downgraded")
    parts: list[str] = []
    if diff.added:
        parts.append(f"{len(diff.added)} added")
    if diff.removed:
        parts.append(f"{len(diff.removed)} removed")
    if n_upgraded:
        parts.append(f"{n_upgraded} upgraded")
    if n_downgraded:
        parts.append(f"{n_downgraded} downgraded")
    if not parts:
        return "no changes"
    return ", ".join(parts)


# --- Day 13 additions: version pinning ----------------------------


class PinError(Exception):
    """Raised when a pin cannot be applied (e.g., pinned version
    not in the pool)."""


@dataclass(frozen=True)
class Pin:
    """A pin: force `package` to exactly `version` regardless
    of what constraints say.

    Attributes:
        package: the package name.
        version: the pinned version.
    """
    package: str
    version: Version

    def __str__(self) -> str:
        return f"{self.package}=={self.version}"


def apply_pins(
    pool: dict[str, list[PackageMetadata]],
    pins: Iterable[Pin],
) -> dict[str, list[PackageMetadata]]:
    """Apply pins to a pool, returning a new pool.

    For each pin (package, version):
      - If the package is not in the pool: raise PinError.
      - If the pinned version is not in the pool's version
        list: raise PinError.
      - Otherwise: replace the pool entry for the package
        with a single-version list containing only the pinned
        version.

    The original pool is not modified. Returns a new dict.

    Rationale: a pin is a promise. If the specified version
    isn't available, that's an error — the pin can't be
    honored. Real package managers either fail (strict pins)
    or warn and use the nearest version (loose pins). This
    demo uses strict pins.

    Args:
        pool: the pool (may have multiple versions per package).
        pins: the pins to apply.

    Returns:
        A new pool with pinned packages restricted to their
        pinned versions.
    """
    pinned_pool = {name: list(versions) for name, versions in pool.items()}

    for pin in pins:
        if pin.package not in pinned_pool:
            raise PinError(f"cannot pin {pin.package!r}: not in pool")

        versions = pinned_pool[pin.package]
        # Find the pinned version in the pool's version list
        matching = [m for m in versions if m.version == pin.version]
        if not matching:
            raise PinError(
                f"cannot pin {pin.package!r} to {pin.version}: "
                f"not available (available: "
                f"{', '.join(str(m.version) for m in versions)})"
            )

        pinned_pool[pin.package] = matching

    return pinned_pool


def resolve_with_pins(
    root: str,
    pool: dict[str, list[PackageMetadata]],
    pins: Iterable[Pin],
    preference: VersionPreference | None = None,
) -> Resolution:
    """Resolve with pins applied.

    Applies pins to the pool (restricting pinned packages to
    their exact versions), then resolves with the given
    preference (default highest_first).

    Args:
        root: entry point package.
        pool: the pool.
        pins: pins to apply.
        preference: optional version preference.

    Returns:
        A Resolution. Pinned packages are guaranteed to be at
        their pinned versions (or PinError / ConflictError is
        raised).

    Raises:
        PinError: if a pin can't be applied (missing package
            or missing version).
        ConflictError: if the pinned resolution has a conflict.
        ResolutionError: if a required package is missing.
    """
    pinned_pool = apply_pins(pool, pins)
    return resolve_with_preference(root, pinned_pool, preference)


def check_pins(
    pool: dict[str, list[PackageMetadata]],
    pins: Iterable[Pin],
) -> list[str]:
    """Check whether each pin is satisfiable given the pool.

    Unlike `apply_pins`, this doesn't modify the pool. It
    just reports whether each pin could be applied.

    Returns a list of "issues": for each pin that would fail,
    a human-readable message. Empty list means all pins are
    applicable.

    Useful as a pre-flight check before resolution:
    "is this pin set valid for the current pool?"

    Args:
        pool: the pool.
        pins: the pins to check.

    Returns:
        List of issue messages. Empty if all pins are valid.
    """
    issues: list[str] = []
    for pin in pins:
        if pin.package not in pool:
            issues.append(f"cannot pin {pin.package!r}: not in pool")
            continue
        versions = pool[pin.package]
        if not any(m.version == pin.version for m in versions):
            issues.append(
                f"cannot pin {pin.package!r} to {pin.version}: "
                f"available versions: "
                f"{', '.join(str(m.version) for m in versions)}"
            )
    return issues
