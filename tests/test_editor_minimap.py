"""The minimap of the production editor: placement, navigation, folding, marks, settings."""

import pytest
from PySide6.QtCore import QPoint, Qt

from forgem.ui.design import SIZE
from forgem.ui.minimap import LINE_PITCH


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def make(app, tmp_path, lines, width=1000):
    from forgem.ui.editor import CodeEditor
    path = tmp_path / "long.c"
    path.write_text("".join(f"int value_{number} = {number};\n" for number in range(lines)))
    editor = CodeEditor()
    editor.resize(width, 500)
    editor.load(str(path))
    editor.show()
    app.processEvents()
    return editor


@pytest.fixture
def editor(app, tmp_path):
    widget = make(app, tmp_path, 2000)
    yield widget
    widget.close()
    widget.deleteLater()


def test_minimap_sits_between_the_text_and_the_scroll_bar(editor):
    minimap = editor.minimap
    assert minimap.isVisible()
    assert minimap.width() == SIZE["minimap_w"] == editor.viewportMargins().right()
    assert minimap.geometry().left() == editor.viewport().geometry().right() + 1
    assert minimap.geometry().height() == editor.viewport().height()
    bar = editor.verticalScrollBar()
    assert minimap.geometry().right() < bar.mapTo(editor, QPoint(0, 0)).x()


def test_a_narrow_editor_keeps_its_code_instead(app, editor):
    editor.resize(320, 500)
    app.processEvents()
    assert not editor.minimap.isVisible() and editor.viewportMargins().right() == 0
    editor.resize(1000, 500)
    app.processEvents()
    assert editor.minimap.isVisible()


def test_turning_it_off_returns_the_width_to_the_text(app, editor):
    from forgem.ui.editor import EditorOptions
    before = editor.viewport().width()
    editor.apply_options(EditorOptions(minimap=False))
    app.processEvents()
    assert not editor.minimap.isVisible()
    assert editor.viewport().width() == before + SIZE["minimap_w"]


def test_click_centres_that_line_and_dragging_reaches_both_ends(app, editor):
    from PySide6.QtTest import QTest
    minimap = editor.minimap
    QTest.mouseClick(minimap, Qt.LeftButton, pos=QPoint(40, 200))
    first, count = minimap.visible_range()
    assert abs((first + count // 2) - 200 // LINE_PITCH) <= count // 2 + 2
    assert first > 0
    centre = minimap.slider_rect().center().toPoint()
    QTest.mousePress(minimap, Qt.LeftButton, pos=centre)
    QTest.mouseMove(minimap, QPoint(centre.x(), minimap.height() * 3))
    assert editor.verticalScrollBar().value() == editor.verticalScrollBar().maximum()
    QTest.mouseMove(minimap, QPoint(centre.x(), -minimap.height() * 3))
    assert editor.verticalScrollBar().value() == 0
    QTest.mouseRelease(minimap, Qt.LeftButton, pos=centre)


def test_the_slider_stays_inside_the_widget_at_every_scroll_position(app, editor):
    bar = editor.verticalScrollBar()
    for value in (0, bar.maximum() // 3, bar.maximum() // 2, bar.maximum()):
        bar.setValue(value)
        app.processEvents()
        rect = editor.minimap.slider_rect()
        assert -1 <= rect.top() <= editor.minimap.height()
        assert rect.bottom() <= editor.minimap.height() + LINE_PITCH * 3


def test_folded_lines_leave_the_miniature(app, tmp_path):
    from forgem.ui.editor import CodeEditor
    path = tmp_path / "f.c"
    path.write_text("void f(void) {\n    a();\n    b();\n}\nint x;\n")
    editor = CodeEditor()
    editor.resize(900, 400)
    editor.load(str(path))
    editor.show()
    app.processEvents()
    assert editor.minimap.lines() == [0, 1, 2, 3, 4, 5]
    editor.fold_all()
    assert editor.minimap.lines() == [0, 3, 4, 5]
    editor.close()
    editor.deleteLater()


def test_marks_prefer_the_execution_point_then_errors(editor):
    editor.set_breakpoints({3, 4, 5})
    editor.set_diagnostics([(4, "warning", "w"), (5, "error", "e"), (5, "warning", "w2")])
    editor.set_exec_line(3)
    assert editor.minimap.marks() == {2: "execution", 3: "warning", 4: "error"}


def test_it_paints_the_syntax_colours(app, editor):
    from forgem.ui import themes
    from PySide6.QtGui import QColor
    editor.minimap.invalidate()
    app.processEvents()
    image = editor.minimap.grab().toImage()
    background = QColor(themes.current().base).rgb()
    colours = {image.pixel(x, y) for x in range(2, image.width()) for y in range(60, 120)}
    assert len(colours - {background}) >= 3


def test_view_menu_and_preference_switch_every_open_editor(app, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    window = MainWindow(Settings())
    try:
        window.resize(1400, 900)
        window.show()
        path = tmp_path / "a.c"
        path.write_text("int a;\n")
        window.editors.open_file(str(path))
        app.processEvents()
        editor = window.editors.current_editor()
        action = window.action_registry.commands["view.minimap"].action
        assert action.isCheckable() and action.isChecked() and editor.minimap.isVisible()
        action.trigger()
        assert not editor.minimap.isVisible()
        assert Settings.load().editor_minimap is False
        action.trigger()
        assert editor.minimap.isVisible()
    finally:
        window.editors.close_all()
        window.close()
        window.deleteLater()
