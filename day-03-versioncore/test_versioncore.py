"""Tests for versioncore.py (Day 3)."""

import pytest

from versioncore import (
    Version,
    compare_versions,
    parse_version,
    sort_versions,
)


class TestVersionParse:
    def test_simple(self) -> None:
        v = Version.parse("1.2.3")
        assert v.release == (1, 2, 3)
        assert v.pre is None

    def test_single_component(self) -> None:
        v = Version.parse("42")
        assert v.release == (42,)

    def test_two_components(self) -> None:
        v = Version.parse("1.0")
        assert v.release == (1,)

    def test_trailing_zeros_stripped(self) -> None:
        # 1.0 == 1.0.0 == 1.0.0.0
        v1 = Version.parse("1")
        v2 = Version.parse("1.0")
        v3 = Version.parse("1.0.0")
        assert v1 == v2 == v3
        assert v1.release == (1,)

    def test_prerelease_rc(self) -> None:
        v = Version.parse("1.0.0rc1")
        assert v.release == (1,)
        assert v.pre == ("rc", 1)

    def test_prerelease_alpha(self) -> None:
        v = Version.parse("2.0.0alpha.3")
        assert v.release == (2,)
        assert v.pre == ("alpha", 3)

    def test_prerelease_beta(self) -> None:
        v = Version.parse("3.0.0beta2")
        assert v.release == (3,)
        assert v.pre == ("beta", 2)

    def test_prerelease_short_labels(self) -> None:
        # a/b/c are aliases for alpha/beta/rc
        assert Version.parse("1.0.0a1").pre == ("a", 1)
        assert Version.parse("1.0.0b2").pre == ("b", 2)
        assert Version.parse("1.0.0c3").pre == ("c", 3)

    def test_prerelease_no_number(self) -> None:
        v = Version.parse("1.0.0rc")
        assert v.pre == ("rc", 0)

    def test_build_metadata_ignored(self) -> None:
        # +build is accepted but not tracked
        v = Version.parse("1.2.3+build.42")
        assert v.release == (1, 2, 3)
        assert v.pre is None

    def test_whitespace_stripped(self) -> None:
        v = Version.parse("  1.2.3  ")
        assert v.release == (1, 2, 3)

    def test_invalid_raises(self) -> None:
        with pytest.raises(ValueError):
            Version.parse("not-a-version")

    def test_invalid_empty(self) -> None:
        with pytest.raises(ValueError):
            Version.parse("")


class TestVersionComparison:
    def test_release_numbers(self) -> None:
        assert Version.parse("1.2.3") < Version.parse("1.2.4")
        assert Version.parse("1.2.9") < Version.parse("1.3.0")
        assert Version.parse("1.9.9") < Version.parse("2.0.0")

    def test_padding_zero(self) -> None:
        assert Version.parse("1.0") == Version.parse("1.0.0")
        assert Version.parse("2") == Version.parse("2.0.0.0")

    def test_prerelease_before_final(self) -> None:
        assert Version.parse("1.0.0rc1") < Version.parse("1.0.0")
        assert Version.parse("1.0.0alpha1") < Version.parse("1.0.0")

    def test_prerelease_order(self) -> None:
        # alpha < beta < rc, all before final
        assert Version.parse("1.0.0alpha1") < Version.parse("1.0.0beta1")
        assert Version.parse("1.0.0beta1") < Version.parse("1.0.0rc1")
        assert Version.parse("1.0.0rc1") < Version.parse("1.0.0")

    def test_prerelease_number_order(self) -> None:
        assert Version.parse("1.0.0rc1") < Version.parse("1.0.0rc2")
        assert Version.parse("1.0.0alpha1") < Version.parse("1.0.0alpha2")

    def test_comparison_operators(self) -> None:
        a = Version.parse("1.0.0")
        b = Version.parse("2.0.0")
        assert a < b
        assert a <= b
        assert b > a
        assert b >= a
        assert a != b

    def test_equal_versions(self) -> None:
        assert Version.parse("1.2.3") == Version.parse("1.2.3")
        assert not (Version.parse("1.2.3") < Version.parse("1.2.3"))


class TestConvenienceFunctions:
    def test_parse_version(self) -> None:
        v = parse_version("1.2.3")
        assert isinstance(v, Version)
        assert v.release == (1, 2, 3)

    def test_compare_versions(self) -> None:
        assert compare_versions("1.0.0", "2.0.0") == -1
        assert compare_versions("2.0.0", "1.0.0") == 1
        assert compare_versions("1.0.0", "1.0.0") == 0

    def test_compare_versions_prerelease(self) -> None:
        assert compare_versions("1.0.0rc1", "1.0.0") == -1
        assert compare_versions("1.0.0", "1.0.0rc1") == 1

    def test_sort_versions(self) -> None:
        versions = ["2.0.0", "1.0.0", "1.5.0", "1.0.0rc1", "1.0.0alpha1"]
        sorted_v = sort_versions(versions)
        assert sorted_v == [
            "1.0.0alpha1",
            "1.0.0rc1",
            "1.0.0",
            "1.5.0",
            "2.0.0",
        ]

    def test_sort_empty(self) -> None:
        assert sort_versions([]) == []

    def test_sort_single(self) -> None:
        assert sort_versions(["1.0.0"]) == ["1.0.0"]
