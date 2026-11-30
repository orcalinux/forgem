"""New File / Add Existing Files in the Project panel, and removing missing recent projects."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog  # noqa: E402

from forgem.core.project import Project  # noqa: E402
from forgem.ui import themes  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    return a


@pytest.fixture
def project(tmp_path):
    from forgem.core.templates import create_project
    return create_project(str(tmp_path / "blinky"), "blinky", "STM32F103C8")


@pytest.fixture
def tree(app, project):
    from forgem.ui.project_tree import ProjectTree
    t = ProjectTree()
    t.set_project(project)
    t.resize(320, 500)
    t.show()
    app.processEvents()
    yield t
    t.close()
    t.deleteLater()


def _source_group(project: Project) -> str:
    return next(g.name for g in project.groups if any(f.endswith("main.c") for f in g.files))


def test_new_file_dialog_defaults_to_the_groups_folder(app, project):
    from forgem.ui.file_dialogs import NewFileDialog
    d = NewFileDialog(project, _source_group(project))
    assert d.directory.text() == "src"
    assert not d.create_button.isEnabled()                      # empty name
    d.name.setText("uart.c")
    assert d.create_button.isEnabled() and d.create_button.text() == "Create File"
    assert d.path == os.path.join(project.directory, "src", "uart.c")
    d.name.setText("main.c")                                    # already there: add, never overwrite
    assert d.create_button.text() == "Add and Open"
    for bad in ("a/b.c", "x?.c", " lead.c", "trail.", ".."):
        d.name.setText(bad)
        assert not d.create_button.isEnabled(), bad
    d.deleteLater()


def test_create_file_registers_persists_reveals_and_opens(app, tree, project):
    opened, changed = [], []
    tree.openFileRequested.connect(opened.append)
    tree.projectChanged.connect(lambda: changed.append(True))
    group = _source_group(project)
    path = os.path.join(project.directory, "src", "uart.c")
    tree.create_file(path, group)
    app.processEvents()
    assert os.path.isfile(path)
    assert "src/uart.c" in project.group(group).files
    assert opened == [path] and changed
    assert tree.tree.currentItem() is not None and tree.tree.currentItem().text(0) == "uart.c"
    project.save()
    assert "src/uart.c" in Project.load(project.path).group(group).files


def test_create_file_never_overwrites_existing_content(app, tree, project):
    path = os.path.join(project.directory, "src", "main.c")
    before = open(path, encoding="utf-8").read()
    tree.create_file(path, _source_group(project))
    assert open(path, encoding="utf-8").read() == before
    assert sum(f == "src/main.c" for g in project.groups for f in g.files) == 1


def test_create_file_makes_new_folder_and_group(app, tree, project):
    path = os.path.join(project.directory, "drivers", "spi.h")
    tree.create_file(path, "Drivers")
    assert os.path.isfile(path)
    assert project.group("Drivers").files == ["drivers/spi.h"]


def test_new_file_through_the_dialog(app, tree, project, monkeypatch):
    from forgem.ui import file_dialogs

    def fake_exec(self):
        self.name.setText("timer.c")
        return QDialog.Accepted
    monkeypatch.setattr(file_dialogs.NewFileDialog, "exec", fake_exec)
    tree.new_file()
    assert os.path.isfile(os.path.join(project.directory, "src", "timer.c"))
    assert "src/timer.c" in project.group(_source_group(project)).files


def test_add_existing_files_uses_the_selected_group(app, tree, project, monkeypatch):
    extra = os.path.join(project.directory, "src", "tool.py")
    with open(extra, "w") as fh:
        fh.write("print()\n")
    seen = {}

    def fake_open(parent, caption, directory, filt):
        seen.update(caption=caption, directory=directory, filt=filt)
        return [extra], ""
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", staticmethod(fake_open))
    group = _source_group(project)
    root = tree.tree.topLevelItem(0)
    gi = next(root.child(i) for i in range(root.childCount()) if root.child(i).text(0) == group)
    tree.tree.setCurrentItem(gi)
    tree.add_files()                                            # no group picker: uses the selection
    assert "src/tool.py" in project.group(group).files
    assert group in seen["caption"] and "*.py" in seen["filt"]
    assert tree.tree.currentItem().text(0) == "tool.py"


def test_main_window_new_file_goes_through_the_project(app, project, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    monkeypatch.setattr(Settings, "save", lambda self: None)
    w = MainWindow(Settings())
    w.open_project(project.path)
    calls = []
    monkeypatch.setattr(w.project_tree, "new_file", lambda *a: calls.append(a))
    w.a_new_file.trigger()
    assert calls == [()]
    w.intel.shutdown()
    w.close()
    w.deleteLater()


def test_missing_recent_project_can_be_removed(app, tmp_path, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    s = Settings()
    s.recent_projects = [str(tmp_path / "gone" / "p.forgem")]
    saved = []
    monkeypatch.setattr(Settings, "save", lambda self: saved.append(list(self.recent_projects)))
    w = MainWindow(s)
    w.show()
    app.processEvents()
    page = w.start_page
    page.refresh(s.recent_projects)
    card = page.cards[0]
    assert card.missing and card.isEnabled()
    assert card.remove_button.isEnabled()                       # the bug: a disabled card disabled its ×
    QTest.mouseClick(card.remove_button, Qt.LeftButton)
    app.processEvents()
    assert s.recent_projects == [] and saved and saved[-1] == []
    w.intel.shutdown()
    w.close()
    w.deleteLater()


def test_group_follows_the_file_type_until_picked(app, project):
    from forgem.ui.file_dialogs import NewFileDialog, group_for
    src = _source_group(project)
    assert group_for(project, "uart.c") == src
    d = NewFileDialog(project)                                  # nothing selected in the tree
    d.name.setText("uart.c")
    assert d.group_name == src
    assert d.directory.text() == "src"
    d.group.setCurrentText("Startup")
    d._group_picked()                                           # the person picked a group
    d.name.setText("uart2.c")
    assert d.group_name == "Startup"
    d.deleteLater()


def test_inferred_group_selects_the_real_item(app, project):
    from forgem.ui.file_dialogs import NewFileDialog
    d = NewFileDialog(project)
    d.name.setText("uart.c")
    assert d.group.itemText(d.group.currentIndex()) == d.group_name   # icon follows the group
    d.deleteLater()


def test_enter_in_the_new_file_dialog_creates_the_file_and_never_browses(app, project, monkeypatch):
    """Real key events: Qt used to hand Enter to "Browse…", opening a folder picker instead."""
    from forgem.ui.file_dialogs import NewFileDialog
    from forgem.ui.widgets import install_dialog_polisher

    install_dialog_polisher(app)
    browsed = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: browsed.append(1) or "")
    dialog = NewFileDialog(project, _source_group(project))
    dialog.show()
    app.processEvents()
    QTest.keyClick(dialog.name, Qt.Key_Return)          # empty name: nothing happens
    assert dialog.isVisible() and not browsed
    QTest.keyClicks(dialog.name, "uart.c")
    QTest.keyClick(dialog.name, Qt.Key_Return)
    assert dialog.result() == QDialog.Accepted and not browsed
    assert dialog.path == os.path.join(project.directory, "src", "uart.c")
