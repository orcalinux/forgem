"""Breakpoint properties, dock and lane context actions using production components."""

from __future__ import annotations

from dataclasses import replace
import os

from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QHeaderView, QLabel, QLineEdit, QMenu,
                               QPushButton, QSpinBox, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.debug.breakpoints import BreakpointSpec
from forgem.ui import message
from forgem.ui.design import SIZE, SPACE
from forgem.ui.gutter import breakpoint_icon
from forgem.ui.icons import file_icon, icon
from forgem.ui.layouts import ControlFlowLayout, control_group
from forgem.ui.widgets import (ElidedLabel, EmptyState, field_row, flat_tree, icon_button,
                                style_button_box)


class BreakpointProperties(QDialog):
    def __init__(self, manager, spec: BreakpointSpec | None = None, parent=None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.original = spec or BreakpointSpec(kind="function", expression="main")
        self.setWindowTitle("Breakpoint Properties" if spec else "Add Breakpoint")
        self.kind = QComboBox()
        for title, value in (("Source line", "line"), ("Function", "function"),
                             ("Instruction address", "address"), ("Data watchpoint", "watch")):
            self.kind.addItem(title, value)
        self.kind.setCurrentIndex(self.kind.findData(self.original.kind))
        self.file = QLineEdit(self.original.file)
        self.file.setAccessibleName("Source file")
        self.file.setToolTip(self.original.file)
        self.file.textChanged.connect(self.file.setToolTip)
        self.browse = QPushButton("Browse…")
        self.browse.clicked.connect(self._browse)
        self.line = QSpinBox()
        self.line.setRange(1, 2147483647)
        self.line.setValue(max(1, self.original.line))
        self.expression = QLineEdit(self.original.expression)
        self.expression.setAccessibleName("Function, address or expression")
        self.expression.setToolTip("Function name, hexadecimal instruction address, or read-only watch expression")
        self.access = QComboBox()
        for title, value in (("Write (value changes)", "write"), ("Read", "read"), ("Read or write", "access")):
            self.access.addItem(title, value)
        self.access.setCurrentIndex(self.access.findData(self.original.access))
        self.enabled = QCheckBox("Enabled")
        self.enabled.setChecked(self.original.enabled)
        self.temporary = QCheckBox("Remove after first hit")
        self.temporary.setChecked(self.original.temporary)
        self.hardware = QCheckBox("Request hardware execution breakpoint")
        self.hardware.setChecked(self.original.hardware)
        self.hardware.setToolTip("Requests GDB -h. The target/probe decides availability and reports resource errors.")
        self.condition = QLineEdit(self.original.condition)
        self.condition.setPlaceholderText("Optional GDB condition, for example counter == 5")
        self.condition.setToolTip("GDB evaluates this at a hit. Calls, assignments and increments may change target state.")
        self.ignore = QSpinBox()
        self.ignore.setRange(0, 2147483647)
        self.ignore.setValue(self.original.ignore_count)
        self.ignore.setToolTip("Ignore this many subsequent hits; this is separate from the debugger's hit counter.")
        self.note = QLabel("Conditions use GDB expression syntax. Avoid calls and writes. Hardware resources "
                           "are target-dependent; GDB reports unsupported requests.")
        self.note.setWordWrap(True)
        self.note.setProperty("role", "secondary")
        self.validation = QLabel()
        self.validation.setWordWrap(True)
        self.validation.setProperty("role", "error")
        self.validation.setAccessibleName("Breakpoint validation")
        self.validation.hide()
        form = QFormLayout()
        form.addRow("Type", self.kind)
        self.path_row = field_row(self.file, self.browse)
        form.addRow("Source file", self.path_row)
        form.addRow("Line", self.line)
        form.addRow("Location / expression", self.expression)
        form.addRow("Watch access", self.access)
        form.addRow(self.enabled)
        form.addRow(self.temporary)
        form.addRow(self.hardware)
        form.addRow("Condition", self.condition)
        form.addRow("Ignore next hits", self.ignore)
        self.form = form
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        style_button_box(buttons)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*([SPACE["xl"]] * 4))
        layout.setSpacing(SPACE["lg"])
        layout.addLayout(form)
        layout.addWidget(self.note)
        layout.addWidget(self.validation)
        layout.addWidget(buttons)
        self.kind.currentIndexChanged.connect(self._fields)
        self._fields()
        if spec and spec.id in manager.installed:
            for control in (self.kind, self.file, self.browse, self.line, self.expression, self.access,
                            self.temporary, self.hardware):
                control.setEnabled(False)
            self.note.setText(self.note.text() + " To change an installed location, remove it and add a new breakpoint.")
        self.resize(max(480, self.sizeHint().width()), self.sizeHint().height())

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Breakpoint source file", self.file.text())
        if path:
            self.file.setText(path)

    def _fields(self, *_args) -> None:
        source = self.kind.currentData() == "line"
        watch = self.kind.currentData() == "watch"
        for control, visible in ((self.path_row, source), (self.line, source),
                                 (self.expression, not source), (self.access, watch)):
            self.form.setRowVisible(control, visible)
        self.hardware.setVisible(not watch)
        self.temporary.setVisible(not watch)
        if watch:
            self.temporary.setChecked(False)
            self.hardware.setChecked(False)

    def _save(self) -> None:
        values = dict(kind=self.kind.currentData(), file=os.path.abspath(self.file.text()) if self.file.text() else "",
                      line=self.line.value(), expression=self.expression.text().strip(),
                      enabled=self.enabled.isChecked(), temporary=self.temporary.isChecked(),
                      hardware=self.hardware.isChecked(), access=self.access.currentData(),
                      condition=self.condition.text().strip(), ignore_count=self.ignore.value())
        try:
            spec = replace(self.original, **values)
            if self.original.id in self.manager.specs:
                self.manager.edit(self.original.id, **values)
            else:
                self.manager.add(spec)
        except ValueError as exc:
            self.validation.setText(str(exc))
            self.validation.show()
            return
        self.accept()


def edit_properties(parent, manager, spec=None) -> None:
    BreakpointProperties(manager, spec, parent).exec()


def gutter_menu(editor, line: int) -> QMenu:
    manager = editor.breakpoint_manager
    spec = manager.at(editor.path, line)
    menu = QMenu(editor)
    menu.setToolTipsVisible(True)
    registry = getattr(editor, "action_registry", None)
    toggle = menu.addAction(icon("breakpoint"), "Remove Breakpoint" if spec else "Add Breakpoint",
                            lambda: manager.toggle(editor.path, line))
    if registry and "debug.toggle_bp" in registry.commands:
        toggle.setShortcut(registry.commands["debug.toggle_bp"].action.shortcut())
        toggle.setShortcutContext(Qt.WidgetShortcut)
    if spec:
        menu.addAction(icon("check"), "Disable Breakpoint" if spec.enabled else "Enable Breakpoint",
                       lambda: manager.edit(spec.id, enabled=not spec.enabled))
        menu.addAction(icon("edit"), "Breakpoint Properties…",
                       lambda: edit_properties(editor, manager, spec))
    else:
        menu.addAction(icon("edit"), "Conditional Breakpoint…",
                       lambda: edit_properties(editor, manager,
                           BreakpointSpec(file=editor.path, line=line)))
    menu.addSeparator()
    run = menu.addAction(icon("run"), "Run to Cursor", lambda: manager.run_to(editor.path, line))
    run.setEnabled(manager.can_run_to)
    run.setToolTip("Install a temporary breakpoint, then continue. It is removed at the next stop.")
    return menu


class BreakpointsPanel(QWidget):
    navigate = Signal(str, int)

    def __init__(self, manager, parent=None) -> None:
        super().__init__(parent)
        self.manager = manager
        self._filling = False
        self._item_change_depth = 0
        self._rows_refresh_queued = False
        self.summary = ElidedLabel()
        self.summary.setAccessibleName("Breakpoint summary")
        self.tree = flat_tree(["Location", "Type", "Condition", "Hits", "Status"])
        self.tree.setIconSize(QSize(SIZE["panel_icon"], SIZE["panel_icon"]))
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setToolTip("Select a row to manage it. Full location and properties are in each row's tooltip "
                             "and Breakpoint Properties. Type and Condition columns appear when space permits.")
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context)
        self.tree.itemChanged.connect(self._checked)
        self.tree.itemActivated.connect(lambda *_args: self.go_to_source())
        self.tree.itemSelectionChanged.connect(self._actions)
        self.empty = EmptyState(self.tree, "No breakpoints", "Click the editor's breakpoint lane or press F9. "
                                "Use Add for function, address and data watchpoints.")
        self.commands: dict[str, QAction] = {}
        for key, title, glyph, callback in (
            ("add", "Add Breakpoint…", "plus", self.add),
            ("edit", "Edit Selected Breakpoint…", "edit", self.edit),
            ("remove", "Remove Selected Breakpoints", "clear", self.remove_selected),
            ("enable_all", "Enable All Breakpoints", "check", lambda: manager.set_all_enabled(True)),
            ("disable_all", "Disable All Breakpoints", "halt", lambda: manager.set_all_enabled(False)),
            ("remove_all", "Remove All Breakpoints…", "clear", self.remove_all),
            ("navigate", "Navigate to Source", "goto", self.go_to_source),
            ("copy", "Copy Breakpoint Location", "copy", self.copy_location),
        ):
            action = QAction(icon(glyph), title, self)
            action.setToolTip(title)
            action.setStatusTip(title)
            action.triggered.connect(callback)
            self.commands[key] = action
        self.add_button = icon_button("plus", "Add Breakpoint")
        self.add_button.setDefaultAction(self.commands["add"])
        self.more = icon_button("more", "Breakpoint Actions")
        self.more.setPopupMode(QToolButton.InstantPopup)
        popup = QMenu(self.more)
        for key in ("edit", "remove", "enable_all", "disable_all", "remove_all"):
            popup.addAction(self.commands[key])
        self.more.setMenu(popup)
        self.help = icon_button("help", "Breakpoint management help")
        self.help.clicked.connect(self._help)
        toolbar = ControlFlowLayout()
        toolbar.addWidget(control_group(self.add_button, self.more, self.help))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["xs"])
        layout.addLayout(toolbar)
        summary_row = control_group(self.summary, stretch=self.summary)
        summary_row.layout().setContentsMargins(SPACE["md"], 0, SPACE["md"], SPACE["xs"])
        layout.addWidget(summary_row)
        layout.addWidget(self.tree, 1)
        self.manager.changed.connect(self.refresh)
        metrics = self.tree.fontMetrics()
        self._preferred_columns = []
        for column, sample in ((0, "source_file.c:123"), (1, "Hardware Source"), (2, "counter == 5"),
                               (3, "Hits"), (4, "source changed")):
            width = metrics.horizontalAdvance(sample) + SPACE["xxl"]
            self._preferred_columns.append(width)
            self.tree.setColumnWidth(column, width)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(QHeaderView.Interactive)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.refresh()

    def _help(self) -> None:
        owner = self.window()
        if hasattr(owner, "show_help"):
            owner.show_help("breakpoints")

    def selected(self) -> list[BreakpointSpec]:
        return [self.manager.specs[item.data(0, Qt.UserRole)] for item in self.tree.selectedItems()
                if item.data(0, Qt.UserRole) in self.manager.specs]

    def refresh(self) -> None:
        if self._item_change_depth:
            if not self._rows_refresh_queued:
                self._rows_refresh_queued = True
                QTimer.singleShot(0, self, self._queued_refresh)
            self._refresh_status()
            return
        selected = {s.id for s in self.selected()}
        current = self.tree.currentItem()
        current_id = current.data(0, Qt.UserRole) if current else None
        scroll = self.tree.verticalScrollBar().value()
        self._filling = True
        self.tree.clear()
        for spec in self.manager.specs.values():
            installation = self.manager.installed.get(spec.id)
            status = self.manager.status(spec.id)
            row = QTreeWidgetItem([spec.label, spec.type_label, spec.condition,
                                  str(installation.hits) if installation and installation.number else "—", status])
            row.setData(0, Qt.UserRole, spec.id)
            row.setFlags(row.flags() | Qt.ItemIsUserCheckable)
            row.setCheckState(0, Qt.Checked if spec.enabled else Qt.Unchecked)
            row.setIcon(0, file_icon(spec.file) if spec.kind == "line" else breakpoint_icon(spec, status))
            row.setIcon(4, breakpoint_icon(spec, status))
            details = (f"{spec.location}\n{spec.type_label} · {status}\n"
                       f"Condition: {spec.condition or 'none'}\nIgnore next hits: {spec.ignore_count}")
            if installation:
                details += f"\nGDB: {installation.number or 'not installed'} · {installation.address}"
                if installation.error:
                    details += "\n" + installation.error
                if installation.locations:
                    details += f"\n{len(installation.locations)} resolved locations"
            for column in range(self.tree.columnCount()):
                row.setToolTip(column, details)
            self.tree.addTopLevelItem(row)
            row.setSelected(spec.id in selected)
            if current_id == spec.id:
                self.tree.setCurrentItem(row, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
        self._filling = False
        self.tree.verticalScrollBar().setValue(scroll)
        self._refresh_status()

    def _queued_refresh(self) -> None:
        self._rows_refresh_queued = False
        self.refresh()

    def _refresh_status(self) -> None:
        counts = self.manager.summary()
        self.summary.setText(f"{counts['total']} total · {counts['enabled']} enabled · "
                             f"{counts['disabled']} disabled · {counts['installed']} installed · "
                             f"{counts['pending']} pending")
        self.empty.setVisible(not self.manager.specs)
        self._fit_columns()
        self._actions()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_columns()

    def _fit_columns(self) -> None:
        required = sum(self._preferred_columns)
        narrow = self.width() < required
        self.tree.setColumnHidden(1, narrow)
        self.tree.setColumnHidden(2, narrow)

    def retheme(self) -> None:
        self.refresh()

    def _actions(self) -> None:
        if not hasattr(self, "commands"):
            return
        selected = self.selected()
        for key in ("edit", "remove", "copy"):
            self.commands[key].setEnabled(bool(selected))
        self.commands["navigate"].setEnabled(len(selected) == 1 and selected[0].kind == "line")
        self.commands["enable_all"].setEnabled(any(not s.enabled for s in self.manager.specs.values()))
        self.commands["disable_all"].setEnabled(any(s.enabled for s in self.manager.specs.values()))
        self.commands["remove_all"].setEnabled(bool(self.manager.specs))

    def _checked(self, item, column) -> None:
        if self._filling or column:
            return
        identifier = item.data(0, Qt.UserRole)
        self._item_change_depth += 1
        try:
            self.manager.edit(identifier, enabled=item.checkState(0) == Qt.Checked)
        finally:
            self._item_change_depth -= 1

    def _context(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item and not item.isSelected():
            self.tree.setCurrentItem(item)
        menu = QMenu(self)
        for key in ("add", "edit", "navigate", "copy", "remove", "enable_all", "disable_all", "remove_all"):
            menu.addAction(self.commands[key])
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def add(self) -> None:
        edit_properties(self, self.manager)

    def edit(self) -> None:
        selected = self.selected()
        if selected:
            edit_properties(self, self.manager, selected[0])

    def remove_selected(self) -> None:
        for spec in self.selected():
            self.manager.remove(spec.id)

    def remove_all(self) -> None:
        if self.manager.specs and message.confirm(self, "Remove all breakpoints?",
                "This removes the saved configurations, including disabled breakpoints.",
                action="Remove All", destructive=True, window_title="Breakpoints"):
            self.manager.clear()

    def go_to_source(self) -> None:
        for spec in self.selected():
            if spec.kind == "line":
                self.navigate.emit(spec.file, spec.line)
                break

    def copy_location(self) -> None:
        QApplication.clipboard().setText("\n".join(spec.location for spec in self.selected()))
