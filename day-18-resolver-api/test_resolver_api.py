"""Tests for resolver_api.py (Day 18).

Note: these tests exercise the handler logic indirectly via
the HTTP server. We use a background server thread and
urllib (stdlib) for requests.
"""

import json
import threading
import time
import urllib.request
import urllib.error

import pytest

from resolver_api import (
    ResolverHandler,
    Version,
    main,
)
from http.server import HTTPServer


def _start_server(port: int = 0):
    """Start the API server in a background thread.
    Returns (server, base_url, thread)."""
    server = HTTPServer(("127.0.0.1", port), ResolverHandler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{actual_port}", thread


def _request(base_url: str, path: str, data: dict | None = None):
    """Send a GET (data=None) or POST (data=dict) request.
    Returns (status_code, body_dict)."""
    url = base_url + path
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    else:
        req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


@pytest.fixture
def server():
    s, base, _ = _start_server()
    yield base
    s.shutdown()
    s.server_close()


class TestHealth:
    def test_health(self, server) -> None:
        status, body = _request(server, "/health")
        assert status == 200
        assert body == {"status": "ok"}


class TestResolve:
    def test_resolve_basic(self, server) -> None:
        request = {
            "root": "app",
            "pool": [
                {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
                {"name": "lib", "version": "1.0"},
                {"name": "lib", "version": "2.0"},
            ],
        }
        status, body = _request(server, "/resolve", request)
        assert status == 200
        assert body["install_order"] == ["lib", "app"]
        assert body["assignment"]["lib"]["version"] == "2.0"
        assert body["assignment"]["app"]["version"] == "1.0"

    def test_resolve_lowest(self, server) -> None:
        request = {
            "root": "app",
            "prefer": "lowest",
            "pool": [
                {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
                {"name": "lib", "version": "1.0"},
                {"name": "lib", "version": "2.0"},
            ],
        }
        status, body = _request(server, "/resolve", request)
        assert status == 200
        assert body["assignment"]["lib"]["version"] == "1.0"

    def test_resolve_missing_root(self, server) -> None:
        request = {"root": "nonexistent", "pool": []}
        status, body = _request(server, "/resolve", request)
        assert status == 400
        assert "error" in body


class TestDiff:
    def test_diff_identical(self, server) -> None:
        lock = {
            "version": 1,
            "root": "app",
            "packages": {
                "app": {"version": "1.0", "dependencies": []},
            },
            "install_order": ["app"],
        }
        status, body = _request(server, "/diff", {"old": lock, "new": lock})
        assert status == 200
        assert body["added"] == []
        assert body["removed"] == []
        assert body["changed"] == []

    def test_diff_changed(self, server) -> None:
        old_lock = {
            "version": 1,
            "root": "app",
            "packages": {
                "app": {"version": "1.0", "dependencies": []},
                "lib": {"version": "1.0", "dependencies": []},
            },
            "install_order": ["lib", "app"],
        }
        new_lock = {
            "version": 1,
            "root": "app",
            "packages": {
                "app": {"version": "1.0", "dependencies": []},
                "lib": {"version": "2.0", "dependencies": []},
            },
            "install_order": ["lib", "app"],
        }
        status, body = _request(server, "/diff", {"old": old_lock, "new": new_lock})
        assert status == 200
        assert len(body["changed"]) == 1
        assert body["changed"][0]["name"] == "lib"
        assert body["changed"][0]["kind"] == "upgraded"


class TestSimulate:
    def test_simulate_clean(self, server) -> None:
        lockfile = {
            "version": 1,
            "root": "app",
            "packages": {
                "app": {"version": "1.0", "dependencies": ["lib >= 1.0"]},
                "lib": {"version": "2.0", "dependencies": []},
            },
            "install_order": ["lib", "app"],
        }
        request = {
            "lockfile": lockfile,
            "pool": [
                {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
                {"name": "lib", "version": "2.0"},
            ],
        }
        status, body = _request(server, "/simulate", request)
        assert status == 200
        assert body["is_clean"] is True


class TestLoadPool:
    def test_load_pool_nonexistent(self, server) -> None:
        status, body = _request(server, "/load-pool?path=/nonexistent/path")
        assert status == 400
        assert "error" in body
