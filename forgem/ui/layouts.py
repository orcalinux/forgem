"""Content-aware layout of instrument control groups."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLayout, QSizePolicy, QWidget

from forgem.ui.design import SPACE


def control_group(*widgets, stretch=None, spacing: str = "sm") -> QWidget:
    """One unbreakable group of related controls for a :class:`ControlFlowLayout`.

    The flow layout wraps between groups, never inside one, so a field stays
    beside its action (Address beside its field, Read beside its length).  Pass
    ``stretch`` (a widget of the group) to let that widget take a wrapped row's
    spare width; the group is then the row's flexible item."""
    group = QWidget()
    row = QHBoxLayout(group)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(SPACE[spacing])
    for widget in widgets:
        row.addWidget(widget, 1 if widget is stretch else 0)
    if stretch is not None:
        group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return group


class ControlFlowLayout(QLayout):
    """Wrap whole control groups and give flexible fields the remaining row width."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        self.setSpacing(SPACE["md"])

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < self.count() else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < self.count() else None

    def expandingDirections(self):
        return Qt.Horizontal

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), False)

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        left, top, right, bottom = self.getContentsMargins()
        return size + QSize(left + right, top + bottom)

    def sizeHint(self):
        left, top, right, bottom = self.getContentsMargins()
        widths = [item.sizeHint().width() for item in self._items]
        height = max((item.sizeHint().height() for item in self._items), default=0)
        return QSize(sum(widths) + self.spacing() * max(0, self.count() - 1) + left + right,
                     height + top + bottom)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def _arrange(self, rect, apply):
        left, top, right, bottom = self.getContentsMargins()
        width = max(0, rect.width() - left - right)
        rows, row, used = [], [], 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint().expandedTo(item.minimumSize())
            preferred = min(width, hint.width())
            extra = self.spacing() if row else 0
            if row and used + extra + preferred > width:
                rows.append(row)
                row, used, extra = [], 0, 0
            row.append((item, preferred, hint.height()))
            used += extra + preferred
        if row:
            rows.append(row)
        vertical = rect.y() + top
        for row in rows:
            row_height = max(height for _item, _width, height in row)
            flexible = [index for index, (item, _width, _height) in enumerate(row)
                        if item.widget() and item.widget().sizePolicy().horizontalPolicy() == QSizePolicy.Expanding]
            remaining = max(0, width - sum(entry[1] for entry in row) - self.spacing() * (len(row) - 1))
            horizontal = rect.x() + left
            for index, (item, preferred, height) in enumerate(row):
                extra = remaining if flexible and index == flexible[0] else 0
                if apply:
                    item.setGeometry(QRect(horizontal, vertical + (row_height - height) // 2,
                                           preferred + extra, height))
                horizontal += preferred + extra + self.spacing()
            vertical += row_height + self.spacing()
        return vertical - rect.y() - (self.spacing() if rows else 0) + bottom
