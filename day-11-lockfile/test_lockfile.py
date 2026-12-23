"""Tests for lockfile.py (Day 11)."""

import json
import os
import tempfile

import pytest

from lockfile import (
    ConflictError,
    LockfileError,
    PackageMetadata,
    Resolution,
    ResolutionError,
    Version,
    highest_first,
    install_from_lockfile,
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


class TestWriteLockfile:
    def test_write_single_package(self) -> None:
        pool = {"foo": [_meta("foo", "1.0")]}
        resolution = resolve_with_preference("foo", pool, highest_first())

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            write_lockfile(resolution, "foo", path)

            assert os.path.exists(path)
            with open(path) as f:
                data = json.load(f)
            assert data["version"] == 1
            assert data["root"] == "foo"
            assert "foo" in data["packages"]
            assert data["packages"]["foo"]["version"] == "1.0"
            assert data["install_order"] == ["foo"]

    def test_write_with_dependencies(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "1.5")],
        }
        resolution = resolve_with_preference("app", pool, highest_first())

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            write_lockfile(resolution, "app", path)

            with open(path) as f:
                data = json.load(f)
            assert "app" in data["packages"]
            assert "lib" in data["packages"]
            assert data["packages"]["app"]["dependencies"] == ["lib >= 1.0"]
            assert data["packages"]["lib"]["dependencies"] == []
            assert data["install_order"].index("lib") < data["install_order"].index("app")


class TestReadLockfile:
    def test_round_trip(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "2.0")],
        }
        original = resolve_with_preference("app", pool, highest_first())

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            write_lockfile(original, "app", path)
            read_back = read_lockfile(path)

            assert set(read_back.assignment.keys()) == set(original.assignment.keys())
            for name in original.assignment:
                assert read_back.assignment[name].version == original.assignment[name].version
            assert read_back.install_order == original.install_order

    def test_read_preserves_constraints(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib >= 1.0, < 3.0")],
            "lib": [_meta("lib", "2.0")],
        }
        original = resolve_with_preference("app", pool, highest_first())

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            write_lockfile(original, "app", path)
            read_back = read_lockfile(path)

            # app's dependency constraint should be preserved
            app_deps = read_back.assignment["app"].dependencies
            assert len(app_deps) == 1
            assert app_deps[0].name == "lib"
            # The constraint should match ">= 1.0, < 3.0"
            assert app_deps[0].constraint.satisfied_by(Version.parse("2.0"))
            assert not app_deps[0].constraint.satisfied_by(Version.parse("3.0"))


class TestLockfileErrors:
    def test_missing_file(self) -> None:
        with pytest.raises((FileNotFoundError, OSError)):
            read_lockfile("/nonexistent/path/lock.json")

    def test_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            with open(path, "w") as f:
                f.write("not valid json {")
            with pytest.raises(LockfileError):
                read_lockfile(path)

    def test_missing_version_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            with open(path, "w") as f:
                json.dump({"packages": {}, "install_order": []}, f)
            with pytest.raises(LockfileError):
                read_lockfile(path)

    def test_wrong_version_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            with open(path, "w") as f:
                json.dump({"version": 999, "packages": {}, "install_order": []}, f)
            with pytest.raises(LockfileError):
                read_lockfile(path)

    def test_missing_packages_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            with open(path, "w") as f:
                json.dump({"version": 1, "install_order": []}, f)
            with pytest.raises(LockfileError):
                read_lockfile(path)


class TestInstallFromLockfile:
    def test_install_returns_order(self) -> None:
        pool = {
            "app": [_meta("app", "1.0", "lib")],
            "lib": [_meta("lib", "0.5")],
        }
        resolution = resolve_with_preference("app", pool, highest_first())

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            write_lockfile(resolution, "app", path)
            order = install_from_lockfile(path)
            assert order == resolution.install_order
            assert order.index("lib") < order.index("app")


class TestReproducibility:
    def test_same_lockfile_same_result(self) -> None:
        """A lockfile pins exact versions. Re-reading it should
        give the same resolution every time, regardless of what
        the pool contains later."""
        pool_v1 = {
            "app": [_meta("app", "1.0", "lib >= 1.0")],
            "lib": [_meta("lib", "1.0"), _meta("lib", "2.0")],
        }
        resolution_v1 = resolve_with_preference("app", pool_v1, highest_first())
        # With highest_first, lib should be 2.0
        assert resolution_v1.assignment["lib"].version == Version.parse("2.0")

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.json")
            write_lockfile(resolution_v1, "app", path)

            # Pool changes: a new version of lib is added
            pool_v2 = {
                "app": [_meta("app", "1.0", "lib >= 1.0")],
                "lib": [_meta("lib", "1.0"), _meta("lib", "2.0"), _meta("lib", "3.0")],
            }
            # If we re-resolved with highest_first, lib would be 3.0
            resolution_v2 = resolve_with_preference("app", pool_v2, highest_first())
            assert resolution_v2.assignment["lib"].version == Version.parse("3.0")

            # But if we install from the lockfile, we get 2.0 (locked)
            locked = read_lockfile(path)
            assert locked.assignment["lib"].version == Version.parse("2.0")
