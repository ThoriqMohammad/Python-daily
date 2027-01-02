"""Day 21: resilient_client.

Day 19 added a stdlib urllib client for the Day 18/20
resolver API. Day 20 hardened the server and defined an
error contract: 4xx is the client's fault, 5xx is the
server's. Day 21 is the client side of that contract: a
client that knows which failures are worth retrying.

What "resilient" means here:

    - Retry on transient failures: 5xx, timeouts, and
      connection errors. These are the server's fault or
      the network's; trying again can succeed.
    - Do not retry on 4xx. Bad input will be bad input
      forever; retrying just wastes time and hammers a
      server that already said no.
    - Backoff between attempts. Fixed exponential by
      default (base, base*2, base*4, ...), with an
      optional cap. No jitter is added here; a real
      production client would add jitter to avoid
      synchronized retries.
    - Every attempt is bounded by a timeout.

The retry decision is a pure function, `should_retry`,
so the policy is testable without a server.

Run tests:

    pytest -v
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable


# --- retry policy -------------------------------------------------


@dataclass(frozen=True)
class RetryPolicy:
    """How many times to retry, and how long to wait between
    attempts.

    max_attempts counts the first try, so max_attempts=3
    means one initial request plus up to two retries.
    backoff_base is the wait after the first failure in
    seconds; it doubles each subsequent retry, capped at
    backoff_max.
    """

    max_attempts: int = 3
    backoff_base: float = 0.1
    backoff_max: float = 2.0
    timeout: float = 5.0

    def delay(self, attempt: int) -> float:
        """Seconds to wait after the given 1-based attempt."""
        d = self.backoff_base * (2 ** (attempt - 1))
        return min(d, self.backoff_max)


def should_retry(status: int | None, error: Exception | None) -> bool:
    """Return True if a failed request is worth retrying.

    status is the HTTP status if a response was received,
    else None. error is the exception if the request did
    not produce a response, else None.

    Policy:
      - 5xx: retry (server fault, may be transient)
      - 4xx: do not retry (client fault, will not change)
      - timeout / connection error: retry
      - anything else: do not retry
    """
    if status is not None:
        return 500 <= status < 600
    if isinstance(error, (TimeoutError, socket.timeout)):
        return True
    if isinstance(error, urllib.error.URLError):
        # URLError wraps connection refused, DNS failure,
        # and timeouts. Retry: the network may recover.
        return True
    if isinstance(error, (ConnectionError, OSError)):
        return True
    return False


# --- client -------------------------------------------------------


@dataclass
class Attempt:
    """One attempt's outcome, for logging and tests."""

    number: int
    status: int | None = None
    error: Exception | None = None
    waited: float = 0.0


@dataclass
class Response:
    """The final outcome after retries are exhausted or a
    response is accepted."""

    status: int | None
    body: dict[str, Any] | None
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300


class ResilientClient:
    """HTTP client with retry for the resolver API."""

    def __init__(
        self,
        base_url: str,
        policy: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.policy = policy or RetryPolicy()
        self._sleep = sleep

    def request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
    ) -> Response:
        """Send a request, retrying per the policy.

        Returns the final Response. If every attempt fails,
        Response.status is None and Response.body is None.
        """
        attempts: list[Attempt] = []
        last_status: int | None = None
        last_error: Exception | None = None

        for n in range(1, self.policy.max_attempts + 1):
            attempt = Attempt(number=n)
            try:
                status, body = self._once(method, path, data)
                attempt.status = status
                last_status, last_error = status, None
                attempts.append(attempt)
                if 200 <= status < 300:
                    return Response(status=status, body=body,
                                    attempts=attempts)
                if not should_retry(status, None):
                    return Response(status=status, body=body,
                                    attempts=attempts)
            except Exception as e:  # noqa: BLE001 - classify below
                attempt.error = e
                last_status, last_error = None, e
                attempts.append(attempt)
                if not should_retry(None, e):
                    return Response(status=None, body=None,
                                    attempts=attempts)

            if n < self.policy.max_attempts:
                wait = self.policy.delay(n)
                attempt.waited = wait
                self._sleep(wait)

        return Response(status=last_status, body=None,
                        attempts=attempts)

    def _once(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None,
    ) -> tuple[int, dict[str, Any]]:
        url = self.base_url + path
        headers = {}
        body: bytes | None = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(
                req, timeout=self.policy.timeout
            ) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"error": raw}
            return e.code, payload

    # -- convenience methods -----------------------------------

    def get(self, path: str) -> Response:
        return self.request("GET", path)

    def post(self, path: str, data: dict[str, Any]) -> Response:
        return self.request("POST", path, data)
