"""Tests for metadata.py (Day 5)."""

import pytest

from metadata import (
    Constraint,
    Dependency,
    DependencyGraph,
    MetadataError,
    PackageMetadata,
    Version,
    parse_metadata,
    to_graph,
)


class TestParseMetadata:
    def test_basic(self) -> None:
        text = """
        name: example
        version: 1.2.3
        """
        meta = parse_metadata(text)
        assert meta.name == "example"
        assert meta.version.release == (1, 2, 3)
        assert meta.dependencies == ()

    def test_comments_and_blanks_ignored(self) -> None:
        text = """
        # comment
        name: example

        version: 1.0
        # another comment
        """
        meta = parse_metadata(text)
        assert meta.name == "example"
        assert meta.version.release == (1,)

    def test_with_dependencies(self) -> None:
        text = """
        name: app
        version: 1.0.0
        depends: foo, bar
        """
        meta = parse_metadata(text)
        assert len(meta.dependencies) == 2
        names = {d.name for d in meta.dependencies}
        assert names == {"foo", "bar"}

    def test_with_versioned_dependencies(self) -> None:
        text = """
        name: app
        version: 1.0.0
        depends: foo >= 1.0, bar < 2.0
        """
        meta = parse_metadata(text)
        assert len(meta.dependencies) == 2
        foo = next(d for d in meta.dependencies if d.name == "foo")
        bar = next(d for d in meta.dependencies if d.name == "bar")
        assert foo.constraint.satisfied_by(Version.parse("1.5.0"))
        assert not foo.constraint.satisfied_by(Version.parse("0.9.0"))
        assert bar.constraint.satisfied_by(Version.parse("1.5.0"))
        assert not bar.constraint.satisfied_by(Version.parse("2.0.0"))

    def test_mixed_versioned_and_unversioned(self) -> None:
        text = """
        name: app
        version: 1.0.0
        depends: foo >= 1.0, bar
        """
        meta = parse_metadata(text)
        foo = next(d for d in meta.dependencies if d.name == "foo")
        bar = next(d for d in meta.dependencies if d.name == "bar")
        # foo has constraint, bar is unconstrained
        assert len(foo.constraint.comparators) == 1
        assert len(bar.constraint.comparators) == 0
        assert bar.constraint.satisfied_by(Version.parse("0.0.1"))

    def test_missing_name_raises(self) -> None:
        with pytest.raises(MetadataError):
            parse_metadata("version: 1.0\n")

    def test_missing_version_raises(self) -> None:
        with pytest.raises(MetadataError):
            parse_metadata("name: foo\n")

    def test_invalid_version_raises(self) -> None:
        with pytest.raises(MetadataError):
            parse_metadata("name: foo\nversion: not-a-version\n")

    def test_missing_colon_raises(self) -> None:
        with pytest.raises(MetadataError):
            parse_metadata("name foo\n")

    def test_duplicate_key_raises(self) -> None:
        with pytest.raises(MetadataError):
            parse_metadata("name: a\nname: b\nversion: 1.0\n")

    def test_unknown_keys_ignored(self) -> None:
        text = """
        name: foo
        version: 1.0.0
        description: some package
        homepage: https://example.com
        """
        meta = parse_metadata(text)
        assert meta.name == "foo"
        assert meta.version.release == (1,)

    def test_whitespace_around_values(self) -> None:
        text = "name:   foo  \nversion:  1.0.0  \n"
        meta = parse_metadata(text)
        assert meta.name == "foo"
        assert meta.version.release == (1,)


class TestToGraph:
    def test_empty(self) -> None:
        g = to_graph([])
        assert g.packages() == set()

    def test_single_package(self) -> None:
        meta = parse_metadata("name: foo\nversion: 1.0\n")
        g = to_graph([meta])
        assert g.packages() == {"foo"}

    def test_two_packages_with_dep(self) -> None:
        app = parse_metadata("name: app\nversion: 1.0\ndepends: lib\n")
        lib = parse_metadata("name: lib\nversion: 0.5\n")
        g = to_graph([app, lib])
        assert "app" in g
        assert "lib" in g
        assert g.direct_dependencies("app") == {"lib"}
        assert g.direct_dependencies("lib") == set()

    def test_transitive_chain(self) -> None:
        a = parse_metadata("name: a\nversion: 1.0\ndepends: b\n")
        b = parse_metadata("name: b\nversion: 1.0\ndepends: c\n")
        c = parse_metadata("name: c\nversion: 1.0\n")
        g = to_graph([a, b, c])
        assert g.direct_dependencies("a") == {"b"}
        assert g.direct_dependencies("b") == {"c"}
        assert g.direct_dependencies("c") == set()


class TestEndToEnd:
    def test_metadata_plus_toposort(self) -> None:
        """End-to-end: parse metadata, build graph, topologically sort."""
        from toposort import topological_order

        metas = [
            parse_metadata("name: app\nversion: 1.0\ndepends: lib\n"),
            parse_metadata("name: lib\nversion: 0.5\n"),
        ]
        g = to_graph(metas)
        order = topological_order(g)
        # lib must be installed before app
        assert order.index("lib") < order.index("app")
