"""Multiple carets in the production editor: typing, deleting, clipboard, undo, folding, window."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest

SOURCE = """int alpha = 1;
int beta = 2;
int gamma = 3;
static void f(void)
{
    alpha++;
}
"""


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editor(app, tmp_path):
    from forgem.ui.editor import CodeEditor
    path = tmp_path / "main.c"
    path.write_text(SOURCE)
    widget = CodeEditor()
    widget.resize(800, 500)
    widget.load(str(path))
    widget.show()
    widget.setFocus()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()


def at(editor, line, column=0):
    cursor = QTextCursor(editor.document().findBlockByNumber(line - 1))
    cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, column)
    editor.setTextCursor(cursor)


def lines(editor):
    return editor.toPlainText().split("\n")


def three_carets_at_line_start(editor):
    at(editor, 1)
    assert editor.add_cursor_below() and editor.add_cursor_below()
    assert len(editor.multi.cursors()) == 3


def test_typing_reaches_every_caret_as_one_undo_step(editor):
    three_carets_at_line_start(editor)
    QTest.keyClicks(editor, "const ")
    assert lines(editor)[:3] == ["const int alpha = 1;", "const int beta = 2;", "const int gamma = 3;"]
    QTest.keyClicks(editor, "u")
    editor.undo()                                     # a new word is its own step
    assert lines(editor)[:3] == ["const int alpha = 1;", "const int beta = 2;", "const int gamma = 3;"]
    editor.undo()                                     # the typed word and its space: one step
    assert editor.toPlainText() == SOURCE
    assert not editor.multi, "an outside change (Undo) ends multi-caret editing"


def test_backspace_delete_and_movement_act_on_every_caret(editor):
    three_carets_at_line_start(editor)
    QTest.keyClick(editor, Qt.Key_Delete)
    QTest.keyClick(editor, Qt.Key_Delete)
    QTest.keyClick(editor, Qt.Key_Delete)
    QTest.keyClick(editor, Qt.Key_Delete)
    assert lines(editor)[:3] == ["alpha = 1;", "beta = 2;", "gamma = 3;"]
    QTest.keyClick(editor, Qt.Key_End)
    QTest.keyClick(editor, Qt.Key_Backspace)
    assert lines(editor)[:3] == ["alpha = 1", "beta = 2", "gamma = 3"]
    QTest.keyClick(editor, Qt.Key_Left, Qt.ShiftModifier)
    QTest.keyClicks(editor, "9")
    assert lines(editor)[:3] == ["alpha = 9", "beta = 9", "gamma = 9"]


def test_enter_keeps_indentation_at_each_caret(editor):
    at(editor, 5, 1)                                  # after "{"
    editor.multi.toggle_at(editor.document().findBlockByNumber(3).position() + len("static void f(void)"))
    assert len(editor.multi.cursors()) == 2
    QTest.keyClick(editor, Qt.Key_Return)
    text = lines(editor)
    assert text[3] == "static void f(void)" and text[4] == ""
    assert text[5] == "{" and text[6] == "    "


def test_breakpoints_stay_on_their_lines_between_carets(editor):
    editor.breakpoints = {2, 6}
    at(editor, 1)
    editor.add_cursor_below()
    editor.add_cursor_below()
    QTest.keyClick(editor, Qt.Key_Return)
    # each caret pushed its own line down by one: line 2 -> 4, line 6 (below all carets) -> 9
    assert lines(editor)[3] == "int beta = 2;"
    assert editor.breakpoints == {4, 9}


def test_next_occurrence_and_select_all(editor):
    at(editor, 1, 5)                                  # inside "alpha"
    assert editor.add_next_occurrence()               # first press selects the word
    assert editor.textCursor().selectedText() == "alpha" and not editor.multi
    assert editor.add_next_occurrence()
    assert len(editor.multi.cursors()) == 2
    assert not editor.add_next_occurrence(), "no third whole-word occurrence"
    QTest.keyClicks(editor, "speed")
    assert lines(editor)[0] == "int speed = 1;" and lines(editor)[5] == "    speed++;"
    editor.multi.clear()
    at(editor, 1, 0)
    assert editor.select_all_occurrences() == 3       # "int" on three lines


def test_copy_then_paste_one_line_per_caret(app, editor):
    from PySide6.QtWidgets import QApplication
    at(editor, 1)
    editor.add_cursor_below()
    editor.add_cursor_below()
    for _ in range(3):
        QTest.keyClick(editor, Qt.Key_Right, Qt.ShiftModifier)
    editor.copy()
    assert QApplication.clipboard().text() == "int\nint\nint"
    QTest.keyClick(editor, Qt.Key_End)
    editor.paste()
    assert lines(editor)[:3] == ["int alpha = 1;int", "int beta = 2;int", "int gamma = 3;int"]


def test_escape_and_plain_click_end_multi_caret_editing(app, editor):
    three_carets_at_line_start(editor)
    QTest.keyClick(editor, Qt.Key_Escape)
    assert not editor.multi
    three_carets_at_line_start(editor)
    QTest.mouseClick(editor.viewport(), Qt.LeftButton, pos=QPoint(200, 5))
    assert not editor.multi


def test_alt_click_adds_and_removes_a_caret(app, editor):
    at(editor, 1)
    point = editor.cursorRect(QTextCursor(editor.document().findBlockByNumber(2))).center()
    QTest.mouseClick(editor.viewport(), Qt.LeftButton, Qt.AltModifier, point)
    assert len(editor.multi.cursors()) == 2
    QTest.mouseClick(editor.viewport(), Qt.LeftButton, Qt.AltModifier, point)
    assert len(editor.multi.cursors()) == 1


def test_folding_drops_carets_on_hidden_lines(editor):
    at(editor, 5)
    editor.add_cursor_below()
    assert len(editor.multi.cursors()) == 2
    at(editor, 4)
    editor.refresh_folding()
    editor.multi.extras = [QTextCursor(editor.document().findBlockByNumber(5))]
    assert editor.fold_current()
    assert not editor.multi


def test_reloading_clears_extra_carets(editor, tmp_path):
    three_carets_at_line_start(editor)
    editor.load(editor.path)
    assert not editor.multi


def test_window_commands_live_in_the_edit_menu_and_need_an_editor(app, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    window = MainWindow(Settings())
    try:
        keys = ("cursor_above", "cursor_below", "next_occurrence", "all_occurrences")
        commands = {key: window.action_registry.commands[f"edit.{key}"].action for key in keys}
        assert not any(action.isEnabled() for action in commands.values())
        assert [action.shortcut().toString() for action in commands.values()] == [
            "Alt+Shift+Up", "Alt+Shift+Down", "Alt+J", "Ctrl+Alt+Shift+J"]
        assert [s.toString() for s in commands["cursor_below"].shortcuts()] == ["Alt+Shift+Down", "Ctrl+Alt+Down"]
        path = tmp_path / "main.c"
        path.write_text(SOURCE)
        window.editors.open_file(str(path))
        app.processEvents()
        assert all(action.isEnabled() for action in commands.values())
        commands["cursor_below"].trigger()
        assert len(window.editors.current_editor().multi.cursors()) == 2
        menu = [a for a in window.menuBar().actions() if a.text() == "&Edit"][0].menu()
        carets = [a for a in menu.actions() if a.text() == "&Multiple Cursors"][0].menu()
        assert set(carets.actions()) >= set(commands.values())
    finally:
        window.editors.close_all()
        window.close()
        window.deleteLater()
