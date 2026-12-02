"""One simulator process, from its plan to its cleanup.

States (``SessionState``)::

    CREATED -> CONFIGURING -> READY -> STARTING -> PAUSED <-> RUNNING
                    |                     |          |          |
                    v                     v          v          v
                  FAILED <--------------- + -------- + -------- +
                                          STOPPING -> STOPPED -> DISPOSED

* CONFIGURING: an adapter is turning the target into a plan.
* READY: the plan exists, no process yet.
* STARTING: the process runs; ForgeM waits for its GDB server.
* PAUSED / RUNNING: the target CPU is halted or executing.  Engines start
  halted, waiting for the debugger; whoever drives GDB reports changes with
  :meth:`SimulationSession.mark_running` and :meth:`~SimulationSession.mark_halted`.
  The session never guesses target execution from the process alone.
* FAILED keeps the reason in :attr:`SimulationSession.failure`.
* DISPOSED: the process is gone, its ports are released and a work folder the
  plan owns (Renode's generated scripts) is deleted.

The process runs in its own process group, so stopping it also stops any helper
it started.  Stop sends SIGTERM to the group, waits, then SIGKILL.
"""

from __future__ import annotations

import enum
import os
import re
import signal
import subprocess
import threading
import time
from collections import deque
from typing import Callable

from forgem.engines import ports


class SessionState(str, enum.Enum):
    CREATED = "created"
    CONFIGURING = "configuring"
    READY = "ready"
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    DISPOSED = "disposed"


S = SessionState
TRANSITIONS: dict[SessionState, frozenset[SessionState]] = {
    S.CREATED: frozenset({S.CONFIGURING, S.DISPOSED}),
    S.CONFIGURING: frozenset({S.READY, S.FAILED}),
    S.READY: frozenset({S.STARTING, S.DISPOSED}),
    S.STARTING: frozenset({S.PAUSED, S.RUNNING, S.STOPPING, S.FAILED}),
    S.PAUSED: frozenset({S.RUNNING, S.STOPPING, S.FAILED}),
    S.RUNNING: frozenset({S.PAUSED, S.STOPPING, S.FAILED}),
    S.STOPPING: frozenset({S.STOPPED, S.FAILED}),
    S.STOPPED: frozenset({S.DISPOSED}),
    S.FAILED: frozenset({S.DISPOSED}),
    S.DISPOSED: frozenset(),
}
#: States in which the engine process is expected to be alive.
ACTIVE = frozenset({S.STARTING, S.PAUSED, S.RUNNING})


class InvalidTransition(RuntimeError):
    pass


class SessionStateMachine:
    """Thread-safe state holder that refuses transitions not in :data:`TRANSITIONS`."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = S.CREATED
        self.history: list[tuple[SessionState, str]] = [(S.CREATED, "")]
        self._listeners: list[Callable[[SessionState, SessionState, str], None]] = []

    @property
    def state(self) -> SessionState:
        return self._state

    def can(self, new: SessionState) -> bool:
        return new in TRANSITIONS[self._state]

    def subscribe(self, listener: Callable[[SessionState, SessionState, str], None]) -> None:
        self._listeners.append(listener)

    def advance(self, new: SessionState, reason: str = "") -> None:
        with self._lock:
            old = self._state
            if new not in TRANSITIONS[old]:
                raise InvalidTransition(f"session cannot go from {old.value} to {new.value}")
            self._state = new
            self.history.append((new, reason))
        for listener in list(self._listeners):
            listener(old, new, reason)

    def advance_if(self, new: SessionState, reason: str = "") -> bool:
        """:meth:`advance` when allowed; False (and no change) otherwise."""
        with self._lock:
            if not self.can(new):
                return False
            self.advance(new, reason)
            return True


class SimulationSession:
    """Run a :class:`~forgem.core.simulator.SimPlan` and own everything it creates."""

    def __init__(self, engine_id: str, cwd: str = "", max_lines: int = 4000,
                 on_line: Callable[[str], None] | None = None) -> None:
        self.engine_id = engine_id
        self.cwd = cwd
        self.plan = None
        self.machine = SessionStateMachine()
        self.failure = ""
        self.exit_code: int | None = None
        self.watchdog_fired = False
        self._on_line = on_line
        self._lines: deque[str] = deque(maxlen=max_lines)
        self._lines_lock = threading.Lock()
        self._ready_event = threading.Event()
        self._ready_re: re.Pattern | None = None
        self._proc: subprocess.Popen | None = None
        self._drain: threading.Thread | None = None
        self._watchdog: threading.Timer | None = None
        self._ports: tuple[int, ...] = ()
        self._cleanup_lock = threading.RLock()
        self._group_owned = False
        self._leader_reaped = False
        self._exit_event = threading.Event()
        self._job = None

    # ------------------------------------------------------------ state
    @property
    def state(self) -> SessionState:
        return self.machine.state

    def _fail(self, reason: str) -> None:
        if self.machine.advance_if(S.FAILED, reason):
            self.failure = reason

    # ---------------------------------------------------------- planning
    def configure(self, make_plan: Callable[[], object]) -> object:
        """Build the plan with ``make_plan``; a raised error moves the session to FAILED and propagates."""
        self.machine.advance(S.CONFIGURING)
        try:
            plan = make_plan()
        except Exception as exc:
            self._fail(str(exc))
            raise
        self.use_plan(plan)
        return plan

    def use_plan(self, plan) -> None:
        if self.state is S.CREATED:
            self.machine.advance(S.CONFIGURING)
        self.plan = plan
        live = plan.live[1] if plan.live else 0
        self._ports = tuple(p for p in (plan.gdb_port, live) if p)
        ports.reserve(*self._ports)
        self.machine.advance(S.READY, plan.board)

    # ----------------------------------------------------------- running
    def start(self, ready_timeout: float = 60.0, wall_clock_limit: float | None = None) -> bool:
        """Start the process and wait until its GDB server is up.

        Returns True in PAUSED (target halted, waiting for the debugger).  On
        failure the session is FAILED, the process is stopped and
        :attr:`failure` says why.  ``wall_clock_limit`` kills the process if the
        whole session lasts longer (sets :attr:`watchdog_fired`).
        """
        plan = self.plan
        self.machine.advance(S.STARTING)
        self._ready_re = re.compile(plan.ready_pattern) if plan.ready_pattern else None
        try:
            if os.name == "posix" and not hasattr(os, "WNOWAIT"):
                raise OSError("safe process-group ownership requires waitid/WNOWAIT on this platform")
            argv = plan.argv
            options = {}
            if os.name == "nt":
                from forgem.engines.windows_job import Job, guarded_command
                self._job = Job()
                argv = guarded_command(plan.argv)
                options["stdin"] = subprocess.PIPE
            else:
                options["stdin"] = subprocess.DEVNULL
            self._proc = subprocess.Popen(
                argv, cwd=plan.workdir or self.cwd or None,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                start_new_session=(os.name == "posix"), **options)
            self._group_owned = os.name == "posix"
            if self._job is not None:
                self._job.assign(self._proc)
                self._proc.stdin.write("start\n")
                self._proc.stdin.flush()
                self._proc.stdin.close()
        except OSError as exc:
            self._fail(f"{plan.backend} could not start: {exc}")
            self._kill_group(grace=0)
            return False
        if wall_clock_limit:
            self._watchdog = threading.Timer(wall_clock_limit, self._watchdog_kill)
            self._watchdog.daemon = True
            self._watchdog.start()
        self._drain = threading.Thread(target=self._drain_output, name=f"{self.engine_id}-output", daemon=True)
        self._drain.start()
        threading.Thread(target=self._wait_exit, name=f"{self.engine_id}-exit", daemon=True).start()
        if self._ready_re is not None:
            deadline = time.monotonic() + ready_timeout
            ready = False
            while time.monotonic() < deadline:
                if self._ready_event.wait(0.05):
                    ready = True
                    break
                if not self.alive():
                    self._drain.join(1)          # the ready line may be among the last ones
                    ready = self._ready_event.is_set()
                    break
        else:
            time.sleep(0.3)
            ready = self.alive()
        if not ready or not self.alive():
            tail = self.tail(5).strip()[:300]
            if self.state is S.STARTING:
                if self.alive():
                    self._fail(f"{plan.backend} did not start its GDB server within {ready_timeout:.0f} s: {tail}")
                else:
                    self._fail(f"{plan.backend} exited: {tail}")
            elif tail and tail not in self.failure:
                self.failure = f"{self.failure}: {tail}"
            self._kill_group()
            return False
        return self.machine.advance_if(S.PAUSED, "waiting for the debugger")

    def _drain_output(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        for line in proc.stdout:
            with self._lines_lock:
                self._lines.append(line)
            if self._ready_re is not None and not self._ready_event.is_set() and self._ready_re.search(line):
                self._ready_event.set()
            if self._on_line is not None:
                try:
                    self._on_line(line)
                except Exception:            # a consumer's bug must not stop the drain
                    pass

    def _wait_exit(self) -> None:
        # Separate from the drain: a helper the engine started can keep its output
        # pipe open after the engine itself has exited.
        proc = self._proc
        assert proc is not None
        while self.alive():
            self._exit_event.wait(0.02)
        if self.state in ACTIVE:
            why = "stopped by the wall-clock limit" if self.watchdog_fired else f"exited with code {self.exit_code}"
            self._fail(f"{self.plan.backend} {why}")

    def _watchdog_kill(self) -> None:
        if self.state in ACTIVE:
            self.watchdog_fired = True
            self._kill_group(grace=0)

    def alive(self) -> bool:
        with self._cleanup_lock:
            proc = self._proc
            if proc is None:
                return False
            if os.name != "posix" or self._leader_reaped:
                code = proc.poll()
            else:
                status = os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                if status is None:
                    return True
                code = status.si_status if status.si_code == os.CLD_EXITED else -status.si_status
            self.exit_code = code
            return code is None

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    def mark_running(self) -> None:
        self.machine.advance_if(S.RUNNING)

    def mark_halted(self, reason: str = "") -> None:
        self.machine.advance_if(S.PAUSED, reason)

    # ------------------------------------------------------------ output
    def output(self) -> str:
        with self._lines_lock:
            return "".join(self._lines)

    def tail(self, count: int) -> str:
        with self._lines_lock:
            return "".join(list(self._lines)[-count:])

    def serial(self) -> dict[str, bytes]:
        """Serial output so far: Renode's UART log files, or QEMU's console (its standard output)."""
        result: dict[str, bytes] = {}
        for name, path in (self.plan.serial_logs if self.plan else {}).items():
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if data:
                result[name] = data
        if self.plan is not None and not self.plan.serial_logs:
            text = self.output().encode()
            if text.strip():
                result["serial"] = text
        return result

    # ----------------------------------------------------------- stopping
    def _kill_group(self, grace: float = 5.0) -> None:
        with self._cleanup_lock:
            proc = self._proc
            if proc is None:
                if self._job is not None:
                    self._job.close()
                    self._job = None
                return
            if self._group_owned:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                deadline = time.monotonic() + grace
                while self.alive() and time.monotonic() < deadline:
                    time.sleep(min(0.02, max(0, deadline - time.monotonic())))
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self._group_owned = False
            elif self._job is not None:
                self._job.close()
                self._job = None
                if proc.poll() is None:
                    proc.kill()
            elif not self._leader_reaped and proc.poll() is None:
                proc.terminate()
            try:
                self.exit_code = proc.wait(timeout=5)
            finally:
                self._leader_reaped = proc.returncode is not None
                self._exit_event.set()

    def stop(self, grace: float = 5.0) -> None:
        """Stop the process.  From FAILED it only makes sure the process is gone."""
        if self.machine.advance_if(S.STOPPING):
            self._kill_group(grace)
            self.machine.advance(S.STOPPED, f"exit code {self._proc.returncode if self._proc else '-'}")
        else:
            self._kill_group(grace)

    def dispose(self) -> None:
        """Stop, release the ports and delete the work folder the plan owns.  Safe to call twice."""
        if self.state is S.DISPOSED:
            return
        if self._watchdog is not None:
            self._watchdog.cancel()
        if self.state in ACTIVE:
            self.stop()
        else:
            self._kill_group()
        if self._drain is not None:
            self._drain.join(2)
        if self.state is S.CONFIGURING:
            self._fail("disposed while configuring")
        ports.release(*self._ports)
        self._ports = ()
        if self.plan is not None:
            from forgem.core.simulator import discard_workdir
            discard_workdir(self.plan)
        self.machine.advance(S.DISPOSED)

    def __enter__(self) -> "SimulationSession":
        return self

    def __exit__(self, *_exc) -> None:
        self.dispose()
