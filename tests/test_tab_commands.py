"""Editor tab commands: close variants with unsaved protection, reopen, cycling, paths, reveal."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.ui import message, themes  # noqa: E402

NAMES = ["a.c", "b.h", "c.c", "d.s"]


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    return a


@pytest.fixture
def tabs(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    t = EditorTabs()
    t.resize(900, 500)
    t.show()
    for name in NAMES:
        path = tmp_path / "src" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"/* {name} */\n")
        t.open_file(str(path))
    app.processEvents()
    yield t
    for ed in t.editors():
        ed.document().setModified(False)
    t.close()
    t.deleteLater()


def names(t) -> list[str]:
    return [os.path.basename(ed.path) for ed in t.editors()]


def dirty(t, name: str):
    ed = next(e for e in t.editors() if os.path.basename(e.path) == name)
    ed.insertPlainText("// edit\n")
    assert ed.is_modified
    return ed


@pytest.fixture
def asked(monkeypatch):
    calls: list[str] = []
    answers: list[str] = []

    def ask(_parent, filename, _path=""):
        calls.append(filename)
        return answers.pop(0) if answers else "cancel"

    monkeypatch.setattr(message, "ask_save", ask)
    return calls, answers


def test_close_others_left_right(tabs, asked):
    assert tabs.close_right(2) and names(tabs) == ["a.c", "b.h", "c.c"]
    assert tabs.close_left(1) and names(tabs) == ["b.h", "c.c"]
    assert tabs.close_others(1) and names(tabs) == ["c.c"]
    assert asked[0] == []                       # nothing unsaved, nothing asked


def test_close_saved_keeps_unsaved_without_asking(tabs, asked):
    dirty(tabs, "b.h")
    assert tabs.close_saved()
    assert names(tabs) == ["b.h"] and asked[0] == []


@pytest.mark.parametrize("command,arg", [("close_others", 0), ("close_all", None), ("close_right", 0),
                                         ("close_left", 3)])
def test_cancel_protects_every_bulk_close(tabs, asked, command, arg):
    ed = dirty(tabs, "c.c")
    fn = getattr(tabs, command)
    assert not (fn() if arg is None else fn(arg))
    assert names(tabs) == NAMES                 # Cancel closes nothing at all
    assert asked[0] == ["c.c"] and ed.is_modified


def test_save_answer_writes_before_closing(tabs, asked):
    ed = dirty(tabs, "d.s")
    path, text = ed.path, ed.toPlainText()
    asked[1].append("save")
    assert tabs.close_all() and tabs.tabs.count() == 0
    assert open(path, encoding="utf-8").read() == text


def test_reopen_closed_tab_restores_most_recent_first(tabs, asked):
    tabs.close_tab(1)
    tabs.close_tab(0)
    assert names(tabs) == ["c.c", "d.s"]
    assert tabs.tab_commands["reopen"].isEnabled()
    assert tabs.reopen_closed_tab() and os.path.basename(tabs.current_editor().path) == "a.c"
    assert tabs.reopen_closed_tab() and os.path.basename(tabs.current_editor().path) == "b.h"
    assert not tabs.reopen_closed_tab() and not tabs.tab_commands["reopen"].isEnabled()


def test_reopen_skips_deleted_files(tabs, asked):
    path = tabs.editors()[0].path
    tabs.close_tab(0)
    os.remove(path)
    assert not tabs.reopen_closed_tab()


def test_next_previous_tab_wraps(tabs):
    tabs.tabs.setCurrentIndex(3)
    assert tabs.tab_commands["next"].shortcut().toString() == "Ctrl+Tab"
    assert tabs.tab_commands["previous"].shortcut().toString() == "Ctrl+Shift+Tab"
    tabs.tab_commands["next"].trigger()
    assert tabs.tabs.currentIndex() == 0
    tabs.tab_commands["previous"].trigger()
    assert tabs.tabs.currentIndex() == 3


def test_copy_paths_and_reveal(tabs, tmp_path, app):
    class Proj:
        def relpath(self, p):
            return os.path.relpath(p, str(tmp_path)).replace(os.sep, "/")

    tabs.project_provider = Proj
    tabs.tabs.setCurrentIndex(2)
    assert tabs.copy_path() and QApplication.clipboard().text() == str(tmp_path / "src" / "c.c")
    assert tabs.copy_relative_path() and QApplication.clipboard().text() == "src/c.c"
    tabs.project_provider = None
    assert tabs.copy_relative_path() and QApplication.clipboard().text() == "c.c"
    seen: list[str] = []
    tabs.revealRequested.connect(seen.append)
    assert tabs.reveal_current() and seen == [str(tmp_path / "src" / "c.c")]


def test_command_enablement_follows_position(tabs):
    tabs.tabs.setCurrentIndex(0)
    assert not tabs.tab_commands["close_left"].isEnabled()
    assert tabs.tab_commands["close_right"].isEnabled()
    tabs.tabs.setCurrentIndex(3)
    assert tabs.tab_commands["close_left"].isEnabled()
    assert not tabs.tab_commands["close_right"].isEnabled()


def test_tabs_are_never_narrower_than_their_hint(tabs, app):
    long = os.path.join(os.path.dirname(tabs.editors()[0].path), "a_rather_long_startup_stm32f103xb.c")
    with open(long, "w") as fh:
        fh.write("\n")
    tabs.open_file(long)
    tabs.resize(360, 400)                       # far too narrow for five tabs: overflow must scroll
    app.processEvents()
    bar = tabs.tabs.tabBar()
    for i in range(bar.count()):
        assert bar.tabRect(i).width() >= bar.tabSizeHint(i).width(), bar.tabText(i)
