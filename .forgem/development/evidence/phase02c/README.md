# Phase 02C evidence: asynchronous engine health and installed-version negotiation

- **Date:** 2026-12-09 implementation baseline and 2026-12-10 acceptance review (America/New_York).
- **Identity:** uncommitted working tree on parent `139ef9dccae4f967abb9568e2a9dc1504a02c16c`
  (`origin/main`). The parent is not the tested implementation; `manifest.json` binds
  the exact source and test contents (SHA-256, CRLF read as LF).
- **Task:** ENG-01, acceptance line "Asynchronous engine health checks and installed-version
  negotiation through the adapter contract". ENG-01 stays **IMPLEMENTING**.
- **Decision record:** `docs/decisions/0007-engine-health.md`.
- **Host:** Debian 13 x86_64, Python 3.13.5, PySide6/Qt 6.12.0, offscreen Qt platform.
- **Hosted CI:** recorded separately against the exact pushed implementation commit.

## Commit identity note

The Phase 02B records cite implementation `5e0e7be` and evidence commit `eb72529`, with
hosted run `47234565722`. In this clone those two commits are not ancestors of `HEAD`.
`origin/main` holds `1114373` and `139ef9d` instead. Their trees are identical to
`5e0e7be` and `eb72529`, but their author metadata differs, and the reflog shows
`reset: moving to origin/main`. Mapping: `5e0e7be → 1114373`, `eb72529 → 139ef9d`.
GitHub's workflow API reports implementation run `47234565722` on
`5e0e7be1adc550f83757c01a0c1350fb7aaf69da` and evidence run `47237531331` on
`eb72529bd1d18699878cfd7ed8d0542d394d4be8`. Both concluded successfully. The
implementation tree is `b8c8fcc927ec410981c0067d5281d1a1b704f4cc` and the evidence
tree is `89d9f1164c5a746c397b0c07805f4e4d0567f51a`. GitHub attributes the runs to
the original commits. The historical evidence is unchanged.

## Evidence types (kept separate)

| Type | What | Files |
|---|---|---|
| Unit, portable fixtures | Version parsing, compatibility policy, cache, deduplication, cancellation, stale-result rejection, discovery precedence; scripted runners and Python fake executables | `tests/test_versions.py`, `tests/test_health.py`, `tests/test_probe.py`, `tests/test_discovery_precedence.py` |
| Mocked integration | Capability snapshots, server and QEMU catalogs, DebugSession refusal, CLI exit codes, Tool Manager over a scripted slow runner | `tests/test_health_integration.py` (37 of 39 cases) |
| GUI widget | Event-loop responsiveness while a probe is delayed, no emission after close, stale-path drop | `tests/test_health_integration.py`, `tests/test_product_foundation.py` |
| Real tools and engines | Version answers of the installed Arm GCC, GDB, QEMU and Renode; real Renode/QEMU firmware debug workflows | `pytest-real.txt`, `cli-toolchain.txt` |
| Performance | Before/after Tool Manager open, probe counts, cache, delayed probe, timeout, cancel | `performance.json`, `measure_health.py` |
| Documentation | Strict MkDocs build, Help verifier, UI contracts, registry check | `docs-build.txt`, `help-report.txt`, `checks.txt` |

No physical probe, board or optional simulation engine was used. OpenOCD 0.12.0 and
pyOCD 0.13.1 were asked only for their version.

## Real installed tools (this host)

| Tool | Version answer | Compatibility | Runtime features |
|---|---|---|---|
| Arm GCC | 14.2.1 | tested | not negotiated |
| Arm binutils | 2.44 | tested | not negotiated |
| Arm G++ | 14.2.1 | untested version | not negotiated |
| GDB (gdb-multiarch) | 16.3 | tested | negotiated (`-list-features`, architectures) |
| QEMU (xPack, ForgeM-managed) | 9.2.4 | tested | negotiated (`-machine help`) |
| Renode (ForgeM-managed) | 1.17.1 | tested | not negotiated |
| OpenOCD | 0.12.0 | untested version | not negotiated |
| pyOCD | 0.13.1 | untested version | not negotiated |
| make | 4.4.1 | untested version | not negotiated |

"Tested" means ForgeM's real-engine tests ran against that release on Linux x86-64. It is
not a minimum or maximum supported version, and it is not end-to-end proof for every workflow.

## Performance (three runs each, `performance.json`)

- **Tool Manager open, before (parent `139ef9d`):** the constructor ran every version
  query on the GUI thread, 0.493–0.507 s, and the event-loop gap equalled the constructor time.
- **Tool Manager open, after:** constructor 0.072–0.075 s (widget construction only), all
  rows answered after 0.625–0.654 s, worst event-loop gap 0.072–0.075 s.
- **First `check_toolchain`:** 9 tools in 0.288–0.308 s (9 probes, 11 processes).
  A repeat from the cache took 0.0003–0.0005 s with 0 probes. A cached `lookup` took 21–32 µs.
  Filesystem-only discovery took 1.8–5.6 ms.
- **Probe delayed by 1 s:** delivered; worst event-loop gap 0.011 s over 101 timer ticks.
- **0.5 s timeout:** reported UNRESPONSIVE after 0.507–0.508 s; probe process gone.
- **Cancel:** 2–3 ms; result discarded; probe process gone.

## Defect found and fixed in scope

`core/tools.py` read GDB's version with a lazy pattern and showed `14.2` for
`GNU gdb (Arm GNU Toolchain 14.2.Rel1) 16.3`. The Tool Manager now takes the version from
the shared parser (`16.3`). Regression test:
`tests/test_health_integration.py::test_the_tool_list_shows_the_debugger_version_not_the_toolchain_release`.

## Test runs

| Log | Command | Result |
|---|---|---|
| `pytest-full.txt` | `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider` | **1277 collected, 1276 passed, 0 failed, 1 skipped** in 590.22 s. Only skip: native Windows Job Object test (`tests/test_foundation_safety.py:523`). The real Renode/QEMU/GCC/GDB suites ran inside it (no real-tool skips on this host). |
| `pytest-full-intermediate-failed.txt` | same | Earlier run on the same implementation: 1273 passed, **3 failed**, 1 skipped in 604.47 s. Failures: ADR 0007 had no semantic Help icon; `ui/health_model.py` was missing from the UI module inventory; six CURRENT verifications hashed files Phase 02C changed. All three were record or registry gaps, fixed by `forgem/docs_site.py`, `docs/development/ui-module-registry.md` and the registry update; no behaviour change. Kept as evidence. |
| `pytest-real.txt` | `... pytest -q -rs -p no:cacheprovider tests/test_real_simulation.py tests/test_real_toolchain.py tests/test_breakpoints_real.py tests/test_health_integration.py` | **69 passed, 0 skipped** in 72.10 s: real Arm GCC 14.2.1 builds; Renode 1.17.1 and QEMU 9.2.4 sessions with GDB 16.3 (breakpoints, variable and memory reads, execution control, repeated start/stop, cleanup); real version answers. Run before the record fixes above, which touch no code these tests use. |
| `pytest-post-record.txt` | `... pytest -q -rs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_site.py tests/test_docs_controls.py tests/test_design_compliance.py tests/test_gutter_graphs.py tests/test_render_stability.py` | Original run: **55 passed, 1 failed**. The registry referenced the output file before it existed. |
| `pytest-reviewed.txt` | `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/test_discovery_precedence.py tests/test_versions.py tests/test_probe.py tests/test_health.py tests/test_health_integration.py tests/test_tool_manager.py tests/test_capability_contracts.py tests/test_capability_ui_cli.py tests/test_gdb_controller.py tests/test_debug_lifecycle.py tests/test_engines.py tests/test_real_simulation.py tests/test_real_toolchain.py tests/test_breakpoints_real.py tests/test_foundation_safety.py tests/test_architecture.py` | December 10 reviewed implementation: **400 collected, 399 passed, 0 failed, 1 skipped** (native Windows Job Objects), 119.45 s. |
| `docs-acceptance.txt`, `help-acceptance.txt` | Strict MkDocs build and `xvfb-run -a .venv/bin/python scripts/verify_help.py --out <scratch>/help` | December 10 review: docs built, 404 Help checks passed, zero lost replies or renderer terminations. |
| `docs-build.txt` | `scripts/build-docs.sh` | Strict MkDocs build passed. |
| `help-report.txt` | `xvfb-run -a .venv/bin/python scripts/verify_help.py --out <scratch>` | 404 checks, 0 failures, 0 lost replies, 0 renderer terminations. |
| `checks.txt` | UI contracts, `task_queue.py check`, `task_queue.py next 02`, `git diff --check` | All pass; 82 tasks valid, roadmap current. |
| `cli-toolchain.txt`, `cli-engines.txt` | `forgem toolchain --check --redact`, `--json --redact`, `forgem engines` | Exit 0; versions and compatibility as in the table above. |

New tests: 133 (`test_health.py` 39, `test_health_integration.py` 39, `test_versions.py` 29,
`test_discovery_precedence.py` 15, `test_probe.py` 11). Baseline before the phase:
1144 collected. Two real-tool cases in `test_health_integration.py` skip only where
Arm GCC/GDB or Renode/QEMU are absent; they ran here.

## Limitations

- Local Linux only. macOS and Windows are covered by portable tests only once hosted CI
  runs on a commit; that has not happened yet.
- The probe runner uses the Windows guarded launcher and fails closed if ownership
  cannot be established. Native verification is pending.
  The 29 Windows-skipped DebugSession lifecycle tests remain an open ENG-01 line.
- `detect()` is synchronous filesystem work, measured at under 6 ms. The `installed_version`
  property of the managed simulators still reads synchronously; see `docs/development/known-issues.md`.
- pyOCD and Renode `--version` behaviour is locally observed; no official documentation of
  it was found (ADR 0007 lists the sources).

## Recording and validating evidence

`pytest-post-record.txt` preserves the original **1 failed, 55 passed** run. The
registry referenced that output before the test had finished and the file had
been recorded. A later queue-only run passed all 24 tests.

1. Run tests with output captured outside the evidence directory. Registry assertions
   still check the existing records. Leave the new execution log out of the registry
   until the command exits and the result is known.
2. Import the completed log with `record_evidence.py --log NAME=PATH`. This creates
   a new file and refuses to overwrite any existing log. Reference the completed
   artifact in the registry, render the roadmap and finalize `manifest.json`.
3. Independently validate the finalized records with `record_evidence.py --check`,
   `scripts/task_queue.py check` and the queue tests. Keep the post-record validator
   output outside the manifest it just validated. Queue assertions remain unchanged.
4. Record hosted evidence against the immutable tested implementation SHA. A later
   evidence-only commit records the run with its own distinct identity.

## Acceptance review

Tool Manager now begins filesystem discovery in its existing worker and shows a
checking state while it waits. The Qt health model tags each request with a local
generation, so even a queued reply for the same path cannot replace its newer
request. On POSIX probes use the existing unreaped-leader watch and finish cleaning
their process group even when a surviving helper holds no probe pipe. The same
helper-cleanup assertions use native process handles on Windows. The previous full
run describes the December 9 working tree. The focused suite on December 10
collected 414 cases and passed 413 with one native-Windows-only skip, before the
guarded Windows launcher and checking-label adjustments. `pytest-reviewed.txt`
records the follow-up covering both adjustments. Tool Manager's checking state was captured and inspected in
the dark and light themes.
