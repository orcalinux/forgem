"""Project panel: a tree of *project -> groups -> files*.

All changes made here (add/remove/rename) are applied to the
:class:`~forgem.core.project.Project` object and announced with
:attr:`ProjectTree.projectChanged`; the main window saves the project.
"""

from __future__ import annotations

import os
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QFont, QPalette
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.core.project import Project
from forgem.ui import themes
from forgem.ui.icons import file_icon, icon

ROLE_KIND = Qt.UserRole        # "project" | "group" | "file"
ROLE_VALUE = Qt.UserRole + 1   # group name or relative file path


_KIND_NAMES = {"c": "C source", "cxx": "C++ source", "asm": "assembler source", "header": "header",
               "object": "object file", "library": "library", "other": "file"}


def _file_tip(path: str, rel: str) -> str:
    """Hover text for a file: name, kind, folder, size and last change."""
    import time
    from forgem.core.project import file_kind
    lines = [f"<b>{escape(os.path.basename(rel))}</b> &nbsp;<span style='color:gray'>"
             f"{_KIND_NAMES.get(file_kind(rel), 'file')}</span>", escape(path)]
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
        self.target_combo = QComboBox()
        self.target_combo.setToolTip("<b>Active target</b><br>The build configuration used by Build, Download "
                                     "and Debug (e.g. Debug or Release). Each has its own options.")
        self.target_combo.currentTextChanged.connect(self._target_selected)
        top = QHBoxLayout()
        top.setContentsMargins(6, 4, 6, 2)
        top.addWidget(QLabel("Target:"))
        top.addWidget(self.target_combo, 1)
        from forgem.ui.widgets import InspectorTree
        self.tree = InspectorTree()
        self.tree.setObjectName("projectTree")
        self.tree.setHeaderHidden(True)
        self.tree.setMouseTracking(True)          # hover highlight follows the mouse
        self.tree.setIndentation(16)
        self.tree.setAnimated(True)
        # The style sheet paints the whole row - indent (branch) area included - in one
        # selection colour (show-decoration-selected), so no palette override is needed.
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemActivated.connect(self._activated)
        self.tree.itemDoubleClicked.connect(self._activated)
        self.tree.setDragDropMode(QTreeWidget.NoDragDrop)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(top)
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
            gi.setIcon(0, icon("folder"))
            gi.setData(0, ROLE_KIND, "group")
            gi.setData(0, ROLE_VALUE, g.name)
            built = sum(1 for f in g.files if f not in excluded)
            gi.setToolTip(0, f"<b>Group {escape(g.name)}</b><br>{len(g.files)} file(s), {built} built in "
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
                QMessageBox.information(self, "New group", "A group with that name already exists.")
                return
            self.project.group(name.strip(), create=True)
            self._changed()

    def add_files(self, group: str | None = None) -> None:
        if not self.project:
            return
        if group is None:
            names = [g.name for g in self.project.groups] or ["Source"]
            group, ok = QInputDialog.getItem(self, "Add files", "Add to group:", names, 0, True)
            if not ok or not group:
                return
        files, _ = QFileDialog.getOpenFileNames(
            self, f"Add files to '{group}'", self.project.directory,
            "Sources (*.c *.cpp *.cc *.cxx *.h *.hpp *.s *.S *.asm *.a *.o *.ld);;All files (*)")
        for f in files:
            self.project.add_file(group, f)
        if files:
            self._changed()

    def remove_item(self, item: QTreeWidgetItem) -> None:
        if not self.project:
            return
        kind, value = item.data(0, ROLE_KIND), item.data(0, ROLE_VALUE)
        if kind == "file":
            self.project.remove_file(value)
        elif kind == "group":
            g = self.project.group(value)
            if g and g.files and QMessageBox.question(
                    self, "Remove group", f"Remove group '{value}' and its {len(g.files)} file(s) from the "
                                          "project? (Files on disk are kept.)") != QMessageBox.Yes:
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
            menu.addAction("Open", lambda: self._activated(item))
            excluded = item.data(0, ROLE_VALUE) in self.project.target().excluded_files
            menu.addAction("Include in build" if excluded else "Exclude from this target",
                           lambda: self.toggle_exclude(item))
            menu.addSeparator()
            menu.addAction("Remove from project", lambda: self.remove_item(item))
        elif kind == "group":
            menu.addAction(icon("new"), "Add files...", lambda: self.add_files(item.data(0, ROLE_VALUE)))
            menu.addAction("Rename group...", lambda: self.rename_group(item))
            menu.addSeparator()
            menu.addAction("Remove group", lambda: self.remove_item(item))
        else:
            menu.addAction(icon("folder"), "New group...", self.add_group)
            menu.addAction(icon("new"), "Add files...", lambda: self.add_files())
            menu.addSeparator()
            act = QAction(icon("settings"), "Project options...", menu)
            act.triggered.connect(self.optionsRequested)
            menu.addAction(act)
        menu.exec(self.tree.viewport().mapToGlobal(pos))
