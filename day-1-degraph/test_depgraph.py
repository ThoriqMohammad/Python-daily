"""Tests for depgraph.py (Day 1)."""

import pytest

from depgraph import DependencyGraph, parse


class TestDependencyGraph:
    def test_empty_graph(self) -> None:
        g = DependencyGraph()
        assert g.packages() == set()
        assert len(g) == 0

    def test_add_single_package_no_deps(self) -> None:
        g = DependencyGraph()
        g.add_package("a")
        assert g.has_package("a")
        assert g.direct_dependencies("a") == set()
        assert g.packages() == {"a"}

    def test_add_package_with_deps(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b", "c"])
        assert g.direct_dependencies("a") == {"b", "c"}
        assert g.has_package("b")
        assert g.has_package("c")

    def test_add_package_incremental_union(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b"])
        g.add_package("a", ["c"])
        assert g.direct_dependencies("a") == {"b", "c"}

    def test_add_package_rejects_empty_name(self) -> None:
        g = DependencyGraph()
        with pytest.raises(ValueError):
            g.add_package("")
        with pytest.raises(ValueError):
            g.add_package("   ")

    def test_direct_dependencies_unknown_returns_empty(self) -> None:
        g = DependencyGraph()
        assert g.direct_dependencies("never-declared") == set()

    def test_direct_dependencies_returns_copy(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b"])
        deps = g.direct_dependencies("a")
        deps.add("c")
        assert g.direct_dependencies("a") == {"b"}

    def test_contains(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b"])
        assert "a" in g
        assert "b" in g
        assert "z" not in g


class TestParse:
    def test_parse_empty(self) -> None:
        g = parse("")
        assert g.packages() == set()

    def test_parse_comments_and_blank_lines(self) -> None:
        text = """
        # this is a comment
        a: b, c

        # another comment
        d: e
        """
        g = parse(text)
        assert g.direct_dependencies("a") == {"b", "c"}
        assert g.direct_dependencies("d") == {"e"}

    def test_parse_no_deps(self) -> None:
        g = parse("root:")
        assert g.has_package("root")
        assert g.direct_dependencies("root") == set()

    def test_parse_whitespace_around_names(self) -> None:
        g = parse("  pkg  :   dep1 ,  dep2  ")
        assert g.direct_dependencies("pkg") == {"dep1", "dep2"}

    def test_parse_multiple_packages(self) -> None:
        text = """
        a: b
        b: c
        c:
        """
        g = parse(text)
        assert g.direct_dependencies("a") == {"b"}
        assert g.direct_dependencies("b") == {"c"}
        assert g.direct_dependencies("c") == set()

    def test_parse_malformed_missing_colon(self) -> None:
        with pytest.raises(ValueError):
            parse("this line has no colon")

    def test_parse_malformed_empty_name(self) -> None:
        with pytest.raises(ValueError):
            parse(": dep1")

    def test_parse_duplicate_declarations_union(self) -> None:
        text = """
        a: b
        a: c
        """
        g = parse(text)
        assert g.direct_dependencies("a") == {"b", "c"}
