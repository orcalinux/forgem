# 0005 The IDE debug session runs on the shared session lifecycle

**Status:** Accepted · **Checked by:** `tests/test_debug_lifecycle.py`, `tests/test_engines.py`, `tests/test_real_simulation.py`

## Context

The recovery audit (2026-12-02) found two lifecycles for the same thing.
`SimulationSession` (ADR 0002) owned engine processes for the CLI, with a state
machine, process-group and Job Object ownership, port reservation and work-folder
deletion. The IDE's `forgem.ui.debug_session.DebugSession` started the same GDB
servers itself with a `QProcess`. It kept its own state strings (`idle`, `starting`,
`running`, `stopped`, `ended`), reserved and released ports itself and signalled the
process group itself. Three of its waits ran on the Qt GUI thread:

* `server.waitForStarted(5000)` and the synchronous `plan_simulation` in `start()`.
  For Renode, planning can probe the private network for up to 15 s.
* `gdb.waitForFinished(1500)` and up to two `server.waitForFinished(1500)` in `stop()`.
  `closeEvent` called `stop()` too, so closing the window could freeze it for 4.5 s or more.

`QProcess` also reaps the server as soon as it exits. That reopens the FND-03 race,
where the group ID can be reused before its helpers are signalled. On Windows the
server ran outside any Job Object.

## Decision

* `DebugSession` is the single lifecycle owner of one debug session. Its
  `machine` is a `SessionStateMachine` with the shared states (CREATED …
  DISPOSED), and `lifecycle` exposes the current one. The `state` string the
  panels read comes from `lifecycle`: CONFIGURING/STARTING → `starting`,
  PAUSED → `stopped` (target halted), RUNNING → `running`,
  STOPPING/FAILED → `stopping`, STOPPED/DISPOSED → `ended`. The new `stopping`
  value tells the panels that cleanup is in progress.
* The GDB server, whether a simulator or OpenOCD/pyOCD for a probe, runs in a
  `SimulationSession`. It owns the process group or Job Object, the reserved
  ports and the plan's work folder. A probe server gets a `SimPlan` with backend
  `openocd` or `pyocd`, its GDB port and the "listening" pattern.
* GDB stays a `QProcess`: its MI traffic is event-driven and never blocks.
* Everything that blocks runs on a worker thread: planning, starting the server
  and waiting until it is ready (with cancellation), and stopping and disposing
  the server. Workers report back only through queued signals. Widgets are never
  touched off the GUI thread. A queued event is applied only to its own session,
  never to a newer one.
* `stop()` returns at once and is idempotent. It interrupts and detaches GDB,
  asks it to exit and kills it 1.5 s later if it has not. Then a worker disposes
  the server (grace 1.5 s, then SIGKILL to the group). `ended` is emitted when
  every owned resource is gone.
* `SimulationSession` gains `cancel()`, which aborts a start before the process
  exists or during the ready wait. It also gains `start(require_ready=False)`: a
  probe server that never prints "listening" is still tried, as before.
  `dispose(grace)` takes the shutdown grace.
* The shared transition table gains CONFIGURING → STOPPING: stopping a session
  while it is still planning is a cancellation, not a failure.
* Closing the window during a session asks about unsaved files once, starts the
  asynchronous stop and closes when the session has ended. A 20 s guard closes
  the window anyway; the dispose worker is a non-daemon thread, so the process
  still waits for the bounded server cleanup before it exits.
* A session is *detached* once it has ended or was abandoned (the 20 s guard).
  From then on worker threads still finishing, such as the server's output reader
  that `dispose()` joins for only 2 s, or the cleanup itself, no longer emit
  on the Qt object. They emit under a lock that the GUI thread takes to detach,
  so the window may delete the session at any time after that. An abandoned
  session emits no `ended`; the window drops it at once, and a cleanup failure
  after abandonment is written to stderr because no window is left to show it.
* Live sampling (Logic Analyzer, RTOS live graphs) stops without waiting on the
  Qt GUI thread. `Sampler.request_stop()` ends the current run at once; its
  worker closes the side-channel connection in the background and reports the
  result through the queued `LiveHub` signal. `Sampler.stop(wait)` keeps the
  blocking contract only for non-GUI callers. Each run owns its stop token, so
  a run that is still closing cannot record into, or stop, a newer run. A new
  run waits on its own worker for the transport, because QEMU serves one QMP
  client at a time. The analyzer and RTOS graph models expose a `closing` fact
  while the background close is pending; Start stays available and the status
  line says so. Session end still takes precedence over that transitional text.

## Consequences

* There is one implementation of process ownership, port reservation and
  work-folder deletion for the CLI and the IDE. The IDE inherits the FND-03
  unreaped-leader guarantee and the Windows Job Object.
* On Linux and macOS the engine group's leader is a guardian that survives
  ForgeM's death: when its owner pipe closes it ends the group after a bounded
  grace, and a status pipe preserves the real engine exit code for the session
  state machine. Windows keeps the kill-on-close Job Object.
* ForgeM only stops servers it started. In attach mode (`debug.attach`, Project
  Options › Debug › GDB server) the session creates no `SimulationSession`: it
  starts, stops or signals no server and reserves no port. GDB connects to a
  loopback `gdb_host:gdb_port` (extended-remote for the OpenOCD and pyOCD
  dialects, plain remote otherwise). Unless `attach_load` is set, it neither
  resets the target nor loads the program. Stop sends `-target-disconnect`, then
  `-gdb-exit`, and leaves the server running. Application close kills only GDB.
  The `ExternalServer` provider offers reset only for a known dialect and reports
  live memory as unsupported. "Debug in simulator" always clears `attach`,
  because the simulator is started and owned by ForgeM.
* Panels that compare `state` with `stopped` or `running` keep working. Code
  that waited for `stop()` to finish synchronously must now wait for `ended`.
  Panel MI requests use `DebugSession.mi`. The breakpoint manager checks the
  catalog before each request and drops deferred replies when its session
  generation changes. ADR 0006 specifies both paths.
* The session lifecycle is not yet an asynchronous SDK interface for every
  engine. ADR 0007 covers asynchronous health checks and installed-version
  negotiation. Session artifacts are tracked under CORE-02.

## How it is checked

* `tests/test_debug_lifecycle.py` drives `DebugSession` with test-owned fake
  servers and a fake GDB. It covers start, stop in every state, repeated stops,
  failed GDB, server and connection starts, a crashing server, cancellation,
  late events, rapid restart, helper and port cleanup, and unrelated processes
  surviving. It also checks that the event loop keeps running during a slow
  stop and that the window closes during a session. Since the acceptance review
  it also checks that output arriving after `ended` or after deletion is dropped,
  that `abandon()` is idempotent and detaches, that a cleanup failure after
  abandonment reaches stderr, and that a child process which deletes the session
  and exits right after a forced close still kills a SIGTERM-ignoring server
  group before it exits. Portable fixtures invoke Python directly for the server
  and through a real `QProcess` for MI. That keeps Qt child events, server
  ownership, PID and port assertions, and actual loopback sockets in the tests.
  POSIX exercises signal escalation; Windows exercises the Job Object.
  The fixture milestone requires a native Windows run of all 29 cases.
* `tests/test_engines.py` checks the transition table and the new
  `cancel`/`require_ready` behaviour of `SimulationSession`.
* `tests/test_real_simulation.py` and `tests/test_breakpoints_real.py` debug real
  firmware in Renode and QEMU through `DebugSession`.
* `tests/test_live_stop.py` holds a side-channel close open and verifies the Qt
  event loop keeps running, `closing` is reported on the GUI thread, Start
  stays available, a cancelled restart cannot bypass the still-closing
  transport, late workers cannot touch a newer session, and session end wins
  over the transitional closing status. `scripts/capture_ui.py analyzer-states`
  records the real Renode stop-click latency and the rapid-restart flow.
* `tests/test_owner_death.py` kills a real ForgeM owner process and checks that
  the engine, its SIGTERM-ignoring helper and the guardian die, the loopback
  port is released and an unrelated bystander survives.
* `tests/test_external_attach.py` runs a portable external GDB server started
  by the test (not by ForgeM). It checks that attach, stop while running,
  repeated sessions and application close leave that server running and
  unsignalled. It also checks the following: a refused connection fails
  cleanly; non-loopback hosts and invalid ports are refused before anything
  starts; reset and load follow the dialect; and "Debug in simulator" never
  attaches. Its real-engine case attaches GDB twice to a QEMU started outside
  ForgeM, hits a breakpoint, reads a variable each time, and checks that QEMU
  is still running afterwards.
