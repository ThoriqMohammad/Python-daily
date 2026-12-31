"""Tests for resolver_client.py (Day 19)."""

import json
import sys
import threading
import urllib.request

import pytest

from resolver_client import ResolverClient, ResolverClientError


# --- Minimal mock HTTP server for testing ------------------------

from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse


class _MockHandler(BaseHTTPRequestHandler):
    """Mock server that returns canned responses based on path.
    Imitates the resolver API (Day 18) without the full logic."""

    def log_message(self, format, *args):
        pass  # silence

    def _send(self, status: int, data: dict) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(200, {"status": "ok"})
        elif parsed.path == "/load-pool":
            self._send(200, {
                "package_count": 1,
                "version_count": 1,
                "packages": {"foo": ["1.0"]},
            })
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length)) if length else {}

        if self.path == "/resolve":
            if body.get("root") == "missing":
                self._send(400, {"error": "no versions available"})
                return
            self._send(200, {
                "install_order": ["lib", "app"],
                "assignment": {
                    "lib": {"version": "2.0", "dependencies": []},
                    "app": {"version": "1.0", "dependencies": ["lib >= 1.0"]},
                },
            })
        elif self.path == "/diff":
            self._send(200, {"added": [], "removed": [], "changed": []})
        elif self.path == "/simulate":
            self._send(200, {
                "install_order": [{"name": "app", "version": "1.0"}],
                "missing_packages": [],
                "missing_versions": [],
                "dangling_deps": [],
                "is_clean": True,
            })
        else:
            self._send(404, {"error": "not found"})


def _start_mock():
    server = HTTPServer(("127.0.0.1", 0), _MockHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


@pytest.fixture
def mock_server():
    server, url = _start_mock()
    yield url
    server.shutdown()
    server.server_close()


class TestHealth:
    def test_health(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        assert c.health() == {"status": "ok"}


class TestResolve:
    def test_resolve_basic(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        result = c.resolve("app", pool=[{"name": "app", "version": "1.0"}])
        assert result["install_order"] == ["lib", "app"]
        assert result["assignment"]["lib"]["version"] == "2.0"

    def test_resolve_requires_pool(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        with pytest.raises(ResolverClientError, match="requires"):
            c.resolve("app")

    def test_resolve_rejects_both(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        with pytest.raises(ResolverClientError, match="cannot take both"):
            c.resolve("app", pool=[], pool_path="/x")

    def test_resolve_error_response(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        with pytest.raises(ResolverClientError, match="HTTP 400"):
            c.resolve("missing", pool=[])


class TestDiff:
    def test_diff(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        result = c.diff({"old": 1}, {"new": 2})
        assert result["added"] == []
        assert result["removed"] == []
        assert result["changed"] == []


class TestSimulate:
    def test_simulate(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        result = c.simulate({"lockfile": "dummy"}, pool=[])
        assert result["is_clean"] is True

    def test_simulate_requires_pool(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        with pytest.raises(ResolverClientError, match="requires"):
            c.simulate({"lockfile": "dummy"})


class TestLoadPool:
    def test_load_pool(self, mock_server) -> None:
        c = ResolverClient(mock_server)
        result = c.load_pool("/some/path")
        assert result["package_count"] == 1


class TestNetworkError:
    def test_connection_refused(self) -> None:
        # Port 1 is reserved and won't have a server
        c = ResolverClient("http://127.0.0.1:1", timeout=1.0)
        with pytest.raises(ResolverClientError, match="Request failed"):
            c.health()
