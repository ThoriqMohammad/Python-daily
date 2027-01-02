"""Tests for resilient_client.py (Day 21).

Two layers:

  - TestShouldRetry: the retry decision is a pure function,
    so it is tested directly with no server.
  - TestClient: the client against a real local HTTP server,
    using a stubbed sleep so tests do not actually wait.

The server is the same lightweight HTTPServer pattern used
in Day 20's tests.
"""

import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from resilient_client import (
    Attempt,
    ResilientClient,
    RetryPolicy,
    should_retry,
)


class TestShouldRetry:
    def test_5xx_retries(self):
        assert should_retry(500, None) is True
        assert should_retry(503, None) is True

    def test_4xx_does_not_retry(self):
        assert should_retry(400, None) is False
        assert should_retry(404, None) is False
        assert should_retry(415, None) is False

    def test_2xx_does_not_retry(self):
        assert should_retry(200, None) is False

    def test_timeout_retries(self):
        assert should_retry(None, TimeoutError()) is True

    def test_url_error_retries(self):
        assert should_retry(None, urllib.error.URLError("nope")) is True

    def test_other_exception_does_not_retry(self):
        assert should_retry(None, ValueError("bug")) is False


def _make_handler(responses):
    """Build a handler that replays the given (status, body)
    responses in order, then 200 {"status": "ok"}."""
    queue = list(responses)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _respond(self):
            if queue:
                status, body = queue.pop(0)
            else:
                status, body = 200, {"status": "ok"}
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = _respond
        do_POST = _respond

    return Handler


@pytest.fixture
def make_server():
    servers = []

    def _start(responses):
        server = HTTPServer(("127.0.0.1", 0), _make_handler(responses))
        port = server.server_address[1]
        thread = threading.Thread(
            target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        return f"http://127.0.0.1:{port}"

    yield _start
    for s in servers:
        s.shutdown()
        s.server_close()


def _client(base_url, max_attempts=3):
    waited: list[float] = []

    def fake_sleep(seconds: float) -> None:
        waited.append(seconds)

    client = ResilientClient(
        base_url,
        policy=RetryPolicy(max_attempts=max_attempts,
                           backoff_base=0.01),
        sleep=fake_sleep,
    )
    return client, waited


class TestClient:
    def test_success_first_try(self, make_server):
        base = make_server([(200, {"status": "ok"})])
        client, waited = _client(base)
        resp = client.get("/health")
        assert resp.ok
        assert resp.status == 200
        assert waited == []
        assert len(resp.attempts) == 1

    def test_5xx_then_success(self, make_server):
        base = make_server([(500, {"error": "boom"}),
                            (200, {"status": "ok"})])
        client, waited = _client(base)
        resp = client.get("/health")
        assert resp.ok
        assert resp.status == 200
        assert len(resp.attempts) == 2
        assert len(waited) == 1

    def test_4xx_stops_immediately(self, make_server):
        base = make_server([(400, {"error": "bad input"})])
        client, waited = _client(base)
        resp = client.get("/health")
        assert resp.status == 400
        assert not resp.ok
        assert len(resp.attempts) == 1
        assert waited == []

    def test_exhausts_retries_on_5xx(self, make_server):
        base = make_server([(500, {"error": "a"}),
                            (500, {"error": "b"}),
                            (500, {"error": "c"})])
        client, waited = _client(base, max_attempts=3)
        resp = client.get("/health")
        assert resp.status == 500
        assert len(resp.attempts) == 3
        assert len(waited) == 2

    def test_backoff_doubles(self):
        policy = RetryPolicy(max_attempts=5, backoff_base=0.1,
                             backoff_max=10.0)
        assert policy.delay(1) == pytest.approx(0.1)
        assert policy.delay(2) == pytest.approx(0.2)
        assert policy.delay(3) == pytest.approx(0.4)
        assert policy.delay(4) == pytest.approx(0.8)

    def test_backoff_is_capped(self):
        policy = RetryPolicy(backoff_base=1.0, backoff_max=3.0)
        assert policy.delay(1) == pytest.approx(1.0)
        assert policy.delay(2) == pytest.approx(2.0)
        assert policy.delay(3) == pytest.approx(3.0)
        assert policy.delay(4) == pytest.approx(3.0)

    def test_post_sends_json(self, make_server):
        base = make_server([(200, {"install_order": []})])
        client, _ = _client(base)
        resp = client.post("/resolve", {"root": "app", "pool": []})
        assert resp.status == 200
        assert resp.body == {"install_order": []}
