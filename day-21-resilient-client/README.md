# Day 21 — resilient_client

The client side of the Day 20 error contract. Day 20 made the server distinguish "your fault" (4xx) from "my fault" (5xx). Day 21 uses that distinction: retry 5xx responses and network failures, and never retry a 4xx.

## Run

From this day's folder:

```bash
pip install pytest
pytest -v
```

Requires Python 3.10+ (uses `X | None` and built-in generics like `dict[str, ...]`). No third-party dependencies except pytest.

## How it works

### The retry decision is a pure function

```python
def should_retry(status, error) -> bool:
    if status is not None:
        return 500 <= status < 600
    if isinstance(error, (TimeoutError, socket.timeout)):
        return True
    if isinstance(error, urllib.error.URLError):
        return True
    if isinstance(error, (ConnectionError, OSError)):
        return True
    return False
```

It takes only a status code or an exception, so the policy can be tested without a server. The six `TestShouldRetry` tests do exactly that.

### The retry loop

`ResilientClient.request` tries up to `max_attempts` times. After each failure it asks `should_retry`:

- **Retryable:** sleep `policy.delay(n)`, then try again.
- **Not retryable:** return immediately with the failure.

Backoff is exponential: `base`, `base*2`, `base*4`, ... capped at `backoff_max`. No jitter is added (see limitations).

### The `Response` carries the whole story

`Response.attempts` is a list of `Attempt` records, one per try, holding the status or error and how long was waited afterwards. Tests assert on attempt counts, which is how "a 4xx stops immediately" and "a 5xx retries twice, then gives up" are verified.

### Example

```text
POST /resolve returns 500, then 200

attempt 1: 500  -> should_retry(500) is True
sleep 0.1
attempt 2: 200  -> done, resp.ok is True

resp.attempts == [Attempt(1, 500), Attempt(2, 200)]   (simplified)
```

## Tests

13 tests in total.

| Test group | What it verifies |
|------------|------------------|
| `TestShouldRetry` (6) | 5xx retries; 4xx does not; timeout and `URLError` retry; other errors do not |
| `test_success_first_try` | One attempt, no sleep |
| `test_5xx_then_success` | One retry, then success |
| `test_4xx_stops_immediately` | Exactly one attempt, no sleep |
| `test_exhausts_retries_on_5xx` | 3 attempts, 2 waits, final status 500 |
| `test_backoff_doubles` | `delay(1..4) = base * 2^(n-1)` |
| `test_backoff_is_capped` | Delay never exceeds `backoff_max` |
| `test_post_sends_json` | POST body is sent as JSON and parsed back |

The sleep is injected (`sleep=fake_sleep`), so the tests never actually wait. The server is a real local `HTTPServer` on an ephemeral port that replays a scripted list of responses, the same pattern as Day 20's tests.

## Implementation notes

- **`max_attempts` counts the first try.** `max_attempts=3` means one request plus up to two retries, so at most two sleeps.
- **`HTTPError` is converted inside `_once`.** `urllib.error.HTTPError` is caught and turned into `(status, body)`, so the retry loop sees a status code rather than an exception for any HTTP response. That is what makes 4xx vs 5xx a clean distinction.
- **`URLError` is retryable.** It wraps connection-refused, DNS failure, and connect timeouts. The network may recover, so a retry is reasonable.
- **The exception checks overlap.** `URLError`, `TimeoutError` and `ConnectionError` are all subclasses of `OSError` (and on Python 3.10+, `socket.timeout` is `TimeoutError`), so the final `OSError` check already covers them. The earlier checks document intent.
- **Other statuses are not retried.** `should_retry` returns `False` for any status outside 500-599. `urllib` follows most redirects automatically (301, 302, 303, 307, and 308 from Python 3.11); any 3xx it does not follow arrives as a status and is not retried.
- **The body of a 4xx is kept** on the final `Response`, so the caller can read the server's `{"error": ...}` message.
- **If every attempt raises,** `Response.status` and `Response.body` are `None`; `attempts` shows what happened.

## Known limitations

- **Retrying POST is only safe for idempotent endpoints.** If a request times out or fails after the server has already acted on it, a retry can repeat the side effect. `/resolve` is safe to repeat; a "create order" endpoint would need an idempotency key.
- **A non-JSON error body is not retried.** `_once` parses every response body as JSON. A 502 or 503 from a proxy with an HTML page raises a `ValueError` before `should_retry` sees the status, so it is classified as non-retryable. A more robust `_once` would read the status first and parse the body only on success or for the 4xx error message.
- **The `OSError` check is broad.** It also retries errors that will never succeed, such as TLS certificate failures or a misspelled hostname.
- **No retry on 408 or 429.** These are 4xx codes that real APIs treat as retryable, with `Retry-After` for 429. The Day 20 server never emits them.
- **No circuit breaker.** If the server is down, every call still makes `max_attempts` tries. A real client would back off for a while after repeated failures.
- **No jitter.** The backoff is deterministic. Production clients add jitter so many clients do not retry in lockstep.
- **Only stdlib `urllib`.** `http.client` would give finer control; `urllib` is kept for consistency with Day 19. It does not pool connections, so each request opens a new one.

## What you can extend

- **Circuit breaker:** after N consecutive failures, stop retrying for a cooldown window.
- **Jitter:** for example `delay * random.uniform(0.5, 1.5)`, or "full jitter" (a random delay between 0 and the computed delay).
- **Retry 408 and 429**, honoring `Retry-After`.
- **Robust error bodies:** read the status first, and parse JSON only when it is safe to.
- **Retry budget:** cap total waiting time across a sequence of calls, not just per call.
- **Async version:** `asyncio` with `aiohttp` (third-party), or stdlib `asyncio` running `urllib` in a thread (`asyncio.to_thread`).

## Assumptions

- Day 20's contract holds: 4xx is the client's fault, 5xx is the server's.
- `urllib.request.urlopen` raises `HTTPError` for 4xx/5xx responses and `URLError` for connection-level failures.
- Every response body from the Day 20 server is JSON (see the limitation above for what happens when it is not).
- Python 3.10+.
