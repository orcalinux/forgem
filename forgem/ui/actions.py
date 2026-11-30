"""Shared command metadata, discovery and conflict-checked shortcut customization."""

from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPalette, QColor, QIcon
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QKeySequenceEdit, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
                               QStyledItemDelegate, QStyle)

from forgem.ui import message
from forgem.ui.icons import icon
from forgem.ui.widgets import ensure_menu_check, style_button_box
from forgem.ui.design import SIZE, SPACE


class CommandDelegate(QStyledItemDelegate):
    def __init__(self, registry, parent=None) -> None:
        super().__init__(parent)
        self.registry = registry

    def sizeHint(self, option, index):
        return QSize(0, max(SIZE["row_h"], option.fontMetrics.height() + SPACE["lg"]))

    def paint(self, painter, option, index):
        from forgem.ui import themes
        command = self.registry.commands[index.data(Qt.UserRole)]
        action = command.action
        palette = themes.current().p
        painter.save()
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor(palette.selected))
        elif option.state & QStyle.State_MouseOver:
            painter.fillRect(option.rect, QColor(palette.hover))
        side = SIZE["menu_icon"]
        icon_box = QRect(option.rect.left() + SPACE["md"], option.rect.center().y() - side // 2, side, side)
        action.icon().paint(painter, icon_box, Qt.AlignCenter,
                            QIcon.Normal if action.isEnabled() else QIcon.Disabled)
        text_box = option.rect.adjusted(side + SPACE["xxl"], 0, -SPACE["lg"], 0)
        shortcut = " / ".join(seq.toString(QKeySequence.NativeText) for seq in action.shortcuts())
        painter.setFont(option.font)
        painter.setPen(QColor(palette.text_secondary if action.isEnabled() else palette.text_muted))
        painter.drawText(text_box, Qt.AlignRight | Qt.AlignVCenter, shortcut)
        text_box.setRight(text_box.right() - option.fontMetrics.horizontalAdvance(shortcut) - SPACE["xl"])
        painter.setPen(QColor(palette.text if action.isEnabled() else palette.text_muted))
        painter.drawText(text_box, Qt.AlignLeft | Qt.AlignVCenter,
                         option.fontMetrics.elidedText(action.text().replace("&", ""), Qt.ElideRight, text_box.width()))
        if option.state & QStyle.State_HasFocus:
            painter.fillRect(QRect(option.rect.left(), option.rect.top() + SPACE["xs"], 2,
                                   option.rect.height() - 2 * SPACE["xs"]), QColor(palette.accent))
        painter.restore()


@dataclass(frozen=True)
class Command:
    identifier: str
    action: QAction
    category: str
    icon_name: str
    description: str
    documentation: str
    semantic_role: str = "neutral"


class ActionRegistry:
    def __init__(self, owner, overrides: dict | None = None) -> None:
        self.owner = owner
        self.commands: dict[str, Command] = {}
        self.defaults: dict[str, list[QKeySequence]] = {}
        self.overrides = dict(overrides) if isinstance(overrides, dict) else {}

    def register(self, identifier: str, action: QAction, category: str, icon_name: str,
                 documentation: str = "workspace", semantic_role: str = "neutral",
                 editor_scoped: bool = False) -> QAction:
        """Add a command.  ``editor_scoped`` commands (line editing) answer their shortcut only
        while a source editor has focus, so dropdowns and text fields keep keys such as
        Alt+Down and Ctrl+D; the editor area attaches them to every editor."""
        if identifier in self.commands:
            raise ValueError(f"Duplicate command: {identifier}")
        action.setObjectName(identifier)
        action.setShortcutContext(Qt.WidgetShortcut if editor_scoped else Qt.WindowShortcut)
        action.setProperty("editorScoped", editor_scoped)
        action.setIcon(icon(icon_name))
        action.setData(icon_name)
        action.setProperty("commandId", identifier)
        # A checkable item shows its checkmark in the menu, not its icon: with a style sheet
        # Qt draws the icon in place of the check indicator, which hides the on/off state.
        ensure_menu_check(action)
        description = action.statusTip() or action.toolTip() or action.text().replace("&", "")
        action.setStatusTip(description)
        self.commands[identifier] = Command(identifier, action, category, icon_name, description,
                                             documentation, semantic_role)
        self.defaults[identifier] = action.shortcuts()
        if not editor_scoped:
            self.owner.addAction(action)
        return action

    def editor_actions(self) -> list[QAction]:
        return [c.action for c in self.commands.values() if c.action.property("editorScoped")]

    def apply_overrides(self) -> list[str]:
        errors = []
        for identifier, shortcut in self.overrides.items():
            if identifier in self.commands and isinstance(shortcut, str):
                try:
                    self.set_shortcut(identifier, shortcut, persist=False)
                except ValueError as exc:
                    errors.append(str(exc))
        return errors

    def refresh_metadata(self) -> None:
        for identifier, command in self.commands.items():
            self.commands[identifier] = replace(command, description=command.action.statusTip())

    def refresh_tooltip(self, identifier: str) -> None:
        from forgem.ui.tips import rich_tip
        command = self.commands[identifier]
        command.action.setToolTip(rich_tip(command.action.text().replace("&", ""), command.description,
                                           command.action.shortcut().toString(QKeySequence.NativeText)))

    def conflicts(self, identifier: str, sequence: QKeySequence) -> list[str]:
        if sequence.isEmpty():
            return []
        return [key for key, command in self.commands.items() if key != identifier
                and any(shortcut.matches(sequence) != QKeySequence.NoMatch
                        or sequence.matches(shortcut) != QKeySequence.NoMatch
                        for shortcut in command.action.shortcuts() if not shortcut.isEmpty())]

    def set_shortcut(self, identifier: str, text: str, persist: bool = True) -> None:
        sequence = QKeySequence.fromString(text, QKeySequence.PortableText)
        if text and sequence.isEmpty():
            raise ValueError("Enter a valid keyboard shortcut.")
        conflicts = self.conflicts(identifier, sequence)
        if conflicts:
            names = ", ".join(self.commands[key].action.text().replace("&", "") for key in conflicts)
            raise ValueError(f"That shortcut is already assigned to {names}.")
        self.commands[identifier].action.setShortcuts([] if sequence.isEmpty() else [sequence])
        if persist:
            self.overrides[identifier] = sequence.toString(QKeySequence.PortableText)
        self.refresh_tooltip(identifier)

    def search(self, query: str) -> list[Command]:
        words = query.casefold().split()
        return [command for command in self.commands.values()
                if all(word in (command.identifier + " " + command.category + " " + command.action.text()
                                + " " + command.description).replace("&", "").casefold() for word in words)]


class CommandPalette(QDialog):
    def __init__(self, registry: ActionRegistry, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Commands")
        self.registry = registry
        self.search = QLineEdit(placeholderText="Search commands, tools and help…")
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        self.list.setItemDelegate(CommandDelegate(registry, self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(320)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setProperty("role", "secondary")
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self.execute)
        self.list.itemActivated.connect(self.execute)
        self.list.currentItemChanged.connect(self.describe)
        self.search.installEventFilter(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.detail)
        self.resize(620, 440)
        self.refresh()
        self.search.setFocus()

    def eventFilter(self, watched, event):
        from PySide6.QtCore import QEvent
        if watched is self.search and event.type() == QEvent.KeyPress:
            if event.key() in (Qt.Key_Down, Qt.Key_Up):
                change = 1 if event.key() == Qt.Key_Down else -1
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + change)))
                return True
        return super().eventFilter(watched, event)

    def refresh(self, *_args) -> None:
        self.list.clear()
        for command in self.registry.search(self.search.text()):
            action = command.action
            shortcuts = " / ".join(sequence.toString(QKeySequence.NativeText) for sequence in action.shortcuts())
            text = f"{command.category}  ›  {action.text().replace('&', '')}"
            if shortcuts:
                text += f"    {shortcuts}"
            item = QListWidgetItem(action.icon(), text)
            item.setData(Qt.UserRole, command.identifier)
            item.setToolTip(command.description)
            if not action.isEnabled():
                item.setForeground(self.palette().color(QPalette.Disabled, QPalette.Text))
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.describe()

    def describe(self, *_args) -> None:
        item = self.list.currentItem()
        if not item:
            self.detail.setText("No matching commands.")
            return
        command = self.registry.commands[item.data(Qt.UserRole)]
        reason = command.action.property("unavailableReason") or "The current context does not allow this action."
        self.detail.setText(f"{command.category} · {command.description}" if command.action.isEnabled()
                            else f"{command.category} · Unavailable: {reason}")

    def execute(self, *_args) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        action = self.registry.commands[item.data(Qt.UserRole)].action
        if action.isEnabled():
            self.accept()
            QTimer.singleShot(0, action.trigger)


class ShortcutDialog(QDialog):
    def __init__(self, registry: ActionRegistry, save, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts")
        self.registry, self.save = registry, save
        self.search = QLineEdit(placeholderText="Search commands or shortcut names…")
        self.list = QListWidget()
        self.list.setItemDelegate(CommandDelegate(registry, self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sequence = QKeySequenceEdit()
        self.apply = QPushButton("Assign")
        reset = QPushButton("Restore all defaults")
        self.apply.clicked.connect(self.assign)
        reset.clicked.connect(self.reset)
        self.search.textChanged.connect(self.refresh)
        self.list.currentItemChanged.connect(self.selected)
        row = QHBoxLayout()
        row.addWidget(QLabel("Shortcut"))
        row.addWidget(self.sequence, 1)
        row.addWidget(self.apply)
        row.addWidget(reset)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        style_button_box(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addLayout(row)
        layout.addWidget(buttons)
        self.resize(720, 500)
        self.refresh()

    def refresh(self, *_args) -> None:
        self.list.clear()
        for command in self.registry.search(self.search.text()):
            shortcut = ", ".join(seq.toString(QKeySequence.NativeText) for seq in command.action.shortcuts())
            item = QListWidgetItem(command.action.icon(),
                                   f"{command.category} › {command.action.text().replace('&', '')}    {shortcut}")
            item.setData(Qt.UserRole, command.identifier)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def selected(self, *_args) -> None:
        item = self.list.currentItem()
        self.apply.setEnabled(item is not None)
        self.sequence.setKeySequence(self.registry.commands[item.data(Qt.UserRole)].action.shortcut()
                                     if item else QKeySequence())

    def assign(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        try:
            self.registry.set_shortcut(item.data(Qt.UserRole),
                                       self.sequence.keySequence().toString(QKeySequence.PortableText))
        except ValueError as exc:
            message.warning(self, "Shortcut not assigned", str(exc))
            return
        self.save(dict(self.registry.overrides))
        self.refresh()

    def reset(self) -> None:
        for key, command in self.registry.commands.items():
            command.action.setShortcuts(self.registry.defaults[key])
            self.registry.refresh_tooltip(key)
        self.registry.overrides.clear()
        self.save({})
        self.refresh()
