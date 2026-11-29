"""Debug panels: CPU registers, call stack, locals/watch, memory and peripherals.

Every view has the same small interface used by the main window:

* ``set_session(session or None)`` - a :class:`~forgem.ui.debug_session.DebugSession`
  starts or ends;
* ``refresh()`` - the target halted, fetch fresh values.

Views send their GDB requests through ``session.ctl`` and fill themselves
from the callbacks, so a slow answer never blocks the UI.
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
from forgem.svd.parser import Peripheral, Register, SvdError, decode_fields, parse_svd_file
from forgem.ui import themes
from forgem.ui.editor import editor_font
from forgem.ui.widgets import EmptyState, RowDelegate, flat_tree

CORE_REGS = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12",
             "sp", "lr", "pc", "xpsr"]


def _tree(headers: list[str]) -> QTreeWidget:
    return flat_tree(headers)


def _mono(item: QTreeWidgetItem, col: int) -> None:
    """Technical values (hex, addresses, numbers) use the code font so digits line up."""
    item.setFont(col, editor_font(size=9))


CHANGED_ROLE = Qt.UserRole + 5   # this cell shows a value that changed since the last halt
HINT_ROLE = Qt.UserRole + 6      # this cell is a muted hint ("not debugging")


def _mark_changed(item: QTreeWidgetItem, col: int, changed: bool) -> None:
    """Values that changed since the last halt: the 'changed' colour and bold."""
    t = themes.current()
    item.setData(col, CHANGED_ROLE, changed)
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

    def retheme(self) -> None:
        tree = getattr(self, "tree", None)
        if tree is not None:
            retheme_tree(tree)

    def set_session(self, session) -> None:
        self.session = session
        self.on_session_changed()

    def on_session_changed(self) -> None:
        pass

    @property
    def halted(self) -> bool:
        return bool(self.session and self.session.state == "stopped")

    def refresh(self) -> None:
        pass


# ------------------------------------------------------------- registers
class RegistersView(_DebugView):
    """Core registers with changed values highlighted and xPSR decoded."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = _tree(["Register", "Value"])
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
            self.session.ctl.register_names(self._got_names)
        else:
            self.session.ctl.register_values(self._got_values)

    def _got_names(self, rec: MiRecord) -> None:
        self.names = register_names_from(rec)
        self.session.ctl.register_values(self._got_values)

    def _got_values(self, rec: MiRecord) -> None:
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

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = _tree(["#", "Function", "Location", "Address"])
        self.tree.setRootIsDecorated(False)
        self.tree.itemDoubleClicked.connect(self._activated)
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
            self.session.ctl.list_frames(self._got)

    def _got(self, rec: MiRecord) -> None:
        self.tree.clear()
        frames = frames_from(rec)
        self.empty.setVisible(not frames)
        if not frames:
            self.empty.set_message("No frames", "GDB returned no call stack here.")
        for f in frames:
            it = QTreeWidgetItem([str(f.level), f.function, os.path.basename(f.location), f.address])
            _mono(it, 3)
            it.setData(0, Qt.UserRole, (f.level, f.fullname or f.file, f.line))
            it.setToolTip(2, f.fullname or f.location)
            self.tree.addTopLevelItem(it)

    def _activated(self, item: QTreeWidgetItem, _col: int) -> None:
        level, file, line = item.data(0, Qt.UserRole)
        self.frameActivated.emit(level, file, line)


# --------------------------------------------------------- locals / watch
class WatchView(_DebugView):
    """Locals of the selected frame plus user watch expressions."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tree = _tree(["Name", "Value", "Type"])
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.expr_edit = QLineEdit(placeholderText="Add watch expression (e.g. g_ticks, *ptr, buf[3])")
        self.expr_edit.returnPressed.connect(self._add_from_edit)
        self.tree.setColumnWidth(1, 150)
        self.locals_item = QTreeWidgetItem(["Locals", "", ""])
        self.watch_item = QTreeWidgetItem(["Watch", "", ""])
        for top in (self.locals_item, self.watch_item):
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.watches: list[str] = []
        self._hint_group(self.locals_item, "not debugging")
        self._hint_group(self.watch_item, "add one below")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.tree, 1)
        bar = QWidget()
        bar.setObjectName("panelBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 6, 6, 6)
        bl.addWidget(self.expr_edit)
        lay.addWidget(bar)

    @staticmethod
    def _hint_group(item: QTreeWidgetItem, text: str) -> None:
        """A muted note next to a group name (Locals / Watch) when it has nothing to list."""
        item.setText(1, text)
        item.setData(1, HINT_ROLE, True)
        item.setForeground(1, QColor(themes.current().muted_text))
        f = item.font(1)
        f.setItalic(True)
        item.setFont(1, f)

    def set_watches(self, exprs: list[str]) -> None:
        self.watches = list(exprs)
        self._rebuild_watch_items()

    def _rebuild_watch_items(self) -> None:
        self.watch_item.takeChildren()
        self._hint_group(self.watch_item, "" if self.watches else "add one below")
        for e in self.watches:
            it = QTreeWidgetItem([e, "—", ""])
            _mono(it, 1)
            self.watch_item.addChild(it)
        self.watch_item.setExpanded(True)

    def _add_from_edit(self) -> None:
        e = self.expr_edit.text().strip()
        if e and e not in self.watches:
            self.watches.append(e)
            self._rebuild_watch_items()
            self.refresh()
        self.expr_edit.clear()

    def _menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        if item and item.parent() is self.watch_item:
            menu.addAction("Remove watch", lambda: self._remove(item.text(0)))
        if item and item.parent() is self.locals_item:
            menu.addAction("Watch this", lambda: (self.expr_edit.setText(item.text(0)), self._add_from_edit()))
        menu.addAction("Remove all watches", lambda: self.set_watches([]))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _remove(self, expr: str) -> None:
        self.watches = [w for w in self.watches if w != expr]
        self._rebuild_watch_items()

    def on_session_changed(self) -> None:
        if not self.session:
            self.locals_item.takeChildren()
            self._hint_group(self.locals_item, "not debugging")
        else:
            self._hint_group(self.locals_item, "read when halted")

    def refresh(self) -> None:
        if not self.halted:
            return
        self.session.ctl.list_variables(self._got_locals)
        for i in range(self.watch_item.childCount()):
            it = self.watch_item.child(i)
            self.session.ctl.evaluate(it.text(0), lambda r, it=it: self._got_watch(it, r))

    def _got_locals(self, rec: MiRecord) -> None:
        self.locals_item.takeChildren()
        variables = variables_from(rec)
        self._hint_group(self.locals_item, "" if variables else "none in this function")
        for v in variables:
            it = QTreeWidgetItem([v.name + (" (arg)" if v.is_arg else ""), v.value, v.type])
            _mono(it, 1)
            self.locals_item.addChild(it)
        self.locals_item.setExpanded(True)

    def _got_watch(self, item: QTreeWidgetItem, rec: MiRecord) -> None:
        if rec.is_error:
            item.setText(1, rec.error_message)
            item.setForeground(1, QColor(themes.current().dim_text))
        else:
            old = item.text(1)
            new = str(rec.results.get("value", ""))
            item.setText(1, new)
            _mark_changed(item, 1, old not in ("—", new))


# ---------------------------------------------------------------- memory
def hex_dump(start: int, data: bytes, width: int = 16) -> str:
    """Classic hex dump: address, hex bytes, printable ASCII."""
    lines = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hexs = " ".join(f"{b:02X}" for b in chunk)
        if width >= 16:
            hexs = hexs[:3 * 8] + " " + hexs[3 * 8:]
        text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{start + off:08X}  {hexs:<{width * 3 + 1}}  {text}")
    return "\n".join(lines)


class MemoryView(_DebugView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.addr_edit = QLineEdit("0x20000000")
        self.addr_edit.setToolTip("Address or expression, e.g. 0x20000000, &g_ticks, buffer")
        self.addr_edit.returnPressed.connect(self.refresh)
        self.addr_edit.setFont(editor_font(size=10))
        self.addr_edit.setMinimumWidth(self.addr_edit.fontMetrics().horizontalAdvance("0x20000000") + 18)
        self.length = QSpinBox()
        self.length.setRange(16, 65536)
        self.length.setSingleStep(64)
        self.length.setValue(256)
        self.length.setSuffix(" B")
        self.length.setToolTip("How many bytes to read")
        go = QPushButton("Read")
        go.setProperty("compact", True)
        go.clicked.connect(self.refresh)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(editor_font(size=10))
        self.view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.view.setPlaceholderText("Memory contents appear here while the target is halted.")
        self._previous: tuple[int, bytes] | None = None
        self.view.setPlaceholderText("Memory is read while the program is halted: start debugging, halt, then "
                                     "enter an address or expression (0x20000000, &g_ticks, buffer).")
        bar = QWidget()
        bar.setObjectName("panelBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(6)
        row.addWidget(QLabel("Address"))
        row.addWidget(self.addr_edit, 1)
        row.addWidget(self.length)
        row.addWidget(go)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.view, 1)

    def show_address(self, expr: str) -> None:
        self.addr_edit.setText(expr)
        self.refresh()

    def refresh(self) -> None:
        if not self.halted:
            return
        self.session.ctl.read_memory(self.addr_edit.text().strip() or "0", self.length.value(), self._got)

    def _got(self, rec: MiRecord) -> None:
        if rec.is_error:
            self.view.setPlainText(f"Cannot read memory: {rec.error_message}")
            return
        start, data = memory_from(rec)
        self.view.setPlainText(hex_dump(start, data))
        self._previous = (start, data)


# ----------------------------------------------------------- peripherals
ACCESS = {"read-only": "RO", "write-only": "WO", "read-write": "RW", "writeOnce": "W1",
          "read-writeOnce": "RW1"}
NO_SVD = ("An SVD file describes the chip's peripherals and registers. Set one in Project Options › Debug, "
          "or load it here.")


class PeripheralView(_DebugView):
    """CMSIS-SVD driven peripheral registers.

    Only *expanded* peripherals are read from the target (one memory read per
    peripheral covering all its registers), which keeps stepping fast even
    for chips with hundreds of peripherals.
    """

    svdLoaded = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.device: SvdDevice | None = None
        self.svd_path = ""
        self.title = QLabel("No SVD file loaded")
        self.title.setWordWrap(False)
        load_btn = QToolButton(text="Load SVD…")
        load_btn.clicked.connect(self._browse)
        self.filter = QLineEdit(placeholderText="Filter peripherals")
        self.filter.textChanged.connect(self._apply_filter)
        self.tree = _tree(["Name", "Value", "Address / Bits", "Access", "Description"])
        self.tree.itemExpanded.connect(self._expanded)
        self.tree.itemDoubleClicked.connect(self._edit_value)
        self.tree.setColumnWidth(1, 96)
        self.tree.setColumnWidth(2, 104)
        self.tree.setColumnWidth(3, 60)
        self._values: dict[tuple[str, str], int] = {}
        self.empty = EmptyState(self.tree, "No SVD file loaded", NO_SVD, "Load SVD…")
        self.empty.actionTriggered.connect(self._browse)
        bar = QWidget()
        bar.setObjectName("panelBar")
        top = QHBoxLayout(bar)
        top.setContentsMargins(6, 6, 6, 6)
        top.setSpacing(6)
        top.addWidget(self.title, 1)
        top.addWidget(self.filter, 1)
        top.addWidget(load_btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(self.tree, 1)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open CMSIS-SVD file", os.path.dirname(self.svd_path),
                                              "SVD files (*.svd *.xml);;All files (*)")
        if path:
            self.load_svd(path)
            self.svdLoaded.emit(path)

    def load_svd(self, path: str) -> bool:
        self.tree.clear()
        self._values.clear()
        if not path:
            self.device, self.svd_path = None, ""
            self.title.setText("No SVD")
            self.empty.set_message("No SVD file loaded", NO_SVD, "Load SVD…")
            self.empty.show()
            return False
        try:
            self.device = parse_svd_file(path)
        except (OSError, SvdError) as exc:
            self.device = None
            self.title.setText("SVD error")
            self.empty.set_message("This SVD file can't be read", str(exc), "Load another SVD…")
            self.empty.show()
            return False
        self.empty.hide()
        self.svd_path = path
        d = self.device
        self.title.setText(f"<b>{d.name}</b>")
        self.title.setToolTip(f"{d.name}: {len(d.peripherals)} peripherals" + (f", {d.cpu_name}" if d.cpu_name
                                                                                   else "") + f"\n{path}")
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
                ri.setData(0, Qt.UserRole, ("r", p.name, r.name))
                ri.setToolTip(4, r.description)
                for fld in r.fields:
                    fi = QTreeWidgetItem([fld.name, "", fld.bit_range, "", fld.description])
                    _mono(fi, 1)
                    _mono(fi, 2)
                    fi.setToolTip(4, fld.description)
                    ri.addChild(fi)
                pi.addChild(ri)
            self.tree.addTopLevelItem(pi)
        return True

    def _apply_filter(self, text: str) -> None:
        text = text.lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setHidden(bool(text) and text not in it.text(0).lower() and text not in it.text(4).lower())

    def _expanded(self, item: QTreeWidgetItem) -> None:
        data = item.data(0, Qt.UserRole)
        if data and data[0] == "p":
            self._read_peripheral(item)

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
        lo, length = per.span
        if length <= 0 or length > 64 * 1024:
            return
        self.session.ctl.read_memory(per.base_address + lo, length,
                                     lambda r, item=item, per=per: self._got_peripheral(item, per, r))

    def _got_peripheral(self, item: QTreeWidgetItem, per: Peripheral, rec: MiRecord) -> None:
        if rec.is_error:
            item.setText(1, "unreadable")
            return
        start, data = memory_from(rec)
        for i in range(item.childCount()):
            ri = item.child(i)
            reg = next((r for r in per.registers if r.name == ri.text(0)), None)
            if reg is None:
                continue
            off = per.register_address(reg) - start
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

    def _edit_value(self, item: QTreeWidgetItem, col: int) -> None:
        data = item.data(0, Qt.UserRole)
        if col != 1 or not data or data[0] != "r" or not self.halted or not self.device:
            return
        per = self.device.peripheral(data[1])
        reg = next((r for r in per.registers if r.name == data[2]), None) if per else None
        if not reg or reg.access == "read-only":
            return
        text, ok = QInputDialog.getText(self, f"Write {per.name}.{reg.name}", "New value (hex or decimal):",
                                        text=item.text(1))
        if not ok:
            return
        try:
            value = int(text, 0)
        except ValueError:
            return
        self.session.ctl.write_memory(per.register_address(reg), value.to_bytes(reg.byte_size, "little"),
                                      lambda _r, it=item.parent(): self._read_peripheral(it))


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

        card = QFrame()
        card.setObjectName("rtosCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(12, 10, 12, 10)
        grid.setHorizontalSpacing(18)
        self.tick_label = QLabel("—")
        self.tick_label.setObjectName("rtosTick")
        cap = QLabel("SYSTEM TICK")
        cap.setObjectName("rtosCaption")
        self.uptime = QLabel("")
        self.sched = QLabel("Scheduler: —")
        self.current = QLabel("Running: —")
        self.count = QLabel("Tasks: —")
        for w in (self.uptime, self.sched, self.current, self.count):
            w.setObjectName("rtosFact")
        grid.addWidget(cap, 0, 0)
        grid.addWidget(self.tick_label, 1, 0, 2, 1)
        grid.addWidget(self.sched, 0, 1)
        grid.addWidget(self.current, 1, 1)
        grid.addWidget(self.count, 2, 1)
        grid.addWidget(self.uptime, 3, 0, 1, 2)
        grid.setColumnStretch(1, 1)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        self.hint = QLabel("Start debugging a FreeRTOS program and halt it to see its tasks.")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("rtosHint")
        top = QHBoxLayout()
        top.addWidget(self.hint, 1)
        top.addWidget(self.refresh_btn)

        self.tree = _tree(["Task", "State", "Prio", "Stack used / size", "Free min", "TCB"])
        self.tree.setRootIsDecorated(False)
        self.tree.setItemDelegateForColumn(3, StackBarDelegate(self.tree))
        self.tree.setColumnWidth(0, 110)
        self.tree.setColumnWidth(1, 112)
        self.tree.setColumnWidth(2, 48)
        self.tree.setColumnWidth(3, 130)
        top.setContentsMargins(10, 6, 6, 6)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(card)
        lay.addLayout(top)
        lay.addWidget(self.tree, 1)

    # -------------------------------------------------------------- data
    def retheme(self) -> None:
        if self.snapshot is not None:
            self.show_snapshot(self.snapshot)
        else:
            retheme_tree(self.tree)

    def on_session_changed(self) -> None:
        self.refresh_btn.setEnabled(self.session is not None)
        if self.session is None:
            self.hint.setText("Start debugging a FreeRTOS program and halt it to see its tasks.")

    def refresh(self) -> None:
        if not self.halted or self._reading:
            return
        from forgem.debug.freertos import AsyncReader
        self._reading = True
        self.hint.setText("Reading the kernel's task lists…")
        AsyncReader(self.session.ctl, self._got).start()

    def _got(self, snap) -> None:
        self._reading = False
        self.show_snapshot(snap)

    def show_snapshot(self, snap) -> None:
        """Fill the view (also used by tests and the screenshot demo)."""
        from PySide6.QtWidgets import QProgressBar
        self.snapshot = snap
        self.tree.clear()
        if not snap.present:
            self.tick_label.setText("—")
            self.hint.setText("No FreeRTOS kernel in this program." + (f" ({snap.notes[0]})" if snap.notes else ""))
            return
        self.tick_history.append(snap.tick)
        self.tick_label.setText(f"{snap.tick:,}")
        self.sched.setText("Scheduler: " + ("● running" if snap.running else "○ not started"))
        self.current.setText(f"Running: {snap.current or '—'}")
        self.count.setText(f"Tasks: {len(snap.tasks)}")
        if snap.tick_rate_hz:
            self.uptime.setText(f"{snap.uptime_s:.3f} s since the scheduler started  ·  {snap.tick_rate_hz} Hz tick")
        else:
            self.uptime.setText("tick rate unknown")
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
