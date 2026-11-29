"""Bottom panels: Output log, Build messages and the Debug console."""

from __future__ import annotations

import html
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextCursor
from PySide6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QSplitter,
                               QTextEdit, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.core.diagnostics import Diagnostic, parse_line
from forgem.ui import themes
from forgem.ui.editor import editor_font


class LogView(QTextEdit):
    """Read-only, coloured, auto-scrolling log."""

    lineClicked = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QTextEdit.NoWrap)
        self.setFont(editor_font(size=10))
        self.document().setMaximumBlockCount(20000)
        from collections import deque
        #: (text, kind) of every line, so a theme switch can recolour the whole log
        self._lines: deque[tuple[str, str]] = deque(maxlen=20000)

    def clear(self) -> None:
        self._lines.clear()
        super().clear()

    def retheme(self) -> None:
        """Redraw every line in the current theme's colours (colours are baked into the text)."""
        lines = list(self._lines)
        super().clear()
        for text, kind in lines:
            self._insert(text, kind)

    def append_line(self, text: str, kind: str = "out") -> None:
        self._lines.append((text, kind))
        self._insert(text, kind)

    def _insert(self, text: str, kind: str) -> None:
        t = themes.current()
        color = {"cmd": t.dim_text, "error": t.error, "warning": t.warning, "ok": t.success,
                 "info": t.function, "out": t.text}.get(kind, t.text)
        if kind == "out":
            low = text.lower()
            if "error" in low:
                color = t.error
            elif "warning" in low:
                color = t.warning
        bold = kind in ("ok", "error") and not text.startswith(" ")  # summary lines only
        safe = html.escape(text).replace(" ", "&nbsp;")
        style = f"color:{color};" + ("font-weight:bold;" if bold else "")
        cur = self.textCursor()
        cur.movePosition(QTextCursor.End)
        if not self.document().isEmpty():
            cur.insertBlock()
        cur.insertHtml(f'<span style="{style}">{safe}</span>')
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        cur = self.cursorForPosition(event.position().toPoint())
        self.lineClicked.emit(cur.block().text())
        super().mouseDoubleClickEvent(event)


class OutputPanel(QWidget):
    """General log: flashing, tools, messages from ForgeM itself."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.log = LogView()
        clear = QToolButton(text="Clear")
        clear.clicked.connect(self.log.clear)
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 2)
        bar.addStretch(1)
        bar.addWidget(clear)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(bar)
        lay.addWidget(self.log, 1)

    def retheme(self) -> None:
        self.log.retheme()

    def write(self, text: str, kind: str = "out") -> None:
        for line in text.splitlines() or [""]:
            self.log.append_line(line, kind)


class BuildPanel(QWidget):
    """Raw build log next to a parsed list of errors and warnings.

    Double-clicking a message (or a log line with ``file:line``) emits
    :attr:`locationActivated` so the editor jumps there.
    """

    locationActivated = Signal(str, int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.cwd = ""
        self.summary = QLabel("No build yet")
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.summary.setWordWrap(True)          # a long summary wraps instead of widening the window
        self.summary.setMinimumWidth(0)
        self.log = LogView()
        self.log.lineClicked.connect(self._log_clicked)
        from forgem.ui.widgets import flat_tree
        self.problems = flat_tree(["", "Message", "File", "Line"])
        self.problems.setRootIsDecorated(False)
        self._summary: tuple[str, bool] | None = None
        hdr = self.problems.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.problems.itemActivated.connect(self._problem_activated)
        self.problems.itemDoubleClicked.connect(self._problem_activated)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.problems)
        split.addWidget(self.log)
        split.setSizes([500, 500])
        split.setHandleWidth(1)
        top = QHBoxLayout()
        top.setContentsMargins(10, 5, 10, 5)
        top.addWidget(self.summary, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(top)
        lay.addWidget(split, 1)

    def start(self, title: str, cwd: str) -> None:
        self.cwd = cwd
        self.log.clear()
        self.problems.clear()
        self.summary.setText(title)
        from forgem.ui.widgets import set_state
        set_state(self.summary, "state", "")

    def append(self, kind: str, text: str) -> None:
        self.log.append_line(text, kind)

    def set_diagnostics(self, diags: list[Diagnostic]) -> None:
        t = themes.current()
        self.problems.clear()
        for d in diags:
            if d.severity == "note":
                continue
            mark = "✖" if d.severity == "error" else "▲"
            item = QTreeWidgetItem([mark, d.message, os.path.basename(d.file) if d.file else "",
                                    str(d.line) if d.line else ""])
            item.setForeground(0, QColor(t.error if d.severity == "error" else t.warning))
            item.setToolTip(1, d.message)
            item.setToolTip(2, d.file)
            item.setData(0, Qt.UserRole, (d.file, d.line, d.column))
            self.problems.addTopLevelItem(item)

    def set_summary(self, text: str, ok: bool) -> None:
        self._summary = (text, ok)
        self.summary.setText(text)
        from forgem.ui.widgets import set_state
        set_state(self.summary, "state", "ok" if ok else "error")
        f = self.summary.font()
        f.setWeight(QFont.DemiBold)
        self.summary.setFont(f)

    def retheme(self) -> None:
        self.log.retheme()
        t = themes.current()
        for i in range(self.problems.topLevelItemCount()):
            it = self.problems.topLevelItem(i)
            it.setForeground(0, QColor(t.error if it.text(0) == "✖" else t.warning))

    def _problem_activated(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        file, line, col = item.data(0, Qt.UserRole)
        if file:
            self.locationActivated.emit(file, line, col)

    def _log_clicked(self, text: str) -> None:
        d = parse_line(text.strip(), self.cwd)
        if d and d.file:
            self.locationActivated.emit(d.file, d.line, d.column)


class DebugConsole(QWidget):
    """GDB console: shows GDB output and accepts CLI commands."""

    commandEntered = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFont(editor_font(size=10))
        self.view.setMaximumBlockCount(20000)
        self.input = QLineEdit(placeholderText="GDB command (e.g. 'info registers', 'monitor reset halt', 'p g_ticks')")
        self.input.setFont(editor_font(size=10))
        self.input.returnPressed.connect(self._enter)
        self.history: list[str] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.setContentsMargins(4, 0, 4, 4)
        prompt = QLabel("(gdb)")
        prompt.setFont(QFont(self.input.font()))
        row.addWidget(prompt)
        row.addWidget(self.input, 1)
        lay.addLayout(row)

    def write(self, text: str) -> None:
        self.view.moveCursor(QTextCursor.End)
        self.view.insertPlainText(text if text.endswith("\n") else text + "\n")
        self.view.moveCursor(QTextCursor.End)

    def write_raw(self, text: str) -> None:
        """Append exactly ``text`` (serial output arrives in pieces, not lines)."""
        self.view.moveCursor(QTextCursor.End)
        self.view.insertPlainText(text.replace("\r\n", "\n").replace("\n\r", "\n").replace("\r", ""))
        self.view.moveCursor(QTextCursor.End)

    def _enter(self) -> None:
        cmd = self.input.text().strip()
        if not cmd:
            return
        self.history.append(cmd)
        self.input.clear()
        self.write(f"(gdb) {cmd}")
        self.commandEntered.emit(cmd)
