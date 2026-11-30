"""Project panel: a tree of *project -> groups -> files*.

All changes made here (add/remove/rename) are applied to the
:class:`~forgem.core.project.Project` object and announced with
:attr:`ProjectTree.projectChanged`; the main window saves the project.
"""

from __future__ import annotations

import os
from html import escape

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QFont, QPalette
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.core.project import Project
from forgem.ui.design import SIZE
from forgem.ui import message, themes
from forgem.ui.filetypes import classify, folder_icon, folder_type
from forgem.ui.icons import file_icon, icon

ROLE_KIND = Qt.UserRole        # "project" | "group" | "file"
ROLE_VALUE = Qt.UserRole + 1   # group name or relative file path

ADD_FILES_FILTER = (
    "Project files (*.c *.cpp *.cc *.cxx *.h *.hpp *.hh *.hxx *.s *.S *.asm *.inc *.a *.lib *.o *.obj "
    "*.ld *.lds *.py *.cfg *.gdb *.svd *.json *.yaml *.yml *.toml *.txt *.md *.cmake *.mk Makefile);;"
    "C / C++ sources (*.c *.cpp *.cc *.cxx);;Headers (*.h *.hpp *.hh *.hxx);;All files (*)")


def _file_tip(path: str, rel: str) -> str:
    """Hover text for a file: name, kind, folder, size and last change."""
    import time
    lines = [f"<b>{escape(os.path.basename(rel))}</b> &nbsp;<span style='color:gray'>"
             f"{escape(classify(rel).label)}</span>", escape(path)]
    try:
        st = os.stat(path)
        with open(path, "rb") as fh:
            n_lines = fh.read(4_000_000).count(b"\n")
        lines.append(f"{st.st_size:,} bytes · {n_lines:,} lines · changed "
                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))}")
    except OSError:
        pass
    return "<br>".join(lines)


class ProjectTree(QWidget):
    openFileRequested = Signal(str)   # absolute path
    projectChanged = Signal()
    targetChanged = Signal(str)
    optionsRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.project: Project | None = None
        # The active-target picker belongs to this panel's logic, but the main window shows it
        # in the tool bar next to Build / Flash / Debug (MainWindow._make_toolbars).
        self.target_combo = QComboBox()
        self.target_combo.setToolTip("<b>Active target</b><br>The build configuration used by Build, Download "
                                     "and Debug (e.g. Debug or Release). Each has its own options.")
        self.target_combo.currentTextChanged.connect(self._target_selected)
        from forgem.ui.widgets import InspectorTree
        self.tree = InspectorTree()
        self.tree.setObjectName("projectTree")
        self.tree.setHeaderHidden(True)
        self.tree.setMouseTracking(True)          # hover highlight follows the mouse
        self.tree.setIndentation(16)
        self.tree.setIconSize(QSize(SIZE["tree_icon"], SIZE["tree_icon"]))
        self.tree.setAnimated(True)
        # The style sheet paints the whole row - indent (branch) area included - in one
        # selection colour (show-decoration-selected), so no palette override is needed.
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemActivated.connect(self._activated)
        self.tree.itemDoubleClicked.connect(self._activated)
        self.tree.itemExpanded.connect(self._sync_group_icon)
        self.tree.itemCollapsed.connect(self._sync_group_icon)
        self.tree.setDragDropMode(QTreeWidget.NoDragDrop)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.tree, 1)

    # ------------------------------------------------------------ refresh
    def set_project(self, project: Project | None) -> None:
        self.project = project
        self.refresh()

    def refresh(self) -> None:
        self.tree.clear()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        p = self.project
        if not p:
            self.target_combo.blockSignals(False)
            return
        for t in p.targets:
            self.target_combo.addItem(t.name)
        self.target_combo.setCurrentText(p.active_target)
        self.target_combo.blockSignals(False)
        tgt = p.target()
        root = QTreeWidgetItem([f"{p.name}  ({tgt.device or tgt.cpu})"])
        root.setIcon(0, icon("project"))
        root.setData(0, ROLE_KIND, "project")
        root.setToolTip(0, f"<b>{escape(p.name)}</b><br>{escape(p.path)}<br>Chip: {escape(tgt.device or '?')} "
                           f"({escape(tgt.cpu)}{', ' + escape(tgt.fpu) if tgt.fpu else ''})<br>Target: "
                           f"{escape(tgt.name)} · {escape(tgt.optimization)}<br>"
                           f"<i>Right-click for options · Alt+F7 Project Options</i>")
        f = root.font(0)
        f.setBold(True)
        root.setFont(0, f)
        self.tree.addTopLevelItem(root)
        excluded = set(tgt.excluded_files)
        for g in p.groups:
            gi = QTreeWidgetItem([g.name])
            gi.setIcon(0, folder_icon(g.name, True))
            gi.setData(0, ROLE_KIND, "group")
            gi.setData(0, ROLE_VALUE, g.name)
            built = sum(1 for f in g.files if f not in excluded)
            gi.setToolTip(0, f"<b>{escape(folder_type(g.name)[1])} group · {escape(g.name)}</b><br>"
                             f"{len(g.files)} file(s), {built} built in "
                             f"this target<br><i>Right-click to add files or rename</i>")
            root.addChild(gi)
            for rel in g.files:
                fi = QTreeWidgetItem([os.path.basename(rel)])
                fi.setIcon(0, file_icon(rel))
                fi.setData(0, ROLE_KIND, "file")
                fi.setData(0, ROLE_VALUE, rel)
                tip = _file_tip(p.abspath(rel), rel)
                if rel in excluded:
                    fi.setForeground(0, self.palette().placeholderText())
                    font = QFont(fi.font(0))
                    font.setStrikeOut(True)
                    fi.setFont(0, font)
                    tip += f"<br><span style='color:{themes.current().warning}'>Excluded from this target (not compiled)</span>"
                if not os.path.exists(p.abspath(rel)):
                    tip += f"<br><span style='color:{themes.current().error}'>The file is missing</span>"
                    fi.setForeground(0, Qt.red)
                fi.setToolTip(0, tip + "<br><i>Double-click to open · right-click for more</i>")
                gi.addChild(fi)
        self.tree.expandAll()

    def _sync_group_icon(self, item: QTreeWidgetItem) -> None:
        if item.data(0, ROLE_KIND) == "group":
            item.setIcon(0, folder_icon(item.data(0, ROLE_VALUE), item.isExpanded()))

    def _target_selected(self, name: str) -> None:
        if self.project and name and name != self.project.active_target:
            self.project.active_target = name
            self.refresh()
            self.targetChanged.emit(name)
            self.projectChanged.emit()

    def _activated(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        if item.data(0, ROLE_KIND) == "file" and self.project:
            self.openFileRequested.emit(self.project.abspath(item.data(0, ROLE_VALUE)))

    # -------------------------------------------------------- operations
    def add_group(self) -> None:
        if not self.project:
            return
        name, ok = QInputDialog.getText(self, "New group", "Group name:")
        if ok and name.strip():
            if self.project.group(name.strip()):
                message.info(self, "This group already exists", "Choose another name for the new group.",
                             window_title="New group")
                return
            self.project.group(name.strip(), create=True)
            self._changed()

    def selected_group(self) -> str | None:
        """The group of the selected tree item (a file's own group), or None."""
        item = self.tree.currentItem()
        if item and item.data(0, ROLE_KIND) == "file":
            item = item.parent()
        if item and item.data(0, ROLE_KIND) == "group":
            return item.data(0, ROLE_VALUE)
        return None

    def new_file(self, group: str | None = None) -> None:
        if not self.project:
            return
        from forgem.ui.file_dialogs import NewFileDialog
        dialog = NewFileDialog(self.project, group or self.selected_group(), self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.create_file(dialog.path, dialog.group_name)
        except OSError as exc:
            message.error(self, "Could not create the file", str(exc),
                          "Choose a writable directory and try again.")

    def create_file(self, path: str, group: str) -> None:
        """Create without overwriting, register, persist, reveal, then open the file."""
        if not self.project:
            return
        path = os.path.abspath(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, "x", encoding="utf-8"):
                pass
        except FileExistsError:
            if not os.path.isfile(path):
                raise
        relative = self.project.add_file(group, path)
        self._changed()
        self.reveal_file(relative)
        self.openFileRequested.emit(path)

    def reveal_file(self, relative: str) -> None:
        root = self.tree.topLevelItem(0)
        if root is None:
            return
        for group_index in range(root.childCount()):
            group = root.child(group_index)
            for file_index in range(group.childCount()):
                item = group.child(file_index)
                if item.data(0, ROLE_VALUE) == relative:
                    group.setExpanded(True)
                    self.tree.setCurrentItem(item)
                    self.tree.scrollToItem(item)
                    return

    def add_files(self, group: str | None = None) -> None:
        if not self.project:
            return
        from forgem.ui.file_dialogs import group_directory, group_for
        group = group or self.selected_group() or group_for(self.project, "x.c")
        files, _ = QFileDialog.getOpenFileNames(
            self, f"Add Existing Files to '{group}'", group_directory(self.project, group), ADD_FILES_FILTER)
        for f in files:
            self.project.add_file(group, f)
        if files:
            self._changed()
            self.reveal_file(self.project.relpath(files[-1]))

    def remove_item(self, item: QTreeWidgetItem) -> None:
        if not self.project:
            return
        kind, value = item.data(0, ROLE_KIND), item.data(0, ROLE_VALUE)
        if kind == "file":
            self.project.remove_file(value)
        elif kind == "group":
            g = self.project.group(value)
            if g and g.files and not message.confirm(
                    self, f"Remove the group “{value}”?",
                    f"Its {len(g.files)} file(s) leave the project.", "The files on disk are kept.",
                    action="Remove Group", destructive=True, window_title="Remove group"):
                return
            self.project.remove_group(value)
        else:
            return
        self._changed()

    def rename_group(self, item: QTreeWidgetItem) -> None:
        g = self.project.group(item.data(0, ROLE_VALUE)) if self.project else None
        if not g:
            return
        name, ok = QInputDialog.getText(self, "Rename group", "New name:", text=g.name)
        if ok and name.strip():
            g.name = name.strip()
            self._changed()

    def toggle_exclude(self, item: QTreeWidgetItem) -> None:
        if not self.project:
            return
        rel = item.data(0, ROLE_VALUE)
        tgt = self.project.target()
        if rel in tgt.excluded_files:
            tgt.excluded_files.remove(rel)
        else:
            tgt.excluded_files.append(rel)
        self._changed()

    def _changed(self) -> None:
        self.refresh()
        self.projectChanged.emit()

    def _context_menu(self, pos) -> None:
        if not self.project:
            return
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        kind = item.data(0, ROLE_KIND) if item else "project"
        if kind == "file":
            menu.addAction(icon("open"), "Open", lambda: self._activated(item))
            excluded = item.data(0, ROLE_VALUE) in self.project.target().excluded_files
            menu.addAction("Include in build" if excluded else "Exclude from this target",
                           lambda: self.toggle_exclude(item))
            menu.addSeparator()
            menu.addAction(icon("close"), "Remove from project", lambda: self.remove_item(item))
        elif kind == "group":
            menu.addAction(icon("new"), "New File…", lambda: self.new_file(item.data(0, ROLE_VALUE)))
            menu.addAction(icon("open"), "Add Existing Files…", lambda: self.add_files(item.data(0, ROLE_VALUE)))
            menu.addAction(icon("settings"), "Rename group...", lambda: self.rename_group(item))
            menu.addSeparator()
            menu.addAction(icon("close"), "Remove group", lambda: self.remove_item(item))
        else:
            menu.addAction(icon("new"), "New File…", self.new_file)
            menu.addAction(icon("folder"), "New group...", self.add_group)
            menu.addAction(icon("open"), "Add Existing Files…", lambda: self.add_files())
            menu.addSeparator()
            act = QAction(icon("settings"), "Project options...", menu)
            act.triggered.connect(self.optionsRequested)
            menu.addAction(act)
        menu.exec(self.tree.viewport().mapToGlobal(pos))
