# Day 21: resilient_client

The client side of the Day 20 error contract. Day 20 made
the server distinguish "your fault" (4xx) from "my fault"
(5xx). Day 21 uses that distinction: retry the 5xx and
network failures, never retry the 4xx.

## Run
pytest -v

Python 3.10+ (uses `X | None` and `dict[str, ...]`).
No third-party dependencies except pytest.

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

Because it takes only a status code or an exception, the
policy is testable with no server at all. The six
TestShouldRetry tests do exactly that.

The retry loop

ResilientClient.request tries up to max_attempts
times. On each failure it consults should_retry:

retryable: sleep policy.delay(n), then try again
not retryable: return immediately with the failure
Backoff is exponential: base, base*2, base*4, ...
capped at backoff_max. No jitter is added (see
limitations).

The Response carries the whole story

Response.attempts is a list of Attempt records, one
per try, with status or error and how long was waited
after it. Tests assert on attempt counts, which is how
"4xx stops immediately" and "5xx retries twice then gives
up" are verified.

A small example

text
POST /resolve returns 500, then 200
attempt 1: 500  -> should_retry(500) is True
sleep 0.1
attempt 2: 200  -> done, resp.ok is True
resp.attempts == [Attempt(1, 500), Attempt(2, 200)]
Tests

13 tests.

Test group	What it verifies
TestShouldRetry (6)	5xx retries; 4xx does not; timeout/URLError retry; other errors do not
test_success_first_try	No sleep, one attempt
test_5xx_then_success	One retry, then success
test_4xx_stops_immediately	Exactly one attempt, no sleep
test_exhausts_retries_on_5xx	3 attempts, 2 waits, final status 500
test_backoff_doubles	delay(1..4) = base * 2^(n-1)
test_backoff_is_capped	delay never exceeds backoff_max
test_post_sends_json	POST body is JSON and parsed back
The sleep is injected (sleep=fake_sleep), so the tests
do not actually wait. The server is a real local
HTTPServer on an ephemeral port that replays a scripted
list of responses — the same pattern as Day 20's tests.

Implementation notes

max_attempts counts the first try. max_attempts=3
means one request plus up to two retries, so there are
at most two sleeps.
urllib.error.HTTPError is caught and converted to
(status, body) inside _once. The retry loop then sees
a status code, not an exception, for any HTTP response —
which is what makes 4xx vs 5xx a clean distinction.
URLError is treated as retryable. It wraps
connection-refused, DNS failure, and timeouts. The network
may recover; a retry is reasonable.
should_retry returns False for a non-2xx, non-5xx
status other than 4xx (e.g. 3xx), which urllib follows
by default anyway.
No jitter. The backoff is deterministic. A production
client would add jitter to avoid synchronized retries
across many clients; that is deliberately out of scope
for a demo.
The body of a failed response is preserved on the
final Response (for 4xx) so the caller can read the
server's {"error": ...} message.
If every attempt raises, Response.status is None
and Response.body is None; attempts shows what
happened.
Known limitations

No circuit breaker. If the server is down, every call
still tries max_attempts times. A real client would
stop trying for a while after repeated failures.
No jitter, as noted above.
No retry on 429. The Day 20 server does not emit it,
but a real API would; should_retry could treat 429 as
retryable with an Retry-After delay.
Only stdlib urllib. http.client would give finer
control; kept for consistency with Day 19.
No connection pooling. Each request opens a new
connection; urllib does not pool.
What you can extend

Circuit breaker: after N consecutive failures, stop
retrying for a cooldown window.
Jitter: delay * random.uniform(0.5, 1.5).
429 handling with Retry-After.
Retry budget: cap total wait time across a sequence
of calls, not just per call.
Async version: asyncio + aiohttp (third-party) or
stdlib asyncio with urllib in a thread.
Assumptions to verify

Day 20's error contract holds: 4xx is client fault,
5xx is server fault. should_retry encodes exactly that.
The server returns JSON for every response, per
Day 20. _once parses the body as JSON; a non-JSON
response would raise and be classified as a non-retryable
error.
urllib.request.urlopen raises HTTPError for 4xx/5xx
and URLError for connection-level failures. This is
stdlib behavior, unchanged since Python 3.
Tests do not actually sleep — sleep is injected.
Python 3.10+ for X | None and built-in generics.
I did not run pytest here; run it in your environment
and check the 13 tests pass.
text

**Suggested commit message:** `Day 21: resilient_client, retry with backoff, 4xx no-retry / 5xx retry`
