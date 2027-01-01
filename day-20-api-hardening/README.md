# Day 20: api_hardening

Hardening the Day 18 HTTP API. No new endpoints and no
resolver changes. The HTTP boundary gets stricter:
every request gets a JSON response, invalid input is
rejected instead of guessed at, and status codes
distinguish whose fault an error is.

That last part is the point. Day 21 adds a resilient
client with retry, and a client can only decide
whether retrying makes sense if the server separates
"your fault" (4xx) from "my fault" (5xx).

## Run

```
python resolver_api.py          # port 8080
python resolver_api.py 9000     # custom port
pytest -v                       # 20 tests
```

Python 3.10+ (uses `dict[str, ...]` and `X | None`).
No third-party dependencies except pytest for tests.

## What was wrong with Day 18

Four problems, all found by reading the handler
against the Day 19 client:

- **A server bug dropped the connection.** `do_POST`
  caught only known exceptions. A JSON body that was a
  list instead of an object raised `AttributeError`
  on `body.get(...)`, the handler died, and the client
  saw "Remote end closed connection without response".
  That looks like a network failure, so a retrying
  client would repeat a request that can never work.

- **Unknown `prefer` silently meant lowest.**
  `highest_first() if prefer == "highest" else
  lowest_first()` turns a typo like `"higest"` into a
  successful lowest-first resolution. No error, wrong
  answer.

- **Wrong methods returned HTML.** `DELETE /health`
  got `BaseHTTPRequestHandler`'s default 501 page,
  breaking the "every response is JSON" assumption
  the Day 19 client is built on.

- **Bodies were read unbounded.** `Content-Length`
  was trusted and the whole body read into memory,
  however large it claimed to be.

## The error contract

Every error response has the same shape:

```
{"error": "human-readable message"}
```

| Status | Meaning | Retry? |
|--------|---------|--------|
| 400 | Bad input: invalid JSON, wrong types, missing fields, unknown `prefer`, unresolvable request | No |
| 404 | Unknown endpoint | No |
| 405 | Wrong method (PUT, DELETE, PATCH, HEAD, OPTIONS) | No |
| 413 | Body larger than `MAX_BODY_BYTES` (1 MB) | No |
| 415 | `Content-Type` is not `application/json` | No |
| 500 | Server bug; details go to stderr only | Maybe |

The 500 message is deliberately generic
(`"internal server error"`). Exception details are
logged server-side, not sent to the client, so file
paths and internals do not leak.

## How it works

### One dispatch funnel

`do_GET` and `do_POST` both call `_dispatch`, which
wraps the real handler:

```python
def _dispatch(self, handler) -> None:
    try:
        handler()
    except HttpError as e:
        self._send_error_json(e.status, e.message)
    except (ValueError, PoolLoadError, ResolutionError,
            CycleError, LockfileError) as e:
        self._send_error_json(400, str(e))
    except BrokenPipeError:
        pass
    except Exception as e:
        sys.stderr.write(f"[api] unhandled error: {e!r}\n")
        self._send_error_json(500, "internal server error")
```

`HttpError` carries its own status code, so
validation code can raise the exact response it
wants from wherever it detects the problem.

### Validation before resolution

`_read_json_body` checks, in order: `Content-Type`,
presence and sanity of `Content-Length`, the size
cap, JSON syntax, and that the result is an object.
Only then do endpoint handlers look at fields, using
`_require_str` and `_parse_preference` so type checks
are not repeated per endpoint.

`pool` and `pool_path` together are now a 400. Day 18
silently preferred `pool`; the Day 19 client already
rejected sending both, so the server now matches.

## Tests

20 tests. The Day 18 tests still pass unchanged in
spirit, which is the regression check: hardening
must not break the happy path.

| Test group | What it verifies |
|------------|------------------|
| Health, Resolve, Diff, Simulate, LoadPool | Day 18 behaviour preserved |
| `test_unknown_prefer_is_400_not_lowest` | Regression test for the silent-lowest bug |
| `test_body_must_be_object` | A JSON list body is a 400, not a dropped connection |
| `test_server_bug_is_500_json` | A forced crash still returns JSON, without leaking internals |
| `test_wrong_method_is_405` | DELETE returns JSON 405, not the default HTML 501 |
| `test_oversized_body_is_413` | Size cap enforced before reading |
| Others | 404, invalid JSON, empty body, 415, non-string `root`, `pool` plus `pool_path` |

Two testing notes:

- The mock-free approach from Day 18 is kept: a real
  server on an ephemeral port, real HTTP requests.
  Broken input is sent with `http.client` because
  `urllib` will not happily send invalid JSON.
- `serve_forever(poll_interval=0.05)` matters.
  With the default 0.5 second poll, each test's
  `shutdown()` waits up to half a second, and 20
  tests took over 10 seconds while doing almost no
  work. With 0.05 they take about a second.

## Implementation notes

- **Versions are canonicalised.** `Version.parse`
  strips trailing zeros, so a pool entry `"2.0"` comes
  back in the assignment as `"2"`. This is Day 03
  behaviour, unchanged here, but the tests assert
  `"2"`, not `"2.0"`.

- **`MAX_BODY_BYTES` is a module global** so tests can
  monkeypatch it down to 10 bytes instead of sending
  a real megabyte.

- **HEAD returns 405 with no body.** `_send_json`
  suppresses the body for HEAD requests, since a HEAD
  response must not carry one even when it is an error.

- **Unknown POST endpoints 404 before reading the
  body.** No point consuming a megabyte to reject it.

## Known limitations

- **`/load-pool?path=...` and `pool_path` read
  arbitrary paths** on the server's filesystem. This
  is a real path traversal hole. Fixing it needs a
  decision about which directory pools may live in,
  so it gets its own day rather than being smuggled
  into this one.

- **Single-threaded.** `HTTPServer`, not
  `ThreadingHTTPServer`. One slow request blocks
  everyone. Fine for a demo, and it keeps the tests
  deterministic.

- **No authentication, no TLS.** Localhost only.

- **The resolver itself is untouched**, including its
  known late-constraint backtracking weakness. This
  day is about the HTTP boundary only.

## What you can extend

- **Path restriction**: serve pools only from one
  configured directory, reject `..` escapes.
- **ThreadingHTTPServer**: handle requests
  concurrently, then think about what shared state
  that exposes.
- **Request IDs**: echo an ID in every response and
  log line, so client and server logs can be matched.
- **Structured logging**: JSON log lines instead of
  the current stderr text.

## Commit message

```
Day 20: api_hardening, error contract, 400/404/405/413/415/500
```
