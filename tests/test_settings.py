"""Preferences Center: every setting is real, and Apply / OK / Cancel / Reset do what they say.

These drive the production :class:`PreferencesDialog`, :class:`KeymapEditor` and
:class:`CodeEditor`; nothing is a stand-in except the confirmation boxes."""

from __future__ import annotations

import json
import os
import re

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from forgem import docs_site  # noqa: E402
from forgem.core.settings import Settings  # noqa: E402
from forgem.ui import message, themes  # noqa: E402
from forgem.ui.preferences import CATEGORIES, PREF_KEYS, PreferencesDialog, PrefRow  # noqa: E402

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    yield application
    application.processEvents()


@pytest.fixture
def dialog(app):
    dlg = PreferencesDialog(Settings())
    yield dlg
    dlg.close()
    dlg.deleteLater()
    app.processEvents()


@pytest.fixture
def window(app, monkeypatch):
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    widget = MainWindow(settings)
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()


def _button(dlg, which):
    return dlg.buttons.button(which)


def _ink_span(image, x0, x1, y0, y1, background):
    """Horizontal extent of pixels that differ clearly from ``background``."""
    xs = [x for x in range(x0, x1) for y in range(y0, y1)
          if sum(abs(a - b) for a, b in zip(image.pixelColor(x, y).getRgb()[:3], background)) > 60]
    return (max(xs) - min(xs) + 1) if xs else 0


def test_sidebar_shows_every_category_title_and_the_whole_search_hint(app):
    """The sidebar was a fixed 240 px; measured too tightly it elided "Keyboard Shortcuts" and the
    search placeholder.  Each row and the search hint must draw exactly as wide as they do in a
    sidebar with plenty of room, so nothing is cut."""
    def spans(extra):
        dlg = PreferencesDialog(Settings())
        sidebar = dlg.list.parentWidget()
        if extra:
            sidebar.setFixedWidth(sidebar.width() + extra)
        dlg.show()
        dlg.list.setFocus()                                 # placeholder is drawn without a caret
        app.processEvents()
        image = dlg.list.viewport().grab().toImage()
        rows = []
        for i in range(1, dlg.list.count()):                # row 0 is selected and tinted
            rect = dlg.list.visualItemRect(dlg.list.item(i))
            background = image.pixelColor(rect.right() - 1, rect.center().y()).getRgb()[:3]
            rows.append(_ink_span(image, rect.left(), rect.right(), rect.top() + 2, rect.bottom() - 1, background))
        search = dlg.search.grab().toImage()
        background = search.pixelColor(search.width() - 6, search.height() // 2).getRgb()[:3]
        hint = _ink_span(search, 4, search.width() - 4, 4, search.height() - 4, background)
        dlg.close()
        dlg.deleteLater()
        app.processEvents()
        return rows, hint

    rows, hint = spans(0)
    roomy_rows, roomy_hint = spans(200)
    assert rows == roomy_rows
    assert hint == roomy_hint


# ---------------------------------------------------------------- every setting is real
def test_every_preference_is_read_by_the_application():
    """No decorative settings: each key is used outside the settings and Preferences modules."""
    sources = []
    for root, _dirs, files in os.walk(os.path.join(APP, "forgem")):
        for name in files:
            if name.endswith(".py") and name not in ("preferences.py", "settings.py"):
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    sources.append(fh.read())
    text = "\n".join(sources)
    unused = [key for key in PREF_KEYS if not re.search(rf"\.{key}\b", text)]
    assert unused == []
    assert set(PREF_KEYS) <= set(vars(Settings.defaults()))


def test_every_row_explains_itself_and_every_page_has_help():
    for cat in CATEGORIES:
        assert cat.help in docs_site.ROUTES, cat.id
        assert cat.subtitle and cat.icon
        for pref in cat.prefs:
            assert len(pref.description) > 15, pref.key
            assert pref.section, pref.key
    page = os.path.join(APP, "docs", "user-guide", "preferences.md")
    assert os.path.isfile(page)


def test_rows_show_the_current_value_and_mark_changes(dialog):
    for key, row in dialog.rows.items():
        assert isinstance(row, PrefRow)
        assert row.value() == getattr(dialog.working, key), key
        assert not row.property("modified"), key
    row = dialog.rows["tab_width"]
    row.set_value(8, emit=True)
    assert row.property("modified")
    assert row.reset.isVisibleTo(row)
    row.reset.click()
    assert row.value() == Settings.defaults().tab_width
    assert not row.property("modified")


# ---------------------------------------------------------------- apply / ok / cancel
def test_apply_is_enabled_only_by_a_real_change_and_emits_the_result(dialog):
    apply = _button(dialog, QDialogButtonBox.Apply)
    assert not apply.isEnabled()
    got = []
    dialog.applied.connect(got.append)
    dialog.rows["tab_width"].set_value(8, emit=True)
    assert dialog.dirty() and apply.isEnabled()
    dialog.rows["tab_width"].set_value(dialog.baseline.tab_width, emit=True)
    assert not dialog.dirty() and not apply.isEnabled()
    dialog.rows["editor_line_endings"].set_value("crlf", emit=True)
    assert dialog.apply()
    assert got and got[-1].editor_line_endings == "crlf"
    assert not dialog.dirty() and not apply.isEnabled()


def test_cancel_changes_nothing(app):
    settings = Settings()
    before = settings.copy()
    dlg = PreferencesDialog(settings)
    got = []
    dlg.applied.connect(got.append)
    dlg.rows["tab_width"].set_value(2, emit=True)
    dlg.rows["editor_word_wrap"].set_value(True, emit=True)
    dlg.reject()
    assert got == []
    assert vars(settings) == vars(before)


def test_ok_applies_pending_changes(app):
    dlg = PreferencesDialog(Settings())
    got = []
    dlg.applied.connect(got.append)
    dlg.rows["parallel_jobs"].set_value(4, emit=True)
    dlg.accept()
    assert got and got[0].parallel_jobs == 4
    assert dlg.result() == dlg.DialogCode.Accepted


def test_invalid_values_block_ok_and_apply_and_say_why(dialog):
    ok, apply = _button(dialog, QDialogButtonBox.Ok), _button(dialog, QDialogButtonBox.Apply)
    dialog.rows["gdb_path"].set_value("/no/such/gdb", emit=True)
    assert dialog.invalid() == ["GDB: This file does not exist."]
    assert not ok.isEnabled() and not apply.isEnabled()
    assert dialog.rows["gdb_path"].note.isVisibleTo(dialog.rows["gdb_path"])
    dialog.rows["pack_index_url"].set_value("ftp://example", emit=True)
    assert len(dialog.invalid()) == 2
    dialog.rows["gdb_path"].set_value("", emit=True)
    dialog.rows["pack_index_url"].set_value(Settings.defaults().pack_index_url, emit=True)
    assert dialog.invalid() == [] and ok.isEnabled()
    dialog.rows["toolchain_prefix"].set_value("   ", emit=True)
    assert dialog.invalid() == ["Tool prefix: This cannot be empty."]


def test_interface_size_shows_a_restart_banner_only_when_it_differs(dialog):
    assert not dialog.banner.isVisibleTo(dialog)
    dialog.rows["ui_scale"].set_value(150, emit=True)
    assert dialog.banner.isVisibleTo(dialog)
    assert "150%" in dialog.banner_text.text() and "next time" in dialog.banner_text.text()
    dialog.rows["ui_scale"].set_value(dialog.running_scale, emit=True)
    assert not dialog.banner.isVisibleTo(dialog)


# ---------------------------------------------------------------- resets
def test_reset_category_touches_only_that_page(dialog):
    dialog.rows["tab_width"].set_value(8, emit=True)
    dialog.rows["parallel_jobs"].set_value(3, emit=True)
    dialog.show_category("editor")
    dialog.reset_category.click()
    assert dialog.working.tab_width == Settings.defaults().tab_width
    assert dialog.working.parallel_jobs == 3


def test_restore_defaults_asks_first_and_keeps_recent_projects(app, monkeypatch, tmp_path):
    settings = Settings()
    settings.recent_projects = [str(tmp_path / "a.forgem")]
    settings.tab_width = 8
    settings.theme = "light"
    dlg = PreferencesDialog(settings)
    monkeypatch.setattr(message, "confirm", lambda *a, **k: False)
    assert dlg.restore_defaults() is False
    assert dlg.working.tab_width == 8
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    assert dlg.restore_defaults() is True
    result = dlg.result_settings()
    assert result.tab_width == Settings.defaults().tab_width
    assert result.theme == Settings.defaults().theme
    assert result.recent_projects == settings.recent_projects


# ---------------------------------------------------------------- search and navigation
def test_search_finds_settings_by_keyword_and_disables_empty_categories(dialog):
    dialog.search.setText("crlf")
    assert dialog.current_category().id == "editor"
    assert dialog.match_count.text() == "1 match"
    assert dialog.rows["editor_line_endings"].isVisibleTo(dialog)
    assert not dialog.rows["tab_width"].isVisibleTo(dialog)
    general = dialog.list.item(0)
    assert not general.flags() & Qt.ItemIsEnabled
    dialog.search.setText("zzqx nothing")
    assert dialog.match_count.text() == "Nothing matches"
    dialog.search.clear()
    assert all(dialog.list.item(i).flags() & Qt.ItemIsEnabled for i in range(dialog.list.count()))
    assert dialog.rows["tab_width"].isVisibleTo(dialog)


def test_show_category_opens_the_named_page(dialog):
    for cat in CATEGORIES:
        dialog.show_category(cat.id)
        assert dialog.current_category().id == cat.id
        assert dialog.stack.currentWidget() is dialog.pages[cat.id]
    with pytest.raises(KeyError):
        dialog.show_category("nope")


def test_category_rows_keep_their_height_when_opened_on_a_page(app):
    """Help › Keyboard Shortcuts opens Preferences on a page before it is shown.  The rows were
    then laid out unpolished and kept 18 px instead of their padded height."""
    def row_heights(page):
        dlg = PreferencesDialog(Settings())
        if page:
            dlg.show_category(page)
        dlg.show()
        app.processEvents()
        heights = [dlg.list.visualItemRect(dlg.list.item(i)).height() for i in range(dlg.list.count())]
        text = dlg.list.fontMetrics().height()
        dlg.close()
        dlg.deleteLater()
        return heights, text

    plain, text = row_heights(None)
    for page in ("appearance", "keymap"):
        heights, _ = row_heights(page)
        assert heights == plain
    assert min(plain) >= text + 8


def test_font_picker_lists_installed_fonts_and_filters_monospaced(dialog):
    from PySide6.QtGui import QFontDatabase
    row = dialog.rows["editor_font_family"]
    installed = set(QFontDatabase.families())
    families = [row.font_combo.itemText(i) for i in range(row.font_combo.count())]
    assert families and set(families) <= installed | {row.value()}
    row.mono_only.setChecked(False)
    assert row.font_combo.count() >= len(families)
    assert row.font_combo.completer().filterMode() == Qt.MatchContains


# ---------------------------------------------------------------- keymap
def test_keymap_never_lists_two_commands_with_one_name(window):
    """The keymap groups commands by category; two rows with the same name in one group
    (the editor's and the panel's "Breakpoint Properties…") cannot be told apart."""
    seen = {}
    for command in window.action_registry.commands.values():
        key = (command.category, command.action.text().replace("&", ""))
        assert key not in seen, f"{key} is used by {seen[key]} and {command.identifier}"
        seen[key] = command.identifier


def test_keymap_search_matches_shortcuts_and_main_search_reaches_it(window):
    dlg = PreferencesDialog(window.settings, window, registry=window.action_registry)
    keymap = dlg.keymap
    keymap.search.setText("ctrl+shift+f")
    assert keymap.current_id() == "edit.find_in_files"
    assert "of 126 commands" in keymap.matches.text()
    keymap.search.clear()
    dlg.search.setText("ctrl+g")
    keymap_item = next(dlg.list.item(i) for i in range(dlg.list.count())
                       if dlg.list.item(i).data(Qt.UserRole) == "keymap")
    assert keymap_item.flags() & Qt.ItemIsEnabled
    dlg.deleteLater()


def test_assigning_a_taken_key_moves_it_after_confirmation(window, monkeypatch):
    registry = window.action_registry
    dlg = PreferencesDialog(window.settings, window, registry=registry)
    keymap = dlg.keymap
    keymap.search.setText("Go to Line")
    assert keymap.current_id() == "edit.goto"
    keymap.sequence.setKeySequence(QKeySequence("F9"))
    assert "Toggle Breakpoint" in keymap.note.text()
    monkeypatch.setattr(message, "confirm", lambda *a, **k: False)
    assert keymap.assign() is False
    assert keymap.overrides() == {}
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    assert keymap.assign() is True
    assert keymap.overrides() == {"edit.goto": "F9", "debug.toggle_bp": ""}
    assert registry.commands["edit.goto"].action.shortcut().toString() == "Ctrl+G"    # staged only
    assert dlg.dirty()
    applied = []
    dlg.applied.connect(window.apply_preferences)
    dlg.applied.connect(applied.append)
    assert dlg.apply()
    assert registry.commands["edit.goto"].action.shortcut().toString() == "F9"
    assert registry.commands["debug.toggle_bp"].action.shortcuts() == []
    assert window.settings.shortcuts == {"edit.goto": "F9", "debug.toggle_bp": ""}
    keymap.reset_all()
    assert dlg.apply()
    assert registry.commands["debug.toggle_bp"].action.shortcut().toString() == "F9"
    assert window.settings.shortcuts == {}
    dlg.deleteLater()


def test_apply_keymap_refuses_a_conflict_and_changes_nothing(window):
    registry = window.action_registry
    with pytest.raises(ValueError):
        registry.apply_keymap({"edit.goto": "F9"})
    assert registry.commands["edit.goto"].action.shortcut().toString() == "Ctrl+G"
    assert registry.validate_keymap({}) == []


def test_keymap_export_import_round_trip(window, tmp_path):
    dlg = PreferencesDialog(window.settings, window, registry=window.action_registry)
    keymap = dlg.keymap
    keymap.set_overrides({"edit.goto": "Ctrl+Alt+G"})
    doc = keymap.keymap_document()
    path = tmp_path / "keys.json"
    path.write_text(json.dumps(doc))
    keymap.reset_all()
    assert keymap.overrides() == {}
    notes = keymap.load_document(json.loads(path.read_text()) | {})
    assert notes == [] and keymap.overrides() == {"edit.goto": "Ctrl+Alt+G"}
    notes = keymap.load_document({"forgem-keymap": 1, "shortcuts": {"no.such": "F2", "edit.goto": "Ctrl+Alt+G"}})
    assert notes == ["Unknown command skipped: no.such"]
    with pytest.raises(ValueError):
        keymap.load_document({"something": 1})
    with pytest.raises(ValueError):
        keymap.load_document({"forgem-keymap": 1, "shortcuts": {"edit.goto": "F9"}})
    assert keymap.overrides() == {"edit.goto": "Ctrl+Alt+G"}        # a refused file stages nothing
    dlg.deleteLater()


# ---------------------------------------------------------------- the main window uses them
def test_editor_options_are_applied_at_startup(app, monkeypatch):
    from forgem.ui.editor import EditorOptions
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    settings.editor_insert_spaces = False
    settings.editor_cursor_width = 3
    monkeypatch.setattr(settings, "save", lambda: None)
    win = MainWindow(settings)
    assert win.editors.options == EditorOptions.from_settings(settings)
    win.close()
    win.deleteLater()


def test_apply_preferences_keeps_layout_and_recent_projects(window, tmp_path):
    window.settings.recent_projects = [str(tmp_path / "keep.forgem")]
    new = window.settings.copy()
    new.recent_projects = []
    new.tab_width = 2
    new.editor_word_wrap = True
    window.apply_preferences(new)
    assert window.settings.recent_projects == [str(tmp_path / "keep.forgem")]
    assert window.settings.tab_width == 2
    assert window.a_word_wrap.isChecked()
    assert window.editors.options.insert_spaces == new.editor_insert_spaces


def test_startup_reopens_the_last_project_only_when_asked(tmp_path):
    from forgem.ui.app import startup_project
    project = tmp_path / "p.forgem"
    project.write_text("{}")
    settings = Settings()
    settings.recent_projects = [str(project)]
    assert startup_project(settings, None) == str(project)
    settings.reopen_last_project = False
    assert startup_project(settings, None) == ""
    settings.reopen_last_project = True
    settings.recent_projects = [str(tmp_path / "gone.forgem")]
    assert startup_project(settings, None) == ""
    assert startup_project(settings, "other.forgem") == os.path.abspath("other.forgem")


# ---------------------------------------------------------------- editor behaviour
@pytest.fixture
def code(app):
    from forgem.ui.editor import CodeEditor
    ed = CodeEditor("x.c")
    ed.resize(500, 300)
    ed.show()
    yield ed
    ed.document().setModified(False)
    ed.close()
    ed.deleteLater()


def test_tab_inserts_spaces_or_a_tab_as_configured(code):
    from forgem.ui.editor import EditorOptions
    QTest.keyClick(code, Qt.Key_Tab)
    assert code.toPlainText() == "    "
    code.setPlainText("")
    code.apply_options(EditorOptions(insert_spaces=False))
    QTest.keyClick(code, Qt.Key_Tab)
    assert code.toPlainText() == "\t"


def test_auto_indent_can_be_turned_off(code):
    from forgem.ui.editor import EditorOptions
    code.setPlainText("int f(void) {")
    code.moveCursor(code.textCursor().MoveOperation.End)
    QTest.keyClick(code, Qt.Key_Return)
    assert code.toPlainText() == "int f(void) {\n    "
    code.setPlainText("int f(void) {")
    code.moveCursor(code.textCursor().MoveOperation.End)
    code.apply_options(EditorOptions(auto_indent=False))
    QTest.keyClick(code, Qt.Key_Return)
    assert code.toPlainText() == "int f(void) {\n"


def test_cursor_width_and_completion_delay_reach_the_editor(code):
    from forgem.ui.editor import EditorOptions
    code.apply_options(EditorOptions(cursor_width=4, completion_delay=500))
    assert code.cursorWidth() == 4
    assert code._complete_timer.interval() == 500


def test_line_endings_are_preserved_or_converted_on_save(code, tmp_path):
    from forgem.ui.editor import EditorOptions
    path = tmp_path / "w.c"
    path.write_bytes(b"a\r\nb\r\n")
    code.load(str(path))
    code.save()
    assert path.read_bytes() == b"a\r\nb\r\n"
    code.apply_options(EditorOptions(line_endings="lf"))
    code.save()
    assert path.read_bytes() == b"a\nb\n"
    code.apply_options(EditorOptions(line_endings="crlf"))
    code.save()
    assert path.read_bytes() == b"a\r\nb\r\n"


def test_trim_and_final_newline_are_one_undo_step(code, tmp_path):
    from forgem.ui.editor import EditorOptions
    path = tmp_path / "t.c"
    path.write_text("x = 1;   \ny;\t")
    code.load(str(path))
    code.save()
    assert path.read_text() == "x = 1;   \ny;\t"            # off by default: the file is untouched
    code.apply_options(EditorOptions(trim_trailing_whitespace=True, final_newline=True))
    code.save()
    assert path.read_text() == "x = 1;\ny;\n"
    assert code.toPlainText() == "x = 1;\ny;\n"
    code.undo()
    assert code.toPlainText() == "x = 1;   \ny;\t"
