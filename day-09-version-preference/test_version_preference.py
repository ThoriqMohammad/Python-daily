"""Tests for version_preference.py (Day 9)."""

import pytest

from version_preference import (
    ConflictError,
    PackageMetadata,
    ResolutionError,
    Version,
    VersionPreference,
    apply_preference,
    highest_first,
    lowest_first,
    parse_metadata,
    resolve,
    resolve_with_preference,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


class TestPreferenceBasics:
    def test_highest_first_sorts_descending(self) -> None:
        prefs = highest_first()
        assert prefs.name == "highest_first"
        assert prefs.reverse is True

    def test_lowest_first_sorts_ascending(self) -> None:
        prefs = lowest_first()
        assert prefs.name == "lowest_first"
        assert prefs.reverse is False

    def test_apply_preference_highest(self) -> None:
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
                _meta("foo", "0.5"),
            ]
        }
        sorted_pool = apply_preference(pool, highest_first())
        versions = [str(m.version) for m in sorted_pool["foo"]]
        assert versions == ["2.0", "1.0", "0.5"]

    def test_apply_preference_lowest(self) -> None:
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
                _meta("foo", "0.5"),
            ]
        }
        sorted_pool = apply_preference(pool, lowest_first())
        versions = [str(m.version) for m in sorted_pool["foo"]]
        assert versions == ["0.5", "1.0", "2.0"]

    def test_apply_preference_does_not_modify_original(self) -> None:
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
            ]
        }
        original_order = [str(m.version) for m in pool["foo"]]
        apply_preference(pool, highest_first())
        assert [str(m.version) for m in pool["foo"]] == original_order


class TestResolveWithPreference:
    def test_highest_first_picks_newest(self) -> None:
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
                _meta("foo", "3.0"),
            ]
        }
        # No preference: resolver picks first in pool -> 1.0
        result_default = resolve("foo", pool)
        assert result_default.assignment["foo"].version == Version.parse("1.0")

        # With highest_first: picks 3.0
        result_high = resolve_with_preference("foo", pool, highest_first())
        assert result_high.assignment["foo"].version == Version.parse("3.0")

    def test_lowest_first_picks_oldest(self) -> None:
        pool = {
            "foo": [
                _meta("foo", "3.0"),
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
            ]
        }
        result_low = resolve_with_preference("foo", pool, lowest_first())
        assert result_low.assignment["foo"].version == Version.parse("1.0")

    def test_highest_first_respects_constraints(self) -> None:
        # app requires x >= 2.0; x has 1.0, 2.0, 3.0.
        # highest_first picks 3.0 (the highest satisfying >= 2.0).
        pool = {
            "app": [_meta("app", "1.0", "x >= 2.0")],
            "x": [
                _meta("x", "1.0"),
                _meta("x", "2.0"),
                _meta("x", "3.0"),
            ],
        }
        result = resolve_with_preference("app", pool, highest_first())
        assert result.assignment["x"].version == Version.parse("3.0")

    def test_highest_first_backtracks_on_conflict(self) -> None:
        # app requires x >= 2.0 AND y; y requires x < 3.0.
        # x candidates (highest first): 3.0, 2.0, 1.0.
        # 3.0 satisfies >= 2.0 but not < 3.0.
        # 2.0 satisfies both. highest_first should pick 2.0.
        pool = {
            "app": [_meta("app", "1.0", "x >= 2.0, y")],
            "y": [_meta("y", "1.0", "x < 3.0")],
            "x": [
                _meta("x", "1.0"),
                _meta("x", "2.0"),
                _meta("x", "3.0"),
            ],
        }
        result = resolve_with_preference("app", pool, highest_first())
        assert result.assignment["x"].version == Version.parse("2.0")

    def test_default_preference_is_highest(self) -> None:
        # resolve_with_preference with no preference defaults to highest
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "2.0"),
            ]
        }
        result = resolve_with_preference("foo", pool)
        assert result.assignment["foo"].version == Version.parse("2.0")

    def test_highest_first_with_prerelease(self) -> None:
        # 1.0 < 1.0rc1? No, per Day 3: 1.0rc1 < 1.0.
        # So 1.0 (final) is "higher" than 1.0rc1.
        # Pool: 1.0, 1.0rc1, 0.9
        # highest_first: 1.0 (final) > 1.0rc1 > 0.9
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "1.0rc1"),
                _meta("foo", "0.9"),
            ]
        }
        result = resolve_with_preference("foo", pool, highest_first())
        assert result.assignment["foo"].version == Version.parse("1.0")


class TestErrorCases:
    def test_highest_first_unsatisfiable(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "x >= 5.0")],
            "x": [
                _meta("x", "1.0"),
                _meta("x", "2.0"),
            ],
        }
        with pytest.raises(ConflictError):
            resolve_with_preference("app", pool, highest_first())

    def test_missing_package(self) -> None:
        pool = {"app": [_meta("app", "1.0", "missing")]}
        with pytest.raises(ResolutionError):
            resolve_with_preference("app", pool, highest_first())


class TestComparison:
    def test_without_preference_uses_pool_order(self) -> None:
        # Without preference, first-in-pool wins.
        pool = {
            "foo": [
                _meta("foo", "1.0"),   # first
                _meta("foo", "3.0"),
                _meta("foo", "2.0"),
            ]
        }
        result = resolve("foo", pool)
        assert result.assignment["foo"].version == Version.parse("1.0")

    def test_with_preference_uses_sorted_order(self) -> None:
        # Same pool, but with highest_first.
        pool = {
            "foo": [
                _meta("foo", "1.0"),
                _meta("foo", "3.0"),
                _meta("foo", "2.0"),
            ]
        }
        result = resolve_with_preference("foo", pool, highest_first())
        assert result.assignment["foo"].version == Version.parse("3.0")
