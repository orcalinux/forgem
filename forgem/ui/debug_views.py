"""Debug panels: CPU registers, call stack, locals/watch, memory and peripherals.

Every view has the same small interface used by the main window:

* ``set_session(session or None)`` - a :class:`~forgem.ui.debug_session.DebugSession`
  starts or ends;
* ``refresh()`` - the target halted, fetch fresh values.

Views send their GDB requests through ``session.mi`` (a
:class:`~forgem.engines.debugger.CheckedDebugger`) and fill themselves from the
callbacks, so a slow answer never blocks the UI.  Each request is checked against
the session's debugger catalog when it is made; a refused one is never sent and
its callback receives an MI error naming the reason, shown like any GDB error.
"""

from __future__ import annotations

import os
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QStyle, QStyleOptionViewItem, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QMenu, QPlainTextEdit, QPushButton, QSpinBox, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.debug.gdb_controller import (frames_from, memory_from, register_names_from, register_values_from,
                                         variables_from)
from forgem.debug.mi_parser import MiRecord
from forgem.svd.parser import Device as SvdDevice
from forgem.svd.parser import Peripheral, Register, decode_fields, parse_svd_file, safe_register_read
from forgem.ui.health_model import LatestLoad
from forgem.ui import message, themes
from forgem.ui.editor import editor_font
from forgem.ui.design import SPACE
from forgem.ui.icons import icon
from forgem.ui.layouts import ControlFlowLayout, control_group
from forgem.ui.widgets import (SECTION_HINT_ROLE, SECTION_ROLE, ElidedLabel, EmptyState, FittedLineEdit, RowDelegate,
                              SectionRowDelegate, flat_tree, icon_button)

CORE_REGS = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12",
             "sp", "lr", "pc", "xpsr"]


def _tree(headers: list[str]) -> QTreeWidget:
    return flat_tree(headers)


def _mono(item: QTreeWidgetItem, col: int) -> None:
    """Technical values (hex, addresses, numbers) use the code font so digits line up."""
    item.setFont(col, editor_font(size=9))


CHANGED_ROLE = Qt.UserRole + 5   # this cell shows a value that changed since the last halt
HINT_ROLE = Qt.UserRole + 6      # this cell is a muted hint ("not debugging")
READ_GLOBALS_LIMIT = 32          # globals the user read stay read across halts (bounded GDB traffic)


def _mark_changed(item: QTreeWidgetItem, col: int, changed: bool) -> None:
    """Values that changed since the last halt: the 'changed' colour and bold."""
    t = themes.current()
    item.setData(col, CHANGED_ROLE, changed)
    item.setData(col, HINT_ROLE, None)
    item.setForeground(col, QColor(t.p.changed if changed else t.text))
    f = item.font(col)
    f.setBold(changed)
    item.setFont(col, f)


def retheme_tree(tree: QTreeWidget) -> None:
    """Recolour cells whose colour means something (changed values, hints) after a theme switch."""
    t = themes.current()

    def walk(item: QTreeWidgetItem) -> None:
        for col in range(tree.columnCount()):
            changed = item.data(col, CHANGED_ROLE)
            if changed is not None:
                item.setForeground(col, QColor(t.p.changed if changed else t.text))
            elif item.data(col, HINT_ROLE):
                item.setForeground(col, QColor(t.muted_text))
        for i in range(item.childCount()):
            walk(item.child(i))

    for i in range(tree.topLevelItemCount()):
        walk(tree.topLevelItem(i))


class _DebugView(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.session = None
        self._request_generation = 0

    def retheme(self) -> None:
        tree = getattr(self, "tree", None)
        if tree is not None:
            retheme_tree(tree)

    def set_session(self, session) -> None:
        self._request_generation += 1
        self.session = session
        self.on_session_changed()

    def execution_state_changed(self, state: str) -> None:
        self._request_generation += 1
        tree = getattr(self, "tree", None)
        if tree is not None:
            tree.setToolTip("Cached values from the last halt; halt again to refresh." if state == "running"
                            else "Values are acquired while the target is halted.")

    def on_session_changed(self) -> None:
        pass

    @property
    def halted(self) -> bool:
        return bool(self.session and self.session.state == "stopped")

    def refresh(self) -> None:
        pass

    def _request(self, method, callback, *arguments) -> None:
        session = self.session
        generation = self._request_generation
        if not self.halted:
            return
        def delivered(record):
            if self.session is session and self.halted and generation == self._request_generation:
                callback(record)
        getattr(session.mi, method)(*arguments, delivered)


# ------------------------------------------------------------- registers
class RegistersView(_DebugView):
    """Core registers with changed values highlighted and xPSR decoded."""

    watchRequested = Signal(str)
    memoryRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = _tree(["Register", "Value"])
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.names: list[str] = []
        self.values: dict[str, str] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.tree)
        self._build_placeholder()

    def _build_placeholder(self) -> None:
        self.tree.clear()
        core = QTreeWidgetItem(["Core", ""])
        for r in CORE_REGS:
            it = QTreeWidgetItem([r, "—"])
            _mono(it, 1)
            core.addChild(it)
        self.tree.addTopLevelItem(core)
        core.setExpanded(True)

    def _menu(self, position) -> None:
        item = self.tree.itemAt(position)
        if not item or item.text(0) not in self.names:
            return
        menu = QMenu(self)
        menu.addAction(icon("plus"), "Add to Watch", lambda: self.watchRequested.emit("$" + item.text(0)))
        memory = menu.addAction(icon("chip"), "Inspect Memory",
                                lambda: self.memoryRequested.emit("$" + item.text(0)))
        memory.setEnabled(self.halted)
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def on_session_changed(self) -> None:
        self.names = []
        if not self.session:
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                for j in range(top.childCount()):
                    top.child(j).setForeground(1, QColor(themes.current().dim_text))

    def refresh(self) -> None:
        if not self.halted:
            return
        if not self.names:
            self._request("register_names", self._got_names)
        else:
            self._request("register_values", self._got_values)

    def _got_names(self, rec: MiRecord) -> None:
        if rec.is_error:
            self._show_unavailable(rec.error_message)
            return
        self.names = register_names_from(rec)
        self._request("register_values", self._got_values)

    def _show_unavailable(self, reason: str) -> None:
        """Keep the register names visible and say why no values were read."""
        self._build_placeholder()
        core = self.tree.topLevelItem(0)
        core.setText(1, "unavailable")
        core.setToolTip(1, reason)
        core.setForeground(1, QColor(themes.current().dim_text))

    def _got_values(self, rec: MiRecord) -> None:
        if rec.is_error:
            self._show_unavailable(rec.error_message)
            return
        vals = register_values_from(rec)
        new = {self.names[i]: v for i, v in vals.items() if i < len(self.names) and self.names[i]}
        expanded = {self.tree.topLevelItem(i).text(0): self.tree.topLevelItem(i).isExpanded()
                    for i in range(self.tree.topLevelItemCount())}
        self.tree.clear()
        core = QTreeWidgetItem(["Core", ""])
        system = QTreeWidgetItem(["System", ""])
        fpu = QTreeWidgetItem(["FPU", ""])
        for name, value in new.items():
            it = QTreeWidgetItem([name, value])
            _mono(it, 1)
            _mark_changed(it, 1, name in self.values and self.values[name] != value)
            if name.lower() in CORE_REGS:
                core.addChild(it)
                if name.lower() == "xpsr":
                    self._decode_xpsr(it, value)
            elif re.fullmatch(r"[sd]\d+|fpscr", name.lower()):
                fpu.addChild(it)
            else:
                system.addChild(it)
        for top in (core, system, fpu):
            if top.childCount():
                self.tree.addTopLevelItem(top)
                top.setExpanded(expanded.get(top.text(0), top is core))
        self.values = new

    @staticmethod
    def _decode_xpsr(item: QTreeWidgetItem, value: str) -> None:
        try:
            v = int(value, 0)
        except ValueError:
            return
        for name, bit in (("N", 31), ("Z", 30), ("C", 29), ("V", 28), ("Q", 27), ("T", 24)):
            item.addChild(QTreeWidgetItem([name, str((v >> bit) & 1)]))
        isr = v & 0x1FF
        label = {0: "Thread mode", 2: "NMI", 3: "HardFault", 11: "SVCall", 14: "PendSV", 15: "SysTick"}.get(
            isr, f"IRQ {isr - 16}" if isr >= 16 else f"exception {isr}")
        item.addChild(QTreeWidgetItem(["ISR", f"{isr} ({label})"]))


# ------------------------------------------------------------ call stack
NO_STACK = "Start debugging and halt the program to see which functions led to the current line."


class CallStackView(_DebugView):
    frameActivated = Signal(int, str, int)  # level, file, line
    frameSelected = Signal(int, str, int, object)  # level, file, line, raw MI frame

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = _tree(["#", "Function", "Location", "Address"])
        self.tree.setRootIsDecorated(False)
        self.tree.itemDoubleClicked.connect(self._activated)
        self.tree.currentItemChanged.connect(self._current_changed)
        self.frames: list[dict] = []
        self._populating = False
        self.empty = EmptyState(self.tree, "No call stack", NO_STACK)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.tree)

    def on_session_changed(self) -> None:
        if not self.session:
            self.tree.clear()
            self.empty.set_message("No call stack", NO_STACK)
            self.empty.show()
        else:
            self.empty.set_message("Running", "The call stack appears when the program halts "
                                   "(a breakpoint, a step or Halt).")

    def refresh(self) -> None:
        if self.halted:
            self._request("list_frames", self._got)

    def _got(self, rec: MiRecord) -> None:
        self.tree.clear()
        if rec.is_error:
            self.frames = []
            self.empty.set_message("Call stack unavailable", rec.error_message)
            self.empty.show()
            return
        raw = [f for f in rec.results.get("stack", []) if isinstance(f, dict)]
        frames = frames_from(rec)
        self.frames = raw
        self.empty.setVisible(not frames)
        if not frames:
            self.empty.set_message("No frames", "GDB returned no call stack here.")
        self._populating = True
        for f, d in zip(frames, raw):
            it = QTreeWidgetItem([str(f.level), f.function, os.path.basename(f.location), f.address])
            _mono(it, 3)
            it.setData(0, Qt.UserRole, (f.level, f.fullname or f.file, f.line))
            it.setToolTip(2, f.fullname or f.location)
            it.setData(0, Qt.UserRole + 1, d)
            self.tree.addTopLevelItem(it)
        self._populating = False
        if frames:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def _current_changed(self, current, _previous) -> None:
        if not self._populating and current is not None:
            self._emit(current)

    def _emit(self, item: QTreeWidgetItem) -> None:
        if item is None:
            return
        level, file, line = item.data(0, Qt.UserRole)
        self.frameSelected.emit(level, file, line, item.data(0, Qt.UserRole + 1) or {})

    def _activated(self, item: QTreeWidgetItem, _col: int) -> None:
        level, file, line = item.data(0, Qt.UserRole)
        self.frameActivated.emit(level, file, line)


# --------------------------------------------------------- variables inspector
EXPR_ROLE = Qt.UserRole + 7      # the GDB expression a row displays
KIND_ROLE = Qt.UserRole + 8      # ok / optimized / out_of_scope / unavailable / error
NATURAL_ROLE = Qt.UserRole + 9   # the value as GDB printed it (before display formatting)
FORMAT_ROLE = Qt.UserRole + 10   # natural / decimal / hex / binary for this row
BUILT_ROLE = Qt.UserRole + 11    # children of this row were already fetched
ADDR_ROLE = Qt.UserRole + 12     # address of the object, when GDB reported one
TYPE_ROLE = Qt.UserRole + 13

FORMAT_LABELS = (("natural", "Natural"), ("decimal", "Decimal"), ("hex", "Hexadecimal"), ("binary", "Binary"))


def _group(tree: QTreeWidget, title: str) -> QTreeWidgetItem:
    """A section header row: spans the whole width so its note is never squeezed into one column."""
    item = QTreeWidgetItem([title, "", ""])
    f = item.font(0)
    f.setBold(True)
    item.setFont(0, f)
    item.setData(0, SECTION_ROLE, True)
    tree.addTopLevelItem(item)
    item.setFirstColumnSpanned(True)
    item.setExpanded(True)
    return item


class WatchView(_DebugView):
    """Variables of the selected frame plus user watch expressions.

    Groups: Autos, Function arguments, Locals, Watch expressions and Globals &
    Statics (read from the ELF symbol table and evaluated lazily).  Rows carry
    their GDB expression so structures and arrays can be expanded on demand
    through variable objects.
    """

    plotRequested = Signal(str)
    memoryRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = _tree(["Name", "Value", "Type", "Scope"])
        self.tree.setItemDelegate(SectionRowDelegate(self.tree))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemExpanded.connect(self._expanded)
        self.tree.itemCollapsed.connect(self._collapsed)
        self.tree.currentItemChanged.connect(self._current_value_changed)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(72)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tree.setColumnWidth(0, 145)
        self._fit_value_column()
        self._built: set[str] = set()
        self._expanded_exprs: set[str] = set()
        self._formats: dict[str, str] = {}
        self._var_seq = 0
        self._variable_reads = {}
        self._source_cache = None
        self.autos_item = _group(self.tree, "Autos")
        self.args_item = _group(self.tree, "Arguments")
        self.locals_item = _group(self.tree, "Locals")
        self.watch_item = _group(self.tree, "Watch")
        self.globals_item = _group(self.tree, "Globals & Statics")
        self.globals_item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        self.globals_item.setExpanded(False)
        self.watches: list[str] = []
        self.frame_info: dict = {}
        self._entries: list = []
        self._elf_snapshot = None
        self._catalogue_loaded = False
        self._frame_pending = False
        self._previous_values: dict[tuple[str, str], str] = {}
        self._read_globals: dict[str, None] = {}
        self.elf_provider = None
        self._hint_group(self.autos_item, "current statement · halt to inspect")
        self._hint_group(self.args_item, "not debugging")
        self._hint_group(self.locals_item, "not debugging")
        self._hint_group(self.watch_item, "add one below")
        self._hint_group(self.globals_item, "collapsed · open to list")

        self.frame_label = QLabel("")
        self.frame_label.setObjectName("variableFrame")
        self.frame_label.setProperty("role", "secondary")
        self.frame_label.setWordWrap(True)
        self.frame_label.setContentsMargins(SPACE["md"], SPACE["xs"], SPACE["md"], SPACE["xs"])

        self.expr_edit = QLineEdit(placeholderText="Watch an expression: g_ticks, buf[3], *ptr")
        self.expr_edit.setClearButtonEnabled(True)
        self.expr_edit.returnPressed.connect(self._add_from_edit)
        add = icon_button("plus", "Add watch expression")
        add.clicked.connect(self._add_from_edit)
        self.clear_watches = icon_button("clear", "Remove all watch expressions")
        self.clear_watches.clicked.connect(lambda: self.set_watches([]))
        self.filter_edit = QLineEdit(placeholderText="Filter globals and statics")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setAccessibleName("Find global and static variables")
        self.filter_edit.setToolTip("Search symbol names or source files. Typing opens Globals & Statics; select a symbol to read it.")
        self.filter_edit.textChanged.connect(self._filter_globals)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.frame_label)
        lay.addWidget(self.tree, 1)
        rows = QWidget()
        rows.setObjectName("panelBar")
        rl = QHBoxLayout(rows)
        rl.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        rl.setSpacing(SPACE["sm"])
        rl.addWidget(self.filter_edit, 1)
        lay.addWidget(rows)
        bar = QWidget()
        bar.setObjectName("panelBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["md"])
        bl.setSpacing(SPACE["sm"])
        bl.addWidget(self.expr_edit, 1)
        bl.addWidget(add)
        bl.addWidget(self.clear_watches)
        lay.addWidget(bar)
        self._sync_header()

    # ------------------------------------------------------------ messages
    @staticmethod
    def _hint_group(item: QTreeWidgetItem, text: str) -> None:
        """A muted note after a section title (Arguments / Locals / Watch / Globals).

        Column 1 keeps the text as data; :class:`SectionRowDelegate` paints it
        across the spanned header row."""
        item.setText(1, text)
        item.setToolTip(1, text)
        item.setData(0, SECTION_HINT_ROLE, text)
        item.setToolTip(0, f"{item.text(0)} — {text}" if text else "")
        item.setData(1, HINT_ROLE, bool(text))
        f = item.font(1)
        f.setItalic(False)
        item.setFont(1, f)
        item.setForeground(1, QColor(themes.current().muted_text if text else themes.current().text))

    def _sync_header(self) -> None:
        from forgem.debug.variables import frame_line
        if not self.session:
            self.frame_label.setText("No debug session")
            self.frame_label.setToolTip("Locals and arguments appear automatically when the target halts.")
        elif not self.halted:
            self.frame_label.setText("Target running — values below are cached from the last halt")
        else:
            text = frame_line(self.frame_info) or "Halted — no frame reported"
            self.frame_label.setText(text)

    def set_frame(self, frame: dict, force: bool = False) -> None:
        """The call stack selected a frame: re-read variables for that scope."""
        if frame == self.frame_info and not force:
            return
        self._request_generation += 1
        self.frame_info = dict(frame or {})
        self.args_item.takeChildren()
        self.locals_item.takeChildren()
        self.autos_item.takeChildren()
        self._variable_reads.clear()
        self._frame_pending = False
        self._sync_header()
        if not self.halted or not self.frame_info:
            return
        session, generation = self.session, self._request_generation
        self._frame_pending = True
        for group in (self.autos_item, self.args_item, self.locals_item):
            self._hint_group(group, "selecting frame…")

        def selected(record):
            if self.session is not session or generation != self._request_generation or not self.halted:
                return
            self._frame_pending = False
            if record.is_error:
                for group in (self.autos_item, self.args_item, self.locals_item):
                    self._hint_group(group, "frame unavailable")
                    group.setToolTip(1, record.error_message)
                return
            self.refresh()

        session.mi.select_frame(int(self.frame_info.get("level", 0)), selected)

    def on_session_changed(self) -> None:
        self.frame_info = {}
        self._catalogue_loaded = False
        self._frame_pending = False
        self._previous_values.clear()
        self._entries = []
        self._elf_snapshot = None
        self._built.clear()
        self._expanded_exprs.clear()
        self._variable_reads.clear()
        self._read_globals.clear()
        self.autos_item.takeChildren()
        self.args_item.takeChildren()
        self.locals_item.takeChildren()
        self.globals_item.takeChildren()
        self._rebuild_watch_items()
        for index in range(self.watch_item.childCount()):
            item = self.watch_item.child(index)
            item.setText(1, "read when halted" if self.session else "not debugging")
        if not self.session:
            self._hint_group(self.autos_item, "not debugging")
            for group, hint in ((self.args_item, "not debugging"), (self.locals_item, "not debugging"),
                                (self.globals_item, "collapsed · open to list")):
                self._hint_group(group, hint)
        else:
            self._hint_group(self.autos_item, "read when halted")
            self._hint_group(self.args_item, "read when halted")
            self._hint_group(self.locals_item, "read when halted")
            self._hint_group(self.globals_item, "collapsed · open to list")
        self._sync_header()

    def execution_state_changed(self, state: str) -> None:
        super().execution_state_changed(state)
        self._variable_reads.clear()
        self._frame_pending = False
        if state == "running":
            for group in (self.autos_item, self.args_item, self.locals_item):
                self._hint_group(group, "cached · last halt" if group.childCount() else "no values · target running")
            if self.watches:
                self._hint_group(self.watch_item, "cached · last halt")
            if self.globals_item.childCount():
                self._hint_group(self.globals_item, "cached · last halt")
        self._sync_header()

    def set_watches(self, exprs: list[str]) -> None:
        self.watches = list(exprs)
        self._rebuild_watch_items()
        if self.halted:
            self.refresh()

    def _rebuild_watch_items(self) -> None:
        self.watch_item.takeChildren()
        self._built.discard("")
        self._hint_group(self.watch_item, "" if self.watches else "add one below")
        for e in self.watches:
            it = self._value_item(self.watch_item, e, e, "", "—", "", "", "ok")
            self._apply_format(it)
            if not self.halted:
                it.setText(1, "read when halted" if self.session else "not debugging")
                it.setToolTip(1, it.text(1))
        self.watch_item.setExpanded(True)

    def _menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        expression = (item.data(0, EXPR_ROLE) or item.text(0)) if item else ""
        top = item.parent() if item else None
        value_row = bool(item and item.data(0, EXPR_ROLE))
        if top is self.watch_item:
            menu.addAction(icon("edit"), "Edit watch…", lambda: self._edit_watch(item))
            menu.addAction(icon("close"), "Remove watch", lambda: self._remove(expression))
        if value_row:
            menu.addAction(icon("plus"), "Add to Watch",
                           lambda: (self.expr_edit.setText(expression), self._add_from_edit()))
            menu.addAction(icon("analyzer"), "Add to Logic Analyzer", lambda: self.plotRequested.emit(expression))
            memory = menu.addAction(icon("chip"), "Inspect Memory",
                                    lambda: self.memoryRequested.emit(f"&({expression})"))
            memory.setEnabled(self.halted)
            menu.addSeparator()
            fmt = menu.addMenu(icon("settings"), "Display format")
            current = (item.data(1, FORMAT_ROLE) or "natural") if item else "natural"
            for mode, label in FORMAT_LABELS:
                act = fmt.addAction(label, lambda m=mode: self._set_format(item, m))
                act.setCheckable(True)
                act.setChecked(mode == current)
            menu.addSeparator()
            menu.addAction(icon("copy"), "Copy name", lambda: self._copy(expression))
            menu.addAction(icon("copy"), "Copy value", lambda: self._copy(self._natural(item)))
        if value_row and top is self.globals_item:
            read = menu.addAction(icon("refresh"), "Read value", lambda: self._evaluate_global(item))
            read.setEnabled(self.halted)
        menu.addSeparator()
        clear = menu.addAction(icon("clear"), "Remove all watches", lambda: self.set_watches([]))
        clear.setEnabled(bool(self.watches))
        menu.exec(self.tree.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _remove(self, expr: str) -> None:
        self.watches = [w for w in self.watches if w != expr]
        self._rebuild_watch_items()

    def _edit_watch(self, item: QTreeWidgetItem) -> None:
        old = item.data(0, EXPR_ROLE) or item.text(0)
        text, ok = QInputDialog.getText(self, "Edit watch expression", "Expression:", QLineEdit.Normal, old)
        text = text.strip()
        if not ok or not text or text == old or text in self.watches:
            return
        self.watches[self.watches.index(old)] = text
        self._rebuild_watch_items()
        self.refresh()

    def _set_format(self, item: QTreeWidgetItem, mode: str) -> None:
        self._formats[item.data(0, EXPR_ROLE) or ""] = mode
        item.setData(1, FORMAT_ROLE, mode)
        self._apply_format(item)

    def _copy(self, text: str) -> None:
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(text)

    def _add_from_edit(self) -> None:
        e = self.expr_edit.text().strip()
        if e and e not in self.watches:
            self.watches.append(e)
            self._rebuild_watch_items()
            if self.halted:
                self.refresh()
        self.expr_edit.clear()

    # -------------------------------------------------------- item factory
    def _value_item(self, parent: QTreeWidgetItem, name: str, expression: str, type_name: str,
                    value: str, address: str, natural: str, kind: str) -> QTreeWidgetItem:
        from forgem.debug.variables import OK, display
        it = QTreeWidgetItem([name, display(value, kind) if kind != OK else (natural or value),
                              type_name or ""])
        it.setData(0, EXPR_ROLE, expression)
        it.setData(0, KIND_ROLE, kind)
        it.setData(1, NATURAL_ROLE, natural if natural else value)
        it.setData(1, FORMAT_ROLE, self._formats.get(expression, "natural"))
        it.setData(1, ADDR_ROLE, address)
        it.setData(2, TYPE_ROLE, type_name)
        scope = {id(self.args_item): "argument", id(self.locals_item): "local",
                 id(self.watch_item): "watch"}.get(id(parent), parent.text(3))
        it.setText(3, scope)
        it.setToolTip(3, scope)
        _mono(it, 1)
        t = themes.current()
        if kind != OK:
            it.setForeground(1, QColor(t.muted_text))
        it.setToolTip(0, expression)
        it.setToolTip(1, display(value, kind) if kind != OK else (natural or value))
        if type_name:
            it.setToolTip(2, type_name)
        parent.addChild(it)
        return it

    @staticmethod
    def _natural(it: QTreeWidgetItem) -> str:
        return it.data(1, NATURAL_ROLE) or it.text(1)

    def _apply_format(self, it: QTreeWidgetItem) -> None:
        from forgem.debug.variables import format_value
        kind = it.data(0, KIND_ROLE) or "ok"
        mode = it.data(1, FORMAT_ROLE) or "natural"
        it.setText(1, format_value(self._natural(it), it.text(2), mode, kind))
        it.setToolTip(1, it.text(1))

    # ------------------------------------------------------------- refresh
    def refresh(self) -> None:
        if not self.halted or self._frame_pending:
            return
        # Every refresh starts a new generation: an answer for an older refresh
        # (or an older frame) can never land in the tree.
        self._request_generation += 1
        self._variable_reads.clear()
        self._sync_header()
        self._built.clear()
        if not self.frame_info:
            self._request("list_frames", self._got_frame_first)
            return
        pending = 0
        if self.autos_item.isExpanded() or self.locals_item.isExpanded() or self.args_item.isExpanded():
            pending += 1
            self._request("list_variables", self._got_locals)
        if self.watch_item.isExpanded():
            for index in range(self.watch_item.childCount()):
                item = self.watch_item.child(index)
                pending += 1
                self._varobj(item.data(0, EXPR_ROLE) or item.text(0),
                             item.data(0, EXPR_ROLE) or item.text(0),
                             lambda rec, obj, children, row=item: self._got_watch(row, rec, obj, children))
        if self.globals_item.isExpanded():
            self._show_globals()
        if not pending:
            self._sync_header()

    def _got_frame_first(self, rec: MiRecord) -> None:
        stack = [f for f in rec.results.get("stack", []) if isinstance(f, dict)]
        if stack:
            self.set_frame(stack[0])
        else:
            for group in (self.autos_item, self.args_item, self.locals_item):
                group.takeChildren()
                self._hint_group(group, "frame request failed" if rec.is_error else "no stack frame selected")
                group.setToolTip(1, rec.error_message if rec.is_error else "GDB returned no stack frames.")

    def _got_locals(self, rec: MiRecord) -> None:
        from forgem.debug.gdb_controller import variables_from
        from forgem.debug.variables import OK, classify, locals_reason
        if rec.is_error:
            for group in (self.autos_item, self.args_item, self.locals_item):
                group.takeChildren()
                self._hint_group(group, "could not read variables")
                group.setToolTip(1, rec.error_message)
            return
        args, locals_ = [], []
        for v in variables_from(rec):
            (args if v.is_arg else locals_).append(v)
        self.args_item.takeChildren()
        self.locals_item.takeChildren()
        for v in args:
            kind = classify(v.value)
            it = self._value_item(self.args_item, v.name, v.name, v.type, v.value, "", v.value, kind)
            self._track_value(it)
        for v in locals_:
            kind = classify(v.value)
            it = self._value_item(self.locals_item, v.name, v.name, v.type, v.value, "", v.value, kind)
            self._track_value(it)
            if kind == OK and "*" in (v.type or ""):
                it.setToolTip(1, "Pointer — expand to see the pointee, if it is readable")
        self._hint_group(self.args_item, "" if args else (
            ("no arguments in this frame" if self.frame_info.get("file") or self.frame_info.get("fullname")
             else locals_reason(self.frame_info, 0, self.halted, bool(self.session)))))
        reason = locals_reason(self.frame_info, len(locals_), self.halted, bool(self.session))
        self._hint_group(self.locals_item, reason)
        for group in (self.args_item, self.locals_item):
            group.setExpanded(True)
        for group in (self.args_item, self.locals_item):
            for index in range(group.childCount()):
                it = group.child(index)
                if it.data(0, KIND_ROLE) == OK:
                    self._probe_children(it, it.text(0))
        self._show_autos(variables_from(rec))

    def _show_autos(self, frame_variables) -> None:
        from forgem.debug.context_variables import MAX_SOURCE_BYTES, discover
        self.autos_item.takeChildren()
        if not self.autos_item.isExpanded():
            return
        path = self.frame_info.get("fullname") or self.frame_info.get("file") or ""
        source = ""
        source_hint = "source unavailable · use Watch or Globals"
        try:
            stat = os.stat(path)
            key = (path, stat.st_mtime_ns, stat.st_size)
            if stat.st_size <= MAX_SOURCE_BYTES:
                if self._source_cache is None or self._source_cache[0] != key:
                    with open(path, encoding="utf-8", errors="replace") as stream:
                        self._source_cache = (key, stream.read(MAX_SOURCE_BYTES))
                source = self._source_cache[1]
            else:
                source_hint = "source over 512 KiB · use Watch or Globals"
        except (OSError, ValueError):
            pass
        if not source:
            self._hint_group(self.autos_item, source_hint)
            return
        elf = self._ensure_catalogue()
        candidates = discover(source, self.frame_info, frame_variables, self._entries, elf)
        self._hint_group(self.autos_item, f"near line {self.frame_info.get('line', '?')}" if candidates
                         else "no verified variables near this line")
        local_rows = {group.child(index).data(0, EXPR_ROLE): group.child(index)
                      for group in (self.args_item, self.locals_item) for index in range(group.childCount())}
        for candidate in candidates:
            known = local_rows.get(candidate.expression)
            item = self._value_item(self.autos_item, candidate.name, candidate.expression,
                                    known.text(2) if known else "", self._natural(known) if known else "—",
                                    hex(candidate.address) if candidate.address is not None else "",
                                    "", known.data(0, KIND_ROLE) if known else "ok")
            item.setText(3, candidate.scope)
            item.setToolTip(3, candidate.scope + (f" · {candidate.file}" if candidate.file else ""))
            item.setToolTip(0, candidate.expression + "\n" + item.toolTip(3) +
                            (f"\n0x{candidate.address:08X}" if candidate.address is not None else ""))
            self._varobj(candidate.expression, candidate.name,
                         lambda answer, obj, children, row=item: self._got_watch(row, answer, obj, children))

    def _track_value(self, item: QTreeWidgetItem) -> None:
        key = (str(self.frame_info.get("level", 0)) + ":" + str(self.frame_info.get("func", "")),
               str(item.data(0, EXPR_ROLE)))
        value = self._natural(item)
        previous = self._previous_values.get(key)
        _mark_changed(item, 1, previous is not None and previous != value)
        self._previous_values[key] = value

    def _got_watch(self, it: QTreeWidgetItem, rec: MiRecord, obj, children: list) -> None:
        import shiboken6
        from forgem.debug.variables import OK, display
        if not shiboken6.isValid(it) or it.treeWidget() is not self.tree:
            return
        if rec.is_error or obj is None:
            message = (rec.error_message if rec.is_error else "") or (obj.value if obj else "") or "unavailable"
            from forgem.debug.variables import classify
            kind = classify(message)
            if kind == OK:
                kind = "error"
            it.setData(0, KIND_ROLE, kind)
            it.setText(1, display(message, kind))
            it.setForeground(1, QColor(themes.current().muted_text))
            it.setToolTip(1, message or "GDB could not evaluate this expression here")
            return
        old = it.data(1, NATURAL_ROLE) or it.text(1)
        it.setData(0, KIND_ROLE, obj.kind)
        it.setData(1, NATURAL_ROLE, obj.value)
        it.setData(1, ADDR_ROLE, obj.address)
        it.setData(2, TYPE_ROLE, obj.type)
        it.setText(2, obj.type or it.text(2))
        it.setToolTip(2, obj.type or it.text(2))
        it.takeChildren()
        it.setText(1, display(obj.value, obj.kind))
        self._apply_format(it)
        changed = old not in ("—", obj.value) and obj.kind == OK and bool(old)
        _mark_changed(it, 1, changed)
        if obj.expandable:
            it.setToolTip(1, obj.value + "\nExpand to read the members")
            self._add_children_placeholder(it)
            if it.isExpanded():
                self._load_children(it)
            elif it.data(0, EXPR_ROLE) in self._expanded_exprs:
                it.setExpanded(True)

    # ------------------------------------------------------ variable objects
    def _fit_value_column(self) -> None:
        """Wide enough for the longest placeholder in the current font; never narrower than 105."""
        metrics = self.tree.fontMetrics()
        widest = max(metrics.horizontalAdvance(text) for text in
                     ("select to read", "read when halted", "in function", "0x20000000"))
        self.tree.setColumnWidth(1, max(105, widest + 24))

    def changeEvent(self, event) -> None:
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.FontChange:
            self._fit_value_column()
        super().changeEvent(event)

    def _next_var(self) -> str:
        self._var_seq += 1
        return f"forgem_{self._var_seq}"

    def _varobj(self, expression: str, name: str, done, children: bool = False) -> None:
        key = (self._request_generation, expression, children)
        previous = self._variable_reads.get(key)
        if isinstance(previous, tuple):
            done(*previous)
            return
        if isinstance(previous, list):
            previous.append(done)
            return
        callbacks = [done]
        self._variable_reads[key] = callbacks

        def completed(record, obj, rows):
            if key[0] != self._request_generation:
                return
            if obj is None:
                self._variable_reads.pop(key, None)
            else:
                self._variable_reads[key] = (record, obj, rows)
            for callback in callbacks:
                callback(record, obj, rows)

        if not self._varobj_request(expression, name, completed, children):
            if self._variable_reads.get(key) is callbacks:
                self._variable_reads.pop(key, None)

    def _varobj_request(self, expression: str, name: str, done, children: bool = False) -> bool:
        """Create a variable object, read its children, delete it, then call ``done``.

        Returns False when nothing was sent (target running, no session, frame pending).
        """
        session = self.session
        generation = self._request_generation
        if not self.halted or session is None or self._frame_pending:
            return False
        from forgem.debug.variables import expression_issue
        issue = expression_issue(expression)
        if issue:
            done(MiRecord(kind="result", cls="error", results={"msg": issue}), None, [])
            return True
        var = self._next_var()
        frame = None      # -stack-select-frame already chose the frame; "*" is the honest token

        def delivered(rec: MiRecord) -> None:
            if self.session is not session or not self.halted or generation != self._request_generation:
                session.mi.var_delete(var)
                return
            obj = None
            if not rec.is_error:
                from forgem.debug.gdb_controller import var_object_from
                obj = var_object_from(rec.results, expression)
                if obj.kind == "ok":
                    from forgem.debug.variables import classify
                    obj.kind = classify(obj.value)
            if rec.is_error or obj is None:
                session.mi.var_delete(var)
                done(rec, None, [])
                return

            def finish(records):
                session.mi.var_delete(var)
                if self.session is session and self.halted and generation == self._request_generation:
                    done(rec, obj, records)

            def got_children(crec: MiRecord) -> None:
                if self.session is not session or not self.halted or generation != self._request_generation:
                    session.mi.var_delete(var)
                    return
                from forgem.debug.gdb_controller import var_child_records
                records = var_child_records(crec) if not crec.is_error else []
                if not records:
                    finish([])
                    return
                pending = len(records)

                def path_ready(child, answer):
                    nonlocal pending
                    child["path_expr"] = "" if answer.is_error else str(answer.results.get("path_expr", ""))
                    pending -= 1
                    if pending == 0:
                        finish(records)

                for child in records:
                    session.mi.var_path_expression(str(child["name"]),
                                                   lambda answer, row=child: path_ready(row, answer))

            if obj.expandable and children:
                session.mi.var_list_children(var, got_children, 0, 100)
            else:
                finish([])

        session.mi.var_create(expression, frame, var, delivered)
        return True

    def _probe_children(self, it: QTreeWidgetItem, expression: str) -> None:
        """Find out whether a locals/arguments row has members, to show the expand arrow."""
        if it.data(1, BUILT_ROLE):
            return
        it.setData(1, BUILT_ROLE, True)

        def got(rec: MiRecord, obj, children: list) -> None:
            import shiboken6
            if obj is None or not shiboken6.isValid(it) or it.treeWidget() is not self.tree:
                return
            it.setText(2, obj.type or it.text(2))
            it.setToolTip(2, obj.type or it.text(2))
            if obj.kind == "ok":
                it.setData(1, NATURAL_ROLE, obj.value)
                self._apply_format(it)
            if obj.expandable:
                self._add_children_placeholder(it)
                if it.isExpanded():
                    self._load_children(it)
                elif expression in self._expanded_exprs:
                    it.setExpanded(True)

        self._varobj(expression, expression, got)

    def _load_children(self, item: QTreeWidgetItem) -> None:
        if item.data(1, BUILT_ROLE) is not False:
            return
        item.setData(1, BUILT_ROLE, True)
        expression = item.data(0, EXPR_ROLE) or ""

        def got(record, obj, children):
            import shiboken6
            if not shiboken6.isValid(item) or item.treeWidget() is not self.tree:
                return
            if obj is not None:
                self._add_children(item, obj, children)
            else:
                item.setData(1, BUILT_ROLE, False)
                item.setToolTip(1, record.error_message or "Could not read the members. Collapse and expand to retry.")

        self._varobj(expression, expression, got, children=True)

    def _add_children(self, it: QTreeWidgetItem, obj, children: list) -> None:
        import shiboken6
        if not shiboken6.isValid(it) or not obj.expandable or it.childCount():
            return
        from forgem.debug.variables import OK, classify, display
        expression = it.data(0, EXPR_ROLE) or it.text(0)
        it.setData(1, BUILT_ROLE, True)
        for child in children:
            show = str(child.get("exp", ""))
            path = str(child.get("path_expr", ""))
            value = str(child.get("value", ""))
            kind = classify(value)
            cit = self._value_item(it, show, path, str(child.get("type", "")), value,
                                   str(child.get("addr", "")), value, kind)
            if path and child.get("numchild") not in (None, "0", 0):
                self._add_children_placeholder(cit)
        if obj.children > len(children):
            note = QTreeWidgetItem([f"First {len(children)} of {obj.children} members", "use an indexed Watch", ""])
            it.addChild(note)
        if expression in self._expanded_exprs:
            it.setExpanded(True)

    def _add_children_placeholder(self, it: QTreeWidgetItem) -> None:
        it.setData(1, BUILT_ROLE, False)
        it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)

    def _probe_grandchildren(self, parent: QTreeWidgetItem) -> None:
        for i in range(parent.childCount()):
            child = parent.child(i)
            if child.data(1, BUILT_ROLE) is False:
                self._load_children(child)

    def _expanded(self, it: QTreeWidgetItem) -> None:
        if it is getattr(self, "autos_item", None) and self.halted:
            self.refresh()
            return
        if it is getattr(self, "globals_item", None):
            self._show_globals()
            return
        expression = it.data(0, EXPR_ROLE) or ""
        if expression:
            self._expanded_exprs.add(expression)
        if it.parent() is not None and it.data(1, BUILT_ROLE) is False:
            self._load_children(it)

    def _collapsed(self, it: QTreeWidgetItem) -> None:
        expression = it.data(0, EXPR_ROLE) or ""
        self._expanded_exprs.discard(expression)

    # ---------------------------------------------------- globals & statics
    def _current_value_changed(self, current, _previous) -> None:
        if current is not None and current.parent() is self.globals_item and self.halted:
            expression = current.data(0, EXPR_ROLE)
            if expression:
                self._read_globals[expression] = None      # newest last; re-read at every halt
                while len(self._read_globals) > READ_GLOBALS_LIMIT:
                    self._read_globals.pop(next(iter(self._read_globals)))
            self._evaluate_global(current)

    def _ensure_catalogue(self):
        from forgem.debug.variables import catalogue
        if not self._catalogue_loaded:
            try:
                self._elf_snapshot = self.elf_provider() if self.elf_provider is not None else None
            except Exception:
                self._elf_snapshot = None
            self._entries = catalogue(self._elf_snapshot)
            self._catalogue_loaded = True
        return self._elf_snapshot

    def _filter_globals(self, _text: str) -> None:
        if not self.globals_item.isExpanded():
            self.globals_item.setExpanded(True)
        else:
            self._show_globals()

    def _show_globals(self) -> None:
        from forgem.debug.variables import filter_entries
        self._ensure_catalogue()
        entries = filter_entries(self._entries, self.filter_edit.text())
        current = self.tree.currentItem()
        selected = current.data(0, EXPR_ROLE) if current is not None and current.parent() is self.globals_item else None
        self.globals_item.takeChildren()
        self._hint_group(self.globals_item, "" if entries else (
            "no symbol table in the build" if not self._entries else "no matching symbol"))
        if len(entries) > 400:
            self._hint_group(self.globals_item, f"400 of {len(entries)} · filter to narrow")
        for entry in entries[:400]:
            it = self._value_item(self.globals_item, entry.name, entry.expression, entry.type_name,
                                  "—", hex(entry.address), "—", "ok")
            it.setText(3, entry.scope)
            it.setToolTip(3, entry.scope + (f" · {entry.file}" if entry.file else ""))
            it.setToolTip(0, f"{entry.scope} · {entry.expression}" + (f" · {entry.file}" if entry.file else ""))
            it.setToolTip(1, f"0x{entry.address:08X}")
            if entry.scope == "static":
                it.setFont(0, it.font(0))
            if entry.expression:
                it.setText(1, "select to read" if self.halted else "read when halted")
                it.setToolTip(1, f"0x{entry.address:08X} · read on demand, never polled"
                              if self.halted else
                              f"0x{entry.address:08X} · the value is read when the target halts")
            else:
                it.setText(1, "in function")
                it.setToolTip(1, "A static declared inside a function: halt in that function and "
                                 "find it under Locals or Autos.")
            it.setData(1, HINT_ROLE, True)
            it.setForeground(1, QColor(themes.current().muted_text))
            if entry.expression and entry.expression == selected:
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(it)            # the rebuilt row keeps the user's selection
                self.tree.blockSignals(False)
            if self.halted and entry.expression and entry.expression in self._read_globals:
                self._evaluate_global(it)               # a global read once stays read across halts

    def _evaluate_global(self, it: QTreeWidgetItem) -> None:
        expression = it.data(0, EXPR_ROLE)
        if not expression:
            return
        self._varobj(expression, expression,
                     lambda rec, obj, children: self._got_watch(it, rec, obj, children))

    def _got_global(self, it: QTreeWidgetItem, rec: MiRecord, obj, children: list) -> None:
        self._got_watch(it, rec, obj, children)
        if obj is not None:
            self._add_children(it, obj, children)


# ---------------------------------------------------------------- memory
def hex_dump(start: int, data: bytes, width: int = 16, unit: int = 1, endian: str = "little") -> str:
    """Classic hex dump: address, hex bytes, printable ASCII."""
    lines = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hexs = " ".join(f"{int.from_bytes(chunk[index:index + unit], endian):0{2 * len(chunk[index:index + unit])}X}"
                        for index in range(0, len(chunk), unit))
        if width >= 16 and unit == 1:
            hexs = hexs[:3 * 8] + " " + hexs[3 * 8:]
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{start + off:08X}  {hexs:<{width * 3 + 1}}  {text}")
    return "\n".join(lines)


class MemoryView(_DebugView):
    plotRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.addr_edit = FittedLineEdit("0x20000000", sample="0x20000000")
        self.addr_edit.setToolTip("Address or expression, e.g. 0x20000000, &g_ticks, buffer")
        self.addr_edit.returnPressed.connect(self.refresh)
        self.addr_edit.setFont(editor_font(size=10))
        self.length = QSpinBox()
        self.length.setRange(16, 65536)
        self.length.setSingleStep(64)
        self.length.setValue(256)
        self.length.setSuffix(" B")
        self.length.setToolTip("How many bytes to read")
        self.read_button = go = QPushButton("Read")
        go.setProperty("compact", True)
        go.setEnabled(False)
        go.setToolTip("Read the selected memory range while the target is halted")
        go.clicked.connect(self.refresh)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(editor_font(size=10))
        self.view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.view.setPlaceholderText("Memory contents appear here while the target is halted.")
        self._previous: tuple[int, bytes] | None = None
        self._current: tuple[int, bytes] | None = None
        self._read_id = 0
        self.provenance = QLabel("Read-only · no target data acquired")
        self.provenance.setProperty("role", "secondary")
        self.provenance.setWordWrap(True)
        self.provenance.setContentsMargins(SPACE["md"], SPACE["xs"], SPACE["md"], SPACE["xs"])
        self.unit = QComboBox()
        for label, value in (("8-bit", 1), ("16-bit", 2), ("32-bit", 4)):
            self.unit.addItem(label, value)
        self.unit.setToolTip("Display grouping only; no target memory is changed")
        self.endian = QComboBox()
        self.endian.addItem("Little endian", "little")
        self.endian.addItem("Big endian", "big")
        self.unit.currentIndexChanged.connect(self._render)
        self.endian.currentIndexChanged.connect(self._render)
        self.tools = icon_button("more", "Memory actions: formats, find, plot and export")
        self.tools.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.tools)
        menu.addAction(icon("analyzer"), "Plot current address", lambda: self.plotRequested.emit(self.addr_edit.text()))
        menu.addAction(icon("export"), "Export last-read bytes…", self.export_bytes)
        menu.addAction(icon("find"), "Find text in loaded block…", self.find_text)
        self.tools.setMenu(menu)
        self.view.setPlaceholderText("Memory is read while the program is halted: start debugging, halt, then "
                                     "enter an address or expression (0x20000000, &g_ticks, buffer).")
        self.view.document().setDocumentMargin(SPACE["md"])
        bar = QWidget()
        bar.setObjectName("panelBar")
        flow = ControlFlowLayout(bar)
        flow.addWidget(control_group(QLabel("Address"), self.addr_edit, stretch=self.addr_edit))
        flow.addWidget(control_group(self.length, go))
        flow.addWidget(control_group(self.unit, self.endian, self.tools))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.provenance)
        lay.addWidget(self.view, 1)

    def on_session_changed(self) -> None:
        self._read_id += 1
        self.read_button.setEnabled(self.halted)
        if self._current:
            self.provenance.setText("Cached memory snapshot · read again while halted to refresh")

    def execution_state_changed(self, state: str) -> None:
        super().execution_state_changed(state)
        self.read_button.setEnabled(self.halted)
        if state == "running" and self._current:
            self.provenance.setText("Cached memory snapshot · halt and Read to refresh")

    def show_address(self, expr: str) -> None:
        self.addr_edit.setText(expr)
        self.refresh()

    def refresh(self) -> None:
        if not self.halted:
            return
        self._read_id += 1
        request_id = self._read_id
        self._request("read_memory", lambda record: self._got(record) if request_id == self._read_id else None,
                      self.addr_edit.text().strip() or "0", self.length.value())

    def _got(self, rec: MiRecord) -> None:
        if rec.is_error:
            self.view.setLineWrapMode(QPlainTextEdit.WidgetWidth)
            self.view.setPlainText(f"Cannot read memory: {rec.error_message}")
            self.provenance.setText("Read failed · export retains only the last successful snapshot")
            return
        start, data = memory_from(rec)
        self._previous, self._current = self._current, (start, data)
        self._render()

    def _render(self, *_args) -> None:
        from PySide6.QtGui import QTextCharFormat, QTextCursor
        from PySide6.QtWidgets import QTextEdit
        if self._current is None:
            return
        start, data = self._current
        self.view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.provenance.setText(f"{'Halted' if self.halted else 'Cached'} snapshot · 0x{start:08X} · {len(data):,} B · read-only")
        unit = self.unit.currentData()
        self.view.setPlainText(hex_dump(start, data, unit=unit, endian=self.endian.currentData()))
        selections = []
        if self._previous and self._previous[0] == start:
            old = self._previous[1]
            for offset in range(0, min(len(old), len(data)), unit):
                if old[offset:offset + unit] == data[offset:offset + unit]:
                    continue
                row, column = divmod(offset, 16)
                start_column = 10 + (column // unit) * (unit * 2 + 1)
                if unit == 1 and column >= 8:
                    start_column += 1
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(self.view.document().findBlockByNumber(row))
                selection.cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, start_column)
                selection.cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, unit * 2)
                selection.format = QTextCharFormat()
                selection.format.setForeground(QColor(themes.current().p.changed))
                selection.format.setFontWeight(QFont.DemiBold)
                selections.append(selection)
        self.view.setExtraSelections(selections)

    def export_bytes(self) -> None:
        if self._current is None:
            message.info(self, "No memory snapshot", "Halt the target and read a memory block first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export memory snapshot", "memory.bin", "Binary (*.bin)")
        if path:
            try:
                with open(path, "wb") as stream:
                    stream.write(self._current[1])
            except OSError as exc:
                message.error(self, "Snapshot not exported", str(exc))

    def find_text(self) -> None:
        query, accepted = QInputDialog.getText(self, "Find in loaded memory", "Text in the displayed dump:")
        if accepted and query and not self.view.find(query):
            message.info(self, "No match", "The text was not found after the current cursor in the loaded block.")


# ----------------------------------------------------------- peripherals
ACCESS = {"read-only": "RO", "write-only": "WO", "read-write": "RW", "writeOnce": "W1",
          "read-writeOnce": "RW1"}
NO_SVD = ("An SVD file describes the chip's peripherals and registers. Set one in Project Options › Debug, "
          "or load it here.")


class PeripheralView(_DebugView):
    """CMSIS-SVD driven peripheral registers.

    Only expanded peripherals are refreshed. Each safe register is read
    separately; gaps and registers with known read side effects are skipped.
    """

    svdLoaded = Signal(str)
    plotRequested = Signal(str)
    helpRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.device: SvdDevice | None = None
        self.svd_path = ""
        self.svd_loader = LatestLoad(self, parse_svd_file, "forgem-svd-load")
        self.svd_loader.found.connect(self._show_svd)
        self.svd_loader.failed.connect(self._show_svd_error)
        self.title = ElidedLabel("No SVD file loaded")
        title_font = self.title.font()
        title_font.setWeight(QFont.DemiBold)
        self.title.setFont(title_font)
        load_btn = QToolButton(text="Load SVD…")
        load_btn.clicked.connect(self._browse)
        self.filter = QLineEdit(placeholderText="Find peripheral, register or field…")
        self.filter.setClearButtonEnabled(True)
        self.filter.setEnabled(False)            # nothing to search until an SVD is loaded
        self.filter.textChanged.connect(self._apply_filter)
        self.tree = _tree(["Name", "Value", "Address / Bits", "Access", "Description"])
        self.tree.itemExpanded.connect(self._expanded)
        self.tree.itemDoubleClicked.connect(self._edit_value)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.setColumnWidth(1, 96)
        self.tree.setColumnWidth(2, 104)
        self.tree.setColumnWidth(3, 60)
        self._values: dict[tuple[str, str], int] = {}
        self._pending_reads = set()
        from forgem.ui.register_bits import RegisterBits
        self.bits = RegisterBits()
        self.tree.itemSelectionChanged.connect(self._selected_register)
        self.empty = EmptyState(self.tree, "No SVD file loaded", NO_SVD, "Load SVD…")
        self.empty.actionTriggered.connect(self._browse)
        bar = QWidget()
        bar.setObjectName("panelBar")
        rows = QVBoxLayout(bar)
        rows.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        rows.setSpacing(SPACE["sm"])
        top = QHBoxLayout()
        top.setSpacing(SPACE["md"])
        top.addWidget(self.title, 1)
        top.addWidget(load_btn)
        help_button = icon_button("help", "Open the registers and memory guide")
        help_button.clicked.connect(self.helpRequested)
        top.addWidget(help_button)
        rows.addLayout(top)
        rows.addWidget(self.filter)             # full width: the placeholder is never cut to "Find periphe…"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.bits)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open CMSIS-SVD file", os.path.dirname(self.svd_path),
                                              "SVD files (*.svd *.xml);;All files (*)")
        if path:
            self.load_svd(path)
            self.svdLoaded.emit(path)

    def execution_state_changed(self, state: str) -> None:
        super().execution_state_changed(state)
        self._pending_reads.clear()

    def load_svd(self, path: str) -> None:
        self.svd_loader.cancel()
        self.tree.clear()
        self._values.clear()
        self.bits.hide()
        self._pending_reads.clear()
        self.device = None
        self.svd_path = path
        self.title.setToolTip("")
        self.filter.setEnabled(False)
        if path:
            self.title.setText("Loading SVD…")
            self.empty.set_message("Loading SVD…", os.path.basename(path), "Load another SVD…")
            self.svd_loader.request(path)
        else:
            self.title.setText("No SVD file loaded")
            self.empty.set_message("No SVD file loaded", NO_SVD, "Load SVD…")
        self.empty.show()

    def _show_svd_error(self, error: Exception) -> None:
        self.title.setText("SVD error")
        self.empty.set_message("This SVD file can't be read", str(error), "Load another SVD…")

    def _show_svd(self, d: SvdDevice) -> None:
        self.device = d
        self.empty.hide()
        self.title.setText(f"{d.name} · {len(d.peripherals)} peripherals")
        self.filter.setEnabled(True)
        self.title.setToolTip(f"{d.name}: {len(d.peripherals)} peripherals" + (f", {d.cpu_name}" if d.cpu_name
                                                                                 else "") + f"\n{self.svd_path}")
        for p in sorted(d.peripherals, key=lambda p: (p.group_name, p.name)):
            pi = QTreeWidgetItem([p.name, "", f"0x{p.base_address:08X}", "", p.description])
            _mono(pi, 2)
            f = pi.font(0)
            f.setBold(True)
            pi.setFont(0, f)
            pi.setData(0, Qt.UserRole, ("p", p.name))
            for r in p.registers:
                access = ACCESS.get(r.access or "", r.access or "")
                ri = QTreeWidgetItem([r.name, "—", f"0x{p.register_address(r):08X}", access, r.description])
                _mono(ri, 1)
                _mono(ri, 2)
                ri.setForeground(3, QColor(themes.current().dim_text))
                ri.setToolTip(3, r.access or "")
                ri.setToolTip(1, f"Reset: 0x{r.reset_value:X}\nRead action: {r.read_action or 'none'}\n"
                                 f"Write: {r.write_semantics}")
                if not safe_register_read(p, r):
                    ri.setText(1, "not auto-read")
                    ri.setToolTip(1, ri.toolTip(1) + "\nAutomatic reads disabled: access/side-effect metadata.")
                ri.setData(0, Qt.UserRole, ("r", p.name, r.name))
                ri.setToolTip(4, r.description)
                for fld in r.fields:
                    fi = QTreeWidgetItem([fld.name, "", fld.bit_range, "", fld.description])
                    _mono(fi, 1)
                    _mono(fi, 2)
                    fi.setToolTip(4, fld.description)
                    fi.setData(0, Qt.UserRole, ("f", p.name, r.name, fld.name))
                    ri.addChild(fi)
                pi.addChild(ri)
            self.tree.addTopLevelItem(pi)
        if self.filter.text():
            self._apply_filter(self.filter.text())

    def _apply_filter(self, text: str) -> None:
        text = text.strip().casefold()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            parent_match = text in (it.text(0) + " " + it.text(4)).casefold()
            matched = parent_match
            for index in range(it.childCount()):
                child = it.child(index)
                child_match = (parent_match or text in (child.text(0) + " " + child.text(4)).casefold()
                               or any(text in child.child(field).text(0).casefold()
                                      for field in range(child.childCount())))
                child.setHidden(not child_match)
                matched |= child_match
            it.setHidden(not matched)
            if text and matched:
                it.setExpanded(True)

    def _menu(self, position) -> None:
        item = self.tree.itemAt(position)
        data = item.data(0, Qt.UserRole) if item else None
        if not data or data[0] not in ("r", "f") or not self.device:
            return
        peripheral = self.device.peripheral(data[1])
        register = next(reg for reg in peripheral.registers if reg.name == data[2])
        expression = ".".join(data[1:])
        menu = QMenu(self)
        action = menu.addAction(icon("analyzer"), "Monitor bit field" if data[0] == "f" else "Add to Logic Analyzer",
                                lambda: self.plotRequested.emit(expression))
        action.setEnabled(safe_register_read(peripheral, register))
        action.setToolTip("Read side effects/write-only metadata prevents automatic monitoring."
                          if not action.isEnabled() else "Sample this memory-mapped register through the shared channel")
        menu.addAction(icon("help"), "Registers and Memory Guide", self.helpRequested.emit)
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _expanded(self, item: QTreeWidgetItem) -> None:
        data = item.data(0, Qt.UserRole)
        if data and data[0] == "p":
            self._read_peripheral(item)

    def _selected_register(self) -> None:
        item = self.tree.currentItem()
        data = item.data(0, Qt.UserRole) if item else None
        if not self.device or not data or data[0] not in ("r", "f"):
            self.bits.hide()
            return
        peripheral = self.device.peripheral(data[1])
        register = next((reg for reg in peripheral.registers if reg.name == data[2]), None)
        if register:
            self.bits.set_register(register, self._values.get((peripheral.name, register.name)))

    def refresh(self) -> None:
        if not self.halted or not self.device:
            return
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.isExpanded() and not it.isHidden():
                self._read_peripheral(it)

    def _read_peripheral(self, item: QTreeWidgetItem) -> None:
        if not self.halted or not self.device:
            return
        per = self.device.peripheral(item.data(0, Qt.UserRole)[1])
        if not per or not per.registers:
            return
        session = self.session
        for register in per.registers:
            if not safe_register_read(per, register) or register.byte_size > 8:
                continue
            key = (id(session), per.name, register.name)
            if key in self._pending_reads:
                continue
            self._pending_reads.add(key)
            def got(record, register=register, key=key):
                import shiboken6
                self._pending_reads.discard(key)
                if self.session is session and self.halted and shiboken6.isValid(item):
                    self._got_peripheral(item, per, record, register)
            session.mi.read_memory(per.register_address(register), register.byte_size, got)

    def _got_peripheral(self, item: QTreeWidgetItem, per: Peripheral, rec: MiRecord,
                        only_register: Register | None = None) -> None:
        if rec.is_error:
            for index in range(item.childCount()):
                child = item.child(index)
                if only_register is None or child.text(0) == only_register.name:
                    child.setText(1, "unreadable")
                    child.setToolTip(1, rec.error_message)
            return
        start, data = memory_from(rec)
        for i in range(item.childCount()):
            ri = item.child(i)
            reg = next((r for r in per.registers if r.name == ri.text(0)), None)
            if reg is None or (only_register is not None and reg is not only_register):
                continue
            if not safe_register_read(per, reg):
                continue
            off = per.register_address(reg) - start
            if off < 0:
                continue
            raw = data[off:off + reg.byte_size]
            if len(raw) < reg.byte_size:
                ri.setText(1, "?")
                continue
            value = int.from_bytes(raw, "little")
            key = (per.name, reg.name)
            changed = key in self._values and self._values[key] != value
            self._values[key] = value
            ri.setText(1, f"0x{value:0{reg.byte_size * 2}X}")
            _mark_changed(ri, 1, changed)
            for j, (fld, _v, text) in enumerate(decode_fields(reg, value)):
                if j < ri.childCount():
                    ri.child(j).setText(1, text)
        self._selected_register()

    def _edit_value(self, item: QTreeWidgetItem, col: int) -> None:
        data = item.data(0, Qt.UserRole)
        if col != 1 or not data or data[0] != "r" or not self.halted or not self.device:
            return
        per = self.device.peripheral(data[1])
        reg = next((r for r in per.registers if r.name == data[2]), None) if per else None
        if not reg or reg.access == "read-only" or any(field.access == "read-only" for field in reg.fields):
            return
        session = self.session
        generation = self._request_generation
        text, ok = QInputDialog.getText(self, f"Write {per.name}.{reg.name}", "New value (hex or decimal):",
                                        text=item.text(1))
        if not ok:
            return
        try:
            value = int(text, 0)
        except ValueError:
            message.warning(self, "Invalid register value", "Enter a hexadecimal or decimal integer.")
            return
        if not 0 <= value < 1 << reg.size:
            message.warning(self, "Value out of range", f"This register accepts {reg.size}-bit unsigned values.")
            return
        if not message.confirm(self, f"Write {per.name}.{reg.name}?",
                               f"Write raw 0x{value:X} to 0x{per.register_address(reg):08X}.\n"
                               f"Access: {reg.access}; semantics: {reg.write_semantics}.\n"
                               "Reserved bits and device-specific effects require the target reference manual.",
                               action="Write register", destructive=True):
            return
        import shiboken6

        def current():
            return (shiboken6.isValid(self) and shiboken6.isValid(item) and self.session is session
                    and self.halted and self._request_generation == generation)

        if not current():
            return

        def written(record):
            if not current():
                return
            if record.is_error:
                message.error(self, "Register write failed", record.error_message)
            else:
                self._read_peripheral(item.parent())
        session.mi.write_memory(per.register_address(reg), value.to_bytes(reg.byte_size, "little"), written)


# ===================================================================== RTOS
STACK_ROLE = Qt.UserRole + 7     # (peak bytes, size bytes, size is estimated)


class StackBarDelegate(RowDelegate):
    """Stack use as readable text with a slim bar under it - inside the cell, never wider."""

    def paint(self, painter, option, index) -> None:
        data = index.data(STACK_ROLE)
        if not data:
            super().paint(painter, option, index)
            return
        peak, size, approx = data
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        t = themes.current()
        r = option.rect.adjusted(6, 2, -8, -3)
        danger = size and peak > 0.85 * size
        painter.save()
        painter.setPen(QColor(t.error if danger else t.text))
        painter.setFont(editor_font(size=9))
        painter.drawText(r.adjusted(0, 0, 0, -4), Qt.AlignLeft | Qt.AlignVCenter,
                         f"{peak} / {'≈' if approx else ''}{size} B")
        track = QRect(r.left(), r.bottom() - 2, r.width(), 3)
        painter.fillRect(track, QColor(t.divider))
        frac = min(1.0, peak / size) if size else 0.0
        painter.fillRect(QRect(track.left(), track.top(), int(track.width() * frac), 3),
                         QColor(t.error if danger else t.accent))
        painter.restore()


class RtosView(_DebugView):
    """FreeRTOS-aware view: tick count, scheduler, every task with its state,
    priority and stack use, read from the kernel's own data while halted
    (see :mod:`forgem.debug.freertos`)."""

    helpRequested = Signal()
    memoryRequested = Signal(str)

    @staticmethod
    def state_color(state: str) -> str:
        p = themes.current().p
        return {"Running": p.state_running, "Ready": p.state_ready, "Blocked": p.state_blocked,
                "Suspended": p.state_suspended, "Deleted": p.state_deleted}.get(state, p.text_muted)

    def __init__(self, parent=None) -> None:
        from PySide6.QtWidgets import QFrame, QGridLayout
        super().__init__(parent)
        self.snapshot = None
        self._reading = False
        self.tick_history: list[int] = []

        self.card = card = QFrame()
        card.setObjectName("rtosCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(SPACE["lg"], SPACE["md"], SPACE["lg"], SPACE["md"])
        grid.setHorizontalSpacing(SPACE["xl"])
        grid.setVerticalSpacing(0)
        self.tick_label = QLabel("—")
        self.tick_label.setObjectName("rtosTick")
        cap = QLabel("SYSTEM TICK")
        cap.setObjectName("rtosCaption")
        self.uptime = QLabel("")
        self.sched = QLabel("Scheduler: —")
        self.current = QLabel("Running: —")
        self.count = QLabel("Tasks: —")
        self.tick_rate = QLabel("")
        for w in (self.uptime, self.sched, self.current, self.count, self.tick_rate):
            w.setObjectName("rtosFact")
        facts = QWidget()
        flow = ControlFlowLayout(facts)          # the facts flow onto more lines only when the dock is narrow
        flow.setContentsMargins(0, 0, 0, 0)
        flow.setSpacing(SPACE["lg"])
        for w in (self.sched, self.current, self.count, self.uptime, self.tick_rate):
            flow.addWidget(w)          # short facts: the panel's minimum width never grows with the text
        grid.addWidget(cap, 0, 0)
        grid.addWidget(self.tick_label, 1, 0)
        grid.addWidget(facts, 0, 1, 2, 1)
        grid.setColumnStretch(1, 1)
        card.setVisible(False)                   # only a real kernel snapshot has a tick to show

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setProperty("compact", True)
        self.refresh_btn.setIcon(icon("refresh"))
        self.refresh_btn.clicked.connect(self.refresh)
        self.refresh_btn.setToolTip("Re-read the kernel's task lists (target must be halted)")
        self.hint = QLabel("Start debugging a FreeRTOS program and halt it to see its tasks.")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("rtosHint")
        self.help_button = icon_button("help", "Open the FreeRTOS inspection guide: prerequisites and sampling limits")
        self.help_button.clicked.connect(self.helpRequested)

        self.tree = _tree(["Task", "State", "Prio", "Stack used / size", "Free min", "TCB"])
        self.tree.setRootIsDecorated(False)
        self.tree.setItemDelegateForColumn(3, StackBarDelegate(self.tree))
        self._fit_columns()
        self.tree.itemDoubleClicked.connect(lambda item, column: self.memoryRequested.emit(item.text(5))
                                           if item.text(5).startswith("0x") else None)

        # The explanation gets its own full-width row; Refresh and Help sit on an
        # action row, so a narrow dock never squeezes the text into a column.
        self.status_text = QLabel("")
        self.status_text.setObjectName("rtosStatus")
        self.status_text.setWordWrap(True)
        info = QWidget()
        info.setObjectName("rtosInfo")
        il = QVBoxLayout(info)
        il.setContentsMargins(SPACE["lg"], SPACE["md"], SPACE["lg"], SPACE["xs"])
        il.setSpacing(SPACE["xs"])
        il.addWidget(self.status_text)
        il.addWidget(self.hint)
        actions = QWidget()
        actions.setObjectName("rtosActions")
        al = QHBoxLayout(actions)
        al.setContentsMargins(SPACE["lg"], SPACE["xs"], SPACE["lg"], SPACE["md"])
        al.setSpacing(SPACE["md"])
        al.addWidget(self.refresh_btn)
        al.addWidget(self.help_button)
        al.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(card)
        lay.addWidget(info)
        lay.addWidget(actions)
        lay.addWidget(self.tree, 1)
        self._set_status("No active debug session", "Start debugging a FreeRTOS program and halt it to see its tasks.")

    # -------------------------------------------------------------- data
    def retheme(self) -> None:
        if self.snapshot is not None:
            self.show_snapshot(self.snapshot)
        else:
            retheme_tree(self.tree)

    def _fit_columns(self) -> None:
        """Column widths from the font, not fixed pixels, so the table fits a docked panel."""
        metrics = self.tree.fontMetrics()
        pad = 2 * SPACE["lg"]
        names = [self.tree.topLevelItem(i).text(0) for i in range(self.tree.topLevelItemCount())]
        widest = max((metrics.horizontalAdvance(name) for name in names), default=0)
        self.tree.setColumnWidth(0, min(max(metrics.horizontalAdvance("Task Name"), widest) + pad,
                                        metrics.horizontalAdvance("M" * 16)))
        self.tree.setColumnWidth(1, metrics.horizontalAdvance("● Suspended") + pad)
        self.tree.setColumnWidth(2, metrics.horizontalAdvance("Prio") + pad)
        self.tree.setColumnWidth(3, metrics.horizontalAdvance("Stack used / size") + pad)
        self.tree.setColumnWidth(4, metrics.horizontalAdvance("Free min") + pad)

    def _set_status(self, status: str, detail: str = "") -> None:
        self.status_text.setText(status)
        self.hint.setText(detail)
        self.hint.setVisible(bool(detail))

    def on_session_changed(self) -> None:
        self._reading = False
        self.refresh_btn.setEnabled(self.halted)
        if self.session is None:
            self._set_status("No active debug session", "Last halted snapshot · no active target." if self.snapshot
                             else "Start debugging a FreeRTOS program and halt it to see its tasks.")
        else:
            self._set_status("Ready", "Halt the target to read the kernel's task lists.")

    def execution_state_changed(self, state: str) -> None:
        super().execution_state_changed(state)
        self._reading = False
        self.refresh_btn.setEnabled(self.halted)
        if state == "running":
            self._set_status("Target running", "Last halted snapshot · halt to refresh." if self.snapshot
                             else "Halt to detect FreeRTOS and read its task lists.")

    def refresh(self) -> None:
        if not self.halted or self._reading:
            return
        from forgem.debug.freertos import AsyncReader
        self._reading = True
        self.refresh_btn.setEnabled(False)
        self._set_status("Reading…", "Reading the kernel's task lists.")
        session, generation = self.session, self._request_generation
        def current():
            return self.session is session and self.halted and generation == self._request_generation

        AsyncReader(session.mi, lambda snapshot: self._got(snapshot) if current() else None,
                    is_current=current).start()

    def _got(self, snap) -> None:
        self._reading = False
        self.show_snapshot(snap)

    def show_snapshot(self, snap) -> None:
        """Fill the view (also used by tests and the screenshot demo)."""
        from PySide6.QtWidgets import QProgressBar
        if getattr(snap, "error", ""):
            self._set_status("RTOS read failed", snap.error)
            self.refresh_btn.setEnabled(self.halted)
            return
        self.snapshot = snap
        self.tree.clear()
        if not snap.present:
            self.card.setVisible(False)
            self.tick_label.setText("—")
            self.sched.setText("Scheduler: —")
            self.current.setText("Running: —")
            self.count.setText("Tasks: —")
            self.uptime.clear()
            self.tick_rate.clear()
            self._set_status("RTOS unavailable — no FreeRTOS kernel symbols",
                             "Expected for bare-metal firmware. For FreeRTOS, use an ELF with pxCurrentTCB "
                             "and the kernel's task lists."
                             + (f" ({snap.notes[0]})" if snap.notes else ""))
            self.refresh_btn.setEnabled(False)
            return
        self.refresh_btn.setEnabled(self.halted)
        self.card.setVisible(True)
        self._set_status(f"FreeRTOS detected · {len(snap.tasks)} task{'s' if len(snap.tasks) != 1 else ''}",
                         "Snapshot read from the kernel's task lists while halted; not a scheduling trace.")
        self.tick_history.append(snap.tick)
        self.tick_label.setText(f"{snap.tick:,}")
        self.sched.setText("Scheduler: " + ("● running" if snap.running else "○ not started"))
        self.current.setText(f"Running: {snap.current or '—'}")
        self.count.setText(f"Tasks: {len(snap.tasks)}")
        if snap.tick_rate_hz:
            self.uptime.setText(f"{snap.uptime_s:.3f} s since scheduler start")
            self.uptime.setToolTip("Tick count divided by configTICK_RATE_HZ: kernel time, not wall-clock time")
            self.tick_rate.setText(f"{snap.tick_rate_hz} Hz tick")
        else:
            self.uptime.setText("tick rate unknown")
            self.tick_rate.clear()
        self.hint.setText(f"Halted at tick {snap.tick:,}. Double-click a task to see its TCB in Memory.")
        for t in snap.tasks:
            it = QTreeWidgetItem([t.name, t.state, str(t.priority), "", "", f"0x{t.tcb:08X}"])
            it.setForeground(1, QColor(self.state_color(t.state)))   # with the word, not colour alone
            it.setText(1, f"● {t.state}")
            it.setToolTip(1, f"{t.name} is {t.state.lower()}")
            if t.base_priority >= 0 and t.base_priority != t.priority:
                it.setText(2, f"{t.priority} (base {t.base_priority})")
            it.setText(4, f"{t.stack_free_min} B" if t.stack_free_min >= 0 else "?")
            if 0 <= t.stack_free_min < 64:
                it.setForeground(4, QColor(themes.current().error))
                it.setToolTip(4, "Less than 64 bytes of stack were ever left free: close to overflowing")
            _mono(it, 5)
            self.tree.addTopLevelItem(it)
            if t.stack_size:
                peak = t.stack_peak if t.stack_peak >= 0 else max(0, t.stack_used_now)
                approx = "≈" if t.stack_size_estimated else ""
                it.setData(3, STACK_ROLE, (peak, t.stack_size, bool(t.stack_size_estimated)))
                it.setToolTip(3, f"Peak stack use {peak} of {approx}{t.stack_size} bytes"
                                 + (" - close to overflowing" if peak > 0.85 * t.stack_size else ""))
            else:
                it.setText(3, "size unknown")
        self._fit_columns()
