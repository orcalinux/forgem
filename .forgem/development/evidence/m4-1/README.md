# M4.1 evidence: EVT-01 in-memory event core (local, Linux)

**Scope.** M4.1 passed hosted acceptance on `c9b9971` in run `52757385220`: all six portable
jobs, offline documentation and the pinned Ubuntu real-engine regression passed. EVT-01 remains
IMPLEMENTING because M4.2 through M4.5 remain, and ADR 0003 stays Proposed.

**Data.** All data is test-authored and deterministic. No user-project data was used.

**Host.** Linux 6.12 (Debian 13), x86-64 with 20 logical CPUs, Python 3.13.5 (CPython). Paths
are masked as `$APP`, `$HOME` and `$TMP`.

**Implementation.** Commit `c9b99717b9fef6743083ff88c3068e1d01492a08`, based on `3d5b742`.

| File | What it shows |
|---|---|
| `pytest-events.txt` | 120 passed: the five event suites (116) and the unchanged `test_architecture.py` (4) |
| `pytest-events-repeat20.txt` | All five event suites (116 tests) passed in 20 of 20 consecutive runs |
| `pytest-full.txt` | Full local suite (`QT_QPA_PLATFORM=offscreen`): 1832 passed, 3 skipped, in 16 min 43 s |
| `ui-contracts.txt` | `scripts/check_ui_contracts.py`: no unreviewed patterns, and the module inventory is complete |
| `mkdocs-strict.txt` | `mkdocs build --strict` (anchor validation at warn, so warnings fail) succeeded |
| `task_queue.txt` | `scripts/task_queue.py check`: 82 tasks valid, roadmap current |
| `py310-smoke.txt` | Python 3.10 import and round-trip smoke check (see below) |
| `bench-event-core.json` | Preliminary in-memory measurements, written by `scripts/bench_event_core.py`. This is **not** the M4.3 storage benchmark |

## Hosted acceptance

See `../ci-52757385220/README.md` for the complete run record and sanitized job results.

| Job family | Result |
|---|---|
| Ubuntu Python 3.10 and 3.12 | 1765 passed, 70 skipped on each |
| macOS Python 3.10 and 3.12 | 1753 passed, 82 skipped on each |
| Windows Python 3.10 and 3.12 | 1626 passed, 209 skipped on each |
| Offline documentation | 12 passed |
| Pinned Ubuntu real engines | 95 passed, 6 skipped |

The M4.1 exit criterion is met on the exact implementation commit. The portable jobs are native
Python test runs on their named operating systems, but they are not native Windows or macOS
engine verification. The real-engine job is Ubuntu only and tests the existing engines, not an
event-core integration.

## Engineering acceptance checks

`tests/test_events_resources.py` contributes 12 of the 116 event tests. It proves that mutable
producer buffers are copied into immutable owned bytes, oversized buffers are refused before a
copy, consumers share read-only items, accounted bytes cover queued retention for metadata-heavy,
nested, span and columnar workloads, and take/evict/close release queued memory. Shutdown checks
cover eight concurrent close callers, a blocked writer and reader, re-entrant cancellation
callbacks and zero-drain close.

## Skips in the full suite (genuine environment limits)

- `tests/test_foundation_safety.py:580`: requires native Windows Job Objects.
- `tests/test_real_golden.py:149` and `tests/test_real_renode_capture.py:80`: the official Renode
  trace reader's test dependency is absent on this host.

A skip is not a pass.

## Real-engine regression (part of the full suite)

`tests/test_real_*.py` collected 47 tests: **45 passed and 2 skipped** (the skips listed above).
They ran against locally installed managed Renode 1.17.1 and xPack QEMU 9.2.4-1, with Arm GCC
14.2.1 and GDB 16.3 (Debian `gdb-multiarch`).

These tests exercise the existing engines, records, golden workflows and FreeRTOS. They show that
M4.1 changed none of them. They are **not** real-engine evidence for the event core, which no
engine uses yet (EVT-AC10 and EVT-AC30 are for M4.2 and M4.5).

## Python 3.10

`py310-smoke.txt`: under CPython 3.10.22 (`-I`, without pytest), the whole public API imported.
A lossless session round trip of 100 events delivered 100 items and one `StreamEnd`, and the
stream counters balanced with `persisted` set to `None`. The event-core test files run under
Python 3.10 in the hosted matrix as well.

## Not claimed

- Native Windows or macOS engine results (the portable Python jobs did pass on both systems)
- Hardware
- Persistence, importers, queries or GUI consumers
- That the preliminary numbers meet or replace the provisional M4.3 targets

The shutdown figure with an idle consumer (2000.258 ms) is the 2 s drain bound plus 0.258 ms of
timer overshoot. It is reported as measured.
