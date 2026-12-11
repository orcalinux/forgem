# ENG-01 discovery ownership: guardian-owned probes and asynchronous tool discovery

11 December 2026. Local Debian 13 x86-64, Python 3.13.5, Qt 6.12.0.
Implementation and tests are identified by their normalized SHA-256 hashes on
parent `29acd21006dae4d70ba824bf3b29692dc40e76d3`. All recorded executions used an isolated export
of the reviewed working tree, with tracked MkDocs configuration and without the
user-owned `docs/audit/` directory. The strict offline site was built inside the export
before the full suite ran, so the documentation-site tests executed instead of skipping.

## What changed

- **POSIX probes are guardian-owned.** `forgem/core/probe.py` launches POSIX version
  probes through `engines/guardian.guarded_command` with an owner pipe and a status pipe.
  Missing, non-file and non-executable paths are refused before anything starts. Windows
  probes keep the kill-on-close Job Object path. See ADR 0007, "Probe ownership after
  abrupt owner death".
- **Tool discovery is off the GUI thread.** `ToolchainDiscovery` (`forgem/ui/health_model.py`)
  serves the main window, the start page, Diagnostics and the standalone About window.
  Actions that need resolved paths wait for a fresh answer without blocking. See ADR 0007,
  "Asynchronous discovery in the window and About".
- **A stop can no longer tear a live sample.** Found by full run 3. Since `ef77adc`, a
  stop that arrived between two traces of the same tick recorded the tick for the first
  trace only. `forgem/debug/live.py` now reads every trace and then commits the whole tick
  under one lock, or drops it if a stop arrived.

## Executions

| Execution | Result |
|---|---|
| Owner-death probe case on the parent implementation | 1 failed (`probe-owner-death-before.txt`) |
| Asynchronous discovery tests on parent `29acd21` | 2 failed: window construction waited 1.13 s, About 0.82 s (`async-discovery-before.txt`) |
| Torn-tick regression before the sampler fix | 1 failed: 5 samples against 4 (`sampler-torn-tick-before.txt`) |
| Full run 1 (before test updates) | 10 failed, 1335 passed, 1 skipped |
| Full run 2 (before STALE marking) | 1 failed, 1355 passed, 1 skipped |
| Full run 3 (export, no built site) | 1 failed, 1348 passed, 8 skipped: torn live sample |
| Focused discovery, probe, health, version and sampler tests | 182 passed in 30.17s |
| Real-tool and debugger group, before the sampler fix | 130 passed in 74.86s (0:01:14) |
| Real-tool and debugger group, after the fix | 130 passed in 74.86s, then 130 passed in 75.19s (0:01:15) with durations |
| Full reviewed tree | 1357 passed, 1 skipped in 662.30s (0:11:02) |
| Strict offline documentation | built without warnings |
| Help verifier | 404 checks, 0 failures |
| UI contracts, `git diff --check` | clean |

Every failed or superseded log is retained. Run 1 failed because existing tests assumed
synchronous discovery. They now wait for the asynchronous continuation, and no assertion was
removed. Run 2 failed because the registry still bound changed files to earlier runs as
CURRENT. Those entries are now STALE. Run 3 found the torn live sample described above.
The two after-fix real-tool runs reported the same 74.86 s as the earlier run by coincidence.
Both logs were written after the fix, and the recorded run includes per-test durations.

The local skip requires native Windows Job Objects. The real-tool group uses real Renode
1.17.1, QEMU 9.2.4, Arm GCC 14.2.1 and GDB 16.3 (Debian) alongside debugger contract and
widget tests. No Renode, QEMU or GDB process remained after it. No physical probe, board
or flash operation was used. Hosted runners have no real engines and verify fixture
behavior separately.

## Measurements

`probe-overhead.json` contains medians of seven version probes per installed tool, before
and after guardian ownership, run on worker threads.

| Tool | Before (ms) | After (ms) |
|---|---|---|
| Arm GCC | 21.1 | 22.7 |
| GDB | 81.5 | 100.5 |
| QEMU | 21.1 | 26.2 |
| Renode | 61.4 | 71.1 |
| OpenOCD | 21.0 | 24.3 |
| pyOCD | 322.8 | 351.7 |

Results are cached per installation, so this cost is paid once per discovery and refresh.
`tests/test_tool_discovery_async.py` holds discovery for 0.8 s and requires the GUI event
loop to keep ticking, with a worst gap under 0.25 s, while the window is constructed.

## Renders

Six 1× offscreen captures of the production main window in both Cobalt themes:
`checking-*.png` show the start page while discovery runs (neutral "○" pills, "Finding
tools…" in the status bar), and `status-checking-*` / `status-found-*` show the status bar
before and after the answer. The status bar keeps its geometry when the answer arrives.

## Residual

The Tool Manager's install offer still calls `shutil.which` for `apt-get`, `dpkg` and
`pkexec` on the GUI thread (`docs/development/known-issues.md`). These are PATH lookups,
not tool executions. CLI discovery stays synchronous by design. `installed_version` has
no GUI caller.

## Commands

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rfs -p no:cacheprovider
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rfs -p no:cacheprovider tests/test_tool_discovery_async.py tests/test_probe.py tests/test_owner_death.py tests/test_health.py tests/test_health_integration.py tests/test_versions.py tests/test_discovery_precedence.py tests/test_live.py tests/test_live_stop.py
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rfs -p no:cacheprovider --durations=8 tests/test_real_simulation.py tests/test_breakpoints_real.py tests/test_disassembly.py tests/test_debugger_variables.py tests/test_external_attach.py
FORGEM_DOCS_ENV=<docs-env> bash scripts/build-docs.sh
xvfb-run -a -s '-screen 0 1600x1000x24' .venv/bin/python scripts/verify_help.py --out <dir>
.venv/bin/python scripts/check_ui_contracts.py
git diff --check
```

## Recording and validating evidence

Test executions above finished before this README and `manifest.json` were written. No
test that produced a log here depends on these files. After the manifest is written,
`python3 scripts/task_queue.py check` and `tests/test_task_queue.py` run as a separate
post-record validation step. Their output is not part of the manifest.

## Changed source and tests

- `forgem/core/probe.py`
- `forgem/debug/live.py`
- `forgem/ui/about.py`
- `forgem/ui/diagnostics.py`
- `forgem/ui/health_model.py`
- `forgem/ui/main_window.py`
- `forgem/ui/start_page.py`
- `forgem/ui/themes.py`
- `tests/test_architecture.py`
- `tests/test_debug_lifecycle.py`
- `tests/test_external_attach.py`
- `tests/test_live.py`
- `tests/test_owner_death.py`
- `tests/test_tool_discovery_async.py`
- `tests/test_ui.py`
- `tests/test_workflows.py`
