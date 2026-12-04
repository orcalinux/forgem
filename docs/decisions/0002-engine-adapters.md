# 0002 Simulation engines behind adapters

**Status:** Accepted · **Checked by:** `tests/test_engines.py`, `tests/test_real_simulation.py`

## Context

Renode and QEMU were started by code in `forgem.core.simulator` that knew both
engines directly, and the CLI checker ran the process with its own ad hoc loop.
That loop killed only the engine's own process, not helpers it started, and no
code deleted the work folders Renode runs from. A test machine had collected
1,200 such folders (198 MB). Adding a third engine meant editing the selection
code in place.

## Decision

* An engine is an adapter implementing `forgem.engines.contracts.SimulationEngine`:
  identity, declared capabilities, executable and version, the targets it offers,
  a `suitability` check that starts nothing, and `plan`, which returns a `SimPlan`.
* Capabilities are granular (`Capability` enum) and declared only for what ForgeM
  drives today. Renode does not declare a checksum-verified install, because it has none.
  *Amended 2026-12-02:* Renode releases now have a pinned SHA-256 (`RENODE_SHA256`),
  so the adapter declares `CHECKSUM_VERIFIED_INSTALL`.
* CPU control (run, halt, step, breakpoints, reset) stays in GDB, which every
  engine serves. Adapters do not duplicate it.
* `EngineRegistry` holds adapters in preference order and applies one selection
  rule. An explicit board choice (`renode:…` or a bare QEMU machine name) or
  `--engine` wins; otherwise the first installed engine that can run the firmware is used.
* `SimulationSession` owns one engine process: states CREATED → CONFIGURING →
  READY → STARTING → PAUSED ⇄ RUNNING → STOPPING → STOPPED → DISPOSED, plus FAILED.
  Illegal transitions raise. It starts the process in its own process group, waits
  for the GDB server with a timeout, notices exits (including an exit while a helper
  keeps the output pipe open), applies a wall-clock limit, and on dispose stops the
  group (SIGTERM, then SIGKILL). It also releases its ports and deletes a work folder the plan owns.
  *Amended 2026-12-02 (FND-03):* the recovery audit showed that once the leader had
  exited, dispose skipped the group and a helper survived. On POSIX the session now
  keeps the exited leader unreaped so the group ID stays reserved, signals the whole
  group regardless of the leader's state, and only then reaps it. Linux notices the
  exit with `waitid` and `WNOWAIT`; macOS, which has no `waitid`, uses a kqueue
  `EVFILT_PROC`/`NOTE_EXIT` filter (`LeaderWatch` in `session.py`). A POSIX system
  with neither refuses to start an engine. macOS answers `killpg` with EPERM once every
  member left is a zombie (it signalled nobody); the session treats that like ESRCH.
  On Windows a kill-on-close Job Object owns the engine and its helpers.
  `isolate.py` imports `fcntl` lazily so the package imports on Windows (FND-02).
* Ports a session holds are reserved in-process (`forgem.engines.ports`), so two
  sessions never receive the same free port.

## Consequences

* `plan_simulation`, the UI debug session, the flasher and `forgem check --simulate`
  all plan through the registry; the CLI checker runs through `SimulationSession`.
* The UI debug session still runs the plan with `QProcess`, which its event loop
  needs. It reserves and releases the same ports and deletes the work folder on stop,
  but it does not use the session state machine yet.
  *Superseded 2026-12-02 by [ADR 0005](0005-debug-session-lifecycle.md) (ENG-01):* the
  UI debug session now runs its GDB server in a `SimulationSession` on a worker thread
  and uses the shared state machine; only GDB itself remains a `QProcess`.
* A new engine is one adapter module plus a registry entry. It must pass the
  contract tests in `tests/test_engines.py`, which run for every registered engine.
* Session states describe what ForgeM knows. PAUSED and RUNNING come from the
  debugger driving the target (`mark_running`, `mark_halted`), never guessed from the process.

## How it is checked

### Phase 02B amendment (3 December 2026)

[ADR 0006](0006-granular-capabilities.md) narrows the firmware/GDB assumptions above
to the existing Renode/QEMU adapters. The registry now accepts independent typed
capability providers; non-CPU engines need neither firmware planning nor GDB.
The legacy `SimulationEngine` and enum remain available for current firmware
workflows. Contextual catalogs separate declarations from executable services and
environment, target and session availability. A new provider must supply a validated
catalog; specialized operations use its own namespaced protocol. The category
fixtures are tests only, not newly integrated engines.

* `TestEngineContract` runs for every registered adapter.
* Session tests start a real throwaway process with a child that ignores SIGTERM,
  and check group cleanup, ready timeouts, early and late exits, the wall-clock
  limit, port reservation and work-folder deletion.
* `tests/test_real_simulation.py` runs real firmware in real Renode and QEMU through
  the same planning and, for `check --simulate`, the same session.
