"""Transient popups (hover cards, suggestion lists, parameter hints) and their lifecycle.

Why this module exists
----------------------
Hover help used to go through ``QToolTip.showText`` and the suggestion list was
a ``Qt.ToolTip`` top-level window.  Both are *separate windows* that the window
manager keeps above everything else, and nothing told them to go away when
ForgeM was minimized or another application took the focus: a hover card shown
just before Alt+Tab stayed floating over the desktop.

The fix has three parts:

1. **Ownership.**  :class:`HoverCard` and the suggestion popup are *child
   widgets of the main window* (an overlay raised above its contents), not
   top-level windows.  When the window is minimized, hidden or closed they go
   with it - there is no separate window left behind to orphan.
2. **One dismissal point.**  :class:`TransientManager` (one per application)
   closes every registered popup and Qt's own tooltip when the application
   stops being active (Alt+Tab, clicking another app), when any top-level window
   is minimized, hidden or closed, and on Escape.  Owners also call
   :func:`dismiss_all` on tab switches, editor close, project close and the end
   of a debug session.
3. **Stale requests.**  Every dismissal bumps :func:`generation`.  Code that
   computes popup content later (a hover timer, an asynchronous request) takes
   a :func:`token` first and shows the result only if :func:`still_valid` - so a
   response that arrives after the user minimized or moved on can't reopen it.
   :func:`may_show` also refuses while the anchor's window is not the active,
   visible, un-minimized window.
"""

from __future__ import annotations

import weakref
from forgem.ui.design import SPACE

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QToolTip, QVBoxLayout, QWidget

_manager: "TransientManager | None" = None


class TransientManager(QObject):
    """Closes every transient popup when its context goes away (see the module notes)."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._popups: "weakref.WeakSet[QWidget]" = weakref.WeakSet()
        self.generation = 0
        self.dismissals = 0                       # counted for tests
        app.applicationStateChanged.connect(self._state_changed)
        for widget in app.allWidgets():
            widget.installEventFilter(self)

    def register(self, popup: QWidget) -> None:
        self._popups.add(popup)

    def visible_popups(self) -> list[QWidget]:
        out = []
        for p in list(self._popups):
            try:
                if p.isVisible():
                    out.append(p)
            except RuntimeError:                  # its C++ side is gone
                pass
        return out

    def dismiss_all(self, reason: str = "") -> None:
        self.generation += 1
        self.dismissals += 1
        for p in list(self._popups):
            try:
                p.hide()
            except RuntimeError:
                pass
        QToolTip.hideText()

    def _state_changed(self, state) -> None:
        if state != Qt.ApplicationActive:
            self.dismiss_all("application inactive")

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.WindowStateChange and isinstance(obj, QWidget) and obj.isWindow():
            if obj.windowState() & Qt.WindowMinimized:
                self.dismiss_all("minimized")
        elif et in (QEvent.Hide, QEvent.Close) and isinstance(obj, QWidget) and obj.isWindow() \
                and not isinstance(obj, (HoverCard,)) and obj.windowType() not in (Qt.ToolTip, Qt.Popup):
            if self.visible_popups():
                self.dismiss_all("window hidden")
        elif et == QEvent.WindowDeactivate and isinstance(obj, QWidget) and obj.isWindow() \
                and obj.windowType() in (Qt.Window, Qt.Dialog):
            # Another window (or application) took the focus.
            if self.visible_popups():
                self.dismiss_all("window deactivated")
        elif et == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            if self.visible_popups():
                self.dismiss_all("escape")
                return True
        return False


def manager() -> TransientManager | None:
    """The application's manager (created on first use once a QApplication exists)."""
    global _manager
    app = QApplication.instance()
    if app is None:
        return None
    if _manager is None or _manager.parent() is not app:
        _manager = TransientManager(app)
    return _manager


def register(popup: QWidget) -> None:
    m = manager()
    if m:
        m.register(popup)


def dismiss_all(reason: str = "") -> None:
    m = manager()
    if m:
        m.dismiss_all(reason)
    else:
        QToolTip.hideText()


def generation() -> int:
    m = manager()
    return m.generation if m else 0


def token() -> int:
    """Take before computing popup content; check with :func:`still_valid` before showing it."""
    return generation()


def still_valid(tok: int) -> bool:
    return tok == generation()


def may_show(anchor: QWidget | None) -> bool:
    """A popup for ``anchor`` may appear only in an active, visible, un-minimized window."""
    if anchor is None:
        return False
    try:
        win = anchor.window()
        if not anchor.isVisible() or not win.isVisible() or win.windowState() & Qt.WindowMinimized:
            return False
    except RuntimeError:
        return False
    app = QGuiApplication.instance()
    if app is not None and app.platformName() in ("offscreen", "minimal"):
        return True                               # tests: there is no window manager to activate us
    return QGuiApplication.applicationState() == Qt.ApplicationActive


def overlay_host(anchor: QWidget) -> QWidget:
    """The widget an overlay popup lives in: the anchor's top-level window."""
    return anchor.window()


def place_in(host: QWidget, size, below: QPoint, above_y: int) -> QPoint:
    """Top-left (host coordinates) for a popup of ``size``: below the anchor point if it fits,
    else above ``above_y``; always kept inside the host."""
    r = host.rect()
    x = min(max(4, below.x()), max(4, r.width() - size.width() - 4))
    y = below.y()
    if y + size.height() > r.height() - 4:
        y = above_y - size.height()
    y = min(max(4, y), max(4, r.height() - size.height() - 4))
    return QPoint(x, y)


class HoverCard(QFrame):
    """Rich-text hover help drawn *inside* the main window.

    It follows one anchor widget: it hides when the pointer leaves the anchor
    (unless it moves into the card itself, so long text can be read and
    scrolled), when the anchor is hidden or destroyed, and on any dismissal.
    """

    def __init__(self, anchor: QWidget, pointer_bound: bool = True) -> None:
        host = overlay_host(anchor)
        super().__init__(host)
        self.setObjectName("hoverCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.anchor = anchor
        self.pointer_bound = pointer_bound      # False: stays while typing (parameter hints)
        self.label = QLabel(self)
        self.label.setObjectName("hoverText")
        self.label.setTextFormat(Qt.RichText)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["lg"], SPACE["md"], SPACE["lg"], SPACE["md"])
        lay.addWidget(self.label)
        self.hide()
        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(250)
        self._leave_timer.timeout.connect(self._maybe_hide)
        self.anchor_rect = QRect()                 # anchor-local rect the card belongs to
        anchor.installEventFilter(self)
        anchor.destroyed.connect(self._anchor_gone)
        register(self)

    # -- showing
    def show_text(self, global_pos: QPoint, html: str, anchor_rect: QRect | None = None,
                  tok: int | None = None) -> bool:
        """Show ``html`` near ``global_pos``. Refused (False) when the context is gone or stale."""
        if tok is not None and not still_valid(tok):
            return False
        if not html or not may_show(self.anchor):
            self.hide()
            return False
        host = self.parentWidget()
        if host is not self.anchor.window():      # the editor moved to another window
            self.setParent(self.anchor.window())
            host = self.parentWidget()
        self.label.setText(html)
        self.anchor_rect = anchor_rect or QRect()
        max_w = max(240, min(560, host.width() - 16))
        self.label.setMaximumWidth(max_w - 20)
        self.adjustSize()
        if self.width() > max_w:
            self.resize(max_w, self.heightForWidth(max_w) if self.hasHeightForWidth() else self.height())
        local = host.mapFromGlobal(global_pos)
        self.move(place_in(host, self.size(), QPoint(local.x() + 2, local.y() + 18), local.y() - 6))
        self.raise_()
        self.show()
        return True

    # -- hiding
    def _anchor_gone(self, *_a) -> None:
        self.anchor = None
        try:
            self.hide()
            self.deleteLater()
        except RuntimeError:
            pass

    def _maybe_hide(self) -> None:
        if not self.isVisible():
            return
        if self.underMouse() or self.label.underMouse():
            return
        self.hide()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        et = event.type()
        if obj is self.anchor:
            if et in (QEvent.Hide, QEvent.Close):
                self.hide()
            elif et == QEvent.Leave and self.pointer_bound:
                self._leave_timer.start()
            elif et == QEvent.MouseButtonPress or et == QEvent.Wheel:
                self.hide()
            elif et == QEvent.MouseMove and self.pointer_bound and self.isVisible() \
                    and not self.anchor_rect.isNull():
                if not self.anchor_rect.adjusted(-4, -4, 4, 4).contains(event.position().toPoint()):
                    self.hide()                    # moved off the word this card is about
        return False

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.pointer_bound:
            self._leave_timer.start()
        super().leaveEvent(event)
