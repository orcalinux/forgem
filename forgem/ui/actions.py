"""Shared command metadata, discovery and conflict-checked keymaps (Preferences › Keyboard Shortcuts)."""

from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QKeySequence, QPalette
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QHeaderView, QKeySequenceEdit, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QStyle, QStyledItemDelegate,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.core.commands import cli_equivalent
from forgem.ui import message
from forgem.ui.icons import icon
from forgem.ui.widgets import ensure_menu_check, flat_tree, set_state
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
    #: The command line that does the same work (shared catalog, ``forgem.core.commands``), or "".
    cli: str = ""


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
                                             documentation, semantic_role, cli_equivalent(identifier))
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
        """Commands whose name, category, description, shortcut or command line contains every word."""
        words = query.casefold().split()
        return [command for command in self.commands.values()
                if all(word in self._haystack(command) for word in words)]

    @staticmethod
    def _haystack(command: Command) -> str:
        keys = " ".join(seq.toString(fmt) for seq in command.action.shortcuts()
                        for fmt in (QKeySequence.NativeText, QKeySequence.PortableText))
        return (command.identifier + " " + command.category + " " + command.action.text()
                + " " + command.description + " " + keys + " " + command.cli).replace("&", "").casefold()

    # ------------------------------------------------------------ keymaps
    def default_text(self, identifier: str) -> str:
        return ", ".join(seq.toString(QKeySequence.NativeText) for seq in self.defaults[identifier])

    def effective(self, overrides: dict) -> dict[str, list[QKeySequence]]:
        """Every command's shortcuts under ``overrides`` (an empty string removes them)."""
        result = {}
        for key in self.commands:
            text = overrides.get(key)
            if isinstance(text, str):
                seq = QKeySequence.fromString(text, QKeySequence.PortableText)
                result[key] = [] if seq.isEmpty() else [seq]
            else:
                result[key] = list(self.defaults[key])
        return result

    @staticmethod
    def conflicts_in(mapping: dict[str, list[QKeySequence]], identifier: str, sequence: QKeySequence) -> list[str]:
        if sequence.isEmpty():
            return []
        return [key for key, shortcuts in mapping.items() if key != identifier
                and any(s.matches(sequence) != QKeySequence.NoMatch or sequence.matches(s) != QKeySequence.NoMatch
                        for s in shortcuts if not s.isEmpty())]

    def normalized(self, overrides: dict) -> dict[str, str]:
        """Only real changes: unknown commands, unreadable keys and values equal to the
        default are dropped, so a saved keymap stays small and survives new defaults."""
        clean = {}
        for key, text in overrides.items():
            if key not in self.commands or not isinstance(text, str):
                continue
            seq = QKeySequence.fromString(text, QKeySequence.PortableText)
            if text and seq.isEmpty():
                continue
            if [seq] == self.defaults[key] or (seq.isEmpty() and not self.defaults[key]):
                continue
            clean[key] = seq.toString(QKeySequence.PortableText)
        return clean

    def validate_keymap(self, overrides: dict) -> list[str]:
        """Human-readable conflicts in a whole keymap ([] = it can be applied)."""
        mapping = self.effective(self.normalized(overrides))
        problems, seen = [], set()
        for key, shortcuts in mapping.items():
            for seq in shortcuts:
                for other in self.conflicts_in(mapping, key, seq):
                    pair = tuple(sorted((key, other)))
                    if pair not in seen:
                        seen.add(pair)
                        problems.append(f"{seq.toString(QKeySequence.NativeText)}: "
                                        f"{self.name(key)} and {self.name(other)}")
        return problems

    def name(self, identifier: str) -> str:
        return self.commands[identifier].action.text().replace("&", "")

    def apply_keymap(self, overrides: dict) -> dict[str, str]:
        """Apply a whole keymap at once (Preferences › Apply).  Raises ``ValueError`` and
        changes nothing when two commands would share a key."""
        problems = self.validate_keymap(overrides)
        if problems:
            raise ValueError("Two commands would share a shortcut: " + "; ".join(problems))
        clean = self.normalized(overrides)
        for key, shortcuts in self.effective(clean).items():
            action = self.commands[key].action
            if action.shortcuts() != shortcuts:
                action.setShortcuts(shortcuts)
            self.refresh_tooltip(key)
        self.overrides = clean
        return dict(clean)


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
        # Room for the description and the command line, so moving the selection between
        # commands with and without a command line does not shift the list.
        self.detail.setMinimumHeight(2 * self.detail.fontMetrics().lineSpacing())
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
        text = (f"{command.category} · {command.description}" if command.action.isEnabled()
                else f"{command.category} · Unavailable: {reason}")
        self.detail.setText(text + (f"\nCommand line: {command.cli}" if command.cli else ""))

    def execute(self, *_args) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        action = self.registry.commands[item.data(Qt.UserRole)].action
        if action.isEnabled():
            self.accept()
            QTimer.singleShot(0, action.trigger)


KEYMAP_FORMAT = 1


class KeymapEditor(QWidget):
    """Preferences › Keyboard Shortcuts: every registered command and its keys.

    Edits are staged (:meth:`overrides`) and only reach the commands when Preferences
    applies them through :meth:`ActionRegistry.apply_keymap`, so Cancel really cancels.
    Search matches command names, categories and shortcuts ("ctrl+shift+f").  A key that
    is already taken is named before it is assigned, and assigning it moves it - two
    commands never share a key."""

    changed = Signal()

    def __init__(self, registry: ActionRegistry, parent=None) -> None:
        super().__init__(parent)
        self.registry = registry
        self.pending: dict[str, str] = dict(registry.overrides)
        self.search = QLineEdit(placeholderText="Search by command or shortcut, for example ctrl+shift+f")
        self.search.setClearButtonEnabled(True)
        self.search.setProperty("search", True)
        self.search.setAccessibleName("Search keyboard shortcuts")
        self.matches = QLabel()
        self.matches.setObjectName("prefMatches")
        self.tree = flat_tree(["Command", "Shortcut"])
        self.tree.setRootIsDecorated(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.setAccessibleName("Commands and shortcuts")
        self.tree.setMinimumHeight(SIZE["row_h"] * 8)

        self.selected_name = QLabel("Select a command")
        self.selected_name.setObjectName("prefLabel")
        self.sequence = QKeySequenceEdit()
        if hasattr(self.sequence, "setMaximumSequenceLength"):
            self.sequence.setMaximumSequenceLength(1)
        if hasattr(self.sequence, "setClearButtonEnabled"):
            self.sequence.setClearButtonEnabled(True)
        self.sequence.setAccessibleName("New shortcut")
        self.sequence.setToolTip("Click here and press the keys. Esc leaves the field.")
        self.assign_button = QPushButton("Assign")
        self.assign_button.setToolTip("Give the selected command the keys you pressed")
        self.remove_button = QPushButton(icon("clear"), "Remove")
        self.remove_button.setToolTip("Leave the selected command without a shortcut")
        self.reset_button = QPushButton(icon("reset"), "Reset")
        self.reset_button.setToolTip("Give the selected command its default shortcut again")
        self.note = QLabel()
        self.note.setObjectName("prefNote")
        self.note.setWordWrap(True)
        import_button = QPushButton(icon("import"), "Import…")
        import_button.setToolTip("Load shortcuts saved from ForgeM (a .json keymap)")
        export_button = QPushButton(icon("export"), "Export…")
        export_button.setToolTip("Save your changed shortcuts to a .json keymap file")
        self.reset_all_button = QPushButton("Reset All Shortcuts")
        self.reset_all_button.setToolTip("Every command gets its default shortcut again (applied with Apply or OK)")

        top = QHBoxLayout()
        top.setSpacing(SPACE["md"])
        top.addWidget(self.search, 1)
        top.addWidget(self.matches)
        edit = QHBoxLayout()
        edit.setSpacing(SPACE["md"])
        edit.addWidget(self.sequence, 1)
        edit.addWidget(self.assign_button)
        edit.addWidget(self.remove_button)
        edit.addWidget(self.reset_button)
        files = QHBoxLayout()
        files.setSpacing(SPACE["md"])
        files.addWidget(import_button)
        files.addWidget(export_button)
        files.addStretch(1)
        files.addWidget(self.reset_all_button)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SPACE["md"])
        lay.addLayout(top)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.selected_name)
        lay.addLayout(edit)
        lay.addWidget(self.note)
        lay.addLayout(files)

        self.search.textChanged.connect(self.refresh)
        self.tree.currentItemChanged.connect(lambda *_: self._selected())
        self.sequence.keySequenceChanged.connect(lambda *_: self._check())
        self.assign_button.clicked.connect(self.assign)
        self.remove_button.clicked.connect(self.remove)
        self.reset_button.clicked.connect(self.reset)
        self.reset_all_button.clicked.connect(self.reset_all)
        import_button.clicked.connect(self.import_file)
        export_button.clicked.connect(self.export_file)
        self.refresh()

    # ................................................................ model
    def overrides(self) -> dict[str, str]:
        return self.registry.normalized(self.pending)

    def set_overrides(self, overrides: dict) -> None:
        self.pending = dict(overrides)
        self.refresh()
        self.changed.emit()

    def _mapping(self) -> dict[str, list[QKeySequence]]:
        return self.registry.effective(self.overrides())

    def current_id(self) -> str:
        item = self.tree.currentItem()
        return item.data(0, Qt.UserRole) or "" if item is not None else ""

    # ................................................................ view
    def refresh(self, *_args) -> None:
        keep = self.current_id()
        mapping = self._mapping()
        words = self.search.text().casefold().split()
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        shown = 0
        for key, command in self.registry.commands.items():
            keys = ", ".join(seq.toString(QKeySequence.NativeText) for seq in mapping[key])
            portable = " ".join(seq.toString(QKeySequence.PortableText) for seq in mapping[key])
            haystack = (command.category + " " + self.registry.name(key) + " " + command.description + " "
                        + keys + " " + portable + " " + key).casefold()
            if not all(word in haystack for word in words):
                continue
            group = groups.get(command.category)
            if group is None:
                group = groups[command.category] = QTreeWidgetItem([command.category, ""])
                group.setFlags(Qt.ItemIsEnabled)
                font = group.font(0)
                font.setWeight(QFont.DemiBold)
                group.setFont(0, font)
                self.tree.addTopLevelItem(group)
            item = QTreeWidgetItem([self.registry.name(key), keys])
            item.setIcon(0, command.action.icon())
            item.setData(0, Qt.UserRole, key)
            item.setToolTip(0, command.description)
            changed = key in self.overrides()
            if changed:
                font = item.font(1)
                font.setWeight(QFont.DemiBold)
                item.setFont(1, font)
                default = self.registry.default_text(key) or "none"
                item.setToolTip(1, f"Changed by you. Default: {default}")
            group.addChild(item)
            shown += 1
            if key == keep:
                self.tree.setCurrentItem(item)
        self.tree.expandAll()
        self.tree.setUpdatesEnabled(True)
        total = len(self.registry.commands)
        changed = len(self.overrides())
        self.matches.setText(f"{shown} of {total} commands" if words else
                             f"{total} commands" + (f" · {changed} changed" if changed else ""))
        self.reset_all_button.setEnabled(bool(changed))
        if self.tree.currentItem() is None or not self.current_id():
            first = next((groups[g].child(0) for g in groups if groups[g].childCount()), None)
            if first is not None:
                self.tree.setCurrentItem(first)
        self._selected()

    def _selected(self) -> None:
        key = self.current_id()
        has = bool(key)
        for widget in (self.sequence, self.assign_button, self.remove_button, self.reset_button):
            widget.setEnabled(has)
        if not has:
            self.selected_name.setText("Select a command")
            self.sequence.clear()
            self.note.setText("")
            return
        command = self.registry.commands[key]
        self.selected_name.setText(f"{command.category} › {self.registry.name(key)}")
        current = self._mapping()[key]
        self.sequence.blockSignals(True)
        self.sequence.setKeySequence(current[0] if current else QKeySequence())
        self.sequence.blockSignals(False)
        self.remove_button.setEnabled(bool(current))
        self.reset_button.setEnabled(key in self.overrides())
        self._check()

    def _check(self) -> None:
        """Say what the keys in the field would do before anything is assigned."""
        key = self.current_id()
        if not key:
            return
        seq = self.sequence.keySequence()
        current = self._mapping()[key]
        same = bool(current) and not seq.isEmpty() and current[0] == seq
        self.assign_button.setEnabled(not seq.isEmpty() and not same)
        others = self.registry.conflicts_in(self._mapping(), key, seq)
        default = self.registry.default_text(key) or "none"
        if others:
            names = ", ".join(self.registry.name(o) for o in others)
            self.note.setText(f"{seq.toString(QKeySequence.NativeText)} is used by {names}. "
                              "Assigning moves it to this command.")
            set_state(self.note, "tone", "warning")
        else:
            scope = ("Works while a source editor has focus." if self.registry.commands[key].action.property(
                "editorScoped") else "Works anywhere in the main window.")
            self.note.setText(f"{scope} Default: {default}.")
            set_state(self.note, "tone", "")

    # ................................................................ edits
    def assign(self) -> bool:
        key = self.current_id()
        seq = self.sequence.keySequence()
        if not key or seq.isEmpty():
            return False
        others = self.registry.conflicts_in(self._mapping(), key, seq)
        if others:
            names = ", ".join(self.registry.name(o) for o in others)
            if not message.confirm(self, f"Move {seq.toString(QKeySequence.NativeText)} here?",
                                   f"It is assigned to {names}. That command will have no shortcut.",
                                   action="Move Shortcut", window_title="Keyboard Shortcuts"):
                return False
            for other in others:
                self.pending[other] = ""
        self.pending[key] = seq.toString(QKeySequence.PortableText)
        self._edited()
        return True

    def remove(self) -> None:
        if key := self.current_id():
            self.pending[key] = ""
            self._edited()

    def reset(self) -> None:
        if key := self.current_id():
            self.pending.pop(key, None)
            # A key the default needs may have been given to another command meanwhile.
            for seq in self.registry.defaults[key]:
                for other in self.registry.conflicts_in(self._mapping(), key, seq):
                    self.pending[other] = ""
            self._edited()

    def reset_all(self) -> None:
        self.pending = {}
        self._edited()

    def _edited(self) -> None:
        self.pending = self.overrides()
        self.refresh()
        self.changed.emit()

    # ................................................................ files
    def keymap_document(self) -> dict:
        return {"forgem-keymap": KEYMAP_FORMAT, "shortcuts": self.overrides()}

    def load_document(self, data) -> list[str]:
        """Stage a keymap file's shortcuts.  Returns notes about what was skipped; raises
        ``ValueError`` (and stages nothing) when the file is not a keymap or has conflicts."""
        if not isinstance(data, dict) or data.get("forgem-keymap") != KEYMAP_FORMAT \
                or not isinstance(data.get("shortcuts"), dict):
            raise ValueError("This is not a ForgeM keymap file.")
        shortcuts = data["shortcuts"]
        notes = [f"Unknown command skipped: {key}" for key in shortcuts if key not in self.registry.commands]
        notes += [f"Unreadable shortcut skipped for {self.registry.name(key)}: {text!r}"
                  for key, text in shortcuts.items() if key in self.registry.commands
                  and (not isinstance(text, str) or (text and QKeySequence.fromString(
                      text, QKeySequence.PortableText).isEmpty()))]
        problems = self.registry.validate_keymap(shortcuts)
        if problems:
            raise ValueError("Two commands would share a shortcut: " + "; ".join(problems))
        self.set_overrides(self.registry.normalized(shortcuts))
        return notes

    def import_file(self) -> None:
        import json
        path, _ = QFileDialog.getOpenFileName(self, "Import Keymap", "", "ForgeM keymap (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                notes = self.load_document(json.load(fh))
        except (OSError, ValueError) as exc:
            message.warning(self, "Keymap not imported", str(exc), window_title="Keyboard Shortcuts")
            return
        if notes:
            message.info(self, "Keymap imported with notes", "Press Apply or OK to use it.", "\n".join(notes),
                         window_title="Keyboard Shortcuts")

    def export_file(self) -> None:
        import json
        path, _ = QFileDialog.getSaveFileName(self, "Export Keymap", "forgem-keymap.json", "ForgeM keymap (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self.keymap_document(), fh, indent=2)
        except OSError as exc:
            message.warning(self, "Keymap not exported", str(exc), window_title="Keyboard Shortcuts")
