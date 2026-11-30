"""Export the production SVG to desktop formats. Run with the GUI Python environment."""

from __future__ import annotations

import os
from pathlib import Path
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)


def boards() -> None:
    folder = ROOT / "docs/brand"
    sheet = QImage(900, 250, QImage.Format_ARGB32_Premultiplied)
    sheet.fill(QColor("#15161B"))
    painter = QPainter(sheet)
    painter.setPen(QColor("#E4E6EE"))
    painter.setFont(QFont("sans-serif", 12))
    for column, (name, label) in enumerate((
            ("concept-d-wireline.svg", "D · Wireline M · selected"),
            ("concept-b-crosspoint.svg", "B · Crosspoint"),
            ("concept-c-forged-joint.svg", "C · Forged Joint"))):
        renderer = QSvgRenderer(str(folder / name))
        renderer.render(painter, QRectF(column * 300 + 86, 28, 128, 128))
        painter.drawText(QRectF(column * 300, 182, 300, 32), Qt.AlignCenter, label)
    painter.end()
    sheet.save(str(folder / "concepts.png"))
    sizes = SIZES[:7]
    width = sum(sizes) + (len(sizes) + 1) * 20
    sheet = QImage(width, 296 * 6, QImage.Format_ARGB32_Premultiplied)
    painter = QPainter(sheet)
    source = ROOT / "forgem/ui/assets/brand"
    rows = (("forgem-icon.svg", "#191A20"), ("forgem-icon.svg", "#F6F7F9"),
            ("forgem-mark-dark.svg", "#191A20"), ("forgem-mark.svg", "#F6F7F9"),
            ("forgem-mono.svg", "#191A20"), ("forgem-mono.svg", "#F6F7F9"))
    for row, (name, background) in enumerate(rows):
        painter.fillRect(0, row * 296, width, 296, QColor(background))
        data = (source / name).read_bytes()
        if name == "forgem-mono.svg":
            data = data.replace(b"currentColor", b"#FFFFFF" if row == 4 else b"#15161B")
        renderer = QSvgRenderer(data)
        left = 20
        for side in sizes:
            renderer.render(painter, QRectF(left, row * 296 + 20 + (256 - side) / 2, side, side))
            left += side + 20
    painter.end()
    sheet.save(str(folder / "icon-sizes.png"))


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    renderer = QSvgRenderer(str(ROOT / "forgem/ui/assets/brand/forgem-icon.svg"))
    assert renderer.isValid()
    output = ROOT / "packaging/icons"
    output.mkdir(parents=True, exist_ok=True)
    payloads = {}
    for side in SIZES:
        image = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, side, side))
        painter.end()
        path = output / f"forgem-{side}.png"
        assert image.save(str(path))
        payloads[side] = path.read_bytes()
    ico_sizes = [side for side in SIZES if side <= 256]
    entries = []
    offset = 6 + 16 * len(ico_sizes)
    for side in ico_sizes:
        data = payloads[side]
        dimension = side if side < 256 else 0
        entries.append(struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    (output / "forgem.ico").write_bytes(
        struct.pack("<HHH", 0, 1, len(entries)) + b"".join(entries)
        + b"".join(payloads[side] for side in ico_sizes))
    chunks = []
    for side, tag in ((16, b"icp4"), (32, b"icp5"), (64, b"icp6"), (128, b"ic07"),
                      (256, b"ic08"), (512, b"ic09"), (1024, b"ic10")):
        data = payloads[side]
        chunks.append(tag + struct.pack(">I", len(data) + 8) + data)
    body = b"".join(chunks)
    (output / "forgem.icns").write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)
    (ROOT / "docs/assets/logo.png").write_bytes(payloads[256])
    boards()
    print(f"Exported {len(SIZES)} PNG sizes, ICO and ICNS to {output}")


if __name__ == "__main__":
    main()
