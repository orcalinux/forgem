"""Disassembly: the machine instructions around the program counter, with their source lines.

GDB disassembles the whole function that holds the selected frame's address
(``-data-disassemble -a ADDR -- 5``).  Code that no symbol covers (a vector table, a
stripped library) falls back to raw instructions from that address.  While stepping
inside the same function the view only moves its marker: no new GDB request.

Nothing here is cached across halts as if it were live: on Run the marker is cleared
and the header says the listing belongs to the last halt.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QApplication, QMenu, QTreeWidgetItem, QVBoxLayout, QWidget

from forgem.debug.gdb_controller import Instruction, instructions_from
from forgem.debug.mi_parser import MiRecord
from forgem.ui import themes
from forgem.ui.debug_views import _DebugView, _mono
from forgem.ui.icons import icon
from forgem.ui.layouts import ControlFlowLayout, control_group
from forgem.ui.widgets import ElidedLabel, EmptyState, flat_tree, icon_button

ADDRESS_ROLE = Qt.UserRole + 20     # int address of an instruction row
SOURCE_ROLE = Qt.UserRole + 21      # (path, line) of a source row or an instruction
RAW_SPAN = 64                       # bytes shown when no function covers the address
MAX_ROWS = 4000                     # a huge function is cut around the program counter

NO_SESSION = ("No disassembly", "Start debugging and halt the program to see the instructions it runs.")
RUNNING = ("Running", "The instructions appear when the program halts (a breakpoint, a step or Halt).")


def _blank_icon() -> QIcon:
    """Reserves the marker's room on every row so addresses line up whether marked or not."""
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.transparent)
    return QIcon(pixmap)


def _address(text) -> int | None:
    try:
        return int(str(text), 0)
    except (TypeError, ValueError):
        return None


class DisassemblyView(_DebugView):
    sourceRequested = Signal(str, int)     # path, line
    memoryRequested = Signal(str)          # address expression
    stepRequested = Signal(bool)           # True: step over the instruction

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = flat_tree(["Address", "Bytes", "Instruction"])
        self.tree.setRootIsDecorated(False)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemDoubleClicked.connect(self._open_source)
        self.empty = EmptyState(self.tree, *NO_SESSION)
        self.location = ElidedLabel("")
        self.location.setProperty("role", "secondary")
        self.step_into = icon_button("step_instruction", "Step Into Instruction: run one machine instruction")
        self.step_into.clicked.connect(lambda: self.stepRequested.emit(False))
        self.step_over = icon_button("step_over", "Step Over Instruction: run one instruction; "
                                                  "a call runs to its return")
        self.step_over.clicked.connect(lambda: self.stepRequested.emit(True))
        self.show_source = icon_button("file_code", "Show source lines between the instructions")
        self.show_source.setCheckable(True)
        self.show_source.setChecked(True)
        self.show_source.toggled.connect(self._render)
        bar = QWidget()
        bar.setObjectName("panelBar")
        flow = ControlFlowLayout(bar)
        flow.addWidget(control_group(self.location, stretch=self.location))
        flow.addWidget(control_group(self.step_into, self.step_over, self.show_source))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.tree, 1)
        self.instructions: list[Instruction] = []
        self.note = ""                        # why the listing is what it is (raw range, cut, …)
        self.pc: int | None = None            # the selected frame's address
        self.frame_level = 0
        self._wanted: int | str | None = None
        self._stale = False
        self._source_cache: dict[str, list[str]] = {}
        self._sync_controls()

    # ------------------------------------------------------------ session
    def on_session_changed(self) -> None:
        self.instructions, self.pc, self.note = [], None, ""
        self._wanted = None
        self._source_cache.clear()
        self.tree.clear()
        self.empty.set_message(*(RUNNING if self.session else NO_SESSION))
        self.empty.show()
        self.location.setText("")
        self._sync_controls()

    def execution_state_changed(self, state: str) -> None:
        super().execution_state_changed(state)
        if state == "running":
            self.pc = None
            self._mark()
            if self.instructions:
                self.location.setText(self._heading() + " · last halt (running)")
        self._sync_controls()

    def _sync_controls(self) -> None:
        for button in (self.step_into, self.step_over):
            button.setEnabled(self.halted and self.frame_level == 0)
        self.step_into.setToolTip("Step Into Instruction: run one machine instruction" if self.frame_level == 0
                                  else "Select the innermost frame (#0) to step instructions")

    def set_frame(self, frame: dict, level: int = 0) -> None:
        """Show the instructions around ``frame`` (a GDB frame record)."""
        self.frame_level = level
        self._wanted = _address(frame.get("addr")) if frame.get("addr") else None
        self._sync_controls()
        self.refresh()

    def refresh(self) -> None:
        if not self.halted:
            return
        target = self._wanted if self._wanted is not None else "$pc"
        if isinstance(target, int) and self._covers(target):
            self.pc = target                   # same function: only move the marker
            self._mark()
            self.location.setText(self._heading())
            return
        if not self.isVisible():
            self._stale = True                 # fetch when the panel is shown
            return
        self._stale = False
        self.empty.set_message("Disassembling…", "")
        self._request("disassemble_function", lambda rec: self._got_function(rec, target), target)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._stale:
            self.refresh()

    def _covers(self, address: int) -> bool:
        return bool(self.instructions) and not self.note.startswith("Raw") and any(
            insn.address == address for insn in self.instructions)

    def _got_function(self, rec: MiRecord, target) -> None:
        if rec.cls == "error":
            self._request("disassemble_range", lambda raw: self._got_raw(raw, target, rec.error_message), target, RAW_SPAN)
            return
        self._show(instructions_from(rec), target, "")

    def _got_raw(self, rec: MiRecord, target, why: str) -> None:
        if rec.cls == "error":
            self.instructions = []
            self.tree.clear()
            self.empty.set_message("No instructions here", f"GDB could not disassemble at {target}: {rec.error_message}")
            self.empty.show()
            self.location.setText("")
            return
        self._show(instructions_from(rec), target, f"Raw instructions from the program counter · {why}")

    def _show(self, instructions: list[Instruction], target, note: str) -> None:
        pc = target if isinstance(target, int) else None
        if pc is None and instructions:
            pc = instructions[0].address if note else None
        if len(instructions) > MAX_ROWS:
            at = next((i for i, insn in enumerate(instructions) if insn.address == pc), 0)
            start = max(0, at - MAX_ROWS // 2)
            instructions = instructions[start:start + MAX_ROWS]
            note = note or f"Showing {MAX_ROWS} instructions around the program counter"
        self.instructions, self.note = instructions, note
        if pc is None and target == "$pc":
            self._request("evaluate", lambda rec: self._got_pc(rec), "$pc")
        self.pc = pc
        self._render()

    def _got_pc(self, rec: MiRecord) -> None:
        value = str(rec.results.get("value", "")).split(" ")[0]
        self.pc = _address(value)
        self._mark()
        self.location.setText(self._heading())

    # ------------------------------------------------------------ drawing
    def _source_line(self, path: str, line: int) -> str:
        if path not in self._source_cache:
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    self._source_cache[path] = fh.read().split("\n")
            except OSError:
                self._source_cache[path] = []
        lines = self._source_cache[path]
        return lines[line - 1].strip() if 0 < line <= len(lines) else ""

    def _heading(self) -> str:
        if not self.instructions:
            return ""
        first = self.instructions[0]
        name = first.function or f"0x{first.address:08x}"
        where = next((insn for insn in self.instructions if insn.file), None)
        place = f" · {os.path.basename(where.file)}" if where else ""
        frame = f"Frame #{self.frame_level} · " if self.frame_level else ""
        return f"{frame}{name}{place}" + (f" · {self.note}" if self.note else "")

    def _render(self, *_args) -> None:
        t = themes.current()
        self.tree.clear()
        self.empty.setVisible(not self.instructions)
        if not self.instructions:
            self.empty.set_message("No instructions", "GDB returned no instructions for this address.")
            return
        muted = QColor(t.muted_text)
        last_source = None
        rows = []
        for insn in self.instructions:
            if self.show_source.isChecked() and insn.file and insn.line and (insn.file, insn.line) != last_source:
                last_source = (insn.file, insn.line)
                text = self._source_line(insn.file, insn.line)
                item = QTreeWidgetItem([f"{os.path.basename(insn.file)}:{insn.line}    {text}"])
                item.setForeground(0, muted)
                _mono(item, 0)
                item.setData(0, SOURCE_ROLE, (insn.file, insn.line))
                item.setToolTip(0, f"{insn.file}:{insn.line}\nDouble-click to open the source")
                rows.append(item)
            symbol = f"<{insn.function}+{insn.offset}>" if insn.function else ""
            item = QTreeWidgetItem([f"0x{insn.address:08x}", insn.opcodes, insn.text])
            for column in range(3):
                _mono(item, column)
            item.setForeground(1, muted)
            item.setData(0, ADDRESS_ROLE, insn.address)
            if insn.file:
                item.setData(0, SOURCE_ROLE, (insn.file, insn.line))
            item.setToolTip(0, f"0x{insn.address:08x} {symbol}".strip())
            item.setToolTip(2, insn.text)
            rows.append(item)
        self.tree.addTopLevelItems(rows)
        for item in rows:
            if item.data(0, ADDRESS_ROLE) is None:
                item.setFirstColumnSpanned(True)
        for column in (0, 1):
            self.tree.resizeColumnToContents(column)
        self._mark()
        self.location.setText(self._heading())

    def _mark(self) -> None:
        """The program counter row (or the selected frame's return address) is highlighted."""
        t = themes.current()
        colour = QColor(t.exec_line)
        found = None
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            address = item.data(0, ADDRESS_ROLE)
            here = address is not None and address == self.pc
            for column in range(3):
                item.setBackground(column, colour if here else QColor(0, 0, 0, 0))
            item.setIcon(0, icon("run" if self.frame_level == 0 else "step_out") if here else _blank_icon())
            if here:
                found = item
                item.setToolTip(0, ("Program counter" if self.frame_level == 0 else
                                    f"Return address in frame #{self.frame_level}") + f" · 0x{address:08x}")
        if found is not None:
            self.tree.setCurrentItem(found)
            self.tree.scrollToItem(found, QAbstractItemView.PositionAtCenter)

    def pc_row(self) -> QTreeWidgetItem | None:
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item.data(0, ADDRESS_ROLE) is not None and item.data(0, ADDRESS_ROLE) == self.pc:
                return item
        return None

    def retheme(self) -> None:
        self._render()

    # ------------------------------------------------------------ actions
    def _open_source(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        place = item.data(0, SOURCE_ROLE)
        if place and os.path.isfile(place[0]):
            self.sourceRequested.emit(place[0], place[1])

    def _menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        menu = QMenu(self)
        address = item.data(0, ADDRESS_ROLE)
        if address is not None:
            menu.addAction(icon("copy"), "Copy Address",
                           lambda: QApplication.clipboard().setText(f"0x{address:08x}"))
            menu.addAction(icon("copy"), "Copy Instruction",
                           lambda: QApplication.clipboard().setText(item.text(2)))
            menu.addAction(icon("chip"), "Inspect Memory",
                           lambda: self.memoryRequested.emit(f"0x{address:08x}"))
        place = item.data(0, SOURCE_ROLE)
        if place:
            menu.addAction(icon("file_code"), "Open Source Line", lambda: self._open_source(item))
        menu.addSeparator()
        menu.addAction(icon("copy"), "Copy Listing", self.copy_listing)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def copy_listing(self) -> None:
        lines = []
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item.data(0, ADDRESS_ROLE) is None:
                lines.append(item.text(0))
            else:
                lines.append(f"  {item.text(0)}  {item.text(1):<12}  {item.text(2)}")
        QApplication.clipboard().setText("\n".join(lines))
