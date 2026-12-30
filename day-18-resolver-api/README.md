# Day 18 — resolver_api

An **HTTP API** for the resolver, using Python's stdlib
`http.server` module. No Flask, no FastAPI — just
`http.server` and `json`. Endpoints: `/health`, `/resolve`,
`/diff`, `/simulate`, `/load-pool`. Makes the resolver
callable from any HTTP client (curl, browsers, other
services).

## Build and run

```
pip install pytest
cd day-18-resolver-api
pytest -v
```

Or from the repo root:

```
./run_tests.sh
```

### Run the server

```
python resolver_api.py          # port 8080
python resolver_api.py 9000     # port 9000
```

Then:

```
curl http://localhost:8080/health
# {"status": "ok"}

curl -X POST http://localhost:8080/resolve \
  -H "Content-Type: application/json" \
  -d '{
    "root": "app",
    "pool": [
      {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
      {"name": "lib", "version": "2.0"}
    ]
  }'
```

## How it works

### The endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Health check, returns `{"status": "ok"}` |
| GET | `/load-pool?path=...` | Load a pool from a file/directory, return summary |
| POST | `/resolve` | Resolve a pool, return install order + assignment |
| POST | `/diff` | Diff two lockfiles |
| POST | `/simulate` | Simulate install from lockfile against pool |

### POST /resolve

Request body:

```json
{
  "root": "app",
  "pool": [
    {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
    {"name": "lib", "version": "1.0"},
    {"name": "lib", "version": "2.0"}
  ],
  "prefer": "highest"
}
```

Response:

```json
{
  "install_order": ["lib", "app"],
  "assignment": {
    "lib": {"version": "2.0", "dependencies": []},
    "app": {"version": "1.0", "dependencies": ["lib >= 1.0"]}
  }
}
```

The `pool` can be either:
- A list of package dicts (as above), or
- A `pool_path` pointing to a file/directory (loaded by
  Day 16's `load_pool`).

### POST /diff

Request body: two lockfile dicts (`old` and `new`).

Response: `{"added": [...], "removed": [...], "changed": [...]}`
— same structure as Day 12's `LockfileDiff`, in JSON.

### POST /simulate

Request body: a `lockfile` dict and a `pool` (list or path).

Response: `{"install_order": [...], "missing_packages": [...],
"missing_versions": [...], "dangling_deps": [...],
"is_clean": bool}`.

### GET /load-pool

Query param `path` — a file or directory path. Loads via
Day 16's `load_pool`. Returns package count, version count,
and a dict of package → version strings.

### Why stdlib http.server?

- **No dependencies.** `http.server` is in the Python
  standard library. No `pip install flask` needed.
- **Simple.** `BaseHTTPRequestHandler` has two methods
  (`do_GET`, `do_POST`) that you override. Routing is a
  simple `if path == ...` chain. For a 5-endpoint API,
  this is 50 lines of routing code.
- **Good enough for a demo.** The server is
  single-threaded (`HTTPServer`, not
  `ThreadingHTTPServer`). One request at a time. For
  a demo, fine; for production, use a real WSGI/ASGI
  server (gunicorn, uvicorn, etc.).

### Why an HTTP API?

- **Language-agnostic.** Any HTTP client (curl, Python,
  JavaScript, Go, ...) can call it. The resolver
  becomes a microservice, not just a Python library.
- **Inspectable.** `curl` is the universal debugger.
  "Let me see what the resolver returns" is one
  command away.
- **Composable.** Other tools can call `/resolve` as
  part of a pipeline. A CI script, a web UI, a Slack
  bot — all can use the API.
- **The CLI (Day 15) is for humans.** The API is for
  programs. Same library, different interfaces.

### Example: full workflow via curl

```bash
# Start the server
python resolver_api.py &
SERVER_PID=$!

# 1. Resolve a pool
curl -s -X POST http://localhost:8080/resolve \
  -H "Content-Type: application/json" \
  -d '{
    "root": "app",
    "pool": [
      {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
      {"name": "lib", "version": "2.0"}
    ]
  }' | python -m json.tool

# 2. Save as a lockfile (the response is a lockfile-compatible dict)
# (In practice, you'd pipe the response to a file.)

# 3. Simulate install
curl -s -X POST http://localhost:8080/simulate \
  -H "Content-Type: application/json" \
  -d '{
    "lockfile": {
      "version": 1,
      "packages": {
        "app": {"version": "1.0", "dependencies": ["lib >= 1.0"]},
        "lib": {"version": "2.0", "dependencies": []}
      },
      "install_order": ["lib", "app"]
    },
    "pool": [
      {"name": "app", "version": "1.0", "depends": ["lib >= 1.0"]},
      {"name": "lib", "version": "2.0"}
    ]
  }' | python -m json.tool

kill $SERVER_PID
```

## Tests

`pytest -v` runs 8 tests across four classes.

| Test | What it verifies |
|------|------------------|
| `test_health` | GET /health returns `{"status": "ok"}` |
| `test_resolve_basic` | POST /resolve with pool list returns install order |
| `test_resolve_lowest` | `prefer: "lowest"` picks lowest version |
| `test_resolve_missing_root` | Missing root → 400 with error |
| `test_diff_identical` | Diff of identical lockfiles → empty |
| `test_diff_changed` | Diff of different lockfiles → change listed |
| `test_simulate_clean` | Simulate with matching pool → `is_clean: true` |
| `test_load_pool_nonexistent` | `/load-pool` with bad path → 400 |

The tests use `threading` to run the server in the
background and `urllib.request` (stdlib) to make
requests. No `requests` library — stdlib only, matching
the "no third-party dependencies" theme.

## Implementation notes

- **`HTTPServer` is single-threaded.** One request at a
  time. A slow `/resolve` blocks other requests.
  Production would use `ThreadingHTTPServer` (also in
  stdlib) or a real WSGI server. For the demo, single-
  threaded is fine (requests are fast, and there's no
  concurrency in the tests).

- **`BaseHTTPRequestHandler` handles HTTP/1.0 by
  default.** Each request opens a new connection. For
  HTTP/1.1 keep-alive, you'd set
  `protocol_version = "HTTP/1.1"` and handle
  `Content-Length` correctly. Not done; HTTP/1.0 is
  simpler and works fine for curl.

- **The handler overrides `log_message`.** By default,
  `BaseHTTPRequestHandler` logs every request to
  stderr. The override logs with a `[api]` prefix.
  For a quieter server, you'd suppress these. For a
  demo, seeing the logs is useful.

- **JSON serialization is `json.dumps(data, indent=2)`.**
  Pretty-printed for readability. For programmatic
  consumption, compact (`separators=(',', ':')`) would
  be smaller. Not a concern for a demo.

- **Error responses are `{"error": "message"}` with
  status 400 (or 404 for unknown paths).** No error
  codes/IDs, no structured error objects. A
  production API might use a richer error format
  (e.g., `{"error": {"code": "...", "message": "..."}}`).
  Not implemented.

- **The `/resolve` endpoint accepts either `pool`
  (list) or `pool_path` (path).** The pool-path
  variant uses Day 16's `load_pool` (text, JSON, or
  directory). The list variant uses
  `load_pool_from_json` (by JSON-serializing the list
  and re-parsing). Both end up as a `pool` dict.

- **`_lockfile_from_dict` is a new helper.** It parses
  a lockfile dict (from a request body) into a
  `Resolution`. It's a simplified version of Day 11's
  `read_lockfile` (which takes a path). Same
  validation logic, different input source.

- **The `/diff` endpoint takes two lockfile dicts.**
  It doesn't read from files. A caller would first
  read a lockfile (via `read_lockfile` or
  `load_pool` or by hand) and pass the dict. For
  file paths, use the CLI (Day 15/17). The API is
  "stateless, take JSON, return JSON".

- **The `/load-pool` endpoint reads from a file path.**
  This is the one endpoint that touches the
  filesystem (besides the optional `pool_path` in
  `/resolve` and `/simulate`). For a security-
  conscious API, you'd restrict paths (e.g., only
  under a configured root). Not implemented.

- **No authentication.** The API has no auth — any
  client can call any endpoint. For a demo on
  localhost, fine. For a production API, you'd need
  auth (API keys, tokens). Not implemented.

- **No CORS headers.** A browser on a different
  origin would be blocked by CORS. For a demo
  (curl, or same-origin), fine. Not implemented.

- **The server binds to `127.0.0.1` (localhost only).**
  Not `0.0.0.0`. So it's only reachable from the
  same machine. For remote access, change to
  `0.0.0.0` (and add auth). Not implemented.

- **`main` takes a port argument** (positional, default
  8080). `python resolver_api.py` → 8080.
  `python resolver_api.py 9000` → 9000. No
  `--port` flag (positional is simpler).

- **No graceful shutdown handling.** `KeyboardInterrupt`
  (Ctrl+C) is caught in `run_server`, which calls
  `server.server_close()` and returns. Clean enough.
  No `SIGTERM` handler. Not implemented.

- **The tests use `urllib.request` (stdlib), not
  `requests`.** This keeps the "no third-party
  dependencies" theme. `urllib` is more verbose
  (need `Request`, `urlopen`, error handling) but
  works everywhere. `requests` would be nicer but
  adds a dependency.

- **`_start_server` uses port 0** (ephemeral) for the
  tests. The OS picks a free port. The base URL is
  constructed from `server.server_address[1]`.
  This avoids port conflicts when running tests in
  parallel (or when port 8080 is in use).

- **`pytest` fixture `server`** starts the server
  before the test, shuts it down after. Each test
  gets a fresh server. `threading.Thread` with
  `daemon=True` ensures the thread doesn't block
  process exit.

- **The `do_POST` handler reads `Content-Length`
  exactly.** If the client sends fewer bytes, `read`
  blocks (or returns partial). If more, the extra
  bytes are discarded (or cause a parse error on the
  next request, for HTTP/1.1 keep-alive). For
  HTTP/1.0 (no keep-alive), this is fine. A
  production server would handle chunked encoding
  and pipelining.

- **No request size limit.** A client could send a
  100 MB body and the server would read it all into
  memory. A production API would cap `Content-Length`
  (e.g., 1 MB). Not implemented.

- **The response's `assignment` dict includes all
  packages (not just the root).** It's the full
  resolution: every package in the transitive
  closure. The `install_order` is the topological
  sort. Both are returned.

## What you can extend

- **`ThreadingHTTPServer`**: use
  `from http.server import ThreadingHTTPServer` for
  concurrent request handling. One-line change.
  Useful for testing with concurrent clients.
- **Auth**: an `Authorization: Bearer <token>`
  header check. Reject requests without a valid
  token. Not implemented.
- **CORS**: add `Access-Control-Allow-Origin: *`
  headers for browser access. Not implemented.
- **Rate limiting**: max N requests per second
  per client IP. Not implemented.
- **Structured errors**: `{"error": {"code":
  "MISSING_ROOT", "message": "..."}}` instead of
  flat strings. Not implemented.
- **`/resolve` with `pool_path` only** (no inline
  pool): a variant for large pools where sending
  the whole pool in the request body is
  impractical. Already supported (the handler
  checks for `pool_path`), but not documented in
  the README examples.
- **`/diff` with `old_path`/`new_path`**: read
  lockfiles from disk instead of passing dicts.
  Not implemented (the CLI does this).
- **`/simulate` with `lockfile_path`/`pool_path`**:
  same idea. Not implemented.
- **OpenAPI/Swagger spec**: a machine-readable
  description of the API. Useful for auto-
  generating clients. Not implemented.
- **A minimal web UI**: a single HTML page that
  calls `/resolve` and displays the install order.
  Not implemented (would need HTML + JS).
- **Async server**: `asyncio` + `aiohttp` (external
  dependency) or `asyncio` with a manual HTTP
  parser (complex). Not implemented.
- **Server-Sent Events / WebSocket**: for
  streaming resolution progress. Overkill for
  a demo. Not implemented.
- **Docker/container packaging**: a Dockerfile
  that runs the API. Not implemented.
- **Health check with version**: `{"status":
  "ok", "version": "1.0"}`. Not implemented.
- **Metrics endpoint**: `/metrics` returning
  Prometheus-format metrics (request count,
  latency). Not implemented.
- **Logging to a file**: the server logs to
  stderr. A `--log-file` flag would redirect.
  Not implemented.
- **Graceful shutdown**: `SIGTERM` handler that
  stops accepting new requests and finishes
  in-flight ones. Not implemented (Ctrl+C works
  via `KeyboardInterrupt`).

## Assumptions to verify

- **The server binds to `127.0.0.1`.** Only
  localhost can connect. If you run
  `python resolver_api.py` and then `curl
  http://localhost:8080/health` from the same
  machine, it works. From another machine, it
  won't. If you need remote access, change the
  bind address to `0.0.0.0` (and add auth).

- **Port 8080 is free.** If another process is
  using 8080, `HTTPServer` raises
  `OSError: [Errno 98] Address already in use`.
  Use a different port: `python resolver_api.py
  9000`. The tests use port 0 (ephemeral), so
  they avoid this.

- **The tests' `urllib.request` calls work.**
  `urllib.request.urlopen` requires a valid
  URL. The fixture provides `http://127.0.0.1:<port>`.
  If the server thread hasn't started yet,
  connection refused. The fixture starts the
  thread before yielding, so the server is
  ready. (There's a tiny race: `serve_forever`
  starts in the thread, but the socket is
  already bound by `HTTPServer.__init__`, so
  connections succeed even before the thread
  calls `serve_forever`.)

- **`json.loads` on the response body.** The
  handler sends JSON with `Content-Type:
  application/json`. The tests decode with
  `json.loads(resp.read().decode("utf-8"))`.
  Works for valid JSON responses. Error
  responses (400) also return JSON (the
  `_send_error_json` method), so the tests can
  parse them too.

- **`urllib.error.HTTPError` for 4xx/5xx.** When
  the server returns 400, `urlopen` raises
  `HTTPError` (not returns a response). The
  tests catch it and parse the body. This is
  standard `urllib` behavior.

- **No keep-alive.** HTTP/1.0 (default for
  `BaseHTTPRequestHandler`) closes the
  connection after each response. The tests
  make one request per `urlopen` call, so
  keep-alive isn't needed. For a client making
  many requests, keep-alive would reduce
  overhead — but HTTP/1.0 is simpler.

- **The server is single-threaded.** One request
  at a time. The tests run sequentially (no
  concurrent clients), so no blocking issues.
  If two tests ran concurrently, one would
  queue behind the other (still correct, just
  slower). `ThreadingHTTPServer` would fix
  this if needed.

- **No request timeouts.** If a client sends
  `Content-Length: 1000000` but only sends
  100 bytes, `read(length)` blocks until the
  remaining bytes arrive (or the connection
  closes). The server would hang. A production
  server would set a socket timeout. Not
  implemented.

- **Python 3.9+.** Uses modern generic type
  syntax. `http.server`, `json`, `urllib.parse`
  are stdlib.

- **`pytest` is installed.** No other third-party
  dependencies (the tests use `urllib.request`,
  not `requests`).

- **No performance claims.** The server handles
  a few requests per second (limited by
  single-threaded handling and Python overhead).
  For a demo, fine. For production, use a real
  WSGI server. No benchmark numbers claimed.

## Commit message

```
Day 18: resolver_api — HTTP API (stdlib http.server, JSON)
```
