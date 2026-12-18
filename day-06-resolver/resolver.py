"""Day 6: dependency resolver.

Given a set of packages with version metadata (Day 5) and
constraints on dependencies (Day 4), find a version
assignment for every package in the graph such that all
constraints are satisfied.

This is the capstone of the five-layer roadmap:

  Day 1: DependencyGraph (who depends on whom)
  Day 2: topological sort (install order)
  Day 3: Version (compare versions)
  Day 4: Constraint (check version against bounds)
  Day 5: PackageMetadata (read package declarations)
  Day 6: resolver (pick versions satisfying all constraints)

The resolver algorithm:

  1. Collect the universe of packages to install (transitive
     closure from a root set, following dependencies).
  2. For each package, gather all constraints imposed by
     installed packages that depend on it.
  3. Backtracking search: pick an unassigned package,
     try each available version that satisfies its
     constraints, recurse. If a contradiction is found,
     backtrack and try the next version.
  4. Return the first complete assignment found.

This is a simplified version of what pip, cargo, and pub
do. The core algorithm is the same; the production
versions add optimizations (version preference ordering,
conflict-driven clause learning, SAT solver backends, etc.)
that this demo doesn't need.

Copy-per-day convention: this file is self-contained.
It includes copies of Day 1 (DependencyGraph), Day 2
(topological_sort), Day 3 (Version), Day 4 (Constraint),
and Day 5 (PackageMetadata, parse_metadata, to_graph).
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Iterator


# --- Day 1-5 code (copied; do not modify) -------------------------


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
    """Raised when a topological sort is requested on a cyclic graph."""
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
    """A parsed version."""
    release: tuple[int, ...]
    pre: tuple[str, int] | None = None

    @classmethod
    def parse(cls, text: str) -> "Version":
        text = text.strip()
        m = _VERSION_RE.match(text)
        if not m:
            raise ValueError(f"invalid version: {text!r}")
        release_str = m.group("release")
        parts = [int(p) for p in release_str.split(".")]
        while len(parts) > 1 and parts[-1] == 0:
            parts.pop()
        release = tuple(parts)
        prelabel = m.group("prelabel")
        if prelabel:
            label = prelabel.lower()
            number = int(m.group("prenum") or 0)
            pre = (label, number)
        else:
            pre = None
        return cls(release=release, pre=pre)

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
    """Raised when a constraint expression cannot be parsed."""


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
        raise ConstraintError(f"invalid version in comparator {text!r}: {e}") from e
    return _Comparator(op=op, version=version)


class MetadataError(Exception):
    """Raised when a metadata file cannot be parsed."""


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
            raise MetadataError(
                f"invalid constraint in dependency {text!r}: {e}"
            ) from e
    else:
        constraint = Constraint.parse("")
    return Dependency(name=name, constraint=constraint)


def to_graph(packages: Iterable[PackageMetadata]) -> DependencyGraph:
    g = DependencyGraph()
    for pkg in packages:
        g.add_package(pkg.name, [d.name for d in pkg.dependencies])
    return g


# --- Day 6 additions ----------------------------------------------


class ResolutionError(Exception):
    """Raised when no version assignment satisfies all constraints."""


@dataclass(frozen=True)
class Resolution:
    """The result of a successful resolution.

    Attributes:
        assignment: mapping from package name to the chosen
            PackageMetadata (which carries its version and
            dependencies).
        install_order: a topological order of package names
            (dependencies before dependents).
    """
    assignment: dict[str, PackageMetadata]
    install_order: list[str]


def resolve(
    root: str,
    pool: dict[str, list[PackageMetadata]],
) -> Resolution:
    """Resolve dependencies starting from ``root``.

    Args:
        root: name of the package to resolve.
        pool: mapping from package name to a list of available
            versions (each a PackageMetadata). Every package
            referenced (transitively) must appear in the pool.

    Returns:
        A Resolution with the chosen version for each package
        and a valid install order.

    Raises:
        ResolutionError: if no assignment satisfies all
            constraints, or if a required package is missing
            from the pool.
    """
    assignment: dict[str, PackageMetadata] = {}
    # Constraints imposed by assigned packages on their
    # dependencies. Key: package name. Value: list of
    # (requirer, Constraint) pairs. Root starts unconstrained.
    constraints: dict[str, list[tuple[str, Constraint]]] = {root: []}

    def _satisfies_all(name: str, meta: PackageMetadata) -> bool:
        """Does ``meta`` satisfy all constraints on ``name``?"""
        for _requirer, c in constraints.get(name, []):
            if not c.satisfied_by(meta.version):
                return False
        return True

    def _search() -> bool:
        # Pick any required but unassigned package. Searching
        # globally (not per-dependency) is what lets a late
        # constraint force backtracking over an earlier choice.
        name = next(
            (n for n in constraints if n not in assignment), None
        )
        if name is None:
            return True
        if name not in pool:
            return False
        for meta in pool[name]:
            if not _satisfies_all(name, meta):
                continue
            assignment[name] = meta
            added: list[str] = []
            ok = True
            for dep in meta.dependencies:
                constraints.setdefault(dep.name, []).append(
                    (name, dep.constraint)
                )
                added.append(dep.name)
                # A new constraint may contradict a package
                # that is already assigned.
                chosen = assignment.get(dep.name)
                if chosen is not None and not dep.constraint.satisfied_by(
                    chosen.version
                ):
                    ok = False
            if ok and _search():
                return True
            del assignment[name]
            for dep_name in reversed(added):
                constraints[dep_name].pop()
                if not constraints[dep_name] and dep_name != root:
                    del constraints[dep_name]
        return False

    if not _search():
        raise ResolutionError(f"no satisfying assignment for {root!r}")

    # Compute install order via topological sort
    graph = to_graph(assignment.values())
    order = _topological_order(graph)

    return Resolution(assignment=assignment, install_order=order)


def _topological_order(graph: DependencyGraph) -> list[str]:
    """Kahn's algorithm (from Day 2, copied inline)."""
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
        # Cycle detected — shouldn't happen if resolver succeeded
        raise CycleError([])
    return order
