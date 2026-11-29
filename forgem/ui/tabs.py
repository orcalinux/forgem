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
from PySide6.QtWidgets import QAbstractButton, QTabBar, QTabWidget

from forgem.ui import themes


class TabCloseButton(QAbstractButton):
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
            # its own destructive hover / pressed surface, inside the button only
            bg = QColor(t.error)
            bg.setAlpha(72 if pressed else 40)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, 4, 4)
        if self.modified and not hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t.text if tab_active else t.dim_text))
            p.drawEllipse(r.center(), 3.5, 3.5)
        elif hovered or tab_active:
            color = QColor(t.error if hovered else t.dim_text)
            p.setPen(QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap))
            c = r.center()
            d = 3.5
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() + d, c.y() - d), QPointF(c.x() - d, c.y() + d))


class ModernTabBar(QTabBar):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("editorTabs")
        self.hovered = -1
        self.setMouseTracking(True)
        self.setElideMode(Qt.ElideMiddle)
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self.setDrawBase(False)
        self.setIconSize(QSize(16, 16))
        self.currentChanged.connect(lambda _i: self._repaint_buttons())

    def tabInserted(self, index: int) -> None:  # noqa: N802
        super().tabInserted(index)
        self.setTabButton(index, QTabBar.RightSide, TabCloseButton(self))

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

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        i = self.currentIndex()
        if i < 0:
            return
        # The active tab's accent: a short rounded line along its top edge, inset from the
        # corners so it follows the tab's rounded shape.
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter
        r = self.tabRect(i)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(themes.current().accent))
        top = r.top() + 5                       # the tab's top margin (style sheet)
        p.drawRoundedRect(QRectF(r.left() + 7, top, max(0, r.width() - 14), 2), 1, 1)
        p.end()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = self.tabAt(event.position().toPoint())
        if i != self.hovered:
            self.hovered = i
            self._repaint_buttons()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hovered = -1
        self._repaint_buttons()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MiddleButton:
            i = self.tabAt(event.position().toPoint())
            if i >= 0:
                self.tabCloseRequested.emit(i)
                return
        super().mouseReleaseEvent(event)


class ModernTabWidget(QTabWidget):
    """A ``QTabWidget`` using :class:`ModernTabBar`, with an "open files" list button.

    When more files are open than fit, the strip scrolls (arrow buttons) and the
    list button at its right end shows every open file, the current one checked,
    so any file is two clicks away however many are open.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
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
        self.setCornerWidget(self.list_button, Qt.TopRightCorner)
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
