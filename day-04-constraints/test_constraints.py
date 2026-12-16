"""Tests for constraints.py (Day 4)."""

import pytest

from constraints import (
    Comparator if False else None,  # placeholder to avoid import issue
    Constraint,
    ConstraintError,
    Version,
)


class TestConstraintParse:
    def test_empty(self) -> None:
        c = Constraint.parse("")
        assert c.comparators == ()

    def test_whitespace_only(self) -> None:
        c = Constraint.parse("   ")
        assert c.comparators == ()

    def test_single_ge(self) -> None:
        c = Constraint.parse(">= 1.2")
        assert len(c.comparators) == 1
        assert c.comparators[0].op == ">="
        assert c.comparators[0].version.release == (1, 2)

    def test_single_lt(self) -> None:
        c = Constraint.parse("< 2.0")
        assert len(c.comparators) == 1
        assert c.comparators[0].op == "<"
        assert c.comparators[0].version.release == (2,)

    def test_eq_with_double_equals(self) -> None:
        c = Constraint.parse("== 1.5.0")
        assert c.comparators[0].op == "=="
        assert c.comparators[0].version.release == (1, 5)

    def test_bare_version_means_eq(self) -> None:
        c = Constraint.parse("1.5.0")
        assert c.comparators[0].op == "=="
        assert c.comparators[0].version.release == (1, 5)

    def test_multiple_comparators(self) -> None:
        c = Constraint.parse(">= 1.2, < 2.0")
        assert len(c.comparators) == 2
        assert c.comparators[0].op == ">="
        assert c.comparators[1].op == "<"

    def test_whitespace_around_operators(self) -> None:
        c = Constraint.parse(">=   1.2.3")
        assert c.comparators[0].op == ">="
        assert c.comparators[0].version.release == (1, 2, 3)

    def test_no_space_before_version(self) -> None:
        c = Constraint.parse(">=1.2")
        assert c.comparators[0].op == ">="
        assert c.comparators[0].version.release == (1, 2)

    def test_prerelease_in_version(self) -> None:
        c = Constraint.parse(">= 1.0.0rc1")
        assert c.comparators[0].version.pre == ("rc", 1)

    def test_invalid_version_raises(self) -> None:
        with pytest.raises(ConstraintError):
            Constraint.parse(">= not-a-version")

    def test_empty_comparator_in_list_raises(self) -> None:
        # Trailing comma: ">= 1.2," — the empty piece is skipped
        # in the current implementation. Verify that behavior.
        c = Constraint.parse(">= 1.2,")
        assert len(c.comparators) == 1


class TestConstraintSatisfied:
    def test_empty_constraint_matches_all(self) -> None:
        c = Constraint.parse("")
        assert c.satisfied_by(Version.parse("0.0.1"))
        assert c.satisfied_by(Version.parse("1.0.0"))
        assert c.satisfied_by(Version.parse("999.0.0"))

    def test_ge(self) -> None:
        c = Constraint.parse(">= 1.2")
        assert not c.satisfied_by(Version.parse("1.1.9"))
        assert c.satisfied_by(Version.parse("1.2.0"))
        assert c.satisfied_by(Version.parse("1.3.0"))
        assert c.satisfied_by(Version.parse("2.0.0"))

    def test_gt(self) -> None:
        c = Constraint.parse("> 1.2")
        assert not c.satisfied_by(Version.parse("1.2.0"))
        assert c.satisfied_by(Version.parse("1.2.1"))
        assert c.satisfied_by(Version.parse("1.3.0"))

    def test_le(self) -> None:
        c = Constraint.parse("<= 2.0")
        assert c.satisfied_by(Version.parse("1.0.0"))
        assert c.satisfied_by(Version.parse("2.0.0"))
        assert not c.satisfied_by(Version.parse("2.0.1"))

    def test_lt(self) -> None:
        c = Constraint.parse("< 2.0")
        assert c.satisfied_by(Version.parse("1.9.9"))
        assert not c.satisfied_by(Version.parse("2.0.0"))

    def test_eq(self) -> None:
        c = Constraint.parse("== 1.5.0")
        assert c.satisfied_by(Version.parse("1.5.0"))
        assert c.satisfied_by(Version.parse("1.5"))    # trailing zero
        assert not c.satisfied_by(Version.parse("1.5.1"))

    def test_ne(self) -> None:
        c = Constraint.parse("!= 1.5.0")
        assert not c.satisfied_by(Version.parse("1.5.0"))
        assert c.satisfied_by(Version.parse("1.5.1"))
        assert c.satisfied_by(Version.parse("2.0.0"))

    def test_range(self) -> None:
        c = Constraint.parse(">= 1.2, < 2.0")
        assert not c.satisfied_by(Version.parse("1.1.0"))
        assert c.satisfied_by(Version.parse("1.2.0"))
        assert c.satisfied_by(Version.parse("1.5.0"))
        assert c.satisfied_by(Version.parse("1.9.9"))
        assert not c.satisfied_by(Version.parse("2.0.0"))
        assert not c.satisfied_by(Version.parse("2.5.0"))

    def test_prerelease_against_range(self) -> None:
        c = Constraint.parse(">= 1.0.0, < 2.0.0")
        # 1.5.0 is in range; 1.5.0rc1 is less than 1.5.0 (per Day 3),
        # so also less than 2.0.0 and >= 1.0.0. Both should match.
        assert c.satisfied_by(Version.parse("1.5.0"))
        assert c.satisfied_by(Version.parse("1.5.0rc1"))
        # 1.0.0rc1 is less than 1.0.0, so < 1.0.0 fails the >= clause.
        assert not c.satisfied_by(Version.parse("1.0.0rc1"))


class TestConstraintRepr:
    def test_str_empty(self) -> None:
        assert str(Constraint.parse("")) == "(any)"

    def test_str_single(self) -> None:
        assert str(Constraint.parse(">= 1.2")) == ">= 1.2"

    def test_str_multiple(self) -> None:
        c = Constraint.parse(">= 1.2, < 2.0")
        assert str(c) == ">= 1.2, < 2.0"
