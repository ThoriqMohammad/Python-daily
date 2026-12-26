"""Tests for install_simulator.py (Day 14)."""

import os
import tempfile

import pytest

from install_simulator import (
    PackageMetadata,
    Resolution,
    Version,
    format_simulated_install,
    highest_first,
    parse_metadata,
    read_lockfile,
    resolve_with_preference,
    simulate_install,
    write_lockfile,
)


def _meta(name: str, version: str, depends: str = "") -> PackageMetadata:
    text = f"name: {name}\nversion: {version}\n"
    if depends:
        text += f"depends: {depends}\n"
    return parse_metadata(text)


class TestSimulateInstall:
    def test_clean_install(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "2.0")],
        }
        resolution = resolve_with_preference("app", pool, highest_first())
        sim = simulate_install(resolution, pool)

        assert sim.is_clean()
        assert len(sim.install_order) == 2
        assert sim.install_order[0] == ("lib", Version.parse("2.0"))
        assert sim.install_order[1] == ("app", Version.parse("1.0"))
        assert sim.missing_packages == ()
        assert sim.missing_versions == ()
        assert sim.dangling_deps == ()

    def test_missing_package(self) -> None:
        # Resolution says lib 2.0 exists, but pool doesn't have lib
        pool1 = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "2.0")],
        }
        resolution = resolve_with_preference("app", pool1, highest_first())

        # New pool missing lib
        pool2 = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
        }
        sim = simulate_install(resolution, pool2)
        assert not sim.is_clean()
        assert "lib" in sim.missing_packages

    def test_missing_version(self) -> None:
        # Resolution says lib 2.0 exists, but new pool has only lib 1.0
        pool1 = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "1.0"), _meta("lib", "2.0")],
        }
        resolution = resolve_with_preference("app", pool1, highest_first())
        # lib is 2.0 in the resolution

        pool2 = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "1.0")],   # 2.0 removed
        }
        sim = simulate_install(resolution, pool2)
        assert not sim.is_clean()
        assert len(sim.missing_versions) == 1
        assert sim.missing_versions[0] == ("lib", Version.parse("2.0"))

    def test_dangling_dependency(self) -> None:
        # Resolution has app depending on lib, but lib is not in resolution
        app = _meta("app", "1.0", "lib >= 1.0")
        resolution = Resolution(
            assignment={"app": app},
            install_order=["app"],
        )
        pool = {
            "app": [app],
            "lib": [_meta("lib", "2.0")],
        }
        sim = simulate_install(resolution, pool)
        assert not sim.is_clean()
        assert ("app", "lib") in sim.dangling_deps

    def test_empty_resolution(self) -> None:
        resolution = Resolution(assignment={}, install_order=[])
        sim = simulate_install(resolution, {})
        assert sim.is_clean()
        assert len(sim.install_order) == 0


class TestFormatSimulatedInstall:
    def test_clean_format(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "2.0")],
        }
        resolution = resolve_with_preference("app", pool, highest_first())
        sim = simulate_install(resolution, pool)
        output = format_simulated_install(sim)
        assert "Install plan (all available)" in output
        assert "lib 2.0" in output
        assert "app 1.0" in output

    def test_issues_format(self) -> None:
        pool1 = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "2.0")],
        }
        resolution = resolve_with_preference("app", pool1, highest_first())
        pool2 = {"app": [_meta("app", "1.0", "lib >= 1.0")]}
        sim = simulate_install(resolution, pool2)
        output = format_simulated_install(sim)
        assert "with issues" in output
        assert "Missing packages" in output
        assert "lib" in output


class TestLockfileIntegration:
    def test_simulate_from_lockfile(self) -> None:
        """End-to-end: resolve, write lockfile, read lockfile,
        simulate install against a (possibly changed) pool."""
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "1.0"), _meta("lib", "2.0")],
        }
        resolution = resolve_with_preference("app", pool, highest_first())
        # lib is 2.0 (highest_first)

        with tempfile.TemporaryDirectory() as tmp:
            lock_path = os.path.join(tmp, "lock.json")
            write_lockfile(resolution, "app", lock_path)
            read_back = read_lockfile(lock_path)

            # Simulate against the same pool — should be clean
            sim_clean = simulate_install(read_back, pool)
            assert sim_clean.is_clean()

            # Simulate against a pool missing lib 2.0
            pool2 = {
                "app": [_meta("app", "1.0", "lib >= 1.0")],
                "lib": [_meta("lib", "1.0")],   # 2.0 removed
            }
            sim_broken = simulate_install(read_back, pool2)
            assert not sim_broken.is_clean()
            assert len(sim_broken.missing_versions) == 1


class TestSummary:
    def test_clean_summary(self) -> None:
        pool = {"foo": [_meta("foo", "1.0")]}
        resolution = resolve_with_preference("foo", pool, highest_first())
        sim = simulate_install(resolution, pool)
        summary = sim.summary()
        assert "1 packages" in summary
        assert "OK" in summary

    def test_broken_summary(self) -> None:
        pool1 = {"foo": [_meta("foo", "1.0")]}
        resolution = resolve_with_preference("foo", pool1, highest_first())
        pool2 = {}  # missing foo
        sim = simulate_install(resolution, pool2)
        summary = sim.summary()
        assert "1 missing" in summary
