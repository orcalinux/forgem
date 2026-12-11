"""Direct MI panel operations enforce the debugger capability catalog (ENG-01).

Every request a debug panel makes goes through ``DebugSession.mi``, which checks a fresh
catalog when the request is made.  These tests use a real :class:`DebugSession` whose GDB is
not running: ``session.ctl.sent`` records every MI line that would have reached GDB.
"""

from __future__ import annotations

import inspect
import pathlib
import re

import pytest

from forgem.core.health import HealthState, ToolHealth
from forgem.core.simulator import SimPlan
from forgem.debug.gdb_controller import GdbController
from forgem.engines.contracts import Capability as C
from forgem.engines.debugger import debugger_catalog
from forgem.engines.session import SessionState as S
from test_capability_ui_cli import session_for
from test_ui import app, window  # noqa: F401

NOT_SENT = "The request was not sent to GDB."


def gdb_health(state=HealthState.AVAILABLE, restrictions=(), reason=""):
    return ToolHealth("gdb", state, "/x/gdb", restrictions=restrictions, reason=reason, negotiated=True)


NOT_ARM = gdb_health(HealthState.INCOMPATIBLE, reason="this GDB cannot debug Arm Cortex-M")
NO_MEMORY = gdb_health(HealthState.LIMITED, (("memory", "This GDB lacks the MI command -data-read-memory-bytes."),))


def with_gdb(session, health):
    session.debugger_capabilities = lambda: debugger_catalog(session.ctl, session.capability_context(), health)
    return session


def settle(app):
    for _ in range(5):
        app.processEvents()


def finish(app, window, session, *views):
    for view in views:
        view.set_session(None)
        view.deleteLater()
    if session.machine.state not in (S.STOPPING, S.STOPPED, S.DISPOSED):
        session.machine.advance(S.STOPPING)
    if session.machine.state is S.STOPPING:
        session.machine.advance(S.STOPPED)
    session.machine.advance(S.DISPOSED)
    window.session = None
    session.deleteLater()
    settle(app)


def panels():
    from forgem.ui.debug_views import CallStackView, MemoryView, RegistersView, RtosView, WatchView
    from forgem.ui.disassembly_view import DisassemblyView
    disassembly = DisassemblyView()
    disassembly.resize(520, 400)
    disassembly.show()
    return RegistersView(), CallStackView(), WatchView(), MemoryView(), disassembly, RtosView()


def test_no_panel_request_reaches_gdb_when_the_installed_gdb_cannot_debug_arm(app, window):
    session = with_gdb(session_for(window), NOT_ARM)
    registers, stack, watch, memory, disassembly, rtos = views = panels()
    before = list(session.ctl.sent)
    for view in views:
        view.set_session(session)
        view.refresh()
    watch.set_frame({"level": "0", "func": "main", "addr": "0x08000100"})
    settle(app)
    assert session.ctl.sent == before
    reason = session.capability_status(C.REGISTERS).reason
    assert "cannot debug Arm" in reason
    core = registers.tree.topLevelItem(0)
    assert core.text(1) == "unavailable" and NOT_SENT in core.toolTip(1) and "cannot debug Arm" in core.toolTip(1)
    assert stack.empty.title.text() == "Call stack unavailable" and NOT_SENT in stack.empty.text.text()
    assert memory.view.toPlainText().startswith("Cannot read memory: Memory through GDB:")
    assert NOT_SENT in memory.view.toPlainText()
    assert memory.view.lineWrapMode() == memory.view.LineWrapMode.WidgetWidth   # the reason is readable
    assert NOT_SENT in disassembly.empty.text.text()
    assert NOT_SENT in rtos.status_text.text() + rtos.hint.text() + str(getattr(rtos.snapshot, "error", ""))
    assert NOT_SENT in watch.locals_item.toolTip(1)
    finish(app, window, session, *views)


def test_a_negotiated_memory_restriction_refuses_only_memory_requests(app, window):
    from forgem.ui.debug_views import MemoryView, RegistersView
    session = with_gdb(session_for(window), NO_MEMORY)
    memory, registers = MemoryView(), RegistersView()
    for view in (memory, registers):
        view.set_session(session)
    count = len(session.ctl.sent)
    memory.refresh()
    settle(app)
    assert len(session.ctl.sent) == count
    assert "data-read-memory-bytes" in memory.view.toPlainText() and NOT_SENT in memory.view.toPlainText()
    registers.refresh()
    assert session.ctl.sent[-1].endswith("-data-list-register-names")
    finish(app, window, session, memory, registers)


@pytest.mark.parametrize("changes_session", [False, True])
def test_peripheral_reads_and_writes_are_checked(app, window, monkeypatch, changes_session):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QInputDialog, QTreeWidgetItem
    from forgem.svd.parser import parse_svd
    from forgem.ui import message
    from forgem.ui.debug_views import PeripheralView
    device = parse_svd("""<device><name>D</name><peripherals><peripheral><name>PORT</name>
        <baseAddress>0x40000000</baseAddress><registers><register><name>OUT</name>
        <addressOffset>0</addressOffset><size>32</size><access>read-write</access>
        </register></registers></peripheral></peripherals></device>""")
    session = with_gdb(session_for(window), NO_MEMORY)
    view = PeripheralView()
    view.device = device
    view.set_session(session)
    parent = QTreeWidgetItem(["PORT"])
    parent.setData(0, Qt.UserRole, ("p", "PORT"))
    child = QTreeWidgetItem(["OUT", ""])
    child.setData(0, Qt.UserRole, ("r", "PORT", "OUT"))
    parent.addChild(child)
    view.tree.addTopLevelItem(parent)
    count = len(session.ctl.sent)
    view._read_peripheral(parent)
    settle(app)
    assert len(session.ctl.sent) == count
    assert child.text(1) == "unreadable" and NOT_SENT in child.toolTip(1)
    errors = []
    monkeypatch.setattr(message, "error", lambda _parent, title, text: errors.append((title, text)))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("1", True))
    replacement = session_for(window) if changes_session else None

    def confirm(*_args, **_kwargs):
        if replacement is not None:
            view.set_session(replacement)
        return True

    monkeypatch.setattr(message, "confirm", confirm)
    replacement_count = len(replacement.ctl.sent) if replacement is not None else 0
    view._edit_value(child, 1)
    settle(app)
    assert len(session.ctl.sent) == count
    if replacement is not None:
        assert all("-data-write-memory-bytes" not in line for line in replacement.ctl.sent[replacement_count:])
        assert errors == []
        finish(app, window, replacement, view)
        finish(app, window, session)
    else:
        assert errors and NOT_SENT in errors[-1][1]
        finish(app, window, session, view)


def test_hover_and_rtos_name_lookups_are_checked(app, window):
    session = with_gdb(session_for(window), NOT_ARM)
    window._update_evaluator()
    evaluate = window.editors.evaluator
    assert evaluate is not None
    answers = []
    count = len(session.ctl.sent)
    evaluate("g_ticks", answers.append)
    settle(app)
    assert len(session.ctl.sent) == count and answers == [None]
    finish(app, window, session)
    window._update_evaluator()


def test_available_requests_reach_gdb_unchanged(app, window):
    from forgem.ui.debug_views import MemoryView
    session = with_gdb(session_for(window), gdb_health())
    memory = MemoryView()
    memory.set_session(session)
    memory.addr_edit.setText("0x20000000")
    memory.length.setValue(64)
    count = len(session.ctl.sent)
    memory.refresh()
    assert len(session.ctl.sent) == count + 1
    assert session.ctl.sent[-1].endswith('-data-read-memory-bytes "0x20000000" 64')
    token = session.ctl.sent[-1].split("-", 1)[0]
    session.ctl.feed(f'{token}^done,memory=[{{begin="0x20000000",offset="0x0",end="0x20000004",contents="01020304"}}]')
    assert memory.view.toPlainText().startswith("20000000")
    assert memory.view.lineWrapMode() == memory.view.LineWrapMode.NoWrap         # hex columns stay aligned
    finish(app, window, session, memory)


# ---------------------------------------------------------------- CheckedDebugger itself
def test_refusals_are_deferred_and_name_the_capability(app, window):
    session = session_for(window)
    session.machine.advance(S.RUNNING)
    answers = []
    count = len(session.ctl.sent)
    assert session.mi.read_memory(0x20000000, 4, answers.append) == 0
    assert answers == []
    settle(app)
    assert len(session.ctl.sent) == count and len(answers) == 1
    assert answers[0].is_error
    assert answers[0].error_message.startswith("Memory through GDB: Unavailable in RUNNING; requires PAUSED")
    assert answers[0].error_message.endswith(NOT_SENT)
    session.machine.advance(S.PAUSED)
    session.mi.read_memory(0x20000000, 4, answers.append)
    assert len(session.ctl.sent) == count + 1
    finish(app, window, session)


def test_releasing_a_variable_object_needs_gdb_but_not_a_halted_target(app, window):
    session = session_for(window)
    session.machine.advance(S.RUNNING)
    count = len(session.ctl.sent)
    session.mi.var_create("g_ticks", None, "v1", lambda _record: None)
    assert len(session.ctl.sent) == count
    session.mi.var_delete("v1")
    assert session.ctl.sent[-1].endswith('-var-delete "v1"')
    with_gdb(session, NOT_ARM)
    count = len(session.ctl.sent)
    assert session.mi.var_delete("v2") == 0
    assert len(session.ctl.sent) == count
    finish(app, window, session)


def test_a_refusal_for_a_deleted_session_is_never_delivered(app, window):
    import shiboken6
    session = with_gdb(session_for(window), NOT_ARM)
    answers = []
    session.mi.evaluate("g_ticks", answers.append)
    for state in (S.STOPPING, S.STOPPED, S.DISPOSED):
        session.machine.advance(state)
    window.session = None
    shiboken6.delete(session)
    settle(app)
    assert answers == []


def test_every_checked_operation_belongs_to_one_catalog_contract_and_matches_the_controller():
    from forgem.engines.debugger import OPERATION_CAPABILITIES, RELEASE_OPERATIONS, CheckedDebugger
    methods = {name for name, member in vars(CheckedDebugger).items()
               if callable(member) and not name.startswith("_") and name != "check"}
    assert methods <= set(OPERATION_CAPABILITIES)
    assert RELEASE_OPERATIONS <= methods
    for name in methods:
        mine = list(inspect.signature(getattr(CheckedDebugger, name)).parameters)
        theirs = list(inspect.signature(getattr(GdbController, name)).parameters)
        assert mine == theirs, name
    assert OPERATION_CAPABILITIES["list_frames"] is C.VARIABLES
    assert OPERATION_CAPABILITIES["read_memory"] is C.MEMORY
    assert OPERATION_CAPABILITIES["disassemble_range"] is C.DISASSEMBLY


def test_ui_modules_reach_gdb_only_through_the_checked_debugger():
    """Only the session itself and its breakpoint manager (which checks its own requests) use the raw controller."""
    ui = pathlib.Path(__file__).resolve().parents[1] / "forgem" / "ui"
    allowed = {"debug_session.py", "breakpoint_manager.py"}
    offenders = [f"{path.name}:{number}" for path in sorted(ui.glob("*.py")) if path.name not in allowed
                 for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if re.search(r"\.ctl\b", line)]
    assert offenders == []


# ---------------------------------------------------------------- the breakpoint manager
def breakpoints_for(session):
    from forgem.ui.breakpoint_manager import BreakpointManager
    manager = BreakpointManager()
    manager.attach(session)
    return manager


def close_breakpoints(app, window, session, manager):
    manager.detach()
    manager.deleteLater()
    session.breakpoint_manager = None
    finish(app, window, session)


def test_a_refused_breakpoint_is_not_sent_and_reports_why(app, window):
    from forgem.debug.breakpoints import BreakpointSpec
    session = with_gdb(session_for(window), NOT_ARM)
    manager = breakpoints_for(session)
    errors, done = [], []
    manager.error.connect(errors.append)
    count = len(session.ctl.sent)
    manager.install_startup(lambda: done.append(True))
    spec = BreakpointSpec(file="/src/main.c", line=12)
    manager.add(spec)
    assert len(session.ctl.sent) == count and manager.status(spec.id) != "error"     # delivered later
    settle(app)
    assert len(session.ctl.sent) == count
    assert manager.status(spec.id) == "error"
    text = manager.installed[spec.id].error
    assert text.startswith("Breakpoints through GDB:") and "cannot debug Arm" in text and text.endswith(NOT_SENT)
    assert errors == [text] and done == [True]
    close_breakpoints(app, window, session, manager)


@pytest.mark.parametrize("health,allowed", [(gdb_health(), True), (NOT_ARM, False)])
def test_startup_breakpoints_check_health_without_waiting_for_the_paused_state(app, window, health, allowed):
    from forgem.debug.breakpoints import BreakpointSpec
    from forgem.ui.debug_session import DebugSession
    session = session_for(window)
    starting = DebugSession(session.project, session.target, session.tc, session.settings)
    finish(app, window, session)
    starting.server_plan = starting.sim_plan = SimPlan([], "qemu", "netduino2", "test-only plan", {}, "",
                                                       gdb_port=4566)
    starting._server_up = True
    for state in (S.CONFIGURING, S.READY, S.STARTING):
        starting.machine.advance(state)
    with_gdb(starting, health)
    window.session = starting
    assert starting.state == "starting" and not starting.capability_status(C.BREAKPOINTS).available
    manager = breakpoints_for(starting)
    spec = BreakpointSpec(file="/src/main.c", line=12)
    manager.add(spec)
    count = len(starting.ctl.sent)
    manager.install_startup(lambda: None)
    if allowed:
        assert len(starting.ctl.sent) == count + 1
        assert '-break-insert -f "/src/main.c:12"' in starting.ctl.sent[-1]
    else:
        settle(app)
        assert len(starting.ctl.sent) == count
        assert "cannot debug Arm" in manager.installed[spec.id].error
    close_breakpoints(app, window, starting, manager)


def test_run_to_cursor_continues_only_when_execution_is_available(app, window):
    no_execution = gdb_health(HealthState.LIMITED, (("execution", "test-only execution restriction"),))
    session = with_gdb(session_for(window), no_execution)
    manager = breakpoints_for(session)
    errors = []
    manager.error.connect(errors.append)
    manager.install_startup(lambda: None)
    manager.run_to("/src/main.c", 20)
    insert = session.ctl.sent[-1]
    assert "-break-insert" in insert and " -t " in insert
    token = insert.split("-", 1)[0]
    count = len(session.ctl.sent)
    session.ctl.feed(f'{token}^done,bkpt={{number="3",addr="0x08000120"}}')
    settle(app)
    assert all("-exec-continue" not in line for line in session.ctl.sent[count:])
    assert any("test-only execution restriction" in text and text.endswith(NOT_SENT) for text in errors)
    close_breakpoints(app, window, session, manager)
