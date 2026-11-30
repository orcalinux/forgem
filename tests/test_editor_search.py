"""Integrated editor Find and Replace: options, counts, scope, replacement and undo safety."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.ui import themes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


def spin(app, count=4):
    for _ in range(count):
        app.processEvents()


@pytest.fixture
def tabs(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    widget = EditorTabs()
    widget.resize(1000, 520)
    widget.apply_settings("Monospace", 11, 4, 100)
    widget.show()
    widget._tmp = tmp_path
    spin(app)
    yield widget
    for ed in widget.editors():
        ed.document().setModified(False)
    widget.hide()
    widget.deleteLater()
    spin(app)


def open_text(tabs, text, name="search.c"):
    path = tabs._tmp / name
    path.write_text(text, encoding="utf-8")
    ed = tabs.open_file(str(path))
    spin(QApplication.instance())
    return ed


def find(tabs, query, replace=False, case=False, word=False, regex=False, multiline=False):
    bar = tabs.find_bar
    if not bar.isVisible():
        bar.open(replace)
    bar.case_box.setChecked(case)
    bar.word_box.setChecked(word)
    bar.regex_box.setChecked(regex)
    bar.multiline_box.setChecked(multiline)
    bar.find_edit.setText(query)
    bar._recompute(anchor=0)
    return bar


def test_basic_find_counts_and_highlights_without_dirtying(tabs):
    ed = open_text(tabs, "led = 1;\nLED = 2;\nled_on();\n")
    bar = find(tabs, "led")
    assert len(bar._matches) == 3
    assert bar.status.text() == "1 / 3"
    assert len(ed.search_ranges) == 3 and ed.search_current == 0
    assert ed.textCursor().selectedText() == "led"
    assert not ed.is_modified and not ed.document().isUndoAvailable()


def test_case_and_whole_word_options(tabs):
    open_text(tabs, "led = 1;\nLED = 2;\nled_on();\n")
    assert len(find(tabs, "led", case=True)._matches) == 2
    assert len(find(tabs, "led", word=True)._matches) == 2
    assert len(find(tabs, "led", case=True, word=True)._matches) == 1


def test_regex_and_invalid_regex_are_reported(tabs):
    open_text(tabs, "GPIOA->ODR = 0x20;\nGPIOB->ODR = 0x40;\n")
    bar = find(tabs, r"GPIO[A-Z]", regex=True)
    assert len(bar._matches) == 2
    bar = find(tabs, r"GPIO[", regex=True)
    assert bar._matches == [] and bar.status.text() == "Invalid regex"
    assert bar.find_edit.property("error") is True and bar.find_edit.toolTip()
    bar = find(tabs, "GPIO[", regex=False)                    # literal text is never a regex
    assert bar._matches == [] and bar.status.text() == "No results"
    assert bar.find_edit.property("error") is False


def test_empty_query_and_no_match(tabs):
    ed = open_text(tabs, "int a;\n")
    bar = find(tabs, "")
    assert bar._matches == [] and bar.status.text() == ""
    bar = find(tabs, "zzz")
    assert bar.status.text() == "No results" and ed.search_ranges == []


def test_forward_backward_navigation_wraps(tabs):
    ed = open_text(tabs, "x x x\n")
    bar = find(tabs, "x")
    starts = [s for s, _ in bar._matches]
    assert starts == [0, 2, 4]
    assert bar.find_next() and ed.textCursor().selectionStart() == 2
    assert bar.find_next() and ed.textCursor().selectionStart() == 4
    assert bar.find_next() and ed.textCursor().selectionStart() == 0      # wraps
    assert bar.find_prev() and ed.textCursor().selectionStart() == 4      # wraps backwards
    assert bar.status.text() == "3 / 3"


def test_unicode_and_astral_characters_keep_match_positions(tabs):
    ed = open_text(tabs, "// 🚀 émission\nconst char *s = \"émission\";\n")
    bar = find(tabs, "émission")
    assert len(bar._matches) == 2
    for start, end in bar._matches:
        cur = QTextCursor(ed.document())
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        assert cur.selectedText() == "émission"


def test_selection_scope_uses_the_original_selection_even_after_astral_text(tabs):
    ed = open_text(tabs, "🚀 tick tick\nint tick;\ntick();\n")
    cur = ed.textCursor()
    second = ed.toPlainText().index("int tick")          # code points; 🚀 is 2 UTF-16 units
    cur.setPosition(second + 1)
    cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
    ed.setTextCursor(cur)
    bar = tabs.find_bar
    bar.open(False)
    bar.find_edit.setText("tick")
    bar.selection_box.setChecked(True)
    bar._recompute(anchor=0)
    assert len(bar._matches) == 1
    start, end = bar._matches[0]
    c = QTextCursor(ed.document())
    c.setPosition(start)
    c.setPosition(end, QTextCursor.KeepAnchor)
    assert c.selectedText() == "tick" and c.blockNumber() == 1
    bar.find_next()                                       # navigating must not shrink the scope
    bar._recompute()
    assert len(bar._matches) == 1


def test_multiline_toggle_recomputes(tabs, app):
    open_text(tabs, "begin\nmiddle\nend\n")
    bar = find(tabs, "begin.*end", regex=True)
    assert bar._matches == []
    bar.multiline_box.setChecked(True)                    # the toggle itself schedules a search
    QTest.qWait(bar._debounce.interval() + 80)
    assert len(bar._matches) == 1


def test_replace_current_and_all_are_single_undo_steps(tabs):
    ed = open_text(tabs, "led led led\n")
    bar = find(tabs, "led", replace=True)
    bar.replace_edit.setText("pin")
    assert bar.replace_one() == 1
    assert ed.toPlainText() == "pin led led\n"
    assert len(bar._matches) == 2
    assert bar.replace_all() == 2
    assert ed.toPlainText() == "pin pin pin\n" and bar.status.text() == "2 replaced"
    ed.undo()
    assert ed.toPlainText() == "pin led led\n"          # Replace All undoes as one step
    ed.undo()
    assert ed.toPlainText() == "led led led\n"
    ed.redo()
    ed.redo()
    assert ed.toPlainText() == "pin pin pin\n"


def test_capture_group_replacement(tabs):
    ed = open_text(tabs, "SET(A, 1)\nSET(B, 2)\n")
    bar = find(tabs, r"SET\((\w), (\d)\)", replace=True, regex=True)
    bar.replace_edit.setText(r"\1 = \2; ${1}")
    assert bar.replace_all() == 2
    assert ed.toPlainText() == "A = 1; A\nB = 2; B\n"


def test_zero_length_regex_replacement_terminates(tabs):
    ed = open_text(tabs, "ab\ncd\n")
    bar = find(tabs, "^", replace=True, regex=True)
    bar.replace_edit.setText("// ")
    count = bar.replace_all()
    assert count >= 2
    assert ed.toPlainText().startswith("// ab\n// cd\n")


def test_replace_in_selection_leaves_the_rest(tabs):
    ed = open_text(tabs, "a a\na a\n")
    cur = ed.textCursor()
    cur.setPosition(4)
    cur.setPosition(7, QTextCursor.KeepAnchor)
    ed.setTextCursor(cur)
    bar = tabs.find_bar
    bar.open(True)
    bar.find_edit.setText("a")
    bar.selection_box.setChecked(True)
    bar.replace_edit.setText("b")
    assert bar.replace_all() == 2
    assert ed.toPlainText() == "a a\nb b\n"


def test_switching_tabs_rebinds_and_clears_old_highlights(tabs):
    first = open_text(tabs, "alpha alpha\n", "one.c")
    bar = find(tabs, "alpha")
    assert len(first.search_ranges) == 2
    second = open_text(tabs, "alpha\n", "two.c")
    spin(QApplication.instance())
    assert first.search_ranges == []
    assert bar._editor is second and len(bar._matches) == 1


def test_escape_closes_and_clears_highlights(tabs, app):
    ed = open_text(tabs, "abc abc\n")
    bar = find(tabs, "abc")
    bar.find_edit.setFocus()
    QTest.keyClick(bar.find_edit, Qt.Key_Escape)
    spin(app)
    assert not bar.isVisible() and ed.search_ranges == []


def test_typing_is_debounced_on_large_files(tabs, app):
    ed = open_text(tabs, "".join(f"uint32_t reg_{i} = {i};\n" for i in range(30000)), "big.c")
    bar = tabs.find_bar
    bar.open(False)
    bar.find_edit.setText("reg_29999")
    assert bar._debounce.isActive()                       # no synchronous scan per keystroke
    QTest.qWait(bar._debounce.interval() + 200)
    assert len(bar._matches) == 1
    assert ed.textCursor().selectedText() == "reg_29999"


def test_open_with_selection_seeds_the_query(tabs):
    ed = open_text(tabs, "HAL_Delay(10);\nHAL_Delay(20);\n")
    cur = ed.textCursor()
    cur.setPosition(0)
    cur.setPosition(9, QTextCursor.KeepAnchor)
    ed.setTextCursor(cur)
    tabs.find_bar.open(False)
    assert tabs.find_bar.find_edit.text() == "HAL_Delay"
