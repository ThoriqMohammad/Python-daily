"""Tests for cycle_detector.py (Day 8)."""

import pytest

from cycle_detector import (
    CycleError,
    DependencyGraph,
    PackageMetadata,
    Resolution,
    ResolutionError,
    Version,
    check_no_cycles,
    find_cycle,
    parse_metadata,
    resolve,
    resolve_with_cycle_check,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


class TestFindCycle:
    def test_acyclic_returns_none(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b"])
        g.add_package("b", ["c"])
        g.add_package("c", [])
        assert find_cycle(g) is None

    def test_empty_returns_none(self) -> None:
        g = DependencyGraph()
        assert find_cycle(g) is None

    def test_two_node_cycle(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b"])
        g.add_package("b", ["a"])
        cycle = find_cycle(g)
        assert cycle is not None
        assert cycle[0] == cycle[-1]
        assert set(cycle[:-1]) == {"a", "b"}

    def test_self_cycle(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["a"])
        cycle = find_cycle(g)
        assert cycle is not None
        assert cycle == ["a", "a"]

    def test_three_node_cycle(self) -> None:
        g = DependencyGraph()
        g.add_package("a", ["b"])
        g.add_package("b", ["c"])
        g.add_package("c", ["a"])
        cycle = find_cycle(g)
        assert cycle is not None
        assert cycle[0] == cycle[-1]
        assert set(cycle[:-1]) == {"a", "b", "c"}


class TestCheckNoCycles:
    def test_acyclic_pool_passes(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib")],
            "lib": [_meta("lib", "1.0")],
        }
        check_no_cycles(pool)  # should not raise

    def test_empty_pool_passes(self) -> None:
        check_no_cycles({})

    def test_two_package_cycle_raises(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "a")],
        }
        with pytest.raises(CycleError):
            check_no_cycles(pool)

    def test_self_cycle_raises(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "a")],
        }
        with pytest.raises(CycleError):
            check_no_cycles(pool)

    def test_three_package_cycle_raises(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "c")],
            "c": [_meta("c", "1.0", "a")],
        }
        with pytest.raises(CycleError):
            check_no_cycles(pool)

    def test_cycle_in_one_version_raises(self) -> None:
        # One version has a cycle, another doesn't.
        # check_no_cycles flags the cycle (conservative).
        pool = {
            "a": [
                _meta("a", "1.0", "b"),   # depends on b
                _meta("a", "2.0"),        # no deps
            ],
            "b": [_meta("b", "1.0", "a")],
        }
        with pytest.raises(CycleError):
            check_no_cycles(pool)


class TestResolveWithCycleCheck:
    def test_acyclic_pool_resolves(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib")],
            "lib": [_meta("lib", "1.0")],
        }
        result = resolve_with_cycle_check("app", pool)
        assert "app" in result.assignment
        assert "lib" in result.assignment
        assert result.install_order.index("lib") < result.install_order.index("app")

    def test_cyclic_pool_raises_before_resolution(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "a")],
        }
        with pytest.raises(CycleError):
            resolve_with_cycle_check("a", pool)

    def test_self_cycle_raises(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "a")],
        }
        with pytest.raises(CycleError):
            resolve_with_cycle_check("a", pool)


class TestCycleMessage:
    def test_cycle_error_has_cycle_attribute(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "a")],
        }
        with pytest.raises(CycleError) as exc_info:
            check_no_cycles(pool)
        cycle = exc_info.value.cycle
        assert len(cycle) >= 2
        assert cycle[0] == cycle[-1]

    def test_cycle_error_str_mentions_nodes(self) -> None:
        pool = {
            "a": [_meta("a", "1.0", "b")],
            "b": [_meta("b", "1.0", "a")],
        }
        with pytest.raises(CycleError) as exc_info:
            check_no_cycles(pool)
        msg = str(exc_info.value)
        assert "a" in msg
        assert "b" in msg
