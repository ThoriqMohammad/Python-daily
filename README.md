# Python-daily

One Python module per day, building toward a **dependency resolver**: graphs, topological sort, cycle detection, version constraints, and package metadata parsing. Python tooling for Linux systems work — automation, dependency resolution, and packaging. Companion to [C-daily](https://github.com/ThoriqMohammad/C-daily), which covers systems programming and kernel interfaces.

Unlike a collection of independent scripts, these entries build on each other: Day 2 extends Day 1's graph, Day 3 uses Day 2's sort, and so on. Each day ships a module, a pytest test file, and a README, and the code compounds over the series.

## Purpose

- Practice real Python for Linux and packaging work
- Build one substantial artifact (a working dependency resolver) instead of scattered toys
- Work up through the layers of a resolver: graph, sort, cycles, versions, metadata
- Type hints and docstrings throughout; no third-party dependencies except pytest

## Layers

The series moves through five layers. Each one builds on the previous.

| Layer | What it adds | Typical tools |
|-------|--------------|---------------|
| **Graph** | Nodes, edges, direct-dependency lookup | `dict`, `set`, `dataclasses` |
| **Sort** | Install order (Kahn's algorithm or DFS) | `collections.deque`, recursion |
| **Cycles** | Detect and report the actual cycle path | DFS with a stack, or Kahn's leftover nodes |
| **Versions** | Parse `pkg >= 1.2, < 2.0` and check constraints | tuples, comparison, a hand-written parser |
| **Metadata** | Read `METADATA` / `pyproject.toml`-style files | `tomllib` (3.11+) or a hand-rolled parser |

## Roadmap and progress

The plan is a rough guide. The order may change depending on what each day teaches.

| Day | Module | What it covers | Status |
|-----|--------|----------------|--------|
| 01 | [`depgraph`](day-01-depgraph/) | Graph class, parser for `package: dep1, dep2` | ✅ Done |
| 02 | [`toposort`](day-02-toposort/) | Install order (Kahn's algorithm) and cycle detection (DFS) | ✅ Done |
| 03 | [`versioncore`](day-03-versioncore/) | Version string parsing and comparison | ✅ Done |
| 04 | [`constraints`](day-04-constraints/) | Version constraint parsing and satisfaction | ✅ Done |
| 05 | [`metadata`](day-05-metadata/) | Package metadata parsing and graph integration | ✅ Done |
| 06 | [`resolver`](day-06-resolver/) | Backtracking version resolution satisfying all constraints | ✅ Done |
| 07 | [`better_errors`](day-07-better-errors/) | Conflict reporting with requirer and version context | ✅ Done |
| 08 | [`cycle_detection`](day-08-cycle-detection/) | Pre-pass cycle detection with clear error messages | ✅ Done |
| 09 | [`version_preference`](day-09-version-preference/) | Highest-first and lowest-first preference policies | ✅ Done |
| 10 | [`integration_tests`](day-10-integration-tests/) | End-to-end scenarios combining Days 1-9 | ✅ Done |
| 11 | [`lockfile`](day-11-lockfile/) | Write/read lockfiles for reproducible installs | ✅ Done |
| 12 | [`lockfile_diff`](day-12-lockfile-diff/) | Compare two lockfiles, report added/removed/upgraded/downgraded | ✅ Done |
| 13 | [`version_pin`](day-13-version-pin/) | Force specific versions, strict pins, check_pins | ✅ Done |
| 14 | [`install_simulator`](day-14-install-simulator/) | Dry-run install plan, missing package/version detection | ✅ Done |
| 15 | [`resolver_cli`](day-15-resolver-cli/) | CLI: resolve, diff, simulate, pin | ✅ Done |
| 16 | [`pool_loader`](day-16-pool-loader/) | Load pools from text, JSON, or directory | ✅ Done |
| 17 | [`resolver_cli_v2`](day-17-resolver-cli-v2/) | CLI using pool_loader (text, JSON, directory) | ✅ Done |
| 18 | [`resolver_api`](day-18-resolver-api/) | HTTP API (stdlib http.server, JSON) | ✅ Done |
| 19 | [`http_client`](day-19-http-client/) | Stdlib urllib client for the resolver API | ✅ Done |
| 20 | [`api_hardening`](day-20-api-hardening/) | Error contract: 400/404/405/413/415/500, always JSON | ✅ Done |

## Structure

Each day lives in its own self-contained folder:

```text
Python-daily/
├── README.md
├── run_tests.sh
├── .gitignore
├── day-01-depgraph/
│   ├── depgraph.py
│   ├── test_depgraph.py
│   └── README.md
├── day-02-toposort/
│   ├── toposort.py
│   ├── test_toposort.py
│   └── README.md
└── ...
```

When a day needs an earlier module, that file is copied into the new day's folder and extended there. Every folder can be run and tested on its own, with no `PYTHONPATH` tricks, and each day stays a snapshot of the code at that point.

## Build and test

```bash
pip install pytest
chmod +x run_tests.sh
./run_tests.sh                      # test every day
cd day-01-depgraph && pytest -v     # test a single day
```

Each day's README has its own exact commands. Python 3.9+ is assumed (for built-in generic types like `dict[str, ...]` and `set[str]`); the metadata day may need 3.11+ if it uses `tomllib`.

## Why this exists

Reading about dependency resolvers is not the same as writing one. This repo is the record of building one, a layer at a time, starting from a plain graph class.

## Author

Mohammad Thoriq
https://www.linkedin.com/in/mohammad-thoriq-344a0031a/
