"""Bundled Lucide action icons and original ForgeM brand assets.

One family: Lucide outline icons on a 24-unit grid, in the theme's text colour.
Important engineering actions also carry a *semantic hue* from the palette's
``act_*`` tokens, so they are recognisable by shape and colour: Build and
Rebuild cobalt, Flash and the Logic Analyzer signal cyan, Start Debug and Run
green, Halt amber, Stop red, the simulator and RTOS violet.  Everything else
(files, stepping, Clean, Reset) stays neutral.  Disabled icons drop their hue
and turn grey, so "not available now" never looks like "ready".

The ForgeM logo (``app``) is the "Wireline M" mark from
``assets/brand/forgem-icon.svg``; ``logo_mark`` is the same mark without its
tile, in the theme's brand colours.

Lucide SVGs retain their ISC notices. Add production action icons through
``LUCIDE``; hand-drawn painters remain for specialized file tags and markers.
Icons render at the requested size/DPI and follow semantic theme colors.
"""

from __future__ import annotations

import math
import os

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QIconEngine, QLinearGradient, QPainter, QPainterPath, QPen, \
    QPixmap, QPolygonF

_PAINTERS = {}
_CACHE: dict[tuple[str, str], QIcon] = {}
STROKE = 1.6

def _palette(p) -> dict[str, str]:
    from forgem.ui.design import mix
    return dict(fg=p.text, fg_soft=mix(p.text, p.text_secondary, 0.35), muted=p.text_secondary, accent=p.accent,
                   success=p.success, error=p.error,
                   warning=p.warning, info=p.info, violet=p.keyword, teal=p.register, orange=p.series[6],
                   brand=p.brand, brand_signal=p.brand_signal, bg=p.panel, green=p.success, red=p.error,
                   blue=p.info, yellow=p.warning, act_build=p.act_build, act_flash=p.act_flash,
                   act_debug=p.act_debug, act_run=p.act_run, act_pause=p.act_pause, act_stop=p.act_stop,
                   act_sim=p.act_sim)


from forgem.ui.design import DARK_PALETTE, LIGHT_PALETTE

PALETTE = _palette(DARK_PALETTE)
C = PALETTE


def set_palette(theme) -> None:
    """Take icon colours from a :class:`forgem.ui.themes.Theme` and drop cached icons."""
    PALETTE.update(_palette(theme.p))
    clear_cache()


def _register(name):
    def deco(fn):
        _PAINTERS[name] = fn
        return fn
    return deco


def _pen(color, width=STROKE):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _poly(*pts):
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _stroke(p: QPainter, color=None, width=STROKE):
    p.setPen(_pen(color or C["fg"], width))
    p.setBrush(Qt.NoBrush)


def _fill(p: QPainter, color):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))


def _arc_arrow(p: QPainter, rect: QRectF, start_deg: float, span_deg: float, color: str):
    """Arc with a small arrow head at its end (angles in degrees, Qt convention)."""
    _stroke(p, color)
    p.drawArc(rect, int(start_deg * 16), int(span_deg * 16))
    end = math.radians(start_deg + span_deg)
    cx, cy = rect.center().x(), rect.center().y()
    rx, ry = rect.width() / 2, rect.height() / 2
    ex, ey = cx + rx * math.cos(end), cy - ry * math.sin(end)
    sign = 1 if span_deg > 0 else -1
    tx, ty = -math.sin(end) * sign, -math.cos(end) * sign
    nx, ny = -ty, tx
    s = 3.2
    p.drawPolyline(_poly((ex - tx * s + nx * s, ey - ty * s + ny * s), (ex, ey),
                         (ex - tx * s - nx * s, ey - ty * s - ny * s)))


# ======================================================================== brand
BRAND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "brand")
_BRAND_SVG: dict[str, bytes] = {}


def brand_svg(name: str = "forgem-icon") -> bytes:
    """A brand asset's SVG source (``forgem-icon``, ``forgem-mark``, ``forgem-mark-dark``, ``forgem-mono``)."""
    if name not in _BRAND_SVG:
        with open(os.path.join(BRAND, name + ".svg"), "rb") as fh:
            _BRAND_SVG[name] = fh.read()
    return _BRAND_SVG[name]


@_register("app")
def _p_app(p):
    _draw_svg(p, brand_svg("forgem-icon"))


@_register("logo_mark")
def _p_logo_mark(p):
    data = brand_svg("forgem-mark").decode("utf-8")
    data = data.replace(LIGHT_PALETTE.brand, C["brand"])
    _draw_svg(p, data.encode("utf-8"))


# ================================================================ file actions
@_register("new")
def _p_new(p):
    _stroke(p)
    p.drawPolyline(_poly((13.5, 3.5), (6.5, 3.5), (5.5, 4.5), (5.5, 19.5), (6.5, 20.5), (11, 20.5)))
    p.drawPolyline(_poly((13.5, 3.5), (18.5, 8.5), (18.5, 12)))
    p.drawPolyline(_poly((13.5, 3.5), (13.5, 8.5), (18.5, 8.5)))
    _stroke(p, C["accent"])
    p.drawLine(QPointF(17, 15), QPointF(17, 21))
    p.drawLine(QPointF(14, 18), QPointF(20, 18))


@_register("open")
def _p_open(p):
    _stroke(p)
    path = QPainterPath(QPointF(3.5, 18.5))
    for x, y in ((3.5, 5.5), (9, 5.5), (11, 7.5), (18.5, 7.5), (18.5, 10)):
        path.lineTo(x, y)
    p.drawPath(path)
    p.drawPolygon(_poly((3.5, 18.5), (6.5, 10.5), (21, 10.5), (18, 18.5)))


@_register("folder")
def _p_folder(p):
    _stroke(p, C["muted"])
    p.drawPolygon(_poly((3.5, 18.5), (3.5, 5.5), (9, 5.5), (11, 7.5), (20.5, 7.5), (20.5, 18.5)))


@_register("project")
def _p_project(p):
    _stroke(p)
    p.drawRoundedRect(QRectF(4, 4, 16, 16), 2.5, 2.5)
    p.drawLine(QPointF(4, 9), QPointF(20, 9))
    _fill(p, C["brand"])
    p.drawEllipse(QPointF(7, 6.5), 1.0, 1.0)


@_register("save")
def _p_save(p):
    _stroke(p)
    p.drawPolygon(_poly((4.5, 4.5), (16, 4.5), (19.5, 8), (19.5, 19.5), (4.5, 19.5)))
    p.drawPolyline(_poly((8, 4.5), (8, 9), (15, 9), (15, 4.5)))
    p.drawRoundedRect(QRectF(8, 13, 8, 6.5), 1, 1)


@_register("import")
def _p_import(p):
    _stroke(p)
    p.drawPolyline(_poly((4.5, 14), (4.5, 19.5), (19.5, 19.5), (19.5, 14)))
    _stroke(p, C["accent"])
    p.drawLine(QPointF(12, 4), QPointF(12, 15))
    p.drawPolyline(_poly((8, 11), (12, 15), (16, 11)))


@_register("find")
def _p_find(p):
    _stroke(p)
    p.drawEllipse(QPointF(10.5, 10.5), 6, 6)
    p.drawLine(QPointF(15, 15), QPointF(20, 20))


def _magnifier(p, plus: bool) -> None:
    _stroke(p)
    p.drawEllipse(QPointF(10.5, 10.5), 5.5, 5.5)
    p.drawLine(QPointF(14.5, 14.5), QPointF(20, 20))
    p.drawLine(QPointF(7.8, 10.5), QPointF(13.2, 10.5))
    if plus:
        p.drawLine(QPointF(10.5, 7.8), QPointF(10.5, 13.2))


@_register("zoom_in")
def _p_zoom_in(p):
    _magnifier(p, True)


@_register("zoom_out")
def _p_zoom_out(p):
    _magnifier(p, False)


@_register("zoom_reset")
def _p_zoom_reset(p):
    _stroke(p)
    p.drawEllipse(QPointF(10.5, 10.5), 5.5, 5.5)
    p.drawLine(QPointF(14.5, 14.5), QPointF(20, 20))
    _tiny_text(p, "1", C["fg"], 8.2, 7.8, 4.8, 5.2)


@_register("settings")
def _p_settings(p):
    _stroke(p)
    path = QPainterPath()
    for i in range(16):
        a = math.radians(i * 22.5)
        r = 8.5 if i % 2 == 0 else 6.8
        pt = QPointF(12 + r * math.cos(a), 12 + r * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    p.drawPath(path)
    p.drawEllipse(QPointF(12, 12), 2.8, 2.8)


@_register("pack")
def _p_pack(p):
    _stroke(p)
    p.drawPolygon(_poly((12, 3.5), (20, 7.5), (20, 16.5), (12, 20.5), (4, 16.5), (4, 7.5)))
    p.drawPolyline(_poly((4, 7.5), (12, 11.5), (20, 7.5)))
    p.drawLine(QPointF(12, 11.5), QPointF(12, 20.5))


@_register("chip")
def _p_chip(p):
    _stroke(p)
    p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 1.5, 1.5)
    for v in (9.5, 12, 14.5):
        for a, b in (((v, 3.5), (v, 6.5)), ((v, 17.5), (v, 20.5)), ((3.5, v), (6.5, v)), ((17.5, v), (20.5, v))):
            p.drawLine(QPointF(*a), QPointF(*b))


# ====================================================================== build
@_register("build")
def _p_build(p):
    # hammer
    _stroke(p)
    p.drawLine(QPointF(5, 19), QPointF(13.5, 10.5))
    p.drawPolygon(_poly((11, 6), (15, 2.5), (21, 8.5), (17.5, 12)))
    _stroke(p, C["accent"])
    p.drawLine(QPointF(14.5, 9), QPointF(17.5, 12))


@_register("rebuild")
def _p_rebuild(p):
    _arc_arrow(p, QRectF(4.5, 4.5, 15, 15), 100, 280, C["fg"])
    _fill(p, C["accent"])
    p.drawEllipse(QPointF(12, 12), 1.6, 1.6)


@_register("clean")
def _p_clean(p):
    _stroke(p)
    p.drawLine(QPointF(17, 3.5), QPointF(11.5, 11))
    p.drawPolygon(_poly((8, 10), (14.5, 13.5), (12, 20.5), (4.5, 16.5)))
    p.drawLine(QPointF(7.5, 17.8), QPointF(9.5, 14))


@_register("download")
def _p_download(p):
    # chip with an arrow into it: program the board
    _stroke(p)
    p.drawRoundedRect(QRectF(5, 12.5, 14, 8), 1.5, 1.5)
    for x in (8.5, 12, 15.5):
        p.drawLine(QPointF(x, 20.5), QPointF(x, 22))
    _stroke(p, C["accent"])
    p.drawLine(QPointF(12, 2.5), QPointF(12, 10))
    p.drawPolyline(_poly((8.8, 7), (12, 10.2), (15.2, 7)))


# ====================================================================== debug
@_register("debug")
def _p_debug(p):
    # a bug: body outline, legs, a green play tag
    _stroke(p)
    p.drawRoundedRect(QRectF(7, 7.5, 9, 12), 4.5, 4.5)
    p.drawLine(QPointF(7, 12.5), QPointF(16, 12.5))
    for y in (10, 14.5, 18):
        p.drawLine(QPointF(3.5, y - 1), QPointF(7, y))
        p.drawLine(QPointF(19.5, y - 1), QPointF(16, y))
    p.drawLine(QPointF(9.5, 7.8), QPointF(8, 4.5))
    p.drawLine(QPointF(13.5, 7.8), QPointF(15, 4.5))
    _fill(p, C["success"])
    p.drawPolygon(_poly((15.5, 14.5), (22, 18.25), (15.5, 22)))


@_register("simulate")
def _p_simulate(p):
    # chip outline with a play mark: run in the simulator
    _stroke(p)
    p.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
    for v in (9, 15):
        for a, b in (((v, 2.5), (v, 5)), ((v, 19), (v, 21.5)), ((2.5, v), (5, v)), ((19, v), (21.5, v))):
            p.drawLine(QPointF(*a), QPointF(*b))
    _fill(p, C["success"])
    p.drawPolygon(_poly((10, 8.5), (15.5, 12), (10, 15.5)))


def _ground_dot(p):
    _fill(p, C["accent"])
    p.drawEllipse(QPointF(12, 19.5), 2, 2)


@_register("step_over")
def _p_step_over(p):
    _arc_arrow(p, QRectF(4.5, 6, 15, 12), 170, -160, C["fg"])
    _ground_dot(p)


@_register("step_into")
def _p_step_into(p):
    _stroke(p)
    p.drawLine(QPointF(12, 3.5), QPointF(12, 13.5))
    p.drawPolyline(_poly((8.5, 10), (12, 13.5), (15.5, 10)))
    _ground_dot(p)


@_register("step_out")
def _p_step_out(p):
    _stroke(p)
    p.drawLine(QPointF(12, 14), QPointF(12, 4))
    p.drawPolyline(_poly((8.5, 7.5), (12, 4), (15.5, 7.5)))
    _ground_dot(p)


@_register("reset")
def _p_reset(p):
    _arc_arrow(p, QRectF(4.5, 4.5, 15, 15), 60, 290, C["fg"])


@_register("breakpoint")
def _p_breakpoint(p):
    _fill(p, C["error"])
    p.drawEllipse(QPointF(12, 12), 6, 6)


@_register("analyzer")
def _p_analyzer(p):
    _stroke(p, C["muted"], 1.0)
    p.drawRoundedRect(QRectF(3.5, 4.5, 17, 15), 2, 2)
    _stroke(p, C["accent"])
    p.drawPolyline(_poly((5.5, 15), (8, 15), (8, 8.5), (12, 8.5), (12, 15), (14.5, 15), (14.5, 10.5), (18.5, 10.5)))


@_register("rtos")
def _p_rtos(p):
    _stroke(p)
    for i, (x, w) in enumerate(((4, 7), (8, 9), (6, 12))):
        y = 6 + i * 5
        p.drawLine(QPointF(x, y), QPointF(x + w, y))
    _fill(p, C["success"])
    p.drawEllipse(QPointF(19, 6), 1.8, 1.8)


# ============================================================= status glyphs
@_register("ok")
def _p_ok(p):
    _stroke(p, C["success"], 2.0)
    p.drawPolyline(_poly((5.5, 12.5), (10, 17), (18.5, 7.5)))


@_register("error")
def _p_error(p):
    _fill(p, C["error"])
    p.drawEllipse(QPointF(12, 12), 8, 8)
    _stroke(p, C["bg"], 2.0)
    p.drawLine(QPointF(9, 9), QPointF(15, 15))
    p.drawLine(QPointF(15, 9), QPointF(9, 15))


@_register("warning")
def _p_warning(p):
    _fill(p, C["warning"])
    p.drawPolygon(_poly((12, 3.5), (21, 19.5), (3, 19.5)))
    _stroke(p, C["bg"], 2.0)
    p.drawLine(QPointF(12, 9), QPointF(12, 13.5))
    p.drawPoint(QPointF(12, 16.8))


@_register("info")
def _p_info(p):
    _stroke(p, C["info"])
    p.drawEllipse(QPointF(12, 12), 8, 8)
    p.drawLine(QPointF(12, 11), QPointF(12, 16))
    p.drawPoint(QPointF(12, 8))


@_register("close")
def _p_close(p):
    _stroke(p, C["muted"])
    p.drawLine(QPointF(7.5, 7.5), QPointF(16.5, 16.5))
    p.drawLine(QPointF(16.5, 7.5), QPointF(7.5, 16.5))


# ===================================================================== files
# The built-in file theme is original ForgeM artwork on one 24-unit grid.  Every
# known type is a *type tile*: one rounded square (1.5..22.5, radius 5) tinted and
# outlined in the type's hue, with a glyph or bold letterform filling its centre.
# The constant silhouette keeps rows calm; hue + glyph identify the type at 16-18
# px.  Only an unclassified file keeps the neutral page outline, so "unknown"
# reads differently from every real type.  `filetypes.py` owns classification.
TILE = QRectF(1.5, 1.5, 21, 21)
TILE_RADIUS = 5.0
#: Tile size relative to the original 18-unit design; glyph and letter sizes follow it,
#: so the mark keeps its proportion when the tile grows.
_TILE_K = TILE.width() / 18.0
#: Legacy glyphs were drawn for a page body centred at (12, 14.75); this maps them
#: onto the tile centre at a size that fills it.
GLYPH_SCALE = 1.36 * (1 + (_TILE_K - 1) * 0.45)


def _sheet(p, accent: str) -> None:
    """Neutral page outline, used only for unclassified files."""
    _stroke(p, C["muted"], 1.25)
    path = QPainterPath(QPointF(6, 3.5))
    for point in ((14.5, 3.5), (20, 9), (20, 20.5), (5.5, 20.5), (5.5, 4.5)):
        path.lineTo(QPointF(*point))
    path.closeSubpath()
    p.drawPath(path)
    p.drawPolyline(_poly((14.5, 3.5), (14.5, 9), (20, 9)))
    fold = QColor(accent)
    fold.setAlpha(46)
    p.setPen(Qt.NoPen)
    p.setBrush(fold)
    p.drawPolygon(_poly((14.5, 3.5), (14.5, 9), (20, 9)))


def _tile(p, accent: str) -> None:
    color = QColor(accent)
    tint = QColor(color)
    tint.setAlpha(52 if QColor(C["bg"]).lightness() < 128 else 34)
    edge = QColor(color)
    edge.setAlpha(170)
    p.setPen(_pen(edge.name(QColor.HexArgb), 1.2))
    p.setBrush(tint)
    p.drawRoundedRect(TILE, TILE_RADIUS, TILE_RADIUS)


def _file(p, accent: str, glyph) -> None:
    _tile(p, accent)
    p.save()
    p.translate(12, 12)
    p.scale(GLYPH_SCALE, GLYPH_SCALE)
    p.translate(-12, -14.75)
    glyph(p, accent)
    p.restore()


def _letters(p, text: str, accent: str, size: float = 14.5, dx: float = 0.0) -> None:
    """A bold letterform centred optically in the tile (vector path, so it scales cleanly)."""
    font = QFont()
    font.setFamilies(["Inter", "Noto Sans", "DejaVu Sans", "Arial"])
    font.setWeight(QFont.Weight.Bold)
    font.setPixelSize(100)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    box = path.boundingRect()
    factor = size * _TILE_K / 100.0 * (100.0 / max(box.height(), 1.0)) * 0.74
    p.save()
    p.translate(12 + dx, 12)
    p.scale(factor, factor)
    p.translate(-box.center().x(), -box.center().y())
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(accent))
    p.drawPath(path)
    p.restore()


def _letter_file(p, accent: str, text: str, size: float = 14.5, plus: bool = False) -> None:
    _tile(p, accent)
    if plus:
        _letters(p, text, accent, size - 1.0, dx=-3.0)
        _stroke(p, accent, 2.0)
        p.drawLine(QPointF(14.9, 12), QPointF(19.7, 12))
        p.drawLine(QPointF(17.3, 9.6), QPointF(17.3, 14.4))
    else:
        _letters(p, text, accent, size)


def _tiny_text(p, text: str, accent: str, x=7.0, y=10.2, w=10.0, h=8.4) -> None:
    """A fallback mark only where a compact conventional label is clearer than a shape."""
    font = QFont()
    font.setFamilies(["Inter", "Noto Sans", "DejaVu Sans", "Arial"])
    font.setBold(True)
    font.setPixelSize(6 if len(text) > 2 else 7)
    p.setFont(font)
    p.setPen(QColor(accent))
    p.drawText(QRectF(x, y, w, h), Qt.AlignCenter, text)


def _plus(p, color: str, cx: float, cy: float, arm: float = 1.8) -> None:
    _stroke(p, color, 1.5)
    p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
    p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))


@_register("file_c")
def _p_file_c(p):
    _letter_file(p, C["info"], "C")


@_register("file_cpp")
def _p_file_cpp(p):
    _letter_file(p, C["info"], "C", plus=True)


@_register("file_header")
def _p_file_header(p):
    _letter_file(p, C["violet"], "H")


_register("file_h")(_p_file_header)


@_register("file_cpp_header")
def _p_file_cpp_header(p):
    _letter_file(p, C["violet"], "H", plus=True)


@_register("file_asm")
def _p_file_asm(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        for y, x in ((11.8, 7.2), (14.5, 8.4), (17.2, 7.8)):
            p.drawLine(QPointF(x, y), QPointF(15.2, y))
            p.drawEllipse(QPointF(x, y), 0.8, 0.8)
    _file(p, C["orange"], glyph)


@_register("file_python")
def _p_file_python(p):
    _letter_file(p, C["info"], "Py", size=13.0)


@_register("file_ld")
def _p_file_ld(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.45)
        p.drawRoundedRect(QRectF(6.3, 11.2, 6.4, 4.2), 2.1, 2.1)
        p.drawRoundedRect(QRectF(11.2, 14.6, 6.4, 4.2), 2.1, 2.1)
        p.drawLine(QPointF(11.8, 14.2), QPointF(12.2, 13.8))
    _file(p, C["teal"], glyph)


@_register("file_elf")
def _p_file_elf(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        p.drawRoundedRect(QRectF(7.3, 10.8, 9.4, 7.8), 1.2, 1.2)
        for v in (9.8, 14.2):
            p.drawLine(QPointF(v, 9.5), QPointF(v, 10.8))
            p.drawLine(QPointF(v, 18.6), QPointF(v, 19.9))
        _fill(p, accent)
        p.drawEllipse(QPointF(12, 14.7), 1.15, 1.15)
    _file(p, C["teal"], glyph)


@_register("file_hex")
def _p_file_hex(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.35)
        for y in (11.7, 14.6, 17.5):
            for x in (7.4, 10.4, 13.4):
                p.drawPoint(QPointF(x, y))
            p.drawLine(QPointF(16.0, y), QPointF(17.2, y))
    _file(p, C["accent"], glyph)


@_register("file_bin")
def _p_file_bin(p):
    _letter_file(p, C["accent"], "01", size=12.0)


@_register("file_srec")
def _p_file_srec(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.55)
        p.drawPolyline(_poly((14.2, 11.2), (10.2, 11.2), (8.8, 12.5), (8.8, 14.0), (10.2, 15.0),
                             (13.2, 15.0), (14.6, 16.1), (14.6, 17.6), (13.1, 18.7), (8.8, 18.7)))
    _file(p, C["accent"], glyph)


@_register("file_object")
def _p_file_object(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        p.drawPolygon(_poly((12, 10.4), (16.8, 12.6), (16.8, 17.1), (12, 19.3), (7.2, 17.1), (7.2, 12.6)))
        p.drawPolyline(_poly((7.2, 12.6), (12, 14.8), (16.8, 12.6)))
        p.drawLine(QPointF(12, 14.8), QPointF(12, 19.3))
    _file(p, C["orange"], glyph)


@_register("file_library")
def _p_file_library(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.35)
        p.drawRoundedRect(QRectF(7.2, 11.0, 9.6, 2.6), 0.7, 0.7)
        p.drawRoundedRect(QRectF(7.2, 14.6, 9.6, 2.6), 0.7, 0.7)
        p.drawRoundedRect(QRectF(7.2, 18.2, 9.6, 1.7), 0.7, 0.7)
    _file(p, C["orange"], glyph)


@_register("file_map")
def _p_file_map(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.35)
        path = QPainterPath(QPointF(7.0, 18.0))
        path.lineTo(9.5, 18.0)
        path.lineTo(9.5, 14.0)
        path.lineTo(13.0, 14.0)
        path.lineTo(13.0, 11.2)
        path.lineTo(16.8, 11.2)
        p.drawPath(path)
        for x, y in ((7.0, 18.0), (9.5, 14.0), (13.0, 11.2), (16.8, 11.2)):
            p.drawEllipse(QPointF(x, y), 0.9, 0.9)
    _file(p, C["violet"], glyph)


@_register("file_list")
def _p_file_list(p):
    def glyph(p, accent):
        for i, y in enumerate((11.7, 14.3, 16.9, 19.2)):
            _stroke(p, accent if i < 3 else C["muted"], 1.35)
            p.drawLine(QPointF(7.3, y), QPointF(11.0, y))
            p.drawLine(QPointF(12.5, y), QPointF(16.7, y))
    _file(p, C["muted"], glyph)


@_register("file_svd")
def _p_file_svd(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.25)
        p.drawRoundedRect(QRectF(7.0, 10.8, 10.0, 8.0), 1.1, 1.1)
        p.drawLine(QPointF(9.6, 10.8), QPointF(9.6, 18.8))
        p.drawLine(QPointF(12.5, 10.8), QPointF(12.5, 18.8))
        p.drawLine(QPointF(7.0, 14.2), QPointF(17.0, 14.2))
        for v in (9.0, 12.0, 15.0):
            p.drawLine(QPointF(v, 9.3), QPointF(v, 10.8))
            p.drawLine(QPointF(v, 18.8), QPointF(v, 20.1))
    _file(p, C["teal"], glyph)


@_register("file_pack")
def _p_file_pack(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        p.drawPolygon(_poly((12, 10.2), (17.2, 12.6), (17.2, 17.0), (12, 19.4), (6.8, 17.0), (6.8, 12.6)))
        p.drawPolyline(_poly((6.8, 12.6), (12, 15.0), (17.2, 12.6)))
        p.drawLine(QPointF(12, 15.0), QPointF(12, 19.4))
    _file(p, C["teal"], glyph)


@_register("file_pdsc")
def _p_file_pdsc(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.2)
        p.drawRect(QRectF(7.0, 12.0, 7.6, 5.2))
        p.drawLine(QPointF(7.0, 14.0), QPointF(14.6, 14.0))
        p.drawLine(QPointF(9.7, 12.0), QPointF(9.7, 17.2))
        _tiny_text(p, "P", accent, 14.0, 15.2, 3.2, 4.0)
    _file(p, C["teal"], glyph)


@_register("file_keil")
def _p_file_keil(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.2)
        p.drawRoundedRect(QRectF(7.0, 10.8, 10.0, 8.0), 1.2, 1.2)
        p.drawLine(QPointF(7.0, 13.7), QPointF(17.0, 13.7))
        p.drawLine(QPointF(10.2, 10.8), QPointF(10.2, 18.8))
        _fill(p, C["success"])
        p.drawEllipse(QPointF(8.4, 12.2), 0.8, 0.8)
    _file(p, C["warning"], glyph)


@_register("file_forgem")
def _p_file_forgem(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.35)
        p.drawRoundedRect(QRectF(7.0, 10.8, 10.0, 8.0), 1.2, 1.2)
        p.drawPolyline(_poly((8.9, 16.9), (8.9, 12.8), (12.0, 15.7), (15.1, 12.8), (15.1, 16.9)))
    _file(p, C["brand"], glyph)


@_register("file_rtos")
def _p_file_rtos(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        for x, w, y in ((7.2, 6.1, 11.3), (9.2, 6.8, 14.2), (7.2, 4.8, 17.1)):
            p.drawLine(QPointF(x, y), QPointF(x + w, y))
            p.drawEllipse(QPointF(x + w + 1.4, y), 0.8, 0.8)
    _file(p, C["success"], glyph)


@_register("file_startup")
def _p_file_startup(p):
    def glyph(p, accent):
        _fill(p, accent)
        p.drawPolygon(_poly((9.4, 11.0), (16.2, 14.8), (9.4, 18.6)))
    _file(p, C["success"], glyph)


@_register("file_system")
def _p_file_system(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.25)
        p.drawEllipse(QPointF(12, 14.8), 3.0, 3.0)
        p.drawEllipse(QPointF(12, 14.8), 0.9, 0.9)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QPointF(12 + 3.3 * math.cos(a), 14.8 + 3.3 * math.sin(a)),
                       QPointF(12 + 4.5 * math.cos(a), 14.8 + 4.5 * math.sin(a)))
    _file(p, C["info"], glyph)


@_register("file_cmake")
def _p_file_cmake(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        p.drawLine(QPointF(7.5, 17.8), QPointF(12, 10.8))
        p.drawLine(QPointF(12, 10.8), QPointF(16.5, 17.8))
        p.drawLine(QPointF(9.2, 14.8), QPointF(14.8, 14.8))
        p.drawEllipse(QPointF(7.5, 17.8), 0.9, 0.9)
        p.drawEllipse(QPointF(16.5, 17.8), 0.9, 0.9)
    _file(p, C["warning"], glyph)


@_register("file_make")
def _p_file_make(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.4)
        p.drawLine(QPointF(7.4, 18.4), QPointF(12.6, 13.2))
        p.drawPolygon(_poly((11.4, 11.0), (13.3, 9.0), (16.1, 11.8), (14.1, 13.8)))
    _file(p, C["warning"], glyph)


@_register("file_openocd")
def _p_file_openocd(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        p.drawRoundedRect(QRectF(7.2, 12.5, 6.4, 5.2), 1.2, 1.2)
        p.drawLine(QPointF(13.6, 15.1), QPointF(17.0, 15.1))
        p.drawLine(QPointF(17.0, 15.1), QPointF(17.0, 11.5))
        p.drawEllipse(QPointF(17.0, 10.8), 1.0, 1.0)
        for x in (9.0, 11.7):
            p.drawLine(QPointF(x, 17.7), QPointF(x, 19.4))
    _file(p, C["act_flash"], glyph)


@_register("file_gdb")
def _p_file_gdb(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.25)
        p.drawRoundedRect(QRectF(8.8, 11.0, 6.4, 8.0), 3.0, 3.0)
        p.drawLine(QPointF(8.8, 14.8), QPointF(15.2, 14.8))
        for y in (12.5, 15.5, 18.0):
            p.drawLine(QPointF(6.8, y - 0.8), QPointF(8.8, y))
            p.drawLine(QPointF(17.2, y - 0.8), QPointF(15.2, y))
    _file(p, C["act_debug"], glyph)


@_register("file_config")
def _p_file_config(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        for y, x in ((11.8, 10.8), (15.0, 8.3), (18.1, 13.2)):
            p.drawLine(QPointF(7.2, y), QPointF(16.8, y))
            p.drawEllipse(QPointF(x, y), 1.2, 1.2)
    _file(p, C["warning"], glyph)


@_register("file_json")
def _p_file_json(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.4)
        p.drawPolyline(_poly((10.0, 10.8), (8.6, 11.8), (8.6, 14.1), (7.5, 14.8), (8.6, 15.5),
                             (8.6, 18.2), (10.0, 19.0)))
        p.drawPolyline(_poly((14.0, 10.8), (15.4, 11.8), (15.4, 14.1), (16.5, 14.8), (15.4, 15.5),
                             (15.4, 18.2), (14.0, 19.0)))
    _file(p, C["warning"], glyph)


@_register("file_yaml")
def _p_file_yaml(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.25)
        for y, x in ((11.4, 8.2), (14.2, 9.6), (17.0, 8.7)):
            p.drawLine(QPointF(x, y), QPointF(16.4, y))
            p.drawEllipse(QPointF(7.0, y), 0.8, 0.8)
    _file(p, C["success"], glyph)


@_register("file_toml")
def _p_file_toml(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.35)
        for y in (12.0, 15.0, 18.0):
            p.drawLine(QPointF(7.2, y), QPointF(11.0, y))
            p.drawLine(QPointF(12.2, y), QPointF(16.8, y))
    _file(p, C["success"], glyph)


@_register("file_xml")
def _p_file_xml(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.5)
        p.drawPolyline(_poly((10.4, 10.8), (7.2, 14.8), (10.4, 18.8)))
        p.drawPolyline(_poly((13.6, 10.8), (16.8, 14.8), (13.6, 18.8)))
    _file(p, C["warning"], glyph)


@_register("file_markdown")
def _p_file_markdown(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.55)
        p.drawPolyline(_poly((7.2, 18.0), (7.2, 11.8), (11.0, 15.5), (14.8, 11.8), (14.8, 18.0)))
        _stroke(p, C["info"], 1.3)
        p.drawLine(QPointF(16.9, 12.2), QPointF(16.9, 16.8))
        p.drawPolyline(_poly((15.8, 15.7), (16.9, 16.9), (18.0, 15.7)))
    _file(p, C["info"], glyph)


@_register("file_text")
def _p_file_text(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.2)
        for y, width in ((11.8, 8.8), (14.5, 9.8), (17.2, 7.3)):
            p.drawLine(QPointF(7.2, y), QPointF(7.2 + width, y))
    _file(p, C["muted"], glyph)


@_register("file_shell")
def _p_file_shell(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.55)
        p.drawPolyline(_poly((7.2, 11.5), (10.7, 14.5), (7.2, 17.5)))
        p.drawLine(QPointF(11.8, 17.8), QPointF(16.8, 17.8))
    _file(p, C["success"], glyph)


@_register("file_git")
def _p_file_git(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.3)
        p.drawLine(QPointF(8.4, 18.2), QPointF(8.4, 12.0))
        path = QPainterPath(QPointF(8.4, 13.0))
        path.cubicTo(8.4, 16.2, 15.2, 11.0, 15.2, 16.8)
        p.drawPath(path)
        for x, y in ((8.4, 18.2), (8.4, 11.2), (15.2, 17.2)):
            p.drawEllipse(QPointF(x, y), 1.2, 1.2)
    _file(p, C["orange"], glyph)


@_register("file_log")
def _p_file_log(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.2)
        for i, y in enumerate((11.5, 14.0, 16.5, 19.0)):
            p.drawLine(QPointF(7.2, y), QPointF(9.8, y))
            p.drawLine(QPointF(11.2, y), QPointF(16.8 - i * 1.2, y))
    _file(p, C["muted"], glyph)


@_register("file_csv")
def _p_file_csv(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.15)
        p.drawRect(QRectF(7.0, 11.0, 10.0, 7.6))
        p.drawLine(QPointF(7.0, 13.6), QPointF(17.0, 13.6))
        p.drawLine(QPointF(7.0, 16.1), QPointF(17.0, 16.1))
        p.drawLine(QPointF(11.0, 11.0), QPointF(11.0, 18.6))
    _file(p, C["success"], glyph)


@_register("file_image")
def _p_file_image(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.25)
        p.drawRoundedRect(QRectF(7.0, 10.8, 10.0, 8.0), 1.2, 1.2)
        p.drawPolyline(_poly((7.4, 17.9), (10.4, 14.5), (12.5, 16.5), (14.0, 15.0), (16.7, 17.9)))
        p.drawEllipse(QPointF(14.6, 12.7), 0.9, 0.9)
    _file(p, C["violet"], glyph)


@_register("file_pdf")
def _p_file_pdf(p):
    _letter_file(p, C["error"], "PDF", size=8.6)


@_register("file_archive")
def _p_file_archive(p):
    def glyph(p, accent):
        _stroke(p, accent, 1.2)
        p.drawRect(QRectF(9.0, 10.5, 6.0, 8.8))
        for y in (12.0, 14.0, 16.0, 18.0):
            p.drawLine(QPointF(10.4, y), QPointF(13.6, y))
        p.drawLine(QPointF(12.0, 11.2), QPointF(12.0, 18.3))
    _file(p, C["warning"], glyph)


@_register("file_unknown")
def _p_file_unknown(p):
    _sheet(p, C["muted"])


_register("file_other")(_p_file_unknown)


# ---------------------------------------------------------------- folders
def _folder_context(p, accent: str, kind: str, opened: bool) -> None:
    """A solid two-tone folder in the type hue; the semantic mark is knocked out of the
    front panel in the surface colour, large enough to read at 16-20 px."""
    base = QColor(accent)
    dark_ui = QColor(C["bg"]).lightness() < 128
    back = QColor(base.darker(165) if dark_ui else base.darker(128))
    front = QColor(base)
    # Drawn on the legacy 2.5..21.5 x 5..19.5 frame, then stretched to fill the 24-unit
    # box (about 1.3..22.7 x 3.3..20.7) so a folder reads as large as a file tile.
    p.save()
    p.translate(12, 12)
    p.scale(1.13, 1.2)
    p.translate(-12, -12.25)
    _paint_folder_shape(p, back, front, kind, opened)
    p.restore()


def _paint_folder_shape(p, back: QColor, front: QColor, kind: str, opened: bool) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(back)
    tab = QPainterPath(QPointF(2.5, 19.5))
    for point in ((2.5, 6.2), (3.7, 5.0), (8.6, 5.0), (10.8, 7.2), (20.3, 7.2), (21.5, 8.4), (21.5, 19.5)):
        tab.lineTo(QPointF(*point))
    tab.closeSubpath()
    p.drawPath(tab)
    p.setBrush(front)
    if opened:
        body = QPainterPath(QPointF(5.4, 10.6))
        for point in ((22.4, 10.6), (19.4, 19.5), (2.5, 19.5)):
            body.lineTo(QPointF(*point))
        body.closeSubpath()
        p.drawPath(body)
        centre = QPointF(12.3, 15.2)
    else:
        p.drawRoundedRect(QRectF(2.5, 9.6, 19.0, 9.9), 1.6, 1.6)
        centre = QPointF(12.0, 14.6)
    if not kind:
        return
    accent = C["bg"]
    baseline = 0.0
    p.save()
    p.translate(centre)
    p.scale(1.12, 1.12)
    p.translate(-11.3, -0.4)
    _stroke(p, accent, 1.6)
    if kind == "src":
        p.drawPolyline(_poly((7.0, baseline - 1.8), (9.5, baseline + 0.5), (7.0, baseline + 2.8)))
        p.drawLine(QPointF(11.0, baseline + 2.8), QPointF(14.5, baseline + 2.8))
    elif kind == "include":
        p.drawLine(QPointF(9.5, baseline - 2.0), QPointF(8.6, baseline + 2.3))
        p.drawLine(QPointF(12.7, baseline - 2.0), QPointF(11.8, baseline + 2.3))
        p.drawLine(QPointF(7.3, baseline - 0.3), QPointF(13.5, baseline - 0.3))
    elif kind == "startup":
        _fill(p, accent)
        p.drawPolygon(_poly((8.5, baseline - 2.4), (13.7, baseline), (8.5, baseline + 2.4)))
    elif kind == "driver":
        p.drawRoundedRect(QRectF(8.0, baseline - 2.8, 7.5, 5.6), 1.0, 1.0)
        for x in (9.6, 12.0, 14.4):
            p.drawLine(QPointF(x, baseline - 3.8), QPointF(x, baseline - 2.8))
            p.drawLine(QPointF(x, baseline + 2.8), QPointF(x, baseline + 3.8))
    elif kind == "rtos":
        for i, (x, width) in enumerate(((7.0, 4.6), (8.5, 5.8), (7.0, 3.4))):
            y = baseline - 2.0 + i * 2.1
            p.drawLine(QPointF(x, y), QPointF(x + width, y))
    elif kind == "middleware":
        for i in range(3):
            p.drawPolyline(_poly((7.2 + i * 2.8, baseline + 1.9), (8.5 + i * 2.8, baseline - 1.8),
                                 (9.8 + i * 2.8, baseline + 1.9)))
    elif kind == "cmsis":
        p.drawRoundedRect(QRectF(8.0, baseline - 2.8, 7.5, 5.6), 1.0, 1.0)
        p.drawLine(QPointF(11.8, baseline - 2.8), QPointF(11.8, baseline + 2.8))
        p.drawLine(QPointF(8.0, baseline), QPointF(15.5, baseline))
    elif kind == "pack":
        p.drawPolygon(_poly((11.7, baseline - 3.0), (15.2, baseline - 1.3), (15.2, baseline + 2.1),
                            (11.7, baseline + 3.8), (8.2, baseline + 2.1), (8.2, baseline - 1.3)))
        p.drawPolyline(_poly((8.2, baseline - 1.3), (11.7, baseline + 0.4), (15.2, baseline - 1.3)))
    elif kind == "config":
        for y, x in ((baseline - 1.9, 9.0), (baseline + 0.6, 12.0), (baseline + 3.0, 10.5)):
            p.drawLine(QPointF(7.2, y), QPointF(15.5, y))
            p.drawEllipse(QPointF(x, y), 0.9, 0.9)
    elif kind == "docs":
        for y in (baseline - 1.8, baseline + 0.6, baseline + 2.8):
            p.drawLine(QPointF(7.3, y), QPointF(14.8, y))
    elif kind == "tests":
        p.drawPolyline(_poly((7.2, baseline), (10.0, baseline + 2.5), (15.0, baseline - 2.6)))
    elif kind == "examples":
        p.drawRoundedRect(QRectF(7.2, baseline - 2.5, 8.4, 5.4), 1.0, 1.0)
        _fill(p, accent)
        p.drawPolygon(_poly((10.6, baseline - 1.3), (13.5, baseline + 0.2), (10.6, baseline + 1.7)))
    elif kind == "build":
        for y, width in ((baseline - 1.8, 7.5), (baseline + 0.7, 5.4), (baseline + 3.1, 6.8)):
            p.drawLine(QPointF(7.2, y), QPointF(7.2 + width, y))
    elif kind == "library":
        for y in (baseline - 2.0, baseline + 0.1, baseline + 2.2):
            p.drawRoundedRect(QRectF(7.2, y - 0.6, 8.3, 1.5), 0.4, 0.4)
    elif kind == "assets":
        p.drawRoundedRect(QRectF(7.2, baseline - 2.5, 8.4, 5.5), 0.8, 0.8)
        p.drawPolyline(_poly((7.5, baseline + 2.2), (10.1, baseline - 0.1), (11.8, baseline + 1.3),
                             (13.2, baseline + 0.2), (15.2, baseline + 2.2)))
    p.restore()


def _folder_painter(name: str, accent: str, kind: str, opened: bool):
    def paint(p):
        _folder_context(p, accent, kind, opened)
    paint.__name__ = f"_p_{name}"
    return _register(name)(paint)


for _name, _accent, _kind, _open in (
        ("folder_generic", C["muted"], "", False),
        ("folder_generic_open", C["muted"], "", True),
        ("folder_src", C["info"], "src", False),
        ("folder_src_open", C["info"], "src", True),
        ("folder_include", C["violet"], "include", False),
        ("folder_include_open", C["violet"], "include", True),
        ("folder_startup", C["success"], "startup", False),
        ("folder_startup_open", C["success"], "startup", True),
        ("folder_driver", C["orange"], "driver", False),
        ("folder_driver_open", C["orange"], "driver", True),
        ("folder_rtos", C["success"], "rtos", False),
        ("folder_rtos_open", C["success"], "rtos", True),
        ("folder_middleware", C["violet"], "middleware", False),
        ("folder_middleware_open", C["violet"], "middleware", True),
        ("folder_cmsis", C["teal"], "cmsis", False),
        ("folder_cmsis_open", C["teal"], "cmsis", True),
        ("folder_pack", C["teal"], "pack", False),
        ("folder_pack_open", C["teal"], "pack", True),
        ("folder_config", C["warning"], "config", False),
        ("folder_config_open", C["warning"], "config", True),
        ("folder_docs", C["info"], "docs", False),
        ("folder_docs_open", C["info"], "docs", True),
        ("folder_tests", C["success"], "tests", False),
        ("folder_tests_open", C["success"], "tests", True),
        ("folder_examples", C["violet"], "examples", False),
        ("folder_examples_open", C["violet"], "examples", True),
        ("folder_build", C["muted"], "build", False),
        ("folder_build_open", C["muted"], "build", True),
        ("folder_library", C["orange"], "library", False),
        ("folder_library_open", C["orange"], "library", True),
        ("folder_assets", C["violet"], "assets", False),
        ("folder_assets_open", C["violet"], "assets", True)):
    _folder_painter(_name, _accent, _kind, _open)


# ===================================================================== API
#: Icon sizes by role (logical pixels); real pixels follow the screen's scale.
SIZES = {"menu": 16, "panel": 16, "toolbar": 16, "dialog": 24, "card": 28, "logo": 64}


class VectorIconEngine(QIconEngine):
    """Draws an icon from its vector painter at whatever size and screen scale Qt asks for.

    Modes are real states, not one picture reused:

    * ``Normal`` - the outline in a slightly softened text colour;
    * ``Active`` (hovered tool buttons, focused items) - the full text colour;
    * ``Selected`` - the full text colour;
    * ``Disabled`` - grey (the hue is dropped) at 40 % opacity, so an unavailable action
      never looks ready.

    The ForgeM logo (``app``) keeps its colours; disabled it is only faded.
    """

    def __init__(self, name: str, color: str | None) -> None:
        super().__init__()
        self.name = name
        self.color = color
        self._pixmaps: dict[tuple, QPixmap] = {}

    def _fg(self, mode) -> str:
        if self.color:
            return self.color
        if mode in (QIcon.Active, QIcon.Selected):
            return C["fg"]
        return C.get("fg_soft", C["fg"])

    def paint(self, painter: QPainter, rect, mode, state) -> None:  # noqa: N802
        fn = _PAINTERS.get(self.name, _PAINTERS["file_unknown"])
        side = min(rect.width(), rect.height())
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.translate(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2)
        painter.scale(side / 24.0, side / 24.0)
        saved = dict(C)
        C["fg"] = self._fg(mode)
        role = LUCIDE.get(self.name, ("", None, False))[1]
        if self.color and role:
            C[role] = self.color
        elif mode in (QIcon.Active, QIcon.Selected):
            for action_role in HUE_ROLES:
                if action_role.startswith("act_"):
                    color = QColor(C[action_role])
                    C[action_role] = (color.lighter(112) if QColor(C["bg"]).lightness() < 128
                                      else color.darker(112)).name()
        if mode == QIcon.Disabled and self.name != "app":
            # not available: grey, whatever the icon's hue (colour alone must never say "ready")
            painter.setOpacity(0.4)
            for role in HUE_ROLES:
                C[role] = C["muted"]
            C["fg"] = C["muted"]
        elif mode == QIcon.Disabled:
            painter.setOpacity(0.5)
        try:
            fn(painter)
        finally:
            C.clear()
            C.update(saved)
            painter.restore()

    def scaledPixmap(self, size: QSize, mode, state, scale: float) -> QPixmap:  # noqa: N802
        scale = max(1.0, float(scale or 1.0))
        key = (size.width(), size.height(), mode.value, round(scale, 2), C["fg"], _GENERATION[0])
        pm = self._pixmaps.get(key)
        if pm is None:
            pm = QPixmap(max(1, round(size.width() * scale)), max(1, round(size.height() * scale)))
            pm.fill(Qt.transparent)
            qp = QPainter(pm)
            try:
                self.paint(qp, QRect(0, 0, pm.width(), pm.height()), mode, state)
            finally:
                qp.end()             # never leave a painter open on the pixmap, even if drawing failed
            pm.setDevicePixelRatio(scale)
            if len(self._pixmaps) > 64:
                self._pixmaps.clear()
            self._pixmaps[key] = pm
        return pm

    def pixmap(self, size: QSize, mode, state) -> QPixmap:  # noqa: N802
        return self.scaledPixmap(size, mode, state, 1.0)

    def actualSize(self, size: QSize, mode, state) -> QSize:  # noqa: N802
        side = min(size.width(), size.height())
        return QSize(side, side)

    def clone(self) -> "VectorIconEngine":
        e = VectorIconEngine(self.name, self.color)
        _ENGINES.append(e)                    # QIcon owns the C++ side; keep the Python side alive
        return e

    def key(self) -> str:
        return "forgem-vector"


_ENGINES: list[VectorIconEngine] = []
_GENERATION = [0]


def icon(name: str, color: str | None = None) -> QIcon:
    """The named icon (cached), drawn as vectors at any size and screen scale.

    ``color`` fixes the outline colour (for icons on coloured buttons); otherwise it
    follows the theme and the icon state (normal, hover, disabled)."""
    key = (name, color or "", _GENERATION[0])
    ic = _CACHE.get(key)
    if ic is None:
        engine = VectorIconEngine(name, color)
        _ENGINES.append(engine)
        ic = QIcon(engine)
        _CACHE[key] = ic
    return ic


def render(name: str, size: int, color: str | None = None, mode=QIcon.Normal, scale: float = 1.0) -> QPixmap:
    """A pixmap of an icon (for labels and tests)."""
    return icon(name, color).pixmap(QSize(size, size), scale, mode)


def clear_cache() -> None:
    """Forget cached icons (after a theme change); icons created before keep working."""
    _GENERATION[0] += 1
    _CACHE.clear()
    if len(_ENGINES) > 4000:                   # drop engines of icons nobody can still hold
        del _ENGINES[:-1000]


def file_kind_icon(path: str) -> str:
    """The registered icon name for *path* (classification lives in filetypes.py)."""
    from forgem.ui.filetypes import icon_name
    return icon_name(path)


def file_icon(path: str) -> QIcon:
    return icon(file_kind_icon(path))


@_register("chevron_down")
def _p_chevron_down(p):
    _stroke(p, C["fg"])
    p.drawPolyline(_poly((7, 10), (12, 15), (17, 10)))


@_register("float")
def _p_float(p):
    _stroke(p, C["fg"], 1.4)
    p.drawRoundedRect(QRectF(5, 9, 10, 10), 1.5, 1.5)
    p.drawPolyline(_poly((9, 6.5), (9, 5), (19, 5), (19, 15), (17.5, 15)))


# ===================================================================== Lucide
# Action icons come from Lucide (ISC licence, bundled in forgem/ui/assets/lucide with its
# LICENSE): one family, 24-unit grid, round caps.  They are drawn with a 1.8 stroke (a
# touch lighter than Lucide's 2, so 16 px icons stay crisp in a dense IDE) and recoloured
# per theme and state.  Colour is used only where it means something: Run is green, Stop
# red, status icons take their status colour; everything else follows the text colour.
# Hand-drawn painters remain only for what Lucide doesn't have: the ForgeM logo, the
# breakpoint dot and the file-type tags.
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "lucide")
STROKE_SVG = 1.8

#: ForgeM name -> (Lucide file, colour role or None for the outline colour, filled shape)
LUCIDE = {
    "undo": ("undo-2", None, False), "redo": ("redo-2", None, False),
    "cut": ("scissors", None, False), "copy": ("copy", None, False), "paste": ("clipboard", None, False),
    "replace": ("replace", None, False), "find_next": ("arrow-down", None, False),
    "find_prev": ("arrow-up", None, False), "goto": ("corner-down-right", None, False),
    "back": ("arrow-left", None, False), "forward": ("arrow-right", None, False),
    "comment": ("message-square-code", None, False), "suggest": ("lightbulb", None, False),
    "close_file": ("file-x", None, False), "close_all": ("files", None, False),
    "quit": ("log-out", None, False), "help": ("book-open", None, False),
    "doc_start": ("rocket", None, False), "doc_troubleshoot": ("wrench", None, False),
    "doc_releases": ("history", None, False), "doc_legal": ("scale", None, False),
    "report": ("circle-alert", None, False),
    "keyboard": ("keyboard", None, False), "command": ("command", None, False),
    "analysis": ("chart-no-axes-column", "act_build", False),
    "new": ("file-plus", None, False), "open": ("folder-open", None, False), "folder": ("folder", "muted", False),
    "project": ("circuit-board", None, False), "save": ("save", None, False), "save_all": ("save-all", None, False),
    "import": ("import", None, False), "find": ("search", None, False), "settings": ("settings", None, False),
    "edit": ("pencil", None, False),
    "pack": ("package", None, False), "chip": ("cpu", "act_flash", False),
    "build": ("hammer", "act_build", False), "rebuild": ("refresh-cw", "act_build", False),
    "clean": ("trash-2", None, False),
    "download": ("zap", "act_flash", False), "download_file": ("download", None, False),
    "debug": ("bug-play", "act_debug", False), "simulate": ("monitor-play", "act_sim", False),
    "run": ("play", "act_run", True), "play": ("play", None, True), "halt": ("pause", "act_pause", True),
    "stop": ("square", "act_stop", True), "square": ("square", None, True),
    "step_over": ("redo-dot", None, False), "step_into": ("arrow-down-to-dot", None, False),
    "step_out": ("arrow-up-from-dot", None, False), "reset": ("rotate-ccw", None, False),
    "refresh": ("refresh-cw", None, False),
    "analyzer": ("activity", "act_flash", False), "rtos": ("list-tree", "act_sim", False),
    "terminal": ("terminal", None, False),
    "ok": ("circle-check", "success", False), "error": ("circle-x", "error", False),
    "warning": ("triangle-alert", "warning", False), "info": ("info", "info", False),
    "question": ("circle-help", "accent", False), "danger": ("octagon-x", "error", False),
    "close": ("x", None, False), "clear": ("eraser", None, False), "export": ("file-down", None, False),
    "check": ("check", None, False), "minus": ("minus", None, False), "plus": ("plus", None, False),
    "chevron_down": ("chevron-down", None, False), "chevron_up": ("chevron-up", None, False),
    "chevron_left": ("chevron-left", None, False), "chevron_right": ("chevron-right", None, False),
    "expand_all": ("chevrons-up-down", None, False), "collapse_all": ("chevrons-down-up", None, False),
    "float": ("picture-in-picture-2", None, False), "dock": ("panel-bottom", None, False),
    "layout_reset": ("layout-template", None, False), "file_code": ("file-code", None, False),
    "panel_right": ("panel-right", None, False),
    "bug": ("bug", None, False), "flash": ("zap", "act_flash", False), "target": ("circle-dot", None, False),
    "duplicate": ("copy-plus", None, False), "line_up": ("move-up", None, False),
    "line_down": ("move-down", None, False), "delete_line": ("list-x", None, False),
    "bracket": ("braces", None, False), "wrap": ("wrap-text", None, False),
    "whitespace": ("pilcrow", None, False), "indent": ("indent-increase", None, False),
    "outdent": ("indent-decrease", None, False),
    "home": ("house", None, False), "external": ("external-link", None, False),
    "palette": ("palette", None, False), "sliders": ("sliders-horizontal", None, False),
    "tools": ("wrench", None, False), "pending": ("circle-dashed", "muted", False),
    "install": ("hard-drive-download", None, False),
    "multi_cursor": ("text-cursor-input", None, False), "select_all": ("text-select", None, False),
    "disassembly": ("binary", None, False), "step_instruction": ("step-forward", None, False),
}
#: Colour roles that are a hue (not the outline colour): a disabled icon drops them for grey.
HUE_ROLES = ("accent", "success", "error", "warning", "info", "brand", "brand_signal", "act_build", "act_flash",
             "act_debug", "act_run", "act_pause", "act_stop", "act_sim", "violet", "teal", "orange", "green",
             "red", "blue", "yellow")
_SVG_CACHE: dict[str, str] = {}


def svg_source(lucide_name: str) -> str:
    if lucide_name not in _SVG_CACHE:
        with open(os.path.join(ASSETS, lucide_name + ".svg"), encoding="utf-8") as fh:
            text = fh.read()
        _SVG_CACHE[lucide_name] = text[text.index("<svg"):]        # drop the licence comment line
    return _SVG_CACHE[lucide_name]


def svg_colored(lucide_name: str, color: str, fill: bool = False, stroke: float = STROKE_SVG) -> bytes:
    """The Lucide SVG with its colour, fill and stroke width applied (for painters and style sheets)."""
    s = svg_source(lucide_name).replace('stroke="currentColor"', f'stroke="{color}"')
    s = s.replace('stroke-width="2"', f'stroke-width="{stroke}"')
    if fill:
        s = s.replace('fill="none"', f'fill="{color}"')
    return s.encode("utf-8")


def _draw_svg(p: QPainter, data: bytes) -> None:
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(data))
    r.render(p, QRectF(0, 0, 24, 24))


def _lucide_painter(lucide_name: str, role: str | None, fill: bool):
    def paint(p):
        color = C[role] if role else C["fg"]
        _draw_svg(p, svg_colored(lucide_name, color, fill))
    return paint


for _name, (_lfile, _lrole, _lfill) in LUCIDE.items():
    _PAINTERS[_name] = _lucide_painter(_lfile, _lrole, _lfill)


# ============================================================== transport
# Run, Pause and Stop sit side by side in toolbars, so they are drawn as one optically
# balanced family instead of filling Lucide's outlines (filled, the 18-unit square and
# pause bars outweighed the play triangle).  On the 24-unit grid every glyph keeps at
# least 4 units of margin and the inked areas stay within 25 % of each other; the triangle is taller than the square because a triangle
# carries half the ink of its bounding box, and it sits right of centre so its visual
# mass (centroid), not its box, is centred.  ``transport_metrics`` documents the shapes
# for the regression test.
TRANSPORT_SHAPES = {
    "play": ((8.25, 5.0), (19.75, 12.0), (8.25, 19.0)),    # triangle, ink 11.5 x 14 (+0.75 pen)
    "pause": (QRectF(6.75, 5.5, 4.0, 13.0), QRectF(13.25, 5.5, 4.0, 13.0)),
    "square": QRectF(6.5, 6.5, 11.0, 11.0),
}


def _transport(kind: str, role: str | None):
    def paint(p):
        color = QColor(C[role] if role else C["fg"])
        p.setBrush(color)
        if kind == "play":
            pen = QPen(color, 1.5)                          # rounds the three corners
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolygon(_poly(*TRANSPORT_SHAPES["play"]))
            return
        p.setPen(Qt.NoPen)
        if kind == "pause":
            for bar in TRANSPORT_SHAPES["pause"]:
                p.drawRoundedRect(bar, 1.1, 1.1)
        else:
            p.drawRoundedRect(TRANSPORT_SHAPES["square"], 2.0, 2.0)
    return paint


for _name, _kind, _role in (("run", "play", "act_run"), ("play", "play", None), ("halt", "pause", "act_pause"),
                            ("pause", "pause", None), ("stop", "square", "act_stop"), ("square", "square", None)):
    _PAINTERS[_name] = _transport(_kind, _role)


# =============================================================== overflow
def _dots(vertical: bool):
    """Three equal round dots on whole device pixels: '⋯' / '⋮' for More actions.

    Lucide's ellipsis is three stroked r=1 circles; scaled to 16 px their centres fall
    on fractional pixels (3.33, 8, 12.67) and anti-aliasing turns them into rings of
    different weights.  This painter works in device pixels: dot diameter and pitch
    are rounded to whole pixels, so the three dots are identical at every size and scale.
    """
    def paint(p):
        scale = p.worldTransform().m11() or 1.0
        side = 24.0 * scale
        p.save()
        p.scale(1.0 / scale, 1.0 / scale)
        diameter = max(2, round(side / 8))
        pitch = max(diameter + 2, round(side / 4))
        centre = side / 2
        start = round(centre - diameter / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["fg"]))
        for step in (-1, 0, 1):
            along = start + step * pitch
            x, y = (start, along) if vertical else (along, start)
            p.drawEllipse(QRectF(x, y, diameter, diameter))
        p.restore()
    return paint


_PAINTERS["more"] = _dots(False)
_PAINTERS["more_vertical"] = _dots(True)


def _doc(p, tag: str, color: str):          # noqa: F811 - file icons: the Lucide page + a type tag
    _draw_svg(p, svg_colored("file", C["muted"], stroke=1.5))
    if tag:
        f = QFont()
        f.setFamilies(["Inter", "Noto Sans", "DejaVu Sans", "Arial"])
        f.setBold(True)
        f.setPixelSize(7 if len(tag) == 1 else 6)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(4, 11, 16, 9), Qt.AlignCenter, tag)
