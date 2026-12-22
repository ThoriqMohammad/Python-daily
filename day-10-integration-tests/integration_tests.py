"""Day 10: end-to-end integration tests.

The resolver is now feature-complete across Days 1-9:

  Day 1: DependencyGraph — nodes and edges
  Day 2: topological_sort — install order
  Day 3: Version — parse and compare
  Day 4: Constraint — version bounds
  Day 5: PackageMetadata — parse metadata
  Day 6: resolver — backtracking search
  Day 7: better_errors — Conflict with requirer info
  Day 8: cycle_detection — pre-pass for cycles
  Day 9: version_preference — highest-first / lowest-first

Day 10 is not a new feature. It's a comprehensive
integration test suite that exercises *combinations* of
these features on realistic scenarios:

  - A multi-package pool with diamond dependencies
  - Backtracking across version choices
  - Conflict detection with detailed messages
  - Cycle detection
  - Version preference (highest vs. lowest)
  - Error messages that mention requirers
  - The full pipeline: parse → check cycles → resolve
    → sort → install order

The scenarios are realistic (e.g., a hypothetical "web
framework" with 5-6 packages, multiple versions, and
transitive dependencies) rather than minimal unit tests.
The goal: catch bugs that only appear when features
compose.

Copy-per-day convention: this file is self-contained.
It includes copies of Day 1-9 code (which is the same
copied-forward code from Day 9) plus the new integration
scenarios.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator


# --- Day 1-9 code (copied; do not modify) -------------------------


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
    required: list[str] = [root]

    def _satisfies_all(name: str, meta: PackageMetadata) -> bool:
        return all(
            cs.constraint.satisfied_by(meta.version)
            for cs in constraints.get(name, [])
        )

    def _conflict(name: str) -> ConflictError:
        return ConflictError(Conflict(
            package=name,
            constraints=tuple(constraints.get(name, [])),
            available_versions=tuple(m.version for m in pool.get(name, [])),
        ))

    def _search() -> None:
        pending = next((n for n in required if n not in assignment), None)
        if pending is None:
            return
        if pending not in pool:
            raise ResolutionError(f"no versions available for {pending!r}")
        candidates = [m for m in pool[pending] if _satisfies_all(pending, m)]
        if not candidates:
            raise _conflict(pending)
        last_error: ConflictError | None = None
        for meta in candidates:
            assignment[pending] = meta
            added: list[str] = []
            added_required: list[str] = []
            for dep in meta.dependencies:
                constraints.setdefault(dep.name, []).append(
                    ConstraintSource(requirer=pending, constraint=dep.constraint)
                )
                added.append(dep.name)
                if dep.name not in required:
                    required.append(dep.name)
                    added_required.append(dep.name)
            try:
                for name, chosen in assignment.items():
                    if not _satisfies_all(name, chosen):
                        raise _conflict(name)
                _search()
                return
            except ConflictError as e:
                last_error = e
                del assignment[pending]
                for dep_name in reversed(added):
                    constraints[dep_name].pop()
                    if not constraints[dep_name]:
                        del constraints[dep_name]
                for dep_name in added_required:
                    required.remove(dep_name)
        raise last_error if last_error is not None else _conflict(pending)

    _search()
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


# --- Day 10 additions: integration scenarios ----------------------


@dataclass(frozen=True)
class ScenarioResult:
    """Result of running an integration scenario.

    Attributes:
        name: scenario name.
        passed: True if the scenario asserted correctly.
        detail: human-readable detail (for logging).
    """
    name: str
    passed: bool
    detail: str


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


def run_scenarios() -> list[ScenarioResult]:
    """Run all integration scenarios. Returns list of results."""
    results: list[ScenarioResult] = []

    # --- Scenario 1: simple diamond ---
    # app depends on web and db; both depend on util
    try:
        pool = {
            "app": [_meta("app", "1.0", "web, db")],
            "web": [_meta("web", "1.0", "util >= 1.0")],
            "db": [_meta("db", "1.0", "util >= 1.0")],
            "util": [_meta("util", "1.0"), _meta("util", "2.0")],
        }
        check_no_cycles(pool)
        result = resolve_with_preference("app", pool, highest_first())
        expected_util = Version.parse("2.0")
        ok = (result.assignment["util"].version == expected_util
              and result.install_order.index("util") < result.install_order.index("web")
              and result.install_order.index("util") < result.install_order.index("db"))
        results.append(ScenarioResult(
            name="simple_diamond",
            passed=ok,
            detail=f"util version: {result.assignment['util'].version}",
        ))
    except Exception as e:
        results.append(ScenarioResult(
            name="simple_diamond", passed=False, detail=str(e)))

    # --- Scenario 2: backtracking on version conflict ---
    # app requires x >= 2.0 AND y; y requires x < 3.0.
    # x available: 1.0, 2.0, 3.0. With highest_first, tries
    # 3.0 first (fails < 3.0), backtracks to 2.0 (works).
    try:
        pool = {
            "app": [_meta("app", "1.0", "x >= 2.0, y")],
            "y": [_meta("y", "1.0", "x < 3.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0"), _meta("x", "3.0")],
        }
        result = resolve_with_preference("app", pool, highest_first())
        ok = result.assignment["x"].version == Version.parse("2.0")
        results.append(ScenarioResult(
            name="backtrack_on_conflict",
            passed=ok,
            detail=f"chose x={result.assignment['x'].version}",
        ))
    except Exception as e:
        results.append(ScenarioResult(
            name="backtrack_on_conflict", passed=False, detail=str(e)))

    # --- Scenario 3: unsatisfiable conflict with good error ---
    try:
        pool = {
            "app": [_meta("app", "1.0", "x >= 5.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        try:
            resolve_with_preference("app", pool, highest_first())
            results.append(ScenarioResult(
                name="unsatisfiable_conflict",
                passed=False,
                detail="expected ConflictError, got success",
            ))
        except ConflictError as e:
            # Check the error message mentions the conflict
            msg = str(e)
            ok = ("x" in msg and "app" in msg and ">= 5" in msg)
            results.append(ScenarioResult(
                name="unsatisfiable_conflict",
                passed=ok,
                detail=f"error message: {msg[:80]}...",
            ))
    except Exception as e:
        results.append(ScenarioResult(
            name="unsatisfiable_conflict", passed=False, detail=str(e)))

    # --- Scenario 4: cycle detection ---
    try:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "c")],
            "c": [_meta("c", "1.0", "a")],
        }
        try:
            check_no_cycles(pool)
            results.append(ScenarioResult(
                name="cycle_detection",
                passed=False,
                detail="expected CycleError, got success",
            ))
        except CycleError as e:
            ok = e.cycle is not None and len(e.cycle) >= 3
            results.append(ScenarioResult(
                name="cycle_detection",
                passed=ok,
                detail=f"cycle: {e.cycle}",
            ))
    except Exception as e:
        results.append(ScenarioResult(
            name="cycle_detection", passed=False, detail=str(e)))

    # --- Scenario 5: preference difference ---
    # Same pool, two preferences -> different results.
    try:
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
                _meta("foo", "3.0"),
            ],
        }
        r_high = resolve_with_preference("foo", pool, highest_first())
        r_low = resolve_with_preference("foo", pool, lowest_first())
        ok = (r_high.assignment["foo"].version == Version.parse("3.0")
              and r_low.assignment["foo"].version == Version.parse("1.0"))
        results.append(ScenarioResult(
            name="preference_difference",
            passed=ok,
            detail=f"highest={r_high.assignment['foo'].version}, "
                   f"lowest={r_low.assignment['foo'].version}",
        ))
    except Exception as e:
        results.append(ScenarioResult(
            name="preference_difference", passed=False, detail=str(e)))

    # --- Scenario 6: full realistic pool ---
    # A hypothetical web framework stack with 6 packages,
    # multiple versions, and transitive constraints.
    try:
        pool = {
            "webapp": [
                _meta("webapp", "1.0", "framework >= 2.0, orm >= 1.0"),
            ],
            "framework": [
                _meta("framework", "1.0", "http, template"),
                _meta("framework", "2.0", "http >= 2.0, template, router >= 1.0"),
                _meta("framework", "2.1", "http >= 2.0, template, router >= 1.0"),
            ],
            "http": [
                _meta("http", "1.0"),
                _meta("http", "2.0"),
            ],
            "template": [
                _meta("template", "1.0"),
                _meta("template", "2.0"),
            ],
            "router": [
                _meta("router", "1.0", "http >= 2.0"),
            ],
            "orm": [
                _meta("orm", "1.0", "util >= 1.0"),
            ],
            "util": [
                _meta("util", "1.0"),
                _meta("util", "2.0"),
            ],
        }
        check_no_cycles(pool)
        result = resolve_with_preference("webapp", pool, highest_first())

        # Verify:
        # - webapp 1.0 was chosen (only version)
        # - framework 2.1 was chosen (highest >= 2.0)
        # - http 2.0 was chosen (required by framework 2.x)
        # - router 1.0 was chosen (required by framework 2.x)
        # - template: highest (2.0)
        # - orm 1.0 was chosen
        # - util 2.0 was chosen (highest >= 1.0)
        ok = (
            result.assignment["webapp"].version == Version.parse("1.0")
            and result.assignment["framework"].version == Version.parse("2.1")
            and result.assignment["http"].version == Version.parse("2.0")
            and result.assignment["router"].version == Version.parse("1.0")
            and result.assignment["orm"].version == Version.parse("1.0")
            and result.assignment["util"].version == Version.parse("2.0")
        )
        # Verify install order: every package's deps come before it
        order = result.install_order
        deps_ok = (
            order.index("http") < order.index("framework")
            and order.index("template") < order.index("framework")
            and order.index("router") < order.index("framework")
            and order.index("util") < order.index("orm")
            and order.index("orm") < order.index("webapp")
            and order.index("framework") < order.index("webapp")
        )
        results.append(ScenarioResult(
            name="realistic_web_stack",
            passed=ok and deps_ok,
            detail=f"resolved {len(result.assignment)} packages, "
                   f"framework={result.assignment['framework'].version}",
        ))
    except Exception as e:
        results.append(ScenarioResult(
            name="realistic_web_stack", passed=False, detail=str(e)))

    return results
