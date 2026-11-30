"""Read-only bit diagram of the selected SVD register and its cached value."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from forgem.ui import themes
from forgem.ui.design import SPACE, TYPE


class RegisterBits(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.register = None
        self.value = None
        self.setAccessibleName("Selected register bit fields")
        self.hide()

    def set_register(self, register, value=None) -> None:
        self.register, self.value = register, value
        rows = (min(register.size, 64) + 15) // 16
        self.setMinimumHeight(rows * (self.fontMetrics().height() * 3 + SPACE["lg"]) + SPACE["md"])
        self.setToolTip(f"{register.name} · reset 0x{register.reset_value:X} · {register.access}\n"
                        + "\n".join(f"{field.name} {field.bit_range}: {field.description}"
                                    for field in register.fields))
        self.setAccessibleDescription(self.toolTip() + ("\nValue unavailable" if value is None else f"\nValue 0x{value:X}"))
        self.show()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.register is None:
            return
        painter = QPainter(self)
        palette = themes.current().p
        painter.fillRect(self.rect(), QColor(palette.panel))
        font = QFont(self.font())
        font.setPointSizeF(TYPE["caption"])
        painter.setFont(font)
        height = self.fontMetrics().height()
        pitch = height * 3 + SPACE["lg"]
        width = max(1, self.width() - 2 * SPACE["md"]) / 16
        for row in range((min(self.register.size, 64) + 15) // 16):
            for column in range(16):
                bit = min(self.register.size, 64) - 1 - row * 16 - column
                if bit < 0:
                    break
                field = next((field for field in self.register.fields
                              if field.bit_offset <= bit < field.bit_offset + field.bit_width), None)
                left, top = SPACE["md"] + column * width, SPACE["xs"] + row * pitch
                painter.setPen(QColor(palette.text_muted))
                painter.drawText(QRectF(left, top, width, height), Qt.AlignCenter, str(bit))
                box = QRectF(left, top + height, width, height + SPACE["xs"])
                if field:
                    painter.fillRect(box, QColor(palette.selected))
                painter.setPen(QColor(palette.divider))
                painter.drawLine(box.topLeft(), box.bottomLeft())
                painter.setPen(QColor(palette.text if field else palette.text_muted))
                painter.drawText(box, Qt.AlignCenter, "?" if self.value is None else str((self.value >> bit) & 1))
            upper = min(self.register.size, 64) - 1 - row * 16
            lower = max(0, upper - 15)
            for field in self.register.fields:
                first = max(lower, field.bit_offset)
                last = min(upper, field.bit_offset + field.bit_width - 1)
                if first > last:
                    continue
                left = SPACE["md"] + (upper - last) * width
                span = (last - first + 1) * width
                label = painter.fontMetrics().elidedText(field.name, Qt.ElideRight, max(0, int(span) - 4))
                painter.setPen(QColor(palette.text_secondary))
                painter.drawText(QRectF(left, SPACE["xs"] + row * pitch + height * 2 + SPACE["xs"],
                                         span, height), Qt.AlignCenter, label)
        painter.end()
