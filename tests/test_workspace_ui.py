"""CORE-02: the IDE saves and reopens workspace state through forgem.core.workspace."""

import json
import os
from pathlib import Path

import pytest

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


def test_reopen_restores_state_written_as_schema_one(window, project):
    extra = Path(project.abspath("src/extra.c"))
    extra.write_text("int extra;\n", encoding="utf-8")
    assert window.open_project(project.path)
    window.editors.open_file(str(extra))
    window.watch.set_watches(["counter"])
    window.memory.addr_edit.setText("0x20000040")
    assert window.close_project()
    data = json.loads(state_file(project).read_text(encoding="utf-8"))
    assert data["schema"] == workspace.SESSION_SCHEMA and "src/extra.c" in data["open_files"]
    assert window.open_project(project.path)
    assert window.watch.watches == ["counter"]
    assert window.memory.addr_edit.text() == "0x20000040"
    assert os.path.normpath(window.editors.current_editor().path) == os.path.normpath(str(extra))


def test_legacy_state_reopens_and_unknown_keys_survive(window, project):
    state_file(project).parent.mkdir()
    state_file(project).write_text(json.dumps({"open_files": ["src/main.c"], "watches": ["legacy"],
                                               "later_feature": [1, 2]}), encoding="utf-8")
    assert window.open_project(project.path)
    assert window.watch.watches == ["legacy"]
    assert "earlier ForgeM" in output(window)
    assert window.close_project()
    data = json.loads(state_file(project).read_text(encoding="utf-8"))
    assert data["schema"] == 1 and data["later_feature"] == [1, 2] and data["watches"] == ["legacy"]


def test_corrupt_state_is_kept_reported_and_replaced(window, project):
    state_file(project).parent.mkdir()
    state_file(project).write_text("{not json", encoding="utf-8")
    assert window.open_project(project.path)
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
    assert window.open_project(project.path)
    assert "newer than this ForgeM supports" in output(window)
    window.watch.set_watches(["changed"])
    window._save_session()
    assert window.close_project()
    assert state_file(project).read_text(encoding="utf-8") == newer


def test_missing_saved_file_is_reported_on_reopen(window, project):
    state_file(project).parent.mkdir()
    state_file(project).write_text(json.dumps({"schema": 1, "open_files": ["src/main.c", "src/deleted.c"]}),
                                   encoding="utf-8")
    assert window.open_project(project.path)
    assert "src/deleted.c: was open; the file no longer exists" in output(window)


def test_save_failure_is_reported_once(window, project, monkeypatch):
    assert window.open_project(project.path)

    def fail(*_args):
        raise workspace.WorkspaceError("workspace state not saved: read-only folder")

    monkeypatch.setattr(workspace, "save_session", fail)
    window._save_session()
    window._save_session()
    assert output(window).count("read-only folder") == 1
    monkeypatch.undo()
    window._save_session()
    assert json.loads(state_file(project).read_text(encoding="utf-8"))["schema"] == 1
