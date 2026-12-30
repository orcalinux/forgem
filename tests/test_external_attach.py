"""Attach to an external GDB server that ForgeM never starts, stops or signals (ENG-01, ADR 0005).

The external server is a real Python process started by the test, not by
ForgeM. It accepts TCP connections and logs every connect, disconnect and
signal it receives. GDB is ``tests/fixtures/fake_gdb.py`` with
``FAKE_GDB_CONNECT=tcp``, so ``-target-select`` really connects to it and
``-target-disconnect`` really closes the connection. The last test attaches the
real GDB to a real QEMU that the test started itself.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import textwrap
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from conftest import process_gone  # noqa: E402
from fixtures.lifecycle_process import FAKE_GDB, FixtureGdbProcess  # noqa: E402
from forgem.core.project import Project  # noqa: E402
from forgem.core.settings import Settings  # noqa: E402
from forgem.core.templates import create_project  # noqa: E402
from forgem.core.toolchain import Toolchain  # noqa: E402
from forgem.engines import ports  # noqa: E402
from forgem.engines.capabilities import Availability, CapabilityContext  # noqa: E402
from forgem.engines.contracts import Capability  # noqa: E402
from forgem.engines.providers import AttachPlan, ExternalServer, attach_plan, server_provider  # noqa: E402
from forgem.engines.session import SessionState as S  # noqa: E402

EXTERNAL_SERVER = textwrap.dedent("""
    import signal, socket, sys, threading
    log_path = sys.argv[1]
    lock = threading.Lock()

    def log(text):
        with lock, open(log_path, "a", encoding="utf-8") as fh:
            fh.write(text + "\\n")

    for name in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), lambda number, frame: log(f"signal {number}"))
            except (OSError, ValueError):
                pass
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(8)

    def serve(connection):
        log("connect")
        with connection:
            while connection.recv(4096):
                pass
        log("disconnect")

    log(f"port {server.getsockname()[1]}")
    while True:
        connection, _ = server.accept()
        threading.Thread(target=serve, args=(connection,), daemon=True).start()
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


class External:
    """A GDB-server stand-in that the test, not ForgeM, starts and finally kills."""

    def __init__(self, tmp_path) -> None:
        script = tmp_path / "external server.py"
        script.write_text(EXTERNAL_SERVER, encoding="utf-8")
        self.log_path = tmp_path / "external.log"
        self.probes = 0
        self.process = subprocess.Popen([sys.executable, str(script), str(self.log_path)])
        deadline = time.monotonic() + 15
        while not any(line.startswith("port ") for line in self.lines()):
            assert time.monotonic() < deadline and self.process.poll() is None, "external server did not start"
            time.sleep(0.02)
        self.port = int(next(line for line in self.lines() if line.startswith("port ")).split()[1])

    def lines(self) -> list[str]:
        try:
            return self.log_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []

    def count(self, event: str) -> int:
        """Connections made by GDB; the test's own reachability probes are not counted."""
        return self.lines().count(event) - self.probes

    def signals(self) -> list[str]:
        return [line for line in self.lines() if line.startswith("signal")]

    def accepts(self) -> bool:
        """The server still takes connections (this probe is excluded from :meth:`count`)."""
        closed = self.lines().count("disconnect")
        with socket.create_connection(("127.0.0.1", self.port), timeout=5):
            pass
        deadline = time.monotonic() + 5
        while self.lines().count("disconnect") == closed:
            assert time.monotonic() < deadline, "the server did not log the probe connection"
            time.sleep(0.01)
        self.probes += 1
        return True

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(10)


@pytest.fixture
def external(tmp_path):
    server = External(tmp_path)
    yield server
    server.close()


@pytest.fixture
def rig(tmp_path, monkeypatch):
    from forgem.ui import debug_session

    monkeypatch.delenv("FAKE_GDB_ON_EXIT", raising=False)
    monkeypatch.delenv("FAKE_GDB_CONTINUE", raising=False)
    monkeypatch.setenv("FAKE_GDB_CONNECT", "tcp")
    monkeypatch.setattr(debug_session, "QProcess", FixtureGdbProcess)
    project = create_project(str(tmp_path / "attach"), "attach", "STM32F103C8", with_release=False)
    os.makedirs(project.output_dir(), exist_ok=True)
    with open(project.elf_path(), "w") as fh:
        fh.write("fake elf")
    return project


def configure(project, port: int, probe: str = "openocd", host: str = "127.0.0.1", load: bool = False):
    debug = project.target().debug
    debug.attach, debug.gdb_host, debug.gdb_port, debug.probe, debug.attach_load = True, host, port, probe, load
    return project


def session(project):
    from forgem.ui.debug_session import DebugSession

    s = DebugSession(project, project.target(), Toolchain(gdb=FAKE_GDB), Settings())
    record = {"stops": [], "messages": [], "ended": 0}
    s.stopped.connect(record["stops"].append)
    s.message.connect(lambda text, kind: record["messages"].append((kind, text)))
    s.ended.connect(lambda: record.__setitem__("ended", record["ended"] + 1))
    return s, record


def sent(s) -> list[str]:
    return [line.split("-", 1)[-1] for line in s.ctl.sent]


def errors(record) -> list[str]:
    return [text for kind, text in record["messages"] if kind == "error"]


@pytest.mark.parametrize("frame_error", [False, True])
def test_attach_waits_for_connection_breakpoints_and_frames(app, rig, monkeypatch, frame_error):
    project = configure(rig, 3333)
    s, record = session(project)
    path = project.abspath("src/main.c")
    monkeypatch.setattr(s, "_start_gdb", lambda: s.ctl.connect_remote(
        "127.0.0.1", 3333, s._connected, extended=False))
    try:
        assert s.start([(path, 12)])
        assert spin(app, lambda: bool(s.ctl.sent))
        s.ctl.feed('*stopped,frame={func="Reset_Handler"},thread-id="1",stopped-threads="all"')
        assert s.lifecycle is S.STARTING and not record["stops"]
        s.run()
        assert sent(s) == ["target-select remote 127.0.0.1:3333"]
        s.ctl.feed("1^connected")
        assert sent(s)[-1] == "stack-list-frames"
        s.ctl.feed('2^done,bkpt={number="1",line="12"}')
        s.run()
        assert s.lifecycle is S.STARTING and not record["stops"]
        assert sent(s)[-1] == "stack-list-frames"
        if frame_error:
            s.ctl.feed('3^error,msg="Selected thread is running."')
            assert spin(app, lambda: s.state == "ended")
            assert not record["stops"]
            assert any("Selected thread is running." in text for text in errors(record))
        else:
            s.ctl.feed('3^done,stack=[frame={func="Reset_Handler"}]')
            assert s.lifecycle is S.PAUSED
            assert s.bp_numbers[(os.path.normpath(path), 12)] == "1"
            assert record["stops"] == [{"reason": "attached", "frame": {"func": "Reset_Handler"},
                                        "thread-id": "1", "stopped-threads": "all"}]
            s.run()
            assert sent(s)[-1] == "exec-continue"
            s.ctl.feed("4^running")
            s.ctl.feed('*stopped,reason="signal-received",signal-name="SIGINT",frame={func="main"}')
            assert record["stops"][-1]["reason"] == "signal-received"
            assert record["stops"][-1]["signal-name"] == "SIGINT"
    finally:
        s.stop()
        assert spin(app, lambda: s.state == "ended")


def assert_ended_and_server_untouched(app, s, record, server: External, connects: int) -> None:
    assert spin(app, lambda: s.state == "ended"), (s.lifecycle, record["messages"])
    assert record["ended"] == 1 and s.lifecycle is S.DISPOSED
    assert s.server is None, "attach mode must not create an owned server session"
    assert s.gdb.state() == s.gdb.ProcessState.NotRunning
    assert spin(app, lambda: server.count("disconnect") == connects, 10), server.lines()
    assert server.process.poll() is None, "the external server must keep running"
    assert server.signals() == [], "ForgeM signalled a server it does not own"
    assert not ports.is_reserved(server.port), "ForgeM reserved a port it does not own"
    assert server.accepts()


# ------------------------------------------------------------ attach / detach
def test_attach_connects_without_owning_the_server_and_stop_leaves_it_running(app, rig, external):
    s, record = session(configure(rig, external.port))
    assert s.start([])
    assert s.server is None and s.lifecycle is S.CONFIGURING
    assert spin(app, lambda: s.state == "stopped" or record["ended"]), record["messages"]
    assert s.state == "stopped" and s.lifecycle is S.PAUSED, record["messages"]
    assert external.count("connect") == 1 and s.server is None
    assert any(f"target-select extended-remote 127.0.0.1:{external.port}" in line for line in sent(s))
    assert not any("target-download" in line or "monitor" in line for line in sent(s)), sent(s)
    assert not any("break-insert -t " in line for line in sent(s)), "attach must not run to main"
    assert isinstance(s.server_plan, AttachPlan) and s.server_argv == []
    assert s.live_channel() is None
    live = s.capability_status(Capability.LIVE_MEMORY)
    assert not live.available and "external server" in live.reason
    assert s.capability_status(Capability.RESET).available
    assert s.capability_status(Capability.EXECUTION).available
    assert any("will leave it running" in text for _kind, text in record["messages"])
    debugger = s.gdb.processId()
    started = time.monotonic()
    s.stop()
    assert time.monotonic() - started < 0.5, "stop() must not wait on the GUI thread"
    assert_ended_and_server_untouched(app, s, record, external, 1)
    assert sent(s)[-2:] == ["target-disconnect", "gdb-exit"]
    assert process_gone(debugger, 5)
    history = [state for state, _ in s.machine.history]
    assert history == [S.CREATED, S.CONFIGURING, S.READY, S.STARTING, S.PAUSED, S.STOPPING, S.STOPPED, S.DISPOSED]
    assert not errors(record)


def test_stop_while_running_interrupts_and_disconnects_but_never_signals(app, rig, external, monkeypatch):
    monkeypatch.setenv("FAKE_GDB_CONTINUE", "run")
    s, record = session(configure(rig, external.port))
    assert s.start([])
    assert spin(app, lambda: s.state == "stopped"), record["messages"]
    s.run()
    assert spin(app, lambda: s.state == "running"), record["messages"]
    s.stop()
    s.stop()
    assert_ended_and_server_untouched(app, s, record, external, 1)
    assert sent(s)[-3:] == ["exec-interrupt", "target-disconnect", "gdb-exit"]
    s.stop()
    assert record["ended"] == 1, "repeated stop must stay idempotent"


def test_attach_load_resets_and_loads_through_the_known_dialect(app, rig, external):
    s, record = session(configure(rig, external.port, load=True))
    assert s.start([])
    assert spin(app, lambda: s.state == "stopped" and record["stops"]), record["messages"]
    commands = sent(s)
    assert any("target-download" in line for line in commands)
    assert sum("monitor reset halt" in line for line in commands) == 2
    assert any("break-insert -t " in line for line in commands), "run to main follows a load"
    s.stop()
    assert_ended_and_server_untouched(app, s, record, external, 1)


def test_unknown_dialect_uses_plain_remote_and_reports_reset_unavailable(app, rig, external):
    s, record = session(configure(rig, external.port, probe="simulator", load=True))
    assert s.start([])
    assert spin(app, lambda: s.state == "stopped"), record["messages"]
    assert any(f"target-select remote 127.0.0.1:{external.port}" in line for line in sent(s))
    assert not any("monitor" in line for line in sent(s)), "no monitor command for an unknown server"
    reset = s.capability_status(Capability.RESET)
    assert not reset.available and "reset command" in reset.reason
    before = list(sent(s))
    s.reset()
    assert sent(s) == before and any("Reset unavailable" in text for text in errors(record))
    s.stop()
    assert_ended_and_server_untouched(app, s, record, external, 1)


def test_repeated_attach_sessions_reuse_the_same_running_server(app, rig, external):
    for round_no in range(1, 4):
        s, record = session(configure(rig, external.port))
        assert s.start([])
        assert spin(app, lambda: s.state == "stopped"), record["messages"]
        s.stop()
        assert_ended_and_server_untouched(app, s, record, external, round_no)
    assert external.count("connect") == 3


def test_stop_before_the_attach_begins_never_connects(app, rig, external):
    s, record = session(configure(rig, external.port))
    assert s.start([])
    s.stop()
    assert spin(app, lambda: s.state == "ended"), record["messages"]
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    assert external.count("connect") == 0 and s.gdb.state() == s.gdb.ProcessState.NotRunning
    assert record["ended"] == 1 and S.FAILED not in [state for state, _ in s.machine.history]


def test_application_close_while_attached_kills_gdb_only(app, rig, external):
    s, record = session(configure(rig, external.port))
    assert s.start([])
    assert spin(app, lambda: s.state == "stopped"), record["messages"]
    debugger = s.gdb.processId()
    s.abandon()
    assert process_gone(debugger, 5)
    assert spin(app, lambda: external.count("disconnect") == 1, 10), external.lines()
    if s._cleanup is not None:
        s._cleanup.join(10)
    assert external.process.poll() is None and external.signals() == [] and external.accepts()


def test_refused_connection_fails_cleanly(app, rig, tmp_path):
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    closed_port = probe.getsockname()[1]
    probe.close()
    s, record = session(configure(rig, closed_port))
    assert s.start([])
    assert spin(app, lambda: s.state == "ended"), record["messages"]
    assert any("Could not connect to the GDB server" in text for text in errors(record))
    assert S.FAILED in [state for state, _ in s.machine.history] and record["ended"] == 1
    assert s.server is None and s.gdb.state() == s.gdb.ProcessState.NotRunning


@pytest.mark.parametrize("host", ["192.0.2.10", "example.com", "0.0.0.0", ""])
def test_non_loopback_hosts_are_refused_before_anything_starts(app, rig, external, host):
    s, record = session(configure(rig, external.port, host=host))
    assert not s.start([])
    assert s.lifecycle is S.DISPOSED and s.gdb.state() == s.gdb.ProcessState.NotRunning
    assert errors(record) and external.count("connect") == 0
    if host:
        assert "SSH tunnel" in errors(record)[0]


# ----------------------------------------------------------- provider contract
@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "localhost", "::1", " 127.0.0.1 "])
def test_attach_plan_accepts_loopback_endpoints(tmp_path, host):
    project = configure(create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False), 4444,
                        probe="pyocd", host=host)
    plan = attach_plan(project.target())
    assert (plan.host, plan.gdb_port, plan.dialect, plan.extended) == (host.strip(), 4444, "pyocd", True)
    assert plan.argv == () and plan.live is None


@pytest.mark.parametrize("port", [0, 70000, True, "3333", None])
def test_attach_plan_refuses_invalid_ports(tmp_path, port):
    project = configure(create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False), 1)
    project.target().debug.gdb_port = port
    with pytest.raises(ValueError, match="GDB port"):
        attach_plan(project.target())


def test_external_provider_exposes_only_what_an_unowned_server_supports(tmp_path):
    project = configure(create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False), 4444)
    context = CapabilityContext(toolchain=Toolchain(), project=project, target=project.target())
    known = ExternalServer("openocd").capability_catalog(context)
    assert known.status(Capability.GDB_SERVER).environment.state is Availability.SUPPORTED
    assert known.status(Capability.LIVE_MEMORY).descriptor.adapter.state is Availability.UNSUPPORTED
    assert known.status(Capability.RESET).descriptor.adapter.state is Availability.SUPPORTED
    generic = ExternalServer("").capability_catalog(context)
    assert generic.status(Capability.RESET).descriptor.adapter.state is Availability.UNSUPPORTED
    assert Capability.FIRMWARE_LOAD.value not in {entry.descriptor.id for entry in known.bindings}
    plan = attach_plan(project.target())
    assert ExternalServer("openocd").debug_endpoint(plan) == ("127.0.0.1", 4444)
    with pytest.raises(ValueError):
        ExternalServer("openocd").debug_endpoint(object())
    assert server_provider("external").id == "external"


def test_attach_settings_round_trip_through_the_project_file(tmp_path):
    project = configure(create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False), 2331,
                        probe="pyocd", host="localhost", load=True)
    project.save()
    debug = Project.load(project.path).target().debug
    assert (debug.attach, debug.gdb_host, debug.gdb_port, debug.attach_load) == (True, "localhost", 2331, True)


def test_project_options_edit_the_attach_settings(app, tmp_path):
    from forgem.ui.dialogs import ProjectOptionsDialog

    project = create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False)
    dialog = ProjectOptionsDialog(project)
    assert dialog.server_mode.currentData() is False
    assert not dialog.gdb_host.isEnabled() and not dialog.attach_load.isEnabled() and dialog.run_main.isEnabled()
    dialog.server_mode.setCurrentIndex(dialog.server_mode.findData(True))
    assert dialog.gdb_host.isEnabled() and dialog.attach_load.isEnabled() and not dialog.run_main.isEnabled()
    dialog.attach_load.setChecked(True)
    assert dialog.run_main.isEnabled()
    dialog.gdb_host.setText("  ")
    dialog.apply()
    debug = project.target().debug
    assert (debug.attach, debug.gdb_host, debug.attach_load) == (True, "127.0.0.1", True)
    dialog.deleteLater()


def test_target_capabilities_show_the_external_server(app, tmp_path):
    from forgem.ui.analyzer import LiveHub
    from forgem.ui.capabilities import CapabilityDialog

    project = configure(create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False), 4444)
    dialog = CapabilityDialog(project, Toolchain(), LiveHub())
    rows = {dialog.tree.topLevelItem(i).text(0): dialog.tree.topLevelItem(i).text(1)
            for i in range(dialog.tree.topLevelItemCount())}
    assert rows["Debug server"].startswith("Attach to 127.0.0.1:4444; ForgeM never starts, stops or signals it")
    assert rows["External GDB server / Live memory while running"].startswith("Unavailable")
    dialog.deleteLater()


def test_debug_in_simulator_never_attaches(app, rig, monkeypatch):
    from forgem.ui import main_window

    started = []

    def record_start(self, _args):
        started.append(self.target)
        return False

    monkeypatch.setattr(main_window.DebugSession, "start", record_start)
    monkeypatch.setattr(main_window.MainWindow, "ensure_trusted", lambda self, *a, **k: True)
    configure(rig, 3333).save()
    win = main_window.MainWindow(Settings())
    try:
        assert win.open_project(rig.path)
        win._force_simulator = True
        win._start_debug()
        assert spin(app, lambda: len(started) == 1)     # the tools are found first, off the GUI thread
        assert (started[0].debug.probe, started[0].debug.attach) == ("simulator", False)
        assert win.project.target().debug.attach is True
        assert win.session is None
        win._start_debug()
        assert spin(app, lambda: len(started) == 2)
        assert (started[1].debug.probe, started[1].debug.attach) == ("openocd", True)
    finally:
        win.editors.close_all = lambda: True
        win.deleteLater()
        app.processEvents()


# ------------------------------------------------------------- real engine
def test_real_gdb_attaches_to_an_external_qemu_and_leaves_it_running(app, tmp_path):
    """The real GDB attaches twice to a QEMU the test started; QEMU survives both sessions."""
    from test_real_simulation import HAS_GCC_GDB, QEMU, STEPPED_COUNTER, toolchain, write_main
    if not (QEMU and HAS_GCC_GDB):
        pytest.skip("QEMU, Arm GCC or GDB not installed")
    from forgem.core import builder
    from forgem.core.simulator import plan_simulation
    from forgem.engines.debugger import VariableInspection
    from forgem.ui.debug_session import DebugSession

    project = create_project(str(tmp_path / "p"), "attach", "STM32F103C8", with_release=False, probe="simulator")
    write_main(project, STEPPED_COUNTER)
    loop_line = next(i for i, text in enumerate(STEPPED_COUNTER.splitlines(), 1) if "pause_a_little();" in text)
    tc = toolchain(renode=False, qemu=True)
    assert builder.build(project, tc, lambda k, t: None).success
    plan = plan_simulation(project, project.target(), tc)
    assert plan.backend == "qemu"
    qemu = subprocess.Popen(plan.argv, cwd=plan.workdir or project.directory,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                socket.create_connection(("127.0.0.1", plan.gdb_port), timeout=1).close()
                break
            except OSError:
                assert qemu.poll() is None and time.monotonic() < deadline, "QEMU did not open its GDB port"
                time.sleep(0.1)
        debug = project.target().debug
        debug.attach, debug.gdb_host, debug.gdb_port, debug.attach_load = True, "127.0.0.1", plan.gdb_port, False
        main_c = project.abspath("src/main.c")
        values = []
        for _round in range(2):
            s = DebugSession(project, project.target(), tc, Settings())
            stops, messages = [], []
            s.stopped.connect(stops.append)
            s.message.connect(lambda text, kind: messages.append(text))
            try:
                assert s.start([(main_c, loop_line)])
                assert spin(app, lambda: s.state == "stopped", 60), messages
                assert s.server is None and not ports.is_reserved(plan.gdb_port)
                assert len(stops) == 1 and stops[0]["frame"], stops
                assert (os.path.normpath(main_c), loop_line) in s.bp_numbers
                n = len(stops)
                s.run()
                assert spin(app, lambda: len(stops) > n and s.state == "stopped", 30), messages
                assert stops[-1].get("reason") == "breakpoint-hit", stops[-1]
                assert stops[-1]["bkptno"] == s.bp_numbers[(os.path.normpath(main_c), loop_line)]
                assert int(stops[-1]["frame"]["line"]) == loop_line
                got = []
                s.debugger_capabilities().require(Capability.VARIABLES, VariableInspection).evaluate(
                    "g_count", got.append)
                assert spin(app, lambda: bool(got), 10) and not got[0].is_error, got
                values.append(int(got[0].results["value"]))
            finally:
                s.stop()
                assert spin(app, lambda: s.state == "ended", 30), (s.lifecycle, messages)
            assert s.lifecycle is S.DISPOSED and s.gdb.state() == s.gdb.ProcessState.NotRunning
            time.sleep(0.3)
            assert qemu.poll() is None, "detaching must leave the external QEMU running"
        assert values[1] > values[0], "the second session attached to the same, still running program"
        socket.create_connection(("127.0.0.1", plan.gdb_port), timeout=5).close()
        print(f"external QEMU pid {qemu.pid} on 127.0.0.1:{plan.gdb_port} survived 2 attach sessions; "
              f"GDB {tc.gdb}; g_count at the breakpoint per session: {values}")
    finally:
        qemu.kill()
        qemu.wait(10)
