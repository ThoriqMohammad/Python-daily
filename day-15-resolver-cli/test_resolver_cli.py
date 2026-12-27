"""Tests for resolver_cli.py (Day 15)."""

import json
import os
import tempfile

import pytest

from resolver_cli import (
    PackageMetadata,
    Resolution,
    Version,
    main,
    write_lockfile,
    _parse_metadata_pool,
)


SAMPLE_POOL = """\
name: app
version: 1.0
depends: lib >= 1.0

name: lib
version: 1.0

name: lib
version: 2.0
"""


def _write_pool(tmp: str, content: str = SAMPLE_POOL) -> str:
    path = os.path.join(tmp, "pool.txt")
    with open(path, "w") as f:
        f.write(content)
    return path


class TestParseMetadataPool:
    def test_parse_simple(self) -> None:
        pool = _parse_metadata_pool(SAMPLE_POOL)
        assert "app" in pool
        assert "lib" in pool
        assert len(pool["app"]) == 1
        assert len(pool["lib"]) == 2
        assert pool["app"][0].version == Version.parse("1.0")

    def test_parse_single_block(self) -> None:
        pool = _parse_metadata_pool("name: foo\nversion: 1.0")
        assert "foo" in pool
        assert len(pool["foo"]) == 1

    def test_parse_empty(self) -> None:
        pool = _parse_metadata_pool("")
        assert pool == {}


class TestResolveCommand:
    def test_resolve_basic(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            rc = main(["resolve", "--root", "app", "--pool", pool_path])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Resolved 2 packages" in out
            assert "app 1.0" in out
            assert "lib 2.0" in out  # highest_first picks 2.0

    def test_resolve_lowest(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            rc = main(["resolve", "--root", "app", "--pool", pool_path,
                       "--prefer", "lowest"])
            assert rc == 0
            out = capsys.readouterr().out
            assert "lib 1.0" in out

    def test_resolve_write_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock_path = os.path.join(tmp, "lock.json")
            rc = main(["resolve", "--root", "app", "--pool", pool_path,
                       "--write-lock", lock_path])
            assert rc == 0
            assert os.path.exists(lock_path)
            with open(lock_path) as f:
                data = json.load(f)
            assert "app" in data["packages"]
            assert "lib" in data["packages"]

    def test_resolve_missing_root(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            rc = main(["resolve", "--root", "nonexistent", "--pool", pool_path])
            assert rc == 1
            err = capsys.readouterr().err
            assert "Resolution failed" in err


class TestDiffCommand:
    def test_diff_identical(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock1 = os.path.join(tmp, "lock1.json")
            lock2 = os.path.join(tmp, "lock2.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock1])
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock2])
            rc = main(["diff", lock1, lock2])
            assert rc == 0
            out = capsys.readouterr().out
            assert "(no changes)" in out

    def test_diff_changed(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Pool with lib 1.0 and 2.0
            pool_path = _write_pool(tmp)
            lock_high = os.path.join(tmp, "lock_high.json")
            lock_low = os.path.join(tmp, "lock_low.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_high, "--prefer", "highest"])
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_low, "--prefer", "lowest"])
            rc = main(["diff", lock_low, lock_high])
            assert rc == 0
            out = capsys.readouterr().out
            # lib goes 1.0 -> 2.0 (upgraded)
            assert "lib" in out
            assert "1.0" in out
            assert "2.0" in out


class TestSimulateCommand:
    def test_simulate_clean(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock_path = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_path])
            capsys.readouterr()  # clear
            rc = main(["simulate", lock_path, pool_path])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Install plan (all available)" in out

    def test_simulate_missing_version(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock_path = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_path])
            capsys.readouterr()

            # Pool without lib 2.0
            pool_without_2 = """\
name: app
version: 1.0
depends: lib >= 1.0

name: lib
version: 1.0
"""
            pool2_path = _write_pool(tmp, pool_without_2)

            rc = main(["simulate", lock_path, pool2_path])
            assert rc == 1  # issues found
            out = capsys.readouterr().out
            assert "Install plan (with issues)" in out
            assert "Missing versions" in out


class TestPinCommand:
    def test_pin_changes_version(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock_path = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_path])
            capsys.readouterr()

            # lib is 2.0; pin it to 1.0
            rc = main(["pin", lock_path, "lib", "1.0"])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Pinned lib" in out

            # Verify the lockfile has lib 1.0
            with open(lock_path) as f:
                data = json.load(f)
            assert data["packages"]["lib"]["version"] == "1.0"

    def test_pin_same_version(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock_path = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_path])
            capsys.readouterr()

            rc = main(["pin", lock_path, "lib", "2.0"])
            assert rc == 0
            out = capsys.readouterr().out
            assert "already at" in out

    def test_pin_unknown_package(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool_path = _write_pool(tmp)
            lock_path = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool_path,
                  "--write-lock", lock_path])
            capsys.readouterr()

            rc = main(["pin", lock_path, "nonexistent", "1.0"])
            assert rc == 1
            err = capsys.readouterr().err
            assert "not in lockfile" in err
