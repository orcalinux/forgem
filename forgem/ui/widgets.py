"""Small shared components of the ForgeM design system.

* :class:`EmptyState` - the message a panel shows when it has nothing to show
  yet ("Halt the program to see the call stack"), with an optional action.  It
  sits over the panel's list (an overlay on the viewport), so the column
  headers stay and nothing in the panel's layout moves when it appears.
* :func:`flat_tree` - a tree/table set up the ForgeM way: flat rows, whole-row
  selection, no alternating stripes, uniform row height.
* :func:`set_state` - set a dynamic style property (``state``, ``error``...) and
  re-polish so the style sheet's ``[state="..."]`` rules apply at once.
* :class:`WrapLabel` - a word-wrapped label whose row is exactly as tall as its text.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QStyle, QStyledItemDelegate, QStyleOptionFrame, QTreeWidget,
                               QVBoxLayout, QWidget)
from forgem.ui.design import SPACE, raised_hover


def menu_section(menu, title: str):
    """A small caption heading a group of menu items ("WORKSPACE", "DEBUGGING").

    Qt's own menu sections draw as a plain line in this style, so the heading is a
    non-interactive label inside the menu; keyboard navigation skips it."""
    from PySide6.QtWidgets import QWidgetAction
    if menu.actions():
        menu.addSeparator()
    act = QWidgetAction(menu)
    lab = QLabel(title.upper())
    lab.setObjectName("menuSection")
    act.setDefaultWidget(lab)
    act.setEnabled(False)
    act.setProperty("section", title)
    menu.addAction(act)
    return act


def ensure_menu_check(action):
    """A checkable action must render its checkmark, not its icon.

    With a style sheet Qt draws the menu icon in the check column, so a checked item looks
    identical to an unchecked one.  This is applied again whenever a menu opens (and after a
    theme change) because actions can become checkable after they were registered.
    """
    action.setIconVisibleInMenu(not action.isCheckable())
    return action


def set_state(widget: QWidget, name: str, value) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)
    widget.update()


def icon_button(name: str, tooltip: str, parent: QWidget | None = None):
    """An accessible icon action with a stable hit target and an inset hover surface."""
    from PySide6.QtWidgets import QToolButton
    from forgem.ui.design import SIZE, SPACE
    from forgem.ui.icons import icon
    from forgem.ui.themes import control_metrics
    button = QToolButton(parent)
    button.setIcon(icon(name))
    button.setIconSize(QSize(SIZE["panel_icon"], SIZE["panel_icon"]))
    side = max(control_metrics()["control_h"], SIZE["panel_icon"] + 2 * SPACE["sm"])
    button.setFixedSize(side, side)
    button.setProperty("iconOnly", True)
    button.setProperty("overflow", name in ("more", "more_vertical"))
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setFocusPolicy(Qt.StrongFocus)
    return button


class StateButton(QPushButton):
    """Reserve the widest action label while retaining font-aware Qt button sizing."""

    def __init__(self, labels: tuple[str, ...], parent: QWidget | None = None):
        self.labels = labels
        super().__init__(labels[0], parent)

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        metrics = self.fontMetrics()
        maximum = max((metrics.size(Qt.TextShowMnemonic, label).width() for label in self.labels), default=0)
        size.setWidth(size.width() + max(0, maximum - metrics.size(Qt.TextShowMnemonic, self.text()).width()))
        return size

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


def option_button(text: str, tooltip: str, parent: QWidget | None = None):
    """Shared text toggle for search options; measured type and stable state geometry."""
    from PySide6.QtWidgets import QToolButton
    from forgem.ui.themes import control_metrics
    from forgem.ui.design import SPACE
    button = QToolButton(parent)
    button.setObjectName("findOption")
    button.setText(text)
    button.setCheckable(True)
    button.setAutoRaise(True)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setMinimumHeight(control_metrics()["control_h"])
    button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 2 * SPACE["md"])
    return button


class WrapLabel(QLabel):
    """A word-wrapped label whose size hint is the height its text needs at its current width.

    QLabel computes a wrapped label's size hint at a narrow guessed width, and QFormLayout gives
    the row that height, so wrapped text sits in empty space once the label is wider.  This
    label reports its height for the width it actually has."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        if self.width() > hint.width():
            return QSize(hint.width(), self.heightForWidth(self.width()))
        return hint

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()


class ElidedLabel(QLabel):
    """A one-line label that ends in "…" when it is too narrow, and never widens its panel.

    Plain QLabel reports its whole text as the minimum width, so one long summary line
    can force a dock (and the window) to be wider than the screen.  This label asks
    for no minimum width and shows the full text as its tooltip when it is cut."""

    def __init__(self, text: str = "", parent: QWidget | None = None, mode=Qt.ElideRight) -> None:
        super().__init__(text, parent)
        self.setTextFormat(Qt.PlainText)
        #: ``Qt.ElideMiddle`` for paths: the folder start and the file name both stay readable.
        self.elide_mode = mode
        self._auto_tip = ""

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 2, super().sizeHint().height())

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        rect = self.contentsRect()
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        text = self.fontMetrics().elidedText(self.text(), self.elide_mode, rect.width())
        p.drawText(rect, int(self.alignment() | Qt.AlignVCenter), text)
        # The full text on hover, only while it is cut; an explicit tooltip is never replaced.
        cut = text != self.text()
        if cut and self.toolTip() in ("", self._auto_tip) and self._auto_tip != self.text():
            self._auto_tip = self.text()
            self.setToolTip(self._auto_tip)
        elif not cut and self._auto_tip and self.toolTip() == self._auto_tip:
            self._auto_tip = ""
            self.setToolTip("")


class FittedLineEdit(QLineEdit):
    """A line edit whose minimum width always shows ``sample`` in full.

    The width comes from the active style (``sizeFromContents``), so the style
    sheet's padding and frame are counted - adding a guessed constant to the
    text width is what clipped the Memory address to ``:20000000``."""

    def __init__(self, text: str = "", sample: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._sample = sample or text

    def _fit(self, sample: str) -> QSize:
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        margins = self.textMargins()
        metrics = self.fontMetrics()
        contents = QSize(metrics.horizontalAdvance(sample) + margins.left() + margins.right() + 4,
                         metrics.height() + margins.top() + margins.bottom())
        return self.style().sizeFromContents(QStyle.CT_LineEdit, option, contents, self)

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(max(hint.width(), self._fit(self._sample).width()), hint.height())

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(max(self.minimumSizeHint().width(), self._fit(self._sample + "_" * 4).width()), hint.height())


class AdaptiveLineEdit(FittedLineEdit):
    """A line edit whose placeholder is the longest of ``placeholders`` that fits.

    A long example list ("g_counter · g_flags.3 · GPIOC.ODR.13 …") is useful in a
    wide bar but Qt cuts it mid-word ("g_cou…") in a narrow one.  The variants run
    from most to least detailed; the last one is always shown in full because it
    is also the minimum-width sample.  The full set stays in the tooltip."""

    def __init__(self, placeholders: tuple[str, ...], parent: QWidget | None = None) -> None:
        super().__init__("", placeholders[-1], parent)
        self._placeholders = tuple(placeholders)
        self.setPlaceholderText(self._placeholders[0])

    def _room(self) -> int:
        extra = self.height() if self.isClearButtonEnabled() else 0
        return self.width() - extra

    def _choose(self) -> None:
        room = self._room()
        chosen = self._placeholders[-1]
        for text in self._placeholders:
            if self._fit(text).width() <= room:
                chosen = text
                break
        if chosen != self.placeholderText():
            self.setPlaceholderText(chosen)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._choose()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._choose()


def danger_button(name: str, tip: str):
    """An icon-only button whose icon turns red with its red-tinted hover (close controls)."""
    from PySide6.QtWidgets import QToolButton
    from forgem.ui.icons import icon

    class DangerButton(QToolButton):
        def enterEvent(self, event) -> None:  # noqa: N802
            from forgem.ui import themes
            self.setIcon(icon(name, themes.current().p.error))
            super().enterEvent(event)

        def leaveEvent(self, event) -> None:  # noqa: N802
            self.setIcon(icon(name))
            super().leaveEvent(event)

    b = DangerButton()
    b.setIcon(icon(name))
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.NoFocus)
    return b


class DockHeader(QWidget):
    """The title row of a panel that stands alone or floats: its name, then Float and Close.

    Panels in a tab group don't show it (the tab strip is their header): the main window
    swaps it for :meth:`empty` whenever the arrangement changes (``_sync_dock_headers``).
    The header is a real title bar: dragging it moves the panel, double-clicking floats it.
    """

    def __init__(self, dock) -> None:
        super().__init__(dock)
        from PySide6.QtWidgets import QHBoxLayout, QToolButton
        from forgem.ui.icons import icon
        self.dock = dock
        self.setObjectName("dockHeader")
        self.setAttribute(Qt.WA_StyledBackground, True)
        from forgem.ui.themes import control_metrics
        self.setFixedHeight(control_metrics()["header_h"])     # lines up with the tab strips
        self.title = QLabel(dock.windowTitle())
        self.title.setObjectName("dockTitle")
        self.float_button = QToolButton()
        self.float_button.setObjectName("dockButton")
        self.float_button.setIcon(icon("float"))
        self.float_button.setAutoRaise(True)
        self.float_button.setFocusPolicy(Qt.NoFocus)
        self.float_button.setToolTip("Float this panel in its own window (double-click the header to dock it again)")
        self.float_button.clicked.connect(lambda: dock.setFloating(not dock.isFloating()))
        self.close_button = danger_button("close", "Close this panel (View menu brings it back)")
        self.close_button.setObjectName("dockClose")
        self.close_button.clicked.connect(dock.close)
        for b in (self.float_button, self.close_button):
            b.setIconSize(QSize(14, 14))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(SPACE["md"], 0, SPACE["sm"], 0)
        lay.setSpacing(SPACE["xxs"])
        lay.addWidget(self.title, 1)
        lay.addWidget(self.float_button)
        lay.addWidget(self.close_button)
        dock.windowTitleChanged.connect(self.title.setText)
        self._empty = QWidget(dock)
        self._empty.setFixedHeight(0)
        self._empty.setObjectName("dockHeaderEmpty")

    def sizeHint(self) -> QSize:  # noqa: N802
        # QDockWidget sizes its title bar from sizeHint(), not from the fixed height
        return QSize(super().sizeHint().width(), self.minimumHeight())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, self.minimumHeight())

    def empty(self) -> QWidget:
        """A zero-height title bar for when the panel sits in a tab group."""
        return self._empty

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.dock.setFloating(not self.dock.isFloating())
        event.accept()


def row_height(font, extra: int | None = None) -> int:
    """Row height from the font, not a fixed pixel count: text height plus even padding."""
    from forgem.ui.design import SPACE
    fm = QFontMetrics(font)
    return max(fm.height() + 2 * (SPACE["xs"] + 1 if extra is None else extra), 20)


class RowDelegate(QStyledItemDelegate):
    """Item painting for inspector rows.

    * no per-cell focus rectangle (the view draws one row-level focus marker);
    * row height follows the font (so it scales with font size and DPI);
    * an inline editor sized to the cell, so editing a value doesn't jump.
    """

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.state &= ~QStyle.State_HasFocus

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        s = super().sizeHint(option, index)
        return QSize(s.width(), max(s.height(), row_height(option.font)))

    def createEditor(self, parent, option, index):  # noqa: N802
        ed = super().createEditor(parent, option, index)
        if ed is not None:
            ed.setObjectName("cellEditor")
        return ed

    def updateEditorGeometry(self, editor, option, index) -> None:  # noqa: N802
        editor.setGeometry(option.rect)


SECTION_ROLE = Qt.UserRole + 40        # column 0 of a section header row ("Locals", "Watch")
SECTION_HINT_ROLE = Qt.UserRole + 41   # the muted note shown after the section title


class SectionRowDelegate(RowDelegate):
    """Section header rows that span the whole tree width: a bold title, then a muted note.

    A note written into the Value column was squeezed to that column's width
    ("no arguments in thi…").  A header row is not data, so it spans every
    column and its note gets the room left after the title; only a note longer
    than the whole row is elided, and the tooltip then carries it in full."""

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        if index.column() != 0 or not index.data(SECTION_ROLE):
            super().paint(painter, option, index)
            return
        from PySide6.QtGui import QFont, QPalette
        from PySide6.QtWidgets import QApplication, QStyleOptionViewItem
        from forgem.ui.design import SPACE
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        title, opt.text = opt.text, ""
        widget = opt.widget
        style = widget.style() if widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)
        rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget)
        selected = bool(opt.state & QStyle.State_Selected)
        painter.save()
        bold = QFont(opt.font)
        bold.setWeight(QFont.DemiBold)
        painter.setFont(bold)
        painter.setPen(opt.palette.color(QPalette.HighlightedText if selected else QPalette.Text))
        painter.drawText(rect, int(Qt.AlignVCenter | Qt.AlignLeft), title)
        hint = index.data(SECTION_HINT_ROLE) or ""
        if hint:
            note = QFont(opt.font)
            note.setWeight(QFont.Normal)
            note.setItalic(False)
            painter.setFont(note)
            from forgem.ui import themes
            painter.setPen(opt.palette.color(QPalette.HighlightedText) if selected
                           else QColor(themes.current().muted_text))
            left = rect.left() + QFontMetrics(bold).horizontalAdvance(title) + SPACE["lg"]
            room = QRect(left, rect.top(), max(0, rect.right() - left - SPACE["xs"]), rect.height())
            painter.drawText(room, int(Qt.AlignVCenter | Qt.AlignLeft),
                             QFontMetrics(note).elidedText(hint, Qt.ElideRight, room.width()))
        painter.restore()


class InspectorTree(QTreeWidget):
    """A flat data inspector: one continuous surface per row for hover and selection,
    and a single focus marker (an accent bar on the current row's left edge) instead of
    a dotted rectangle around one cell - so keyboard focus stays visible."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setItemDelegate(RowDelegate(self))

    def drawRow(self, painter: QPainter, option, index) -> None:  # noqa: N802
        super().drawRow(painter, option, index)
        if self.hasFocus() and index.row() == self.currentIndex().row() \
                and index.parent() == self.currentIndex().parent():
            from forgem.ui import themes
            painter.save()
            painter.fillRect(QRect(0, option.rect.top(), 2, option.rect.height()), QColor(themes.current().p.focus))
            painter.restore()


def flat_tree(headers: list[str], stretch_last: bool = True) -> QTreeWidget:
    t = InspectorTree()
    t.setHeaderLabels(headers)
    t.setAlternatingRowColors(False)
    t.setUniformRowHeights(True)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setAllColumnsShowFocus(True)
    t.setIndentation(14)
    t.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
    t.header().setStretchLastSection(stretch_last)
    t.header().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.header().setHighlightSections(False)
    t.setTextElideMode(Qt.ElideRight)
    return t


class EmptyState(QWidget):
    """A centred title, explanation and optional button over a list's viewport."""

    actionTriggered = Signal()

    def __init__(self, host: QAbstractItemView | QWidget, title: str = "", text: str = "",
                 action: str = "") -> None:
        target = host.viewport() if isinstance(host, QAbstractItemView) else host
        super().__init__(target)
        self.setObjectName("emptyStateBox")
        self.host = target
        self.title = QLabel()
        self.title.setObjectName("emptyTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setObjectName("emptyText")
        self.text.setAlignment(Qt.AlignCenter)
        self.text.setWordWrap(True)
        self.button = QPushButton()
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.actionTriggered)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*([SPACE["xl"]] * 4))
        lay.setSpacing(SPACE["sm"])
        lay.addStretch(1)
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addSpacing(4)
        lay.addWidget(self.button, 0, Qt.AlignHCenter)
        lay.addStretch(2)
        target.installEventFilter(self)
        self.set_message(title, text, action)
        self._fit()

    def set_message(self, title: str, text: str = "", action: str = "") -> None:
        self.title.setText(title)
        self.title.setVisible(bool(title))
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.button.setText(action)
        self.button.setVisible(bool(action))

    def _fit(self) -> None:
        self.setGeometry(self.host.rect())

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.host and event.type() == QEvent.Resize:
            self._fit()
        return False

    def showEvent(self, event) -> None:  # noqa: N802
        self._fit()
        self.raise_()
        super().showEvent(event)


#: Status words and their tone + icon.  Every status chip in ForgeM uses one of these, so
#: "Installed" or "Failed" looks the same in the Tool Manager, Preferences and the panels.
STATUS_TONES = {
    "installed": ("success", "ok"), "succeeded": ("success", "ok"), "connected": ("success", "ok"),
    "running": ("success", "run"), "available": ("info", "info"), "update": ("info", "download_file"),
    "warning": ("warning", "warning"), "repair": ("warning", "warning"), "incompatible": ("warning", "warning"),
    "missing": ("neutral", "pending"), "not_installed": ("neutral", "pending"), "disconnected": ("neutral", "pending"),
    "stopped": ("neutral", "square"), "paused": ("warning", "halt"), "unsupported": ("neutral", "minus"),
    "error": ("error", "error"), "failed": ("error", "error"), "busy": ("accent", "refresh"),
    "cancelled": ("neutral", "minus"), "unavailable": ("neutral", "minus"),
}


class StatusChip(QWidget):
    """Icon + word on a soft tinted surface.  The word carries the meaning, the colour only
    reinforces it, so the chip reads correctly without colour (and in high contrast)."""

    def __init__(self, kind: str = "missing", text: str = "", parent: QWidget | None = None) -> None:
        from PySide6.QtWidgets import QFrame
        super().__init__(parent)
        self.frame = QFrame(self)
        self.frame.setObjectName("statusChip")
        self.icon = QLabel(self.frame)
        self.icon.setObjectName("statusChipIcon")
        self.label = QLabel(self.frame)
        self.label.setObjectName("statusChipText")
        inner = QHBoxLayout(self.frame)
        inner.setContentsMargins(SPACE["sm"], SPACE["xxs"], SPACE["md"], SPACE["xxs"])
        inner.setSpacing(SPACE["xs"])
        inner.addWidget(self.icon)
        inner.addWidget(self.label)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.frame)
        self.kind = ""
        self.set_status(kind, text)

    def set_status(self, kind: str, text: str = "") -> None:
        from forgem.ui.icons import icon
        tone, icon_name = STATUS_TONES.get(kind, ("neutral", "info"))
        self.kind = kind
        self.label.setText(text or kind.replace("_", " ").capitalize())
        self.icon.setPixmap(icon(icon_name).pixmap(12, 12))
        self.icon.setFixedSize(12, 12)
        set_state(self.frame, "tone", tone)
        self.setAccessibleName(f"Status: {self.label.text()}")

    def text(self) -> str:
        return self.label.text()


class Stepper(QWidget):
    """A whole-number setting as [−] value [+]: for preferences people nudge (font size,
    zoom, tab width), where two large, separate targets beat two tiny stacked arrows.

    The value stays a real :class:`QSpinBox` (typing, arrow keys, wheel, validation, range
    and suffix all keep working); the buttons only step it.  A button at its limit is
    disabled, so the control shows when a value cannot go further.  The three parts keep
    a fixed ``SPACE["xs"]`` gap and never move when their state changes."""

    valueChanged = Signal(int)

    def __init__(self, minimum: int, maximum: int, step: int = 1, suffix: str = "", special: str = "",
                 name: str = "", parent: QWidget | None = None) -> None:
        from PySide6.QtWidgets import QSpinBox
        super().__init__(parent)
        self.setObjectName("stepper")
        self.spin = QSpinBox()
        # Not NoButtons: with the theme's ::up-button rules, Qt's stylesheet style then gives the
        # value's line edit a 1 px width and the number is not drawn.  The theme shrinks the
        # built-in buttons to nothing inside #stepper instead (themes.py, "steppers").
        self.spin.setRange(minimum, maximum)
        self.spin.setSingleStep(step)
        self.spin.setSuffix(suffix)
        if special:
            self.spin.setSpecialValueText(special)
        self.spin.setAlignment(Qt.AlignCenter)
        self.spin.setAccessibleName(name)
        metrics = self.spin.fontMetrics()
        widest = max(metrics.horizontalAdvance(f"{v}{suffix}") for v in (minimum, maximum))
        widest = max(widest, metrics.horizontalAdvance(special) if special else 0)
        self.spin.setMinimumWidth(widest + 4 * SPACE["md"])
        self.minus = icon_button("minus", f"Decrease {name}".strip())
        self.plus = icon_button("plus", f"Increase {name}".strip())
        for button, sign in ((self.minus, -1), (self.plus, 1)):
            button.setObjectName("stepperButton")
            button.setAutoRepeat(True)
            button.clicked.connect(lambda _=False, s=sign: self.spin.stepBy(s))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SPACE["xs"])
        lay.addWidget(self.minus)
        lay.addWidget(self.spin)
        lay.addWidget(self.plus)
        lay.addStretch(1)
        self.setFocusProxy(self.spin)
        self.spin.valueChanged.connect(self._changed)
        self._sync()

    def _changed(self, value: int) -> None:
        self._sync()
        self.valueChanged.emit(value)

    def _sync(self) -> None:
        value = self.spin.value()
        self.minus.setEnabled(self.isEnabled() and value > self.spin.minimum())
        self.plus.setEnabled(self.isEnabled() and value < self.spin.maximum())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            self._sync()

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, value: int) -> None:  # noqa: N802 - Qt naming, like QSpinBox
        self.spin.setValue(value)


#: Keys that move keyboard focus or selection: after one of them the person is navigating
#: with the keyboard, so the next focus change must be visible.
_NAVIGATION_KEYS = {Qt.Key_Tab, Qt.Key_Backtab, Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right,
                    Qt.Key_Home, Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Space}
_KEYBOARD_REASONS = {Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason}
#: Whether the most recent pointer-or-key input was keyboard navigation.
_keyboard_modality = {"active": False}


def wants_focus_ring(widget: QWidget) -> bool:
    """Controls whose focus is shown with a ring only during keyboard navigation.

    Text-entry controls are left out on purpose: their editing focus is always shown
    (``QLineEdit:focus``), because a person typing must see where the text goes."""
    from PySide6.QtWidgets import QAbstractButton, QFrame
    if isinstance(widget, QAbstractButton):
        return True
    if isinstance(widget, QComboBox):
        return not widget.isEditable()
    return isinstance(widget, QFrame) and widget.objectName() in ("actionCard", "recentCard", "toolRow")


def focus_reason_is_visible(reason) -> bool:
    """The focus-visible rule: a mnemonic always shows the ring; every other reason shows
    it only while the person is navigating with keys.  Mouse clicks, window activation
    and a dialog's automatic first focus never do.

    Tab/Shift+Tab are *not* trusted on their own: when a focused button is disabled
    (Detect Again while tools are being detected), Qt moves focus on with
    ``TabFocusReason`` although no key was pressed.  The Tab key itself sets the keyboard
    modality before focus moves, so real Tab navigation still shows the ring."""
    if reason == Qt.ShortcutFocusReason:
        return True
    if reason in (Qt.MouseFocusReason, Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
        return False
    return _keyboard_modality["active"]


class DialogPolisher(QObject):
    """Gives every dialog the same form rhythm the first time it is shown.

    Installed on widgets by the proxy style: form layouts get the
    design system's spacing, left-aligned labels and fields that grow, tab pages
    get even margins, and the dialog's default button is the primary one.  Dialogs
    keep their own structure; only spacing and alignment are normalised.
    """

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Polish:
            self.prepare(obj)
        elif kind == QEvent.KeyPress:
            if event.key() in _NAVIGATION_KEYS:
                _keyboard_modality["active"] = True
        elif kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            _keyboard_modality["active"] = False
        elif kind == QEvent.FocusIn and isinstance(obj, QWidget) and wants_focus_ring(obj):
            set_state(obj, "focusVisible", focus_reason_is_visible(event.reason()))
        elif kind == QEvent.FocusOut and isinstance(obj, QWidget) and obj.property("focusVisible"):
            set_state(obj, "focusVisible", False)
        return False

    def prepare(self, obj) -> None:
        if not obj.property("_forgem_polished"):
            if isinstance(obj, QDialog):
                obj.setProperty("_forgem_polished", True)
                polish_dialog(obj)
            elif isinstance(obj, QAbstractSpinBox):
                obj.setProperty("_forgem_polished", True)
                polish_spin_box(obj)
            elif isinstance(obj, QComboBox):
                obj.setProperty("_forgem_polished", True)
                polish_combo(obj)


def polish_spin_box(spin) -> None:
    """Give a spin box's value the same left inset as other fields.

    Qt places a spin box's inner editor flush with the frame and ignores style-sheet padding
    for it, so the number would touch the border; its text margin is the dependable fix."""
    from forgem.ui.themes import control_metrics
    from PySide6.QtWidgets import QLineEdit
    le = spin.findChild(QLineEdit)
    if le is not None:
        le.setTextMargins(max(4, control_metrics()["pad_h"] - 3), 0, 0, 0)


def field_row(field: QWidget, *actions: QWidget, spacing: str = "md") -> QHBoxLayout:
    """A form field with its own action buttons (Browse…, Clear, a help button…).

    The field takes the free width; each action keeps its content width and an explicit
    ``SPACE[spacing]`` gap, so a button never touches the field it belongs to, whatever
    the parent layout's spacing is.  Only a true composite control (a spin box's arrows)
    may join edge to edge, and that is not built with this helper."""
    from forgem.ui.design import SPACE
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(SPACE[spacing])
    row.addWidget(field, 1)
    for action in actions:
        row.addWidget(action)
    return row


def polish_dialog(dialog: QDialog) -> None:
    from forgem.ui.design import SPACE
    for form in dialog.findChildren(QFormLayout):
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        form.setHorizontalSpacing(SPACE["lg"] + SPACE["xs"])
        form.setVerticalSpacing(SPACE["md"])
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.DontWrapRows)
        holder = form.parentWidget()
        if holder is not None and holder is not dialog and form.contentsMargins().left() < SPACE["lg"]:
            form.setContentsMargins(SPACE["xl"], SPACE["lg"], SPACE["xl"], SPACE["lg"])
    lay = dialog.layout()
    if lay is not None and lay.contentsMargins().left() < SPACE["lg"]:
        lay.setContentsMargins(SPACE["xl"], SPACE["xl"], SPACE["xl"], SPACE["lg"])
    for box in dialog.findChildren(QDialogButtonBox):
        style_button_box(box)


def style_button_box(box: QDialogButtonBox) -> None:
    """Semantic variants by role: the accepting action is primary (and the Enter default),
    destructive actions are 'danger', everything else (Cancel, Close, Help...) stays neutral."""
    primary_roles = (QDialogButtonBox.AcceptRole, QDialogButtonBox.YesRole)
    has_primary = False
    for b in box.buttons():
        role = box.buttonRole(b)
        if role in primary_roles and not has_primary:
            set_state(b, "primary", True)
            # Qt records the dialog's Enter button only when the flag *changes* on a button
            # already inside the dialog.  Without the reset, the first other button (often a
            # "Browse…") takes Enter instead.
            b.setDefault(False)
            b.setDefault(True)
            has_primary = True
        elif role == QDialogButtonBox.DestructiveRole:
            set_state(b, "variant", "danger")
        b.setIcon(QIcon())                    # no stock icons on text buttons
        from forgem.ui.message import fit_button
        fit_button(b)


# ------------------------------------------------------------------ dropdowns
def rounded_region(width: int, height: int, radius: int):
    """A rounded-rectangle QRegion (for window masks: popups have no compositor to fade
    their corners, so the corner pixels are cut instead - like Qt does for menus)."""
    import math
    from PySide6.QtGui import QRegion
    region = QRegion(0, radius, width, max(0, height - 2 * radius))
    for y in range(radius):
        dy = radius - y - 0.5
        inset = round(radius - math.sqrt(max(0.0, radius * radius - dy * dy)))
        region = region.united(QRegion(inset, y, width - 2 * inset, 1))
        region = region.united(QRegion(inset, height - 1 - y, width - 2 * inset, 1))
    return region


class ComboPopupDelegate(QStyledItemDelegate):
    """How a dropdown list draws its items (every QComboBox, via :func:`polish_combo`).

    * a comfortable row (font height + 12 px) with the text aligned to the closed
      field's text;
    * hover and keyboard selection are one inset, rounded surface that never touches
      the popup's edge;
    * the combo's current value carries a check on the right, in the accent colour;
    * long items are elided, disabled items are muted.
    """

    INSET = 4                     # popup edge to the hover surface
    ICON = 16
    ICON_GAP = 8
    CHECK = 16
    CHECK_GAP = 6

    def __init__(self, combo) -> None:
        super().__init__(combo)
        self.combo = combo

    def item_font(self, index=None):
        """The font an item paints with. Kept here so sizing and painting cannot drift."""
        from PySide6.QtGui import QFont
        font = QFont(self.combo.font())
        if self.combo.inherits("QFontComboBox") and index is not None:
            font.setFamily(str(index.data(Qt.DisplayRole) or ""))
        if index is not None and index.row() == self.combo.currentIndex():
            font.setWeight(QFont.DemiBold)
        return font

    def horizontal_padding(self) -> int:
        return max(8, self._field_pad())

    def leading_extent(self, index) -> int:
        """Icon and gap before the text, derived from the same data painting reads."""
        deco = index.data(Qt.DecorationRole)
        return self.ICON + self.ICON_GAP if deco is not None and not isinstance(deco, QColor) else 0

    def content_width(self, index) -> int:
        """Everything one row needs, including the reserved selected-value check gutter."""
        fm = QFontMetrics(self.item_font(index))
        text = str(index.data(Qt.DisplayRole) or "")
        return (2 * self.INSET + 2 * self.horizontal_padding() + self.leading_extent(index)
                + fm.horizontalAdvance(text) + self.CHECK + self.CHECK_GAP)

    def widest_item(self) -> int:
        return max((self.content_width(self.combo.model().index(i, self.combo.modelColumn()))
                    for i in range(self.combo.count())), default=0)

    def text_box(self, option, index) -> QRect:
        """The exact rectangle used for the item's text, in view coordinates."""
        r = option.rect
        pad = self.horizontal_padding()
        x = r.x() + self.INSET + pad + self.leading_extent(index)
        right = r.right() - self.INSET - pad - self.CHECK - self.CHECK_GAP
        return QRect(x, r.y(), max(0, right - x), r.height())

    def is_elided(self, index, width: int) -> bool:
        text = str(index.data(Qt.DisplayRole) or "")
        if width <= 0:
            return bool(text)
        return QFontMetrics(self.item_font(index)).elidedText(text, Qt.ElideRight, width) != text

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        fm = QFontMetrics(self.item_font(index))
        return QSize(self.content_width(index), max(fm.height() + 12, 26))

    def paint(self, painter: QPainter, option, index) -> None:
        from forgem.ui import themes
        from forgem.ui.design import RADIUS
        from forgem.ui.icons import icon
        from PySide6.QtCore import QRectF
        p = themes.current().p
        painter.save()
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            r = option.rect
            enabled = bool(option.state & QStyle.State_Enabled) and bool(index.flags() & Qt.ItemIsEnabled)
            hot = enabled and bool(option.state & (QStyle.State_Selected | QStyle.State_MouseOver))
            surface = QRectF(r.x() + self.INSET, r.y() + 1, r.width() - 2 * self.INSET, r.height() - 2)
            if hot:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(raised_hover(p.elevated, p.accent, themes.current().dark)))
                painter.drawRoundedRect(surface, RADIUS["sm"] + 1, RADIUS["sm"] + 1)
            current = index.row() == self.combo.currentIndex()
            check_w = self.CHECK
            pad = self.horizontal_padding()
            x = r.x() + self.INSET + pad
            deco = index.data(Qt.DecorationRole)
            if deco is not None and not isinstance(deco, QColor):
                ic = deco if isinstance(deco, QIcon) else QIcon(deco)
                isz = self.ICON
                ic.paint(painter, QRect(x, r.y() + (r.height() - isz) // 2, isz, isz),
                         Qt.AlignCenter, QIcon.Normal if enabled else QIcon.Disabled)
                x += isz + self.ICON_GAP
            right = r.right() - self.INSET - pad - (check_w + self.CHECK_GAP)
            font = self.item_font(index)
            painter.setFont(font)
            fm = QFontMetrics(font)
            text = fm.elidedText(str(index.data(Qt.DisplayRole) or ""), Qt.ElideRight, max(0, right - x))
            painter.setPen(QColor(p.text if enabled else p.text_muted))
            painter.drawText(QRect(x, r.y(), max(0, right - x), r.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
            if current:
                cx = r.right() - self.INSET - pad - check_w + 2
                icon("check", p.accent if enabled else p.text_muted).paint(
                    painter, QRect(cx, r.y() + (r.height() - check_w) // 2, check_w, check_w))
        finally:
            painter.restore()

    def _field_pad(self) -> int:
        from forgem.ui.themes import control_metrics
        return control_metrics()["pad_h"]

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802
        """Show the full value only when its row is genuinely elided."""
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QToolTip
        if not isinstance(event, QHelpEvent):
            return super().helpEvent(event, view, option, index)
        text = str(index.data(Qt.DisplayRole) or "")
        box = self.text_box(option, index)
        if self.is_elided(index, box.width()):
            QToolTip.showText(event.globalPos(), text, view)
            return True
        fallback = index.data(Qt.ToolTipRole)
        if fallback:
            QToolTip.showText(event.globalPos(), str(fallback), view)
            return True
        QToolTip.hideText()
        return True


class PopupFrame(QObject):
    """Shapes a combo box's popup window: rounded corners (a mask), a small gap from the field."""

    GAP = 4

    def __init__(self, combo, container) -> None:
        super().__init__(combo)
        self.combo = combo
        self.container = container
        container.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.Resize:
            # Qt clears the mask in its own resizeEvent (list mode); set ours after it
            from PySide6.QtCore import QTimer
            # the container is the context: Qt drops the call if the popup is destroyed first
            QTimer.singleShot(0, self.container, self._shape)
        elif et == QEvent.Show:
            self._frame()
            self._fit_rows()
            self._fit_width()
            self._place()
            self._shape()
        return False

    def _frame(self) -> None:
        from PySide6.QtWidgets import QFrame
        c = self.container
        if c.frameStyle() != (QFrame.StyledPanel | QFrame.Plain):
            # in list mode Qt gives the popup no frame, so the style sheet's border would be
            # ignored; a styled panel takes it (frame width = the border)
            c.setFrameStyle(QFrame.StyledPanel | QFrame.Plain)

    def _fit_rows(self) -> None:
        """All rows visible when they fit (count <= maxVisibleItems): no needless scroll bar."""
        combo, c = self.combo, self.container
        view = combo.view()
        rows = min(combo.count(), combo.maxVisibleItems())
        if rows <= 0:
            return
        content = sum(view.sizeHintForRow(i) for i in range(rows))
        m = c.contentsMargins()
        need = content + 2 * c.frameWidth() + m.top() + m.bottom()
        if combo.count() <= combo.maxVisibleItems() and c.height() < need:
            screen = (c.screen() or combo.screen()).availableGeometry()
            g = c.geometry()
            g.setHeight(min(need, screen.height()))
            if g.bottom() > screen.bottom():
                g.moveBottom(screen.bottom())
            c.setGeometry(g)

    def _fit_width(self) -> None:
        """Let the popup grow for its contents; never force it to the closed field width."""
        combo, c = self.combo, self.container
        view = combo.view()
        delegate = combo.itemDelegate()
        widest = delegate.widest_item() if hasattr(delegate, "widest_item") else 0
        scroll = 0
        if hasattr(view, "verticalScrollBar") and (
                combo.count() > combo.maxVisibleItems() or c.height() < self._content_height()):
            scroll = max(10, view.verticalScrollBar().sizeHint().width())
        m = c.contentsMargins()
        need = widest + 2 * c.frameWidth() + m.left() + m.right() + scroll
        screen = self._anchor_screen().availableGeometry()
        width = max(combo.width(), min(max(need, 1), screen.width()))
        g = c.geometry()
        if g.width() != width:
            g.setWidth(width)
            c.setGeometry(g)

    def _content_height(self) -> int:
        combo, c = self.combo, self.container
        rows = min(combo.count(), combo.maxVisibleItems())
        if rows <= 0:
            return 0
        view = combo.view()
        m = c.contentsMargins()
        return (sum(view.sizeHintForRow(i) for i in range(rows))
                + 2 * c.frameWidth() + m.top() + m.bottom())

    def _anchor_screen(self):
        from PySide6.QtWidgets import QApplication
        combo = self.combo
        anchor = combo.mapToGlobal(combo.rect().center())
        return QApplication.screenAt(anchor) or combo.screen() or QApplication.primaryScreen()

    def _place(self) -> None:
        from PySide6.QtCore import QPoint
        c, combo = self.container, self.combo
        top = combo.mapToGlobal(QPoint(0, 0)).y()
        g = c.geometry()
        screen = self._anchor_screen().availableGeometry()
        g.setWidth(min(g.width(), screen.width()))
        if g.top() >= top + combo.height() - 2:           # opened below the field
            g.moveTop(top + combo.height() + self.GAP)
            if g.bottom() > screen.bottom() and top - self.GAP - g.height() >= screen.top():
                g.moveBottom(top - self.GAP)
        elif g.bottom() <= top + 2:                       # opened above it
            g.moveBottom(top - self.GAP)
        g.moveLeft(max(screen.left(), min(g.left(), screen.right() - g.width() + 1)))
        g.moveTop(max(screen.top(), min(g.top(), screen.bottom() - g.height() + 1)))
        c.setGeometry(g)

    def _shape(self) -> None:
        from forgem.ui.design import RADIUS
        c = self.container
        if c.isVisible():
            c.setMask(rounded_region(c.width(), c.height(), RADIUS["lg"]))


def polish_combo(combo) -> None:
    """Give a combo box ForgeM's dropdown: item delegate, popup frame, no scroll arrows."""
    if combo.property("_forgem_combo"):
        return
    combo.setProperty("_forgem_combo", True)
    view = combo.view()
    combo.setItemDelegate(ComboPopupDelegate(combo))
    view.setObjectName("comboPopupList")
    view.setMouseTracking(True)
    view.setTextElideMode(Qt.ElideRight)
    view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    container = view.parentWidget()
    if container is not None:
        container.setObjectName("comboPopup")
        container.setContentsMargins(0, ComboPopupDelegate.INSET, 0, ComboPopupDelegate.INSET)  # in showPopup's height
        frame = PopupFrame(combo, container)
        frame._frame()
        combo.setProperty("_forgem_popup_frame", frame)
        container.setStyleSheet(popup_style_sheet())
        _register_combo_popup(container)


_COMBO_POPUPS: list = []


def _register_combo_popup(container) -> None:
    """Remember a popup container until Qt destroys it (see :func:`restyle_combo_popups`)."""
    _COMBO_POPUPS.append(container)

    def forget(*_args, popup=container) -> None:
        if popup in _COMBO_POPUPS:
            _COMBO_POPUPS.remove(popup)

    container.destroyed.connect(forget)


def popup_style_sheet() -> str:
    """The popup window's own surface.  Qt's application style sheet never reaches a combo
    box's private popup container, so it carries this small sheet (refreshed on theme change
    by :func:`restyle_combo_popups`)."""
    from forgem.ui import themes
    from forgem.ui.design import RADIUS
    p = themes.current().p
    return (f"QFrame#comboPopup {{ background: {p.elevated}; border: 1px solid {p.border}; "
            f"border-radius: {RADIUS['lg']}px; }}")


def restyle_combo_popups() -> None:
    """Restyle the registered popup containers.

    Do not scan ``QApplication.allWidgets()`` here: it can include widgets that are being
    destroyed, and wrapping one of those from Python crashed PySide6 (seen on Python 3.10)."""
    from shiboken6 import isValid
    sheet = popup_style_sheet()
    for popup in list(_COMBO_POPUPS):
        if isValid(popup):
            popup.setStyleSheet(sheet)
        else:
            _COMBO_POPUPS.remove(popup)


_polisher: DialogPolisher | None = None


def install_dialog_polisher(app) -> None:
    """Create the shared polisher.  It is attached per widget by ``ForgeStyle.polish``.

    Do not walk ``app.allWidgets()`` here: wrapping a widget that is being destroyed
    corrupted the heap on Windows/Python 3.10 (CI, 0xc0000374).  ``apply_theme`` creates
    the polisher before it sets the style sheet, and setting a style sheet re-polishes
    every live widget, so widgets that already exist are covered too."""
    global _polisher
    if _polisher is None or _polisher.parent() is not app:
        _polisher = DialogPolisher(app)
