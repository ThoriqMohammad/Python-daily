"""Day 1: dependency graph and parser.

This module provides the foundation for a dependency resolver:
a graph data structure that tracks which packages depend on
which, plus a parser for a simple text format.

Later days will add:
  - topological sort (install order)
  - cycle detection with full path reporting
  - version constraints
  - reading package metadata from files

The format parsed here is one package declaration per line:

    package_name: dep1, dep2, dep3

Blank lines and lines starting with '#' are ignored.
Whitespace around names is stripped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable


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
