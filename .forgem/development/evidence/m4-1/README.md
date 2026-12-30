# M4.1 evidence: EVT-01 in-memory event core (local, Linux)

**Scope.** This is local evidence only until the hosted section below is completed. The owner
authorized the M4.0/M4.1 commit and push on 30 December 2026. The M4.1 exit criterion (the six
portable hosted jobs passing on the tested commit) is still open. No EVT-01 criterion is met,
nothing is VERIFIED, and ADR 0003 stays Proposed.

**Data.** All data is test-authored and deterministic. No user-project data was used.

**Host.** Linux 6.12 (Debian 13), x86-64 with 20 logical CPUs, Python 3.13.5 (CPython). Paths
are masked as `$APP`, `$HOME` and `$TMP`.

**Base.** `main` at `3d5b742`, with the uncommitted M4.0 and M4.1 working-tree changes.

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
Python 3.10 only in the hosted matrix.

## Not claimed

- Windows or macOS results
- Hardware
- Persistence, importers, queries or GUI consumers
- That the preliminary numbers meet or replace the provisional M4.3 targets

The shutdown figure with an idle consumer (2000.258 ms) is the 2 s drain bound plus 0.258 ms of
timer overshoot. It is reported as measured.
