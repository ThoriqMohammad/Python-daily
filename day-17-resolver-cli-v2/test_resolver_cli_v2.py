"""Tests for resolver_cli_v2.py (Day 17)."""

import json
import os
import tempfile

import pytest

from resolver_cli_v2 import (
    Version,
    main,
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


def _write_text_pool(tmp: str) -> str:
    path = os.path.join(tmp, "pool.txt")
    with open(path, "w") as f:
        f.write(SAMPLE_POOL)
    return path


def _write_json_pool(tmp: str) -> str:
    data = [
        {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
        {"name": "lib", "version": "1.0"},
        {"name": "lib", "version": "2.0"},
    ]
    path = os.path.join(tmp, "pool.json")
    with open(path, "w") as f:
        json.dump(data, f)
    return path


def _write_pool_dir(tmp: str) -> str:
    d = os.path.join(tmp, "pool")
    os.makedirs(d)
    with open(os.path.join(d, "app.txt"), "w") as f:
        f.write("name: app\nversion: 1.0\ndepends: lib >= 1.0\n")
    with open(os.path.join(d, "lib-1.txt"), "w") as f:
        f.write("name: lib\nversion: 1.0\n")
    with open(os.path.join(d, "lib-2.txt"), "w") as f:
        f.write("name: lib\nversion: 2.0\n")
    return d


class TestLoadPoolCommand:
    def test_load_text(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_text_pool(tmp)
            rc = main(["load-pool", path])
            assert rc == 0
            out = capsys.readouterr().out
            assert "2 packages" in out
            assert "3 versions" in out
            assert "app: 1.0" in out
            assert "lib: 1.0, 2.0" in out

    def test_load_json(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_json_pool(tmp)
            rc = main(["load-pool", path])
            assert rc == 0
            out = capsys.readouterr().out
            assert "2 packages" in out
            assert "3 versions" in out

    def test_load_directory(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = _write_pool_dir(tmp)
            rc = main(["load-pool", d])
            assert rc == 0
            out = capsys.readouterr().out
            assert "2 packages" in out

    def test_load_nonexistent(self, capsys) -> None:
        rc = main(["load-pool", "/nonexistent/path"])
        assert rc == 1
        err = capsys.readouterr().err
        assert "Error loading pool" in err


class TestResolveWithFormats:
    def test_resolve_text(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_text_pool(tmp)
            rc = main(["resolve", "--root", "app", "--pool", path])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Resolved 2 packages" in out
            assert "lib 2.0" in out

    def test_resolve_json(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_json_pool(tmp)
            rc = main(["resolve", "--root", "app", "--pool", path])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Resolved 2 packages" in out

    def test_resolve_directory(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = _write_pool_dir(tmp)
            rc = main(["resolve", "--root", "app", "--pool", d])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Resolved 2 packages" in out


class TestSimulateWithLoader:
    def test_simulate_clean(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool = _write_text_pool(tmp)
            lock = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool,
                  "--write-lock", lock])
            capsys.readouterr()
            rc = main(["simulate", lock, pool])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Install plan (all available)" in out


class TestDiffWithLoader:
    def test_diff_identical(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool = _write_text_pool(tmp)
            lock1 = os.path.join(tmp, "lock1.json")
            lock2 = os.path.join(tmp, "lock2.json")
            main(["resolve", "--root", "app", "--pool", pool,
                  "--write-lock", lock1])
            main(["resolve", "--root", "app", "--pool", pool,
                  "--write-lock", lock2])
            capsys.readouterr()
            rc = main(["diff", lock1, lock2])
            assert rc == 0
            out = capsys.readouterr().out
            assert "(no changes)" in out


class TestPinWithLoader:
    def test_pin_changes_version(self, capsys) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pool = _write_text_pool(tmp)
            lock = os.path.join(tmp, "lock.json")
            main(["resolve", "--root", "app", "--pool", pool,
                  "--write-lock", lock])
            capsys.readouterr()
            rc = main(["pin", lock, "lib", "1.0"])
            assert rc == 0
            out = capsys.readouterr().out
            assert "Pinned lib" in out
