"""Tests for lockfile_diff.py (Day 12)."""

import os
import tempfile

import pytest

from lockfile_diff import (
    LockfileDiff,
    PackageChange,
    PackageMetadata,
    Version,
    compute_diff,
    format_diff,
    format_diff_summary,
    highest_first,
    lowest_first,
    parse_metadata,
    read_lockfile,
    resolve_with_preference,
    write_lockfile,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


def _make_resolution(packages: dict[str, str]) -> tuple:
    """Helper: build a (pool, resolution) from a name->version dict.
    Each package has no dependencies.
    Returns (pool, resolution) so callers can pass to compute_diff.
    """
    pool = {name: [_meta(name, ver)] for name, ver in packages.items()}
    # Pick first name as root
    root = next(iter(packages.keys()))
    resolution = resolve_with_preference(root, pool, highest_first())
    return pool, resolution


class TestComputeDiff:
    def test_no_changes(self) -> None:
        pool1, r1 = _make_resolution({"a": "1.0", "b": "2.0"})
        pool2, r2 = _make_resolution({"a": "1.0", "b": "2.0"})
        diff = compute_diff(r1, r2)
        assert diff.is_empty()
        assert diff.added == ()
        assert diff.removed == ()
        assert diff.changed == ()

    def test_added_package(self) -> None:
        _, r1 = _make_resolution({"a": "1.0"})
        _, r2 = _make_resolution({"a": "1.0", "b": "2.0"})
        diff = compute_diff(r1, r2)
        assert diff.added == ("b",)
        assert diff.removed == ()
        assert diff.changed == ()

    def test_removed_package(self) -> None:
        _, r1 = _make_resolution({"a": "1.0", "b": "2.0"})
        _, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        assert diff.added == ()
        assert diff.removed == ("b",)
        assert diff.changed == ()

    def test_upgraded_package(self) -> None:
        _, r1 = _make_resolution({"a": "1.0"})
        _, r2 = _make_resolution({"a": "2.0"})
        diff = compute_diff(r1, r2)
        assert diff.added == ()
        assert diff.removed == ()
        assert len(diff.changed) == 1
        assert diff.changed[0].kind == "upgraded"
        assert diff.changed[0].name == "a"
        assert diff.changed[0].old_version == Version.parse("1.0")
        assert diff.changed[0].new_version == Version.parse("2.0")

    def test_downgraded_package(self) -> None:
        _, r1 = _make_resolution({"a": "2.0"})
        _, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        assert len(diff.changed) == 1
        assert diff.changed[0].kind == "downgraded"
        assert diff.changed[0].old_version == Version.parse("2.0")
        assert diff.changed[0].new_version == Version.parse("1.0")

    def test_mixed_changes(self) -> None:
        _, r1 = _make_resolution({"a": "1.0", "b": "2.0", "c": "3.0"})
        _, r2 = _make_resolution({"b": "2.5", "c": "2.0", "d": "1.0"})
        diff = compute_diff(r1, r2)
        assert "d" in diff.added
        assert "a" in diff.removed
        # b upgraded, c downgraded
        b_change = next(c for c in diff.changed if c.name == "b")
        c_change = next(c for c in diff.changed if c.name == "c")
        assert b_change.kind == "upgraded"
        assert c_change.kind == "downgraded"


class TestFormatDiff:
    def test_empty_diff(self) -> None:
        pool1, r1 = _make_resolution({"a": "1.0"})
        pool2, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        output = format_diff(diff)
        assert output == "(no changes)"

    def test_added_format(self) -> None:
        _, r1 = _make_resolution({"a": "1.0"})
        _, r2 = _make_resolution({"a": "1.0", "b": "2.0"})
        diff = compute_diff(r1, r2)
        output = format_diff(diff)
        assert "+ b (added)" in output

    def test_removed_format(self) -> None:
        _, r1 = _make_resolution({"a": "1.0", "b": "2.0"})
        _, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        output = format_diff(diff)
        assert "- b (removed)" in output

    def test_upgraded_format(self) -> None:
        _, r1 = _make_resolution({"a": "1.0"})
        _, r2 = _make_resolution({"a": "2.0"})
        diff = compute_diff(r1, r2)
        output = format_diff(diff)
        assert "~ a 1.0 -> 2.0 (upgraded)" in output

    def test_downgraded_format(self) -> None:
        _, r1 = _make_resolution({"a": "2.0"})
        _, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        output = format_diff(diff)
        assert "~ a 2.0 -> 1.0 (downgraded)" in output


class TestFormatDiffSummary:
    def test_empty(self) -> None:
        _, r1 = _make_resolution({"a": "1.0"})
        _, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        assert format_diff_summary(diff) == "no changes"

    def test_only_added(self) -> None:
        _, r1 = _make_resolution({"a": "1.0"})
        _, r2 = _make_resolution({"a": "1.0", "b": "2.0"})
        diff = compute_diff(r1, r2)
        assert format_diff_summary(diff) == "1 added"

    def test_mixed(self) -> None:
        _, r1 = _make_resolution({"a": "1.0", "b": "2.0", "c": "3.0"})
        _, r2 = _make_resolution({"b": "2.5", "c": "2.0", "d": "1.0"})
        diff = compute_diff(r1, r2)
        summary = format_diff_summary(diff)
        assert "1 added" in summary
        assert "1 removed" in summary
        assert "1 upgraded" in summary
        assert "1 downgraded" in summary


class TestAllChanges:
    def test_all_changes_returns_all(self) -> None:
        _, r1 = _make_resolution({"a": "1.0", "b": "2.0"})
        _, r2 = _make_resolution({"b": "2.5", "c": "3.0"})
        diff = compute_diff(r1, r2)
        all_changes = diff.all_changes()
        names = {c.name for c in all_changes}
        assert names == {"a", "b", "c"}

    def test_all_changes_sorted(self) -> None:
        _, r1 = _make_resolution({"z": "1.0"})
        _, r2 = _make_resolution({"a": "1.0"})
        diff = compute_diff(r1, r2)
        all_changes = diff.all_changes()
        names = [c.name for c in all_changes]
        assert names == sorted(names)
