"""Tests for pool_loader.py (Day 16)."""

import json
import os
import tempfile

import pytest

from pool_loader import (
    LoadedPool,
    PackageMetadata,
    PoolLoadError,
    Version,
    format_pool_summary,
    load_pool,
    load_pool_from_directory,
    load_pool_from_json,
    load_pool_from_text,
)


TEXT_POOL = """\
name: app
version: 1.0
depends: lib >= 1.0

name: lib
version: 1.0

name: lib
version: 2.0
"""


class TestLoadFromText:
    def test_simple(self) -> None:
        loaded = load_pool_from_text(TEXT_POOL)
        assert loaded.package_count == 2
        assert loaded.version_count == 3
        assert "app" in loaded.pool
        assert "lib" in loaded.pool
        assert len(loaded.pool["lib"]) == 2

    def test_empty(self) -> None:
        loaded = load_pool_from_text("")
        assert loaded.package_count == 0
        assert loaded.version_count == 0

    def test_duplicate_version(self) -> None:
        text = """\
name: foo
version: 1.0

name: foo
version: 1.0
"""
        with pytest.raises(PoolLoadError, match="duplicate"):
            load_pool_from_text(text)

    def test_invalid_metadata(self) -> None:
        text = "name: foo\n"  # missing version
        with pytest.raises(PoolLoadError):
            load_pool_from_text(text)


class TestLoadFromJson:
    def test_simple(self) -> None:
        data = [
            {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
            {"name": "lib", "version": "2.0"},
        ]
        loaded = load_pool_from_json(json.dumps(data))
        assert loaded.package_count == 2
        assert loaded.version_count == 2
        app = loaded.pool["app"][0]
        assert app.version == Version.parse("1.0")
        assert len(app.dependencies) == 1

    def test_empty_list(self) -> None:
        loaded = load_pool_from_json("[]")
        assert loaded.package_count == 0

    def test_invalid_json(self) -> None:
        with pytest.raises(PoolLoadError):
            load_pool_from_json("not json {")

    def test_not_a_list(self) -> None:
        with pytest.raises(PoolLoadError, match="expected JSON list"):
            load_pool_from_json('{"name": "foo"}')

    def test_missing_name(self) -> None:
        with pytest.raises(PoolLoadError, match="missing 'name'"):
            load_pool_from_json('[{"version": "1.0"}]')

    def test_missing_version(self) -> None:
        with pytest.raises(PoolLoadError, match="missing 'version'"):
            load_pool_from_json('[{"name": "foo"}]')

    def test_invalid_version(self) -> None:
        with pytest.raises(PoolLoadError, match="invalid version"):
            load_pool_from_json('[{"name": "foo", "version": "not-a-version"}]')

    def test_invalid_depends(self) -> None:
        data = [{"name": "foo", "version": "1.0", "depends": "not a list"}]
        with pytest.raises(PoolLoadError, match="'depends' must be a list"):
            load_pool_from_json(json.dumps(data))

    def test_extra_fields_ignored(self) -> None:
        data = [{"name": "foo", "version": "1.0",
                 "description": "a foo", "homepage": "https://example.com"}]
        loaded = load_pool_from_json(json.dumps(data))
        assert "foo" in loaded.pool


class TestLoadFromDirectory:
    def test_simple(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "app.txt"), "w") as f:
                f.write("name: app\nversion: 1.0\ndepends: lib >= 1.0\n")
            with open(os.path.join(tmp, "lib-1.txt"), "w") as f:
                f.write("name: lib\nversion: 1.0\n")
            with open(os.path.join(tmp, "lib-2.txt"), "w") as f:
                f.write("name: lib\nversion: 2.0\n")

            loaded = load_pool_from_directory(tmp)
            assert loaded.package_count == 2
            assert loaded.version_count == 3

    def test_ignores_other_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "foo.txt"), "w") as f:
                f.write("name: foo\nversion: 1.0\n")
            with open(os.path.join(tmp, "README"), "w") as f:
                f.write("this is a readme, not metadata\n")

            loaded = load_pool_from_directory(tmp)
            assert loaded.package_count == 1
            assert "foo" in loaded.pool

    def test_not_a_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fpath = os.path.join(tmp, "file.txt")
            with open(fpath, "w") as f:
                f.write("name: foo\nversion: 1.0\n")
            with pytest.raises(PoolLoadError, match="not a directory"):
                load_pool_from_directory(fpath)


class TestLoadPoolAutoDetect:
    def test_load_text_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "pool.txt")
            with open(path, "w") as f:
                f.write(TEXT_POOL)
            loaded = load_pool(path)
            assert loaded.package_count == 2
            assert loaded.version_count == 3

    def test_load_json_file(self) -> None:
        data = [
            {"name": "app", "version": "1.0"},
            {"name": "lib", "version": "2.0"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "pool.json")
            with open(path, "w") as f:
                json.dump(data, f)
            loaded = load_pool(path)
            assert loaded.package_count == 2

    def test_load_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "foo.txt"), "w") as f:
                f.write("name: foo\nversion: 1.0\n")
            loaded = load_pool(tmp)
            assert loaded.package_count == 1

    def test_nonexistent_path(self) -> None:
        with pytest.raises(PoolLoadError):
            load_pool("/nonexistent/path/does/not/exist")


class TestFormatSummary:
    def test_summary_output(self) -> None:
        loaded = load_pool_from_text(TEXT_POOL)
        output = format_pool_summary(loaded)
        assert "2 packages" in output
        assert "3 versions" in output
        assert "app: 1.0" in output
        assert "lib: 1.0, 2.0" in output
