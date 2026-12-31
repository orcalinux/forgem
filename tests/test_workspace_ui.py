"""CORE-02: the IDE saves and reopens workspace state through forgem.core.workspace."""

import json
import os
from pathlib import Path

import pytest
from conftest import wait_for_gui

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from forgem.core import workspace
from forgem.core.templates import create_project
from forgem.ui import themes


@pytest.fixture
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    yield application
    application.processEvents()


@pytest.fixture
def window(app, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    widget = MainWindow(settings)
    widget.show()
    app.processEvents()
    yield widget
    for editor in widget.editors.editors():
        editor.document().setModified(False)
    widget.close()
    widget.deleteLater()
    app.processEvents()


@pytest.fixture
def project(tmp_path):
    return create_project(str(tmp_path / "ui project"), "ui", "STM32F407VG")


def state_file(project) -> Path:
    return Path(project.directory) / ".forgem" / "session.json"


def output(window) -> str:
    return window.output.log.toPlainText()


def open_and_restore(window, project):
    assert window.open_project(project.path)
    wait_for_gui(QApplication.instance(), lambda: not window.session_loader.pending)


def test_reopen_restores_state_written_as_schema_one(window, project):
    extra = Path(project.abspath("src/extra.c"))
    extra.write_text("int extra;\n", encoding="utf-8")
    open_and_restore(window, project)
    window.editors.open_file(str(extra))
    window.watch.set_watches(["counter"])
    window.memory.addr_edit.setText("0x20000040")
    assert window.close_project()
    data = json.loads(state_file(project).read_text(encoding="utf-8"))
    assert data["schema"] == workspace.SESSION_SCHEMA and "src/extra.c" in data["open_files"]
    open_and_restore(window, project)
    assert window.watch.watches == ["counter"]
    assert window.memory.addr_edit.text() == "0x20000040"
    assert os.path.normpath(window.editors.current_editor().path) == os.path.normpath(str(extra))


def test_legacy_state_reopens_and_unknown_keys_survive(window, project):
    state_file(project).parent.mkdir()
    state_file(project).write_text(json.dumps({"open_files": ["src/main.c"], "watches": ["legacy"],
                                               "later_feature": [1, 2]}), encoding="utf-8")
    open_and_restore(window, project)
    assert window.watch.watches == ["legacy"]
    assert "earlier ForgeM" in output(window)
    assert window.close_project()
    data = json.loads(state_file(project).read_text(encoding="utf-8"))
    assert data["schema"] == 1 and data["later_feature"] == [1, 2] and data["watches"] == ["legacy"]


def test_corrupt_state_is_kept_reported_and_replaced(window, project):
    state_file(project).parent.mkdir()
    state_file(project).write_text("{not json", encoding="utf-8")
    open_and_restore(window, project)
    kept = [p for p in state_file(project).parent.iterdir() if p.name.startswith("session.json.corrupt-")]
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == "{not json"
    assert kept[0].name in output(window)
    assert window.close_project()
    assert json.loads(state_file(project).read_text(encoding="utf-8"))["schema"] == 1
    assert kept[0].read_text(encoding="utf-8") == "{not json"


def test_newer_state_is_not_overwritten(window, project):
    state_file(project).parent.mkdir()
    newer = '{"schema": 7, "open_files": ["src/main.c"]}'
    state_file(project).write_text(newer, encoding="utf-8")
    open_and_restore(window, project)
    assert "newer than this ForgeM supports" in output(window)
    window.watch.set_watches(["changed"])
    window._save_session()
    assert window.close_project()
    assert state_file(project).read_text(encoding="utf-8") == newer


def test_missing_saved_file_is_reported_on_reopen(window, project):
    state_file(project).parent.mkdir()
    state_file(project).write_text(json.dumps({"schema": 1, "open_files": ["src/main.c", "src/deleted.c"]}),
                                   encoding="utf-8")
    open_and_restore(window, project)
    assert "src/deleted.c: was open; the file no longer exists" in output(window)


def test_save_failure_is_reported_once(window, project, monkeypatch):
    open_and_restore(window, project)

    def fail(*_args):
        raise workspace.WorkspaceError("workspace state not saved: read-only folder")

    monkeypatch.setattr(workspace, "save_session", fail)
    window._save_session()
    window._save_session()
    assert output(window).count("read-only folder") == 1
    monkeypatch.undo()
    window._save_session()
    assert json.loads(state_file(project).read_text(encoding="utf-8"))["schema"] == 1


def test_slow_workspace_restore_remains_responsive_and_drops_closed_project(app, window, project,
                                                                           tmp_path, monkeypatch):
    import threading
    import time
    from test_tool_discovery_async import Ticks, settle, spin

    other = create_project(str(tmp_path / "next"), "next", "STM32F407VG")
    workspace.save_session(project, workspace.WorkspaceState(watches=["old project"]))
    workspace.save_session(other, workspace.WorkspaceState(watches=["current project"]))
    entered, release = threading.Event(), threading.Event()
    original = workspace.load_session

    def slow_load(current):
        if current.path == project.path:
            entered.set()
            assert release.wait(10)
        return original(current)

    monkeypatch.setattr(workspace, "load_session", slow_load)
    try:
        requested = time.perf_counter()
        assert window.open_project(project.path)
        assert time.perf_counter() - requested < 0.5
        assert spin(app, entered.is_set)
        timer = Ticks()
        started = time.perf_counter()
        settle(app, 0.8)
        gap = timer.worst(started, time.perf_counter())
        print(f"Workspace restore maximum Qt event-loop gap: {gap * 1000:.1f} ms")
        assert gap < 0.25
        assert window.open_project(other.path)
        assert window.session_loader.pending
    finally:
        release.set()
    wait_for_gui(app, lambda: not window.session_loader.pending)
    assert window.watch.watches == ["current project"]
    assert original(project).state.watches == ["old project"]


def test_workspace_restore_keeps_edits_and_active_tab_while_loading_editor_text(app, window, project, monkeypatch):
    import threading
    from forgem.ui import main_window
    from test_tool_discovery_async import spin

    main = project.abspath("src/main.c")
    extra = Path(project.abspath("src/extra.c"))
    extra.write_text("int extra;\n", encoding="utf-8")
    workspace.save_session(project, workspace.WorkspaceState(open_files=["src/main.c", "src/extra.c"],
                                                             current="src/main.c", watches=["saved"],
                                                             breakpoints=[("src/main.c", 3)]))
    entered, release = threading.Event(), threading.Event()
    read = main_window.read_source_text

    def slow_read(path):
        if path == main:
            entered.set()
            assert release.wait(10)
        return read(path)

    monkeypatch.setattr(main_window, "read_source_text", slow_read)
    try:
        assert window.open_project(project.path)
        assert spin(app, entered.is_set)
        active = window.editors.open_file(str(extra))
        active.setPlainText("int changed;\n")
        window.watch.set_watches(["edited"])
        window.breakpoint_manager.toggle(str(extra), 1)
    finally:
        release.set()
    wait_for_gui(app, lambda: not window.session_loader.pending)
    assert window.editors.current_editor() is active
    assert active.toPlainText() == "int changed;\n"
    assert window.editors.editor_for(main) is not None
    assert window.watch.watches == ["edited"]
    assert window.breakpoint_manager.at(main, 3) is not None
    assert window.breakpoint_manager.at(str(extra), 1) is not None


def test_debug_start_waits_for_saved_breakpoints(app, window, project, monkeypatch):
    import threading
    from PySide6.QtCore import QObject, Signal
    from forgem.ui import main_window
    from test_tool_discovery_async import spin

    workspace.save_session(project, workspace.WorkspaceState(watches=["saved"],
                                                             breakpoints=[("src/main.c", 3)]))
    entered, release = threading.Event(), threading.Event()
    original = workspace.load_session

    def slow_load(current):
        if current.path == project.path:
            entered.set()
            assert release.wait(10)
        return original(current)

    monkeypatch.setattr(workspace, "load_session", slow_load)

    class FakeDebug(QObject):
        state = "stopped"
        message = Signal(str, str)
        consoleText = Signal(str)
        serialText = Signal(str, str)
        stateChanged = Signal(str)
        stopped = Signal(object)
        ended = Signal()
        channelsReady = Signal(object, object)
        started = False

        def __init__(self, *args):
            super().__init__()
            self.ctl = type("Ctl", (), {"on": lambda self, *a: None})()

        def start(self, argv):
            FakeDebug.started = True
            return True

        def stop(self):
            pass

        def capability_status(self, capability):
            from forgem.engines.capabilities import CapabilityCatalog, CapabilityContext
            return CapabilityCatalog((), CapabilityContext()).status(capability)

    monkeypatch.setattr(main_window, "DebugSession", FakeDebug)
    try:
        assert window.open_project(project.path)
        assert spin(app, entered.is_set)
        window._start_debug_now()
        assert window._debug_after_restore and not FakeDebug.started
    finally:
        release.set()
    wait_for_gui(app, lambda: not window.session_loader.pending)
    assert FakeDebug.started
    assert window.breakpoint_manager.at(project.abspath("src/main.c"), 3) is not None
