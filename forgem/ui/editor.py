"""The code editor: tabs of :class:`CodeEditor` widgets plus a find/replace bar.

:class:`CodeEditor` is a ``QPlainTextEdit`` with a gutter that shows

* line numbers,
* breakpoints (click the gutter to toggle; red dots),
* build diagnostics (error/warning markers; hover for the message),
* the current execution position while debugging (orange arrow).

Breakpoint and diagnostic line numbers follow edits: when lines are inserted
or deleted above them they move with the text.

:class:`EditorTabs` owns all open editors, keeps breakpoints per file even
while a file is closed, and emits signals the main window connects to.
"""

from __future__ import annotations

import os
import re

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QKeySequence, QPainter, QPolygonF, QShortcut,
                           QTextCharFormat, QTextCursor, QTextDocument, QTextFormat)
from PySide6.QtCore import QPointF, QRegularExpression
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QTabWidget, QTextEdit, QToolButton, QVBoxLayout, QWidget)

from forgem.ui import themes, transient
from forgem.ui.highlighter import CodeHighlighter, language_for
from forgem.ui.icons import file_icon

GUTTER_MARKER_WIDTH = 18


def editor_font(family: str = "", size: int = 11) -> QFont:
    """The code font: the person's choice, else the design system's (JetBrains Mono, Cascadia...)."""
    from forgem.ui import design
    font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
    if family and family.lower() != "monospace":
        font.setFamily(family)
    else:
        font.setFamily(design.code_family())
    font.setPointSize(size)
    font.setStyleHint(QFont.Monospace)
    font.setFixedPitch(True)
    font.setHintingPreference(QFont.PreferNoHinting)
    # No programming ligatures: in C "->", "<=" and "!=" must look like what was typed.
    for tag in ("liga", "calt", "dlig"):
        try:
            font.setFeature(QFont.Tag(tag), 0)
        except (AttributeError, TypeError, ValueError):
            break
    return font


class _Gutter(QWidget):
    """Line numbers + markers; all painting is delegated to the editor."""

    def __init__(self, editor: "CodeEditor") -> None:
        super().__init__(editor)
        self.editor = editor
        self._card = None                       # diagnostics hover card
        self.setMouseTracking(True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        self.editor.paint_gutter(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            line = self.editor.line_at_y(event.position().y())
            if line:
                self.editor.toggle_breakpoint(line)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        line = self.editor.line_at_y(event.position().y())
        msgs = [m for (ln, _sev, m) in self.editor.diagnostics if ln == line]
        if self._card is None:
            if not msgs:
                return
            self._card = transient.HoverCard(self)
        if msgs:
            import html
            t = themes.current()
            self._card.show_text(event.globalPosition().toPoint(), "<br>".join(
                f"<span style='color:{t.error}'>{html.escape(m)}</span>" for m in msgs))
        else:
            self._card.hide()


class CodeEditor(QPlainTextEdit):
    """Code editor with gutter markers and code intelligence.

    Code intelligence (when :attr:`intel` is set by :class:`EditorTabs`):

    * hover a name: its declaration, documentation comment and location;
      hover a number: decimal / hex / binary; hover an ``#include``: the file;
    * Ctrl+hover underlines what can be opened, Ctrl+click (or F12) opens it:
      the header of an ``#include``, or the definition of a name;
    * suggestions: Ctrl+Space, or automatically after three letters or after
      ``.``/``->`` (struct members); Enter/Tab accepts, Esc closes;
    * typing ``(`` after a function shows its parameters.
    """

    breakpointToggled = Signal(str, int, bool)  # path, line, enabled
    modifiedChanged = Signal(bool)
    #: path, line, column - open this location (go to definition / #include)
    definitionRequested = Signal(str, int, int)

    def __init__(self, path: str = "", tab_width: int = 4, parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.tab_width = tab_width
        self.breakpoints: set[int] = set()
        self.diagnostics: list[tuple[int, str, str]] = []  # (line, severity, message)
        self.exec_line = 0
        self._block_count = 1
        self.intel = None                      # forgem.ui.code_intel.CodeIntel
        self._popup = None
        self._link: tuple[int, int] | None = None   # document positions underlined while Ctrl is held
        self._hint_open = False
        self._hover = None                     # transient.HoverCard for hover help
        #: debugger: ``fn(expression, callback(value or None))`` while the target is halted, else None
        self.evaluator = None
        self._hover_word = ""                  # what the visible hover card is about
        self._hover_pos = None
        self._hint = None                      # transient.HoverCard for parameter hints
        self._complete_timer = QTimer(self)
        self._complete_timer.setSingleShot(True)
        self._complete_timer.setInterval(140)
        self._complete_timer.timeout.connect(lambda: self.show_completions(auto=True))
        self._reindex_timer = QTimer(self)
        self._reindex_timer.setSingleShot(True)
        self._reindex_timer.setInterval(900)
        self._reindex_timer.timeout.connect(self._reindex)
        self.textChanged.connect(self._reindex_timer.start)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFont(editor_font())
        self.setCursorWidth(2)
        self.setFrameShape(QPlainTextEdit.NoFrame)
        self.gutter = _Gutter(self)
        self.highlighter = CodeHighlighter(self.document(), language_for(path))
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self.refresh_selections)
        self.document().contentsChange.connect(self._on_contents_change)
        self.document().modificationChanged.connect(self.modifiedChanged)
        self._update_gutter_width()
        self.refresh_selections()

    # ------------------------------------------------------------ file I/O
    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            text = fh.read()
        self.path = path
        self.setPlainText(text.replace("\r\n", "\n"))
        self._block_count = self.blockCount()
        self.document().setModified(False)
        self.highlighter.set_language(language_for(path))

    def save(self, path: str | None = None) -> None:
        path = path or self.path
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(self.toPlainText())
        self.path = path
        self.document().setModified(False)

    @property
    def is_modified(self) -> bool:
        return self.document().isModified()

    # ------------------------------------------------------- appearance API
    def apply_settings(self, family: str, size: int, tab_width: int) -> None:
        self.setFont(editor_font(family, size))
        self.tab_width = tab_width
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * tab_width)
        self._update_gutter_width()

    def retheme(self) -> None:
        self.highlighter.rebuild_rules()
        self.highlighter.rehighlight()
        self.refresh_selections()
        self.gutter.update()

    # ------------------------------------------------------------- gutter
    def gutter_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return GUTTER_MARKER_WIDTH + 8 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, *_args) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _update_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def line_at_y(self, y: float) -> int:
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid():
            bottom = top + self.blockBoundingRect(block).height()
            if top <= y < bottom:
                return block.blockNumber() + 1
            block = block.next()
            top = bottom
        return 0

    def paint_gutter(self, event) -> None:
        t = themes.current()
        p = QPainter(self.gutter)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(event.rect(), QColor(t.gutter_bg))
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        fm = self.fontMetrics()
        h = fm.height()
        width = self.gutter.width()
        diag_lines: dict[int, str] = {}
        for ln, sev, _m in self.diagnostics:
            if diag_lines.get(ln) != "error":
                diag_lines[ln] = sev
        cur = self.textCursor().blockNumber() + 1
        while block.isValid() and top <= event.rect().bottom():
            line = block.blockNumber() + 1
            if block.isVisible():
                cy = top + h / 2
                if line in self.breakpoints:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(t.error))
                    p.drawEllipse(QPointF(GUTTER_MARKER_WIDTH / 2 + 1, cy), h * 0.33, h * 0.33)
                elif line in diag_lines:
                    sev = diag_lines[line]
                    color = t.error if sev == "error" else t.warning
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(color))
                    s = h * 0.28
                    x = GUTTER_MARKER_WIDTH / 2 + 1
                    p.drawPolygon(QPolygonF([QPointF(x, cy - s), QPointF(x + s, cy), QPointF(x, cy + s),
                                             QPointF(x - s, cy)]))
                if line == self.exec_line:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(t.p.exec_marker))
                    x0 = 3
                    p.drawPolygon(QPolygonF([QPointF(x0, cy - h * 0.3), QPointF(x0 + 8, cy - h * 0.3),
                                             QPointF(x0 + 14, cy), QPointF(x0 + 8, cy + h * 0.3),
                                             QPointF(x0, cy + h * 0.3)]))
                p.setPen(QColor(t.p.gutter_fg_active if line == cur else t.gutter_fg))
                p.drawText(QRect(0, int(top), width - 6, h), Qt.AlignRight | Qt.AlignVCenter, str(line))
            top += self.blockBoundingRect(block).height()
            block = block.next()
        p.end()

    # ----------------------------------------------------------- markers
    def toggle_breakpoint(self, line: int) -> None:
        on = line not in self.breakpoints
        (self.breakpoints.add if on else self.breakpoints.discard)(line)
        self.gutter.update()
        self.breakpointToggled.emit(self.path, line, on)

    def set_breakpoints(self, lines: set[int]) -> None:
        self.breakpoints = set(lines)
        self.gutter.update()

    def set_diagnostics(self, diags: list[tuple[int, str, str]]) -> None:
        self.diagnostics = list(diags)
        self.refresh_selections()
        self.gutter.update()

    def set_exec_line(self, line: int) -> None:
        self.exec_line = line
        self.refresh_selections()
        self.gutter.update()
        if line:
            self.go_to_line(line, focus=False)

    def _on_contents_change(self, pos: int, removed: int, added: int) -> None:
        """Shift line-based markers when lines are inserted or deleted."""
        new_count = self.blockCount()
        delta = new_count - self._block_count
        self._block_count = new_count
        if not delta:
            return
        line = self.document().findBlock(pos).blockNumber() + 1

        def shift(n: int) -> int | None:
            if n <= line:
                return n
            moved = n + delta
            return moved if moved > line else None  # deleted together with its line

        self.breakpoints = {m for m in (shift(b) for b in self.breakpoints) if m}
        self.diagnostics = [(m, s, t) for (m, s, t) in ((shift(ln), s, t) for ln, s, t in self.diagnostics) if m]
        self.gutter.update()

    def refresh_selections(self) -> None:
        """Current-line, execution-line and diagnostic underline highlights."""
        t = themes.current()
        sels = []
        if not self.isReadOnly():
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(QColor(t.current_line))
            s.format.setProperty(QTextFormat.FullWidthSelection, True)
            s.cursor = self.textCursor()
            s.cursor.clearSelection()
            sels.append(s)
        for ln, sev, _m in self.diagnostics:
            block = self.document().findBlockByNumber(ln - 1)
            if not block.isValid():
                continue
            s = QTextEdit.ExtraSelection()
            s.format.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            s.format.setUnderlineColor(QColor(t.error if sev == "error" else t.warning))
            cur = QTextCursor(block)
            cur.movePosition(QTextCursor.StartOfBlock)
            text = block.text()
            cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, len(text) - len(text.lstrip()))
            cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            s.cursor = cur
            sels.append(s)
        if self.exec_line:
            block = self.document().findBlockByNumber(self.exec_line - 1)
            if block.isValid():
                s = QTextEdit.ExtraSelection()
                s.format.setBackground(QColor(t.exec_line))
                s.format.setProperty(QTextFormat.FullWidthSelection, True)
                s.cursor = QTextCursor(block)
                sels.append(s)
        for pos in self._matching_brackets():
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(QColor(t.p.bracket_match))
            cur = QTextCursor(self.document())
            cur.setPosition(pos)
            cur.setPosition(pos + 1, QTextCursor.KeepAnchor)
            s.cursor = cur
            sels.append(s)
        if self._link:
            s = QTextEdit.ExtraSelection()
            s.format.setFontUnderline(True)
            s.format.setForeground(QColor(t.accent))
            cur = QTextCursor(self.document())
            cur.setPosition(self._link[0])
            cur.setPosition(self._link[1], QTextCursor.KeepAnchor)
            s.cursor = cur
            sels.append(s)
        self.setExtraSelections(sels)

    _PAIRS = {"(": ")", "[": "]", "{": "}"}
    _CLOSERS = {")": "(", "]": "[", "}": "{"}

    def _matching_brackets(self) -> list[int]:
        """Positions of the bracket at/before the cursor and its partner ([] when none).

        Scans at most 20 000 characters so huge files stay responsive."""
        doc = self.document()
        pos = self.textCursor().position()
        for at in (pos, pos - 1):
            if at < 0:
                continue
            ch = doc.characterAt(at)
            if ch in self._PAIRS or ch in self._CLOSERS:
                forward = ch in self._PAIRS
                mate = self._PAIRS.get(ch) or self._CLOSERS[ch]
                depth, i, step, n = 0, at, (1 if forward else -1), doc.characterCount()
                for _ in range(20000):
                    i += step
                    if i < 0 or i >= n:
                        break
                    c = doc.characterAt(i)
                    if c == ch:
                        depth += 1
                    elif c == mate:
                        if depth == 0:
                            return [at, i]
                        depth -= 1
                return []
        return []

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        self._paint_indent_guides(event)

    def _paint_indent_guides(self, event) -> None:
        """Thin vertical guides at each indentation level of the visible lines."""
        t = themes.current()
        step = self.fontMetrics().horizontalAdvance(" ") * max(1, self.tab_width)
        if step <= 0:
            return
        p = QPainter(self.viewport())
        p.setPen(QColor(t.p.indent_guide))
        off = self.contentOffset()
        x0 = off.x() + self.document().documentMargin()
        block = self.firstVisibleBlock()
        bottom = event.rect().bottom()
        last_levels = 0
        while block.isValid():
            geo = self.blockBoundingGeometry(block).translated(off)
            if geo.top() > bottom:
                break
            text = block.text()
            if text.strip():
                stripped = text.lstrip(" \t")
                indent = text[:len(text) - len(stripped)].expandtabs(self.tab_width)
                last_levels = len(indent) // self.tab_width
            # A line indented N levels gets guides at levels 1..N-1 (none at column 0);
            # blank lines continue the guides of the line above.
            for k in range(1, last_levels):
                x = int(x0 + k * step) + 1
                p.drawLine(x, int(geo.top()), x, int(geo.bottom()))
            block = block.next()
        p.end()

    # --------------------------------------------------------- navigation
    def go_to_line(self, line: int, column: int = 0, focus: bool = True) -> None:
        block = self.document().findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        cur = QTextCursor(block)
        if column > 1:
            cur.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, min(column - 1, block.length() - 1))
        self.setTextCursor(cur)
        self.centerCursor()
        if focus:
            self.setFocus()

    def cursor_line_col(self) -> tuple[int, int]:
        c = self.textCursor()
        return c.blockNumber() + 1, c.positionInBlock() + 1

    def word_under_cursor(self) -> str:
        c = self.textCursor()
        if c.hasSelection():
            return c.selectedText()
        c.select(QTextCursor.WordUnderCursor)
        return c.selectedText()

    # ------------------------------------------------------------ editing
    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        popup = self._popup
        if popup is not None and popup.isVisible():
            if key in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown):
                popup.move_selection({Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_PageUp: -8, Qt.Key_PageDown: 8}[key])
                return
            if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab):
                popup.accept()
                return
            if key == Qt.Key_Escape:
                popup.hide()
                return
        if key == Qt.Key_Escape and (self._hint_open or self.hover_visible()):
            self.hide_popups()
            return
        if key == Qt.Key_Control:
            self._update_link(self.viewport().mapFromGlobal(self.cursor().pos()), True)
        self._editing_key(event)
        text = event.text()
        if popup is not None and popup.isVisible():
            prefix, _member = self._prefix_at_cursor()
            if prefix or _member:
                self.show_completions(auto=False, keep_open=True)
            else:
                popup.hide()
        elif text and (text.isalnum() or text in "_.>") and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self._complete_timer.start()
        if text == "(":
            self._show_parameter_hint()
        elif text == ")" and self._hint_open:
            if self._hint is not None:
                self._hint.hide()
            self._hint_open = False

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Control:
            self._set_link(None)
        super().keyReleaseEvent(event)

    def _editing_key(self, event) -> None:
        """Indentation-aware typing (the editor's own key handling)."""
        key = event.key()
        if key == Qt.Key_Tab and not event.modifiers():
            self.insertPlainText(" " * self.tab_width)
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers():
            text = self.textCursor().block().text()
            indent = text[: len(text) - len(text.lstrip())]
            if text.rstrip().endswith("{"):
                indent += " " * self.tab_width
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        if key == Qt.Key_BraceRight:
            cur = self.textCursor()
            line = cur.block().text()
            if not line.strip() and len(line) >= self.tab_width and cur.positionInBlock() == len(line):
                for _ in range(self.tab_width):
                    cur.deletePreviousChar()
        super().keyPressEvent(event)

    # --------------------------------------------------- code intelligence
    def _reindex(self) -> None:
        if self.intel is not None and self.path:
            self.intel.update_text(self.path, self.toPlainText())

    def local_symbols(self, position: int | None = None):
        """Parameters and local variables visible at the cursor (or ``position``)."""
        from forgem.core.symbols import locals_at
        pos = self.textCursor().position() if position is None else position
        try:
            return locals_at(self.toPlainText(), pos, self.path)
        except (ValueError, IndexError, re.error):
            return []

    def _local_named(self, word: str, position: int):
        sym = next((s for s in self.local_symbols(position) if s.name == word), None)
        if sym is None:
            # in a function's header (its parameter list): look from the start of its body
            text = self.toPlainText()
            brace = text.find("{", position)
            if brace > 0 and ";" not in text[position:brace] and "}" not in text[position:brace]:
                sym = next((s for s in self.local_symbols(brace + 1) if s.name == word and s.kind == "param"),
                           None)
        return sym

    def _document_words(self) -> set[str]:
        return set(re.findall(r"[A-Za-z_]\w{2,}", self.toPlainText()[:400_000]))

    def _prefix_at_cursor(self) -> tuple[str, bool]:
        c = self.textCursor()
        before = c.block().text()[:c.positionInBlock()]
        m = re.search(r"[A-Za-z_]\w*$", before)
        prefix = m.group(0) if m else ""
        member = bool(re.search(r"(\.|->)\s*[A-Za-z_]?\w*$", before)) and not re.search(r"\d\.\w*$", before)
        return prefix, member

    def show_completions(self, auto: bool = False, keep_open: bool = False) -> None:
        """Ctrl+Space (or typing): suggestion list for the word at the cursor."""
        from forgem.ui.code_intel import CodeIntel, CompletionPopup
        prefix, member = self._prefix_at_cursor()
        line = self.textCursor().block().text().lstrip()
        if auto and (line.startswith(("//", "/*", "*")) or (len(prefix) < 3 and not member)):
            if self._popup:
                self._popup.hide()
            return
        intel = self.intel or CodeIntel(self)
        local_syms = self.local_symbols()
        member_of = ""
        if member:
            from forgem.core.symbols import object_type
            c0 = self.textCursor()
            before = c0.block().text()[:c0.positionInBlock()]
            om = re.search(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*(?:\.|->)\s*\w*$", before)
            if om:
                member_of = object_type(intel.index, local_syms, om.group(1))
        items = intel.completions(prefix, self._document_words(), members=member, locals_=local_syms,
                                  member_of=member_of)
        if not items:
            if self._popup:
                self._popup.hide()
            return
        if self._popup is None:
            self._popup = CompletionPopup(self)
        c = self.textCursor()
        c.movePosition(QTextCursor.Left, QTextCursor.MoveAnchor, len(prefix))
        self._popup.show_items(items, prefix, self.cursorRect(c))

    def insert_completion(self, name: str, kind: str, sym=None) -> None:
        prefix, _m = self._prefix_at_cursor()
        c = self.textCursor()
        c.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(prefix))
        c.insertText(name)
        takes_args = kind in ("function", "prototype") or (
            kind == "macro" and sym is not None and re.match(rf"#define {re.escape(name)}\(", sym.signature or ""))
        if takes_args and not c.block().text()[c.positionInBlock():].startswith("("):
            c.insertText("()")
            c.movePosition(QTextCursor.Left)
            self.setTextCursor(c)
            self._show_parameter_hint(name)
        else:
            self.setTextCursor(c)

    def _show_parameter_hint(self, name: str = "") -> None:
        if self.intel is None:
            return
        if not name:
            c = self.textCursor()
            before = c.block().text()[:c.positionInBlock()]
            m = re.search(r"([A-Za-z_]\w*)\s*\($", before)
            if not m:
                return
            name = m.group(1)
        defs = [d for d in self.intel.definitions(name, self.path)
                if d.kind in ("function", "prototype", "macro") and "(" in (d.signature or "")]
        if not defs:
            return
        import html
        sig = html.escape(defs[0].signature)
        doc = self.intel.index.doc_for(name)
        tip = f"<pre style='margin:0'>{sig}</pre>" + (f"<span style='color:gray'>{html.escape(doc.splitlines()[0])}"
                                                      f"</span>" if doc else "")
        r = self.cursorRect()
        if self._hint is None:
            self._hint = transient.HoverCard(self.viewport(), pointer_bound=False)
            self._hint.setObjectName("signatureHint")
        above = self.viewport().mapToGlobal(r.topLeft())
        above.setY(above.y() - 2 * r.height() - 30)      # just above the line being typed
        self._hint_open = self._hint.show_text(above, tip)

    def target_at(self, pos) -> tuple[str, int, int, int, int] | None:
        """What is clickable at a viewport position: (path, line, column, start, end) in the document."""
        if self.intel is None:
            return None
        c = self.cursorForPosition(pos)
        block = c.block()
        text = block.text()
        path, name = self.intel.include_target(text, self.path)
        if name:
            start = block.position() + text.find(name)
            return (path, 1, 1, start, start + len(name)) if path else None
        from forgem.core.symbols import identifier_at
        word, a, b = identifier_at(text, c.positionInBlock())
        if not word:
            return None
        loc = self._local_named(word, block.position() + a)
        if loc is not None:
            if loc.line == block.blockNumber() + 1:
                return None                     # already at its declaration
            return self.path, loc.line, loc.column, block.position() + a, block.position() + b
        defs = self.intel.definitions(word, self.path)
        if not defs:
            return None
        here = (os.path.normpath(self.path), block.blockNumber() + 1)
        best = next((d for d in defs if (os.path.normpath(d.file), d.line) != here), defs[0])
        return best.file, best.line, best.column, block.position() + a, block.position() + b

    def _set_link(self, span) -> None:
        if span != self._link:
            self._link = span
            self.viewport().setCursor(Qt.PointingHandCursor if span else Qt.IBeamCursor)
            self.refresh_selections()

    def _update_link(self, pos, ctrl: bool) -> None:
        t = self.target_at(pos) if ctrl else None
        self._set_link((t[3], t[4]) if t else None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._update_link(event.position().toPoint(), bool(event.modifiers() & Qt.ControlModifier))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ControlModifier:
            t = self.target_at(event.position().toPoint())
            if t:
                self._set_link(None)
                self.definitionRequested.emit(t[0], t[1], t[2])
                event.accept()
                return
        self.hide_popups()
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_link(None)
        super().leaveEvent(event)

    def go_to_definition(self) -> bool:
        """F12: open the #include or definition at the text cursor; a menu when there are several."""
        if self.intel is None:
            return False
        c = self.textCursor()
        text = c.block().text()
        path, name = self.intel.include_target(text, self.path)
        if name:
            if path:
                self.definitionRequested.emit(path, 1, 1)
                return True
            self.show_hover(self.viewport().mapToGlobal(self.cursorRect().bottomLeft()),
                            f"{name} was not found in the include paths")
            return False
        from forgem.core.symbols import identifier_at
        word, _a, _b = identifier_at(text, c.positionInBlock())
        loc = self._local_named(word, c.block().position() + _a) if word else None
        if loc is not None and loc.line != c.blockNumber() + 1:
            self.definitionRequested.emit(self.path, loc.line, loc.column)
            return True
        defs = self.intel.definitions(word, self.path) if word else []
        here = (os.path.normpath(self.path), c.blockNumber() + 1)
        places = []
        for d in defs:
            key = (os.path.normpath(d.file), d.line)
            if key != here and key not in [(os.path.normpath(p.file), p.line) for p in places]:
                places.append(d)
        if not places:
            return False
        from forgem.core.symbols import KIND_ORDER
        real = [d for d in places if d.is_definition] or places
        best_rank = min(KIND_ORDER.get(d.kind, 9) for d in real)
        best = [d for d in real if KIND_ORDER.get(d.kind, 9) == best_rank]
        if len(best) == 1:                 # e.g. the function body wins over macros and prototypes
            d = best[0]
            self.definitionRequested.emit(d.file, d.line, d.column)
            return True
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for d in places[:20]:
            a = menu.addAction(f"{os.path.basename(d.file)}:{d.line}   {d.kind}   {d.signature[:60]}")
            a.setToolTip(d.file)
            a.triggered.connect(lambda _c=False, d=d: self.definitionRequested.emit(d.file, d.line, d.column))
        menu.exec(self.viewport().mapToGlobal(self.cursorRect().bottomLeft()))
        return True

    def viewportEvent(self, event) -> bool:  # noqa: N802
        if event.type() == QEvent.ToolTip:
            tok = transient.token()               # a dismissal while we compute makes this stale
            tip = self.hover_text(event.pos())
            word = self._debug_word_at(event.pos()) if self.evaluator else ""
            if word and not tip:
                import html as _html
                tip = f"<code>{_html.escape(word)}</code>"
            if tip:
                shown = self.show_hover(event.globalPos(), tip, self._word_rect(event.pos()), tok)
                self._hover_word, self._hover_pos = (word, event.globalPos()) if shown else ("", None)
                if shown and word:
                    self._ask_debugger(word, tip, tok)
            elif self._hover is not None:
                self._hover.hide()
            return True
        return super().viewportEvent(event)

    # ------------------------------------------------------ debugger values
    def _debug_word_at(self, pos) -> str:
        """The C expression to evaluate under the mouse: an identifier, with ``a.b`` / ``p->b`` chains."""
        c = self.cursorForPosition(pos)
        text = c.block().text()
        col = c.positionInBlock()
        for m in re.finditer(r"[A-Za-z_]\w*(?:\s*(?:\.|->)\s*[A-Za-z_]\w*)*", text):
            if m.start() <= col <= m.end():
                expr = m.group(0)
                # only up to the part under the mouse: hovering 'a' in 'a->b' evaluates 'a'
                parts = re.split(r"(\s*(?:\.|->)\s*)", expr)
                out, pos_ = "", m.start()
                for part in parts:
                    out += part
                    pos_ += len(part)
                    if pos_ >= col and not re.fullmatch(r"\s*(?:\.|->)\s*", part):
                        break
                from forgem.core.symbols import C_KEYWORDS
                return "" if out in C_KEYWORDS else out
        return ""

    def _ask_debugger(self, word: str, base_html: str, tok: int) -> None:
        """Ask the halted target for the value of ``word``; the answer arrives later."""
        def arrived(value) -> None:
            # Stale answers are dropped: the card was dismissed (minimize, app switch, Escape, tab
            # switch, debug end...), moved to another word, or this editor is gone.
            try:
                if not transient.still_valid(tok) or not self.hover_visible() or self._hover_word != word:
                    return
            except RuntimeError:
                return
            if value is None:
                return
            import html as _html
            line = (f"<div style='margin-top:4px'><span style='color:{themes.current().dim_text}'>value</span>"
                    f"&nbsp; <code><b>{_html.escape(str(value))}</b></code></div>")
            self.show_hover(self._hover_pos, base_html + line, self._hover.anchor_rect, tok)
        try:
            self.evaluator(word, arrived)
        except Exception:                          # a debugger that just went away: no value, no crash
            pass

    # ------------------------------------------------------ transient popups
    def show_hover(self, global_pos, html: str, anchor_rect=None, tok: int | None = None) -> bool:
        """Show hover help in the window's overlay card (never a separate top-level window)."""
        if self._hover is None:
            self._hover = transient.HoverCard(self.viewport())
        return self._hover.show_text(global_pos, html, anchor_rect, tok)

    def hover_visible(self) -> bool:
        return self._hover is not None and self._hover.isVisible()

    def _word_rect(self, pos) -> QRect:
        """Viewport rectangle of the word under ``pos`` (the hover card belongs to it)."""
        from forgem.core.symbols import identifier_at
        c = self.cursorForPosition(pos)
        text = c.block().text()
        word, a, b = identifier_at(text, c.positionInBlock())
        if not word:
            r = self.cursorRect(c)
            return QRect(r.x() - 8, r.y(), 16, r.height())
        ca, cb = QTextCursor(c.block()), QTextCursor(c.block())
        ca.setPosition(c.block().position() + a)
        cb.setPosition(c.block().position() + b)
        ra, rb = self.cursorRect(ca), self.cursorRect(cb)
        return QRect(ra.left(), ra.top(), max(4, rb.left() - ra.left()), ra.height())

    def hide_popups(self) -> None:
        """Close this editor's suggestion list, hover card and parameter hint, and cancel the
        pending suggestion timer so nothing opens after the context is gone."""
        self._complete_timer.stop()
        self._hover_word = ""
        for p in (self._popup, self._hover, self._hint):
            if p is not None:
                p.hide()
        self._hint_open = False

    def focusOutEvent(self, event) -> None:  # noqa: N802
        # A real focus change (another panel, another window) ends typing popups;
        # popup-reason focus changes (menus) don't.
        if event.reason() not in (Qt.PopupFocusReason,):
            self._complete_timer.stop()
            if self._popup is not None:
                self._popup.hide()
            if self._hint is not None:
                self._hint.hide()
            self._hint_open = False
        super().focusOutEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self.hide_popups()
        super().hideEvent(event)

    def hover_text(self, pos) -> str:
        """Rich hover help for the word under the mouse ("" = nothing to say)."""
        import html
        c = self.cursorForPosition(pos)
        block = c.block()
        text = block.text()
        parts = []
        msgs = [m for (ln, sev, m) in self.diagnostics if ln == block.blockNumber() + 1]
        if msgs:
            t = themes.current()
            parts.append("<br>".join(f"<span style='color:{t.error}'>{html.escape(m)}</span>" for m in msgs))
        if self.intel is not None:
            path, name = self.intel.include_target(text, self.path)
            if name:
                parts.append(f"<b>#include {html.escape(name)}</b><br>" +
                             (f"{html.escape(path)}<br><span style='color:gray'>Ctrl+click or F12 to open</span>"
                              if path else "<span style='color:gray'>not found in the include paths "
                                           "(Project Options › C/C++)</span>"))
                return "<br>".join(parts)
        from forgem.core.symbols import identifier_at, number_info
        m = None
        col = c.positionInBlock()
        for nm in re.finditer(r"\b(0[xX][0-9a-fA-F]+|0[bB][01]+|\d+)[uUlL]*\b", text):
            if nm.start() <= col <= nm.end():
                m = nm
        if m:
            info = number_info(m.group(0))
            if info:
                parts.append(f"<code>{html.escape(info)}</code>")
        else:
            word, _a, _b = identifier_at(text, col)
            loc = self._local_named(word, block.position() + _a) if word else None
            if loc is not None and self.intel is not None:
                parts.append(self.intel.local_hover_html(loc))
            elif word and self.intel is not None:
                h = self.intel.hover_html(word, self.path)
                if h:
                    parts.append(h)
        return "<hr>".join(parts)

    def toggle_comment(self) -> None:
        """Toggle ``//`` (C) or ``@`` (asm) line comments on the selection."""
        marker = "@ " if language_for(self.path) == "asm" else "// "
        cur = self.textCursor()
        start, end = sorted((cur.selectionStart(), cur.selectionEnd()))
        doc = self.document()
        first, last = doc.findBlock(start).blockNumber(), doc.findBlock(end).blockNumber()
        blocks = [doc.findBlockByNumber(i) for i in range(first, last + 1)]
        all_commented = all(b.text().lstrip().startswith(marker.strip()) for b in blocks if b.text().strip())
        cur.beginEditBlock()
        for b in blocks:
            text = b.text()
            if not text.strip():
                continue
            c = QTextCursor(b)
            indent = len(text) - len(text.lstrip())
            c.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, indent)
            if all_commented:
                n = len(marker) if text.lstrip().startswith(marker) else len(marker.strip())
                c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, n)
                c.removeSelectedText()
            else:
                c.insertText(marker)
        cur.endEditBlock()


class FindBar(QWidget):
    """Non-modal find & replace bar shown under the editor tabs."""

    def __init__(self, tabs: "EditorTabs") -> None:
        super().__init__()
        self.tabs = tabs
        self.find_edit = QLineEdit(placeholderText="Find")
        self.replace_edit = QLineEdit(placeholderText="Replace with")
        self.case_box = QCheckBox("Aa")
        self.case_box.setToolTip("Match case")
        self.word_box = QCheckBox("Word")
        self.regex_box = QCheckBox(".*")
        self.regex_box.setToolTip("Regular expression")
        self.status = QLabel()
        prev_b, next_b = QPushButton("Previous"), QPushButton("Next")
        rep_b, all_b = QPushButton("Replace"), QPushButton("Replace All")
        close_b = QToolButton(text="✕")
        close_b.setAutoRaise(True)
        row1, row2 = QHBoxLayout(), QHBoxLayout()
        for w in (self.find_edit, self.case_box, self.word_box, self.regex_box, prev_b, next_b, self.status, close_b):
            row1.addWidget(w)
        for w in (self.replace_edit, rep_b, all_b):
            row2.addWidget(w)
        row2.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(3)
        lay.addLayout(row1)
        lay.addLayout(row2)
        self.find_edit.returnPressed.connect(self.find_next)
        next_b.clicked.connect(self.find_next)
        prev_b.clicked.connect(self.find_prev)
        rep_b.clicked.connect(self.replace_one)
        all_b.clicked.connect(self.replace_all)
        close_b.clicked.connect(self.hide)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.hide)

    def open(self, replace: bool = False) -> None:
        ed = self.tabs.current_editor()
        if ed:
            word = ed.textCursor().selectedText()
            if word and " " not in word:
                self.find_edit.setText(word)
        self.replace_edit.setVisible(True)
        self.show()
        (self.replace_edit if replace and self.find_edit.text() else self.find_edit).setFocus()
        self.find_edit.selectAll()

    def _flags(self, backward: bool = False):
        f = QTextDocument.FindFlag(0)
        if self.case_box.isChecked():
            f |= QTextDocument.FindCaseSensitively
        if self.word_box.isChecked():
            f |= QTextDocument.FindWholeWords
        if backward:
            f |= QTextDocument.FindBackward
        return f

    def _pattern(self):
        text = self.find_edit.text()
        if self.regex_box.isChecked():
            rx = QRegularExpression(text)
            if not self.case_box.isChecked():
                rx.setPatternOptions(QRegularExpression.CaseInsensitiveOption)
            return rx
        return text

    def _find(self, backward: bool) -> bool:
        ed = self.tabs.current_editor()
        if not ed or not self.find_edit.text():
            return False
        found = ed.find(self._pattern(), self._flags(backward))
        if not found:  # wrap around
            cur = ed.textCursor()
            cur.movePosition(QTextCursor.End if backward else QTextCursor.Start)
            ed.setTextCursor(cur)
            found = ed.find(self._pattern(), self._flags(backward))
        self.status.setText("" if found else "Not found")
        return found

    def find_next(self) -> bool:
        return self._find(False)

    def find_prev(self) -> bool:
        return self._find(True)

    def replace_one(self) -> None:
        ed = self.tabs.current_editor()
        if not ed:
            return
        if ed.textCursor().hasSelection():
            ed.textCursor().insertText(self.replace_edit.text())
        self.find_next()

    def replace_all(self) -> int:
        ed = self.tabs.current_editor()
        if not ed or not self.find_edit.text():
            return 0
        count = 0
        cur = ed.textCursor()
        cur.beginEditBlock()
        start = QTextCursor(ed.document())
        ed.setTextCursor(start)
        while ed.find(self._pattern(), self._flags()):
            ed.textCursor().insertText(self.replace_edit.text())
            count += 1
            if count > 100000:
                break
        cur.endEditBlock()
        self.status.setText(f"{count} replaced")
        return count


class EditorTabs(QWidget):
    """Tabbed editors + find bar; the centre of the main window."""

    breakpointToggled = Signal(str, int, bool)
    cursorMoved = Signal(int, int)
    currentFileChanged = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from forgem.ui.tabs import ModernTabWidget
        self.tabs = ModernTabWidget()
        self.tabs.tabBar().tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._current_changed)
        QShortcut(QKeySequence("Ctrl+W"), self, lambda: self.close_tab(self.tabs.currentIndex())
                  if self.tabs.count() else None)
        self.find_bar = FindBar(self)
        self.find_bar.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.find_bar)
        #: Breakpoints per absolute path - survive closing a tab.
        self.breakpoints: dict[str, set[int]] = {}
        self.diagnostics: dict[str, list[tuple[int, str, str]]] = {}
        self.exec_location: tuple[str, int] | None = None
        self.font_family, self.font_size, self.tab_width = "Monospace", 11, 4
        #: CodeIntel shared by every editor (set by the main window)
        self.intel = None
        #: where Go to Definition jumped from - Alt+Left goes back
        self.history: list[tuple[str, int, int]] = []

    # --------------------------------------------------------------- tabs
    def editors(self) -> list[CodeEditor]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def current_editor(self) -> CodeEditor | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, CodeEditor) else None

    def editor_for(self, path: str) -> CodeEditor | None:
        path = os.path.normpath(path)
        for ed in self.editors():
            if os.path.normpath(ed.path) == path:
                return ed
        return None

    def open_file(self, path: str, line: int = 0, column: int = 0) -> CodeEditor | None:
        path = os.path.normpath(os.path.abspath(path))
        ed = self.editor_for(path)
        if ed is None:
            if not os.path.isfile(path):
                QMessageBox.warning(self, "Open file", f"File not found:\n{path}")
                return None
            ed = CodeEditor(path)
            ed.apply_settings(self.font_family, self.font_size, self.tab_width)
            try:
                ed.load(path)
            except OSError as exc:
                QMessageBox.warning(self, "Open file", f"Cannot read {path}:\n{exc}")
                return None
            ed.set_breakpoints(self.breakpoints.get(path, set()))
            ed.set_diagnostics(self.diagnostics.get(path, []))
            if self.exec_location and os.path.normpath(self.exec_location[0]) == path:
                ed.exec_line = self.exec_location[1]
                ed.refresh_selections()
            ed.intel = self.intel
            ed.evaluator = getattr(self, "evaluator", None)
            ed.definitionRequested.connect(self.jump_to)
            ed.breakpointToggled.connect(self._on_breakpoint)
            ed.cursorPositionChanged.connect(lambda e=ed: self.cursorMoved.emit(*e.cursor_line_col()))
            ed.modifiedChanged.connect(lambda _m, e=ed: self._update_title(e))
            idx = self.tabs.addTab(ed, file_icon(path), os.path.basename(path))
            self.tabs.setTabToolTip(idx, path)
        self.tabs.setCurrentWidget(ed)
        if line:
            ed.go_to_line(line, column)
        return ed

    def set_intel(self, intel) -> None:
        self.intel = intel
        for ed in self.editors():
            ed.intel = intel

    def set_evaluator(self, fn) -> None:
        """Debugger value hover: ``fn(expr, callback)`` while halted, None otherwise."""
        if fn is None and getattr(self, "evaluator", None) is not None:
            transient.dismiss_all("target no longer halted")   # values on screen would be stale
        self.evaluator = fn
        for ed in self.editors():
            ed.evaluator = fn

    def jump_to(self, path: str, line: int, column: int = 0) -> CodeEditor | None:
        """Open a definition/#include, remembering where we came from (Alt+Left)."""
        cur = self.current_editor()
        if cur is not None:
            ln, col = cur.cursor_line_col()
            self.history.append((cur.path, ln, col))
            del self.history[:-50]
        return self.open_file(path, line, column)

    def go_back(self) -> bool:
        while self.history:
            path, line, col = self.history.pop()
            if os.path.isfile(path):
                self.open_file(path, line, col)
                return True
        return False

    def go_to_definition(self) -> bool:
        ed = self.current_editor()
        return ed.go_to_definition() if ed else False

    def _update_title(self, ed: CodeEditor) -> None:
        idx = self.tabs.indexOf(ed)
        if idx >= 0:
            self.tabs.setTabText(idx, os.path.basename(ed.path))
            self.tabs.tabBar().set_modified(idx, ed.is_modified)
            self.tabs.setTabToolTip(idx, ed.path + ("\n(unsaved changes)" if ed.is_modified else ""))

    def close_tab(self, index: int) -> bool:
        ed = self.tabs.widget(index)
        if isinstance(ed, CodeEditor) and ed.is_modified:
            ans = QMessageBox.question(self, "Unsaved changes", f"Save changes to {os.path.basename(ed.path)}?",
                                       QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if ans == QMessageBox.Cancel:
                return False
            if ans == QMessageBox.Save:
                ed.save()
        if isinstance(ed, CodeEditor):
            ed.hide_popups()
        transient.dismiss_all("editor closed")
        self.tabs.removeTab(index)
        if ed:
            ed.deleteLater()
        return True

    def close_all(self) -> bool:
        while self.tabs.count():
            if not self.close_tab(0):
                return False
        return True

    def save_current(self) -> None:
        ed = self.current_editor()
        if ed:
            ed.save()

    def save_all(self) -> int:
        n = 0
        for ed in self.editors():
            if ed.is_modified:
                ed.save()
                n += 1
        return n

    def unsaved(self) -> list[CodeEditor]:
        return [e for e in self.editors() if e.is_modified]

    def _current_changed(self, _idx: int) -> None:
        transient.dismiss_all("tab switched")
        ed = self.current_editor()
        self.currentFileChanged.emit(ed.path if ed else "")
        if ed:
            self.cursorMoved.emit(*ed.cursor_line_col())

    # -------------------------------------------------------- breakpoints
    def _on_breakpoint(self, path: str, line: int, on: bool) -> None:
        bps = self.breakpoints.setdefault(os.path.normpath(path), set())
        (bps.add if on else bps.discard)(line)
        self.breakpointToggled.emit(path, line, on)

    def all_breakpoints(self) -> list[tuple[str, int]]:
        # open editors know the latest (edit-shifted) line numbers
        for ed in self.editors():
            self.breakpoints[os.path.normpath(ed.path)] = set(ed.breakpoints)
        return sorted((p, ln) for p, lines in self.breakpoints.items() for ln in lines)

    def clear_breakpoints(self) -> None:
        self.breakpoints.clear()
        for ed in self.editors():
            ed.set_breakpoints(set())

    # -------------------------------------------------------- diagnostics
    def set_diagnostics(self, by_file: dict[str, list[tuple[int, str, str]]]) -> None:
        self.diagnostics = {os.path.normpath(k): v for k, v in by_file.items()}
        for ed in self.editors():
            ed.set_diagnostics(self.diagnostics.get(os.path.normpath(ed.path), []))

    # ----------------------------------------------------- exec position
    def show_exec_location(self, path: str, line: int) -> None:
        self.clear_exec_location()
        if not path:
            return
        self.exec_location = (os.path.normpath(path), line)
        ed = self.open_file(path)
        if ed:
            ed.set_exec_line(line)

    def clear_exec_location(self) -> None:
        self.exec_location = None
        for ed in self.editors():
            if ed.exec_line:
                ed.set_exec_line(0)

    # ------------------------------------------------------------ settings
    def apply_settings(self, family: str, size: int, tab_width: int) -> None:
        self.font_family, self.font_size, self.tab_width = family, size, tab_width
        for ed in self.editors():
            ed.apply_settings(family, size, tab_width)

    def retheme(self) -> None:
        for i, ed in enumerate(self.editors()):
            ed.retheme()
            self.tabs.setTabIcon(i, file_icon(ed.path))
