"""The editor minimap: the file in miniature, beside the scroll bar.

Each visible (not folded) line is ``LINE_PITCH`` pixels high and each character one pixel
wide, in the colour the syntax highlighter gave it.  A soft slider marks the part of the
file on screen; click or drag it to scroll.  Breakpoints, errors, warnings and the
execution line keep a coloured mark, so they can be found in a long file.

Only the lines that fall inside the widget are painted, and each line's coloured runs are
kept until the text changes, so scrolling costs the same however long the file is.
"""

from __future__ import annotations

from bisect import bisect_left

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from forgem.ui import themes
from forgem.ui.design import SIZE, SPACE

LINE_PITCH = 3
INK_HEIGHT = 2
CHAR_WIDTH = 1
#: The minimap gives way when the code beside it would get narrower than this many columns.
MIN_CODE_COLUMNS = 48


class Minimap(QWidget):
    def __init__(self, editor) -> None:
        super().__init__(editor)
        self.editor = editor
        self.setObjectName("minimap")
        self.setAccessibleName("Minimap")
        self.setCursor(Qt.ArrowCursor)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self._lines: list[int] | None = None
        self._runs: dict[int, list[tuple[int, int, QColor]]] = {}    # block -> coloured runs
        self._hover = False
        self._drag: tuple[float, int] | None = None      # (press y, first line index then)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self.invalidate)
        editor.textChanged.connect(self.schedule)
        editor.verticalScrollBar().valueChanged.connect(self.update)

    # ------------------------------------------------------------ model
    def schedule(self) -> None:
        self._timer.start()

    def invalidate(self) -> None:
        self._timer.stop()
        self._lines = None
        self._runs.clear()
        self.update()

    def lines(self) -> list[int]:
        """Block numbers shown, top to bottom (folded lines are left out)."""
        if self._lines is None:
            found = []
            block = self.editor.document().firstBlock()
            while block.isValid():
                if block.isVisible():
                    found.append(block.blockNumber())
                block = block.next()
            self._lines = found
        return self._lines

    def visible_range(self) -> tuple[int, int]:
        """``(first, count)``: the editor's viewport as indexes into :meth:`lines`."""
        editor = self.editor
        lines = self.lines()
        block = editor.firstVisibleBlock()
        first = bisect_left(lines, block.blockNumber())
        top = editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top()
        height = editor.viewport().height()
        count = 0
        while block.isValid() and top < height:
            if block.isVisible():
                top += editor.blockBoundingRect(block).height()
                count += 1
            block = block.next()
        # past the end of a short file the viewport still holds this many rows
        rows = max(1, height // max(1, editor.fontMetrics().lineSpacing()))
        return first, count if block.isValid() else max(count, min(rows, len(lines)))

    def content_offset(self) -> int:
        """How far the miniature itself is scrolled, when it is taller than the widget."""
        excess = len(self.lines()) * LINE_PITCH - self.height()
        bar = self.editor.verticalScrollBar()
        if excess <= 0 or bar.maximum() <= 0:
            return 0
        return round(excess * bar.value() / bar.maximum())

    def slider_rect(self) -> QRectF:
        first, count = self.visible_range()
        return QRectF(0, first * LINE_PITCH - self.content_offset(), self.width(),
                      max(count, 1) * LINE_PITCH)

    def scroll_to(self, index: int) -> None:
        """Put ``lines()[index]`` at the top of the editor."""
        lines = self.lines()
        if not lines:
            return
        number = lines[max(0, min(index, len(lines) - 1))]
        block = self.editor.document().findBlockByNumber(number)
        self.editor.verticalScrollBar().setValue(block.firstLineNumber())

    # ------------------------------------------------------------ input
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        y = event.position().y()
        if not self.slider_rect().contains(event.position()):
            _first, count = self.visible_range()
            self.scroll_to(int((y + self.content_offset()) // LINE_PITCH) - count // 2)
        self._drag = (y, self.visible_range()[0])
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        pressed, first = self._drag
        _now, count = self.visible_range()
        span = max(0, len(self.lines()) - count)
        # the slider's travel in pixels maps onto the lines that can be at the top
        travel = min(self.height() - count * LINE_PITCH, span * LINE_PITCH)
        if travel > 0:
            self.scroll_to(first + round((event.position().y() - pressed) * span / travel))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        self.editor.wheelEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        self._runs.clear()
        self.update()

    # ------------------------------------------------------------ painting
    def paintEvent(self, event) -> None:  # noqa: N802
        t = themes.current()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(t.base))
        p.fillRect(0, 0, 1, self.height(), QColor(t.divider))
        lines = self.lines()
        offset = self.content_offset()
        first = offset // LINE_PITCH
        last = min(len(lines), first + self.height() // LINE_PITCH + 2)
        document = self.editor.document()
        tab = max(1, self.editor.tab_width)
        left = SPACE["sm"]
        limit = self.width() - left
        plain = QColor(t.text)
        for index in range(first, last):
            number = lines[index]
            runs = self._runs.get(number)
            if runs is None:
                block = document.findBlockByNumber(number)
                if not block.isValid():
                    continue
                runs = self._runs[number] = self._line_runs(block, limit, tab, plain)
            y = index * LINE_PITCH - offset
            for column, width, colour in runs:
                p.fillRect(left + column * CHAR_WIDTH, y, width * CHAR_WIDTH, INK_HEIGHT, colour)
        self._paint_marks(p, t, lines, offset)
        slider = QColor(t.text)
        slider.setAlpha(40 if self._drag else 30 if self._hover else 18)
        p.fillRect(self.slider_rect(), slider)
        p.end()

    @staticmethod
    def _line_runs(block, limit: int, tab: int, plain: QColor) -> list[tuple[int, int, QColor]]:
        """``(column, width, colour)`` for each stretch of same-coloured ink on a line."""
        text = block.text()[:limit]
        if not text.strip():
            return []
        colours: list[QColor] = [plain] * len(text)
        for span in block.layout().formats():
            brush = span.format.foreground()
            if brush.style() == Qt.NoBrush:
                continue
            colour = brush.color()
            for position in range(max(0, span.start), min(len(text), span.start + span.length)):
                colours[position] = colour
        runs = []
        column, run_start, run_colour = 0, -1, None
        for position, char in enumerate(text + " "):
            ink = not char.isspace()
            colour = colours[position] if ink else None
            if run_start >= 0 and colour != run_colour:
                faded = QColor(run_colour)
                faded.setAlpha(175)
                width = min(column, limit) - run_start
                if width > 0:
                    runs.append((run_start, width, faded))
                run_start = -1
            if ink and run_start < 0:
                if column >= limit:
                    break
                run_start, run_colour = column, colour
            column += tab - column % tab if char == "\t" else 1
        return runs

    def marks(self) -> dict[int, str]:
        """Block number -> kind of mark; the most urgent kind wins a line."""
        editor = self.editor
        found = {line - 1: "breakpoint" for line in editor.breakpoints}
        for line, severity, _message in editor.diagnostics:
            if severity == "error" or found.get(line - 1) != "error":
                found[line - 1] = "error" if severity == "error" else "warning"
        if editor.exec_line:
            found[editor.exec_line - 1] = "execution"
        return found

    def _paint_marks(self, p, t, lines: list[int], offset: int) -> None:
        colours = {"breakpoint": t.error, "error": t.error, "warning": t.warning,
                   "execution": t.p.exec_marker}
        for number, kind in self.marks().items():
            if not lines:
                break
            index = min(bisect_left(lines, number), len(lines) - 1)
            y = index * LINE_PITCH - offset
            if -LINE_PITCH <= y <= self.height():
                colour = QColor(colours[kind])
                if kind == "breakpoint":
                    p.fillRect(1, y - 1, SPACE["xs"], LINE_PITCH + 1, colour)
                else:
                    colour.setAlpha(120)
                    p.fillRect(1, y - 1, self.width() - 1, LINE_PITCH + 1, colour)


def minimap_width(editor) -> int:
    """The width the minimap takes beside ``editor`` now: 0 when there is no room for it."""
    columns = editor.fontMetrics().horizontalAdvance("0") * MIN_CODE_COLUMNS
    room = editor.contentsRect().width() - editor.gutter_width() - SIZE["minimap_w"]
    return SIZE["minimap_w"] if room >= columns else 0
