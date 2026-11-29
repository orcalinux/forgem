"""Small shared components of the ForgeM design system.

* :class:`EmptyState` - the message a panel shows when it has nothing to show
  yet ("Halt the program to see the call stack"), with an optional action.  It
  sits over the panel's list (an overlay on the viewport), so the column
  headers stay and nothing in the panel's layout moves when it appears.
* :func:`flat_tree` - a tree/table set up the ForgeM way: flat rows, whole-row
  selection, no alternating stripes, uniform row height.
* :func:`set_state` - set a dynamic style property (``state``, ``error``...) and
  re-polish so the style sheet's ``[state="..."]`` rules apply at once.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QDialog, QDialogButtonBox, QFormLayout, QHeaderView, QLabel,
                               QPushButton, QStyle, QStyledItemDelegate, QTreeWidget, QVBoxLayout,
                               QWidget)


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


def set_state(widget: QWidget, name: str, value) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)
    widget.update()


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
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(6)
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


class DialogPolisher(QObject):
    """Gives every dialog the same form rhythm the first time it is shown.

    Installed once on the application (``forgem.ui.app``): form layouts get the
    design system's spacing, left-aligned labels and fields that grow, tab pages
    get even margins, and the dialog's default button is the primary one.  Dialogs
    keep their own structure; only spacing and alignment are normalised.
    """

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Show and not obj.property("_forgem_polished"):
            if isinstance(obj, QDialog):
                obj.setProperty("_forgem_polished", True)
                polish_dialog(obj)
            elif isinstance(obj, QAbstractSpinBox):
                obj.setProperty("_forgem_polished", True)
                polish_spin_box(obj)
        return False


def polish_spin_box(spin) -> None:
    """Give a spin box's value the same left inset as other fields.

    Qt places a spin box's inner editor flush with the frame and ignores style-sheet padding
    for it, so the number would touch the border; its text margin is the dependable fix."""
    from forgem.ui.themes import control_metrics
    from PySide6.QtWidgets import QLineEdit
    le = spin.findChild(QLineEdit)
    if le is not None:
        le.setTextMargins(max(4, control_metrics()["pad_h"] - 3), 0, 0, 0)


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
            b.setDefault(True)
            has_primary = True
        elif role == QDialogButtonBox.DestructiveRole:
            set_state(b, "variant", "danger")
        b.setIcon(QIcon())                    # no stock icons on text buttons


_polisher: DialogPolisher | None = None


def install_dialog_polisher(app) -> None:
    """Install :class:`DialogPolisher` on the application once."""
    global _polisher
    if _polisher is None or _polisher.parent() is not app:
        _polisher = DialogPolisher(app)
        app.installEventFilter(_polisher)
