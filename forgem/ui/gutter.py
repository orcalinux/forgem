"""Shared editor lanes and breakpoint painting in logical, font-aware coordinates."""

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from forgem.ui import themes
from forgem.ui.design import SPACE, SIZE


@dataclass(frozen=True)
class GutterGeometry:
    breakpoint: QRectF
    execution: QRectF
    numbers: QRectF
    diagnostics: QRectF
    folding: QRectF
    width: int


def geometry(metrics, digits: int) -> GutterGeometry:
    lane = max(SIZE["panel_icon"], metrics.height())
    inset = SPACE["xs"]
    number_width = metrics.horizontalAdvance("9") * max(3, digits)
    first = QRectF(inset, 0, lane, 0)
    execution = QRectF(first.right(), 0, lane, 0)
    numbers = QRectF(execution.right() + inset, 0, number_width, 0)
    diagnostics = QRectF(numbers.right() + inset, 0, lane, 0)
    # The fold lane sits next to the text, like the chevrons of most IDEs.
    folding = QRectF(diagnostics.right(), 0, lane, 0)
    return GutterGeometry(first, execution, numbers, diagnostics, folding, int(folding.right() + inset))


def paint_fold_marker(painter: QPainter, rect: QRectF, folded: bool, color: QColor) -> None:
    """A chevron: pointing right when the region is folded, down when it is open."""
    side = min(rect.width(), rect.height()) * 0.32
    center = rect.center()
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(color, 1.5)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    if folded:
        points = [QPointF(center.x() - side / 2, center.y() - side), QPointF(center.x() + side / 2, center.y()),
                  QPointF(center.x() - side / 2, center.y() + side)]
    else:
        points = [QPointF(center.x() - side, center.y() - side / 2), QPointF(center.x(), center.y() + side / 2),
                  QPointF(center.x() + side, center.y() - side / 2)]
    painter.drawPolyline(points)
    painter.restore()


def paint_breakpoint(painter: QPainter, rect: QRectF, spec=None, status: str = "saved",
                     ghost: bool = False) -> None:
    palette = themes.current().p
    enabled = spec is None or spec.enabled
    color = QColor(palette.warning if status in ("pending", "queued", "source changed") else palette.error)
    if ghost:
        color.setAlphaF(0.35)
    side = min(rect.width(), rect.height()) * 0.68
    marker = QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(color, 1.6))
    hollow = not enabled or status in ("pending", "queued", "error", "source changed")
    painter.setBrush(Qt.NoBrush if hollow else color)
    if spec is not None and spec.hardware:
        painter.drawRoundedRect(marker, SPACE["xxs"], SPACE["xxs"])
    else:
        painter.drawEllipse(marker)
    painter.setPen(QPen(color if hollow else QColor(palette.editor), 1.4))
    center = marker.center()
    radius = side * 0.22
    if status in ("error", "source changed"):
        painter.drawLine(marker.topLeft(), marker.bottomRight())
    elif spec is not None and spec.condition:
        for offset in (-radius / 2, radius / 2):
            painter.drawLine(QPointF(center.x() - radius, center.y() + offset),
                             QPointF(center.x() + radius, center.y() + offset))
    elif spec is not None and spec.temporary:
        painter.setBrush(QColor(palette.editor) if not hollow else color)
        painter.drawEllipse(center, radius / 2, radius / 2)
    painter.restore()


def breakpoint_icon(spec, status: str = "saved") -> QIcon:
    side = SIZE["panel_icon"]
    pixmap = QPixmap(side * 2, side * 2)
    pixmap.fill(Qt.transparent)
    pixmap.setDevicePixelRatio(2)
    painter = QPainter(pixmap)
    paint_breakpoint(painter, QRectF(0, 0, side, side), spec, status)
    painter.end()
    return QIcon(pixmap)
