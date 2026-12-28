"""Day 16: pool loader.

The resolver (Days 6-14) takes a `pool` — a dict of
package name → list of PackageMetadata. How that pool is
loaded from disk is the loader's job.

Day 16 provides `load_pool`, a function that reads packages
from a directory of metadata files, or from a single JSON
file, or from a text-block format (metadata blocks
separated by blank lines).

Three formats:

  1. TEXT (metadata blocks separated by blank lines):

        name: app
        version: 1.0
        depends: lib >= 1.0

        name: lib
        version: 2.0

     This is the format the CLI (Day 15) already uses.

  2. JSON (a list of package metadata objects):

        [
          {"name": "app", "version": "1.0",
           "depends": ["lib >= 1.0"]},
          {"name": "lib", "version": "2.0"}
        ]

     Easier to generate programmatically. Supports
     arbitrary extra fields (ignored by the loader).

  3. DIRECTORY (one metadata file per package version):

        pool/
          app-1.0.txt
          lib-1.0.txt
          lib-2.0.txt

     Each file contains a single metadata declaration
     (name, version, optionally depends). The filename
     is not parsed; the name inside the file is used.

The loader validates:
  - Every package has a name and version.
  - Versions parse correctly.
  - No duplicate (name, version) pairs (a package can
    have multiple versions, but not the same version
    twice).
  - Dependencies are valid (parseable constraints).

Errors are reported with the source (file, line, or
index) and a clear message.

Copy-per-day convention: this file is self-contained. It
includes copies of Day 1-15 code plus the new loader
functions.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator


# --- Day 1-15 code (copied; do not modify) ------------------------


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


class PinError(Exception):
    pass


@dataclass(frozen=True)
class Pin:
    package: str
    version: Version

    def __str__(self) -> str:
        return f"{self.package}=={self.version}"


def apply_pins(
    pool: dict[str, list[PackageMetadata]],
    pins: Iterable[Pin],
) -> dict[str, list[PackageMetadata]]:
    pinned_pool = {name: list(versions) for name, versions in pool.items()}
    for pin in pins:
        if pin.package not in pinned_pool:
            raise PinError(f"cannot pin {pin.package!r}: not in pool")
        versions = pinned_pool[pin.package]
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
    pinned_pool = apply_pins(pool, pins)
    return resolve_with_preference(root, pinned_pool, preference)


def check_pins(
    pool: dict[str, list[PackageMetadata]],
    pins: Iterable[Pin],
) -> list[str]:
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


@dataclass(frozen=True)
class SimulatedInstall:
    install_order: tuple[tuple[str, Version], ...]
    missing_packages: tuple[str, ...]
    missing_versions: tuple[tuple[str, Version], ...]
    dangling_deps: tuple[tuple[str, str], ...]

    def is_clean(self) -> bool:
        return (
            not self.missing_packages
            and not self.missing_versions
            and not self.dangling_deps
        )

    def summary(self) -> str:
        parts: list[str] = []
        parts.append(f"{len(self.install_order)} packages")
        if self.missing_packages:
            parts.append(f"{len(self.missing_packages)} missing")
        if self.missing_versions:
            parts.append(f"{len(self.missing_versions)} version-not-available")
        if self.dangling_deps:
            parts.append(f"{len(self.dangling_deps)} dangling-deps")
        if self.is_clean():
            parts.append("OK")
        return ", ".join(parts)


def simulate_install(
    resolution: Resolution,
    pool: dict[str, list[PackageMetadata]],
) -> SimulatedInstall:
    missing_packages: list[str] = []
    missing_versions: list[tuple[str, Version]] = []
    dangling_deps: list[tuple[str, str]] = []
    locked_names = set(resolution.assignment.keys())

    for name, meta in resolution.assignment.items():
        if name not in pool:
            missing_packages.append(name)
            continue
        pool_versions = {m.version for m in pool[name]}
        if meta.version not in pool_versions:
            missing_versions.append((name, meta.version))
        for dep in meta.dependencies:
            if dep.name not in locked_names:
                dangling_deps.append((name, dep.name))

    install_order: list[tuple[str, Version]] = []
    for name in resolution.install_order:
        if name in resolution.assignment:
            install_order.append((name, resolution.assignment[name].version))
        else:
            install_order.append((name, Version.parse("0")))

    return SimulatedInstall(
        install_order=tuple(install_order),
        missing_packages=tuple(missing_packages),
        missing_versions=tuple(missing_versions),
        dangling_deps=tuple(dangling_deps),
    )


def format_simulated_install(sim: SimulatedInstall) -> str:
    lines: list[str] = []
    if sim.is_clean():
        lines.append("Install plan (all available):")
    else:
        lines.append("Install plan (with issues):")
    lines.append("")
    for i, (name, version) in enumerate(sim.install_order, 1):
        lines.append(f"  {i}. {name} {version}")
    if sim.missing_packages:
        lines.append("")
        lines.append("Missing packages (not in pool):")
        for name in sim.missing_packages:
            lines.append(f"  - {name}")
    if sim.missing_versions:
        lines.append("")
        lines.append("Missing versions (package in pool, version not):")
        for name, version in sim.missing_versions:
            lines.append(f"  - {name} {version}")
    if sim.dangling_deps:
        lines.append("")
        lines.append("Dangling dependencies (referenced but not in lockfile):")
        for pkg, dep_name in sim.dangling_deps:
            lines.append(f"  - {pkg} depends on {dep_name} (not in lockfile)")
    return "\n".join(lines)


# --- Day 16 additions: pool loader --------------------------------


class PoolLoadError(Exception):
    """Raised when a pool cannot be loaded (invalid format,
    duplicate versions, etc.)."""


@dataclass(frozen=True)
class LoadedPool:
    """Result of loading a pool.

    Attributes:
        pool: dict of package name → list of PackageMetadata.
        source: description of where the pool came from
            (file path, directory path, format).
        package_count: number of distinct package names.
        version_count: total number of package versions.
    """
    pool: dict[str, list[PackageMetadata]]
    source: str
    package_count: int
    version_count: int

    def summary(self) -> str:
        return (
            f"Loaded {self.package_count} packages "
            f"({self.version_count} versions) from {self.source}"
        )


def _group_metadata(
    packages: Iterable[PackageMetadata],
    source: str,
) -> LoadedPool:
    """Group PackageMetadata objects by name into a pool.

    Checks for duplicate (name, version) pairs. Returns a
    LoadedPool. Raises PoolLoadError on duplicates.
    """
    pool: dict[str, list[PackageMetadata]] = {}
    seen: set[tuple[str, Version]] = set()
    version_count = 0

    for meta in packages:
        key = (meta.name, meta.version)
        if key in seen:
            raise PoolLoadError(
                f"duplicate version: {meta.name} {meta.version} "
                f"(in {source})"
            )
        seen.add(key)
        pool.setdefault(meta.name, []).append(meta)
        version_count += 1

    return LoadedPool(
        pool=pool,
        source=source,
        package_count=len(pool),
        version_count=version_count,
    )


def load_pool_from_text(text: str, source: str = "<string>") -> LoadedPool:
    """Load a pool from the text-block format (metadata blocks
    separated by blank lines).

    Format:

        name: app
        version: 1.0
        depends: lib >= 1.0

        name: lib
        version: 1.0

        name: lib
        version: 2.0

    Each block is parsed with parse_metadata (Day 5). Multiple
    versions of the same package are allowed (each in its own
    block). Duplicate (name, version) pairs raise PoolLoadError.
    """
    blocks: list[str] = []
    current: list[str] = []

    for line in text.splitlines():
        if line.strip() == "":
            if current:
                blocks.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        blocks.append("\n".join(current))

    metas: list[PackageMetadata] = []
    for i, block in enumerate(blocks):
        try:
            meta = parse_metadata(block)
        except MetadataError as e:
            raise PoolLoadError(
                f"block {i + 1} in {source}: {e}"
            ) from e
        metas.append(meta)

    return _group_metadata(metas, source)


def load_pool_from_json(text: str, source: str = "<json>") -> LoadedPool:
    """Load a pool from a JSON list of package metadata objects.

    Format:

        [
          {"name": "app", "version": "1.0",
           "depends": ["lib >= 1.0"]},
          {"name": "lib", "version": "2.0"}
        ]

    Extra fields are ignored. Each object must have "name"
    and "version" (string). "depends" is optional (list of
    strings, same format as metadata files).
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise PoolLoadError(f"invalid JSON in {source}: {e}") from e

    if not isinstance(data, list):
        raise PoolLoadError(
            f"{source}: expected JSON list, got {type(data).__name__}"
        )

    metas: list[PackageMetadata] = []
    for i, obj in enumerate(data):
        if not isinstance(obj, dict):
            raise PoolLoadError(
                f"{source}: item {i}: expected dict, got {type(obj).__name__}"
            )
        if "name" not in obj:
            raise PoolLoadError(f"{source}: item {i}: missing 'name'")
        if "version" not in obj:
            raise PoolLoadError(f"{source}: item {i}: missing 'version'")

        name = obj["name"]
        if not isinstance(name, str) or not name.strip():
            raise PoolLoadError(
                f"{source}: item {i}: invalid name {name!r}"
            )

        version_str = obj["version"]
        if not isinstance(version_str, str):
            raise PoolLoadError(
                f"{source}: item {i}: version must be string, "
                f"got {type(version_str).__name__}"
            )
        try:
            version = Version.parse(version_str)
        except ValueError as e:
            raise PoolLoadError(
                f"{source}: item {i}: invalid version {version_str!r}: {e}"
            ) from e

        deps_strs = obj.get("depends", [])
        if not isinstance(deps_strs, list):
            raise PoolLoadError(
                f"{source}: item {i}: 'depends' must be a list"
            )
        deps: list[Dependency] = []
        for dep_str in deps_strs:
            if not isinstance(dep_str, str):
                raise PoolLoadError(
                    f"{source}: item {i}: dependency must be string"
                )
            try:
                deps.append(_parse_dependency(dep_str))
            except MetadataError as e:
                raise PoolLoadError(
                    f"{source}: item {i}: invalid dependency {dep_str!r}: {e}"
                ) from e

        metas.append(PackageMetadata(name=name, version=version, dependencies=tuple(deps)))

    return _group_metadata(metas, source)


def load_pool_from_directory(path: str) -> LoadedPool:
    """Load a pool from a directory of metadata files.

    Each file in the directory is a single metadata
    declaration (name, version, optionally depends). The
    filename is not parsed; the name inside the file is
    used.

    Only files with `.txt` or `.md` extension are loaded;
    others are ignored (e.g., README, .gitignore, ...).

    Format per file:

        name: foo
        version: 1.0
        depends: bar >= 1.0
    """
    if not os.path.isdir(path):
        raise PoolLoadError(f"{path}: not a directory")

    metas: list[PackageMetadata] = []
    entries = sorted(os.listdir(path))

    for filename in entries:
        if not (filename.endswith(".txt") or filename.endswith(".md")):
            continue
        full_path = os.path.join(path, filename)
        if not os.path.isfile(full_path):
            continue
        try:
            with open(full_path) as f:
                content = f.read()
        except OSError as e:
            raise PoolLoadError(f"cannot read {full_path}: {e}") from e
        try:
            meta = parse_metadata(content)
        except MetadataError as e:
            raise PoolLoadError(f"{full_path}: {e}") from e
        metas.append(meta)

    return _group_metadata(metas, f"directory:{path}")


def load_pool(path: str) -> LoadedPool:
    """Load a pool from a file or directory.

    If `path` is a directory, uses `load_pool_from_directory`.
    Otherwise reads the file and auto-detects the format:

      - JSON if the content starts with `[` (after whitespace).
      - Text-block format otherwise.
    """
    if os.path.isdir(path):
        return load_pool_from_directory(path)

    if not os.path.isfile(path):
        raise PoolLoadError(f"{path}: not a file or directory")

    try:
        with open(path) as f:
            content = f.read()
    except OSError as e:
        raise PoolLoadError(f"cannot read {path}: {e}") from e

    stripped = content.lstrip()
    if stripped.startswith("["):
        return load_pool_from_json(content, source=path)
    else:
        return load_pool_from_text(content, source=path)


def format_pool_summary(loaded: LoadedPool) -> str:
    """Format a LoadedPool as a human-readable summary."""
    lines: list[str] = []
    lines.append(loaded.summary())
    lines.append("")
    for name in sorted(loaded.pool.keys()):
        versions = loaded.pool[name]
        version_strs = sorted(str(m.version) for m in versions)
        lines.append(f"  {name}: {', '.join(version_strs)}")
    return "\n".join(lines)
