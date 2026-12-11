# ENG-01 external GDB server attach

10 December 2026. This milestone adds an attach mode: ForgeM debugs through a
GDB server that someone else started (OpenOCD, pyOCD, J-Link, a simulator) and
never starts, stops or signals that server. It is based on `74cd69f`. The
working tree also carries a test-isolation fix (below).

## Design

- Settings: `debug.attach`, `debug.gdb_host` (default `127.0.0.1`) and
  `debug.attach_load` in the project file. In the IDE they are under Project
  Options › Debug / Flash › GDB server, Server host, and "Reset and load the
  program after attaching".
- `forgem/engines/providers.py`: `attach_plan()` accepts only loopback hosts
  (`localhost`, `127.0.0.0/8`, `::1`) and ports 1–65535, and refuses any other
  host or port with an actionable reason. A GDB server can read and write host
  files through GDB's File-I/O protocol, and the address comes from the project
  file, so a remote server must be forwarded to a local port deliberately (for
  example with an SSH tunnel).
- The `ExternalServer` capability provider offers reset only for the OpenOCD
  and pyOCD dialects. It reports live memory as unsupported, and target
  availability stays unknown until GDB connects.
- `forgem/ui/debug_session.py`: attach mode creates no `SimulationSession`, so
  no server process is started, owned or signalled and no port is reserved.
  GDB connects with `-target-select extended-remote` for the OpenOCD and pyOCD
  dialects and plain `remote` otherwise. Without `attach_load`, ForgeM inserts
  breakpoints and reports the current frame. It does not reset, load or run to
  `main`. Stop sends `-target-disconnect`, then `-gdb-exit`. Application close
  kills only GDB.
- `forgem/ui/main_window.py`: "Debug in simulator" now clears `attach`.
  Before this change, a project set to attach would have connected to an
  external server instead of the simulator ForgeM had to start.

## Before

- `before-head.txt`: `tests/test_external_attach.py` against `74cd69f` fails at
  import (`AttachPlan` does not exist).
- `before-simulator-override.txt`: `test_debug_in_simulator_never_attaches`
  with `74cd69f`'s `main_window.py` fails (`attach True != False`).
- `before-order-dependency-head.txt`: at `74cd69f`,
  `test_capability_contracts.py::test_selection_target_changes_and_installed_build_limits_are_honest`
  fails when `test_capability_ui_cli.py` runs first. The process-wide
  `HealthService` cache kept a probe result for `sys.executable` posing as
  QEMU. The full suite hid the failure only through alphabetical order. The new
  autouse fixture `isolated_health_service` in `tests/conftest.py` resets the
  shared service before and after each test, with a bounded shutdown that
  cancels probes. The test's assertions are unchanged.

The local account name in pytest temporary paths is redacted as `<user>`.

## After

- `focused-run.txt`: 229 passed, 0 failed, 0 skipped. Suites: external attach,
  debugger lifecycle, GDB controller, capability contracts and UI/CLI, UI, code
  intelligence (dialog help), live stop, health, owner death and engines.
- `real-attach.txt`: the test starts a real QEMU 9.2.4 outside ForgeM and
  attaches GDB 16.3 to it twice. Each session stops at a breakpoint and reads
  `g_count` (1, then 2). QEMU keeps its PID and port across both sessions and is
  still running afterwards.
- `real-engine.txt`: the real Renode and QEMU firmware-debug workflows and the
  real GDB breakpoint test still pass (16 passed).
- `final-full-run.txt`: the full suite on a scratch export of `74cd69f` plus
  this change. The export has no `docs/audit/` and uses `74cd69f`'s `mkdocs.yml`.
  Result: 1,329 collected, 1,321 passed, 0 failed, 8 skipped. One skip is the
  native Windows Job Object case. The other seven need the built offline site,
  which the export lacked. `docs-tests.txt`: after `scripts/build-docs.sh`, the
  docs, render-stability, queue and docs-controls tests passed 44/44.
- `checks.txt`: strict docs build, UI contracts, Help verification (404
  checks, 0 failures), registry check and `git diff --check`, all passing.
  Post-record validation of the finished manifest runs outside it.
- `project-options-debug-{start,attach}-{dark,light}.png`: the Debug / Flash tab
  in both modes and both themes. In start mode, Server host and "Reset and load
  the program after attaching" are disabled. In attach mode they are enabled.
  "Run to main()" is disabled unless the program is loaded after attaching.
  The new rows take their help from `tips.FIELDS` (label and field tooltip).

Environment: Debian 13 x86-64, Python 3.13.5, Qt 6.12.0, Renode 1.17.1,
xPack QEMU 9.2.4, Arm GCC 14.2.1, GDB 16.3 (`gdb-multiarch`).

## Not verified

- No OpenOCD, pyOCD or J-Link server was attached to and no physical probe or
  board was used. The OpenOCD/pyOCD reset dialect is covered by the MI command
  sequence sent to the portable test server, not by a real probe server.
- Hosted verification on Linux, macOS and Windows is recorded after the
  implementation commit.

`manifest.json` fingerprints the sources, tests and logs above.
