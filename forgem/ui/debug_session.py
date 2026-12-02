"""A debug session in the GUI: GDB server process + GDB process.

Start-up sequence (each step runs when the previous one answered):

1. start the probe's GDB server (``openocd ... -c "gdb_port 3333"`` or
   ``pyocd gdbserver``) and wait until it says it is listening;
2. start ``arm-none-eabi-gdb --interpreter=mi2 <firmware.elf>``;
3. ``-target-select extended-remote localhost:<port>``;
4. ``monitor reset halt`` and ``-target-download`` (load the program);
5. insert the editor's breakpoints;
6. optionally run to ``main`` (temporary breakpoint + continue).

Both processes are ``QProcess`` objects, so nothing blocks the UI.  All MI
logic lives in :class:`forgem.debug.gdb_controller.GdbController`; this
class only moves bytes and turns controller events into Qt signals.
"""

from __future__ import annotations

import os
import re

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from forgem.core import flasher
from forgem.core.project import Project, Target
from forgem.core.settings import Settings
from forgem.core.toolchain import Toolchain
from forgem.debug.gdb_controller import GdbController, breakpoint_from
from forgem.debug.mi_parser import MiRecord

_LISTENING = re.compile(r"listening on port \d+|GDB server (?:started|listening)", re.IGNORECASE)


class DebugSession(QObject):
    #: "starting", "running", "stopped", "ended"
    stateChanged = Signal(str)
    #: payload of ``*stopped`` (reason, frame...)
    stopped = Signal(dict)
    consoleText = Signal(str)
    #: uart name, text - serial output of a simulated chip
    serialText = Signal(str, str)
    #: text, kind ("info", "error", "out") for the Output panel
    message = Signal(str, str)
    ended = Signal()

    def __init__(self, project: Project, target: Target, toolchain: Toolchain, settings: Settings,
                 parent=None) -> None:
        super().__init__(parent)
        self.project, self.target, self.tc, self.settings = project, target, toolchain, settings
        self.server = QProcess(self)
        self.gdb = QProcess(self)
        self.ctl = GdbController(self._write)
        self.state = "idle"
        self._buffer = b""
        self._server_ready = False
        self._pending_breaks: list[tuple[str, int, bool]] = []
        #: (normpath, line) -> GDB breakpoint number
        self.bp_numbers: dict[tuple[str, int], str] = {}
        self._initial_breakpoints: list[tuple[str, int]] = []
        self.breakpoint_manager = None
        self.sim_plan = None
        self._sim_ports: tuple[int, ...] = ()
        self._serial_timer: QTimer | None = None
        self._serial_pos: dict[str, int] = {}
        self.ctl.on("stopped", self._on_stopped)
        self.ctl.on("running", lambda: self._set_state("running"))
        self.ctl.on("console", self.consoleText.emit)
        self.ctl.on("target", self.consoleText.emit)
        self.ctl.on("log", lambda t: self.consoleText.emit(t) if t.strip() and not t.startswith("-") else None)
        self.ctl.on("error", lambda m: self.consoleText.emit(f"error: {m}\n"))
        self.ctl.on("exit", self._on_gdb_exit_record)
        self.server.readyReadStandardOutput.connect(self._server_output)
        self.server.setProcessChannelMode(QProcess.MergedChannels)
        # Its own session (and process group): stopping it also stops helpers it starts.
        self._server_group = hasattr(QProcess, "setUnixProcessParameters") and os.name == "posix"
        if self._server_group:
            self.server.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
        self._server_pid = 0
        self.server.finished.connect(self._server_finished)
        self.gdb.setProcessChannelMode(QProcess.MergedChannels)
        self.gdb.readyReadStandardOutput.connect(self._gdb_output)
        self.gdb.finished.connect(self._gdb_finished)
        self.gdb.errorOccurred.connect(lambda e: self._fail(f"GDB could not be started ({e.name})"))

    # ------------------------------------------------------------- start
    def start(self, breakpoints: list[tuple[str, int]]) -> bool:
        elf = self.project.elf_path(self.target)
        if not os.path.isfile(elf):
            self.message.emit(f"{elf} does not exist - build the project first.", "error")
            return False
        if not self.tc.gdb:
            self.message.emit("No GDB found (arm-none-eabi-gdb or gdb-multiarch). Set it in Tools > Settings.", "error")
            return False
        self._initial_breakpoints = list(breakpoints)
        self._set_state("starting")
        self.sim_plan = None
        try:
            if self.simulated:
                from forgem.core.simulator import SimulatorError, plan_simulation
                try:
                    self.sim_plan = plan_simulation(self.project, self.target, self.tc)
                except SimulatorError as exc:
                    raise flasher.FlashError(str(exc)) from None
                argv = self.sim_plan.argv
            else:
                argv = flasher.gdbserver_command(self.project, self.tc, self.target, self.settings)
        except flasher.FlashError as exc:
            self.message.emit(str(exc), "error")
            self._set_state("ended")
            return False
        self.server_argv = list(argv)
        if self.sim_plan:
            from forgem.engines import ports
            self._sim_ports = tuple(x for x in (self.sim_plan.gdb_port,
                                                self.sim_plan.live[1] if self.sim_plan.live else 0) if x)
            ports.reserve(*self._sim_ports)
        self.message.emit("$ " + " ".join(argv), "cmd")
        if self.sim_plan:
            self.message.emit(f"Simulator: {self.sim_plan.board} - {self.sim_plan.description}.", "info")
            if self.sim_plan.network_note():
                self.message.emit(self.sim_plan.network_note(), "info")
            if self.sim_plan.exposure_note():
                self.message.emit(self.sim_plan.exposure_note(), "warning")
            if self.sim_plan.serial_logs:
                self.consoleText.emit("[serial output of the simulated "
                                      f"{', '.join(self.sim_plan.serial_logs)} appears here]\n")
        self.server.setWorkingDirectory(self.sim_plan.workdir if self.sim_plan and self.sim_plan.workdir
                                        else self.project.directory)
        self.server.start(argv[0], argv[1:])
        started = self.server.waitForStarted(5000)
        self._server_pid = self.server.processId() if started else 0
        if not started:
            self.message.emit(f"Could not start {argv[0]}", "error")
            self._release_simulation()
            self._set_state("ended")
            return False
        if self.sim_plan and not self.sim_plan.ready_pattern:
            # QEMU opens its GDB port before it prints anything; give it a moment.
            QTimer.singleShot(400, self._server_timeout)
        else:
            QTimer.singleShot(60000 if self.sim_plan else 10000, self._server_timeout)
        if self.sim_plan and self.sim_plan.serial_logs:
            self._serial_pos = {k: 0 for k in self.sim_plan.serial_logs}
            self._serial_timer = QTimer(self)
            self._serial_timer.timeout.connect(self._poll_serial)
            self._serial_timer.start(200)
        return True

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
        """Where memory can be read while the program runs (Logic Analyzer, live RTOS graphs)."""
        if self.sim_plan is not None:
            return self.sim_plan.live
        if self.target.debug.probe == "openocd":
            from forgem.core.simulator import live_port
            argv = getattr(self, "server_argv", [])
            for i, a in enumerate(argv):          # the TCL port OpenOCD was really started with
                if a.startswith("tcl_port ") and a.split()[1].isdigit():
                    return "openocd", int(a.split()[1])
            return "openocd", live_port(self.target.debug.gdb_port, "openocd")
        return None

    @property
    def simulated(self) -> bool:
        return self.target.debug.probe in flasher.SIMULATOR_PROBES

    def _server_output(self) -> None:
        text = bytes(self.server.readAllStandardOutput()).decode("utf-8", "replace")
        for line in text.splitlines():
            if line.strip():
                self.message.emit(line, "out")
        ready = re.search(self.sim_plan.ready_pattern, text) if self.sim_plan and self.sim_plan.ready_pattern \
            else _LISTENING.search(text)
        if not self._server_ready and ready:
            self._server_ready = True
            self._start_gdb()

    def _server_timeout(self) -> None:
        if not self._server_ready and self.state == "starting":
            if not self.simulated:
                self.message.emit("GDB server did not report 'listening' within 10 s; trying to connect anyway.",
                                  "info")
            self._server_ready = True
            self._start_gdb()

    def _start_gdb(self) -> None:
        elf = self.project.elf_path(self.target)
        args = ["--interpreter=mi2", "-nx", "-q", elf]
        self.message.emit(f"$ {self.tc.gdb} {' '.join(args)}", "cmd")
        self.gdb.setWorkingDirectory(self.project.directory)
        self.gdb.start(self.tc.gdb, args)
        self.ctl.setup()
        host = "127.0.0.1" if self.simulated else "localhost"
        port = self.sim_plan.gdb_port if self.sim_plan and self.sim_plan.gdb_port else self.target.debug.gdb_port
        self.ctl.connect_remote(host, port, self._connected, extended=not self.simulated)

    def _connected(self, rec: MiRecord) -> None:
        if rec.is_error:
            self._fail(f"Could not connect to the GDB server: {rec.error_message}")
            return
        if self.simulated:
            # The simulator loaded the ELF itself and waits at the reset vector.
            self.message.emit("Connected to the simulator; program loaded.", "ok")
            self._loaded(MiRecord("result", "done"))
            return
        self.message.emit("Connected to target, loading program...", "info")
        self.ctl.monitor("reset halt")
        self.ctl.load(self._loaded)

    def _loaded(self, rec: MiRecord) -> None:
        if rec.is_error:
            self._fail(f"Loading failed: {rec.error_message}")
            return
        if not self.simulated:
            self.message.emit("Program loaded.", "ok")
            self.ctl.monitor("reset halt")
        if self.breakpoint_manager is not None:
            self.breakpoint_manager.install_startup(self._breakpoints_ready)
        else:
            for path, line in self._initial_breakpoints:
                self.insert_breakpoint(path, line)
            self._breakpoints_ready()

    def _breakpoints_ready(self) -> None:
        if self.target.debug.run_to_main:
            self.ctl.break_insert("main", temporary=True)
            self.ctl.exec_continue()
        else:
            self.ctl.state = "stopped"
            self.ctl.list_frames(lambda r: self._emit_initial_stop(r))

    def _emit_initial_stop(self, rec: MiRecord) -> None:
        frames = rec.results.get("stack", [])
        self._set_state("stopped")
        self.stopped.emit({"reason": "signal-received", "frame": frames[0] if frames else {}})

    # ---------------------------------------------------- process output
    def _write(self, text: str) -> None:
        self.gdb.write(text.encode("utf-8"))

    def _gdb_output(self) -> None:
        self._buffer += bytes(self.gdb.readAllStandardOutput())
        *lines, self._buffer = self._buffer.split(b"\n")
        for raw in lines:
            self.ctl.feed(raw.decode("utf-8", "replace"))

    def _on_stopped(self, results: dict) -> None:
        self._set_state("stopped" if self.ctl.state != "exited" else "ended")
        pending, self._pending_breaks = self._pending_breaks, []
        for path, line, on in pending:
            self.toggle_breakpoint(path, line, on)
        self.stopped.emit(results)

    def _on_gdb_exit_record(self) -> None:
        self.message.emit("GDB exited.", "info")

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.stateChanged.emit(state)

    def _fail(self, text: str) -> None:
        self.message.emit(text, "error")
        self.stop()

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
    def run(self) -> None:
        if self.state == "stopped":
            self.ctl.exec_continue()

    def halt(self) -> None:
        if self.state == "running":
            self.ctl.exec_interrupt()

    def step_over(self) -> None:
        if self.state == "stopped":
            self.ctl.exec_next()

    def step_into(self) -> None:
        if self.state == "stopped":
            self.ctl.exec_step()

    def step_out(self) -> None:
        if self.state == "stopped":
            self.ctl.exec_finish()

    def step_instruction(self, over: bool = False) -> None:
        """One machine instruction; ``over`` runs a called function to its return."""
        if self.state == "stopped":
            if over:
                self.ctl.exec_next_instruction()
            else:
                self.ctl.exec_step_instruction()

    def reset(self) -> None:
        if self.state == "running":
            self.ctl.exec_interrupt()
        # QEMU's GDB server understands its own monitor command name for a reset
        if not self.simulated:
            cmd = "reset halt"
        elif self.sim_plan and self.sim_plan.backend == "renode":
            cmd = "machine Reset"           # forwarded to the Renode monitor
        else:
            cmd = "system_reset"            # QEMU's own monitor command
        self.ctl.monitor(cmd, lambda _r: self.ctl.list_frames(self._emit_initial_stop))

    def console_command(self, text: str) -> None:
        self.ctl.console(text)

    # -------------------------------------------------------------- stop
    def stop(self) -> None:
        if self._serial_timer is not None:
            self._poll_serial()
            self._serial_timer.stop()
            self._serial_timer = None
        if self.gdb.state() != QProcess.NotRunning:
            try:
                if self.state == "running":
                    self.ctl.exec_interrupt()
                self.ctl.send("-target-disconnect")
                self.ctl.quit()
            except RuntimeError:
                pass
            if not self.gdb.waitForFinished(1500):
                self.gdb.kill()
        if self.server.state() != QProcess.NotRunning:
            self._signal_server("SIGTERM") or self.server.terminate()
            if not self.server.waitForFinished(1500):
                self._signal_server("SIGKILL") or self.server.kill()
                self.server.waitForFinished(1500)
        self._signal_server("SIGKILL")            # helpers left in the group after the server exited
        self._server_pid = 0
        self._release_simulation()
        if self.state != "ended":
            self._set_state("ended")
            self.ended.emit()

    def _signal_server(self, name: str) -> bool:
        """Send a signal to the server's process group; False when that is not possible."""
        if not (self._server_group and self._server_pid):
            return False
        import signal
        try:
            os.killpg(self._server_pid, getattr(signal, name))
        except (ProcessLookupError, PermissionError):
            return False
        return True

    def _release_simulation(self) -> None:
        """Give back the simulator's ports and delete the work folder its plan created."""
        if self._sim_ports:
            from forgem.engines import ports
            ports.release(*self._sim_ports)
            self._sim_ports = ()
        if self.sim_plan is not None and self.server.state() == QProcess.NotRunning:
            from forgem.core.simulator import discard_workdir
            discard_workdir(self.sim_plan)

    def _gdb_finished(self, *_args) -> None:
        if self.state != "ended":
            self.stop()

    def _server_finished(self, code: int, _status) -> None:
        if self.state not in ("ended",):
            self.message.emit(f"GDB server exited (code {code}).", "error" if code else "info")
            self.stop()
