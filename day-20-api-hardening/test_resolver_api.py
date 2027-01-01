"""Tests for resolver_api.py (Day 20: API hardening).

The first classes are the Day 18 tests, unchanged in
spirit: hardening must not break the happy path. The
TestHardening class is new and pins down the error
contract: status codes, error shape, and the guarantee
that the server always answers JSON.
"""

import http.client
import json
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer
from urllib.parse import urlparse

import pytest

import resolver_api
from resolver_api import ResolverHandler

def _start_server():
    server = HTTPServer(("127.0.0.1", 0), ResolverHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"

@pytest.fixture
def server():
    s, base = _start_server()
    yield base
    s.shutdown()
    s.server_close()

def _request(base_url, path, data=None, method=None):
    """JSON request. Returns (status, body_dict)."""
    url = base_url + path
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json"},
            method=method or "POST",
        )
    else:
        req = urllib.request.Request(url, method=method or "GET")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def _raw_request(base_url, path, body: bytes,
                 method="POST", content_type="application/json"):
    """Raw request for sending deliberately broken input.
    Returns (status, body_dict)."""
    parsed = urlparse(base_url)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port,
                                      timeout=5)
    headers = {}
    if content_type is not None:
        headers["Content-Type"] = content_type
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    payload = resp.read().decode("utf-8")
    conn.close()
    return resp.status, json.loads(payload)

POOL = [
    {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
    {"name": "lib", "version": "1.0"},
    {"name": "lib", "version": "2.0"},
]

LOCK = {
    "version": 1,
    "root": "app",
    "packages": {
        "app": {"version": "1.0", "dependencies": ["lib >= 1.0"]},
        "lib": {"version": "2.0", "dependencies": []},
    },
    "install_order": ["lib", "app"],
}

class TestHealth:
    def test_health(self, server):
        status, body = _request(server, "/health")
        assert status == 200
        assert body == {"status": "ok"}

class TestResolve:
    def test_resolve_basic(self, server):
        status, body = _request(
            server, "/resolve", {"root": "app", "pool": POOL})
        assert status == 200
        assert body["install_order"] == ["lib", "app"]
        assert body["assignment"]["lib"]["version"] == "2.0"

    def test_resolve_lowest(self, server):
        status, body = _request(
            server, "/resolve",
            {"root": "app", "pool": POOL, "prefer": "lowest"})
        assert status == 200
        assert body["assignment"]["lib"]["version"] == "1.0"

    def test_resolve_missing_root_package(self, server):
        status, body = _request(
            server, "/resolve", {"root": "nonexistent", "pool": []})
        assert status == 400
        assert "error" in body

class TestDiff:
    def test_diff_identical(self, server):
        status, body = _request(
            server, "/diff", {"old": LOCK, "new": LOCK})
        assert status == 200
        assert body == {"added": [], "removed": [], "changed": []}

class TestSimulate:
    def test_simulate_clean(self, server):
        status, body = _request(
            server, "/simulate", {"lockfile": LOCK, "pool": POOL})
        assert status == 200
        assert body["is_clean"] is True

class TestLoadPool:
    def test_load_pool_nonexistent(self, server):
        status, body = _request(server, "/load-pool?path=/nope/nothing")
        assert status == 400
        assert "error" in body

    def test_load_pool_missing_path(self, server):
        status, body = _request(server, "/load-pool")
        assert status == 400
        assert "path" in body["error"]

class TestHardening:
    """The Day 20 error contract."""

    def test_unknown_endpoint_is_404(self, server):
        status, body = _request(server, "/nope")
        assert status == 404
        assert "error" in body

    def test_unknown_post_endpoint_is_404(self, server):
        status, body = _request(server, "/nope", {"a": 1})
        assert status == 404

    def test_wrong_method_is_405(self, server):
        status, body = _raw_request(server, "/health", b"",
                                    method="DELETE")
        assert status == 405
        assert "error" in body

    def test_invalid_json_is_400(self, server):
        status, body = _raw_request(server, "/resolve", b"{not json")
        assert status == 400
        assert "invalid JSON" in body["error"]

    def test_body_must_be_object(self, server):
        # A JSON list used to crash the handler with
        # AttributeError and drop the connection.
        status, body = _raw_request(server, "/resolve", b"[1, 2, 3]")
        assert status == 400
        assert "must be a JSON object" in body["error"]

    def test_empty_body_is_400(self, server):
        status, body = _raw_request(server, "/resolve", b"")
        assert status == 400

    def test_wrong_content_type_is_415(self, server):
        status, body = _raw_request(
            server, "/resolve", b'{"root": "app", "pool": []}',
            content_type="text/plain")
        assert status == 415

    def test_unknown_prefer_is_400_not_lowest(self, server):
        # Regression test: "higest" used to silently mean
        # lowest-first and return a 200.
        status, body = _request(
            server, "/resolve",
            {"root": "app", "pool": POOL, "prefer": "higest"})
        assert status == 400
        assert "prefer" in body["error"]

    def test_root_must_be_string(self, server):
        status, body = _request(
            server, "/resolve", {"root": 42, "pool": POOL})
        assert status == 400
        assert "root" in body["error"]

    def test_pool_and_pool_path_together_is_400(self, server):
        status, body = _request(
            server, "/resolve",
            {"root": "app", "pool": POOL, "pool_path": "/tmp/x"})
        assert status == 400
        assert "only one" in body["error"]

    def test_oversized_body_is_413(self, server, monkeypatch):
        monkeypatch.setattr(resolver_api, "MAX_BODY_BYTES", 10)
        status, body = _request(
            server, "/resolve", {"root": "app", "pool": POOL})
        assert status == 413

    def test_server_bug_is_500_json(self, server, monkeypatch):
        # Force an unexpected exception inside the handler.
        # The client must still get JSON, not a dropped
        # connection, and internals must not leak.
        def boom(*args, **kwargs):
            raise RuntimeError("secret internals")

        monkeypatch.setattr(
            resolver_api, "resolve_with_preference", boom)
        status, body = _request(
            server, "/resolve", {"root": "app", "pool": POOL})
        assert status == 500
        assert body == {"error": "internal server error"}
