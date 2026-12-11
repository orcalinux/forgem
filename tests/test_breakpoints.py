"""Logical configuration, failure recovery and the production breakpoint workflow."""

from dataclasses import replace
import os

import pytest

from forgem.debug.breakpoints import BreakpointSpec, deserialize, insert_command, serialize, update_commands
from forgem.debug.mi_parser import parse_record
from conftest import available_capability


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class HeldController:
    def __init__(self):
        self.sent = []
        self.pending = []
        self.listeners = {}

    def send(self, command, callback):
        self.sent.append(command)
        self.pending.append(callback)

    def on(self, event, callback):
        self.listeners.setdefault(event, []).append(callback)

    def answer(self, text="^done"):
        self.pending.pop(0)(parse_record(text))


@pytest.fixture
def manager(app):
    from forgem.ui.breakpoint_manager import BreakpointManager
    owner = BreakpointManager()
    yield owner
    owner.detach()
    owner.deleteLater()


def connect(manager):
    from PySide6.QtCore import QObject, Signal

    class Session(QObject):
        stateChanged = Signal(str)
        stopped = Signal(dict)

    session = Session()
    session.ctl = HeldController()
    session.state = "stopped"
    session.capability_status = available_capability
    manager.attach(session)
    completed = []
    manager.install_startup(lambda: completed.append(True))
    return session, completed


@pytest.mark.parametrize("changes,fragment", [
    ({}, '-break-insert -f "/tmp/source with spaces.c:7"'),
    ({"enabled": False}, "-d"),
    ({"hardware": True, "temporary": True}, "-t -h"),
    ({"condition": "counter == 5", "ignore_count": 3}, '-c "counter == 5" -i 3'),
    ({"kind": "address", "expression": "0x08000100"}, '"*0x08000100"'),
    ({"kind": "function", "expression": "work"}, '"work"'),
    ({"kind": "watch", "expression": "g_count", "access": "read"}, '-break-watch -r "g_count"'),
    ({"kind": "watch", "expression": "g_count", "access": "access"}, '-break-watch -a "g_count"'),
])
def test_mi_request_preserves_the_requested_semantics(changes, fragment):
    spec = replace(BreakpointSpec(file="/tmp/source with spaces.c", line=7), **changes)
    assert fragment in insert_command(spec)


@pytest.mark.parametrize("changes", [
    {"line": 0}, {"ignore_count": -1}, {"kind": "unknown"},
    {"kind": "address", "expression": "main"}, {"condition": "x\n-exec-continue"},
    {"kind": "watch", "expression": "counter++"}, {"kind": "watch", "expression": "reset()"},
    {"kind": "watch", "expression": "counter", "temporary": True},
])
def test_invalid_and_side_effecting_watchpoint_requests_are_rejected(changes):
    with pytest.raises(ValueError):
        insert_command(replace(BreakpointSpec(file="/tmp/main.c", line=1), **changes))


def test_persistence_keeps_intentions_but_never_debugger_numbers_or_temporary_requests(tmp_path):
    spec = BreakpointSpec(file=str(tmp_path / "src/main.c"), line=12, condition="x > 5",
                          enabled=False, ignore_count=3, hardware=True)
    data = serialize([spec, replace(spec, id="temporary", temporary=True)], str(tmp_path))
    assert data["items"][0]["file"] == "src/main.c"
    assert len(data["items"]) == 1
    assert "number" not in data["items"][0]
    assert deserialize(data, str(tmp_path)) == [spec]
    assert deserialize({"version": 99}, str(tmp_path)) == []


def test_update_commands_have_reverse_operations():
    old = BreakpointSpec(file="/tmp/a.c", line=1)
    new = replace(old, enabled=False, condition="x == 4", ignore_count=2)
    assert update_commands("3", old, new) == [
        ('-break-condition 3 "x == 4"', '-break-condition 3 ""'),
        ("-break-after 3 2", "-break-after 3 0"),
        ("-break-disable 3", "-break-enable 3"),
    ]


@pytest.mark.parametrize("items", [None, 4, "invalid", [{"enabled": "false"}], [None, 4, []]])
def test_corrupt_saved_configuration_is_ignored_without_crashing(items, tmp_path):
    assert deserialize({"version": 1, "items": items}, str(tmp_path)) == []


def test_reconnect_reinstalls_intentions_without_reusing_session_identifiers(manager):
    spec = BreakpointSpec(kind="function", expression="main", enabled=False)
    manager.add(spec)
    session, _ = connect(manager)
    session.ctl.answer('^done,bkpt={number="14",addr="0x8000100"}')
    manager.detach()
    second, _ = connect(manager)
    assert "-d" in second.ctl.sent[0]
    second.ctl.answer('^done,bkpt={number="1",addr="0x8000100"}')
    assert manager.installed[spec.id].number == "1"


def test_manager_installs_before_startup_then_queues_changes_until_halted(manager):
    spec = BreakpointSpec(file="/tmp/main.c", line=10)
    manager.add(spec)
    session, completed = connect(manager)
    assert not completed and len(session.ctl.sent) == 1
    session.ctl.answer('^done,bkpt={number="1",addr="0x8000100",times="0"}')
    assert completed == [True]
    manager.execution_state("running")
    manager.edit(spec.id, enabled=False)
    assert manager.status(spec.id) == "queued"
    assert len(session.ctl.sent) == 1
    manager.execution_state("stopped")
    assert session.ctl.sent[-1] == "-break-disable 1"
    session.ctl.answer()
    assert manager.specs[spec.id].enabled is False
    assert manager.summary() == {"total": 1, "enabled": 0, "disabled": 1, "pending": 0, "installed": 1}


def test_failed_update_reverts_acknowledged_changes_and_preserves_the_original(manager):
    spec = BreakpointSpec(kind="function", expression="main")
    manager.add(spec)
    session, _ = connect(manager)
    session.ctl.answer('^done,bkpt={number="7",addr="0x8000100"}')
    manager.edit(spec.id, condition="x == 4", ignore_count=2)
    session.ctl.answer()
    session.ctl.answer('^error,msg="Ignore update rejected"')
    assert session.ctl.sent[-1] == '-break-condition 7 ""'
    session.ctl.answer()
    assert manager.specs[spec.id] == spec
    assert manager.status(spec.id) == "error"
    assert "Ignore update rejected" in manager.installed[spec.id].error


def test_failed_delete_restores_the_configuration_and_reports_the_backend_error(manager):
    spec = BreakpointSpec(kind="function", expression="main")
    manager.add(spec)
    session, _ = connect(manager)
    session.ctl.answer('^done,bkpt={number="2",addr="0x8000100"}')
    manager.remove(spec.id)
    session.ctl.answer('^error,msg="Target rejected delete"')
    assert manager.specs[spec.id] == spec
    assert manager.installed[spec.id].number == "2"
    assert manager.status(spec.id) == "error"


def test_previous_session_cannot_install_a_late_breakpoint(manager):
    spec = BreakpointSpec(kind="function", expression="main")
    manager.add(spec)
    session, completed = connect(manager)
    manager.detach()
    session.ctl.answer('^done,bkpt={number="5",addr="0x8000100"}')
    assert not manager.installed and not completed
    assert spec.id in manager.specs


def test_temporary_configured_before_start_is_installed_in_that_session(manager):
    spec = BreakpointSpec(kind="function", expression="main", temporary=True)
    manager.add(spec)
    session, completed = connect(manager)
    assert " -t " in session.ctl.sent[0]
    session.ctl.answer('^done,bkpt={number="1",addr="0x8000100"}')
    assert completed == [True]
    manager.detach()
    assert spec.id not in manager.specs


def test_watchpoint_configuration_is_applied_after_its_identifier_arrives(manager):
    spec = BreakpointSpec(kind="watch", expression="g_count", enabled=False, condition="g_count > 3")
    manager.add(spec)
    session, completed = connect(manager)
    session.ctl.answer('^done,wpt={number="4",exp="g_count"}')
    assert session.ctl.sent[-1] == '-break-condition 4 "g_count > 3"'
    session.ctl.answer()
    assert session.ctl.sent[-1] == "-break-disable 4"
    session.ctl.answer()
    assert completed == [True]


def test_run_to_cursor_removes_its_temporary_request_at_any_stop(manager):
    session, _ = connect(manager)
    manager.run_to("/tmp/main.c", 14)
    assert " -t " in session.ctl.sent[-1]
    assert not manager.can_run_to
    session.ctl.answer('^done,bkpt={number="9",addr="0x8000100"}')
    assert session.ctl.sent[-1] == "-exec-continue"
    session.ctl.answer("^running")
    manager.execution_state("running")
    manager.execution_state("stopped")
    manager.stopped({"reason": "signal-received"})
    assert "-break-delete 9" in session.ctl.sent
    session.ctl.answer()
    session.ctl.answer('^done,BreakpointTable={body=[]}')
    assert not manager.specs and not manager.installed


def test_unresolved_run_to_cursor_never_continues(manager):
    session, _ = connect(manager)
    manager.run_to("/tmp/missing.c", 30)
    session.ctl.answer('^done,bkpt={number="10",addr="<PENDING>",pending="missing.c:30"}')
    assert "-exec-continue" not in session.ctl.sent
    assert session.ctl.sent[-1] == "-break-delete 10"
    session.ctl.answer()
    assert not manager.specs


def test_bulk_actions_and_legacy_restore_preserve_disabled_configuration(manager, tmp_path):
    manager.restore(None, str(tmp_path), [("main.c", 8), ("main.c", -1)])
    assert manager.at(str(tmp_path / "main.c"), 8)
    manager.set_all_enabled(False)
    assert manager.summary()["disabled"] == 1
    manager.set_all_enabled(True)
    assert manager.summary()["enabled"] == 1
    manager.clear()
    assert manager.summary()["total"] == 0


def test_panel_checkbox_and_gutter_use_the_same_logical_owner(app, manager, tmp_path):
    from PySide6.QtCore import Qt
    from forgem.ui.breakpoint_panel import BreakpointsPanel
    from forgem.ui.editor import EditorTabs
    path = tmp_path / "main.c"
    path.write_text("int main(void) {\n    return 0;\n}\n")
    tabs = EditorTabs()
    tabs.set_breakpoint_manager(manager)
    editor = tabs.open_file(str(path))
    panel = BreakpointsPanel(manager)
    editor.toggle_breakpoint(2)
    assert panel.tree.topLevelItemCount() == 1
    row = panel.tree.topLevelItem(0)
    row.setCheckState(0, Qt.Unchecked)
    assert not manager.at(str(path), 2).enabled
    assert editor.breakpoints == {2}
    assert "1 disabled" in panel.summary.text()
    manager.remap(str(path), {2: 3})
    assert editor.breakpoints == {3}
    assert panel.tree.topLevelItem(0).text(0) == "main.c:3"
    panel.tree.setCurrentItem(panel.tree.topLevelItem(0))
    manager.set_all_enabled(True)
    assert panel.tree.currentItem().text(0) == "main.c:3"
    panel.resize(400, 500)
    panel.show()
    app.processEvents()
    assert panel.tree.isColumnHidden(1) and panel.tree.isColumnHidden(2)
    assert not panel.tree.isColumnHidden(4)
    for _ in range(5):
        panel._fit_columns()
        app.processEvents()
        assert panel.tree.isColumnHidden(1) and panel.tree.isColumnHidden(2)
    visible = sum(panel.tree.columnWidth(index) for index in (0, 3, 4))
    assert visible <= panel.tree.viewport().width()
    editor.set_breakpoints({2, 3})
    assert manager.at(str(path), 2) and manager.at(str(path), 3)
    assert panel.tree.topLevelItemCount() == 2
    panel.close()
    tabs.close()
    panel.deleteLater()
    tabs.deleteLater()


def test_toggling_a_row_checkbox_never_frees_the_row_inside_its_own_change_signal(tmp_path):
    import subprocess
    import sys
    import textwrap
    import forgem
    script = textwrap.dedent("""
        import sys
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        app = QApplication(sys.argv)
        from forgem.ui.breakpoint_manager import BreakpointManager
        from forgem.ui.breakpoint_panel import BreakpointsPanel
        manager = BreakpointManager()
        manager.restore(None, sys.argv[1], [("main.c", 2)])
        panel = BreakpointsPanel(manager)
        seen = []
        panel.tree.itemChanged.connect(lambda item, column: seen.append(item.data(0, Qt.UserRole)))
        row = panel.tree.topLevelItem(0)
        row.setCheckState(0, Qt.Unchecked)
        spec = next(iter(manager.specs.values()))
        assert not spec.enabled and seen == [spec.id], seen
        assert "1 disabled" in panel.summary.text()
        for _ in range(3):
            app.processEvents()
        assert panel.tree.topLevelItemCount() == 1
        assert panel.tree.topLevelItem(0).checkState(0) == Qt.Unchecked
        print("row-survived")
    """)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=os.pathsep.join(filter(None, [os.path.dirname(os.path.dirname(forgem.__file__)),
                                                        os.environ.get("PYTHONPATH")])))
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], env=env, capture_output=True,
                            text=True, timeout=120)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert "row-survived" in result.stdout
