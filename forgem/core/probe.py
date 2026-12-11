"""Bounded, cancellable execution of a tool's version or feature query.

A probe runs an external program *only* to ask it a question (``--version``,
``-machine help``...).  It never uses a shell, never reads the terminal, never runs in the
workspace and can never run for longer than its deadline: on timeout or cancellation the
whole process tree is killed, and output beyond a fixed size is discarded while it is still
drained so the child cannot block on a full pipe.

:func:`run_probe` never raises; every failure is an outcome in the returned
:class:`ProbeResult`. On POSIX the engine guardian (:mod:`forgem.engines.guardian`) leads the
probe's process group, so the tool and its helpers also end if ForgeM itself is killed while
the probe is running. On Windows a launcher joins a kill-on-close Job Object before it can
start the probe.
"""

from __future__ import annotations

import enum
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT = 8.0
MAX_OUTPUT_BYTES = 64 * 1024
_POLL_SECONDS = 0.02
_DRAIN_SECONDS = 0.25
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_GUARDIAN_START_ERROR = "forgem: could not start "


class ProbeOutcome(str, enum.Enum):
    OK = "ok"
    EXIT_ERROR = "exit-error"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    NOT_STARTED = "not-started"


@dataclass(frozen=True)
class ProbeResult:
    argv: tuple[str, ...]
    outcome: ProbeOutcome
    exit_code: int | None = None
    output: str = ""
    seconds: float = 0.0
    truncated: bool = False
    error: str = ""

    @property
    def ran(self) -> bool:
        """The program started and finished on its own (any exit status)."""
        return self.outcome in (ProbeOutcome.OK, ProbeOutcome.EXIT_ERROR)

    @property
    def first_line(self) -> str:
        for line in self.output.splitlines():
            if line.strip():
                return line.strip()[:240]
        return ""


def sanitize(raw: bytes) -> str:
    """Decode untrusted tool output and strip terminal control characters."""
    return _CONTROL.sub("", raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n"))


def probe_environment(base: dict | None = None) -> dict:
    env = dict(os.environ if base is None else base)
    env["LC_ALL"] = "C"
    env["NO_COLOR"] = "1"
    return env


def _unrunnable(program: str, env: dict) -> str:
    """Why ``program`` cannot be executed, or ``""``; the guardian would otherwise report it late."""
    path = program if os.path.dirname(program) else shutil.which(program, path=env.get("PATH", ""))
    if not path:
        return f"{program!r} was not found"
    if not os.path.isfile(path):
        return f"{path!r} is not a file"
    if not os.access(path, os.X_OK):
        return f"{path!r} is not executable"
    return ""


def _kill_group(process: subprocess.Popen, job) -> None:
    if os.name == "nt":
        if job is not None:
            try:
                job.close()
            except OSError:
                pass
        try:
            process.kill()
        except OSError:
            pass
        return
    import signal
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class _Reader(threading.Thread):
    def __init__(self, stream, limit: int) -> None:
        super().__init__(daemon=True, name="forgem-probe-reader")
        self.stream = stream
        self.limit = limit
        self.data = bytearray()
        self.truncated = False

    def run(self) -> None:
        try:
            with self.stream:
                while chunk := self.stream.read(4096):
                    room = self.limit - len(self.data)
                    if room > 0:
                        self.data += chunk[:room]
                    if len(chunk) > max(room, 0):
                        self.truncated = True
        except (OSError, ValueError):
            return


def run_probe(argv, timeout: float = DEFAULT_TIMEOUT, max_bytes: int = MAX_OUTPUT_BYTES,
              cancel: threading.Event | None = None, cwd: str | None = None,
              env: dict | None = None) -> ProbeResult:
    """Run ``argv`` once and report what happened.  Never raises."""
    command = tuple(str(part) for part in argv)
    if os.name == "nt" and command and command[0]:
        if cancel is not None and cancel.is_set():
            return ProbeResult(command, ProbeOutcome.CANCELLED)
        try:
            with tempfile.TemporaryDirectory(prefix="forgem-probe-") as directory:
                return _run_probe(command, timeout, max_bytes, cancel, cwd, env,
                                  startup_error=Path(directory) / "startup-error")
        except OSError as exc:
            return ProbeResult(command, ProbeOutcome.NOT_STARTED, error=str(exc))
    return _run_probe(command, timeout, max_bytes, cancel, cwd, env)


def _run_probe(command, timeout, max_bytes, cancel, cwd, env, startup_error=None) -> ProbeResult:
    started = time.monotonic()

    def finish(outcome, code=None, output=b"", truncated=False, error=""):
        return ProbeResult(command, outcome, code, sanitize(output), time.monotonic() - started, truncated, error)

    if not command or not command[0]:
        return finish(ProbeOutcome.NOT_STARTED, error="no executable was given")
    if cancel is not None and cancel.is_set():
        return finish(ProbeOutcome.CANCELLED)
    options: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
                     "cwd": cwd or tempfile.gettempdir(), "env": probe_environment(env), "shell": False}
    if startup_error is not None:
        return _run_windows(command, timeout, max_bytes, cancel, options, startup_error, started, finish)
    return _run_posix(command, timeout, max_bytes, cancel, options, started, finish)


def _run_windows(command, timeout, max_bytes, cancel, options, startup_error, started, finish) -> ProbeResult:
    from forgem.engines.windows_job import Job, guarded_command
    try:
        job = Job()
    except OSError as exc:
        return finish(ProbeOutcome.NOT_STARTED, error=f"Could not create a probe Job Object: {exc}")
    argv = guarded_command(list(command), startup_error=startup_error)
    options["stdin"] = subprocess.PIPE
    options["creationflags"] = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) |
                                getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        process = subprocess.Popen(argv, **options)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        try:
            job.close()
        except OSError:
            pass
        return finish(ProbeOutcome.NOT_STARTED, error=str(exc))
    try:
        job.assign(process)
        with process.stdin:
            if cancel is None or not cancel.is_set():
                process.stdin.write(b"start\n")
    except OSError as exc:
        _kill_group(process, job)
        if not process.stdin.closed:
            process.stdin.close()
        process.stdout.close()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            return finish(ProbeOutcome.TIMEOUT, error="the launcher did not exit after being killed")
        return finish(ProbeOutcome.NOT_STARTED, error=f"Could not start an owned probe: {exc}")
    reader = _Reader(process.stdout, max_bytes)
    reader.start()
    deadline = started + max(timeout, 0.01)
    outcome = None
    try:
        while process.poll() is None:
            if cancel is not None and cancel.is_set():
                outcome = ProbeOutcome.CANCELLED
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                outcome = ProbeOutcome.TIMEOUT
                break
            time.sleep(min(remaining, _POLL_SECONDS))
        if outcome is not None:
            _kill_group(process, job)
        process.wait(5)
    except subprocess.TimeoutExpired:
        return finish(ProbeOutcome.TIMEOUT, error="the program did not exit after being killed")
    finally:
        try:
            job.close()
        except OSError:
            pass
    reader.join(_DRAIN_SECONDS)
    data, truncated = bytes(reader.data), reader.truncated or reader.is_alive()
    if outcome is not None:
        return finish(outcome, None, data, truncated)
    if cancel is not None and cancel.is_set():
        return finish(ProbeOutcome.CANCELLED, None, data, truncated)
    if startup_error.is_file():
        return finish(ProbeOutcome.NOT_STARTED, error=startup_error.read_text(encoding="utf-8"))
    code = process.returncode
    return finish(ProbeOutcome.OK if code == 0 else ProbeOutcome.EXIT_ERROR, code, data, truncated)


def _run_posix(command, timeout, max_bytes, cancel, options, started, finish) -> ProbeResult:
    """Run the tool under the engine guardian, which leads the process group.

    The guardian's standard input is a pipe only this process writes to: if ForgeM dies, the
    kernel closes it and the guardian ends the group. The tool's exit status arrives on a
    private status pipe; the group is then killed before the unreaped guardian is collected,
    so helpers that outlive the tool never escape and the group ID cannot be recycled."""
    from forgem.engines.guardian import EXIT_CODE, EXIT_NOT_STARTED, guarded_command
    from forgem.engines.session import LeaderWatch
    if not LeaderWatch.supported():
        return finish(ProbeOutcome.NOT_STARTED, error="safe probe ownership requires waitid or kqueue")
    problem = _unrunnable(command[0], options["env"])
    if problem:
        return finish(ProbeOutcome.NOT_STARTED, error=problem)
    status_read, status_write = os.pipe()
    try:
        os.set_blocking(status_read, False)
        options.update(stdin=subprocess.PIPE, start_new_session=True, pass_fds=(status_write,))
        process = subprocess.Popen(guarded_command(list(command), status_write), **options)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        os.close(status_read)
        return finish(ProbeOutcome.NOT_STARTED, error=str(exc))
    finally:
        os.close(status_write)
    try:
        watch = LeaderWatch(process.pid)
    except OSError as exc:
        _kill_group(process, None)
        os.close(status_read)
        process.stdin.close()
        process.stdout.close()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            pass
        return finish(ProbeOutcome.NOT_STARTED, error=str(exc))
    reader = _Reader(process.stdout, max_bytes)
    reader.start()
    deadline = started + max(timeout, 0.01)
    outcome = None
    code = None
    reported = False
    try:
        while True:
            try:
                data = os.read(status_read, EXIT_CODE.size)
            except BlockingIOError:
                data = None
            if data is not None:
                if len(data) == EXIT_CODE.size:
                    code, = EXIT_CODE.unpack(data)
                    reported = True
                break
            if watch.peek():
                break
            if cancel is not None and cancel.is_set():
                outcome = ProbeOutcome.CANCELLED
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                outcome = ProbeOutcome.TIMEOUT
                break
            select.select([status_read], [], [], min(remaining, _POLL_SECONDS))
        _kill_group(process, None)
        process.stdin.close()
        process.wait(5)
    except subprocess.TimeoutExpired:
        return finish(ProbeOutcome.TIMEOUT, error="the program did not exit after being killed")
    finally:
        watch.close()
        os.close(status_read)
    reader.join(_DRAIN_SECONDS)
    data, truncated = bytes(reader.data), reader.truncated or reader.is_alive()
    if outcome is not None:
        return finish(outcome, None, data, truncated)
    if cancel is not None and cancel.is_set():
        return finish(ProbeOutcome.CANCELLED, None, data, truncated)
    if not reported:
        return finish(ProbeOutcome.NOT_STARTED, error="the probe supervisor exited without reporting the "
                      f"tool's exit status (code {process.returncode})")
    if code == EXIT_NOT_STARTED and sanitize(data).startswith(_GUARDIAN_START_ERROR):
        return finish(ProbeOutcome.NOT_STARTED, error=sanitize(data).strip()[:240])
    return finish(ProbeOutcome.OK if code == 0 else ProbeOutcome.EXIT_ERROR, code, data, truncated)


def python_probe(code: str) -> list[str]:
    """argv that runs ``code`` with the current interpreter (portable test and tool helper)."""
    return [sys.executable, "-I", "-c", code]
