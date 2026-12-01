"""Everyday line editing: duplicate, move, delete, indent, bracket jump, wrap, whitespace."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextCursor, QTextOption  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QPlainTextEdit  # noqa: E402

from forgem.ui import themes  # noqa: E402

TEXT = "int a = 1;\nint b = 2;\nint c = 3;\nint d = 4;"


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


@pytest.fixture
def editor(app):
    from forgem.ui.editor import CodeEditor
    ed = CodeEditor("lines.c")
    ed.setPlainText(TEXT)
    ed.document().setModified(False)
    yield ed
    ed.deleteLater()
    app.processEvents()


def put(ed, line, column=0, end_line=None, end_column=0):
    doc = ed.document()
    cur = ed.textCursor()
    cur.setPosition(doc.findBlockByNumber(line).position() + column)
    if end_line is not None:
        cur.setPosition(doc.findBlockByNumber(end_line).position() + end_column, QTextCursor.KeepAnchor)
    ed.setTextCursor(cur)


def lines(ed):
    return ed.toPlainText().split("\n")


def undo_count(ed):
    return ed.document().availableUndoSteps()


def test_duplicate_line_keeps_column_and_is_one_undo_step(editor):
    put(editor, 1, 4)
    editor.duplicate_line()
    assert lines(editor) == ["int a = 1;", "int b = 2;", "int b = 2;", "int c = 3;", "int d = 4;"]
    assert editor.textCursor().blockNumber() == 2 and editor.textCursor().positionInBlock() == 4
    editor.undo()                                           # one undo step restores everything
    assert editor.toPlainText() == TEXT


def test_duplicate_selection_inside_a_line_copies_only_the_selection(editor):
    put(editor, 0, 4, 0, 5)
    editor.duplicate_line()
    assert lines(editor)[0] == "int aa = 1;"
    assert editor.textCursor().selectedText() == "a"


def test_duplicate_last_line_and_multi_line_selection(editor):
    put(editor, 2, 0, 3, 3)
    editor.duplicate_line()
    assert lines(editor) == ["int a = 1;", "int b = 2;", "int c = 3;", "int d = 4;", "int c = 3;", "int d = 4;"]
    assert editor.textCursor().selectedText() == "int c = 3;\u2029int"


def test_move_lines_up_down_carry_selection_and_breakpoints(editor):
    editor.set_breakpoints({2})
    put(editor, 1, 2)
    assert editor.move_lines_down()
    assert lines(editor) == ["int a = 1;", "int c = 3;", "int b = 2;", "int d = 4;"]
    assert editor.textCursor().blockNumber() == 2 and editor.textCursor().positionInBlock() == 2
    assert editor.breakpoints == {3}
    assert editor.move_lines_up() and editor.move_lines_up()
    assert lines(editor)[0] == "int b = 2;"
    assert editor.breakpoints == {1}
    assert not editor.move_lines_up()                       # already at the top
    put(editor, 1, 0, 3, 2)                                 # lines 2-4 selected
    assert not editor.move_lines_down()                     # last line included
    assert editor.move_lines_up()
    assert lines(editor) == ["int a = 1;", "int c = 3;", "int d = 4;", "int b = 2;"]
    assert editor.textCursor().selectedText() == "int a = 1;\u2029int c = 3;\u2029in"


def test_move_lines_is_one_undo_step(editor):
    put(editor, 0)
    editor.move_lines_down()
    editor.undo()
    assert editor.toPlainText() == TEXT


def test_selection_ending_at_line_start_excludes_that_line(editor):
    put(editor, 0, 0, 2, 0)                                 # lines 1-2 (cursor at start of 3)
    editor.move_lines_down()
    assert lines(editor) == ["int c = 3;", "int a = 1;", "int b = 2;", "int d = 4;"]


def test_delete_lines_removes_breakpoints_of_deleted_lines_only(editor):
    editor.set_breakpoints({1, 2, 3})
    put(editor, 1, 6)
    editor.delete_lines()
    assert lines(editor) == ["int a = 1;", "int c = 3;", "int d = 4;"]
    assert editor.breakpoints == {1, 2}
    assert editor.textCursor().blockNumber() == 1 and editor.textCursor().positionInBlock() == 6
    put(editor, 0)
    editor.delete_lines()
    assert lines(editor) == ["int c = 3;", "int d = 4;"]
    assert editor.breakpoints == {1}
    put(editor, 1, 0)
    editor.delete_lines()
    assert editor.toPlainText() == "int c = 3;"
    editor.delete_lines()
    assert editor.toPlainText() == ""


def test_tab_and_shift_tab_indent_and_outdent_a_selection(editor):
    put(editor, 0, 2, 2, 3)
    QTest.keyClick(editor, Qt.Key_Tab)
    assert lines(editor)[:3] == ["    int a = 1;", "    int b = 2;", "    int c = 3;"]
    assert lines(editor)[3] == "int d = 4;"
    editor.undo()                                           # the whole indent is one undo step
    assert editor.toPlainText() == TEXT
    editor.redo()
    put(editor, 0, 2, 2, 3)
    QTest.keyClick(editor, Qt.Key_Backtab, Qt.ShiftModifier)
    assert editor.toPlainText() == TEXT
    put(editor, 0, 0, 0, 3)                                 # one-line selection: Tab replaces it
    QTest.keyClick(editor, Qt.Key_Tab)
    assert lines(editor)[0] == "     a = 1;"


def test_outdent_removes_a_tab_or_at_most_tab_width_spaces(editor):
    editor.setPlainText("\tx;\n      y;\n z;")
    put(editor, 0, 0, 2, 1)
    editor.outdent_lines()
    assert editor.toPlainText() == "x;\n  y;\nz;"


def test_go_to_matching_bracket_jumps_both_ways(editor):
    editor.setPlainText("f(a[1], b) { x; }")
    put(editor, 0, 1)                                       # before "("
    assert editor.go_to_matching_bracket()
    assert editor.textCursor().position() == 10             # after ")"
    assert editor.go_to_matching_bracket()
    assert editor.textCursor().position() == 1
    editor.setPlainText("abc")
    put(editor, 0, 1)
    assert not editor.go_to_matching_bracket()


def test_word_wrap_and_whitespace_toggle_without_touching_text(editor):
    editor.set_word_wrap(True)
    assert editor.lineWrapMode() == QPlainTextEdit.WidgetWidth
    editor.set_show_whitespace(True)
    assert editor.document().defaultTextOption().flags() & QTextOption.ShowTabsAndSpaces
    editor.set_show_whitespace(False)
    editor.set_word_wrap(False)
    assert not editor.document().defaultTextOption().flags() & QTextOption.ShowTabsAndSpaces
    assert editor.lineWrapMode() == QPlainTextEdit.NoWrap
    assert not editor.document().isModified() and undo_count(editor) == 0


@pytest.fixture
def window(app, monkeypatch, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    saved = []
    settings = Settings(editor_word_wrap=True)
    monkeypatch.setattr(Settings, "save", lambda self: saved.append(self.editor_show_whitespace))
    widget = MainWindow(settings)
    widget.resize(1200, 800)
    widget.show()
    app.processEvents()
    path = tmp_path / "main.c"
    path.write_text(TEXT, encoding="utf-8")
    yield widget, path, saved
    for ed in widget.editors.editors():
        ed.document().setModified(False)
    widget.intel.shutdown()
    widget.close()
    widget.deleteLater()
    app.processEvents()


def test_commands_are_registered_scoped_and_in_the_menus(window):
    widget, path, _saved = window
    registry = widget.action_registry
    for key, shortcut in {"edit.duplicate": "Ctrl+D", "edit.line_up": "Alt+Up", "edit.line_down": "Alt+Down",
                          "edit.delete_line": "Ctrl+Shift+K", "edit.bracket": "Ctrl+Shift+M",
                          "edit.indent": "Ctrl+]", "edit.outdent": "Ctrl+["}.items():
        action = registry.commands[key].action
        assert action.shortcut().toString() == shortcut
        assert action.shortcutContext() == Qt.WidgetShortcut
        assert not action.icon().isNull()
        assert not action.isEnabled()                       # nothing open yet
    assert registry.commands["view.word_wrap"].action.shortcut().toString() == "Alt+Z"
    edit_menu = next(a.menu() for a in widget.menuBar().actions() if a.text() == "&Edit")
    assert widget.a_duplicate in edit_menu.actions() and widget.a_line_down in edit_menu.actions()
    assert widget.a_word_wrap in widget.view_menu.actions()
    ed = widget.editors.open_file(str(path))
    QApplication.processEvents()
    assert widget.a_duplicate.isEnabled()
    assert set(registry.editor_actions()) <= set(ed.actions())


def test_shortcut_runs_in_the_editor_but_not_in_a_dropdown(window, app):
    widget, path, _saved = window
    ed = widget.editors.open_file(str(path))
    widget.activateWindow()
    ed.setFocus()
    app.processEvents()
    put(ed, 0)
    QTest.keyClick(ed, Qt.Key_Down, Qt.AltModifier)
    assert lines(ed)[1] == "int a = 1;"
    QTest.keyClick(ed, Qt.Key_D, Qt.ControlModifier)
    assert lines(ed)[2] == "int a = 1;"
    before = ed.toPlainText()
    combo = QComboBox()                                     # any dropdown in the same window
    combo.addItems(["Debug", "Release"])
    widget.statusBar().addPermanentWidget(combo)
    combo.show()
    app.processEvents()
    combo.setFocus()
    app.processEvents()
    assert QApplication.focusWidget() is combo, QApplication.focusWidget()
    QTest.keyClick(combo, Qt.Key_Down, Qt.AltModifier)    # opens the dropdown, never moves a line
    app.processEvents()
    assert combo.view().isVisible()
    combo.hidePopup()
    assert ed.toPlainText() == before


def test_wrap_and_whitespace_persist_and_reach_new_editors(window):
    widget, path, saved = window
    ed = widget.editors.open_file(str(path))
    assert widget.a_word_wrap.isChecked()
    assert ed.lineWrapMode() == QPlainTextEdit.WidgetWidth   # from the saved setting
    widget.a_whitespace.trigger()
    assert widget.settings.editor_show_whitespace and saved[-1] is True
    assert ed.document().defaultTextOption().flags() & QTextOption.ShowTabsAndSpaces
    other = path.with_name("other.c")
    other.write_text("x;", encoding="utf-8")
    second = widget.editors.open_file(str(other))
    assert second.document().defaultTextOption().flags() & QTextOption.ShowTabsAndSpaces
    widget.a_word_wrap.trigger()
    assert not widget.settings.editor_word_wrap
    assert second.lineWrapMode() == QPlainTextEdit.NoWrap


def test_new_files_open_at_the_current_zoom(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    first, second = tmp_path / "a.c", tmp_path / "b.c"
    first.write_text("a;", encoding="utf-8")
    second.write_text("b;", encoding="utf-8")
    tabs = EditorTabs()
    tabs.apply_settings("Monospace", 12, 4, 100)
    tabs.open_file(str(first))
    tabs.set_zoom(150)
    ed = tabs.open_file(str(second))
    assert ed.font().pointSize() == tabs.effective_font_size() == 18
    tabs.deleteLater()
    app.processEvents()


def test_toggle_comment_keeps_indentation_skips_blank_lines_and_round_trips(editor):
    editor.setPlainText("void f(void)\n{\n    int a = 1;\n\n    a++;\n}")
    put(editor, 2, 0, 4, 2)
    editor.toggle_comment()
    assert lines(editor)[2:5] == ["    // int a = 1;", "", "    // a++;"]
    editor.toggle_comment()
    assert lines(editor)[2:5] == ["    int a = 1;", "", "    a++;"]
    editor.toggle_comment()
    editor.undo()                                           # one toggle is one undo step
    assert lines(editor)[2:5] == ["    int a = 1;", "", "    a++;"]


def test_toggle_comment_uses_the_assembler_marker_in_assembly_files(app):
    from forgem.ui.editor import CodeEditor
    ed = CodeEditor("startup.s")
    ed.setPlainText("    ldr r0, =_estack\n    mov sp, r0")
    put(ed, 0, 0, 1, 1)
    ed.toggle_comment()
    assert lines(ed) == ["    @ ldr r0, =_estack", "    @ mov sp, r0"]
    ed.deleteLater()
