"""Modern editor tabs.

* The close button is drawn by ForgeM: an ``×`` that shows on the active tab
  and on the tab under the mouse, with a rounded highlight when hovered;
* an unsaved file shows a dot in the same place, which turns into ``×`` when
  you point at it (so the tab width never jumps);
* middle-click closes a tab; long names are shortened in the middle; the
  tooltip shows the full path.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QTabBar, QTabWidget, QWidget

from forgem.ui import themes


class TabCloseButton(QAbstractButton):
    """The close control of one editor tab, with its own interaction states.

    * normal: a neutral × on the active tab and the tab under the mouse, nothing elsewhere;
    * hover: a red × on a red-tinted rounded surface that stays inside the button;
    * pressed: the same, stronger;
    * a modified file shows a dot instead, which turns into × when pointed at.

    The button never changes size, so the tab never changes width.
    """

    def __init__(self, bar: "ModernTabBar") -> None:
        super().__init__(bar)
        self.bar = bar
        self.modified = False
        from forgem.ui.design import SIZE
        self._size = SIZE["close_button"]
        self.setFixedSize(QSize(self._size, self._size))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Close (Ctrl+W) · middle-click a tab also closes it")
        self.setAttribute(Qt.WA_Hover, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(self._close)

    def _index(self) -> int:
        for i in range(self.bar.count()):
            if self.bar.tabButton(i, QTabBar.RightSide) is self:
                return i
        return -1

    def _close(self) -> None:
        i = self._index()
        if i >= 0:
            self.bar.tabCloseRequested.emit(i)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._size, self._size)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = themes.current()
        i = self._index()
        hovered = self.underMouse()
        pressed = self.isDown()
        tab_active = i == self.bar.currentIndex() or i == self.bar.hovered
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if hovered:
            bg = QColor(t.error)
            bg.setAlpha(76 if pressed else 44)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, 4, 4)
        if self.modified and not hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.text if tab_active else t.dim_text))
            p.drawEllipse(r.center(), 3.25, 3.25)
        elif hovered or tab_active:
            color = QColor(t.error if hovered else t.dim_text)
            p.setPen(QPen(color, 1.4, Qt.SolidLine, Qt.RoundCap))
            c = r.center()
            d = 3.25
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() + d, c.y() - d), QPointF(c.x() - d, c.y() + d))
        p.end()


class ModernTabBar(QTabBar):
    """The editor tab strip, painted by ForgeM.

    Geometry (left to right inside a tab): 12 px, file icon (16), 7 px, the name (elided in
    the middle), 8 px, the close button (18), 7 px.  ``tabSizeHint`` reserves all of it, so
    no state ever changes a tab's width.

    * active tab: the editor's surface, so it flows into the code below, a 2 px accent line
      along its top and 1 px dividers at its sides;
    * hovered tab: a rounded surface inset 5 px from the top and bottom and 2 px from the
      sides - it never touches the strip's edges or a neighbour;
    * other tabs: secondary text on the strip, with short dividers between them.
    """

    PAD_L, ICON, GAP, CLOSE_GAP, PAD_R = 12, 16, 7, 8, 7

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("editorTabs")
        self.hovered = -1
        self._press_x: float | None = None
        self._dragging = False
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setElideMode(Qt.ElideMiddle)
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self.setDrawBase(False)
        self.setIconSize(QSize(self.ICON, self.ICON))
        self.currentChanged.connect(lambda _i: self._repaint_buttons())

    # ------------------------------------------------------------------ geometry
    def _height(self) -> int:
        from forgem.ui.themes import control_metrics
        return control_metrics()["tab_h"]

    def tabSizeHint(self, index: int) -> QSize:  # noqa: N802
        from PySide6.QtGui import QFontMetrics
        from forgem.ui.design import SIZE
        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(self.tabText(index))
        fixed = self.PAD_L + self.ICON + self.GAP + self.CLOSE_GAP + SIZE["close_button"] + self.PAD_R
        return QSize(max(96, min(260, fixed + text_w)), self._height())

    def minimumTabSizeHint(self, index: int) -> QSize:  # noqa: N802
        s = self.tabSizeHint(index)
        return QSize(min(s.width(), 96), s.height())

    def tabLayoutChange(self) -> None:  # noqa: N802
        super().tabLayoutChange()
        self._place_buttons()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_buttons()

    def _place_buttons(self) -> None:
        """Close buttons sit PAD_R from the tab's right edge, centred vertically."""
        for i in range(self.count()):
            b = self.tabButton(i, QTabBar.RightSide)
            if b is None:
                continue
            r = self.tabRect(i)
            b.move(r.right() + 1 - self.PAD_R - b.width(), r.top() + (r.height() - b.height()) // 2)

    def tabInserted(self, index: int) -> None:  # noqa: N802
        super().tabInserted(index)
        self.setTabButton(index, QTabBar.RightSide, TabCloseButton(self))
        self._place_buttons()

    def set_modified(self, index: int, modified: bool) -> None:
        b = self.tabButton(index, QTabBar.RightSide)
        if isinstance(b, TabCloseButton) and b.modified != modified:
            b.modified = modified
            b.update()

    def _repaint_buttons(self) -> None:
        for i in range(self.count()):
            b = self.tabButton(i, QTabBar.RightSide)
            if b is not None:
                b.update()
        self.update()

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QFontMetrics
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.panel))
        cur = self.currentIndex()
        divider = QColor(t.divider)
        # the strip's bottom line; the active tab covers it so it joins the editor
        p.fillRect(QRectF(0, self.height() - 1, self.width(), 1), divider)
        fm = QFontMetrics(self.font())
        for i in range(self.count()):
            r = self.tabRect(i)
            if not r.intersects(self.rect()) or (self._dragging and i == cur):
                continue
            active = i == cur
            hover = i == self.hovered and not active
            rf = QRectF(r)
            if active:
                p.fillRect(rf, QColor(t.base))
                p.fillRect(QRectF(rf.left(), rf.top(), 1, rf.height()), divider)
                p.fillRect(QRectF(rf.right(), rf.top(), 1, rf.height()), divider)
                p.fillRect(QRectF(rf.left(), rf.top(), rf.width(), 2), QColor(t.accent))
            elif hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.hover))
                p.drawRoundedRect(rf.adjusted(3, 5, -3, -5), 6, 6)
            else:
                nxt = i + 1
                if nxt < self.count() and nxt != cur and nxt != self.hovered and i != self.hovered:
                    p.fillRect(QRectF(rf.right(), rf.top() + 10, 1, rf.height() - 20), divider)
            x = rf.left() + self.PAD_L
            ic = self.tabIcon(i)
            if not ic.isNull():
                mode = ic.Mode.Normal if self.isTabEnabled(i) else ic.Mode.Disabled
                ic.paint(p, int(x), int(rf.center().y() - self.ICON / 2), self.ICON, self.ICON,
                         Qt.AlignCenter, mode)
                x += self.ICON + self.GAP
            from forgem.ui.design import SIZE
            right = rf.right() + 1 - self.PAD_R - SIZE["close_button"] - self.CLOSE_GAP
            text = fm.elidedText(self.tabText(i), Qt.ElideMiddle, max(0, int(right - x)))
            p.setPen(QColor(t.text if (active or hover) else t.dim_text))
            p.setFont(self.font())
            p.drawText(QRectF(x, rf.top(), max(0.0, right - x), rf.height()),
                       Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine, text)
        p.end()

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._press_x = event.position().x()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtWidgets import QApplication
        if (self._press_x is not None and event.buttons() & Qt.LeftButton and self.isMovable()
                and abs(event.position().x() - self._press_x) >= QApplication.startDragDistance()):
            self._dragging = True
        i = -1 if self._dragging else self.tabAt(event.position().toPoint())
        if i != self.hovered:
            self.hovered = i
            self._repaint_buttons()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hovered = -1
        self._repaint_buttons()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._press_x = None
        if self._dragging:
            self._dragging = False
            self.update()
        if event.button() == Qt.MiddleButton:
            i = self.tabAt(event.position().toPoint())
            if i >= 0:
                self.tabCloseRequested.emit(i)
                return
        super().mouseReleaseEvent(event)
        self._place_buttons()


class _TabCorner(QWidget):
    """The strip's right end (the open-files button): as tall as the tabs, so Qt places it
    level with them and its bottom line continues the strip's."""

    def __init__(self, height_fn, parent=None) -> None:
        super().__init__(parent)
        self._height_fn = height_fn
        self.setObjectName("tabCorner")
        self.setAttribute(Qt.WA_StyledBackground, True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().sizeHint().width(), self._height_fn())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()


class ModernTabWidget(QTabWidget):
    """A ``QTabWidget`` using :class:`ModernTabBar`, with an "open files" list button.

    When more files are open than fit, the strip scrolls (arrow buttons) and the
    list button at its right end shows every open file, the current one checked,
    so any file is two clicks away however many are open.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("editorTabWidget")
        self.setTabBar(ModernTabBar(self))
        self.setDocumentMode(True)
        self.setMovable(True)
        from PySide6.QtWidgets import QMenu, QToolButton
        from forgem.ui.icons import icon
        self.list_button = QToolButton(self)
        self.list_button.setObjectName("tabListButton")
        self.list_button.setIcon(icon("chevron_down"))
        self.list_button.setToolTip("Open files - pick one to switch to it")
        self.list_button.setPopupMode(QToolButton.InstantPopup)
        self.list_button.setAutoRaise(True)
        self._menu = QMenu(self.list_button)
        self._menu.aboutToShow.connect(self._fill_menu)
        self.list_button.setMenu(self._menu)
        # the corner continues the strip, bottom line included
        from PySide6.QtWidgets import QHBoxLayout
        corner = _TabCorner(self.tabBar()._height, self)
        lay = QHBoxLayout(corner)
        lay.setContentsMargins(0, 0, 0, 1)
        lay.setSpacing(0)
        lay.addWidget(self.list_button, 0, Qt.AlignVCenter)
        self.corner = corner
        self.setCornerWidget(corner, Qt.TopRightCorner)
        self.list_button.setVisible(False)

    def tabInserted(self, index: int) -> None:  # noqa: N802
        super().tabInserted(index)
        self.list_button.setVisible(self.count() > 1)

    def tabRemoved(self, index: int) -> None:  # noqa: N802
        super().tabRemoved(index)
        self.list_button.setVisible(self.count() > 1)

    def _fill_menu(self) -> None:
        self._menu.clear()
        for i in range(self.count()):
            a = self._menu.addAction(self.tabIcon(i), self.tabText(i))
            a.setCheckable(True)
            a.setChecked(i == self.currentIndex())
            a.setToolTip(self.tabToolTip(i))
            a.triggered.connect(lambda _c=False, i=i: self.setCurrentIndex(i))

    def modern_bar(self) -> ModernTabBar:
        return self.tabBar()
