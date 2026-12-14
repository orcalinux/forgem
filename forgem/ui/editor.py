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

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QFontDatabase, QKeySequence, QPainter,
                           QPolygonF, QShortcut, QTextCharFormat, QTextCursor, QTextFormat,
                           QTextOption)
from PySide6.QtCore import QPointF, QRegularExpression
from PySide6.QtWidgets import (QApplication, QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QPlainTextEdit, QPushButton, QTextEdit, QToolButton,
                               QVBoxLayout, QWidget)

from forgem.ui import message, themes, transient
from forgem.ui.design import SPACE
from forgem.ui.highlighter import CodeHighlighter, language_for
from forgem.ui.icons import file_icon, icon
from forgem.ui.gutter import geometry as gutter_geometry, paint_breakpoint, paint_fold_marker
from forgem.ui.editor_folding import Folding
from forgem.ui.minimap import Minimap, minimap_width
from forgem.ui.multi_cursor import MultiCursor


def read_source_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as stream:
        return stream.read()


class EditorOptions:
    """Editing and display behaviour every open editor follows (Preferences > Editor).

    Each attribute is read where the behaviour happens, so a change applies to all open
    editors at once and never touches document text by itself.  Defaults keep the
    editor's previous behaviour."""

    LINE_ENDINGS = ("preserve", "lf", "crlf")

    def __init__(self, **values) -> None:
        self.insert_spaces = True
        self.auto_indent = True
        self.highlight_current_line = True
        self.indent_guides = True
        self.match_brackets = True
        self.minimap = True
        self.cursor_width = 2
        self.hover_info = True
        self.debug_hover_values = True
        self.auto_completion = True
        self.completion_delay = 140
        self.line_endings = "preserve"
        self.trim_trailing_whitespace = False
        self.final_newline = False
        for key, value in values.items():
            if not hasattr(self, key):
                raise AttributeError(key)
            setattr(self, key, value)

    @classmethod
    def from_settings(cls, s) -> "EditorOptions":
        return cls(insert_spaces=s.editor_insert_spaces, auto_indent=s.editor_auto_indent,
                   highlight_current_line=s.editor_highlight_current_line,
                   indent_guides=s.editor_indent_guides, match_brackets=s.editor_match_brackets,
                   minimap=s.editor_minimap,
                   cursor_width=s.editor_cursor_width, hover_info=s.editor_hover_info,
                   debug_hover_values=s.debug_hover_values, auto_completion=s.editor_auto_completion,
                   completion_delay=s.editor_completion_delay, line_endings=s.editor_line_endings,
                   trim_trailing_whitespace=s.editor_trim_trailing_whitespace,
                   final_newline=s.editor_final_newline)

    def __eq__(self, other) -> bool:
        return isinstance(other, EditorOptions) and vars(self) == vars(other)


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
                lanes = self.editor.gutter_geometry()
                if lanes.breakpoint.left() <= event.position().x() < lanes.breakpoint.right():
                    self.editor.toggle_breakpoint(line)
                elif lanes.folding.left() <= event.position().x() < lanes.folding.right():
                    self.editor.folding.toggle(line - 1)
                elif lanes.numbers.left() <= event.position().x() < lanes.numbers.right():
                    cursor = QTextCursor(self.editor.document().findBlockByNumber(line - 1))
                    cursor.select(QTextCursor.LineUnderCursor)
                    self.editor.setTextCursor(cursor)
                    self.editor.setFocus()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        line = self.editor.line_at_y(event.pos().y())
        if line and getattr(self.editor, "breakpoint_manager", None):
            from forgem.ui.breakpoint_panel import gutter_menu
            gutter_menu(self.editor, line).exec(event.globalPos())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        line = self.editor.line_at_y(event.position().y())
        lanes = self.editor.gutter_geometry()
        if not getattr(self, "_inside", False):
            self._inside = True
            self.update()
        foldable = line and (line - 1) in self.editor.folding.regions
        in_fold = lanes.folding.left() <= event.position().x() < lanes.folding.right()
        self.setCursor(Qt.PointingHandCursor if foldable and in_fold else Qt.ArrowCursor)
        if foldable and in_fold:
            if self._card is None:
                self._card = transient.HoverCard(self)
            folded = self.editor.folding.is_folded(line - 1)
            last = self.editor.folding.regions[line - 1] + 1
            self._card.show_text(event.globalPosition().toPoint(),
                                 ("Unfold" if folded else "Fold") + f" lines {line + 1}–{last}")
            return
        in_breakpoint = lanes.breakpoint.left() <= event.position().x() < lanes.breakpoint.right()
        hover = line if in_breakpoint else 0
        if getattr(self, "_hover_line", 0) != hover:
            self._hover_line = hover
            self.update()
        manager = getattr(self.editor, "breakpoint_manager", None)
        spec = manager.at(self.editor.path, line) if manager and in_breakpoint else None
        if spec:
            installation = manager.installed.get(spec.id)
            msgs = [f"{spec.type_label} breakpoint · {'Enabled' if spec.enabled else 'Disabled'}",
                    f"{spec.label} · {manager.status(spec.id)}"]
            if spec.condition:
                msgs.append("Condition: " + spec.condition)
            if spec.ignore_count:
                msgs.append(f"Ignore next {spec.ignore_count} hits")
            if installation and installation.error:
                msgs.append(installation.error)
        elif lanes.diagnostics.left() <= event.position().x() < lanes.diagnostics.right():
            msgs = [m for (ln, _sev, m) in self.editor.diagnostics if ln == line]
        else:
            msgs = []
        if self._card is None:
            if not msgs:
                return
            self._card = transient.HoverCard(self)
        if msgs:
            import html
            t = themes.current()
            self._card.show_text(event.globalPosition().toPoint(), "<br>".join(
                f"<span style='color:{t.text}'>{html.escape(m)}</span>" for m in msgs))
        else:
            self._card.hide()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_line = 0
        self._inside = False
        self.update()
        if self._card:
            self._card.hide()
        super().leaveEvent(event)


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
    plotRequested = Signal(str)
    watchRequested = Signal(str)
    memoryRequested = Signal(str)
    zoomRequested = Signal(int)          # +1 or -1 editor font-zoom step
    breakpointsRemapped = Signal(str, object)

    def __init__(self, path: str = "", tab_width: int = 4, parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.tab_width = tab_width
        self.options = EditorOptions()
        #: the file's own line ending, kept when line endings are preserved on save
        self.line_ending = "\n"
        self.breakpoints: set[int] = set()
        self.breakpoint_manager = None
        self.gutter_digits = 3
        self._remapping_lines = False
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
        self.search_ranges: list[tuple[int, int]] = []
        self.search_current = -1
        self.multi = MultiCursor(self)         # extra carets (Alt+Click, Add Cursor Below, …)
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
        self.folding = Folding(self)
        self._fold_timer = QTimer(self)
        self._fold_timer.setSingleShot(True)
        self._fold_timer.setInterval(300)
        self._fold_timer.timeout.connect(self.refresh_folding)
        self.textChanged.connect(self._fold_timer.start)
        self.cursorPositionChanged.connect(self._reveal_cursor)
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self.refresh_selections)
        self.document().contentsChange.connect(self._on_contents_change)
        self.document().modificationChanged.connect(self.modifiedChanged)
        self.minimap = Minimap(self)
        self._update_gutter_width()
        self.refresh_selections()

    # ------------------------------------------------------------ file I/O
    def load(self, path: str) -> None:
        self.load_text(path, read_source_text(path))

    def load_text(self, path: str, text: str) -> None:
        self.path = path
        self.line_ending = "\r\n" if "\r\n" in text else "\n"
        self.multi.clear()
        self.folding.unfold_all()               # folds belong to the text being replaced
        self.setPlainText(text.replace("\r\n", "\n"))
        self._block_count = self.blockCount()
        self.document().setModified(False)
        self.highlighter.set_language(language_for(path))
        self.refresh_folding()

    def save(self, path: str | None = None) -> None:
        path = path or self.path
        self._tidy_before_save()
        ending = {"lf": "\n", "crlf": "\r\n"}.get(self.options.line_endings, self.line_ending)
        text = self.toPlainText()
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text.replace("\n", ending) if ending != "\n" else text)
        self.line_ending = ending
        self.path = path
        self.document().setModified(False)

    def _tidy_before_save(self) -> None:
        """Trim trailing whitespace and add a final newline when the person asked for it.

        Both happen in the buffer as one undo step (so the editor shows what is on disk
        and Ctrl+Z restores it) and keep the cursor on the same text."""
        o = self.options
        if not (o.trim_trailing_whitespace or o.final_newline):
            return
        doc = self.document()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        if o.trim_trailing_whitespace:
            block = doc.begin()
            while block.isValid():
                text = block.text()
                kept = len(text.rstrip(" \t"))
                if kept < len(text):
                    edit.setPosition(block.position() + kept)
                    edit.setPosition(block.position() + len(text), QTextCursor.KeepAnchor)
                    edit.removeSelectedText()
                block = block.next()
        if o.final_newline and doc.characterCount() > 1 and not self.toPlainText().endswith("\n"):
            edit.movePosition(QTextCursor.End)
            edit.insertText("\n")
        edit.endEditBlock()

    def apply_options(self, options: "EditorOptions") -> None:
        self.options = options
        self.setCursorWidth(max(1, min(4, int(options.cursor_width))))
        self._complete_timer.setInterval(max(0, int(options.completion_delay)))
        self.refresh_selections()
        self._update_gutter_width()
        self.viewport().update()

    def indent_unit(self) -> str:
        return " " * self.tab_width if self.options.insert_spaces else "\t"

    @property
    def is_modified(self) -> bool:
        return self.document().isModified()

    # ------------------------------------------------------- appearance API
    def apply_settings(self, family: str, size: int, tab_width: int) -> None:
        self.setFont(editor_font(family, size))
        self.tab_width = tab_width
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * tab_width)
        self._update_gutter_width()

    # ------------------------------------------------------------ folding
    def refresh_folding(self) -> None:
        self._fold_timer.stop()
        self.folding.recompute(self.highlighter.language)

    def _current_line_index(self) -> int:
        return self.textCursor().blockNumber()

    def fold_current(self) -> bool:
        self.refresh_folding()
        return self.folding.fold_at(self._current_line_index())

    def unfold_current(self) -> bool:
        self.refresh_folding()
        return self.folding.unfold_at(self._current_line_index())

    def fold_all(self) -> None:
        self.refresh_folding()
        self.folding.fold_all()

    def unfold_all(self) -> None:
        self.folding.unfold_all()

    def reveal_line(self, line: int) -> None:
        """Unfold whatever hides 1-based ``line`` (go to line, search, execution point)."""
        if line > 0:
            self.folding.reveal(line - 1)

    # ------------------------------------------------------------ multiple carets
    def add_cursor_above(self) -> bool:
        return self.multi.add_line(-1)

    def add_cursor_below(self) -> bool:
        return self.multi.add_line(1)

    def add_next_occurrence(self) -> bool:
        return self.multi.add_next_occurrence()

    def select_all_occurrences(self) -> int:
        return self.multi.select_all_occurrences()

    def clear_extra_cursors(self) -> None:
        self.multi.clear()

    def copy(self) -> None:
        if self.multi:
            self.multi.copy()
        else:
            super().copy()

    def cut(self) -> None:
        if self.multi:
            self.multi.cut()
        else:
            super().cut()

    def paste(self) -> None:
        if self.multi:
            self.multi.paste(QApplication.clipboard().text())
        else:
            super().paste()

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if self.multi and source.hasText():
            self.multi.paste(source.text())
        else:
            super().insertFromMimeData(source)

    def inputMethodEvent(self, event) -> None:  # noqa: N802
        if self.multi and event.commitString() and not event.preeditString():
            self.multi.insert(event.commitString())
            event.accept()
            return
        super().inputMethodEvent(event)

    def event(self, event) -> bool:  # noqa: A003
        if (event.type() == QEvent.ShortcutOverride and self.multi
                and event.key() == Qt.Key_Escape):
            event.accept()                       # Escape first drops the extra carets
            return True
        return super().event(event)

    def _paint_extra_carets(self) -> None:
        if not self.multi:
            return
        p = QPainter(self.viewport())
        colour = self.palette().text().color()
        width = max(1, min(4, int(self.options.cursor_width)))
        for cursor in self.multi.extras:
            if not cursor.block().isVisible():
                continue
            rect = self.cursorRect(cursor)
            p.fillRect(QRectF(rect.left(), rect.top(), width, rect.height()), colour)
        p.end()

    def _reveal_cursor(self) -> None:
        if not self.textCursor().block().isVisible():
            self.folding.reveal(self.textCursor().blockNumber())

    def _fold_pill_rect(self, header: int) -> QRectF | None:
        block = self.document().findBlockByNumber(header)
        if not block.isValid() or not block.isVisible():
            return None
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.EndOfBlock)
        end = self.cursorRect(cursor)
        height = self.fontMetrics().height()
        width = self.fontMetrics().horizontalAdvance("⋯") + SPACE["md"]
        return QRectF(end.right() + SPACE["sm"], end.top() + (end.height() - height) / 2 + 1,
                      width, height - 2)

    def _paint_fold_pills(self) -> None:
        headers = self.folding.folded_headers()
        if not headers:
            return
        t = themes.current()
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        visible = self.viewport().rect()
        for header in headers:
            rect = self._fold_pill_rect(header)
            if rect is None or not visible.intersects(rect.toAlignedRect()):
                continue
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.border))
            p.drawRoundedRect(rect, SPACE["xs"], SPACE["xs"])
            p.setPen(QColor(t.gutter_fg))
            p.drawText(rect, Qt.AlignCenter, "⋯")
        p.end()

    def wheelEvent(self, event) -> None:  # noqa: N802
        """Ctrl+wheel zooms editor text; ordinary wheel scrolling is untouched."""
        if event.modifiers() & Qt.ControlModifier and event.angleDelta().y():
            self.zoomRequested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

    def retheme(self) -> None:
        self.highlighter.rebuild_rules()
        self.highlighter.rehighlight()
        self.refresh_selections()
        self.gutter.update()
        self.minimap.invalidate()

    def set_search_highlights(self, ranges, current: int = -1) -> None:
        """Transient search overlays; never part of the document or its undo history."""
        self.search_ranges = list(ranges)
        self.search_current = current
        self.refresh_selections()

    # ------------------------------------------------------------- gutter
    def gutter_width(self) -> int:
        return self.gutter_geometry().width

    def gutter_geometry(self):
        return gutter_geometry(self.fontMetrics(), max(self.gutter_digits, len(str(self.blockCount()))))

    def _update_gutter_width(self, *_args) -> None:
        width = self.gutter_width()
        right = minimap_width(self) if self.options.minimap and self.minimap is not None else 0
        margins = self.viewportMargins()
        if (margins.left(), margins.right()) != (width, right):
            self.setViewportMargins(width, 0, right, 0)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), width, cr.height()))
        self._place_minimap(right)

    def _place_minimap(self, width: int) -> None:
        """Between the text and the vertical scroll bar, as tall as the text."""
        if self.minimap is None:
            return
        self.minimap.setVisible(width > 0)
        if width:
            view = self.viewport().geometry()
            self.minimap.setGeometry(view.right() + 1, view.top(), width, view.height())
            self.minimap.update()

    def _update_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_gutter_width()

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
        lanes = self.gutter_geometry()
        diag_lines: dict[int, str] = {}
        for ln, sev, _m in self.diagnostics:
            if diag_lines.get(ln) != "error":
                diag_lines[ln] = sev
        cur = self.textCursor().blockNumber() + 1
        show_chevrons = getattr(self.gutter, "_inside", False)
        folded = self.folding.folded_headers()
        while block.isValid() and top <= event.rect().bottom():
            line = block.blockNumber() + 1
            if block.isVisible():
                cy = top + h / 2
                if line - 1 in self.folding.regions and (show_chevrons or line - 1 in folded):
                    paint_fold_marker(p, QRectF(lanes.folding.left(), top, lanes.folding.width(), h),
                                      line - 1 in folded,
                                      QColor(t.accent if line - 1 in folded else t.gutter_fg))
                spec = self.breakpoint_manager.at(self.path, line) if self.breakpoint_manager else None
                marker_rect = QRectF(lanes.breakpoint.left(), top, lanes.breakpoint.width(), h)
                if line in self.breakpoints:
                    status = self.breakpoint_manager.status(spec.id) if spec else "saved"
                    paint_breakpoint(p, marker_rect, spec, status)
                elif getattr(self.gutter, "_hover_line", 0) == line:
                    paint_breakpoint(p, marker_rect, ghost=True)
                if line in diag_lines:
                    sev = diag_lines[line]
                    color = t.error if sev == "error" else t.warning
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(color))
                    s = h * 0.28
                    x = lanes.diagnostics.center().x()
                    p.drawPolygon(QPolygonF([QPointF(x, cy - s), QPointF(x + s, cy), QPointF(x, cy + s),
                                             QPointF(x - s, cy)]))
                if line == self.exec_line:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(t.p.exec_marker))
                    x0 = lanes.execution.left() + SPACE["xxs"]
                    arrow_width = lanes.execution.width() - SPACE["xs"]
                    p.drawPolygon(QPolygonF([QPointF(x0, cy - h * 0.3), QPointF(x0 + 8, cy - h * 0.3),
                                             QPointF(x0 + arrow_width, cy), QPointF(x0 + 8, cy + h * 0.3),
                                             QPointF(x0, cy + h * 0.3)]))
                p.setPen(QColor(t.p.gutter_fg_active if line == cur else t.gutter_fg))
                p.drawText(QRectF(lanes.numbers.left(), top, lanes.numbers.width(), h),
                           Qt.AlignRight | Qt.AlignVCenter, str(line))
            top += self.blockBoundingRect(block).height()
            block = block.next()
        p.end()

    # ----------------------------------------------------------- markers
    def toggle_breakpoint(self, line: int) -> None:
        if self.breakpoint_manager:
            self.breakpoint_manager.toggle(self.path, line)
            self.breakpointToggled.emit(self.path, line, self.breakpoint_manager.at(self.path, line) is not None)
            return
        on = line not in self.breakpoints
        (self.breakpoints.add if on else self.breakpoints.discard)(line)
        self._markers_changed()
        self.breakpointToggled.emit(self.path, line, on)

    def set_breakpoints(self, lines: set[int], *, from_manager: bool = False) -> None:
        if self.breakpoint_manager is not None and not from_manager:
            self.breakpoint_manager.set_source_lines(self.path, set(lines))
            return
        self.breakpoints = set(lines)
        self._markers_changed()

    def _markers_changed(self) -> None:
        """Breakpoints, diagnostics or the execution point moved: repaint where they show."""
        self.gutter.update()
        self.minimap.update()

    def set_diagnostics(self, diags: list[tuple[int, str, str]]) -> None:
        self.diagnostics = list(diags)
        self.refresh_selections()
        self._markers_changed()

    def set_exec_line(self, line: int) -> None:
        self.exec_line = line
        self.reveal_line(line)
        self.refresh_selections()
        self._markers_changed()
        if line:
            self.go_to_line(line, focus=False)

    def _on_contents_change(self, pos: int, removed: int, added: int) -> None:
        """Shift line-based markers when lines are inserted or deleted."""
        new_count = self.blockCount()
        delta = new_count - self._block_count
        self._block_count = new_count
        if not delta:
            return
        if self._remapping_lines:
            return
        line = self.document().findBlock(pos).blockNumber() + 1

        def shift(n: int) -> int | None:
            if n <= line:
                return n
            moved = n + delta
            return moved if moved > line else None  # deleted together with its line

        self._map_breakpoints({b: shift(b) for b in self.breakpoints})
        self.diagnostics = [(m, s, t) for (m, s, t) in ((shift(ln), s, t) for ln, s, t in self.diagnostics) if m]
        self.gutter.update()

    def _map_breakpoints(self, mapping: dict) -> None:
        self.breakpoints = {mapping.get(b, b) for b in self.breakpoints if mapping.get(b, b)}
        self.breakpointsRemapped.emit(self.path, mapping)
        self._markers_changed()

    def refresh_selections(self) -> None:
        """Current-line, execution-line and diagnostic underline highlights."""
        t = themes.current()
        sels = []
        if not self.isReadOnly() and self.options.highlight_current_line:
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
        for n, (start, end) in enumerate(self.search_ranges):
            if end <= start:
                continue
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(QColor(t.p.search_current if n == self.search_current else t.p.search_match))
            if n == self.search_current:
                s.format.setUnderlineStyle(QTextCharFormat.SingleUnderline)
                s.format.setUnderlineColor(QColor(t.accent))
            cur = QTextCursor(self.document())
            cur.setPosition(start)
            cur.setPosition(end, QTextCursor.KeepAnchor)
            s.cursor = cur
            sels.append(s)
        for pos in self._matching_brackets() if self.options.match_brackets else []:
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
        for cursor in self.multi.extras if self.multi is not None else []:
            if not cursor.hasSelection():
                continue
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(self.palette().highlight())
            s.format.setForeground(self.palette().highlightedText())
            s.cursor = QTextCursor(cursor)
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
        if self.options.indent_guides:
            self._paint_indent_guides(event)
        self._paint_fold_pills()
        self._paint_extra_carets()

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
        self.multi.clear()               # jumping elsewhere ends multi-caret editing
        self.reveal_line(line)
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
        if self.multi and self.multi.handle_key(event):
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
        elif (self.options.auto_completion and text and (text.isalnum() or text in "_.>")
              and not event.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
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
        if key == Qt.Key_Backtab or (key == Qt.Key_Tab and event.modifiers() & Qt.ShiftModifier):
            self.outdent_lines()
            return
        if key == Qt.Key_Tab and not event.modifiers() and self._selects_lines():
            self.indent_lines()
            return
        if key == Qt.Key_Tab and not event.modifiers():
            self.insertPlainText(self.indent_unit())
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() and self.options.auto_indent:
            text = self.textCursor().block().text()
            indent = text[: len(text) - len(text.lstrip())]
            if text.rstrip().endswith("{"):
                indent += self.indent_unit()
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        if key == Qt.Key_BraceRight and self.options.auto_indent:
            cur = self.textCursor()
            line = cur.block().text()
            if not line.strip() and cur.positionInBlock() == len(line):
                if line.endswith("\t"):
                    cur.deletePreviousChar()
                elif len(line) >= self.tab_width and line.endswith(" " * self.tab_width):
                    for _ in range(self.tab_width):
                        cur.deletePreviousChar()
        super().keyPressEvent(event)

    # -------------------------------------------------------- line editing
    # Every command below is one undo step and keeps the cursor (or selection) on the
    # same text.  Breakpoints follow the lines they belong to.
    def _line_span(self) -> tuple[int, int]:
        """First and last block numbers under the cursor or selection.

        A selection that ends at the very start of a line does not include that line."""
        cur = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cur.selectionStart()).blockNumber()
        end_block = doc.findBlock(cur.selectionEnd())
        last = end_block.blockNumber()
        if cur.hasSelection() and last > first and cur.selectionEnd() == end_block.position():
            last -= 1
        return first, last

    def _selects_lines(self) -> bool:
        """True when the selection spans more than one line (Tab then indents the lines)."""
        cur = self.textCursor()
        if not cur.hasSelection():
            return False
        first, last = self._line_span()
        return last > first or "\u2029" in cur.selectedText()

    def _restore_cursor(self, anchor: int, position: int) -> None:
        cur = self.textCursor()
        cur.setPosition(max(0, anchor))
        cur.setPosition(max(0, position), QTextCursor.KeepAnchor)
        self.setTextCursor(cur)

    def _remap_breakpoints(self, mapping: dict[int, int]) -> None:
        """Move breakpoints (1-based lines) after lines were reordered in place."""
        self._map_breakpoints(mapping)

    def duplicate_line(self) -> None:
        """Copy the selection (inside one line) or the current lines; the cursor moves to the copy."""
        cur = self.textCursor()
        doc = self.document()
        if cur.hasSelection() and "\u2029" not in cur.selectedText():
            start, end = cur.selectionStart(), cur.selectionEnd()
            edit = QTextCursor(doc)
            edit.setPosition(end)
            edit.insertText(cur.selectedText())
            self._restore_cursor(end, end + (end - start))
            return
        first, last = self._line_span()
        anchor, position = cur.anchor(), cur.position()
        start = doc.findBlockByNumber(first).position()
        last_block = doc.findBlockByNumber(last)
        end = last_block.position() + last_block.length() - 1
        copy = QTextCursor(doc)
        copy.setPosition(start)
        copy.setPosition(end, QTextCursor.KeepAnchor)
        text = copy.selectedText().replace("\u2029", "\n")
        shift = end - start + 1
        edit = QTextCursor(doc)
        edit.setPosition(end)
        edit.beginEditBlock()
        edit.insertText("\n" + text)
        edit.endEditBlock()
        self._restore_cursor(anchor + shift, position + shift)

    def move_lines(self, direction: int) -> bool:
        """Move the current lines one line up (``-1``) or down (``+1``)."""
        doc = self.document()
        first, last = self._line_span()
        if (direction < 0 and first == 0) or (direction > 0 and last >= doc.blockCount() - 1):
            return False
        cur = self.textCursor()
        anchor, position = cur.anchor(), cur.position()
        top, bottom = doc.findBlockByNumber(first), doc.findBlockByNumber(last)
        other = top.previous() if direction < 0 else bottom.next()
        lo = (other if direction < 0 else top).position()
        hi_block = bottom if direction < 0 else other
        hi = hi_block.position() + hi_block.length() - 1
        moving = QTextCursor(doc)
        moving.setPosition(top.position())
        moving.setPosition(bottom.position() + bottom.length() - 1, QTextCursor.KeepAnchor)
        lines = moving.selectedText().replace("\u2029", "\n")
        replacement = lines + "\n" + other.text() if direction < 0 else other.text() + "\n" + lines
        shift = -other.length() if direction < 0 else other.length()
        other_line = other.blockNumber() + 1
        before = set(self.breakpoints)
        edit = QTextCursor(doc)
        edit.setPosition(lo)
        edit.setPosition(hi, QTextCursor.KeepAnchor)
        edit.beginEditBlock()
        self._remapping_lines = True
        edit.insertText(replacement)
        edit.endEditBlock()
        self._remapping_lines = False
        self._restore_cursor(anchor + shift, position + shift)
        count = last - first + 1
        mapping = {ln: ln + direction for ln in range(first + 1, last + 2)}
        mapping[other_line] = other_line - direction * count
        self.breakpoints = before
        self._remap_breakpoints(mapping)
        return True

    def move_lines_up(self) -> bool:
        return self.move_lines(-1)

    def move_lines_down(self) -> bool:
        return self.move_lines(1)

    def delete_lines(self) -> None:
        """Delete the current lines (with their line breaks)."""
        doc = self.document()
        first, last = self._line_span()
        count = last - first + 1
        before = set(self.breakpoints)
        column = self.textCursor().positionInBlock()
        top, bottom = doc.findBlockByNumber(first), doc.findBlockByNumber(last)
        edit = QTextCursor(doc)
        if bottom.next().isValid():
            edit.setPosition(top.position())
            edit.setPosition(bottom.next().position(), QTextCursor.KeepAnchor)
        else:
            edit.setPosition(top.previous().position() + top.previous().length() - 1 if first else 0)
            edit.setPosition(bottom.position() + bottom.length() - 1, QTextCursor.KeepAnchor)
        edit.beginEditBlock()
        self._remapping_lines = True
        edit.removeSelectedText()
        edit.endEditBlock()
        self._remapping_lines = False
        self.breakpoints = before
        self._map_breakpoints({b: b if b <= first else b - count if b > last + 1 else None for b in before})
        self.gutter.update()
        block = doc.findBlockByNumber(min(first, doc.blockCount() - 1))
        self._restore_cursor(block.position() + min(column, block.length() - 1),
                             block.position() + min(column, block.length() - 1))

    def _shift_indent(self, outdent: bool) -> None:
        doc = self.document()
        first, last = self._line_span()
        cur = self.textCursor()
        whole_lines = cur.hasSelection()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for number in range(first, last + 1):
            block = doc.findBlockByNumber(number)
            text = block.text()
            if outdent:
                lead = len(text) - len(text.lstrip(" \t"))
                remove = 1 if text[:1] == "\t" else min(lead, self.tab_width)
                if remove:
                    edit.setPosition(block.position())
                    edit.setPosition(block.position() + remove, QTextCursor.KeepAnchor)
                    edit.removeSelectedText()
            elif text.strip() or first == last:
                edit.setPosition(block.position())
                edit.insertText(self.indent_unit())
        edit.endEditBlock()
        if whole_lines:
            start = doc.findBlockByNumber(first).position()
            end_block = doc.findBlockByNumber(last)
            self._restore_cursor(start, end_block.position() + end_block.length() - 1)

    def indent_lines(self) -> None:
        """Indent the current lines by one level (spaces or a tab, per Preferences)."""
        self._shift_indent(False)

    def outdent_lines(self) -> None:
        """Remove one level of indentation (a tab or up to tab-width spaces)."""
        self._shift_indent(True)

    def go_to_matching_bracket(self) -> bool:
        """Jump to the partner of the bracket at or before the cursor."""
        pair = self._matching_brackets()
        if not pair:
            return False
        at, mate = pair
        cur = self.textCursor()
        cur.setPosition(mate + 1 if mate > at else mate)
        self.setTextCursor(cur)
        self.ensureCursorVisible()
        return True

    def set_word_wrap(self, on: bool) -> None:
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth if on else QPlainTextEdit.NoWrap)

    def set_show_whitespace(self, on: bool) -> None:
        option = self.document().defaultTextOption()
        flags = option.flags()
        if on:
            flags |= QTextOption.ShowTabsAndSpaces
        else:
            flags &= ~QTextOption.ShowTabsAndSpaces
        option.setFlags(flags)
        self.document().setDefaultTextOption(option)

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
        if event.button() == Qt.LeftButton and event.modifiers() & Qt.AltModifier \
                and not event.modifiers() & Qt.ControlModifier:
            self.hide_popups()
            self.multi.toggle_at(self.cursorForPosition(event.position().toPoint()).position())
            self.setFocus()
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self.multi.clear()
        if event.button() == Qt.LeftButton and not event.modifiers():
            for header in self.folding.folded_headers():
                rect = self._fold_pill_rect(header)
                if rect is not None and rect.contains(event.position()):
                    self.folding.unfold(header)
                    event.accept()
                    return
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
            tip = self.hover_text(event.pos()) if self.options.hover_info else ""
            word = (self._debug_word_at(event.pos())
                    if self.evaluator and self.options.debug_hover_values else "")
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

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        registry = getattr(self, "action_registry", None)
        if registry is None:
            super().contextMenuEvent(event)
            return
        menu = QMenu(self)
        for key in ("edit.undo", "edit.redo", "", "edit.cut", "edit.copy", "edit.paste", "",
                    "edit.goto_def", "edit.comment", "", "edit.fold", "edit.unfold", "edit.fold_all",
                    "edit.unfold_all"):
            menu.addAction(registry.commands[key].action) if key else menu.addSeparator()
        cursor = self.textCursor()
        expression = cursor.selectedText().strip() or self._debug_word_at(event.pos())
        if expression and "\n" not in expression and "\u2029" not in expression:
            menu.addSeparator()
            menu.addAction(icon("plus"), "Add to Watch", lambda: self.watchRequested.emit(expression))
            menu.addAction(icon("analyzer"), "Add to Logic Analyzer", lambda: self.plotRequested.emit(expression))
            menu.addAction(icon("chip"), "Inspect Memory", lambda: self.memoryRequested.emit(f"&({expression})"))
        menu.exec(event.globalPos())
        menu.deleteLater()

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


class FindBar(QFrame):
    """Integrated, non-modal Find and Replace for the current editor.

    Matches are found once in UTF-16 document coordinates, counted, and drawn
    as transient overlays.  The current match is a real editor selection so
    keyboard navigation and screen readers see it.  Replacement uses one edit
    block, making Replace All a single undo step.
    """

    MAX_MATCHES = 10_000
    MAX_HIGHLIGHTS = 4_000

    def __init__(self, tabs: "EditorTabs") -> None:
        super().__init__()
        self.setObjectName("findBar")
        self.tabs = tabs
        self._editor: CodeEditor | None = None
        self._matches: list[tuple[int, int]] = []
        self._match_objects = []
        self._current = -1
        self._scope = (0, 0)
        self._selection_anchor: tuple[int, int] = (-1, -1)
        self._truncated = False
        self._find_history: list[str] = []
        self._replace_history: list[str] = []

        self.find_edit = QLineEdit(placeholderText="Find in current file")
        self.find_edit.setObjectName("findEdit")
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setMinimumWidth(170)
        self.replace_edit = QLineEdit(placeholderText="Replace with")
        self.replace_edit.setObjectName("replaceEdit")
        self.replace_edit.setClearButtonEnabled(True)
        self.replace_edit.setMinimumWidth(170)

        self.case_box = self._option("Aa", "Match case")
        self.word_box = self._option("W", "Match whole word")
        self.regex_box = self._option(".*", "Regular expression")
        self.multiline_box = self._option("ML", "Let . match new lines in regular expressions")
        self.selection_box = self._option("Sel", "Search only inside the original selection")
        self.find_edit.setAccessibleName("Find in current file")
        self.replace_edit.setAccessibleName("Replace with")

        self.status = QLabel("")
        self.status.setObjectName("findStatus")
        self.status.setProperty("role", "mono")
        self.status.setAlignment(Qt.AlignCenter)

        self.prev_button = self._icon_button("find_prev", "Previous match (Shift+F3)")
        self.next_button = self._icon_button("find_next", "Next match (F3)")
        self.close_button = self._icon_button("close", "Close find (Esc)", danger=True)
        self.close_button.setObjectName("dockClose")

        self.replace_button = QPushButton("Replace")
        self.replace_button.setProperty("compact", True)
        self.replace_button.setToolTip("Replace the current match")
        self.replace_all_button = QPushButton("Replace All")
        self.replace_all_button.setProperty("compact", True)
        self.replace_all_button.setToolTip("Replace every match in this file")

        row1 = QHBoxLayout()
        row1.setSpacing(SPACE["xs"])
        row1.addWidget(self.find_edit, 1)
        self._find_tools, tools = self._tool_column()
        tools.addWidget(self.status)
        for option in (self.case_box, self.word_box, self.regex_box, self.multiline_box, self.selection_box):
            tools.addWidget(option)
        tools.addWidget(self.prev_button)
        tools.addWidget(self.next_button)
        tools.addSpacing(SPACE["xxs"])
        tools.addWidget(self.close_button)
        row1.addWidget(self._find_tools)

        self.replace_panel = QWidget()
        self.replace_panel.setObjectName("findReplaceRow")
        row2 = QHBoxLayout(self.replace_panel)
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(SPACE["xs"])
        row2.addWidget(self.replace_edit, 1)
        self._replace_tools, tools = self._tool_column()
        tools.setSpacing(SPACE["sm"])
        tools.addWidget(self.replace_button)
        tools.addWidget(self.replace_all_button)
        tools.addStretch(1)
        row2.addWidget(self._replace_tools)
        self.replace_panel.hide()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        lay.setSpacing(SPACE["sm"])
        lay.addLayout(row1)
        lay.addWidget(self.replace_panel)

        self._completion_models()
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(160)
        self._debounce.timeout.connect(self._recompute)

        self.find_edit.textChanged.connect(self._schedule)
        self.find_edit.returnPressed.connect(self.find_next)
        self.replace_edit.returnPressed.connect(self.replace_one)
        for option in (self.case_box, self.word_box, self.regex_box, self.multiline_box, self.selection_box):
            option.toggled.connect(self._option_changed)
        self.prev_button.clicked.connect(self.find_prev)
        self.next_button.clicked.connect(self.find_next)
        self.close_button.clicked.connect(self.close_bar)
        self.replace_button.clicked.connect(self.replace_one)
        self.replace_all_button.clicked.connect(self.replace_all)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.close_bar)

    @staticmethod
    def _tool_column() -> tuple[QWidget, QHBoxLayout]:
        column = QWidget()
        column.setObjectName("findTools")
        layout = QHBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE["xs"])
        return column, layout

    def _align_rows(self) -> None:
        """Give both rows' controls one width, so the Find and Replace fields line up.

        The counter is sized for its longest message, so results never resize the field."""
        self.status.ensurePolished()
        metrics = self.status.fontMetrics()
        longest = max(metrics.horizontalAdvance(text) for text in
                      ("Select text first", "Invalid regex", "10000 / 10000+", "10000 replaced"))
        self.status.setFixedWidth(longest + 2 * SPACE["xs"] + 2)
        for column in (self._find_tools, self._replace_tools):
            column.ensurePolished()
            column.setMinimumWidth(0)
            column.setMaximumWidth(16_777_215)
            column.layout().invalidate()
        width = max(self._find_tools.sizeHint().width(), self._replace_tools.sizeHint().width())
        self._find_tools.setFixedWidth(width)
        self._replace_tools.setFixedWidth(width)

    def _option(self, text: str, tip: str) -> QToolButton:
        from forgem.ui.widgets import option_button
        return option_button(text, tip)

    @staticmethod
    def _icon_button(icon_name: str, tip: str, danger: bool = False) -> QToolButton:
        from forgem.ui.widgets import icon_button
        button = icon_button(icon_name, tip)
        button.setAutoRaise(True)
        if danger:
            button.setProperty("destructive", True)
        return button

    def _completion_models(self) -> None:
        from PySide6.QtCore import QStringListModel
        self._find_model = QStringListModel(self._find_history, self)
        self._replace_model = QStringListModel(self._replace_history, self)
        for edit, model in ((self.find_edit, self._find_model), (self.replace_edit, self._replace_model)):
            completer = QCompleter(model, edit)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setCompletionMode(QCompleter.PopupCompletion)
            edit.setCompleter(completer)

    def _remember(self, edit: QLineEdit, model, value: str) -> None:
        if not value:
            return
        values = list(model.stringList())
        values = [value] + [item for item in values if item != value]
        del values[20:]
        model.setStringList(values)

    def _bind_editor(self) -> None:
        ed = self.tabs.current_editor()
        if ed is self._editor:
            return
        if self._editor is not None:
            try:
                self._editor.textChanged.disconnect(self._schedule)
            except (RuntimeError, TypeError):
                pass
            self._editor.set_search_highlights([], -1)
        self._editor = ed
        if ed is not None:
            ed.textChanged.connect(self._schedule)

    def editor_changed(self) -> None:
        self._bind_editor()
        self._scope = self._selection_scope()
        if self.isVisible():
            self._recompute()
        else:
            self._clear_highlights()

    def open(self, replace: bool = False) -> None:
        self._bind_editor()
        ed = self._editor
        if ed is None:
            return
        selected = ed.textCursor().selectedText().replace("\u2029", "\n")
        if selected and "\n" not in selected:
            self.find_edit.setText(selected)
            self.selection_box.setChecked(True)
            self._selection_anchor = self._selection_scope()
        else:
            self._selection_anchor = (-1, -1)
        self._scope = self._selection_scope()
        self.replace_panel.setVisible(replace)
        self.show()
        self._align_rows()
        self.raise_()
        self._recompute()
        target = self.replace_edit if replace and self.find_edit.text() else self.find_edit
        target.setFocus()
        if target is self.find_edit:
            self.find_edit.selectAll()
        else:
            self.replace_edit.selectAll()

    def close_bar(self) -> None:
        self._debounce.stop()
        self._clear_highlights()
        self.hide()
        ed = self.tabs.current_editor()
        if ed is not None:
            ed.setFocus()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._debounce.stop()
        self._clear_highlights()
        super().hideEvent(event)

    def _clear_highlights(self) -> None:
        if self._editor is not None:
            self._editor.set_search_highlights([], -1)

    def _selection_scope(self) -> tuple[int, int]:
        ed = self._editor
        if ed is None:
            return (0, 0)
        cur = ed.textCursor()
        if cur.hasSelection():
            start, end = sorted((cur.selectionStart(), cur.selectionEnd()))
            return start, end
        return 0, ed.document().characterCount() - 1

    def _selected_range(self) -> tuple[int, int]:
        ed = self._editor
        if ed is None:
            return (-1, -1)
        cursor = ed.textCursor()
        if not cursor.hasSelection():
            return (-1, -1)
        return tuple(sorted((cursor.selectionStart(), cursor.selectionEnd())))

    def _option_changed(self, *_args) -> None:
        if self.selection_box.isChecked():
            selection = self._selected_range()
            if selection[1] <= selection[0]:
                selection = self._selection_anchor
            if selection[1] > selection[0]:
                self._scope = selection
        self._schedule()

    def _schedule(self, *_args) -> None:
        if not self.isVisible():
            return
        self._debounce.start()

    def _regex(self):
        query = self.find_edit.text()
        if not query:
            return None, ""
        pattern = query if self.regex_box.isChecked() else QRegularExpression.escape(query)
        if self.word_box.isChecked():
            pattern = rf"\b(?:{pattern})\b"
        # ^ and $ anchor at every line, as in Find in Files and other IDEs.
        options = QRegularExpression.PatternOption.MultilineOption
        if not self.case_box.isChecked():
            options |= QRegularExpression.CaseInsensitiveOption
        options |= QRegularExpression.UseUnicodePropertiesOption
        if self.regex_box.isChecked() and self.multiline_box.isChecked():
            options |= QRegularExpression.DotMatchesEverythingOption
        regex = QRegularExpression(pattern, options)
        if not regex.isValid():
            return None, regex.errorString()
        return regex, ""

    def _recompute(self, *_args, anchor: int | None = None) -> None:
        from forgem.ui.widgets import set_state
        self._debounce.stop()
        self._bind_editor()
        ed = self._editor
        self._matches = []
        self._match_objects = []
        self._truncated = False
        if ed is None or not self.find_edit.text():
            self._current = -1
            self.status.setText("")
            set_state(self.find_edit, "error", False)
            self._clear_highlights()
            return
        regex, error = self._regex()
        if regex is None:
            self._current = -1
            self.status.setText("Invalid regex")
            self.status.setProperty("state", "error")
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
            set_state(self.find_edit, "error", True)
            self._clear_highlights()
            self.find_edit.setToolTip(error)
            return
        self.find_edit.setToolTip("")
        set_state(self.find_edit, "error", False)
        set_state(self.status, "state", "")
        # Document positions and QRegularExpression offsets are UTF-16 code units, while a
        # Python str indexes code points: slice the UTF-16 form so astral characters (emoji,
        # some CJK) before a selection scope cannot shift the matches.
        utf16 = ed.toPlainText().encode("utf-16-le")
        length = len(utf16) // 2
        if self.selection_box.isChecked():
            start, end = self._scope
            if end <= start:
                self._current = -1
                self.status.setText("Select text first")
                set_state(self.find_edit, "error", False)
                self._clear_highlights()
                return
        else:
            start, end = 0, length
        start, end = max(0, start), min(length, end)
        scope_text = utf16[2 * start:2 * end].decode("utf-16-le", errors="surrogatepass")
        iterator = regex.globalMatch(scope_text)
        while iterator.hasNext() and len(self._matches) < self.MAX_MATCHES:
            match = iterator.next()
            self._matches.append((start + match.capturedStart(), start + match.capturedEnd()))
            self._match_objects.append(match)
        if iterator.hasNext():
            self._truncated = True
        if not self._matches:
            self._current = -1
            self.status.setText("No results")
            self.status.setProperty("state", "")
            self._clear_highlights()
            return
        at = anchor if anchor is not None else ed.textCursor().selectionStart()
        self._current = next((i for i, (s, _e) in enumerate(self._matches) if s >= at), 0)
        self.status.setProperty("state", "")
        self._select_current(focus=False)

    def _select_current(self, focus: bool = False) -> None:
        ed = self._editor
        if ed is None or not self._matches or self._current < 0:
            return
        start, end = self._matches[self._current]
        cursor = QTextCursor(ed.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        ed.setTextCursor(cursor)
        ed.centerCursor()
        ed.set_search_highlights(self._matches[:self.MAX_HIGHLIGHTS], min(
            self._current, self.MAX_HIGHLIGHTS - 1))
        total = f"{len(self._matches)}+" if self._truncated else str(len(self._matches))
        self.status.setText(f"{self._current + 1} / {total}")
        if focus:
            ed.setFocus()

    def find_next(self) -> bool:
        if not self.isVisible() or self._editor is None:
            self.open(False)
            return bool(self._matches)
        if not self._matches:
            self._recompute()
        if not self._matches:
            return False
        self._current = (self._current + 1) % len(self._matches)
        self._select_current()
        self._remember(self.find_edit, self._find_model, self.find_edit.text())
        return True

    def find_prev(self) -> bool:
        if not self.isVisible() or self._editor is None:
            self.open(False)
            return bool(self._matches)
        if not self._matches:
            self._recompute()
        if not self._matches:
            return False
        self._current = (self._current - 1) % len(self._matches)
        self._select_current()
        self._remember(self.find_edit, self._find_model, self.find_edit.text())
        return True

    def _expanded_replacement(self, match) -> str:
        template = self.replace_edit.text()
        if not self.regex_box.isChecked() or match is None:
            return template

        def group(found):
            number = next(value for value in found.groups() if value is not None)
            return match.captured(int(number))

        pattern = re.compile(r"\\(?:g<(\d+)>|(\d+))|\$\{(\d+)\}|\$(\d+)")
        return pattern.sub(group, template)

    def _replace_ranges(self, indices) -> int:
        ed = self._editor
        if ed is None or not indices:
            return 0
        cursor = QTextCursor(ed.document())
        cursor.beginEditBlock()
        replaced = 0
        try:
            for index in sorted(indices, reverse=True):
                start, end = self._matches[index]
                match = self._match_objects[index] if index < len(self._match_objects) else None
                replacement = self._expanded_replacement(match)
                edit = QTextCursor(ed.document())
                edit.setPosition(start)
                edit.setPosition(end, QTextCursor.KeepAnchor)
                edit.insertText(replacement)
                replaced += 1
        finally:
            cursor.endEditBlock()
        self._remember(self.replace_edit, self._replace_model, self.replace_edit.text())
        return replaced

    def replace_one(self) -> int:
        if not self._matches:
            self._recompute()
        if not self._matches or self._current < 0:
            return 0
        index = self._current
        start, end = self._matches[index]
        match = self._match_objects[index] if index < len(self._match_objects) else None
        replacement = self._expanded_replacement(match)
        if self._replace_ranges([index]) != 1:
            return 0
        self._recompute(anchor=start + len(replacement))
        if not self._matches:
            self.status.setText("0 replaced")
        return 1

    def replace_all(self) -> int:
        self._recompute()
        if not self._matches:
            return 0
        count = self._replace_ranges(range(len(self._matches)))
        self._recompute()
        self.status.setText(f"{count} replaced")
        return count


class EditorTabs(QWidget):
    """Tabbed editors + find bar; the centre of the main window."""

    breakpointToggled = Signal(str, int, bool)
    cursorMoved = Signal(int, int)
    currentFileChanged = Signal(str)
    plotRequested = Signal(str)
    watchRequested = Signal(str)
    memoryRequested = Signal(str)
    editingStateChanged = Signal()
    zoomChanged = Signal(int, int)     # zoom percentage, effective point size
    revealRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from forgem.ui.tabs import ModernTabWidget
        self.tabs = ModernTabWidget()
        self.tabs.tabBar().tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._current_changed)
        self.tabs.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._tab_context_menu)
        self.find_bar = FindBar(self)
        self.find_bar.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.find_bar)
        #: Breakpoints per absolute path - survive closing a tab.
        self.breakpoints: dict[str, set[int]] = {}
        self.breakpoint_manager = None
        self._gutter_digits = 3
        self.diagnostics: dict[str, list[tuple[int, str, str]]] = {}
        self.exec_location: tuple[str, int] | None = None
        self.font_family, self.font_size, self.tab_width = "Monospace", 11, 4
        self.zoom_percent = 100
        self.word_wrap = False
        self.show_whitespace = False
        self.options = EditorOptions()
        #: CodeIntel shared by every editor (set by the main window)
        self.intel = None
        #: where Go to Definition jumped from - Alt+Left goes back
        self.history: list[tuple[str, int, int]] = []
        self.forward_history: list[tuple[str, int, int]] = []
        self.closed_history: list[tuple[str, int, int]] = []
        self.project_provider = None
        self._menu_index = -1
        self._make_tab_commands()

    def _make_tab_commands(self) -> None:
        def command(key: str, text: str, slot, shortcut: str = "", icon_name: str = "") -> QAction:
            action = QAction(icon(icon_name or "close_file"), text, self)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.setStatusTip(text)
            action.triggered.connect(slot)
            self.tab_commands[key] = action
            return action

        self.tab_commands: dict[str, QAction] = {}
        command("close", "Close File", lambda: self.close_tab(self._target_index()), "Ctrl+W", "close_file")
        command("close_others", "Close Other Files",
                lambda: self.close_others(self._target_index()), "", "close_all")
        command("close_all", "Close All Files", self.close_all, "Ctrl+Shift+W", "close_all")
        command("close_saved", "Close Saved Files", self.close_saved, "", "close_file")
        command("close_left", "Close Files to the Left",
                lambda: self.close_left(self._target_index()), "", "back")
        command("close_right", "Close Files to the Right",
                lambda: self.close_right(self._target_index()), "", "forward")
        command("reopen", "Reopen Closed File", self.reopen_closed_tab, "Ctrl+Shift+T", "refresh")
        command("next", "Next File Tab", lambda: self.cycle_tab(1), "Ctrl+Tab", "chevron_right")
        command("previous", "Previous File Tab", lambda: self.cycle_tab(-1), "Ctrl+Shift+Tab", "chevron_left")
        command("copy_path", "Copy File Path", self.copy_path, "", "copy")
        command("copy_relative", "Copy Relative Path", self.copy_relative_path, "", "copy")
        command("reveal", "Reveal in Project Explorer", self.reveal_current, "", "project")
        command("open_directory", "Open Containing Directory", self.open_containing_directory, "", "folder")
        self.close_shortcut = self.tab_commands["close"]

    def _target_index(self) -> int:
        if 0 <= self._menu_index < self.tabs.count():
            return self._menu_index
        return self.tabs.currentIndex()

    def _tab_context_menu(self, pos) -> None:
        bar = self.tabs.tabBar()
        index = bar.tabAt(pos)
        if index < 0:
            return
        self._menu_index = index
        self._update_tab_commands()
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        menu.addAction(self.tab_commands["close"])
        menu.addAction(self.tab_commands["close_others"])
        menu.addAction(self.tab_commands["close_left"])
        menu.addAction(self.tab_commands["close_right"])
        menu.addSeparator()
        menu.addAction(self.tab_commands["close_saved"])
        menu.addAction(self.tab_commands["close_all"])
        menu.addAction(self.tab_commands["reopen"])
        menu.addSeparator()
        menu.addAction(self.tab_commands["copy_path"])
        menu.addAction(self.tab_commands["copy_relative"])
        menu.addAction(self.tab_commands["reveal"])
        menu.addAction(self.tab_commands["open_directory"])
        try:
            menu.exec(bar.mapToGlobal(pos))
        finally:
            self._menu_index = -1
            self._update_tab_commands()

    def _update_tab_commands(self) -> None:
        if not hasattr(self, "tab_commands"):
            return
        count = self.tabs.count()
        current = self._target_index()
        self.tab_commands["close"].setEnabled(count > 0 and current >= 0)
        self.tab_commands["close_others"].setEnabled(count > 1 and current >= 0)
        self.tab_commands["close_all"].setEnabled(count > 0)
        self.tab_commands["close_saved"].setEnabled(any(not e.is_modified for e in self.editors()))
        self.tab_commands["close_left"].setEnabled(current > 0)
        self.tab_commands["close_right"].setEnabled(0 <= current < count - 1)
        self.tab_commands["reopen"].setEnabled(bool(self.closed_history))
        self.tab_commands["next"].setEnabled(count > 1)
        self.tab_commands["previous"].setEnabled(count > 1)
        for key in ("copy_path", "copy_relative", "reveal", "open_directory"):
            self.tab_commands[key].setEnabled(current >= 0)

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

    def open_file(self, path: str, line: int = 0, column: int = 0, *,
                  text: str | None = None) -> CodeEditor | None:
        path = os.path.normpath(os.path.abspath(path))
        ed = self.editor_for(path)
        if ed is None:
            if text is None and not os.path.isfile(path):
                message.warning(self, "File not found", "ForgeM could not open this file.", path,
                                window_title="Open file")
                return None
            ed = CodeEditor(path)
            ed.apply_settings(self.font_family, self.effective_font_size(), self.tab_width)
            try:
                if text is None:
                    ed.load(path)
                else:
                    ed.load_text(path, text)
            except OSError as exc:
                message.error(self, f"Could not read “{os.path.basename(path)}”", str(exc.strerror or exc),
                              path, window_title="Open file")
                return None
            ed.set_word_wrap(self.word_wrap)
            ed.set_show_whitespace(self.show_whitespace)
            ed.apply_options(self.options)
            ed.set_breakpoints(self.breakpoints.get(path, set()))
            ed.breakpoint_manager = self.breakpoint_manager
            ed.gutter_digits = self._gutter_digits
            ed.set_diagnostics(self.diagnostics.get(path, []))
            if self.exec_location and os.path.normpath(self.exec_location[0]) == path:
                ed.exec_line = self.exec_location[1]
                ed.refresh_selections()
            ed.intel = self.intel
            ed.evaluator = getattr(self, "evaluator", None)
            ed.action_registry = getattr(self, "action_registry", None)
            if ed.action_registry is not None:
                ed.addActions(ed.action_registry.editor_actions())
            ed.plotRequested.connect(self.plotRequested)
            ed.watchRequested.connect(self.watchRequested)
            ed.memoryRequested.connect(self.memoryRequested)
            ed.zoomRequested.connect(self._wheel_zoom)
            ed.undoAvailable.connect(self.editingStateChanged)
            ed.redoAvailable.connect(self.editingStateChanged)
            ed.copyAvailable.connect(self.editingStateChanged)
            ed.modificationChanged.connect(self.editingStateChanged)
            ed.definitionRequested.connect(self.jump_to)
            ed.breakpointToggled.connect(self._on_breakpoint)
            ed.breakpointsRemapped.connect(self._breakpoints_remapped)
            ed.blockCountChanged.connect(self._sync_gutters)
            ed.cursorPositionChanged.connect(lambda e=ed: self.cursorMoved.emit(*e.cursor_line_col()))
            ed.modifiedChanged.connect(lambda _m, e=ed: self._update_title(e))
            idx = self.tabs.addTab(ed, file_icon(path), os.path.basename(path))
            self.tabs.setTabToolTip(idx, path)
            self._sync_gutters()
            self._sync_breakpoints()
        self.tabs.setCurrentWidget(ed)
        if line:
            ed.go_to_line(line, column)
        self._update_tab_commands()
        return ed

    def set_breakpoint_manager(self, manager) -> None:
        self.breakpoint_manager = manager
        manager.changed.connect(self._sync_breakpoints)
        for editor in self.editors():
            editor.breakpoint_manager = manager
        self._sync_breakpoints()

    def _sync_breakpoints(self) -> None:
        if self.breakpoint_manager is None:
            return
        self.breakpoints = {}
        for spec in self.breakpoint_manager.specs.values():
            if spec.kind == "line":
                self.breakpoints.setdefault(os.path.normpath(spec.file), set()).add(spec.line)
        for editor in self.editors():
            editor.set_breakpoints(self.breakpoints.get(os.path.normpath(editor.path), set()), from_manager=True)

    def _breakpoints_remapped(self, path: str, mapping) -> None:
        if self.breakpoint_manager is not None:
            self.breakpoint_manager.remap(path, mapping)
        else:
            editor = self.editor_for(path)
            if editor:
                self.breakpoints[os.path.normpath(path)] = set(editor.breakpoints)

    def _sync_gutters(self, *_args) -> None:
        required = max([3] + [len(str(editor.blockCount())) for editor in self.editors()])
        self._gutter_digits = max(self._gutter_digits, required)
        for editor in self.editors():
            editor.gutter_digits = self._gutter_digits
            editor._update_gutter_width()

    def set_intel(self, intel) -> None:
        self.intel = intel
        for ed in self.editors():
            ed.intel = intel

    def set_options(self, options: EditorOptions) -> None:
        """Apply Preferences > Editor behaviour to every open editor and to new ones."""
        self.options = options
        for ed in self.editors():
            ed.apply_options(options)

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
        self.forward_history.clear()
        return self.open_file(path, line, column)

    def go_back(self) -> bool:
        while self.history:
            path, line, col = self.history.pop()
            if os.path.isfile(path):
                current = self.current_editor()
                if current:
                    self.forward_history.append((current.path, *current.cursor_line_col()))
                self.open_file(path, line, col)
                self.editingStateChanged.emit()
                return True
        return False

    def go_forward(self) -> bool:
        while self.forward_history:
            path, line, column = self.forward_history.pop()
            if os.path.isfile(path):
                current = self.current_editor()
                if current:
                    self.history.append((current.path, *current.cursor_line_col()))
                self.open_file(path, line, column)
                self.editingStateChanged.emit()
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

    def save_editor(self, ed: CodeEditor) -> bool:
        """Save one file; on failure say why and keep its changes (returns False)."""
        try:
            ed.save()
        except OSError as exc:
            message.error(self, f"Could not save “{os.path.basename(ed.path)}”",
                          "Your changes are still in the editor; nothing was lost.",
                          f"{ed.path}\n{exc.strerror or exc}", window_title="Save failed")
            return False
        return True

    def resolve_unsaved(self, editors: list[CodeEditor]) -> bool:
        """Ask about each unsaved file (Save / Don't Save / Cancel) before anything is closed.

        Returns False - and closes nothing - when the person cancels or a save fails.
        Discard decisions belong only to this close operation; a later Cancel never
        leaves an editor marked for silent disposal."""
        for ed in editors:
            if not ed.is_modified:
                continue
            idx = self.tabs.indexOf(ed)
            if idx >= 0:
                self.tabs.setCurrentIndex(idx)
            answer = message.ask_save(self, os.path.basename(ed.path), ed.path)
            if answer == "cancel":
                return False
            if answer == "save" and not self.save_editor(ed):
                return False
        return True

    def close_tab(self, index: int) -> bool:
        ed = self.tabs.widget(index)
        return self._close_editors([ed]) if isinstance(ed, CodeEditor) else False

    def _remove_tab(self, index: int, remember: bool = True) -> None:
        ed = self.tabs.widget(index)
        if isinstance(ed, CodeEditor):
            ed.hide_popups()
            if remember and ed.path:
                line, column = ed.cursor_line_col()
                self.closed_history.append((ed.path, line, column))
                del self.closed_history[:-30]
        transient.dismiss_all("editor closed")
        self.tabs.removeTab(index)
        if ed:
            ed.deleteLater()
        self._update_tab_commands()

    def close_all(self) -> bool:
        """Close every tab; unsaved files are asked about first, and Cancel keeps them all open."""
        return self._close_editors(self.editors())

    def _close_editors(self, editors: list[CodeEditor]) -> bool:
        editors = [ed for ed in editors if isinstance(ed, CodeEditor) and self.tabs.indexOf(ed) >= 0]
        if not editors:
            return True
        if not self.resolve_unsaved([ed for ed in editors if ed.is_modified]):
            return False
        for ed in editors:
            index = self.tabs.indexOf(ed)
            if index >= 0:
                self._remove_tab(index)
        return True

    def close_others(self, index: int) -> bool:
        target = self.tabs.widget(index)
        if not isinstance(target, CodeEditor):
            return False
        return self._close_editors([ed for ed in self.editors() if ed is not target])

    def close_saved(self) -> bool:
        return self._close_editors([ed for ed in self.editors() if not ed.is_modified])

    def close_left(self, index: int) -> bool:
        if index < 0:
            return False
        return self._close_editors(self.editors()[:index])

    def close_right(self, index: int) -> bool:
        if index < 0:
            return False
        return self._close_editors(self.editors()[index + 1:])

    def reopen_closed_tab(self) -> bool:
        while self.closed_history:
            path, line, column = self.closed_history.pop()
            if os.path.isfile(path):
                self.open_file(path, line, column)
                self._update_tab_commands()
                return True
        self._update_tab_commands()
        return False

    def cycle_tab(self, direction: int) -> bool:
        count = self.tabs.count()
        if count < 2:
            return False
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + direction) % count)
        return True

    def _target_editor(self) -> CodeEditor | None:
        editor = self.tabs.widget(self._target_index())
        return editor if isinstance(editor, CodeEditor) else None

    def copy_path(self) -> bool:
        ed = self._target_editor()
        if ed is None:
            return False
        QApplication.clipboard().setText(ed.path)
        return True

    def copy_relative_path(self) -> bool:
        ed = self._target_editor()
        if ed is None:
            return False
        project = self.project_provider() if callable(self.project_provider) else None
        QApplication.clipboard().setText(project.relpath(ed.path) if project is not None else os.path.basename(ed.path))
        return True

    def reveal_current(self) -> bool:
        ed = self._target_editor()
        if ed is None:
            return False
        self.revealRequested.emit(ed.path)
        return True

    def open_containing_directory(self) -> bool:
        ed = self._target_editor()
        if ed is None:
            return False
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(ed.path)))
        return True

    def save_current(self) -> bool:
        ed = self.current_editor()
        return self.save_editor(ed) if ed else True

    def save_all(self) -> int:
        """Save every changed file; a file that cannot be saved is reported and stays unsaved."""
        n = 0
        for ed in self.editors():
            if ed.is_modified and self.save_editor(ed):
                n += 1
        return n

    def unsaved(self) -> list[CodeEditor]:
        return [e for e in self.editors() if e.is_modified]

    def _current_changed(self, _idx: int) -> None:
        transient.dismiss_all("tab switched")
        self.find_bar.editor_changed()
        ed = self.current_editor()
        self.currentFileChanged.emit(ed.path if ed else "")
        if ed:
            self.cursorMoved.emit(*ed.cursor_line_col())
        self._update_tab_commands()

    # -------------------------------------------------------- breakpoints
    def _on_breakpoint(self, path: str, line: int, on: bool) -> None:
        if self.breakpoint_manager is not None:
            self.breakpointToggled.emit(path, line, on)
            return
        bps = self.breakpoints.setdefault(os.path.normpath(path), set())
        (bps.add if on else bps.discard)(line)
        self.breakpointToggled.emit(path, line, on)

    def all_breakpoints(self) -> list[tuple[str, int]]:
        if self.breakpoint_manager is not None:
            return sorted((s.file, s.line) for s in self.breakpoint_manager.specs.values() if s.kind == "line")
        # open editors know the latest (edit-shifted) line numbers
        for ed in self.editors():
            self.breakpoints[os.path.normpath(ed.path)] = set(ed.breakpoints)
        return sorted((p, ln) for p, lines in self.breakpoints.items() for ln in lines)

    def clear_breakpoints(self) -> None:
        if self.breakpoint_manager is not None:
            self.breakpoint_manager.clear()
            return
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
    def effective_font_size(self) -> int:
        return max(6, min(40, round(self.font_size * self.zoom_percent / 100)))

    def _apply_effective_font(self) -> None:
        size = self.effective_font_size()
        for ed in self.editors():
            cursor = QTextCursor(ed.textCursor())
            first_block = ed.firstVisibleBlock().blockNumber()
            ed.apply_settings(self.font_family, size, self.tab_width)
            ed.setTextCursor(cursor)
            if first_block > 0:
                block = ed.document().findBlockByNumber(first_block)
                if block.isValid():
                    ed.verticalScrollBar().setValue(
                        max(ed.verticalScrollBar().minimum(),
                            round(ed.blockBoundingGeometry(block).translated(ed.contentOffset()).top())))

    def apply_settings(self, family: str, size: int, tab_width: int, zoom: int | None = None) -> None:
        self.font_family, self.font_size, self.tab_width = family, size, tab_width
        if zoom is not None:
            self.zoom_percent = max(60, min(250, int(zoom)))
        self._apply_effective_font()

    def set_zoom(self, percent: int) -> None:
        value = max(60, min(250, int(percent)))
        if value == self.zoom_percent:
            return
        self.zoom_percent = value
        self._apply_effective_font()
        self.zoomChanged.emit(self.zoom_percent, self.effective_font_size())

    def zoom_in(self) -> None:
        self.set_zoom(self.zoom_percent + 10)

    def zoom_out(self) -> None:
        self.set_zoom(self.zoom_percent - 10)

    def reset_zoom(self) -> None:
        self.set_zoom(100)

    def _wheel_zoom(self, direction: int) -> None:
        self.set_zoom(self.zoom_percent + (10 if direction > 0 else -10))

    def set_word_wrap(self, on: bool) -> None:
        """Wrap long lines at the editor width (every open and later opened file)."""
        self.word_wrap = bool(on)
        for ed in self.editors():
            ed.set_word_wrap(self.word_wrap)

    def set_show_whitespace(self, on: bool) -> None:
        """Show spaces and tabs as faint marks (every open and later opened file)."""
        self.show_whitespace = bool(on)
        for ed in self.editors():
            ed.set_show_whitespace(self.show_whitespace)

    def retheme(self) -> None:
        for i, ed in enumerate(self.editors()):
            ed.retheme()
            self.tabs.setTabIcon(i, file_icon(ed.path))
