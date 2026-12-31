"""A debug session in the GUI: a GDB server owned by the shared engine session, plus GDB.

Start-up sequence (each step runs when the previous one answered):

1. plan the GDB server on a worker thread: the simulator's plan
   (:func:`forgem.core.simulator.plan_simulation`) or the probe's
   ``openocd ... -c "gdb_port 3333"`` / ``pyocd gdbserver``;
2. on the same worker, start it in a
   :class:`~forgem.engines.session.SimulationSession` and wait until it says it
   is listening (cancellable);
3. start ``arm-none-eabi-gdb --interpreter=mi2 <firmware.elf>`` (a ``QProcess``);
4. connect to the provider's loopback GDB endpoint (extended-remote for probes);
5. ``monitor reset halt`` and ``-target-download`` (load the program);
6. insert the editor's breakpoints;
7. optionally run to ``main`` (temporary breakpoint + continue).

Attach mode (``debug.attach``): steps 1-2 are skipped.  The target's
``gdb_host:gdb_port`` must be a loopback endpoint (:func:`~forgem.engines.providers.attach_plan`);
no :class:`~forgem.engines.session.SimulationSession` is created, so the server is
never started, stopped or signalled and no port is reserved.  GDB connects
(extended-remote for OpenOCD/pyOCD, plain remote otherwise) and, unless
``debug.attach_load`` is set, neither resets the target nor loads the program.
Stopping disconnects GDB and leaves the server running.

Lifecycle (ADR 0005): :attr:`DebugSession.machine` holds the shared
:class:`~forgem.engines.session.SessionState`.  :attr:`DebugSession.state` is the
short name the panels use, derived from it:

===========================  ============
lifecycle                    ``state``
===========================  ============
CREATED                      ``idle``
CONFIGURING, READY, STARTING ``starting``
PAUSED                       ``stopped`` (target halted)
RUNNING                      ``running``
STOPPING, FAILED             ``stopping`` (cleanup in progress)
STOPPED, DISPOSED            ``ended``
===========================  ============

Nothing here waits on the GUI thread.  :meth:`DebugSession.stop` returns at
once; :attr:`DebugSession.ended` is emitted when GDB has exited and the server
session is disposed (process group stopped, ports released, work folder deleted).
Worker threads only emit private signals, delivered queued to the GUI thread.
Once the session has ended or was abandoned it is *detached*: worker threads
that are still finishing (the server's output reader, the cleanup) no longer
touch the Qt object, so the GUI thread may delete it from then on.
All MI logic lives in :class:`forgem.debug.gdb_controller.GdbController`.

Panels reach GDB only through :attr:`DebugSession.mi`, a
:class:`~forgem.engines.debugger.CheckedDebugger` that checks a fresh debugger catalog
for every request; :attr:`DebugSession.ctl` is the session's own channel (startup,
breakpoint installation, execution control after its own catalog check, teardown).
"""

from __future__ import annotations

import os
import sys
import threading

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal

from forgem.core import flasher
from forgem.core.project import Project, Target
from forgem.core.settings import Settings
from forgem.core.toolchain import Toolchain
from forgem.debug.gdb_controller import GdbController, breakpoint_from
from forgem.debug.mi_parser import MiRecord
from forgem.engines.session import ACTIVE, SessionState, SessionStateMachine, SimulationSession
from forgem.engines.capabilities import Availability, CapabilityContext, CapabilityUnavailable, Fact, SUPPORTED
from forgem.engines.contracts import Capability, DebugEndpoint, LiveMemoryProvider, ResetCommand
from forgem.engines.debugger import CheckedDebugger, debugger_catalog
from forgem.engines.health_facts import debugger_override
from forgem.engines.providers import ExternalServer, ProbeServer, attach_plan, installed_health, server_provider

S = SessionState
_STATE_NAMES = {
    S.CREATED: "idle", S.CONFIGURING: "starting", S.READY: "starting", S.STARTING: "starting",
    S.PAUSED: "stopped", S.RUNNING: "running", S.STOPPING: "stopping", S.FAILED: "stopping",
    S.STOPPED: "ended", S.DISPOSED: "ended",
}

#: seconds a simulator may take to open its GDB server; a probe server gets PROBE_READY_TIMEOUT
SIM_READY_TIMEOUT = 60.0
PROBE_READY_TIMEOUT = 10.0
#: milliseconds GDB gets to exit after ``-gdb-exit`` before it is killed
GDB_EXIT_TIMEOUT_MS = 1500
#: seconds the server's process group gets after SIGTERM before SIGKILL
SERVER_GRACE = 1.5


class DebugSession(QObject):
    #: "idle", "starting", "running", "stopped" (halted), "stopping", "ended"
    stateChanged = Signal(str)
    #: payload of ``*stopped`` (reason, frame...)
    stopped = Signal(dict)
    consoleText = Signal(str)
    #: uart name, text - serial output of a simulated chip
    serialText = Signal(str, str)
    #: text, kind ("info", "error", "out") for the Output panel
    message = Signal(str, str)
    #: the server is planned: :attr:`server_argv`, :attr:`sim_plan` and :meth:`live_channel` are known
    channelsReady = Signal()
    samplingDiscontinuity = Signal(str)
    #: every resource the session owned is released
    ended = Signal()

    # worker thread -> GUI thread (always queued)
    _planned = Signal(object)
    _started = Signal(bool, str)
    _serverLine = Signal(str)
    _serverFailed = Signal(str)
    _disposed = Signal()

    def __init__(self, project: Project, target: Target, toolchain: Toolchain, settings: Settings,
                 parent=None) -> None:
        super().__init__(parent)
        self.project, self.target, self.tc, self.settings = project, target, toolchain, settings
        self.machine = SessionStateMachine()
        self.server: SimulationSession | None = None
        self.gdb = QProcess(self)
        self.ctl = GdbController(self._write)
        self.mi = CheckedDebugger(self.ctl, lambda capability: self.debugger_capabilities().status(capability),
                                  lambda deliver: QTimer.singleShot(0, self, deliver))
        self.state = "idle"
        self.failure = ""
        self.server_argv: list[str] = []
        self.sim_plan = None
        self.server_plan = None
        self._buffer = b""
        self._pending_breaks: list[tuple[str, int, bool]] = []
        #: (normpath, line) -> GDB breakpoint number
        self.bp_numbers: dict[tuple[str, int], str] = {}
        self._initial_breakpoints: list[tuple[str, int]] = []
        self._attach_initial_stop: dict = {}
        self.breakpoint_manager = None
        self._serial_timer: QTimer | None = None
        self._serial_pos: dict[str, int] = {}
        self._worker: threading.Thread | None = None
        self._cleanup: threading.Thread | None = None
        self._torn_down = False
        self._server_up = False
        self._gdb_kill_timer: QTimer | None = None
        # Worker threads emit under this lock and stop emitting once detached (ended or abandoned).
        self._post_lock = threading.Lock()
        self._detached = False
        self.machine.subscribe(self._lifecycle_changed)
        self.ctl.on("stopped", self._on_stopped)
        self.ctl.on("running", self._on_running)
        self.ctl.on("console", self.consoleText.emit)
        self.ctl.on("target", self.consoleText.emit)
        self.ctl.on("log", lambda t: self.consoleText.emit(t) if t.strip() and not t.startswith("-") else None)
        self.ctl.on("error", lambda m: self.consoleText.emit(f"error: {m}\n"))
        self.ctl.on("exit", self._on_gdb_exit_record)
        self.gdb.setProcessChannelMode(QProcess.MergedChannels)
        self.gdb.readyReadStandardOutput.connect(self._gdb_output)
        self.gdb.finished.connect(self._gdb_finished)
        self.gdb.errorOccurred.connect(self._gdb_error)
        queued = Qt.ConnectionType.QueuedConnection
        self._planned.connect(self._on_planned, queued)
        self._started.connect(self._on_started, queued)
        self._serverLine.connect(self._on_server_line, queued)
        self._serverFailed.connect(self._on_server_failed, queued)
        self._disposed.connect(self._on_disposed, queued)

    # --------------------------------------------------------- lifecycle
    @property
    def lifecycle(self) -> SessionState:
        return self.machine.state

    @property
    def active(self) -> bool:
        """The session is starting or the target is halted/running (not stopping or ended)."""
        return self.machine.state is S.CONFIGURING or self.machine.state in ACTIVE

    def _lifecycle_changed(self, _old: SessionState, new: SessionState, _reason: str) -> None:
        name = _STATE_NAMES[new]
        if name != self.state:
            self.state = name
            self.stateChanged.emit(name)

    def _post(self, name: str, *args) -> bool:
        """Emit the private signal ``name`` from a worker thread; False when it was dropped.

        Dropped once the session is detached: the GUI thread takes the same lock
        to detach, so no emission is in progress when the object may be deleted.
        """
        with self._post_lock:
            if self._detached:
                return False
            try:
                getattr(self, name).emit(*args)
            except RuntimeError:                # already deleted (no detach happened first)
                return False
            return True

    def _detach(self) -> None:
        """GUI thread: from now on worker threads leave this Qt object alone."""
        with self._post_lock:
            self._detached = True

    # ------------------------------------------------------------- start
    def start(self, breakpoints: list[tuple[str, int]]) -> bool:
        """Begin starting the session; True when it is under way (watch :attr:`stateChanged`).

        False means nothing was started and nothing needs cleaning up.
        """
        if self.machine.state is not S.CREATED:
            self.message.emit("This debug session has already been started.", "error")
            return False
        elf = self.project.elf_path(self.target)
        if not os.path.isfile(elf):
            self.message.emit(f"{elf} does not exist - build the project first.", "error")
            self.machine.advance(S.DISPOSED, "no firmware")
            return False
        if not self.tc.gdb:
            self.message.emit("No GDB found (arm-none-eabi-gdb or gdb-multiarch). Set it in Tools > Settings.", "error")
            self.machine.advance(S.DISPOSED, "no GDB")
            return False
        refusal = debugger_override(installed_health("gdb", self.tc.gdb))
        if refusal is not None:
            self.message.emit(f"{refusal.reason} Choose another GDB in Tools > Settings.", "error")
            self.machine.advance(S.DISPOSED, "incompatible GDB")
            return False
        self._initial_breakpoints = list(breakpoints)
        if self.attached:
            try:
                plan = attach_plan(self.target)
            except ValueError as exc:
                self.message.emit(str(exc), "error")
                self.machine.advance(S.DISPOSED, "invalid attach endpoint")
                return False
            self.machine.advance(S.CONFIGURING, "attaching to an external GDB server")
            self._attach_target = plan
            QTimer.singleShot(0, self, self._begin_attach)   # dropped by Qt if the session is deleted first
            return True
        self.server = SimulationSession(self.target.debug.probe or "gdb-server", cwd=self.project.directory,
                                        on_line=lambda line: self._post("_serverLine", line))
        self.server.machine.subscribe(self._server_state_changed)
        self.machine.advance(S.CONFIGURING, "planning the GDB server")
        self._worker = threading.Thread(target=self._start_worker, name="forgem-debug-start", daemon=True)
        self._worker.start()
        return True

    @property
    def attached(self) -> bool:
        """The session uses a GDB server started outside ForgeM (``debug.attach``)."""
        return self.target.debug.attach is True

    def _begin_attach(self) -> None:
        plan = self._attach_target
        if self.machine.state is not S.CONFIGURING:
            return                                 # stopped before the event loop ran this
        self.server_plan = plan
        self.machine.advance(S.READY, plan.board)
        self.machine.advance(S.STARTING, "connecting to the external GDB server")
        self.message.emit(f"Attaching to the GDB server at {plan.host}:{plan.gdb_port}. "
                          "ForgeM did not start it and will leave it running.", "info")
        self.channelsReady.emit()
        self._server_up = True
        self._start_gdb()

    def _make_plan(self):
        if self.simulated:
            from forgem.core.simulator import SimulatorError, plan_simulation
            try:
                return plan_simulation(self.project, self.target, self.tc)
            except SimulatorError as exc:
                raise flasher.FlashError(str(exc)) from None
        return ProbeServer(self.target.debug.probe).plan(self.project, self.target, self.tc, self.settings)

    def _start_worker(self) -> None:
        """Worker thread: plan, then start the server and wait until it listens."""
        server = self.server
        assert server is not None
        try:
            plan = server.configure(self._make_plan)
        except Exception as exc:                # noqa: BLE001 - reported to the user as the failure
            self._post("_started", False, str(exc) or exc.__class__.__name__)
            return
        self._post("_planned", plan)
        if server.cancelled:
            self._post("_started", False, "cancelled")
            return
        if self.simulated:
            ok = server.start(ready_timeout=SIM_READY_TIMEOUT)
        else:
            ok = server.start(ready_timeout=PROBE_READY_TIMEOUT, require_ready=False)
        self._post("_started", ok, "cancelled" if server.cancelled and not ok else server.failure)

    def _on_planned(self, plan) -> None:
        if self.machine.state is not S.CONFIGURING:
            return                                 # stopped while planning: teardown disposes the plan
        self.server_plan = plan
        self.sim_plan = plan if self.simulated else None
        self.server_argv = list(plan.argv)
        self.machine.advance(S.READY, plan.board)
        self.machine.advance(S.STARTING, "starting the GDB server")
        self.message.emit("$ " + " ".join(plan.argv), "cmd")
        if self.sim_plan:
            self.message.emit(f"Simulator: {self.sim_plan.board} - {self.sim_plan.description}.", "info")
            if self.sim_plan.network_note():
                self.message.emit(self.sim_plan.network_note(), "info")
            if self.sim_plan.exposure_note():
                self.message.emit(self.sim_plan.exposure_note(), "warning")
            if self.sim_plan.serial_logs:
                self.consoleText.emit("[serial output of the simulated "
                                      f"{', '.join(self.sim_plan.serial_logs)} appears here]\n")
                self._serial_pos = {k: 0 for k in self.sim_plan.serial_logs}
                self._serial_timer = QTimer(self)
                self._serial_timer.timeout.connect(self._poll_serial)
                self._serial_timer.start(200)
        self.channelsReady.emit()

    def _on_started(self, ok: bool, failure: str) -> None:
        if self.machine.state not in (S.CONFIGURING, S.STARTING):
            return                                 # already stopping: the outcome no longer matters
        if not ok:
            self._fail(f"The GDB server did not start: {failure}" if failure else "The GDB server did not start.")
            return
        if self.server is None or self.server.state not in ACTIVE:
            why = self.server.failure if self.server is not None else ""
            self._fail(f"The GDB server stopped right after starting{': ' + why if why else ''}.")
            return
        self._server_up = True
        if not self.simulated and not self.server.ready_seen:
            self.message.emit(f"GDB server did not report 'listening' within {PROBE_READY_TIMEOUT:.0f} s; "
                              "trying to connect anyway.", "info")
        self._start_gdb()

    def _server_state_changed(self, _old: SessionState, new: SessionState, reason: str) -> None:
        # Runs on whichever thread moved the server (start worker, exit watcher, dispose worker).
        if new is S.FAILED:
            self._post("_serverFailed", reason)

    def _on_server_failed(self, reason: str) -> None:
        if self._server_up and self.active:
            self._fail(f"GDB server stopped unexpectedly ({reason}).")

    def _on_server_line(self, line: str) -> None:
        if line.strip():
            self.message.emit(line.rstrip("\r\n"), "out")

    def _poll_serial(self) -> None:
        """Copy new bytes the simulated UARTs wrote (Renode file backends) to the console."""
        for name, path in (self.sim_plan.serial_logs if self.sim_plan else {}).items():
            try:
                with open(path, "rb") as fh:
                    fh.seek(self._serial_pos[name])
                    data = fh.read()
            except OSError:
                continue
            if data:
                self._serial_pos[name] += len(data)
                self.serialText.emit(name, data.decode("utf-8", "replace"))

    def live_channel(self) -> tuple[str, int] | None:
        """Where memory can be read while the program runs (Logic Analyzer, live RTOS graphs).

        Known once :attr:`channelsReady` was emitted.
        """
        if self.server_plan is not None:
            catalog = self.server_capabilities()
            if catalog.status(Capability.LIVE_MEMORY).available:
                provider = catalog.require(Capability.LIVE_MEMORY, LiveMemoryProvider)
                return provider.live_channel(self.server_plan)
        return None

    def capability_context(self) -> CapabilityContext:
        ready = self.lifecycle in (S.PAUSED, S.RUNNING)
        return CapabilityContext(
            toolchain=self.tc, project=self.project, target=self.target, plan=self.server_plan,
            state=self.lifecycle.name,
            environment=SUPPORTED if self._server_up else Fact(Availability.UNKNOWN, "Waiting for the GDB server."),
            target_availability=SUPPORTED if ready else Fact(Availability.UNKNOWN, "Waiting for the target connection."))

    def server_capabilities(self):
        if self.attached:
            provider = ExternalServer(self.target.debug.probe)
        else:
            provider = server_provider(self.server_plan.backend if self.server_plan else self.target.debug.probe)
        context = self.capability_context()
        if self.server_plan and self.lifecycle is S.STARTING:
            from dataclasses import replace
            context = replace(context, target_availability=SUPPORTED)
        return provider.capability_catalog(context)

    def capability_status(self, capability: Capability):
        if capability in (Capability.RESET, Capability.LIVE_MEMORY):
            if self.server_plan is None:
                from forgem.engines.capabilities import CapabilityCatalog
                return CapabilityCatalog((), self.capability_context()).status(capability)
            return self.server_capabilities().status(capability)
        return self.debugger_capabilities().status(capability)

    def debugger_capabilities(self):
        return debugger_catalog(self.ctl, self.capability_context(), installed_health("gdb", self.tc.gdb))

    @property
    def simulated(self) -> bool:
        return not self.attached and self.target.debug.probe in flasher.SIMULATOR_PROBES

    def _start_gdb(self) -> None:
        try:
            provider = self.server_capabilities().require(Capability.GDB_SERVER, DebugEndpoint)
            host, port = provider.debug_endpoint(self.server_plan)
        except (CapabilityUnavailable, ValueError) as exc:
            self._fail(str(exc))
            return
        elf = self.project.elf_path(self.target)
        args = ["--interpreter=mi2", "-nx", "-q", elf]
        self.message.emit(f"$ {self.tc.gdb} {' '.join(args)}", "cmd")
        self.gdb.setWorkingDirectory(self.project.directory)
        self.gdb.start(self.tc.gdb, args)
        self.ctl.setup()
        extended = self.server_plan.extended if self.attached else not self.simulated
        self.ctl.connect_remote(host, port, self._connected, extended=extended)

    def _connected(self, rec: MiRecord) -> None:
        if self.machine.state not in ACTIVE:
            return
        if rec.is_error:
            self._fail(f"Could not connect to the GDB server: {rec.error_message}")
            return
        if self.attached and not self.target.debug.attach_load:
            self.message.emit("Attached to the external GDB server; the target was not reset or reloaded.", "ok")
            self._attached_without_load()
            return
        if self.simulated:
            # The simulator loaded the ELF itself and waits at the reset vector.
            self.message.emit("Connected to the simulator; program loaded.", "ok")
            self._loaded(MiRecord("result", "done"))
            return
        self.message.emit("Connected to target, loading program...", "info")
        self._monitor_reset()
        self.ctl.load(self._loaded)

    def _monitor_reset(self) -> None:
        """``monitor reset halt`` where the server's dialect is known (always for a started probe server)."""
        if not self.attached or self.server_plan.extended:
            self.ctl.monitor("reset halt")

    def _attached_without_load(self) -> None:
        """Install breakpoints and report the halted frame; never resets, loads or runs to main."""
        if self.breakpoint_manager is not None:
            self.breakpoint_manager.install_startup(self._attach_halted)
        else:
            for path, line in self._initial_breakpoints:
                self.insert_breakpoint(path, line)
            self._attach_halted()

    def _attach_halted(self) -> None:
        if self.machine.state not in ACTIVE:
            return
        self.ctl.state = "stopped"
        self.ctl.list_frames(self._emit_attach_stop)

    def _emit_attach_stop(self, rec: MiRecord) -> None:
        if self.machine.state is not S.STARTING:
            return
        if rec.is_error:
            self._fail(f"Could not inspect the attached target: {rec.error_message}")
            return
        frames = rec.results.get("stack", [])
        results, self._attach_initial_stop = self._attach_initial_stop, {}
        results.setdefault("reason", "attached")
        if frames:
            results["frame"] = frames[0]
        self._mark_halted("attached")
        self.stopped.emit(results)

    def _loaded(self, rec: MiRecord) -> None:
        if self.machine.state not in ACTIVE:
            return
        if rec.is_error:
            self._fail(f"Loading failed: {rec.error_message}")
            return
        if not self.simulated:
            self.message.emit("Program loaded.", "ok")
            self._monitor_reset()
        if self.breakpoint_manager is not None:
            self.breakpoint_manager.install_startup(self._breakpoints_ready)
        else:
            for path, line in self._initial_breakpoints:
                self.insert_breakpoint(path, line)
            self._breakpoints_ready()

    def _breakpoints_ready(self) -> None:
        if self.machine.state not in ACTIVE:
            return
        if self.target.debug.run_to_main:
            self.ctl.break_insert("main", temporary=True)
            self.ctl.exec_continue()
        else:
            self.ctl.state = "stopped"
            self.ctl.list_frames(lambda r: self._emit_initial_stop(r))

    def _emit_initial_stop(self, rec: MiRecord) -> None:
        if self.machine.state not in ACTIVE:
            return
        frames = rec.results.get("stack", [])
        self._mark_halted("halted")
        self.stopped.emit({"reason": "signal-received", "frame": frames[0] if frames else {}})

    def _mark_halted(self, reason: str) -> None:
        self.machine.advance_if(S.PAUSED, reason)
        if self.server is not None:
            self.server.mark_halted(reason)

    def _on_running(self) -> None:
        if self.machine.state in ACTIVE:
            self.machine.advance_if(S.RUNNING, "target running")
            if self.server is not None:
                self.server.mark_running()

    # ---------------------------------------------------- process output
    def _write(self, text: str) -> None:
        if self.gdb.state() != QProcess.NotRunning:
            self.gdb.write(text.encode("utf-8"))

    def _gdb_output(self) -> None:
        self._buffer += bytes(self.gdb.readAllStandardOutput())
        *lines, self._buffer = self._buffer.split(b"\n")
        for raw in lines:
            self.ctl.feed(raw.decode("utf-8", "replace"))

    def _on_stopped(self, results: dict) -> None:
        if self.machine.state not in ACTIVE:
            return                                  # the detach on stop also reports a stop
        if self.ctl.state == "exited":
            self.message.emit("The program exited; ending the debug session.", "info")
            self.stop()
            return
        if self.attached and not self.target.debug.attach_load and self.machine.state is S.STARTING:
            self._attach_initial_stop = results.copy()
            return
        self._mark_halted(results.get("reason", "") or "stopped")
        pending, self._pending_breaks = self._pending_breaks, []
        for path, line, on in pending:
            self.toggle_breakpoint(path, line, on)
        self.stopped.emit(results)

    def _on_gdb_exit_record(self) -> None:
        self.message.emit("GDB exited.", "info")

    def _fail(self, text: str) -> None:
        """Report a failure and tear the session down; late failures of a stopping session are dropped."""
        if not self.active:
            return
        self.failure = text
        self.message.emit(text, "error")
        self.machine.advance(S.FAILED, text)
        self._teardown()

    # ------------------------------------------------------ breakpoints
    def insert_breakpoint(self, path: str, line: int) -> None:
        key = (os.path.normpath(path), line)

        def done(rec: MiRecord, key=key) -> None:
            if rec.is_error:
                self.message.emit(f"Breakpoint at {os.path.basename(key[0])}:{key[1]}: {rec.error_message}", "error")
            else:
                self.bp_numbers[key] = breakpoint_from(rec).number

        self.ctl.break_insert(f"{path}:{line}", done)

    def toggle_breakpoint(self, path: str, line: int, on: bool) -> None:
        """Called when the user clicks the gutter during a session."""
        if self.state == "running":
            self._pending_breaks.append((path, line, on))
            self.message.emit("Breakpoint change will be applied when the target halts.", "info")
            return
        if on:
            self.insert_breakpoint(path, line)
        else:
            num = self.bp_numbers.pop((os.path.normpath(path), line), None)
            if num:
                self.ctl.break_delete(num)

    # --------------------------------------------------------- execution
    def _execution_allowed(self) -> bool:
        status = self.capability_status(Capability.EXECUTION)
        if not status.available:
            self.message.emit(f"Execution control unavailable: {status.reason}", "error")
        return status.available

    def run(self) -> None:
        if self.state == "stopped" and self._execution_allowed():
            self.ctl.exec_continue()

    def halt(self) -> None:
        if self.state == "running" and self._execution_allowed():
            self.ctl.exec_interrupt()

    def step_over(self) -> None:
        if self.state == "stopped" and self._execution_allowed():
            self.ctl.exec_next()

    def step_into(self) -> None:
        if self.state == "stopped" and self._execution_allowed():
            self.ctl.exec_step()

    def step_out(self) -> None:
        if self.state == "stopped" and self._execution_allowed():
            self.ctl.exec_finish()

    def step_instruction(self, over: bool = False) -> None:
        """One machine instruction; ``over`` runs a called function to its return."""
        if self.state == "stopped" and self._execution_allowed():
            if over:
                self.ctl.exec_next_instruction()
            else:
                self.ctl.exec_step_instruction()

    def reset(self) -> None:
        if self.state not in ("stopped", "running"):
            return
        try:
            provider = self.server_capabilities().require(Capability.RESET, ResetCommand)
        except CapabilityUnavailable as exc:
            status = self.capability_status(Capability.RESET)
            self.message.emit(f"Reset unavailable: {status.reason or exc}", "error")
            return
        if self.state == "running":
            self.ctl.exec_interrupt()
        cmd = provider.reset_command()
        self.samplingDiscontinuity.emit("target reset requested")
        self.ctl.monitor(cmd, self._reset_done)

    def _reset_done(self, record: MiRecord) -> None:
        if self.lifecycle not in (S.PAUSED, S.RUNNING):
            return
        if record.is_error:
            self.message.emit(f"Reset failed: {record.error_message}", "error")
            return
        self.samplingDiscontinuity.emit("target reset acknowledged")
        self.ctl.list_frames(self._emit_initial_stop)

    def console_command(self, text: str) -> None:
        self.ctl.console(text)

    # -------------------------------------------------------------- stop
    def stop(self) -> None:
        """Stop the session without waiting; :attr:`ended` follows when everything is released.

        Safe to call in any state and any number of times.
        """
        state = self.machine.state
        if state is S.CREATED:
            self.machine.advance(S.DISPOSED, "stopped before it started")
            self.ended.emit()
        elif self.active:
            self.machine.advance(S.STOPPING, "stop requested")
            self._teardown()

    def _teardown(self) -> None:
        """Detach GDB, then dispose the server on a worker thread.  Runs once."""
        if self._torn_down:
            return
        self._torn_down = True
        if self._serial_timer is not None:
            self._poll_serial()
            self._serial_timer.stop()
            self._serial_timer = None
        if self.server is not None:
            self.server.cancel()
        if self.gdb.state() != QProcess.NotRunning:
            if self.ctl.state == "running":
                self.ctl.exec_interrupt()
            self.ctl.send("-target-disconnect")
            self.ctl.quit()
            self._gdb_kill_timer = QTimer(self)
            self._gdb_kill_timer.setSingleShot(True)
            self._gdb_kill_timer.timeout.connect(self._kill_gdb)
            self._gdb_kill_timer.start(GDB_EXIT_TIMEOUT_MS)
        else:
            self._gdb_gone()

    def _kill_gdb(self) -> None:
        if self.gdb.state() != QProcess.NotRunning:
            self.message.emit("GDB did not exit; killing it.", "info")
            self.gdb.kill()                     # finished follows -> _gdb_gone

    def abandon(self) -> None:
        """The application is closing and cannot wait for :attr:`ended`.

        Kills GDB and starts the server cleanup at once instead of after GDB's
        ``finished`` (which needs a running event loop).  The cleanup thread is
        not a daemon, so the process still finishes it before exiting.
        The session is detached: :attr:`ended` is not emitted afterwards, and the
        caller may delete the object while the cleanup thread is still running.
        """
        self.stop()
        if self.gdb.state() != QProcess.NotRunning:
            self.gdb.kill()
        self._detach()
        if self._torn_down:
            self._gdb_gone()

    def _gdb_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            # No finished signal follows a failed start.
            if self.active:
                self._fail(f"GDB could not be started ({error.name}).")
            elif self._torn_down:
                self._gdb_gone()

    def _gdb_finished(self, *_args) -> None:
        if self.active:
            self.stop()                          # GDB went away: nothing left to debug with
        elif self._torn_down:
            self._gdb_gone()

    def _gdb_gone(self) -> None:
        if self._cleanup is not None:
            return
        if self._gdb_kill_timer is not None:
            self._gdb_kill_timer.stop()
        # Not a daemon: an application exiting during cleanup still finishes it.
        self._cleanup = threading.Thread(target=self._dispose_worker, name="forgem-debug-stop", daemon=False)
        self._cleanup.start()

    def _dispose_worker(self) -> None:
        """Worker thread: wait for the start worker, then stop the server group and release its resources."""
        worker = self._worker
        if worker is not None:
            worker.join()
        if self.server is not None:
            try:
                self.server.dispose(grace=SERVER_GRACE)
            except Exception as exc:          # noqa: BLE001 - reported; ended still follows
                text = f"Cleaning up the GDB server failed: {exc}"
                if not self._post("_serverLine", text):
                    # Abandoned: the window is gone, so the failure must not vanish silently.
                    sys.stderr.write(f"ForgeM: {text}\n")
        self._post("_disposed")

    def _on_disposed(self) -> None:
        self._detach()                          # late output lines must not reach a deleted session
        if self.machine.state is S.STOPPING:
            self.machine.advance(S.STOPPED, "GDB and the GDB server are gone")
        if self.machine.state in (S.STOPPED, S.FAILED):
            self.machine.advance(S.DISPOSED, "resources released")
            self.ended.emit()
