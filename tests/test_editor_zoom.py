"""Editor-only zoom: actions, wheel handling, persistence and cursor safety."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QKeySequence, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.ui import themes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


@pytest.fixture
def editor_tabs(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    path = tmp_path / "zoom.c"
    path.write_text("".join(f"int value_{i} = {i};\n" for i in range(80)), encoding="utf-8")
    tabs = EditorTabs()
    tabs.resize(900, 500)
    tabs.apply_settings("Monospace", 11, 4, 100)
    tabs.open_file(str(path))
    tabs.show()
    for _ in range(4):
        app.processEvents()
    yield tabs, path
    tabs.hide()
    tabs.deleteLater()
    app.processEvents()


def spin(app, count=4):
    for _ in range(count):
        app.processEvents()


def wheel(editor, delta, modifiers=Qt.ControlModifier):
    event = QWheelEvent(
        QPointF(editor.viewport().rect().center()),
        QPointF(editor.viewport().mapToGlobal(editor.viewport().rect().center())),
        QPoint(0, 0), QPoint(0, delta), Qt.NoButton, modifiers,
        Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(editor.viewport(), event)
    spin(QApplication.instance())


def test_zoom_in_out_reset_change_only_effective_font(editor_tabs):
    tabs, _path = editor_tabs
    editor = tabs.current_editor()
    initial = editor.font().pointSize()
    gutter = editor.gutter_width()
    tabs.zoom_in()
    assert tabs.zoom_percent == 110
    assert editor.font().pointSize() > initial
    assert editor.gutter_width() >= gutter
    tabs.zoom_in()
    tabs.zoom_out()
    assert tabs.zoom_percent == 110
    tabs.reset_zoom()
    assert tabs.zoom_percent == 100
    assert editor.font().pointSize() == tabs.font_size


def test_zoom_clamps_to_safe_limits(editor_tabs):
    tabs, _path = editor_tabs
    for _ in range(100):
        tabs.zoom_in()
    assert tabs.zoom_percent == 250
    assert tabs.effective_font_size() == min(40, round(11 * 2.5))
    for _ in range(100):
        tabs.zoom_out()
    assert tabs.zoom_percent == 60
    assert tabs.effective_font_size() == max(6, round(11 * 0.6))


def test_zoom_does_not_dirty_undo_breakpoints_or_cursor(editor_tabs):
    tabs, _path = editor_tabs
    editor = tabs.current_editor()
    editor.set_breakpoints({7, 19})
    editor.go_to_line(31, 4, focus=False)
    before_text = editor.toPlainText()
    before_modified = editor.is_modified
    line, column = editor.cursor_line_col()
    tabs.zoom_in()
    tabs.zoom_out()
    tabs.reset_zoom()
    assert editor.toPlainText() == before_text
    assert editor.is_modified is before_modified is False
    assert editor.breakpoints == {7, 19}
    assert editor.cursor_line_col() == (line, column)


def test_ctrl_wheel_zooms_and_plain_wheel_scrolls(editor_tabs):
    tabs, _path = editor_tabs
    editor = tabs.current_editor()
    scroll = editor.verticalScrollBar()
    scroll.setValue(scroll.minimum())
    plain = scroll.value()
    wheel(editor, -120, Qt.NoModifier)
    assert scroll.value() > plain
    assert tabs.zoom_percent == 100
    wheel(editor, 120, Qt.ControlModifier)
    assert tabs.zoom_percent == 110
    wheel(editor, -120, Qt.ControlModifier)
    assert tabs.zoom_percent == 100


def test_main_window_exposes_conflict_free_zoom_actions_and_persists(app, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    monkeypatch.setattr(Settings, "save", lambda self: None)
    settings = Settings(editor_font_size=11, editor_zoom=100)
    window = MainWindow(settings)
    window.resize(1200, 800)
    window.show()
    spin(app)
    try:
        assert window.a_zoom_in.shortcuts() == [QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")]
        assert "Ctrl+0" in window.a_zoom_reset.shortcut().toString()
        assert "view.zoom_in" in window.action_registry.commands
        assert window.action_registry.conflicts(
            "view.zoom_in", window.a_zoom_in.shortcut()) == []
        window.editors.zoom_in()
        assert settings.editor_zoom == 110
        window.editors.reset_zoom()
        assert settings.editor_zoom == 100
    finally:
        window.intel.shutdown()
        window.close()
        window.deleteLater()
        spin(app)
