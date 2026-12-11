# ENG-01 debugger lifecycle fixture portability

10 December 2026. This milestone changes tests and engineering records. It is
based on `0c9ea3b101dbe3307353b277c6c56af3a8daa4fd`, after Phase 02C acceptance.
The Phase 02C implementation and hosted evidence are unchanged.

## What the module-level skip hid

The earlier module skipped 29 cases on Windows because the fake GDB and server
used POSIX shell wrappers. Individual cases also assumed POSIX signals or
process-group terminology. The replacement invokes the server through the
current Python executable. A test-only `QProcess` subclass translates the
fixture's GDB script into Python argv. Qt still starts and reaps a real debugger
child, handles genuine launch errors and exchanges MI over its real pipes.
`SimulationSession` still launches, owns and stops the server and its helper.
The bystander independently binds and listens on a real loopback socket.

| Original case | Behavior and portable evidence |
|---|---|
| `start_then_stop_while_halted_releases_everything` | Native Qt child, server and helper PIDs, paused state, both GDB and live-channel port reservations, asynchronous stop and disposal. |
| `stop_while_running_interrupts_and_detaches` | Real MI pipes carry interrupt, disconnect and exit in order; detach's late stop is suppressed. |
| `stop_while_waiting_for_the_server_cancels_without_the_timeout` | A silent server and helper start. Stop cancels the pending readiness wait, cleans both and leaves GDB unstarted. |
| `stop_while_planning_never_starts_the_server` | A delayed planner returns after cancellation. No PID file, channel publication or port reservation remains. |
| `start_does_not_block_the_gui_thread_while_planning` | A deliberate planner delay does not delay `start()`. The real children go through shutdown. |
| `repeated_stop_is_idempotent_and_ended_is_emitted_once` | Repeated stop during and after disposal yields one `ended` signal and no surviving children. |
| `stop_before_start_and_start_twice` | Stopping an untouched session disposes it; starting it again is refused without planning. |
| `missing_firmware_or_gdb_starts_nothing` | Missing GDB and firmware each fail before planning. |
| `failed_gdb_start_tears_the_server_down` | An absent executable goes through Qt's real startup failure path; the already-running server and helper are removed. |
| `failed_server_start_reports_its_output` | A server that exits with status 3 before readiness is reported; GDB never launches and the orphaned helper is removed. |
| `server_that_cannot_be_executed` | POSIX reports the subprocess launch error. On Windows, the guarded launcher reports its actual `FileNotFoundError` before exiting. Both release resources without starting GDB. |
| `failed_connection_tears_down` | Fake MI reports connection refusal on an unsupported port. The real processes and port reservations are cleaned up. |
| `server_crash_ends_the_session` | After the debugger halts, a test-owned marker makes the server exit with status 9. The failure propagates and the helper is cleaned up after the leader exits. |
| `gdb_exiting_on_its_own_ends_the_session` | Qt kills the real fake GDB out of band. DebugSession must notice that exit and clean the server tree. |
| `stubborn_server_is_killed_after_the_grace` | Renamed `stop_kills_the_stubborn_server_and_its_helper`. POSIX waits for the fixture's SIGTERM handlers before stopping and exercises escalation. Windows exercises Job Object termination. |
| `gdb_that_ignores_exit_is_killed` | Real GDB child ignores the MI exit request. The Qt deadline must kill it and clean the server. |
| `late_events_do_not_touch_an_ended_session` | After a full start/stop, late MI and worker signals cannot modify a disposed session. |
| `worker_output_after_the_session_ended_never_reaches_it` | A thread sends output after `ended` and again after deleting the Qt object. Both attempts are dropped. |
| `abandon_is_idempotent_detaches_and_still_cleans_up` | Repeated forced close retains one non-daemon cleanup worker, stops the real children and releases the port. |
| `cleanup_failure_after_abandon_is_reported_on_stderr` | Real disposal runs before a deliberate filesystem error; a detached session reports the error on stderr. |
| `process_exit_after_a_forced_close_still_stops_the_server` | A separate Python/Qt application destroys its owner object and exits after calling `abandon()`. The parent checks clean exit and both server PIDs. |
| `rapid_stop_and_restart_use_separate_sessions` | Two actual session generations overlap. The old tree goes away and the new generation retains its port until it stops. |
| `unrelated_processes_and_an_external_server_survive` | A Python bystander and an independent listening process survive. The latter publishes its assigned port after binding and remains connectable. |
| `event_loop_keeps_running_during_a_slow_stop` | A portable 2.2-second GDB quit delay and 4.5-second test timeout exercise Qt responsiveness even on Windows, where server teardown lacks the POSIX grace period. The assertion covers the full interval, including before the first and after the last timer event. |
| `window_stop_button_is_disabled_while_stopping` | A real main window reflects lifecycle state, refuses another start during shutdown and allows a fresh debug session afterward. |
| `window_close_waits_for_the_session_without_blocking[halted]` | Closing while halted prompts once and waits asynchronously for owned resources. |
| `window_close_waits_for_the_session_without_blocking[starting]` | Closing during the silent server's readiness wait cancels start and cleans its tree. |
| `window_close_waits_for_the_session_without_blocking[stopping]` | A second close/stop request waits for the same cleanup. |
| `window_close_gives_up_waiting_but_still_cleans_up` | A short application-close deadline exercises forced detach, real process termination and eventual disposal. |

All 29 cases now select the same test body on each OS. The absence of the old
skip establishes eligibility to run. Acceptance still requires native Windows
results for all 29, including both supported hosted Python versions. The POSIX
signal escalation and Windows Job Object paths are deliberately distinct.

## Linux verification

- Initial fixture port: 29 collected and passed in 18.61 seconds
  (`pytest-initial.txt`). The final fixtures add a helper readiness handshake,
  trigger the server crash after GDB has connected, and assert the GDB PID
  and the live-channel reservation as well as the original resource checks.
- Final focused run: 233 collected, 232 passed, zero failed and one skipped
  in 104.64 seconds (`pytest-focused.txt`). The skip requires native Windows
  Job Objects. All 29 lifecycle cases passed. Real Renode and QEMU firmware
  debugging, repeated sessions and the real GDB breakpoint test also passed.
  Debian 13 x86-64, Python 3.13.5 and Qt 6.12.0. The installed tools are Arm
  GCC 14.2.1, GDB 16.3, Renode 1.17.1 and QEMU 9.2.4.
  The captured logs redact the local repository path.
- Command from `app/`:

  ```sh
  QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -vv -rs -p no:cacheprovider \
    tests/test_debug_lifecycle.py tests/test_gdb_controller.py tests/test_engines.py \
    tests/test_foundation_safety.py tests/test_probe.py tests/test_ui.py \
    tests/test_capability_contracts.py tests/test_capability_ui_cli.py \
    tests/test_real_simulation.py tests/test_breakpoints_real.py
  ```

- `manifest.json` fingerprints the final focused run's source, test files and
  captured logs. The initial log is from the preceding fixture version.
  Independent queue and hash checks run after the manifest is finalized.
- No fixture-revision results are available from native Windows or macOS.
  Phase 02C hosted jobs exercised the earlier fixtures and are historical for
  this test change. No physical debugger or target was used.

## Follow-on lifecycle constraints

- The simulator or debug server and descendants use `SimulationSession` and
  its process group or Windows Job Object. GDB remains a separate Qt process.
  This fixture runs real Qt child lifecycle and MI, without representing a
  vendor GDB executable or any children a vendor executable might start.
- The force-close test exercises a cooperative `abandon()` followed by process
  exit. An abrupt owner termination bypasses that cleanup. A Linux/macOS
  supervisor will need to retain child-tree ownership independently of the GUI
  process. The Windows server Job Object already has kill-on-close semantics.
  The guarded launcher is also used by the health probe, while each operation
  retains its own ownership boundary.
- `Sampler.request_stop()` ends the run at once and the worker closes the
  transport in the background; `stop(wait)` keeps the blocking contract only
  for non-GUI callers. See the `live-sampler-stop` evidence directory for the
  later implementation, GUI-responsiveness measurements and real Renode run.
- The independent listener is a bystander, never attached. External GDB
  attach will need test coverage for disconnect over MI while keeping the
  external endpoint and its ports outside the owned `SimulationSession`.
- Direct MI panel catalog checks remain open. Session artifacts remain CORE-02.
  No production UI changes were needed for the fixture port.
