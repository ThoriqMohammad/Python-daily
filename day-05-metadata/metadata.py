"""Day 5: package metadata parsing.

This module reads a simple package-metadata text format and
produces structured objects: a version, a set of dependency
declarations (with constraints), and the name.

The format:

    name: example
    version: 1.2.3
    depends: foo >= 1.0, bar < 2.0, baz

Each line is ``key: value``. Recognized keys:

    name       -- package name (string)
    version    -- version string (parsed by Day 3's Version)
    depends    -- comma-separated dependency declarations; each
                  is ``dep_name [constraint]`` where the
                  constraint is optional and has the syntax
                  from Day 4 (``>= 1.2, < 2.0``, ``== 1.5``, etc.)

Unknown keys are ignored (forward-compatible: a metadata file
may have extra fields like ``description`` or ``homepage``
that this parser doesn't need).

Copy-per-day convention: this file is self-contained. It
includes copies of Day 1 (DependencyGraph), Day 2 (topological
sort), Day 3 (Version), and Day 4 (Constraint) code so the
folder can be imported and tested on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Iterator


# --- Day 1-4 code (copied; do not modify) -------------------------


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
    """One comparison in a constraint."""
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
    """A version constraint: zero or more comparators, ANDed."""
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
        raise ConstraintError(
            f"invalid version in comparator {text!r}: {e}"
        ) from e
    return _Comparator(op=op, version=version)


# --- Day 5 additions ----------------------------------------------


class MetadataError(Exception):
    """Raised when a metadata file cannot be parsed."""


@dataclass(frozen=True)
class Dependency:
    """A single dependency declaration.

    Attributes:
        name: the dependency's package name.
        constraint: the version constraint (may be unconstrained).
    """
    name: str
    constraint: Constraint

    def __str__(self) -> str:
        if self.constraint.comparators:
            return f"{self.name} {self.constraint}"
        return self.name


@dataclass(frozen=True)
class PackageMetadata:
    """Parsed metadata for a single package.

    Attributes:
        name: package name.
        version: parsed Version.
        dependencies: tuple of Dependency (may be empty).
    """
    name: str
    version: Version
    dependencies: tuple[Dependency, ...] = ()


def parse_metadata(text: str) -> PackageMetadata:
    """Parse package metadata from ``key: value`` text.

    Recognized keys: name, version, depends. Unknown keys are
    ignored (forward-compatible with richer metadata formats).

    Args:
        text: the metadata text.

    Returns:
        A PackageMetadata object.

    Raises:
        MetadataError: if ``name`` or ``version`` is missing, or
            any field is malformed.
    """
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

    return PackageMetadata(
        name=fields["name"],
        version=version,
        dependencies=tuple(deps),
    )


def _parse_dependency(text: str) -> Dependency:
    """Parse one dependency declaration like 'foo >= 1.0' or 'bar'."""
    text = text.strip()
    if not text:
        raise MetadataError("empty dependency")

    # The name is the first whitespace-delimited token; the rest
    # is the constraint (may be empty).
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
    """Build a DependencyGraph from a collection of PackageMetadata.

    Each package becomes a node; each dependency becomes an edge.
    """
    g = DependencyGraph()
    for pkg in packages:
        g.add_package(pkg.name, [d.name for d in pkg.dependencies])
    return g
