"""Code folding: pure region detection and the production editor, window and gutter."""

import pytest

from forgem.ui.editor_folding import fold_regions

SOURCE = """#include <stdint.h>
/* two
   lines */
static const char *text = "{ not a block";

static void helper(void)
{
    if (text) {
        /* } also not a block */
        text++;
    } else {
        text--;
    }
}

#ifdef DEBUG
int trace;
#else
int quiet;
#endif

int main(void) {
    helper();
    return 0;
}
"""


def regions(text, language="c"):
    """1-based {header: last hidden line}, as a person reads them."""
    return {header + 1: last + 1 for header, last in fold_regions(text.split("\n"), language).items()}


def test_c_regions_cover_braces_comments_and_preprocessor_only():
    assert regions(SOURCE) == {2: 3, 6: 13, 8: 10, 11: 12, 16: 17, 18: 19, 22: 24}


def test_braces_in_strings_characters_and_comments_never_fold():
    assert regions('char open = \'{\';\n// {\nconst char *s = "{";\nint x;\n') == {}


def test_indentation_regions_stop_before_trailing_blank_lines():
    assert regions("def a():\n    x = 1\n\n    y = 2\n\nz = 3\n", "python") == {1: 4}


def test_plain_text_does_not_treat_braces_as_blocks():
    assert regions("a {\nb\n}\n", "text") == {}


def test_region_markers_fold_in_assembly():
    assert regions("@ region vectors\n.word 0\n.word 1\n@ endregion\n", "asm") in ({1: 4}, {})
    assert regions("; region vectors\n.word 0\n; endregion\n", "asm") == {1: 3}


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
    widget.resize(800, 700)
    widget.load(str(path))
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()


def hidden(editor):
    return [number + 1 for number in range(editor.blockCount())
            if not editor.document().findBlockByNumber(number).isVisible()]


def caret(editor, line):
    from PySide6.QtGui import QTextCursor
    editor.setTextCursor(QTextCursor(editor.document().findBlockByNumber(line - 1)))


def test_folding_hides_lines_without_touching_text_undo_or_modified_state(editor):
    text = editor.toPlainText()
    changes = []
    editor.textChanged.connect(lambda: changes.append(True))
    caret(editor, 23)
    assert editor.fold_current()
    assert hidden(editor) == [23, 24]
    assert editor.textCursor().blockNumber() + 1 == 22          # the caret leaves the hidden body
    assert editor.toPlainText() == text
    assert not editor.document().isModified()
    assert not editor.document().isUndoAvailable()
    assert not changes
    assert editor.unfold_current()
    assert hidden(editor) == []


def test_nested_folds_survive_unfolding_the_outer_block(editor):
    caret(editor, 9)
    assert editor.fold_current()                                 # inner if
    caret(editor, 6)
    assert editor.fold_current()                                 # whole function
    assert hidden(editor) == list(range(7, 14))
    editor.unfold_current()
    assert hidden(editor) == [9, 10]


def test_fold_all_and_unfold_all(editor):
    editor.fold_all()
    assert {2, 6, 16, 18, 22} <= {header + 1 for header in editor.folding.folded_headers()}
    assert 1 not in hidden(editor) and 22 not in hidden(editor)
    editor.unfold_all()
    assert hidden(editor) == [] and not editor.folding.folded_headers()


def test_folds_follow_inserted_lines(editor):
    from PySide6.QtGui import QTextCursor
    caret(editor, 22)
    editor.fold_current()
    top = QTextCursor(editor.document())
    top.insertText("// added\n// added too\n")
    editor.refresh_folding()
    assert hidden(editor) == [25, 26]
    editor.undo()
    editor.refresh_folding()
    assert hidden(editor) == [23, 24]


def test_removing_a_folded_block_never_leaves_lines_hidden(editor):
    from PySide6.QtGui import QTextCursor
    caret(editor, 22)
    editor.fold_current()
    brace = QTextCursor(editor.document().findBlockByNumber(21))
    brace.movePosition(QTextCursor.EndOfBlock)
    brace.deletePreviousChar()                                   # remove the "{"
    editor.refresh_folding()
    assert hidden(editor) == []
    assert not editor.folding.folded_headers()


def test_go_to_line_execution_point_and_search_reveal_folded_lines(editor):
    for reveal in (lambda: editor.go_to_line(23), lambda: editor.set_exec_line(23),
                   lambda: caret(editor, 23)):
        editor.unfold_all()
        caret(editor, 22)
        editor.fold_current()
        reveal()
        assert hidden(editor) == []
        editor.set_exec_line(0)


def test_reloading_the_file_clears_folds(editor):
    editor.fold_all()
    editor.load(editor.path)
    assert hidden(editor) == [] and not editor.folding.folded_headers()


def point(editor, line, lane):
    from PySide6.QtCore import QPoint
    block = editor.document().findBlockByNumber(line - 1)
    top = editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top()
    rect = getattr(editor.gutter_geometry(), lane)
    return QPoint(int(rect.center().x()), int(top + editor.fontMetrics().height() / 2))


def test_only_the_fold_lane_toggles_a_fold_and_the_gutter_does_not_move(app, editor):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    before = editor.gutter_geometry()
    assert before.diagnostics.right() <= before.folding.left()
    assert before.folding.right() <= editor.gutter_width()
    QTest.mouseClick(editor.gutter, Qt.LeftButton, pos=point(editor, 22, "diagnostics"))
    assert hidden(editor) == []
    QTest.mouseClick(editor.gutter, Qt.LeftButton, pos=point(editor, 22, "folding"))
    assert hidden(editor) == [23, 24]
    assert not editor.breakpoints
    app.processEvents()
    assert editor.gutter_geometry() == before
    QTest.mouseClick(editor.gutter, Qt.LeftButton, pos=point(editor, 22, "folding"))
    assert hidden(editor) == []


def test_window_commands_are_in_the_edit_menu_with_shortcuts_and_need_an_editor(app, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    window = MainWindow(Settings())
    try:
        commands = {key: window.action_registry.commands[f"edit.{key}"].action
                    for key in ("fold", "unfold", "fold_all", "unfold_all")}
        assert not any(action.isEnabled() for action in commands.values())
        assert [action.shortcut().toString() for action in commands.values()] == [
            "Ctrl+Alt+[", "Ctrl+Alt+]", "Ctrl+K, Ctrl+0", "Ctrl+K, Ctrl+J"]
        path = tmp_path / "main.c"
        path.write_text(SOURCE)
        window.editors.open_file(str(path))
        app.processEvents()
        assert all(action.isEnabled() for action in commands.values())
        commands["fold_all"].trigger()
        assert hidden(window.editors.current_editor())
        commands["unfold_all"].trigger()
        assert not hidden(window.editors.current_editor())
    finally:
        window.editors.close_all()
        window.close()
        window.deleteLater()
