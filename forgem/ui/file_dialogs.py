"""Project file creation using the shared ForgeM form and button styles."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLayout, QLineEdit, QPushButton, QVBoxLayout)

from forgem.core.project import Project
from forgem.ui.design import SPACE
from forgem.ui.filetypes import folder_icon, folder_type
from forgem.ui.widgets import field_row, set_state, style_button_box


def group_directory(project: Project, group: str) -> str:
    """Prefer the group's actual file location; otherwise an existing conventional folder."""
    selected = project.group(group)
    if selected and selected.files:
        directories = [os.path.dirname(project.abspath(path)) for path in selected.files]
        return max(dict.fromkeys(directories), key=directories.count)
    candidates = {
        "folder_src": ("src", "source", "Src"),
        "folder_include": ("inc", "include", "Inc"),
        "folder_startup": ("startup", "Startup"),
    }.get(folder_type(group)[0], ())
    for directory in candidates:
        path = os.path.join(project.directory, directory)
        if os.path.isdir(path):
            return path
    return project.directory


HEADER_EXTS = {".h", ".hh", ".hpp", ".hxx", ".inc"}
SOURCE_EXTS = {".c", ".cc", ".cpp", ".cxx", ".s", ".asm"}


def group_for(project: Project, filename: str) -> str:
    """The group a new file most likely belongs to, judged by its extension.

    Headers go to a header/include group, sources to the source group; the group's role
    comes from its name (``folder_type``) or, failing that, from the files it already holds."""
    if not project.groups:
        return "Source"
    ext = os.path.splitext(filename.strip())[1].lower()
    header = ext in HEADER_EXTS
    role = "folder_include" if header else "folder_src"
    for g in project.groups:
        if folder_type(g.name)[0] == role:
            return g.name
    wanted = HEADER_EXTS if header else SOURCE_EXTS - {".s", ".asm"}
    scored = [(sum(os.path.splitext(f)[1].lower() in wanted for f in g.files), -i, g.name)
              for i, g in enumerate(project.groups) if folder_type(g.name)[0] != "folder_startup"]
    best = max(scored, default=(0, 0, ""))
    if best[0]:
        return best[2]
    if header:
        return group_for(project, "x.c")
    return next((g.name for g in project.groups if folder_type(g.name)[0] != "folder_startup"),
                project.groups[0].name)


class NewFileDialog(QDialog):
    """Choose a filename, project group and actual directory without overwriting files."""

    def __init__(self, project: Project, group: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self.project = project
        self._directory_edited = False
        #: With no group given (nothing selected in the tree) the group follows the file type
        #: until the person picks one.
        self._group_chosen = group is not None
        group = group or group_for(project, "")
        self.setWindowTitle("New File")
        heading = QLabel("New project file")
        heading.setObjectName("messageTitle")
        explanation = QLabel("Create a file, add it to the project and open it in one step.")
        explanation.setWordWrap(True)
        explanation.setProperty("role", "muted")
        self.name = QLineEdit()
        self.name.setObjectName("newFileName")
        self.name.setPlaceholderText("e.g. uart.c or board.h")
        self.name.setAccessibleName("File name")
        self.group = QComboBox()
        self.group.setObjectName("newFileGroup")
        self.group.setEditable(True)
        self.group.setAccessibleName("Project group")
        for existing in project.groups:
            self.group.addItem(folder_icon(existing.name), existing.name)
        self._set_group(group)
        self.group.setToolTip("Choose a project group, or type a name to create one.")
        self.directory = QLineEdit(self._shown(group_directory(project, group)))
        self.directory.setObjectName("newFileDirectory")
        self.directory.setAccessibleName("File directory")
        self.directory.setPlaceholderText("project folder")
        self.directory.setToolTip("The disk directory where the file will live. Relative paths use the project folder.")
        browse = QPushButton("Browse…")
        browse.setObjectName("newFileBrowse")
        browse.setToolTip("Choose the directory on disk")
        browse.clicked.connect(self._browse)
        directory_row = field_row(self.directory, browse)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.preview.setProperty("role", "muted")
        self.validation = QLabel()
        self.validation.setWordWrap(True)
        self.validation.setTextFormat(Qt.PlainText)
        form = QFormLayout()
        form.addRow("File name", self.name)
        form.addRow("Project group", self.group)
        form.addRow("Directory", directory_row)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.create_button = self.buttons.button(QDialogButtonBox.Save)
        self.create_button.setText("Create File")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACE["lg"])
        layout.addWidget(heading)
        layout.addWidget(explanation)
        layout.addLayout(form)
        layout.addWidget(self.preview)
        layout.addWidget(self.validation)
        layout.addSpacing(SPACE["xs"])
        layout.addWidget(self.buttons)
        # Height follows the content: a validation note makes the dialog taller instead of
        # an empty band reserved for it.
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        style_button_box(self.buttons)          # after it is inside the dialog: Enter = Create
        self.name.textChanged.connect(self._name_changed)
        self.group.activated.connect(self._group_picked)
        self.group.lineEdit().textEdited.connect(self._group_picked)
        self.directory.textEdited.connect(self._directory_changed)
        self.directory.textChanged.connect(self._update)
        self.group.currentTextChanged.connect(self._group_changed)
        self._update()
        self.resize(max(560, self.sizeHint().width()), self.sizeHint().height())
        self.name.setFocus()

    @property
    def group_name(self) -> str:
        return self.group.currentText().strip()

    @property
    def path(self) -> str:
        directory = self.project.abspath(self.directory.text().strip() or ".")
        return os.path.normpath(os.path.join(directory, self.name.text().strip()))

    def problem(self) -> str:
        name = self.name.text()
        if not name.strip():
            return "Enter a file name."
        if name != name.strip() or name in (".", "..") or name.endswith("."):
            return "Use a filename without leading/trailing spaces or a trailing dot."
        if any(ord(char) < 32 or char in '/\\:*?"<>|' for char in name):
            return 'A filename cannot contain / \\ : * ? " < > | or control characters.'
        if not self.group_name:
            return "Choose or enter a project group."
        if Path(self.path).is_dir():
            return "A directory already has this name. Choose a different filename."
        return ""

    def _update(self, *_args) -> None:
        problem = self.problem()
        existing = os.path.isfile(self.path)
        rel = self.project.relpath(self.path)
        shown = self.path if rel.startswith("..") else f"{self.project.name}/{rel}"
        self.preview.setText(shown if self.name.text() else "The file's path will appear here.")
        self.preview.setToolTip(self.path)
        typed = bool(self.name.text())
        # An untouched dialog shows no error; the note appears only when there is something to say.
        self.validation.setText((problem if typed else "") or (
            "This file already exists. It will be added and opened without changing its contents."
            if existing and not problem else ""))
        self.validation.setVisible(bool(self.validation.text()))
        set_state(self.validation, "state", "error" if problem and typed else "warning" if existing and not problem else "")
        self.create_button.setText("Add and Open" if existing else "Create File")
        self.create_button.setEnabled(not problem)

    def _set_group(self, name: str) -> None:
        """Select an existing group by index (so its icon follows), or type a new one."""
        index = self.group.findText(name)
        if index >= 0:
            self.group.setCurrentIndex(index)
        else:
            self.group.setEditText(name)

    def _shown(self, directory: str) -> str:
        """Project-relative for folders inside the project, absolute otherwise."""
        rel = self.project.relpath(directory)
        if rel == ".":
            return ""
        return directory if rel.startswith("..") or os.path.isabs(rel) else rel

    def _name_changed(self, text: str) -> None:
        if not self._group_chosen and os.path.splitext(text.strip())[1]:
            wanted = group_for(self.project, text)
            if wanted != self.group_name:
                self._set_group(wanted)
        self._update()

    def _group_picked(self, *_args) -> None:
        self._group_chosen = True

    def _directory_changed(self, _text: str) -> None:
        self._directory_edited = True

    def _group_changed(self, group: str) -> None:
        if not self._directory_edited:
            self.directory.setText(self._shown(group_directory(self.project, group.strip())))
        self._update()

    def _browse(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "File Directory", os.path.dirname(self.path))
        if directory:
            self._directory_edited = True
            self.directory.setText(self._shown(directory))

    def accept(self) -> None:
        if not self.problem():
            super().accept()
