"""Day 2: topological sort and cycle detection.

This module extends Day 1's dependency graph with two
operations on it:

  - ``topological_order(graph)``: return an install order
    (dependencies first). Raises ``CycleError`` if the graph
    has a cycle.
  - ``find_cycle(graph)``: return the nodes involved in a
    cycle as a list, or ``None`` if the graph is acyclic.

The algorithms are Kahn's algorithm (for the order) and a
DFS-with-stack (for the cycle). Both are standard
textbook algorithms; the module's job is to make them
composable with Day 1's ``DependencyGraph``.

Copy-per-day convention: this file includes a copy of
Day 1's ``depgraph`` code so that ``day-02-toposort/`` is
self-contained and can be imported and tested on its own.
Later days that build on Day 2 will copy this file the same
way.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Iterator


# --- Day 1 code (copied verbatim; do not modify here) -----------


@dataclass
class DependencyGraph:
    """A directed graph of package dependencies.

    Nodes are package names (strings). Edges go from a package
    to each of its dependencies: an edge ``a -> b`` means
    "a depends on b" (b must be installed before a).

    Attributes:
        _deps: mapping of package name to the set of packages
            it directly depends on. Every key is a node that
            appears on the left side of some declaration.
        _all_nodes: every package name mentioned, whether as
            a dependent or as a dependency.
    """

    _deps: dict[str, set[str]] = field(default_factory=dict)
    _all_nodes: set[str] = field(default_factory=set)

    def add_package(self, name: str, deps: Iterable[str] = ()) -> None:
        """Add (or update) a package and its direct dependencies.

        If the package already exists, the new dependencies are
        unioned into the existing set. This lets the graph be
        built incrementally from multiple declarations.

        Args:
            name: package name.
            deps: iterable of direct dependency names. May be empty.

        Raises:
            ValueError: if ``name`` is empty or whitespace-only.
        """
        if not name or not name.strip():
            raise ValueError("package name must be non-empty")
        self._all_nodes.add(name)
        self._deps.setdefault(name, set()).update(deps)
        self._all_nodes.update(deps)

    def direct_dependencies(self, name: str) -> set[str]:
        """Return a copy of the direct dependencies of ``name``.

        Returns an empty set if the package is unknown.
        """
        return set(self._deps.get(name, set()))

    def packages(self) -> set[str]:
        """Return every package name mentioned in the graph."""
        return set(self._all_nodes)

    def has_package(self, name: str) -> bool:
        """Return True if ``name`` was mentioned (as a package or dep)."""
        return name in self._all_nodes

    def __len__(self) -> int:
        """Number of packages (as dependents) declared in the graph."""
        return len(self._deps)

    def __contains__(self, name: str) -> bool:
        return name in self._all_nodes


def parse(text: str) -> DependencyGraph:
    """Parse a dependency declaration string into a graph.

    Format: one declaration per line, ``package: dep1, dep2``.
    Blank lines and lines starting with ``#`` are ignored.
    A package with no dependencies can be declared as
    ``package:`` with nothing after the colon.

    Args:
        text: the input text.

    Returns:
        A :class:`DependencyGraph` populated from the input.

    Raises:
        ValueError: if a non-blank, non-comment line is malformed
            (missing colon, or empty package name).
    """
    graph = DependencyGraph()
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if ":" not in line:
            raise ValueError(
                f"line {lineno}: expected 'package: dep1, dep2', got {raw_line!r}"
            )

        name_part, deps_part = line.split(":", 1)
        name = name_part.strip()
        if not name:
            raise ValueError(f"line {lineno}: empty package name")

        deps = [d.strip() for d in deps_part.split(",") if d.strip()]
        graph.add_package(name, deps)

    return graph


# --- Day 2 additions --------------------------------------------


class CycleError(Exception):
    """Raised when a topological sort is requested on a cyclic graph."""

    def __init__(self, cycle: list[str]):
        self.cycle = cycle
        super().__init__("cycle detected: " + " -> ".join(cycle))


def _dependents(graph: DependencyGraph) -> dict[str, set[str]]:
    """Build the reverse mapping: who depends on each package.

    For every edge ``a -> b`` (a depends on b), the reverse
    graph has ``b -> {a}`` (a is a dependent of b).

    ``graph._deps`` maps dependents to their dependencies, so
    we scan it to build the reverse. This is O(n + e) where
    n is the number of packages and e is the number of edges.

    Note: this function reaches into the ``_deps`` attribute
    directly. That's a deliberate choice for Day 2, to avoid
    modifying Day 1's public API. If a later day needs the
    reverse graph as a first-class method, it can be promoted
    to ``DependencyGraph.dependents()``.
    """
    reverse: dict[str, set[str]] = {}
    for pkg, deps in graph._deps.items():
        reverse.setdefault(pkg, set())
        for dep in deps:
            reverse.setdefault(dep, set()).add(pkg)
    return reverse


def topological_order(graph: DependencyGraph) -> list[str]:
    """Return a valid install order: dependencies before dependents.

    Uses Kahn's algorithm: repeatedly pop a node with no
    remaining dependencies, add it to the output, and remove
    it from every other node's dependency set. If the graph
    has a cycle, this process gets stuck; we detect that and
    raise :class:`CycleError`.

    The order is deterministic in the sense that for a given
    graph, the same sequence is returned on every call (nodes
    are processed in a stable order based on the internal set
    ordering). It is not a *canonical* order — different valid
    orders may exist for the same graph, and this function
    picks one.

    Args:
        graph: a :class:`DependencyGraph`.

    Returns:
        A list of package names, dependencies first.

    Raises:
        CycleError: if the graph contains a cycle.
    """
    # Build in-degree map: how many dependencies each node has
    # within the graph. Nodes with 0 have nothing left to install.
    in_degree: dict[str, int] = {}
    for pkg in graph._all_nodes:
        in_degree[pkg] = len(graph._deps.get(pkg, set()))

    # Queue of nodes ready to install (no unmet dependencies)
    ready: deque[str] = deque(pkg for pkg, deg in in_degree.items() if deg == 0)

    # Reverse graph so we can efficiently find "who depends on
    # the node we just installed"
    reverse = _dependents(graph)

    order: list[str] = []
    while ready:
        pkg = ready.popleft()
        order.append(pkg)

        # This package is now "installed". Every package that
        # depended on it has one fewer unmet dependency.
        for dependent in reverse.get(pkg, set()):
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                ready.append(dependent)

    if len(order) != len(graph._all_nodes):
        # Some nodes never reached in-degree 0, which means
        # they're in a cycle (or depend on a node in a cycle).
        cycle = find_cycle(graph)
        raise CycleError(cycle if cycle else [])

    return order


def find_cycle(graph: DependencyGraph) -> list[str] | None:
    """Find a cycle in the graph, if one exists.

    Returns the list of nodes in the cycle, in order, with the
    first node repeated at the end to close the loop (e.g.
    ``['a', 'b', 'c', 'a']``). Returns ``None`` if the graph
    is acyclic.

    Uses iterative DFS with an explicit stack and a "gray"
    set to detect back edges. Recursion is avoided because
    Python's default recursion limit is 1000, which is easy
    to hit on a deep dependency chain.

    The cycle returned is one cycle, not necessarily the
    shortest or the only one. Any cycle is sufficient for
    an error message.
    """
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = {pkg: WHITE for pkg in graph._all_nodes}

    for start in graph._all_nodes:
        if color[start] != WHITE:
            continue

        # Stack of (node, iterator over its dependencies)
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
                # Done exploring this node
                color[node] = BLACK
                stack.pop()
                path.pop()
                continue

            if color[dep] == GRAY:
                # Found a back edge: dep is an ancestor on the
                # current DFS path. The cycle is the portion of
                # path from dep onward, plus dep again to close it.
                idx = path.index(dep)
                return path[idx:] + [dep]

            if color[dep] == WHITE:
                color[dep] = GRAY
                path.append(dep)
                stack.append((dep, iter(graph._deps.get(dep, set()))))

        # If we reach here, no cycle found from `start`

    return None
