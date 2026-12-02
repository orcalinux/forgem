"""Clean from the main window: runs off the GUI thread and reports refusals (FND-07)."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QCloseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.core import builder  # noqa: E402
from forgem.ui import themes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    return a


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.core.templates import create_project
    from forgem.ui.main_window import MainWindow
    monkeypatch.setattr(Settings, "save", lambda self: None)
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    w = MainWindow(Settings())
    assert w.open_project(project.path)
    yield w
    if w.build_worker is not None:
        w.build_worker.wait(5000)
        app.processEvents()
    w.intel.shutdown()
    w.close()
    w.deleteLater()


def wait_for_worker(app, w, timeout=5.0):
    deadline = time.monotonic() + timeout
    while w.build_worker is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert w.build_worker is None


def test_unsafe_clean_is_reported_and_deletes_nothing(app, window, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "keep.txt"
    marker.write_text("preserve")
    window.project.target().output_dir = "../outside"
    window.clean()
    wait_for_worker(app, window)
    assert marker.read_text() == "preserve"
    text, ok = window.build_panel._summary
    assert not ok and "Clean failed" in text
    assert all(action.isEnabled() for action in window.project_actions)


def test_window_stays_open_while_clean_runs(app, window, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(builder, "clean", lambda project, *a: (release.wait(5), [])[1])
    window.clean()
    assert window.build_worker is not None and window.build_worker.clean_only
    assert not window.a_stop_build.isEnabled()
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    release.set()
    wait_for_worker(app, window)
    text, ok = window.build_panel._summary
    assert ok and text.startswith("Generated build artifacts cleaned")
    assert Path(window.project.directory).is_dir()
