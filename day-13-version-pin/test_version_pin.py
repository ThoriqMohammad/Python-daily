"""Tests for version_pin.py (Day 13)."""

import pytest

from version_pin import (
    ConflictError,
    PackageMetadata,
    Pin,
    PinError,
    Version,
    apply_pins,
    check_pins,
    highest_first,
    lowest_first,
    parse_metadata,
    resolve_with_pins,
    resolve_with_preference,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


class TestApplyPins:
    def test_pin_single_package(self) -> None:
        pool = {
            "foo": [_meta("foo", "1.0"), _meta("foo", "2.0"), _meta("foo", "3.0")],
        }
        pins = [Pin("foo", Version.parse("2.0"))]
        pinned = apply_pins(pool, pins)
        assert len(pinned["foo"]) == 1
        assert pinned["foo"][0].version == Version.parse("2.0")

    def test_pin_does_not_modify_original(self) -> None:
        pool = {"foo": [_meta("foo", "1.0"), _meta("foo", "2.0")]}
        original_versions = [m.version for m in pool["foo"]]
        pins = [Pin("foo", Version.parse("2.0"))]
        apply_pins(pool, pins)
        assert [m.version for m in pool["foo"]] == original_versions

    def test_pin_missing_package_raises(self) -> None:
        pool = {"foo": [_meta("foo", "1.0")]}
        pins = [Pin("bar", Version.parse("1.0"))]
        with pytest.raises(PinError):
            apply_pins(pool, pins)

    def test_pin_missing_version_raises(self) -> None:
        pool = {"foo": [_meta("foo", "1.0"), _meta("foo", "2.0")]}
        pins = [Pin("foo", Version.parse("3.0"))]
        with pytest.raises(PinError):
            apply_pins(pool, pins)

    def test_multiple_pins(self) -> None:
        pool = {
            "foo": [_meta("foo", "1.0"), _meta("foo", "2.0")],
            "bar": [_meta("bar", "1.0"), _meta("bar", "2.0")],
        }
        pins = [
            Pin("foo", Version.parse("2.0")),
            Pin("bar", Version.parse("1.0")),
        ]
        pinned = apply_pins(pool, pins)
        assert len(pinned["foo"]) == 1
        assert len(pinned["bar"]) == 1
        assert pinned["foo"][0].version == Version.parse("2.0")
        assert pinned["bar"][0].version == Version.parse("1.0")


class TestResolveWithPins:
    def test_pin_picks_pinned_version(self) -> None:
        pool = {
            "foo": [_meta("foo", "1.0"), _meta("foo", "2.0"), _meta("foo", "3.0")],
        }
        pins = [Pin("foo", Version.parse("1.0"))]
        # Without pin, highest_first would pick 3.0
        result = resolve_with_pins("foo", pool, pins, highest_first())
        assert result.assignment["foo"].version == Version.parse("1.0")

    def test_pin_in_dependency_chain(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "1.0"), _meta("lib", "2.0"), _meta("lib", "3.0")],
        }
        pins = [Pin("lib", Version.parse("2.0"))]
        result = resolve_with_pins("app", pool, pins, highest_first())
        assert result.assignment["lib"].version == Version.parse("2.0")
        assert result.assignment["app"].version == Version.parse("1.0")

    def test_pin_conflicts_with_constraint(self) -> None:
        # app requires lib >= 2.0, but we pin lib = 1.0
        pool = {
            "app": [_meta("app", "1.0", "lib >= 2.0")],
            "lib": [_meta("lib", "1.0"), _meta("lib", "2.0")],
        }
        pins = [Pin("lib", Version.parse("1.0"))]
        # The pinned version (1.0) doesn't satisfy app's constraint (>= 2.0)
        # so resolution should fail with ConflictError
        with pytest.raises(ConflictError):
            resolve_with_pins("app", pool, pins, highest_first())

    def test_pin_missing_package_raises(self) -> None:
        pool = {"app": [_meta("app", "1.0", "lib >= 1.0")]}
        pins = [Pin("lib", Version.parse("1.0"))]
        with pytest.raises(PinError):
            resolve_with_pins("app", pool, pins, highest_first())


class TestCheckPins:
    def test_all_pins_valid(self) -> None:
        pool = {
            "foo": [_meta("foo", "1.0"), _meta("foo", "2.0")],
            "bar": [_meta("bar", "1.0")],
        }
        pins = [
            Pin("foo", Version.parse("2.0")),
            Pin("bar", Version.parse("1.0")),
        ]
        issues = check_pins(pool, pins)
        assert issues == []

    def test_pin_version_missing(self) -> None:
        pool = {"foo": [_meta("foo", "1.0"), _meta("foo", "2.0")]}
        pins = [Pin("foo", Version.parse("3.0"))]
        issues = check_pins(pool, pins)
        assert len(issues) == 1
        assert "foo" in issues[0]
        assert "3.0" in issues[0]

    def test_pin_package_missing(self) -> None:
        pool = {"foo": [_meta("foo", "1.0")]}
        pins = [Pin("bar", Version.parse("1.0"))]
        issues = check_pins(pool, pins)
        assert len(issues) == 1
        assert "bar" in issues[0]
        assert "not in pool" in issues[0]

    def test_multiple_issues(self) -> None:
        pool = {"foo": [_meta("foo", "1.0")]}
        pins = [
            Pin("foo", Version.parse("2.0")),   # version missing
            Pin("bar", Version.parse("1.0")),   # package missing
        ]
        issues = check_pins(pool, pins)
        assert len(issues) == 2
