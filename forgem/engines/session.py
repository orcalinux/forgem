"""One simulator process, from its plan to its cleanup.

States (``SessionState``)::

    CREATED -> CONFIGURING -> READY -> STARTING -> PAUSED <-> RUNNING
                    |                     |          |          |
                    v                     v          v          v
                  FAILED <--------------- + -------- + -------- +
                    |                     STOPPING -> STOPPED -> DISPOSED
                    +-- (stop while planning) --^

* CONFIGURING: an adapter is turning the target into a plan.
* READY: the plan exists, no process yet.
* STARTING: the process runs; ForgeM waits for its GDB server.
* PAUSED / RUNNING: the target CPU is halted or executing.  Engines start
  halted, waiting for the debugger; whoever drives GDB reports changes with
  :meth:`SimulationSession.mark_running` and :meth:`~SimulationSession.mark_halted`.
  The session never guesses target execution from the process alone.
* FAILED keeps the reason in :attr:`SimulationSession.failure`.
* STOPPING straight from CONFIGURING: the owner cancelled while the plan was
  still being made (a cancellation, not a failure).
* DISPOSED: the process is gone, its ports are released and a work folder the
  plan owns (Renode's generated scripts) is deleted.

:meth:`SimulationSession.cancel` may be called from any thread.  It aborts a
:meth:`~SimulationSession.start` that has not created the process yet, or
one that is still waiting for the GDB server.

The process runs in its own process group, so stopping it also stops any helper
it started.  Stop sends SIGTERM to the group, waits, then SIGKILL.

If ForgeM itself dies abruptly, the engine must not outlive it.  On Linux and
macOS the group's leader is a small guardian (:mod:`forgem.engines.guardian`)
that starts the engine and holds a pipe whose only writer is ForgeM: when the
kernel closes it, the guardian ends the group. A separate pipe reports engine
exit without ending supervision of its helpers. On Windows the kill-on-close
Job Object does the same (:mod:`forgem.engines.windows_job`).

ForgeM does not reap the group leader until the group has been killed: the
unreaped leader keeps its process-group ID reserved, so the group can still be
signalled after the leader exits without hitting a recycled ID.  Linux watches
the leader with ``waitid(WNOWAIT)``; macOS and the BSDs use a kqueue
``NOTE_EXIT`` filter.  A POSIX system with neither refuses to start an engine.
"""

from __future__ import annotations

import enum
import os
import re
import select
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Callable

from forgem.engines import ports
from forgem.engines.guardian import EXIT_CODE

_HAVE_WAITID = hasattr(os, "waitid") and hasattr(os, "WNOWAIT")
#: macOS only reports the exit status with NOTE_EXITSTATUS; the BSDs always do.
_NOTE_EXITSTATUS = getattr(select, "KQ_NOTE_EXITSTATUS", 0x04000000 if sys.platform == "darwin" else 0)


class LeaderWatch:
    """Tell whether a child process has exited, without reaping it."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.exited = False
        self.code: int | None = None
        self._kq = None
        if _HAVE_WAITID:
            return
        self._kq = select.kqueue()
        event = select.kevent(pid, filter=select.KQ_FILTER_PROC, flags=select.KQ_EV_ADD,
                              fflags=select.KQ_NOTE_EXIT | _NOTE_EXITSTATUS)
        try:
            self._kq.control([event], 0, 0)
        except ProcessLookupError:       # already a zombie: exited, status unknown until reaped
            self.exited = True
        except BaseException:
            self.close()
            raise

    @staticmethod
    def supported() -> bool:
        return _HAVE_WAITID or hasattr(select, "kqueue")

    def peek(self) -> bool:
        """True once the process has exited; :attr:`code` then holds its exit code if known."""
        if self.exited:
            return True
        if self._kq is None:
            status = os.waitid(os.P_PID, self.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if status is None:
                return False
            self.code = status.si_status if status.si_code == os.CLD_EXITED else -status.si_status
        else:
            events = self._kq.control(None, 1, 0)
            if not events:
                return False
            try:
                self.code = os.waitstatus_to_exitcode(events[0].data)
            except ValueError:
                self.code = None
        self.exited = True
        return True

    def close(self) -> None:
        if self._kq is not None:
            self._kq.close()
            self._kq = None


def signal_group(pgid: int, signum: int) -> None:
    """Send ``signum`` to a process group this session owns.

    ESRCH means the group is gone.  EPERM means no member took the signal: macOS
    returns it when every member left is a zombie (xnu ``killpg1`` answers EPERM
    when it signalled nobody), which is normal once the unreaped leader and its
    helpers have exited.  Either way there is nothing left to deliver; a live
    leader that refuses signals still fails the bounded wait that follows.
    """
    try:
        os.killpg(pgid, signum)
    except (ProcessLookupError, PermissionError):
        pass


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
    S.CONFIGURING: frozenset({S.READY, S.STOPPING, S.FAILED}),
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

#: how long a start that found its engine already ended waits for the last output lines (the
#: reason it gives, such as the guardian's "could not start") before it reports the failure;
#: bounded because a helper the engine started can keep the output pipe open.  The exit
#: watcher does not wait: it moves the session to FAILED as soon as the engine ends.
EXIT_OUTPUT_GRACE_S = 2.0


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
        #: why ForgeM stopped the process early (:meth:`kill`), "" otherwise
        self.kill_reason = ""
        #: the ready pattern was seen (False when ``start(require_ready=False)`` went on without it)
        self.ready_seen = False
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
        self._watch: LeaderWatch | None = None
        self._status_fd: int | None = None
        self._exit_event = threading.Event()
        self._cancel = threading.Event()
        self._job = None

    # ------------------------------------------------------------ state
    @property
    def state(self) -> SessionState:
        return self.machine.state

    def _fail(self, reason: str) -> None:
        if self.machine.advance_if(S.FAILED, reason):
            self.failure = reason

    def cancel(self) -> None:
        """Abort a start in progress; thread-safe.  Stopping and disposing stay the caller's job."""
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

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
    def start(self, ready_timeout: float = 60.0, wall_clock_limit: float | None = None,
              require_ready: bool = True) -> bool:
        """Start the process and wait until its GDB server is up.

        Returns True in PAUSED (target halted, waiting for the debugger).  On
        failure the session is FAILED, the process is stopped and
        :attr:`failure` says why.  ``wall_clock_limit`` kills the process if the
        whole session lasts longer (sets :attr:`watchdog_fired`).

        ``require_ready=False`` accepts a process that is still alive when
        ``ready_timeout`` runs out without printing the ready pattern
        (:attr:`ready_seen` stays False).  After :meth:`cancel` it returns
        False: in READY when the process was never created, otherwise STOPPED
        with the process group stopped.
        """
        plan = self.plan
        self.ready_seen = False
        if self._cancel.is_set():
            return False
        self.machine.advance(S.STARTING)
        self._ready_re = re.compile(plan.ready_pattern) if plan.ready_pattern else None
        try:
            if os.name == "posix" and not LeaderWatch.supported():
                raise OSError("safe process-group ownership requires waitid/WNOWAIT or kqueue on this platform")
            if os.name == "nt":
                from forgem.engines.windows_job import Job, guarded_command
                self._job = Job()
                self._proc = self._launch(guarded_command(plan.argv))
            else:
                from forgem.engines.guardian import guarded_command
                self._status_fd, status_write = os.pipe()
                try:
                    os.set_blocking(self._status_fd, False)
                    self._proc = self._launch(guarded_command(plan.argv, status_write),
                                              pass_fds=(status_write,), start_new_session=True)
                finally:
                    os.close(status_write)
                self._group_owned = True
                try:
                    self._watch = LeaderWatch(self._proc.pid)
                except OSError:
                    self._kill_group(grace=0)
                    raise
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
                if self._cancel.is_set():
                    break
                if not self.alive():
                    self._drain.join(EXIT_OUTPUT_GRACE_S)   # the ready line may be among the last ones
                    ready = self._ready_event.is_set()
                    break
            self.ready_seen = ready
            if not ready and not require_ready and self.alive() and not self._cancel.is_set():
                ready = True
        else:
            self._cancel.wait(0.3)
            ready = self.alive()
        if self._cancel.is_set():
            if self.machine.advance_if(S.STOPPING, "cancelled"):
                self._kill_group(grace=0)
                self.machine.advance(S.STOPPED, "cancelled")
            else:
                self._kill_group(grace=0)
            return False
        if not ready or not self.alive():
            if not self.alive():
                self._drain.join(EXIT_OUTPUT_GRACE_S)       # its last lines say why it ended
            tail = self.tail(5).strip()[:300]
            if self.state is S.STARTING:
                if self.alive():
                    self._fail(f"{plan.backend} did not start its GDB server within {ready_timeout:g} s: {tail}")
                else:
                    self._fail(f"{plan.backend} exited: {tail}")
            elif tail and tail not in self.failure:
                self.failure = f"{self.failure}: {tail}"
            self._kill_group()
            return False
        return self.machine.advance_if(S.PAUSED, "waiting for the debugger")

    def _launch(self, argv: list[str], **options) -> subprocess.Popen:
        engine_env = getattr(self.plan, "env", None)
        if engine_env:
            options["env"] = {**os.environ, **engine_env}
        return subprocess.Popen(argv, cwd=self.plan.workdir or self.cwd or None, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                **options)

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
            if self.watchdog_fired:
                why = "stopped by the wall-clock limit"
            elif self.kill_reason:
                why = f"stopped: {self.kill_reason}"
            elif self.exit_code is None:
                why = "exited"
            else:
                why = f"exited with code {self.exit_code}"
            self._fail(f"{self.plan.backend} {why}")

    def _watchdog_kill(self) -> None:
        if self.state in ACTIVE:
            self.watchdog_fired = True
            self.kill("the wall-clock limit was reached")

    def kill(self, reason: str) -> None:
        """Stop the process at once, from any thread, because a limit was reached (:attr:`kill_reason`)."""
        if self.state in ACTIVE:
            self.kill_reason = reason
            self._kill_group(grace=0)

    def alive(self) -> bool:
        with self._cleanup_lock:
            proc = self._proc
            if proc is None or self._leader_reaped:
                return False
            if self._group_owned:
                self._read_status()
                if self.exit_code is not None:
                    return False
            if self._watch is None:
                if self._group_owned:
                    return True
                self.exit_code = proc.poll()
                return self.exit_code is None
            if not self._watch.peek():
                return True
            self.exit_code = self._watch.code
            return False

    def _read_status(self) -> None:
        if self._status_fd is None:
            return
        try:
            data = os.read(self._status_fd, EXIT_CODE.size)
        except BlockingIOError:
            return
        self._close_status()
        if data:
            self.exit_code, = EXIT_CODE.unpack(data)

    def _close_status(self) -> None:
        if self._status_fd is not None:
            os.close(self._status_fd)
            self._status_fd = None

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
        """Serial output so far: Renode's UART log files, or QEMU's console (its standard output).

        A recorded run's capture pipes are skipped: opening one would wait for a writer and
        reading it would take bytes from the recorder (use ``RunRecording.serial_summary``)."""
        import stat
        result: dict[str, bytes] = {}
        for name, path in (self.plan.serial_logs if self.plan else {}).items():
            try:
                if not stat.S_ISREG(os.stat(path).st_mode):
                    continue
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
                self._close_status()
                if self._job is not None:
                    self._job.close()
                    self._job = None
                return
            if self._group_owned:
                signal_group(proc.pid, signal.SIGTERM)
                deadline = time.monotonic() + grace
                while self.alive() and time.monotonic() < deadline:
                    time.sleep(min(0.02, max(0, deadline - time.monotonic())))
                signal_group(proc.pid, signal.SIGKILL)
                self._group_owned = False
            elif self._job is not None:
                self._job.close()
                self._job = None
                if proc.poll() is None:
                    proc.kill()
            elif not self._leader_reaped and proc.poll() is None:
                proc.terminate()
            try:
                launcher_code = proc.wait(timeout=5)
                self._read_status()
                if self.exit_code is None:
                    self.exit_code = launcher_code
            finally:
                self._leader_reaped = proc.returncode is not None
                if self._leader_reaped and self._watch is not None:
                    self._watch.close()
                self._close_status()
                if proc.stdin is not None and not proc.stdin.closed:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                self._exit_event.set()

    def stop(self, grace: float = 5.0) -> None:
        """Stop the process.  From FAILED it only makes sure the process is gone."""
        if self.machine.advance_if(S.STOPPING):
            self._kill_group(grace)
            self.machine.advance(S.STOPPED, f"exit code {self.exit_code if self._proc else '-'}")
        else:
            self._kill_group(grace)

    def dispose(self, grace: float = 5.0) -> None:
        """Stop, release the ports and delete the work folder the plan owns.  Safe to call twice."""
        if self.state is S.DISPOSED:
            return
        if self._watchdog is not None:
            self._watchdog.cancel()
        if self.state in ACTIVE:
            self.stop(grace)
        else:
            self._kill_group(grace)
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
