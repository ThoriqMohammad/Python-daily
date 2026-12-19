"""Tests for constraint_error.py (Day 7)."""

import pytest

from constraint_error import (
    Conflict,
    ConflictError,
    Constraint,
    ConstraintSource,
    PackageMetadata,
    ResolutionError,
    Version,
    parse_metadata,
    resolve,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


class TestConflictExplanation:
    def test_conflict_with_unsatisfiable_constraint(self) -> None:
        # app requires x >= 3.0, but only x 1.0 and 2.0 available
        pool = {
            "app": [_meta("app", "1.0", "x >= 3.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        with pytest.raises(ConflictError) as exc_info:
            resolve("app", pool)
        conflict = exc_info.value.conflict
        assert conflict.package == "x"
        assert len(conflict.constraints) >= 1
        assert any(cs.requirer == "app" for cs in conflict.constraints)

    def test_conflict_explanation_mentions_versions(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "x >= 3.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        with pytest.raises(ConflictError) as exc_info:
            resolve("app", pool)
        msg = str(exc_info.value)
        assert "x" in msg
        assert "available versions" in msg

    def test_conflict_explanation_mentions_requirer(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "x >= 3.0")],
            "x": [_meta("x", "1.0")],
        }
        with pytest.raises(ConflictError) as exc_info:
            resolve("app", pool)
        msg = str(exc_info.value)
        assert "app" in msg  # the requirer


class TestMultipleConstraints:
    def test_two_conflicting_constraints(self) -> None:
        # app requires x >= 2.0 AND y; y requires x < 2.0
        pool = {
            "app": [_meta("app", "1.0", "x >= 2.0, y")],
            "y": [_meta("y", "1.0", "x < 2.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        with pytest.raises(ConflictError) as exc_info:
            resolve("app", pool)
        conflict = exc_info.value.conflict
        # Two constraints on x: from app (>= 2.0) and from y (< 2.0)
        x_sources = [cs for cs in conflict.constraints if cs.requirer in ("app", "y")]
        assert len(x_sources) >= 2


class TestSuccessCases:
    def test_successful_resolution(self) -> None:
        # When everything resolves, no error is raised.
        pool = {
            "app": [_meta("app", "1.0", "x >= 1.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        result = resolve("app", pool)
        assert result.assignment["app"].version == Version.parse("1.0")
        assert result.assignment["x"].version >= Version.parse("1.0")

    def test_success_with_multiple_constraints(self) -> None:
        # Two constraints both satisfied by x 2.0
        pool = {
            "app": [_meta("app", "1.0", "x >= 1.0, y")],
            "y": [_meta("y", "1.0", "x >= 2.0")],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        result = resolve("app", pool)
        assert result.assignment["x"].version == Version.parse("2.0")


class TestMissingPackage:
    def test_missing_root_gives_resolution_error(self) -> None:
        pool = {"other": [_meta("other", "1.0")]}
        with pytest.raises(ResolutionError):
            resolve("nonexistent", pool)

    def test_missing_root_includes_requirer_context(self) -> None:
        pool = {"other": [_meta("other", "1.0")]}
        with pytest.raises(ResolutionError) as exc_info:
            resolve("nonexistent", pool)
        msg = str(exc_info.value)
        assert "nonexistent" in msg

    def test_missing_dependency(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib")],
        }
        with pytest.raises(ResolutionError) as exc_info:
            resolve("app", pool)
        msg = str(exc_info.value)
        assert "lib" in msg
        assert "app" in msg  # requirer


class TestBacktracking:
    def test_backtrack_with_better_errors(self) -> None:
        # app 2.0 requires x >= 3.0 (no such x); app 1.0 requires x >= 1.0
        pool = {
            "app": [
                _meta("app", "2.0", "x >= 3.0"),   # fails
                _meta("app", "1.0", "x >= 1.0"),   # succeeds
            ],
            "x": [_meta("x", "1.0"), _meta("x", "2.0")],
        }
        # Should succeed by backtracking to app 1.0
        result = resolve("app", pool)
        assert result.assignment["app"].version == Version.parse("1.0")


class TestConstraintSourceStr:
    def test_str_with_constraint(self) -> None:
        cs = ConstraintSource("app", Constraint.parse(">= 1.0"))
        assert "app" in str(cs)
        assert ">= 1.0" in str(cs)

    def test_str_without_constraint(self) -> None:
        cs = ConstraintSource("app", Constraint.parse(""))
        assert "app" in str(cs)
        assert "(no constraint)" in str(cs)
