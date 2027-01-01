"""Day 20: API hardening.

Day 18 wrapped the resolver in a minimal HTTP API using
Python's stdlib `http.server` module. Day 19 added a
client for it. Day 20 hardens the server: no new
endpoints, no resolver changes, just a stricter HTTP
boundary.

What hardening means here:

    - Every request gets a JSON response. A server bug
    returns 500 {"error": "internal server error"}
    instead of dropping the connection.
    - Invalid input is rejected, never guessed at. An
    unknown "prefer" value used to fall through to
    lowest-first silently; now it is a 400.
    - Request bodies are size-capped (MAX_BODY_BYTES)
    before being read.
    - Status codes distinguish whose fault it is, which
    is what a client needs in order to decide whether
    retrying makes sense (Day 21).

Endpoints:

  GET  /health
      Returns {"status": "ok"}.

  POST /resolve
      Body: {"root": "app", "pool": [...], "prefer": "highest"}
      Returns: {"install_order": [...], "assignment": {...}}

  POST /diff
      Body: {"old": {...}, "new": {...}}  (two lockfiles)
      Returns: {"added": [...], "removed": [...], "changed": [...]}

  POST /simulate
      Body: {"lockfile": {...}, "pool": [...]}
      Returns: {"install_order": [...],
                "missing_packages": [...],
                "missing_versions": [...],
                "dangling_deps": [...],
                "is_clean": true}

  GET  /load-pool?path=...
      Loads a pool from a file path (text, JSON, or directory)
      Returns: {"package_count": N, "version_count": M,
                "packages": {...}}

  For /resolve and /simulate, send exactly one of
  "pool" (inline list) or "pool_path" (server-side path).
  Sending both is a 400.

Error contract:

  400  bad input: invalid JSON, wrong types, missing
       fields, unknown "prefer", unresolvable request
  404  unknown endpoint
  405  known server, wrong method (PUT, DELETE, ...)
  413  request body larger than MAX_BODY_BYTES
  415  Content-Type is not application/json
  500  server bug; details go to stderr, not the client

  Every error body has the same shape: {"error": "..."}.

Run:

    python resolver_api.py [port]     # default 8080

Then:

    curl http://localhost:8080/health
    curl -X POST http://localhost:8080/resolve \
         -H "Content-Type: application/json" \
         -d '{"root": "app", "pool": [...]}'
    curl -X POST http://localhost:8080/resolve \
         -H "Content-Type: application/json" \
         -d '{"root": "app", "pool": [], "prefer": "higest"}'
    # -> 400 {"error": "'prefer' must be 'highest' or
    #     'lowest', got 'higest'"}

Known limitations, deliberately not fixed today:

    - /load-pool?path=... and "pool_path" read arbitrary
    paths on the server's filesystem. Restricting that
    needs a design decision about which directory is
    allowed, so it gets its own day.
    - The server is single-threaded (HTTPServer, not
    ThreadingHTTPServer). One slow request blocks
    everyone else. Fine for a demo.
    - No authentication, no TLS. Localhost only.

Copy-per-day convention: this file is self-contained.
It includes copies of the Day 1-17 resolver stack plus
the Day 18 HTTP server, hardened. The Day 19 client is
not included; it talks to this server over HTTP and
needs no resolver code of its own.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable, Iterable, Iterator
from urllib.parse import urlparse, parse_qs


# --- Day 1-17 code (copied; do not modify) ------------------------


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


class PoolLoadError(Exception):
    pass


@dataclass(frozen=True)
class LoadedPool:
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
        pool=pool, source=source,
        package_count=len(pool), version_count=version_count,
    )


def load_pool_from_text(text: str, source: str = "<string>") -> LoadedPool:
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
            raise PoolLoadError(f"block {i + 1} in {source}: {e}") from e
        metas.append(meta)
    return _group_metadata(metas, source)


def load_pool_from_json(text: str, source: str = "<json>") -> LoadedPool:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise PoolLoadError(f"invalid JSON in {source}: {e}") from e
    if not isinstance(data, list):
        raise PoolLoadError(f"{source}: expected JSON list, got {type(data).__name__}")
    metas: list[PackageMetadata] = []
    for i, obj in enumerate(data):
        if not isinstance(obj, dict):
            raise PoolLoadError(f"{source}: item {i}: expected dict")
        if "name" not in obj:
            raise PoolLoadError(f"{source}: item {i}: missing 'name'")
        if "version" not in obj:
            raise PoolLoadError(f"{source}: item {i}: missing 'version'")
        name = obj["name"]
        if not isinstance(name, str) or not name.strip():
            raise PoolLoadError(f"{source}: item {i}: invalid name {name!r}")
        version_str = obj["version"]
        if not isinstance(version_str, str):
            raise PoolLoadError(f"{source}: item {i}: version must be string")
        try:
            version = Version.parse(version_str)
        except ValueError as e:
            raise PoolLoadError(f"{source}: item {i}: invalid version: {e}") from e
        deps_strs = obj.get("depends", [])
        if not isinstance(deps_strs, list):
            raise PoolLoadError(f"{source}: item {i}: 'depends' must be list")
        deps: list[Dependency] = []
        for dep_str in deps_strs:
            if not isinstance(dep_str, str):
                raise PoolLoadError(f"{source}: item {i}: dependency must be string")
            try:
                deps.append(_parse_dependency(dep_str))
            except MetadataError as e:
                raise PoolLoadError(f"{source}: item {i}: invalid dependency: {e}") from e
        metas.append(PackageMetadata(name=name, version=version, dependencies=tuple(deps)))
    return _group_metadata(metas, source)


def load_pool_from_directory(path: str) -> LoadedPool:
    if not os.path.isdir(path):
        raise PoolLoadError(f"{path}: not a directory")
    metas: list[PackageMetadata] = []
    for filename in sorted(os.listdir(path)):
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
    if os.path.isdir(path):
        return load_pool_from_directory(path)
    if not os.path.isfile(path):
        raise PoolLoadError(f"{path}: not a file or directory")
    try:
        with open(path) as f:
            content = f.read()
    except OSError as e:
        raise PoolLoadError(f"cannot read {path}: {e}") from e
    if content.lstrip().startswith("["):
        return load_pool_from_json(content, source=path)
    else:
        return load_pool_from_text(content, source=path)


def format_pool_summary(loaded: LoadedPool) -> str:
    lines: list[str] = []
    lines.append(loaded.summary())
    lines.append("")
    for name in sorted(loaded.pool.keys()):
        versions = loaded.pool[name]
        version_strs = sorted(str(m.version) for m in versions)
        lines.append(f"  {name}: {', '.join(version_strs)}")
    return "\n".join(lines)


# --- Day 18 additions: HTTP API --------------------------------


def _resolution_to_json(resolution: Resolution) -> dict:
    """Convert a Resolution to a JSON-serializable dict."""
    assignment = {}
    for name, meta in resolution.assignment.items():
        assignment[name] = {
            "version": str(meta.version),
            "dependencies": [str(d) for d in meta.dependencies],
        }
    return {
        "install_order": list(resolution.install_order),
        "assignment": assignment,
    }


def _diff_to_json(diff: LockfileDiff) -> dict:
    """Convert a LockfileDiff to a JSON-serializable dict."""
    changed = []
    for c in diff.changed:
        changed.append({
            "name": c.name,
            "kind": c.kind,
            "old_version": str(c.old_version) if c.old_version else None,
            "new_version": str(c.new_version) if c.new_version else None,
        })
    return {
        "added": list(diff.added),
        "removed": list(diff.removed),
        "changed": changed,
    }


def _sim_to_json(sim: SimulatedInstall) -> dict:
    """Convert a SimulatedInstall to a JSON-serializable dict."""
    return {
        "install_order": [
            {"name": name, "version": str(version)}
            for name, version in sim.install_order
        ],
        "missing_packages": list(sim.missing_packages),
        "missing_versions": [
            {"name": name, "version": str(version)}
            for name, version in sim.missing_versions
        ],
        "dangling_deps": [
            {"package": pkg, "dep": dep_name}
            for pkg, dep_name in sim.dangling_deps
        ],
        "is_clean": sim.is_clean(),
    }


def _parse_pool_from_request(body: dict) -> dict[str, list[PackageMetadata]]:
    """Parse a pool from a JSON request body.

    The body may contain:
      - "pool": a list of package dicts (name, version, depends)
        — same format as JSON pool files (Day 16).
      - "pool_path": a path to a pool file/directory — loaded
        via load_pool (Day 16).

    Returns a pool dict. Raises ValueError on invalid input.
    """
    if "pool" in body:
        pool_list = body["pool"]
        if not isinstance(pool_list, list):
            raise ValueError("'pool' must be a list")
        # Reuse the JSON loader by serializing and re-parsing
        text = json.dumps(pool_list)
        loaded = load_pool_from_json(text, source="<request>")
        return loaded.pool
    if "pool_path" in body:
        loaded = load_pool(body["pool_path"])
        return loaded.pool
    raise ValueError("request must include 'pool' or 'pool_path'")


class ResolverHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the resolver API."""

    def log_message(self, format, *args):
        """Override to silence per-request logging (or enable
        with a flag). Default logs to stderr on every request."""
        sys.stderr.write(f"[api] {self.address_string()} - {format % args}\n")

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            self._send_json(200, {"status": "ok"})
            return

        if path == "/load-pool":
            qs = parse_qs(parsed.query)
            if "path" not in qs:
                self._send_error_json(400, "missing 'path' query parameter")
                return
            try:
                loaded = load_pool(qs["path"][0])
            except PoolLoadError as e:
                self._send_error_json(400, str(e))
                return
            self._send_json(200, {
                "package_count": loaded.package_count,
                "version_count": loaded.version_count,
                "packages": {
                    name: [str(m.version) for m in versions]
                    for name, versions in loaded.pool.items()
                },
            })
            return

        self._send_error_json(404, f"unknown endpoint: {path}")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # Read request body
        length = int(self.headers.get("Content-Length", "0"))
        if length == 0:
            self._send_error_json(400, "empty request body")
            return
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except json.JSONDecodeError as e:
            self._send_error_json(400, f"invalid JSON: {e}")
            return

        if path == "/resolve":
            try:
                root = body.get("root")
                if not root:
                    raise ValueError("missing 'root'")
                pool = _parse_pool_from_request(body)
                prefer = body.get("prefer", "highest")
                pref = highest_first() if prefer == "highest" else lowest_first()
                resolution = resolve_with_preference(root, pool, pref)
            except (ValueError, PoolLoadError, ResolutionError, CycleError) as e:
                self._send_error_json(400, str(e))
                return
            self._send_json(200, _resolution_to_json(resolution))
            return

        if path == "/diff":
            try:
                old_data = body.get("old")
                new_data = body.get("new")
                if old_data is None or new_data is None:
                    raise ValueError("missing 'old' or 'new'")
                # Parse each as a lockfile (they're JSON dicts)
                old_res = _lockfile_from_dict(old_data)
                new_res = _lockfile_from_dict(new_data)
                diff = compute_diff(old_res, new_res)
            except (ValueError, LockfileError) as e:
                self._send_error_json(400, str(e))
                return
            self._send_json(200, _diff_to_json(diff))
            return

        if path == "/simulate":
            try:
                lockfile_data = body.get("lockfile")
                if lockfile_data is None:
                    raise ValueError("missing 'lockfile'")
                lockfile = _lockfile_from_dict(lockfile_data)
                pool = _parse_pool_from_request(body)
                sim = simulate_install(lockfile, pool)
            except (ValueError, PoolLoadError, LockfileError) as e:
                self._send_error_json(400, str(e))
                return
            self._send_json(200, _sim_to_json(sim))
            return

        self._send_error_json(404, f"unknown endpoint: {path}")

# --- Day 20 additions: API hardening ---------------------------
#
# Day 18 wrapped the resolver in HTTP. Day 20 hardens that
# layer. The resolver logic above is unchanged; only the
# HTTP boundary gets stricter:
#
#   - Every request gets a JSON response, even on a server
#     bug (500, not a dropped connection).
#   - Invalid input is rejected with 400, never guessed at.
#     In particular, an unknown "prefer" value used to fall
#     through to lowest_first() silently.
#   - Status codes mean something: 400 bad input, 404 unknown
#     endpoint, 405 wrong method, 413 body too large,
#     415 wrong Content-Type, 500 server bug.
#   - Request bodies are size-capped before being read.
#
# This error contract is what Day 21 (resilient client)
# builds on: a client can only decide whether to retry if
# the server distinguishes "your fault" (4xx) from
# "my fault" (5xx).
#
# Known limitation, deliberately not fixed here:
# /load-pool?path=... and "pool_path" read arbitrary paths
# on the server's filesystem. Restricting that needs a
# design decision (which directory is allowed?) and gets
# its own day.

MAX_BODY_BYTES = 1_000_000

class HttpError(Exception):
    """An error that maps directly onto an HTTP response."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message

def _resolution_to_json(resolution: Resolution) -> dict:
    assignment = {}
    for name, meta in resolution.assignment.items():
        assignment[name] = {
            "version": str(meta.version),
            "dependencies": [str(d) for d in meta.dependencies],
        }
    return {
        "install_order": list(resolution.install_order),
        "assignment": assignment,
    }

def _diff_to_json(diff: LockfileDiff) -> dict:
    changed = []
    for c in diff.changed:
        changed.append({
            "name": c.name,
            "kind": c.kind,
            "old_version": str(c.old_version) if c.old_version else None,
            "new_version": str(c.new_version) if c.new_version else None,
        })
    return {
        "added": list(diff.added),
        "removed": list(diff.removed),
        "changed": changed,
    }

def _sim_to_json(sim: SimulatedInstall) -> dict:
    return {
        "install_order": [
            {"name": name, "version": str(version)}
            for name, version in sim.install_order
        ],
        "missing_packages": list(sim.missing_packages),
        "missing_versions": [
            {"name": name, "version": str(version)}
            for name, version in sim.missing_versions
        ],
        "dangling_deps": [
            {"package": pkg, "dep": dep_name}
            for pkg, dep_name in sim.dangling_deps
        ],
        "is_clean": sim.is_clean(),
    }

def _parse_pool_from_request(body: dict) -> dict[str, list[PackageMetadata]]:
    """Parse a pool from a JSON request body.

    Exactly one of "pool" (inline list) or "pool_path"
    (server-side path) must be present. Day 18 silently
    preferred "pool" when both were sent; Day 20 rejects
    the ambiguity, matching what the Day 19 client already
    enforces on its side.
    """
    has_pool = "pool" in body
    has_path = "pool_path" in body
    if has_pool and has_path:
        raise HttpError(400, "send only one of 'pool' and 'pool_path'")
    if has_pool:
        pool_list = body["pool"]
        if not isinstance(pool_list, list):
            raise HttpError(400, "'pool' must be a list")
        try:
            loaded = load_pool_from_json(
                json.dumps(pool_list), source="<request>")
        except PoolLoadError as e:
            raise HttpError(400, str(e)) from e
        return loaded.pool
    if has_path:
        pool_path = body["pool_path"]
        if not isinstance(pool_path, str) or not pool_path:
            raise HttpError(400, "'pool_path' must be a non-empty string")
        try:
            loaded = load_pool(pool_path)
        except PoolLoadError as e:
            raise HttpError(400, str(e)) from e
        return loaded.pool
    raise HttpError(400, "request must include 'pool' or 'pool_path'")

def _require_str(body: dict, field: str) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise HttpError(400, f"'{field}' must be a non-empty string")
    return value

def _parse_preference(body: dict) -> VersionPreference:
    prefer = body.get("prefer", "highest")
    if prefer == "highest":
        return highest_first()
    if prefer == "lowest":
        return lowest_first()
    raise HttpError(
        400, f"'prefer' must be 'highest' or 'lowest', got {prefer!r}")

class ResolverHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the resolver API."""

    def log_message(self, format, *args):
        sys.stderr.write(f"[api] {self.address_string()} - {format % args}\n")

    # -- response helpers --------------------------------------

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    # -- request helpers ---------------------------------------

    def _read_json_body(self) -> dict:
        content_type = self.headers.get("Content-Type", "")
        if content_type and "application/json" not in content_type:
            raise HttpError(
                415, f"Content-Type must be application/json, "
                     f"got {content_type!r}")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise HttpError(400, "missing Content-Length")
        try:
            length = int(raw_length)
        except ValueError:
            raise HttpError(
                400, f"invalid Content-Length: {raw_length!r}") from None
        if length < 0:
            raise HttpError(400, "negative Content-Length")
        if length > MAX_BODY_BYTES:
            raise HttpError(
                413, f"request body too large "
                     f"({length} bytes, max {MAX_BODY_BYTES})")
        if length == 0:
            raise HttpError(400, "empty request body")
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise HttpError(400, f"invalid JSON: {e}") from e
        if not isinstance(body, dict):
            raise HttpError(
                400, f"request body must be a JSON object, "
                     f"got {type(body).__name__}")
        return body

    # -- dispatch ----------------------------------------------
    # Every handler funnels through _dispatch so that no
    # exception can escape and drop the connection. Known
    # errors keep their status; anything else is a 500 with
    # a generic message (details go to stderr, not to the
    # client, so internals do not leak).

    def _dispatch(self, handler) -> None:
        try:
            handler()
        except HttpError as e:
            self._send_error_json(e.status, e.message)
        except (ValueError, PoolLoadError, ResolutionError,
                CycleError, LockfileError) as e:
            self._send_error_json(400, str(e))
        except BrokenPipeError:
            pass
        except Exception as e:  # last resort: still answer JSON
            sys.stderr.write(f"[api] unhandled error: {e!r}\n")
            try:
                self._send_error_json(500, "internal server error")
            except Exception:
                pass

    def do_GET(self) -> None:
        self._dispatch(self._handle_get)

    def do_POST(self) -> None:
        self._dispatch(self._handle_post)

    def _method_not_allowed(self) -> None:
        self._send_error_json(
            405, f"method {self.command} not allowed")

    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_HEAD = _method_not_allowed
    do_OPTIONS = _method_not_allowed

    # -- endpoints ---------------------------------------------

    def _handle_get(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            self._send_json(200, {"status": "ok"})
            return

        if path == "/load-pool":
            qs = parse_qs(parsed.query)
            paths = qs.get("path")
            if not paths or not paths[0]:
                raise HttpError(400, "missing 'path' query parameter")
            try:
                loaded = load_pool(paths[0])
            except PoolLoadError as e:
                raise HttpError(400, str(e)) from e
            self._send_json(200, {
                "package_count": loaded.package_count,
                "version_count": loaded.version_count,
                "packages": {
                    name: [str(m.version) for m in versions]
                    for name, versions in loaded.pool.items()
                },
            })
            return

        raise HttpError(404, f"unknown endpoint: {path}")

    def _handle_post(self) -> None:
        path = urlparse(self.path).path
        if path not in ("/resolve", "/diff", "/simulate"):
            raise HttpError(404, f"unknown endpoint: {path}")

        body = self._read_json_body()

        if path == "/resolve":
            root = _require_str(body, "root")
            preference = _parse_preference(body)
            pool = _parse_pool_from_request(body)
            resolution = resolve_with_preference(root, pool, preference)
            self._send_json(200, _resolution_to_json(resolution))
            return

        if path == "/diff":
            if "old" not in body or "new" not in body:
                raise HttpError(400, "missing 'old' or 'new'")
            old_res = _lockfile_from_dict(body["old"])
            new_res = _lockfile_from_dict(body["new"])
            self._send_json(200, _diff_to_json(
                compute_diff(old_res, new_res)))
            return

        # path == "/simulate"
        if "lockfile" not in body:
            raise HttpError(400, "missing 'lockfile'")
        lockfile = _lockfile_from_dict(body["lockfile"])
        pool = _parse_pool_from_request(body)
        sim = simulate_install(lockfile, pool)
        self._send_json(200, _sim_to_json(sim))

def _lockfile_from_dict(data: dict) -> Resolution:
    """Parse a lockfile dict (as in the /diff and /simulate
    request bodies) into a Resolution."""
    if not isinstance(data, dict):
      raise LockfileError("lockfile must be a dict")
    if "version" not in data:
      raise LockfileError("lockfile missing 'version'")
    if data["version"] != LOCKFILE_FORMAT_VERSION:
      raise LockfileError(f"unsupported lockfile version {data['version']}")
    if "packages" not in data:
      raise LockfileError("lockfile missing 'packages'")
    if "install_order" not in data:
      raise LockfileError("lockfile missing 'install_order'")
    if not isinstance(data["packages"], dict):
      raise LockfileError("'packages' must be a dict")
    if not isinstance(data["install_order"], list):
      raise LockfileError("'install_order' must be a list")
    assignment: dict[str, PackageMetadata] = {}
    for name, info in data["packages"].items():
        if "version" not in info:
            raise LockfileError(f"package {name!r} missing 'version'")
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
    return Resolution(assignment=assignment, install_order=list(data["install_order"]))


def run_server(port: int) -> None:
    """Run the HTTP server on the given port."""
    server = HTTPServer(("127.0.0.1", port), ResolverHandler)
    print(f"Resolver API listening on http://127.0.0.1:{port}")
    print("Endpoints: GET /health, GET /load-pool?path=...,")
    print("           POST /resolve, POST /diff, POST /simulate")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="resolver_api",
        description="HTTP API for the resolver.",
    )
    parser.add_argument("port", nargs="?", type=int, default=8080,
                        help="port to listen on (default: 8080)")
    args = parser.parse_args(argv)
    run_server(args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
