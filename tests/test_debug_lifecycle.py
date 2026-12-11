"""The IDE debug session on the shared engine lifecycle (ENG-01, ADR 0005).

Real processes throughout: the GDB server is a small Python program, started
through :class:`forgem.engines.session.SimulationSession` like OpenOCD would
be. It has a helper child that ignores SIGTERM on POSIX. GDB is
``tests/fixtures/fake_gdb.py``. The tests check what the session owns, and
what it must not touch, from the outside: process IDs, reserved ports, and an
event loop that keeps ticking while a slow stop is in progress.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import textwrap
import threading
import time

import pytest

pytest.importorskip("PySide6")
import shiboken6  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from conftest import process_gone  # noqa: E402
from fixtures.lifecycle_process import FAKE_GDB, FixtureGdbProcess  # noqa: E402
from forgem.core import flasher  # noqa: E402
from forgem.core.settings import Settings  # noqa: E402
from forgem.core.templates import create_project  # noqa: E402
from forgem.core.toolchain import Toolchain  # noqa: E402
from forgem.engines import ports  # noqa: E402
from forgem.engines.session import SessionState as S  # noqa: E402

FAKE_SERVER = textwrap.dedent("""
    import os, signal, subprocess, sys, time
    from pathlib import Path
    mode, pidfile = sys.argv[1], sys.argv[2]
    helper_code = "import time; print('ready', flush=True); time.sleep(300)"
    if os.name == "posix":
        helper_code = "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); " + helper_code
    if mode == "stubborn" and os.name == "posix":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    helper = subprocess.Popen([sys.executable, "-c", helper_code],
                              stdout=subprocess.PIPE, text=True)
    with helper.stdout:
        assert helper.stdout.readline().strip() == "ready"
    with open(pidfile, "w") as fh:
        fh.write(f"{os.getpid()} {helper.pid}")
    if mode == "exit":
        print("Error: no device found", flush=True)
        sys.exit(3)
    if mode != "silent":
        print("Info : Listening on port 3333 for gdb connections", flush=True)
    if mode == "crash-on-request":
        request = Path(pidfile).with_suffix(".crash")
        deadline = time.monotonic() + 30
        while not request.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert request.exists(), "the test did not request the server crash"
        sys.exit(9)
    time.sleep(300)
""")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def spin(app, until, timeout=15.0) -> bool:
    deadline = time.monotonic() + timeout
    while not until():
        if time.monotonic() > deadline:
            return False
        app.processEvents()
        time.sleep(0.005)
    return True


def gone(pid: int, wait: float = 5.0) -> bool:
    return process_gone(pid, wait)


class Rig:
    """A project, a fake toolchain and a fake GDB server for one test."""

    def __init__(self, tmp_path, monkeypatch) -> None:
        from forgem.ui import debug_session

        self.tmp = tmp_path
        self.monkeypatch = monkeypatch
        self.server_script = tmp_path / "fake server.py"
        self.server_script.write_text(FAKE_SERVER, encoding="utf-8")
        self.server = sys.executable
        self.gdb = FAKE_GDB
        monkeypatch.setattr(debug_session, "QProcess", FixtureGdbProcess)
        self.pidfile = tmp_path / "server.pids"
        self.mode = "ok"
        self.plan_delay = 0.0
        self.project = create_project(str(tmp_path / "dbg"), "dbg", "STM32F103C8", with_release=False)
        os.makedirs(self.project.output_dir(), exist_ok=True)
        with open(self.project.elf_path(), "w") as fh:
            fh.write("fake elf")
        self.planned = 0

        def gdbserver_command(*_args, **_kw):
            self.planned += 1
            if self.plan_delay:
                time.sleep(self.plan_delay)          # a slow plan (Renode's network probe can take seconds)
            return self.server_command()
        monkeypatch.setattr(flasher, "gdbserver_command", gdbserver_command)

    def server_command(self) -> list[str]:
        return [self.server, str(self.server_script), self.mode, str(self.pidfile),
                "-c", f"tcl_port {self.project.target().debug.gdb_port + 3}"]

    @property
    def toolchain(self) -> Toolchain:
        return Toolchain(gdb=self.gdb)

    def session(self, gdb: str | None = None):
        from forgem.ui.debug_session import DebugSession
        tc = Toolchain(gdb=gdb if gdb is not None else self.gdb)
        s = DebugSession(self.project, self.project.target(), tc, Settings())
        rec = Recorder(s)
        return s, rec

    def pids(self, app, timeout=10.0) -> tuple[int, int]:
        assert spin(app, lambda: self.pidfile.exists() and len(self.pidfile.read_text().split()) == 2, timeout)
        leader, helper = map(int, self.pidfile.read_text().split())
        return leader, helper


class Recorder:
    def __init__(self, s) -> None:
        self.states: list[str] = []
        self.stops: list[dict] = []
        self.messages: list[tuple[str, str]] = []
        self.ended = 0
        self.channels = 0
        s.stateChanged.connect(self.states.append)
        s.stopped.connect(self.stops.append)
        s.message.connect(lambda text, kind: self.messages.append((kind, text)))
        s.ended.connect(self._ended)
        s.channelsReady.connect(self._channels)

    def _ended(self) -> None:
        self.ended += 1

    def _channels(self) -> None:
        self.channels += 1

    def errors(self) -> list[str]:
        return [t for k, t in self.messages if k == "error"]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.delenv("FAKE_GDB_ON_EXIT", raising=False)
    monkeypatch.delenv("FAKE_GDB_CONTINUE", raising=False)
    return Rig(tmp_path, monkeypatch)


def lifecycle(s) -> list[S]:
    return [state for state, _ in s.machine.history]


def start_until_halted(app, s, rec) -> None:
    assert s.start([])
    assert spin(app, lambda: s.state == "stopped" or rec.ended), rec.messages
    assert s.state == "stopped", rec.messages


def assert_released(app, rig, s, rec, leader, helper) -> None:
    assert spin(app, lambda: s.state == "ended"), (s.lifecycle, rec.messages)
    assert rec.ended == 1
    assert s.lifecycle is S.DISPOSED and s.server.state is S.DISPOSED
    assert gone(leader) and gone(helper), "an owned GDB server process survived"
    assert not ports.is_reserved(rig.project.target().debug.gdb_port)
    assert s.gdb.state() == s.gdb.ProcessState.NotRunning


# ------------------------------------------------------------- start / stop
def test_start_then_stop_while_halted_releases_everything(app, rig):
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    debugger = s.gdb.processId()
    assert s.lifecycle is S.PAUSED and s.server.state is S.PAUSED
    gdb_port = rig.project.target().debug.gdb_port
    assert ports.is_reserved(gdb_port) and ports.is_reserved(gdb_port + 3)
    assert rec.channels == 1 and s.server_argv == rig.server_command()
    assert s.live_channel() == ("openocd", gdb_port + 3)
    assert debugger and not gone(debugger, 0)
    assert any("Listening on port 3333" in t for k, t in rec.messages if k == "out")
    started = time.monotonic()
    s.stop()
    assert time.monotonic() - started < 0.5, "stop() must not wait on the GUI thread"
    assert s.state == "stopping" and rec.ended == 0
    assert_released(app, rig, s, rec, leader, helper)
    assert gone(debugger) and not ports.is_reserved(gdb_port + 3)
    assert lifecycle(s)[:4] == [S.CREATED, S.CONFIGURING, S.READY, S.STARTING]
    assert lifecycle(s)[-3:] == [S.STOPPING, S.STOPPED, S.DISPOSED] and S.FAILED not in lifecycle(s)
    assert rec.states[0] == "starting" and rec.states[-2:] == ["stopping", "ended"] and "stopped" in rec.states
    assert not rec.errors()


def test_stop_while_running_interrupts_and_detaches(app, rig, monkeypatch):
    monkeypatch.setenv("FAKE_GDB_CONTINUE", "run")    # run-to-main leaves the target running
    s, rec = rig.session()
    assert s.start([])
    assert spin(app, lambda: s.state == "running"), rec.messages
    leader, helper = rig.pids(app)
    assert s.lifecycle is S.RUNNING and s.server.state is S.RUNNING
    stops_before = len(rec.stops)
    s.stop()
    assert_released(app, rig, s, rec, leader, helper)
    sent = [line.split("-", 1)[-1] for line in s.ctl.sent]
    assert sent[-3:] == ["exec-interrupt", "target-disconnect", "gdb-exit"]
    assert len(rec.stops) == stops_before, "the stop caused by detaching must not reach the panels"


def test_stop_while_waiting_for_the_server_cancels_without_the_timeout(app, rig):
    rig.mode = "silent"                               # never says "listening": a 10 s ready wait
    s, rec = rig.session()
    assert s.start([])
    assert spin(app, lambda: s.lifecycle is S.STARTING)
    leader, helper = rig.pids(app)
    started = time.monotonic()
    s.stop()
    assert_released(app, rig, s, rec, leader, helper)
    assert time.monotonic() - started < 5
    assert S.FAILED not in lifecycle(s) and not rec.errors()
    assert s.gdb.processId() == 0                      # GDB was never started


def test_stop_while_planning_never_starts_the_server(app, rig):
    rig.plan_delay = 0.8
    s, rec = rig.session()
    assert s.start([])
    assert s.lifecycle is S.CONFIGURING and s.state == "starting"
    s.stop()
    assert s.lifecycle is S.STOPPING
    assert spin(app, lambda: s.state == "ended"), rec.messages
    assert lifecycle(s) == [S.CREATED, S.CONFIGURING, S.STOPPING, S.STOPPED, S.DISPOSED]
    assert rig.planned == 1 and not rig.pidfile.exists() and rec.channels == 0
    assert not ports.is_reserved(rig.project.target().debug.gdb_port)


def test_start_does_not_block_the_gui_thread_while_planning(app, rig):
    rig.plan_delay = 1.0
    s, rec = rig.session()
    started = time.monotonic()
    assert s.start([])
    assert time.monotonic() - started < 0.5, "planning ran on the GUI thread"
    assert spin(app, lambda: s.state == "stopped" or rec.ended), rec.messages
    s.stop()
    assert spin(app, lambda: s.state == "ended")


def test_repeated_stop_is_idempotent_and_ended_is_emitted_once(app, rig):
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    for _ in range(3):
        s.stop()
    assert_released(app, rig, s, rec, leader, helper)
    s.stop()
    app.processEvents()
    assert rec.ended == 1 and s.lifecycle is S.DISPOSED


def test_stop_before_start_and_start_twice(app, rig):
    s, rec = rig.session()
    s.stop()
    assert s.lifecycle is S.DISPOSED and rec.ended == 1 and s.state == "ended"
    assert not s.start([]) and "already been started" in rec.errors()[-1]
    assert rig.planned == 0


def test_missing_firmware_or_gdb_starts_nothing(app, rig):
    s, rec = rig.session(gdb="")
    assert not s.start([])
    assert s.lifecycle is S.DISPOSED and "No GDB found" in rec.errors()[0] and rig.planned == 0
    os.remove(rig.project.elf_path())
    s2, rec2 = rig.session()
    assert not s2.start([]) and "build the project first" in rec2.errors()[0]


# ------------------------------------------------------------- failures
def test_failed_gdb_start_tears_the_server_down(app, rig):
    s, rec = rig.session(gdb=str(rig.tmp / "no-such-gdb"))
    assert s.start([])
    leader, helper = rig.pids(app)
    assert_released(app, rig, s, rec, leader, helper)
    assert any("GDB could not be started" in e for e in rec.errors())
    assert S.FAILED in lifecycle(s) and lifecycle(s)[-1] is S.DISPOSED


def test_failed_server_start_reports_its_output(app, rig):
    rig.mode = "exit"
    s, rec = rig.session()
    assert s.start([])
    leader, helper = rig.pids(app)
    assert_released(app, rig, s, rec, leader, helper)
    assert any("GDB server did not start" in e and "exited" in e for e in rec.errors()), rec.messages
    assert s.gdb.processId() == 0


def test_server_that_cannot_be_executed(app, rig):
    rig.server = str(rig.tmp / "no-such-server")
    s, rec = rig.session()
    assert s.start([])
    assert spin(app, lambda: s.state == "ended"), rec.messages
    assert any("GDB server did not start" in error for error in rec.errors()), rec.messages
    if os.name == "nt":
        assert "FileNotFoundError" in s.server.output(), s.server.output()
    else:
        assert any("could not start" in error for error in rec.errors()), rec.messages
    assert s.gdb.processId() == 0 and s.server.state is S.DISPOSED
    assert not ports.is_reserved(rig.project.target().debug.gdb_port)


def test_failed_connection_tears_down(app, rig):
    rig.project.target().debug.gdb_port = 4444        # the fake GDB only connects to port 3333
    s, rec = rig.session()
    assert s.start([])
    leader, helper = rig.pids(app)
    assert_released(app, rig, s, rec, leader, helper)
    assert any("Could not connect to the GDB server" in e for e in rec.errors())
    assert not ports.is_reserved(4444)


def test_server_crash_ends_the_session(app, rig):
    rig.mode = "crash-on-request"
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    rig.pidfile.with_suffix(".crash").touch()
    assert_released(app, rig, s, rec, leader, helper)
    assert any("GDB server stopped unexpectedly" in e and "code 9" in e for e in rec.errors()), rec.messages
    assert S.FAILED in lifecycle(s)


def test_gdb_exiting_on_its_own_ends_the_session(app, rig):
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    s.gdb.kill()
    assert_released(app, rig, s, rec, leader, helper)


def test_stop_kills_the_stubborn_server_and_its_helper(app, rig):
    """POSIX escalates after SIGTERM. Windows stops the whole Job Object."""
    rig.mode = "stubborn"
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    s.stop()
    assert_released(app, rig, s, rec, leader, helper)


def test_gdb_that_ignores_exit_is_killed(app, rig, monkeypatch):
    monkeypatch.setenv("FAKE_GDB_ON_EXIT", "ignore")
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    s.stop()
    assert_released(app, rig, s, rec, leader, helper)
    assert any("GDB did not exit; killing it" in t for _, t in rec.messages)


# ------------------------------------------------------------ late events
def test_late_events_do_not_touch_an_ended_session(app, rig):
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    plan = s.server.plan
    s.stop()
    assert spin(app, lambda: s.state == "ended")
    states, stops, messages = list(rec.states), len(rec.stops), list(rec.messages)
    s._planned.emit(plan)
    s._started.emit(True, "")
    s._serverFailed.emit("renode exited with code 1")
    s._disposed.emit()
    s.ctl.feed('*running,thread-id="all"')
    s.ctl.feed('*stopped,reason="breakpoint-hit",frame={func="main"}')
    s._fail("late failure")
    s.run(), s.halt(), s.step_over(), s.reset()
    for _ in range(20):
        app.processEvents()
    assert rec.states == states and len(rec.stops) == stops and rec.messages == messages
    assert rec.ended == 1 and s.lifecycle is S.DISPOSED


def test_worker_output_after_the_session_ended_never_reaches_it(app, rig):
    """The server's output reader may outlive dispose() (it is joined for 2 s only).

    Once ``ended`` was emitted the window deletes the session, so a line the
    reader delivers afterwards must be dropped, not emitted on the Qt object.
    """
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    on_line = s.server._on_line                     # what the output-reader thread calls
    s.stop()
    assert spin(app, lambda: s.state == "ended")
    messages = list(rec.messages)
    delivered = []
    reader = threading.Thread(target=lambda: delivered.append(on_line("late line from the server")))
    reader.start()
    reader.join(5)
    for _ in range(20):
        app.processEvents()
    assert delivered == [False] and rec.messages == messages
    s.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not shiboken6.isValid(s)
    reader = threading.Thread(target=lambda: delivered.append(on_line("after deletion")))
    reader.start()
    reader.join(5)
    assert delivered == [False, False]


def test_abandon_is_idempotent_detaches_and_still_cleans_up(app, rig):
    rig.mode = "stubborn"
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    started = time.monotonic()
    s.abandon()
    cleanup = s._cleanup
    s.abandon()
    s.stop()
    assert time.monotonic() - started < 0.5, "abandon() must not wait on the GUI thread"
    assert cleanup is not None and s._cleanup is cleanup and not cleanup.daemon
    assert s.gdb.state() == s.gdb.ProcessState.NotRunning or spin(app, lambda: s.gdb.processId() == 0, 5)
    assert not s._post("_serverLine", "after abandon")
    cleanup.join(15)
    assert not cleanup.is_alive()
    for _ in range(20):
        app.processEvents()
    assert rec.ended == 0, "an abandoned session no longer signals its owner"
    assert s.server.state is S.DISPOSED and gone(leader) and gone(helper)
    assert not ports.is_reserved(rig.project.target().debug.gdb_port)


def test_cleanup_failure_after_abandon_is_reported_on_stderr(app, rig, capfd):
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    real_dispose = s.server.dispose

    def dispose_then_fail(grace=5.0):
        real_dispose(grace)
        raise OSError("work folder is busy")
    s.server.dispose = dispose_then_fail
    s.abandon()
    s._cleanup.join(15)
    assert "Cleaning up the GDB server failed: work folder is busy" in capfd.readouterr().err
    assert gone(leader) and gone(helper)


EXIT_AFTER_FORCED_CLOSE = textwrap.dedent("""
    import os, sys
    app_root, project_file, gdb, *server = sys.argv[1:]
    sys.path.insert(0, app_root)
    sys.path.insert(0, os.path.join(app_root, "tests"))
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import shiboken6
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication
    from forgem.core import flasher
    from forgem.core.project import Project
    from forgem.core.settings import Settings
    from forgem.core.toolchain import Toolchain
    from fixtures.lifecycle_process import FixtureGdbProcess
    from forgem.ui import debug_session
    debug_session.QProcess = FixtureGdbProcess
    flasher.gdbserver_command = lambda *_a, **_k: list(server)
    app = QApplication([])
    project = Project.load(project_file)
    window = QObject()                       # stands in for the main window that owns the session
    s = debug_session.DebugSession(project, project.target(), Toolchain(gdb=gdb), Settings(), window)
    assert s.start([])
    import time
    end = time.monotonic() + 15
    while s.state != "stopped" and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert s.state == "stopped", s.state
    s.abandon()                              # what closeEvent does after the 20 s wait
    shiboken6.delete(window)                 # the window and its child session are destroyed at once
    app.processEvents()
    print("closed", flush=True)
""")


def test_process_exit_after_a_forced_close_still_stops_the_server(rig, tmp_path):
    """The application exits right after giving up on a session whose server ignores SIGTERM.

    The interpreter must still finish the cleanup thread (SIGKILL after the
    grace) rather than leave the server's process group behind, and it must
    exit cleanly although the session object was already deleted.
    """
    import forgem
    rig.mode = "stubborn"
    script = tmp_path / "exit_after_forced_close.py"
    script.write_text(EXIT_AFTER_FORCED_CLOSE)
    env = dict(os.environ, FAKE_GDB_ON_EXIT="ignore")
    child = subprocess.run(
        [sys.executable, "-X", "faulthandler", str(script), os.path.dirname(os.path.dirname(forgem.__file__)),
         rig.project.path, rig.gdb, *rig.server_command()],
        capture_output=True, text=True, timeout=60, env=env, cwd=str(tmp_path))
    assert child.returncode == 0, (child.stdout, child.stderr)
    assert "closed" in child.stdout
    assert "Traceback" not in child.stderr and "Fatal Python error" not in child.stderr, child.stderr
    leader, helper = map(int, rig.pidfile.read_text().split())
    assert gone(leader, 2) and gone(helper, 2), "the server's process group outlived the application"


def test_rapid_stop_and_restart_use_separate_sessions(app, rig):
    first, rec1 = rig.session()
    start_until_halted(app, first, rec1)
    leader1, helper1 = rig.pids(app)
    first.stop()
    rig.pidfile.unlink()
    second, rec2 = rig.session()                      # started while the first is still stopping
    assert first.state == "stopping"
    start_until_halted(app, second, rec2)
    leader2, helper2 = rig.pids(app)
    assert spin(app, lambda: first.state == "ended")
    assert gone(leader1) and gone(helper1)
    assert second.state == "stopped" and not gone(leader2, 0.2) and rec2.ended == 0
    assert ports.is_reserved(rig.project.target().debug.gdb_port)   # still held by the second session
    second.stop()
    assert_released(app, rig, second, rec2, leader2, helper2)


# ----------------------------------------------------- what it must not own
def test_unrelated_processes_and_an_external_server_survive(app, rig):
    port_file = rig.tmp / "external.port"
    external = subprocess.Popen(
        [sys.executable, "-c", "import socket, sys, time; from pathlib import Path; server = socket.socket(); "
         "server.bind(('127.0.0.1', 0)); server.listen(); "
         "Path(sys.argv[1]).write_text(str(server.getsockname()[1])); time.sleep(60)", str(port_file)],
        start_new_session=(os.name == "posix"))
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert spin(app, lambda: port_file.is_file() and bool(port_file.read_text()))
        external_port = int(port_file.read_text())
        s, rec = rig.session()
        start_until_halted(app, s, rec)
        leader, helper = rig.pids(app)
        s.stop()
        assert_released(app, rig, s, rec, leader, helper)
        assert external.poll() is None and bystander.poll() is None
        with socket.create_connection(("127.0.0.1", external_port), timeout=2):
            pass                                          # the external server still listens
    finally:
        for proc in (external, bystander):
            proc.kill()
            proc.wait(5)


# ------------------------------------------------------------ responsiveness
def test_event_loop_keeps_running_during_a_slow_stop(app, rig, monkeypatch):
    """A deliberately delayed GDB quit must leave Qt's event loop responsive on every OS."""
    monkeypatch.setenv("FAKE_GDB_ON_EXIT", "delay:2.2")
    monkeypatch.setattr("forgem.ui.debug_session.GDB_EXIT_TIMEOUT_MS", 4500)
    rig.mode = "stubborn"
    s, rec = rig.session()
    start_until_halted(app, s, rec)
    leader, helper = rig.pids(app)
    ticks: list[float] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start(20)
    try:
        started = time.monotonic()
        s.stop()
        stop_returned = time.monotonic() - started
        assert spin(app, lambda: s.state == "ended", 20)
        elapsed = time.monotonic() - started
    finally:
        timer.stop()
    # The previous implementation stalled here for at least 2.5 s (waitForFinished on GDB, then on the server).
    assert stop_returned < 0.5
    assert elapsed > 2.0, "the slow stop finished too fast to prove anything"
    samples = [started, *ticks, started + elapsed]
    longest_gap = max(after - before for before, after in zip(samples, samples[1:]))
    assert longest_gap < 0.5, f"longest gap between Qt events: {longest_gap:.2f} s"
    assert gone(leader) and gone(helper)


# ------------------------------------------------------------- main window
@pytest.fixture
def window(app, rig, monkeypatch):
    from forgem.ui import main_window
    settings = Settings(toolchain_dir=os.path.dirname(rig.gdb))
    monkeypatch.setattr(settings, "save", lambda: None)
    monkeypatch.setattr(main_window, "detect", lambda _settings: rig.toolchain)
    win = main_window.MainWindow(settings)
    monkeypatch.setattr(win, "ensure_trusted", lambda *_a, **_k: True)
    assert win.open_project(rig.project.path)
    win.show()
    yield win
    session = win.session
    if session is not None:
        session.stop()
        spin(app, lambda: session.state == "ended")
    win.editors.close_all = lambda: True
    win.close()
    win.deleteLater()
    app.processEvents()


def test_window_stop_button_is_disabled_while_stopping(app, rig, window):
    window._start_debug()
    assert spin(app, lambda: window.session is not None)      # the tools are found first, off the GUI thread
    s = window.session
    assert s is not None and spin(app, lambda: s.state == "stopped"), window.output.log.toPlainText()
    assert window.live_hub.session is s
    leader, helper = rig.pids(app)
    assert s.gdb.state() == s.gdb.ProcessState.Running
    window.toggle_debug()                             # Stop Debugging
    assert s.state == "stopping" and window.session is s
    assert not window.a_debug.isEnabled() and "stopping" in window.a_debug.property("unavailableReason")
    assert "Stopping" in window.st_debug.text()
    window._start_debug()                             # refused: the old session still owns its server
    assert window.session is s
    assert spin(app, lambda: window.session is None)
    assert gone(leader) and gone(helper) and window.a_debug.isEnabled()
    rig.pidfile.unlink()
    window._start_debug()                             # and a new session starts normally
    assert spin(app, lambda: window.session is not None and window.session.state == "stopped")


@pytest.mark.parametrize("phase", ["halted", "starting", "stopping"])
def test_window_close_waits_for_the_session_without_blocking(app, rig, window, monkeypatch, phase):
    asked = []
    monkeypatch.setattr(window.editors, "unsaved", lambda: ["main.c"] if not asked else [])
    monkeypatch.setattr(window.editors, "resolve_unsaved", lambda _files: asked.append(1) or True)
    if phase == "starting":
        rig.mode = "silent"
    window._start_debug()
    assert spin(app, lambda: window.session is not None)
    s = window.session
    if phase == "starting":
        assert spin(app, lambda: s.lifecycle is S.STARTING)
    else:
        assert spin(app, lambda: s.state == "stopped")
    leader, helper = rig.pids(app)
    assert s.active, "the session must still be live when the window closes"
    if phase == "stopping":
        window.stop_debug()
    started = time.monotonic()
    window.close()
    assert time.monotonic() - started < 0.5
    assert window.isVisible() and s.state in ("stopping", "ended")
    assert spin(app, lambda: not window.isVisible(), 15), window.output.log.toPlainText()
    assert window.session is None and gone(leader) and gone(helper)
    assert len(asked) == 1, "unsaved files must be asked about once"


def test_window_close_gives_up_waiting_but_still_cleans_up(app, rig, window, monkeypatch):
    from forgem.ui import main_window
    monkeypatch.setattr(main_window, "CLOSE_DEBUG_TIMEOUT_MS", 300)
    monkeypatch.setenv("FAKE_GDB_ON_EXIT", "ignore")
    monkeypatch.setattr("forgem.ui.debug_session.GDB_EXIT_TIMEOUT_MS", 60000)   # GDB is never killed by the timer
    window._start_debug()
    assert spin(app, lambda: window.session is not None)
    s = window.session
    assert spin(app, lambda: s.state == "stopped")
    leader, helper = rig.pids(app)
    assert s.active and s.gdb.state() == s.gdb.ProcessState.Running
    window.close()
    assert spin(app, lambda: not window.isVisible(), 10)
    assert "closing anyway" in window.output.log.toPlainText()
    assert window.session is None, "the window no longer holds the abandoned session"
    assert s._cleanup is not None and not s._cleanup.daemon
    s._cleanup.join(15)
    assert not s._cleanup.is_alive()
    assert gone(leader) and gone(helper)
    assert s.gdb.state() == s.gdb.ProcessState.NotRunning or spin(app, lambda: s.gdb.processId() == 0, 5)
