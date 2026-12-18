"""Tests for resolver.py (Day 6)."""

import pytest

from resolver import (
    Constraint,
    MetadataError,
    PackageMetadata,
    Resolution,
    ResolutionError,
    Version,
    parse_metadata,
    resolve,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    """Helper: build a PackageMetadata from name, version, depends."""
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


class TestSimpleResolve:
    def test_single_package_no_deps(self) -> None:
        pool = {"foo": [_meta("foo", "1.0.0")]}
        result = resolve("foo", pool)
        assert result.assignment["foo"].version == Version.parse("1.0.0")
        assert result.install_order == ["foo"]

    def test_single_package_pick_highest(self) -> None:
        # When multiple versions satisfy, the resolver tries
        # them in the order they appear in the pool.
        pool = {"foo": [
            _meta("foo", "1.0.0"),
            _meta("foo", "2.0.0"),
        ]}
        result = resolve("foo", pool)
        # Picks the first version (1.0.0) since it's listed first.
        assert result.assignment["foo"].version == Version.parse("1.0.0")

    def test_two_packages_with_dep(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib")],
            "lib": [_meta("lib", "0.5")],
        }
        result = resolve("app", pool)
        assert result.assignment["app"].version == Version.parse("1.0")
        assert result.assignment["lib"].version == Version.parse("0.5")
        # lib must be before app
        assert result.install_order.index("lib") < result.install_order.index("app")

    def test_three_package_chain(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "c")],
            "c": [_meta("c", "1.0")],
        }
        result = resolve("a", pool)
        assert result.install_order == ["c", "b", "a"]

    def test_diamond_dependency(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "x, y")],
            "x": [_meta("x", "1.0", "z")],
            "y": [_meta("y", "1.0", "z")],
            "z": [_meta("z", "1.0")],
        }
        result = resolve("app", pool)
        assert set(result.assignment.keys()) == {"app", "x", "y", "z"}
        assert result.install_order.index("z") < result.install_order.index("x")
        assert result.install_order.index("z") < result.install_order.index("y")
        assert result.install_order.index("x") < result.install_order.index("app")
        assert result.install_order.index("y") < result.install_order.index("app")


class TestConstraintSatisfaction:
    def test_constraint_filters_versions(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 2.0")],
            "lib": [
                _meta("lib", "1.0"),
                _meta("lib", "2.0"),
                _meta("lib", "3.0"),
            ],
        }
        result = resolve("app", pool)
        # 1.0 doesn't satisfy >= 2.0, so it's skipped.
        assert result.assignment["lib"].version >= Version.parse("2.0")

    def test_constraint_forces_backtrack(self) -> None:
        # app depends on lib >= 2.0; lib's first version (1.0)
        # fails. Backtrack to 2.0.
        pool = {
            "app": [_meta("app", "1.0", "lib >= 2.0")],
            "lib": [
                _meta("lib", "1.0"),
                _meta("lib", "2.0"),
            ],
        }
        result = resolve("app", pool)
        assert result.assignment["lib"].version == Version.parse("2.0")


class TestBacktracking:
    def test_multiple_constraints_same_package(self) -> None:
        # app depends on x >= 1.0 AND y; y depends on x >= 2.0.
        # x must satisfy both constraints: >= 2.0.
        pool = {
            "app": [_meta("app", "1.0", "x >= 1.0, y")],
            "x": [
                _meta("x", "1.0"),
                _meta("x", "2.0"),
                _meta("x", "3.0"),
            ],
            "y": [_meta("y", "1.0", "x >= 2.0")],
        }
        result = resolve("app", pool)
        assert result.assignment["x"].version >= Version.parse("2.0")

    def test_unsatisfiable_constraints(self) -> None:
        # app depends on x >= 3.0, but pool only has 1.0 and 2.0.
        pool = {
            "app": [_meta("app", "1.0", "x >= 3.0")],
            "x": [
                _meta("x", "1.0"),
                _meta("x", "2.0"),
            ],
        }
        with pytest.raises(ResolutionError):
            resolve("app", pool)

    def test_backtrack_to_alternative_app_version(self) -> None:
        # app 2.0 requires x >= 3.0; app 1.0 requires x >= 1.0.
        # If we try app 2.0 first (pool order), x >= 3.0 fails
        # (no x >= 3.0 in pool), so we backtrack and try app 1.0.
        pool = {
            "app": [
                _meta("app", "2.0", "x >= 3.0"),   # fails
                _meta("app", "1.0", "x >= 1.0"),   # succeeds
            ],
            "x": [
                _meta("x", "1.0"),
                _meta("x", "2.0"),
            ],
        }
        result = resolve("app", pool)
        assert result.assignment["app"].version == Version.parse("1.0")


class TestErrors:
    def test_missing_root_in_pool(self) -> None:
        pool = {"other": [_meta("other", "1.0")]}
        with pytest.raises(ResolutionError):
            resolve("nonexistent", pool)

    def test_missing_dependency_in_pool(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib")],
            # lib is not in pool
        }
        with pytest.raises(ResolutionError):
            resolve("app", pool)


class TestInstallOrder:
    def test_install_order_is_valid_toposort(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "x, y")],
            "x": [_meta("x", "1.0", "z")],
            "y": [_meta("y", "1.0", "z")],
            "z": [_meta("z", "1.0")],
        }
        result = resolve("app", pool)
        # z must come before x and y; both before app
        order = result.install_order
        assert order.index("z") < order.index("x")
        assert order.index("z") < order.index("y")
        assert order.index("x") < order.index("app")
        assert order.index("y") < order.index("app")
