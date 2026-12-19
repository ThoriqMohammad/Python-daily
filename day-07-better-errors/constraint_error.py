"""Day 7: better resolver error messages.

Day 6's resolver raises ResolutionError with a generic
message when backtracking fails. Day 7 adds conflict
reporting: when a package can't be resolved, say *which*
constraints on it conflicted, *which* requirers imposed
them, and *which* versions were tried.

This is a UX improvement on top of Day 6's resolver. The
underlying algorithm is the same (backtracking search);
the improvement is in the exception message.

The key data structure: a Conflict captures, for a single
package, the list of (requirer, constraint) pairs that
collectively ruled out all available versions. When the
resolver detects that a package has no satisfying version,
it computes the conflict and raises a ResolutionError
containing it.

Copy-per-day convention: this file is self-contained.
It includes copies of Day 1-6 (DependencyGraph, Version,
Constraint, PackageMetadata, resolve) plus the new
Conflict / ConflictError types.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable


# --- Day 1-6 code (copied; do not modify) -------------------------


@dataclass
class DependencyGraph:
    """A directed graph of package dependencies."""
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
        super().__init__("cycle detected: " + " -> ".join(cycle))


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


# --- Day 6 code: Resolution, resolve ------------------------------


@dataclass(frozen=True)
class Resolution:
    assignment: dict[str, PackageMetadata]
    install_order: list[str]


class ResolutionError(Exception):
    """Raised when no version assignment satisfies all constraints."""
    pass


# --- Day 7 additions ----------------------------------------------


@dataclass(frozen=True)
class ConstraintSource:
    """One constraint's origin: which package imposed it, with
    what constraint. Used in Conflict to explain conflicts."""
    requirer: str
    constraint: Constraint

    def __str__(self) -> str:
        if self.constraint.comparators:
            return f"{self.requirer} requires {self.constraint}"
        return f"{self.requirer} (no constraint)"


@dataclass(frozen=True)
class Conflict:
    """A conflict: a package whose constraints can't be satisfied.

    Attributes:
        package: the name of the package that couldn't be resolved.
        constraints: tuple of ConstraintSource — the constraints
            that were imposed on the package.
        available_versions: tuple of Version — the versions
            that were available in the pool.
    """
    package: str
    constraints: tuple[ConstraintSource, ...]
    available_versions: tuple[Version, ...]

    def explain(self) -> str:
        """Return a human-readable explanation of the conflict."""
        lines = []
        lines.append(f"cannot satisfy constraints on {self.package!r}")
        if not self.constraints:
            lines.append("  (no constraints imposed)")
        else:
            for cs in self.constraints:
                lines.append(f"  {cs}")
        lines.append(f"  available versions: "
                     f"{', '.join(str(v) for v in self.available_versions)}")
        # Which versions satisfy each constraint?
        for cs in self.constraints:
            ok = [v for v in self.available_versions
                  if cs.constraint.satisfied_by(v)]
            if not ok:
                lines.append(
                    f"  -> NO version satisfies '{cs.requirer} requires "
                    f"{cs.constraint}'"
                )
        # Which versions satisfy ALL?
        all_ok = [
            v for v in self.available_versions
            if all(cs.constraint.satisfied_by(v) for cs in self.constraints)
        ]
        if not all_ok:
            lines.append("  -> NO version satisfies all constraints together")
        return "\n".join(lines)


class ConflictError(ResolutionError):
    """Resolution error with a Conflict attached.

    Attributes:
        conflict: the Conflict object describing what failed.
    """

    def __init__(self, conflict: Conflict):
        self.conflict = conflict
        super().__init__(conflict.explain())


def resolve(
    root: str,
    pool: dict[str, list[PackageMetadata]],
) -> Resolution:
    """Resolve dependencies starting from ``root``.

    Same algorithm as Day 6, but tracks constraint origins so
    that failures can be reported with more detail.

    Args:
        root: name of the package to resolve.
        pool: mapping from name to list of PackageMetadata.

    Returns:
        A Resolution.

    Raises:
        ConflictError: if no assignment satisfies all constraints,
            with a Conflict attached explaining why.
        ResolutionError: if a required package is missing from
            the pool (no version info available at all).
    """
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
                # Backtrack
                del assignment[name]
                for dep_name, idx in reversed(added):
                    constraints[dep_name].pop(idx)
                    if not constraints[dep_name]:
                        del constraints[dep_name]
                continue
        # No version of `name` worked. Build a Conflict.
        all_constraints = tuple(constraints.get(name, []))
        all_versions = tuple(m.version for m in pool.get(name, []))
        raise ConflictError(Conflict(
            package=name,
            constraints=all_constraints,
            available_versions=all_versions,
        ))

    _resolve(root, [])

    # Build install order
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
