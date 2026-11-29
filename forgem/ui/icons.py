"""ForgeM's own icon set, drawn in code with QPainter.

One family: outline icons on a 24-unit grid with a 1.6-unit round stroke, in
the theme's text colour.  Colour is used only where it carries meaning - run
and debug are green, stop and breakpoints red, halt amber, file types get a
small coloured tag - and comes from the active theme's palette.  The ForgeM
logo (``app``) keeps its brand orange.

Drawing icons at runtime means there are no image files to license and the
icons follow the theme.  :func:`icon` renders each one at several sizes (sharp
on HiDPI screens) and caches it.

To add an icon: write ``def _p_name(p): ...`` drawing on the 24x24 grid with
the helpers (:func:`_stroke`, :func:`_fill`), and decorate it with
``@_register("name")``.  Use ``C["fg"]`` for the outline and a semantic colour
(``C["success"]``, ``C["error"]``...) only when the colour means something.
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

#: Colours icons use; :func:`set_palette` fills them from the theme.
PALETTE = {
    "fg": "#E6EDF3", "fg_soft": "#C3CDD8", "muted": "#8B98A8", "accent": "#699BFF", "success": "#3FB950", "error": "#F85149",
    "warning": "#D29922", "info": "#58A6FF", "violet": "#C792EA", "teal": "#5FD3E0", "orange": "#FF9E7A",
    "brand": "#F08A24", "bg": "#161B22",
    # old names, still read by a few widgets
    "green": "#3FB950", "red": "#F85149", "blue": "#58A6FF", "yellow": "#D29922",
}
C = PALETTE


def set_palette(theme) -> None:
    """Take icon colours from a :class:`forgem.ui.themes.Theme` and drop cached icons."""
    p = theme.p
    from forgem.ui.design import mix
    PALETTE.update(fg=p.text, fg_soft=mix(p.text, p.text_secondary, 0.35), muted=p.text_secondary, accent=p.accent,
                   success=p.success, error=p.error,
                   warning=p.warning, info=p.info, violet=p.keyword, teal=p.register, orange=p.series[6],
                   brand=p.brand, bg=p.panel, green=p.success, red=p.error, blue=p.info, yellow=p.warning)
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
@_register("app")
def _p_app(p):
    # Hexagonal "chip" with a forge-orange gradient and an M: the ForgeM logo.
    hexa = _poly(*[(12 + 10.5 * math.cos(math.radians(a)), 12 + 10.5 * math.sin(math.radians(a)))
                   for a in range(-90, 270, 60)])
    g = QLinearGradient(0, 1.5, 0, 22.5)
    g.setColorAt(0, QColor("#ffb347"))
    g.setColorAt(1, QColor("#c2410c"))
    p.setPen(_pen("#7c2d12", 0.9))
    p.setBrush(QBrush(g))
    p.drawPolygon(hexa)
    p.setPen(_pen("#fff7ed", 2.2))
    p.drawPolyline(_poly((6.8, 16.5), (6.8, 7.5), (12, 12.8), (17.2, 7.5), (17.2, 16.5)))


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


@_register("stop")
def _p_stop(p):
    _fill(p, C["error"])
    p.drawRoundedRect(QRectF(6, 6, 12, 12), 2.2, 2.2)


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


@_register("run")
def _p_run(p):
    _fill(p, C["success"])
    path = QPainterPath(QPointF(7.5, 5.5))
    path.lineTo(18.5, 12)
    path.lineTo(7.5, 18.5)
    path.closeSubpath()
    p.setPen(_pen(C["success"], 1.4))
    p.drawPath(path)


@_register("halt")
def _p_halt(p):
    _fill(p, C["warning"])
    p.drawRoundedRect(QRectF(6.5, 5.5, 4, 13), 1.2, 1.2)
    p.drawRoundedRect(QRectF(13.5, 5.5, 4, 13), 1.2, 1.2)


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
def _doc(p, tag: str, color: str):
    _stroke(p, C["muted"], 1.3)
    p.drawPolyline(_poly((14, 3.5), (6, 3.5), (5, 4.5), (5, 19.5), (6, 20.5), (18, 20.5), (19, 19.5),
                         (19, 8.5), (14, 3.5)))
    p.drawPolyline(_poly((14, 3.5), (14, 8.5), (19, 8.5)))
    if tag:
        f = QFont()
        f.setFamilies(["Inter", "Noto Sans", "DejaVu Sans", "Arial"])
        f.setBold(True)
        f.setPixelSize(7 if len(tag) == 1 else 6)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(4, 10.5, 16, 9), Qt.AlignCenter, tag)


@_register("file_c")
def _p_file_c(p):
    _doc(p, "C", C["info"])


@_register("file_h")
def _p_file_h(p):
    _doc(p, "H", C["violet"])


@_register("file_cpp")
def _p_file_cpp(p):
    _doc(p, "C++", C["info"])


@_register("file_asm")
def _p_file_asm(p):
    _doc(p, "S", C["orange"])


@_register("file_startup")
def _p_file_startup(p):
    _doc(p, "", "")
    _fill(p, C["success"])
    p.drawPolygon(_poly((9.5, 11), (15.5, 14.5), (9.5, 18)))


@_register("file_ld")
def _p_file_ld(p):
    _doc(p, "LD", C["teal"])


@_register("file_cfg")
def _p_file_cfg(p):
    _doc(p, "{ }", C["warning"])


@_register("file_rtos")
def _p_file_rtos(p):
    _doc(p, "RT", C["success"])


@_register("file_build")
def _p_file_build(p):
    _doc(p, "", "")
    _stroke(p, C["muted"], 1.2)
    for y in (12, 15, 18):
        p.drawLine(QPointF(8, y), QPointF(16, y))


@_register("file_other")
def _p_file_other(p):
    _doc(p, "", "")


# ===================================================================== API
#: Icon sizes by role (logical pixels); real pixels follow the screen's scale.
SIZES = {"menu": 16, "panel": 16, "toolbar": 16, "dialog": 24, "card": 28, "logo": 64}


class VectorIconEngine(QIconEngine):
    """Draws an icon from its vector painter at whatever size and screen scale Qt asks for.

    Modes are real states, not one picture reused:

    * ``Normal`` - the outline in a slightly softened text colour;
    * ``Active`` (hovered tool buttons, focused items) - the full text colour;
    * ``Selected`` - the full text colour;
    * ``Disabled`` - the whole icon, semantic colours included, at 40 % opacity.

    The ForgeM logo (``app``) is drawn as is in every mode except Disabled.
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
        fn = _PAINTERS.get(self.name, _PAINTERS["file_other"])
        side = min(rect.width(), rect.height())
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.translate(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2)
        painter.scale(side / 24.0, side / 24.0)
        if mode == QIcon.Disabled:
            painter.setOpacity(0.4)
        saved = C["fg"]
        C["fg"] = self._fg(mode)
        try:
            fn(painter)
        finally:
            C["fg"] = saved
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


GENERATED_EXT = {".o", ".d", ".elf", ".axf", ".hex", ".bin", ".map", ".lst", ".a"}
CONFIG_EXT = {".json", ".cfg", ".ini", ".yaml", ".yml", ".toml", ".forgem", ".mk", ".cmake"}


def file_kind_icon(path: str) -> str:
    """The icon name for a file: by role first (startup, FreeRTOS, linker, generated), then by language."""
    from forgem.core.project import file_kind
    base = os.path.basename(path).lower()
    ext = os.path.splitext(base)[1]
    norm = path.replace("\\", "/").lower()
    if ext in (".ld", ".lds", ".sct", ".icf") or base.endswith(".ld.in"):
        return "file_ld"
    if ext in GENERATED_EXT or "/build/" in norm:
        return "file_build"
    if base.startswith("startup") or base.startswith("crt0"):
        return "file_startup"
    if "freertos" in norm and ext in (".c", ".h"):
        return "file_rtos"
    if ext in CONFIG_EXT or base in ("makefile", "cmakelists.txt") or (base.endswith("config.h")
                                                                      and ext == ".h" and "freertos" not in base):
        return "file_cfg"
    kind = file_kind(path)
    return {"c": "file_c", "cxx": "file_cpp", "asm": "file_asm", "header": "file_h"}.get(kind, "file_other")


def file_icon(path: str) -> QIcon:
    return icon(file_kind_icon(path))


# Neutral play / stop marks in the outline colour (for buttons that already carry colour).
@_register("play")
def _p_play(p):
    _fill(p, C["fg"])
    p.drawPolygon(_poly((7.5, 5.5), (18.5, 12), (7.5, 18.5)))


@_register("square")
def _p_square(p):
    _fill(p, C["fg"])
    p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 2, 2)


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
    "new": ("file-plus", None, False), "open": ("folder-open", None, False), "folder": ("folder", "muted", False),
    "project": ("circuit-board", None, False), "save": ("save", None, False), "save_all": ("save-all", None, False),
    "import": ("import", None, False), "find": ("search", None, False), "settings": ("settings", None, False),
    "pack": ("package", None, False), "chip": ("cpu", None, False),
    "build": ("hammer", None, False), "rebuild": ("refresh-cw", None, False), "clean": ("trash-2", None, False),
    "download": ("hard-drive-download", None, False), "download_file": ("download", None, False),
    "debug": ("bug-play", "accent", False), "simulate": ("monitor-play", None, False),
    "run": ("play", "success", True), "play": ("play", None, True), "halt": ("pause", None, True),
    "stop": ("square", "error", True), "square": ("square", None, True),
    "step_over": ("redo-dot", None, False), "step_into": ("arrow-down-to-dot", None, False),
    "step_out": ("arrow-up-from-dot", None, False), "reset": ("rotate-ccw", None, False),
    "refresh": ("refresh-cw", None, False),
    "analyzer": ("activity", None, False), "rtos": ("list-tree", None, False), "terminal": ("terminal", None, False),
    "ok": ("circle-check", "success", False), "error": ("circle-x", "error", False),
    "warning": ("triangle-alert", "warning", False), "info": ("info", "info", False),
    "close": ("x", None, False), "clear": ("eraser", None, False), "export": ("file-down", None, False),
    "check": ("check", None, False), "minus": ("minus", None, False), "plus": ("plus", None, False),
    "chevron_down": ("chevron-down", None, False), "chevron_up": ("chevron-up", None, False),
    "chevron_left": ("chevron-left", None, False), "chevron_right": ("chevron-right", None, False),
    "expand_all": ("chevrons-up-down", None, False), "collapse_all": ("chevrons-down-up", None, False),
    "float": ("picture-in-picture-2", None, False), "dock": ("panel-bottom", None, False),
    "layout_reset": ("layout-template", None, False), "file_code": ("file-code", None, False),
    "more": ("ellipsis", None, False), "panel_right": ("panel-right", None, False),
    "bug": ("bug", None, False), "flash": ("zap", None, False), "target": ("circle-dot", None, False),
}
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
