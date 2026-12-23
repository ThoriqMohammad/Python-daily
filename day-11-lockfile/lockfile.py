"""Day 11: lockfile support.

Write a resolved assignment to a `lock.json` file, and read
it back to install without re-resolving. This gives
reproducible installs: the same lockfile produces the same
version assignment, regardless of what's in the pool
(which might have changed).

Real package managers use lockfiles:

  - npm: package-lock.json
  - yarn: yarn.lock
  - pip-tools: requirements.txt (with pinned versions)
  - poetry: poetry.lock
  - cargo: Cargo.lock
  - go: go.sum (partial)

The lockfile format is a JSON object with:

  {
    "version": 1,                      # lockfile format version
    "root": "app",                     # entry point
    "packages": {
      "app": {
        "version": "1.0.0",
        "dependencies": ["lib >= 1.0"]
      },
      "lib": {
        "version": "1.5.0",
        "dependencies": []
      }
    },
    "install_order": ["lib", "app"]    # computed order for convenience
  }

Copy-per-day convention: this file is self-contained. It
includes copies of Day 1-10 code (the resolver stack) plus
the new lockfile read/write functions.
"""

from __future__ import annotations

import json
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator


# --- Day 1-10 code (copied; do not modify) ------------------------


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


# --- Day 11 additions: lockfiles ----------------------------------


class LockfileError(Exception):
    """Raised when a lockfile cannot be read or is malformed."""


LOCKFILE_FORMAT_VERSION = 1


def write_lockfile(
    resolution: Resolution,
    root: str,
    path: str,
) -> None:
    """Write a resolution to a lockfile (JSON format).

    Format:

        {
          "version": 1,
          "root": "app",
          "packages": {
            "app": {
              "version": "1.0",
              "dependencies": ["lib >= 1.0"]
            },
            "lib": {
              "version": "1.5",
              "dependencies": []
            }
          },
          "install_order": ["lib", "app"]
        }

    The dependencies are serialized as strings in the
    "name [constraint]" format (the same format as metadata
    files). This makes the lockfile human-readable and
    round-trippable: `read_lockfile` parses them back to
    `Dependency` objects.

    Args:
        resolution: the Resolution to serialize.
        root: the root package name (for the "root" field).
        path: file path to write to.

    Raises:
        OSError: if the file cannot be written.
    """
    packages: dict[str, dict] = {}
    for name, meta in resolution.assignment.items():
        deps_strs = [str(d) for d in meta.dependencies]
        packages[name] = {
            "version": str(meta.version),
            "dependencies": deps_strs,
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
    """Read a lockfile and return a Resolution.

    Raises:
        LockfileError: if the file is missing, malformed, or
            has an incompatible format version.
        OSError: if the file cannot be read.
    """
    try:
        with open(path) as f:
            lock = json.load(f)
    except json.JSONDecodeError as e:
        raise LockfileError(f"invalid JSON in lockfile: {e}") from e

    if "version" not in lock:
        raise LockfileError("lockfile missing 'version' field")
    if lock["version"] != LOCKFILE_FORMAT_VERSION:
        raise LockfileError(
            f"unsupported lockfile version {lock['version']}, "
            f"expected {LOCKFILE_FORMAT_VERSION}"
        )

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
            raise LockfileError(
                f"invalid version for {name!r}: {e}"
            ) from e

        deps: list[Dependency] = []
        for dep_str in info.get("dependencies", []):
            try:
                deps.append(_parse_dependency(dep_str))
            except MetadataError as e:
                raise LockfileError(
                    f"invalid dependency in {name!r}: {e}"
                ) from e

        assignment[name] = PackageMetadata(
            name=name,
            version=version,
            dependencies=tuple(deps),
        )

    install_order = list(lock["install_order"])

    return Resolution(assignment=assignment, install_order=install_order)


def install_from_lockfile(path: str) -> list[str]:
    """Simulate an install from a lockfile.

    Reads the lockfile, prints a summary of what would be
    installed (version + order), and returns the install order.

    In a real package manager, this would download and install
    each package. For the demo, it just prints.
    """
    resolution = read_lockfile(path)
    print(f"Installing from {path}:")
    for i, name in enumerate(resolution.install_order, 1):
        meta = resolution.assignment[name]
        print(f"  {i}. {name} {meta.version}")
    return resolution.install_order
