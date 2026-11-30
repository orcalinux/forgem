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
from forgem.ui.design import SPACE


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
        bar.setContentsMargins(SPACE["xs"], SPACE["xxs"], SPACE["xs"], SPACE["xxs"])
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
    """The build result: one header line, then the log.

    The header holds a status icon, the summary ("Build succeeded in 0.4 s"), the
    image sizes in the code font and a "Problems" toggle.  The parsed list of errors
    and warnings sits above the log only when there is something in it, so a clean
    build gives the whole panel to the log.

    Double-clicking a message (or a log line with ``file:line``) emits
    :attr:`locationActivated` so the editor jumps there.
    """

    locationActivated = Signal(str, int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from forgem.ui.widgets import ElidedLabel, flat_tree
        self.cwd = ""
        header = QWidget()
        header.setObjectName("buildHeader")
        header.setAttribute(Qt.WA_StyledBackground, True)
        self.status_icon = QLabel()
        self.status_icon.setFixedSize(16, 16)
        self.summary = ElidedLabel("No build yet")
        self.summary.setObjectName("buildSummary")
        self.facts = ElidedLabel()
        self.facts.setObjectName("buildFacts")
        self.problems_button = QToolButton()
        self.problems_button.setObjectName("problemsToggle")
        self.problems_button.setCheckable(True)
        self.problems_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.problems_button.setToolTip("Show or hide the list of errors and warnings")
        self.problems_button.toggled.connect(self._show_problems)
        self.problems_button.hide()
        top = QHBoxLayout(header)
        top.setContentsMargins(SPACE["lg"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        top.setSpacing(SPACE["md"])
        top.addWidget(self.status_icon, 0, Qt.AlignVCenter)
        top.addWidget(self.summary, 0, Qt.AlignVCenter)
        top.addWidget(self.facts, 1, Qt.AlignVCenter)
        top.addWidget(self.problems_button, 0, Qt.AlignVCenter)
        self.log = LogView()
        self.log.lineClicked.connect(self._log_clicked)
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
        self.problems.hide()
        self.split = QSplitter(Qt.Vertical)
        self.split.addWidget(self.problems)
        self.split.addWidget(self.log)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(1)
        self.split.setStretchFactor(0, 2)
        self.split.setStretchFactor(1, 3)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(header)
        lay.addWidget(self.split, 1)

    def start(self, title: str, cwd: str) -> None:
        self.cwd = cwd
        self.log.clear()
        self.problems.clear()
        self._update_problems_button()
        self.summary.setText(title)
        self.facts.setText("")
        self.status_icon.clear()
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
        self._update_problems_button()
        if self.problems.topLevelItemCount():
            self.problems_button.setChecked(True)

    def _update_problems_button(self) -> None:
        n = self.problems.topLevelItemCount()
        errors = sum(1 for i in range(n) if self.problems.topLevelItem(i).text(0) == "✖")
        from forgem.ui.icons import icon
        self.problems_button.setText(f"Problems  {n}")
        self.problems_button.setIcon(icon("error" if errors else "warning"))
        self.problems_button.setVisible(n > 0)
        if not n:
            self.problems_button.setChecked(False)
            self.problems.hide()

    def _show_problems(self, show: bool) -> None:
        self.problems.setVisible(show and self.problems.topLevelItemCount() > 0)

    def set_summary(self, text: str, ok: bool) -> None:
        """``text`` is the builder's one-line summary: "result | sizes" (the sizes part is optional)."""
        self._summary = (text, ok)
        head, _sep, rest = text.partition("|")
        self.summary.setText(head.strip())
        import re
        self.facts.setText(re.sub(r"\s{2,}", "   ", rest.strip()))
        self.facts.setToolTip(rest.strip())
        self.summary.setToolTip(text)
        from forgem.ui.icons import render
        from forgem.ui.widgets import set_state
        self.status_icon.setPixmap(render("ok" if ok else "error", 16, scale=self.devicePixelRatioF()))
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
        self._update_problems_button()
        if self._summary:
            self.set_summary(*self._summary)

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
        lay.setSpacing(SPACE["xxs"])
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.setContentsMargins(SPACE["xs"], 0, SPACE["xs"], SPACE["xs"])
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
