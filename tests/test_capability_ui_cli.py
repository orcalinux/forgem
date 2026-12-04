"""Portable GUI/CLI capability behavior without launching engines or physical hardware."""

from dataclasses import replace
from types import SimpleNamespace
import sys

from PySide6.QtCore import QTimer
import pytest

from forgem.core.project import DebugSettings, Project, Target
from forgem.core.settings import Settings
from forgem.core.simulator import SimPlan
from forgem.core.templates import create_project
from forgem.core.toolchain import Toolchain
from forgem.engines.capabilities import Availability as A
from forgem.engines.contracts import Capability as C
from forgem.engines.registry import default_registry
from forgem.engines.session import SessionState as S
from test_ui import app, window


def test_capability_dialog_never_plans_probes_or_allocates_work(app, tmp_path, monkeypatch):
    from forgem.core import simulator
    from forgem.ui.capabilities import CapabilityDialog
    def forbidden(*_args, **_kwargs):
        pytest.fail("An information dialog must not generate a plan or run isolation probes")
    monkeypatch.setattr(simulator, "plan_simulation", forbidden)
    monkeypatch.setattr(simulator, "network_isolation_problem", forbidden)
    project = create_project(str(tmp_path / "caps"), "caps", "STM32F401RE")
    project.target().debug.sim_machine = "netduino2"
    hub = SimpleNamespace(channel=None, available=False, why_unavailable=lambda: "No session")
    dialog = CapabilityDialog(project, Toolchain(qemu=sys.executable), hub)
    assert any("QEMU / Load firmware" == dialog.tree.topLevelItem(row).text(0)
               for row in range(dialog.tree.topLevelItemCount()))
    text = "\n".join(
        child.text(0) + ": " + child.text(1)
        for row in range(dialog.tree.topLevelItemCount())
        for child in [dialog.tree.topLevelItem(row).child(index)
                      for index in range(dialog.tree.topLevelItem(row).childCount())])
    assert "Session: unknown" in text and "Environment: supported" in text
    assert "not negotiated" in text
    renode = next(dialog.tree.topLevelItem(row) for row in range(dialog.tree.topLevelItemCount())
                  if dialog.tree.topLevelItem(row).text(0) == "Renode / Load firmware")
    assert renode.text(1).startswith("Unavailable: Configure Renode")
    assert renode.childCount() == 5
    renode.setExpanded(True)
    assert renode.isExpanded() and renode.child(4).toolTip(1).startswith("supported:")
    dialog.deleteLater()


def session_for(window):
    from forgem.ui.debug_session import DebugSession
    target = Target(debug=DebugSettings(probe="simulator"))
    project = Project(name="capability fixture", targets=[target])
    session = DebugSession(project, target, Toolchain(), Settings())
    session.server_plan = SimPlan([], "qemu", "netduino2", "test-only plan", {}, "",
                                  live=("qemu", 4567), gdb_port=4566)
    session.sim_plan = session.server_plan
    session._server_up = True
    for state in (S.CONFIGURING, S.READY, S.STARTING, S.PAUSED):
        session.machine.advance(state)
    window.project = project
    window.session = session
    return session


def test_action_availability_changes_with_session_state_and_provider(app, window, monkeypatch):
    session = session_for(window)
    window._update_actions()
    assert window.a_run.isEnabled() and window.a_reset_target.isEnabled()
    assert session.capability_status(C.MEMORY).available
    assert session.live_channel() == ("qemu", 4567)
    from forgem.engines.capabilities import CapabilityCatalog
    catalog = session.debugger_capabilities()
    monkeypatch.setattr(session, "debugger_capabilities", lambda: CapabilityCatalog(
        tuple(binding for binding in catalog.bindings if binding.descriptor.id != C.DISASSEMBLY),
        session.capability_context()))
    window._update_actions()
    assert not session.capability_status(C.DISASSEMBLY).available
    assert window.a_step_insn.isEnabled() and window.a_next_insn.isEnabled()
    session.machine.advance(S.RUNNING)
    window._update_actions()
    assert window.a_halt.isEnabled() and not window.a_step_into.isEnabled()
    assert not session.capability_status(C.MEMORY).available
    session.machine.advance(S.STOPPING)
    window._update_actions()
    assert not window.a_reset_target.isEnabled()
    assert "STOPPING" in window.a_reset_target.property("unavailableReason")
    assert "STOPPING" in window.a_reset_target.toolTip()
    assert session.live_channel() is None
    session.machine.advance(S.STOPPED)
    session.machine.advance(S.DISPOSED)
    session.deleteLater()
    window.session = None
    window._update_actions()
    assert "STOPPING" not in window.a_reset_target.toolTip()
    app.processEvents()


def test_debug_commands_bind_to_existing_mi_and_reset_provider(app, window):
    session = session_for(window)
    session.run()
    assert session.ctl.sent[-1].endswith("-exec-continue")
    session.reset()
    assert "system_reset" in session.ctl.sent[-1]
    errors = []
    session.message.connect(lambda text, kind: errors.append(text) if kind == "error" else None)
    token = session.ctl.sent[-1].split("-", 1)[0]
    count = len(session.ctl.sent)
    session.ctl.feed(f'{token}^error,msg="Reset is not supported"')
    assert errors == ["Reset failed: Reset is not supported"]
    assert len(session.ctl.sent) == count
    session.server_plan = replace(session.server_plan, backend="renode", live=("renode", 4570))
    session.reset()
    assert "machine Reset" in session.ctl.sent[-1]
    session.server_plan = replace(session.server_plan, backend="pyocd", live=None)
    assert session.live_channel() is None
    assert "pyOCD" in session.capability_status(C.LIVE_MEMORY).reason
    session.reset()
    assert "reset halt" in session.ctl.sent[-1]
    session.machine.advance(S.STOPPING)
    count = len(session.ctl.sent)
    session.run()
    session.reset()
    assert len(session.ctl.sent) == count
    session.machine.advance(S.STOPPED)
    session.machine.advance(S.DISPOSED)
    window.session = None
    session.deleteLater()
    app.processEvents()


def test_refused_capabilities_report_an_error_instead_of_raising_from_slots(app, window):
    session = session_for(window)
    session._server_up = False
    errors = []
    session.message.connect(lambda text, kind: errors.append(text) if kind == "error" else None)
    count = len(session.ctl.sent)
    refusal = session.capability_status(C.RESET)
    assert not refusal.available
    session.reset()
    assert len(session.ctl.sent) == count
    assert errors and errors[-1] == f"Reset unavailable: {refusal.reason}"
    session._server_up = True
    from forgem.engines.capabilities import CapabilityCatalog
    monkey_catalog = CapabilityCatalog((), session.capability_context())
    session.debugger_capabilities = lambda: monkey_catalog
    for command in (session.run, session.step_over, session.step_into, session.step_out,
                    session.step_instruction):
        command()
    assert len(session.ctl.sent) == count
    assert errors[-1].startswith("Execution control unavailable:")
    session.machine.advance(S.STOPPING)
    session.machine.advance(S.STOPPED)
    session.machine.advance(S.DISPOSED)
    window.session = None
    session.deleteLater()
    app.processEvents()


def test_capability_updates_keep_the_event_loop_responsive(app, window):
    session = session_for(window)
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(True))
    timer.start(0)
    for _iteration in range(10):
        window._update_actions()
        app.processEvents()
    timer.stop()
    assert len(ticks) >= 5
    session.machine.advance(S.STOPPING)
    session.machine.advance(S.STOPPED)
    session.machine.advance(S.DISPOSED)
    window.session = None
    session.deleteLater()
    app.processEvents()


def test_cli_discloses_declarations_prerequisites_and_unknown_target(monkeypatch, capsys):
    from forgem.cli import cmd_engines
    from forgem.core import toolchain
    monkeypatch.setattr(toolchain, "detect", lambda: Toolchain(qemu=sys.executable))
    for engine in default_registry().engines():
        monkeypatch.setattr(engine, "version", lambda _path: "test-only version")
    assert cmd_engines(SimpleNamespace()) == 0
    text = capsys.readouterr().out
    assert "declarations, not verification" in text
    assert "not negotiated" in text
    assert "Start a session" in text
    assert "board netduino2" in text
    assert "Configure Renode" in text
    assert "Load firmware: unavailable" in text
