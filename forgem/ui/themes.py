"""Dark and light themes, built from the design tokens in :mod:`forgem.ui.design`.

A :class:`Theme` holds every colour the UI uses (the semantic palette plus the
older names widgets already read: ``window``, ``base``, ``text``...).  Call
:func:`apply_theme` to switch at runtime ("dark", "light" or "system"); the Qt
palette and the application style sheet are replaced in one go, so every
widget - including popups and widgets created later - follows.  Widgets that
paint themselves (editor, analyzer, RTOS graphs) read :func:`current` when they
repaint.

Styling rules (see ``DESIGN.md``): item views are flat - one continuous row
surface for hover and selection, no per-cell borders or rounded corners;
borders only around standalone controls; tabs are text with an underline.
"""

from __future__ import annotations

import gc
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle, QStyleFactory, QWidget

from forgem.ui import design, icons
from forgem.ui.design import RADIUS, SIZE, SPACE, TYPE, Palette, alpha, mix, raised_hover


@dataclass(frozen=True)
class Theme:
    name: str
    p: Palette
    # names the widgets used before the design system (kept as aliases)
    window: str
    base: str
    alt_base: str
    text: str
    dim_text: str
    muted_text: str
    button: str
    highlight: str
    highlight_text: str
    border: str
    divider: str
    accent: str
    panel: str
    chrome: str
    elevated: str
    hover: str
    success: str
    info: str
    brand: str
    # editor
    gutter_bg: str
    gutter_fg: str
    current_line: str
    exec_line: str
    error: str
    warning: str
    # syntax
    keyword: str
    type: str
    preproc: str
    string: str
    number: str
    comment: str
    function: str
    register: str
    directive: str
    label: str

    @property
    def dark(self) -> bool:
        return self.name == "dark"


def _theme(name: str, p: Palette) -> Theme:
    return Theme(
        name=name, p=p, window=p.panel, base=p.editor, alt_base=p.alt_row, text=p.text,
        dim_text=p.text_secondary, muted_text=p.text_muted, button=p.elevated, highlight=p.selected,
        highlight_text=p.text, border=p.border, divider=p.divider, accent=p.accent, panel=p.panel,
        chrome=p.chrome, elevated=p.elevated, hover=p.hover, success=p.success, info=p.info, brand=p.brand,
        gutter_bg=p.editor, gutter_fg=p.gutter_fg, current_line=p.current_line, exec_line=p.exec_line,
        error=p.error, warning=p.warning, keyword=p.keyword, type=p.type, preproc=p.preproc, string=p.string,
        number=p.number, comment=p.comment, function=p.function, register=p.register, directive=p.directive,
        label=p.label,
    )


DARK = _theme("dark", design.DARK_PALETTE)
LIGHT = _theme("light", design.LIGHT_PALETTE)
THEMES = {"dark": DARK, "light": LIGHT}
#: What the person can pick in Settings ("system" follows the desktop).
CHOICES = [("system", "Match the system"), ("dark", "Dark"), ("light", "Light")]
_current: Theme = DARK
_choice: str = "dark"


def current() -> Theme:
    return _current


def choice() -> str:
    """The setting that produced :func:`current` ("system", "dark" or "light")."""
    return _choice


def system_scheme() -> str:
    """"dark" or "light" from the desktop (Qt 6.5+ colour scheme hint), "dark" when unknown."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Light:
            return "light"
    except Exception:
        pass
    return "dark"


def resolve(name: str) -> str:
    if name == "system":
        return system_scheme()
    return name if name in THEMES else "dark"


#: Widget classes a desktop theme (GTK, the XDG portal, Windows, macOS) can give a font of its
#: own.  Qt keeps those per-class fonts ahead of the application font, so without this
#: labels, buttons and menus kept the system "Sans" while only lists used Inter.
THEMED_FONT_CLASSES = (
    "QLabel", "QPushButton", "QToolButton", "QCheckBox", "QRadioButton", "QMenu", "QMenuBar", "QMenuItem",
    "QHeaderView", "QStatusBar", "QTipLabel", "QMessageBox", "QDockWidgetTitle", "QAbstractItemView",
    "QListView", "QComboMenuItem", "QComboLineEdit", "QTabBar", "QGroupBox", "QLineEdit", "QComboBox",
    "QAbstractSpinBox",
)


def apply_ui_font(app: QApplication) -> QFont:
    """The interface font on the application and on every class a desktop theme may override."""
    font = QFont(design.ui_family())
    font.setPointSizeF(TYPE["body"])
    font.setHintingPreference(QFont.PreferNoHinting)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)
    for cls in THEMED_FONT_CLASSES:
        app.setFont(font, cls)
    _FontKeeper.install(app)
    return font


class _FontKeeper(QObject):
    """Puts the interface font back when the desktop theme changes under a running app
    (Qt then refills its per-class fonts from the platform theme)."""

    _instance: "_FontKeeper | None" = None

    @classmethod
    def install(cls, app: QApplication) -> None:
        if cls._instance is None:
            cls._instance = cls(app)
            cls._instance._busy = False
            app.fontChanged.connect(cls._instance._schedule)
            app.paletteChanged.connect(cls._instance._schedule)

    def _schedule(self, *_args) -> None:
        if not self._busy:
            self._busy = True
            QTimer.singleShot(0, self._restore)

    def _restore(self) -> None:
        try:
            apply_ui_font(QApplication.instance())
        finally:
            self._busy = False


@contextmanager
def _no_collection_during_broadcast():
    """Keep Python's cycle collector out of an application-wide font, palette or style
    change.  Qt walks every widget while it sends those events; a collection that ran
    inside an event handler could free an unparented, Python-owned widget in the middle
    of that walk.  Garbage is collected just before, at a safe point, instead."""
    was_enabled = gc.isenabled()
    gc.collect()
    gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def apply_theme(app: QApplication, name: str) -> Theme:
    """Apply a theme ("dark", "light" or "system") to the whole application."""
    with _no_collection_during_broadcast():
        return _apply_theme(app, name)


def _apply_theme(app: QApplication, name: str) -> Theme:
    global _current, _choice
    _choice = name if name in ("dark", "light", "system") else "dark"
    t = THEMES[resolve(name)]
    _current = t
    p = t.p
    from forgem.ui.widgets import install_dialog_polisher, restyle_combo_popups
    install_dialog_polisher(app)            # before the style sheet: its re-polish attaches the filter
    if not isinstance(app.style(), ForgeStyle):
        app.setStyle(forge_style())
    design.register_fonts()                 # bundled Inter + JetBrains Mono: same look on every OS
    apply_ui_font(app)                      # first, so the style sheet's metrics see the right font
    pal = QPalette()
    roles = {
        QPalette.Window: p.panel, QPalette.WindowText: p.text, QPalette.Base: p.editor,
        QPalette.AlternateBase: p.alt_row, QPalette.Text: p.text, QPalette.Button: p.elevated,
        QPalette.ButtonText: p.text, QPalette.Highlight: p.selected, QPalette.HighlightedText: p.text,
        QPalette.ToolTipBase: p.elevated, QPalette.ToolTipText: p.text, QPalette.PlaceholderText: p.text_muted,
        QPalette.Link: p.accent, QPalette.LinkVisited: p.accent, QPalette.Mid: p.border, QPalette.Dark: p.divider,
        QPalette.Midlight: p.border, QPalette.Light: p.elevated, QPalette.Shadow: "#000000",
        QPalette.BrightText: p.error, QPalette.Accent: p.accent,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(p.text_muted))
    pal.setColor(QPalette.Inactive, QPalette.Highlight, QColor(p.selected_inactive))
    app.setPalette(pal)
    app.setStyleSheet(style_sheet(t))
    apply_ui_font(app)                      # again: a new style sheet reloads the desktop's per-class fonts
    restyle_combo_popups()
    icons.set_palette(t)
    return t


def control_metrics() -> dict[str, int]:
    """Control geometry from the interface font (logical pixels): a bigger font or a
    different family gives taller controls and rows instead of clipped text."""
    from PySide6.QtGui import QFontMetrics, QGuiApplication
    font = QGuiApplication.font() if QGuiApplication.instance() else QFont()
    fm = QFontMetrics(font)
    text_h = fm.height()
    pad_v = max(4, round(text_h * 0.28))
    return {
        "text_h": text_h,
        "pad_v": pad_v,                                     # 4-6 px for 9-11 pt text
        "pad_h": max(SPACE["md"] + 2, round(fm.averageCharWidth() * 1.6)),   # 10-12 px
        "control_h": max(SIZE["control_h"], text_h + 2 * pad_v + 2),        # ~28-30 px
        "row_h": max(SIZE["row_h"], text_h + 8),
        "tab_h": max(SIZE["tab_h"], text_h + 18),
        "header_h": max(SIZE["dock_header_h"], text_h + 16),                # dock headers and tab strips
    }


class ForgeStyle(QProxyStyle):
    """Fusion with ForgeM's few behavioural choices (the look itself is the style sheet).

    * dialog buttons carry no stock icons (an OK button with a green tick is visual noise);
    * menus and tool bars use the design system's icon sizes;
    * tool tips appear a little sooner and the sub-menu delay is short.
    """

    def polish(self, target):
        result = super().polish(target)
        if isinstance(target, QWidget):
            from forgem.ui.widgets import _polisher
            from forgem.ui.transient import _manager
            if _polisher is not None:
                _polisher.prepare(target)
                target.installEventFilter(_polisher)
            if _manager is not None:
                target.installEventFilter(_manager)
        return result

    def styleHint(self, hint, option=None, widget=None, returnData=None):  # noqa: N802
        if hint == QStyle.SH_DialogButtonBox_ButtonsHaveIcons:
            return 0
        if hint == QStyle.SH_UnderlineShortcut:
            from PySide6.QtCore import Qt
            return int(bool(QApplication.keyboardModifiers() & Qt.AltModifier))
        if hint == QStyle.SH_Menu_SubMenuPopupDelay:
            return 150
        if hint == QStyle.SH_ToolTip_WakeUpDelay:
            return 500
        return super().styleHint(hint, option, widget, returnData)

    def drawPrimitive(self, element, option, painter, widget=None):  # noqa: N802
        """Fusion's dotted focus rectangle follows the same focus-visible rule as the
        style sheet: shown during keyboard navigation, never after a click or when a
        dialog gives its first control focus automatically."""
        if element == QStyle.PE_FrameFocusRect and widget is not None and not widget.property("focusVisible"):
            return
        super().drawPrimitive(element, option, painter, widget)

    def pixelMetric(self, metric, option=None, widget=None):  # noqa: N802
        if metric == QStyle.PM_SmallIconSize:
            return 16
        if metric == QStyle.PM_ToolBarIconSize:
            return SIZE["toolbar_icon"]
        if metric == QStyle.PM_ButtonIconSize:
            return 16
        if metric in (QStyle.PM_LayoutHorizontalSpacing, QStyle.PM_LayoutVerticalSpacing):
            return SPACE["md"]
        return super().pixelMetric(metric, option, widget)

    def layoutSpacing(self, control1, control2, orientation, option=None, widget=None):  # noqa: N802
        """The gap between two controls when no layout states one.

        Fusion answers -1, which Qt turns into 0 px.  A row nested in a form whose two
        spacings differ (``polish_dialog`` uses 16/8) inherits -1 too, so a field and its
        Browse button used to touch.  Independent controls always get the ``md`` token."""
        spacing = super().layoutSpacing(control1, control2, orientation, option, widget)
        return spacing if spacing >= 0 else SPACE["md"]


_style: ForgeStyle | None = None


def forge_style() -> ForgeStyle:
    global _style
    if _style is None:
        _style = ForgeStyle(QStyleFactory.create("Fusion"))
    return _style


# ----------------------------------------------------------------- small glyphs for QSS
def _glyph_dir() -> str:
    folder = os.path.join(tempfile.gettempdir(), f"forgem-ui-{os.getuid() if hasattr(os, 'getuid') else 0}")
    os.makedirs(folder, exist_ok=True)
    return folder


GLYPH_VERSION = 3


def _svg_file(name: str, svg: str) -> str:
    """Write an SVG glyph once (name carries its colours) and return a style-sheet URL path.

    Style sheets need files; SVG keeps every arrow, check and box sharp at any scale."""
    import hashlib
    digest = hashlib.sha1(svg.encode()).hexdigest()[:10]
    path = os.path.join(_glyph_dir(), f"{name}-{digest}-v{GLYPH_VERSION}.svg")
    if not os.path.exists(path):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(svg)
        os.replace(tmp, path)
    return path.replace("\\", "/")


def _lucide_glyph(name: str, lucide: str, color: str, stroke: float = 2.0) -> str:
    from forgem.ui.icons import svg_colored
    return _svg_file(name, svg_colored(lucide, color, stroke=stroke).decode())


# Lucide's check, re-centred on its bounding box (x 4..20, y 6..17) and scaled into a box.
_CHECK = '<path d="M20 6 9 17l-5-5" transform="translate(12 12.3) scale({s}) translate(-12 -11.5)" ' \
         'fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>'


def _box(fill: str, stroke: str, mark: str = "", mark_color: str = "") -> str:
    """A 24-unit check box: one image holding box and mark, so they can never drift apart."""
    inner = ""
    if mark == "check":
        inner = _CHECK.format(s=0.74, c=mark_color, w=3.2)
    elif mark == "dash":
        inner = f'<path d="M7.5 12h9" stroke="{mark_color}" stroke-width="2.6" stroke-linecap="round"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<rect x="1.5" y="1.5" width="21" height="21" rx="5.5" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{0 if fill == stroke else 1.6}"/>{inner}</svg>')


def _radio(fill: str, stroke: str, dot: str = "") -> str:
    inner = f'<circle cx="12" cy="12" r="4.4" fill="{dot}"/>' if dot else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            f'<circle cx="12" cy="12" r="10.5" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{0 if fill == stroke else 1.6}"/>{inner}</svg>')


def _menu_check(color: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            + _CHECK.format(s=0.9, c=color, w=2.4) + '</svg>')


def glyphs(t: Theme) -> dict[str, str]:
    """Every sub-control image of the style sheet, as SVG files in the theme's colours."""
    p = t.p
    edge = mix(p.border, p.text, 0.22)
    return {
        # arrows (Lucide chevrons)
        "branch_closed": _lucide_glyph("branch-closed", "chevron-right", p.text_muted),
        "branch_open": _lucide_glyph("branch-open", "chevron-down", p.text_muted),
        "down": _lucide_glyph("down", "chevron-down", p.text_secondary, 2.2),
        "down_hover": _lucide_glyph("down-hover", "chevron-down", p.text, 2.2),
        "down_disabled": _lucide_glyph("down-disabled", "chevron-down", p.text_muted, 2.2),
        "up": _lucide_glyph("up", "chevron-up", p.text_secondary, 2.2),
        "up_hover": _lucide_glyph("up-hover", "chevron-up", p.text, 2.2),
        "up_disabled": _lucide_glyph("up-disabled", "chevron-up", p.text_muted, 2.2),
        "right": _lucide_glyph("right", "chevron-right", p.text_secondary, 2.2),
        # check boxes and radio buttons: whole-indicator images
        "box": _svg_file("box", _box(p.input, edge)),
        "box_hover": _svg_file("box-hover", _box(p.input, p.focus)),
        "box_checked": _svg_file("box-checked", _box(p.accent_fill, p.accent_fill, "check", p.text_on_accent)),
        "box_checked_hover": _svg_file("box-checked-hover", _box(p.accent_fill_hover, p.accent_fill_hover, "check",
                                                                  p.text_on_accent)),
        "box_partial": _svg_file("box-partial", _box(p.accent_fill, p.accent_fill, "dash", p.text_on_accent)),
        "box_disabled": _svg_file("box-disabled", _box(p.panel, p.divider)),
        "box_checked_disabled": _svg_file("box-checked-disabled", _box(p.divider, p.divider, "check",
                                                                        p.text_muted)),
        "radio": _svg_file("radio", _radio(p.input, edge)),
        "radio_hover": _svg_file("radio-hover", _radio(p.input, p.focus)),
        "radio_checked": _svg_file("radio-checked", _radio(p.accent_fill, p.accent_fill, p.text_on_accent)),
        "radio_disabled": _svg_file("radio-disabled", _radio(p.panel, p.divider)),
        "radio_checked_disabled": _svg_file("radio-checked-disabled", _radio(p.divider, p.divider, p.text_muted)),
        # menus: a plain check in the accent colour, centred in its column
        "menu_check": _svg_file("menu-check", _menu_check(p.accent)),
        "menu_check_disabled": _svg_file("menu-check-disabled", _menu_check(p.text_muted)),
        # dock title buttons
        "dock_close": _lucide_glyph("dock-close", "x", p.text_secondary, 2.0),
        "dock_float": _lucide_glyph("dock-float", "picture-in-picture-2", p.text_secondary, 2.0),
    }


# -------------------------------------------------------------------------- style sheet
def style_sheet(t: Theme) -> str:
    """The application style sheet, generated from the design tokens.

    Selectors are targeted: each rule names the widget (and object name) it is
    for, so child widgets and sub-controls don't inherit borders or radii.

    Surfaces, darkest to lightest in the dark theme: ``chrome`` (menu bar, tool bar,
    status bar, the seams between regions) < ``panel`` (docks) < ``editor`` (the code)
    < ``elevated`` (menus, popups).  Regions meet at a 1 px ``divider``; only things that
    stand alone (inputs, buttons, menus, popups) get a border and rounded corners.
    """
    p = t.p
    g = glyphs(t)
    r_sm, r_md, r_lg = RADIUS["sm"], RADIUS["md"], RADIUS["lg"]
    mono = design.qss_family(design.code_family(), design.CODE_FONTS)
    btn_bg = p.elevated if t.dark else p.input
    btn_hover = mix(btn_bg, p.text, 0.06)
    btn_pressed = mix(btn_bg, p.text, 0.11)
    input_hover = mix(p.border, p.text, 0.16)
    handle = mix(p.panel, p.text, 0.16 if t.dark else 0.2)
    handle_hover = mix(p.panel, p.text, 0.3)
    accent_soft = alpha(p.accent, 0.14 if t.dark else 0.11)
    accent_softer = alpha(p.accent, 0.20 if t.dark else 0.16)
    menu_hover = raised_hover(p.elevated, p.accent, t.dark)
    menubar_hover = raised_hover(p.chrome, p.accent, t.dark)
    menubar_open = raised_hover(p.chrome, p.accent, t.dark, pressed=True)
    step_hover = raised_hover(p.input, p.accent, t.dark)
    step_pressed = raised_hover(p.input, p.accent, t.dark, pressed=True)
    tones = {"success": p.success, "warning": p.warning, "error": p.error, "info": p.info,
             "accent": p.accent, "neutral": p.text_secondary}
    chip_rules = "\n".join(
        f'QFrame#statusChip[tone="{k}"] {{ background: {alpha(v, 0.13 if t.dark else 0.10)}; }} '
        f'QFrame#statusChip[tone="{k}"] QLabel#statusChipText {{ color: {v if k != "neutral" else p.text_secondary}; }}'
        for k, v in tones.items())
    danger_soft = alpha(p.error, 0.16)
    danger_strong = alpha(p.error, 0.28)
    m = control_metrics()
    ctl_inner = m["control_h"] - 2 * m["pad_v"] - 2          # QSS min-height is the content box
    btn_inner = m["control_h"] - 2 * (m["pad_v"] + 1) - 2
    head = m["header_h"]
    tab = m["tab_h"]
    tb_btn = SIZE["toolbar_h"] - 12                           # tool bar buttons: 28 px in a 40 px bar
    # semantic hues: an important action's hover (and press) is tinted with its own colour
    hues = {"build": p.act_build, "flash": p.act_flash, "debug": p.act_debug, "sim": p.act_sim,
            "run": p.act_run, "pause": p.act_pause}
    hue_rules = "\n    ".join(
        f'QToolButton[hue="{k}"]:hover {{ background: {alpha(v, 0.14 if t.dark else 0.12)}; }} '
        f'QToolButton[hue="{k}"]:pressed {{ background: {alpha(v, 0.22 if t.dark else 0.2)}; }}'
        for k, v in hues.items())
    return f"""
    /* ---------------------------------------------------------------- base */
    QMainWindow {{ background: {p.chrome}; }}
    QDialog {{ background: {p.panel}; }}
    QMainWindow::separator {{ background: {p.divider}; width: 1px; height: 1px; }}
    QMainWindow::separator:hover {{ background: {p.accent}; }}
    QSplitter::handle {{ background: {p.divider}; }}
    QSplitter::handle:horizontal {{ width: 1px; }}
    QSplitter::handle:vertical {{ height: 1px; }}
    QSplitter::handle:hover {{ background: {p.accent}; }}
    QLabel {{ background: transparent; }}
    QLabel[role="secondary"] {{ color: {p.text_secondary}; }}
    QLabel[role="muted"] {{ color: {p.text_muted}; font-size: {TYPE['small']}pt; }}
    QLabel[role="caption"] {{ color: {p.text_secondary}; font-size: {TYPE['caption']}pt; font-weight: 600; }}
    QLabel[role="title"] {{ color: {p.text}; font-size: {TYPE['title']}pt; font-weight: 600; }}
    QLabel[role="mono"] {{ font-family: {mono}; }}
    QLabel[state="ok"] {{ color: {p.success}; }}
    QLabel[state="warning"] {{ color: {p.warning}; }}
    QLabel[state="error"] {{ color: {p.error}; }}

    /* ---------------------------------------------------------------- docks
       A panel that stands alone or floats has a DockHeader (widgets.DockHeader): its name and
       two quiet buttons.  Tabbed panels use the tab strip as their header. */
    QDockWidget {{ color: {p.text_secondary}; titlebar-close-icon: url({g['dock_close']});
                   titlebar-normal-icon: url({g['dock_float']}); }}
    QDockWidget::title {{ background: {p.panel}; padding: {SPACE['sm']}px {SPACE['lg']}px; text-align: left;
                          border-bottom: 1px solid {p.divider}; }}
    QDockWidget::close-button, QDockWidget::float-button {{ background: transparent; border: none;
                          border-radius: {r_sm}px; padding: 3px; icon-size: 12px; }}
    QDockWidget::float-button:hover {{ background: {p.hover}; }}
    QDockWidget::close-button:hover {{ background: {danger_soft}; }}
    QDockWidget::close-button:pressed {{ background: {danger_strong}; }}
    QDockWidget > QWidget {{ background: {p.panel}; }}
    QWidget#dockHeader {{ background: {p.panel}; border-bottom: 1px solid {p.divider};
                          min-height: {head - 1}px; max-height: {head - 1}px; }}
    QLabel#dockTitle {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt; font-weight: 600;
                        padding-left: {SPACE['xs']}px; }}
    QToolButton#dockButton, QToolButton#dockClose {{ background: transparent; border: none;
        border-radius: {r_sm}px; padding: 0; margin: 0; min-width: 22px; max-width: 22px;
        min-height: 22px; max-height: 22px; }}
    QToolButton#dockButton:hover {{ background: {p.hover}; }}
    QToolButton#dockButton:pressed {{ background: {p.pressed}; }}
    QToolButton#dockClose:hover {{ background: {danger_soft}; }}
    QToolButton#dockClose:pressed {{ background: {danger_strong}; }}

    /* ------------------------------------------------- panel tabs (dock groups, bottom panel, dialogs)
       Text on a shared strip; the active tab has a 2 px accent underline that sits on the strip's
       divider.  Hover only brightens the text: no boxes, nothing moves. */
    QTabWidget::pane {{ border: none; border-top: 1px solid {p.divider}; background: {p.panel}; }}
    QTabWidget::tab-bar {{ left: {SPACE['xs']}px; }}
    QTabBar {{ qproperty-drawBase: 0; background: {p.panel}; }}
    QTabBar::tab {{ background: transparent; color: {p.text_secondary}; padding: {SPACE['sm']}px {SPACE['lg']}px;
                    margin: 0; border: none; border-bottom: 2px solid transparent; min-height: 16px; }}
    QTabBar::tab:hover {{ color: {p.text}; }}
    QTabBar::tab:selected {{ color: {p.text}; border-bottom-color: {p.accent}; }}
    QTabBar::tab:disabled {{ color: {p.text_muted}; }}
    QTabBar::scroller {{ width: 22px; }}
    QTabBar QToolButton {{ background: {p.panel}; border: none; border-radius: {r_sm}px; }}
    QTabBar QToolButton:hover {{ background: {p.hover}; }}
    QTabBar::tear {{ width: 0; border: none; }}
    /* the strips Qt makes for tabbed docks: the same height as the editor's tab strip, so the
       lines under the three top strips (left, centre, right) run as one */
    QMainWindow > QTabBar {{ background: {p.panel}; border-bottom: 1px solid {p.divider};
                             font-weight: 500; }}
    QMainWindow > QTabBar::tab {{ padding: 0 {SPACE['md'] + 1}px; height: {head - 2}px; margin: 0 1px; }}
    /* the inset before the first dock tab: Qt does not count a tab's own margin when it fits the
       label, so a margin here elided "Project" to "Proj…"; the strip's left padding does not */
    QMainWindow > QTabBar {{ padding-left: {SPACE['sm']}px; }}

    /* editor tabs: painted by tabs.ModernTabBar (surfaces, accent line, icon, text).  These rules
       give the geometry and the picture Qt uses while a tab is dragged. */
    QTabBar#editorTabs {{ background: {p.panel}; border: none; }}
    QTabBar#editorTabs::tab {{ background: {p.panel}; color: {p.text_secondary}; border: none;
                               padding: 0 {SPACE['sm']}px 0 {SPACE['lg']}px; height: {tab}px; margin: 0;
                               min-width: 72px; max-width: 260px; }}
    QTabBar#editorTabs::tab:selected {{ background: {p.editor}; color: {p.text}; }}
    QTabBar#editorTabs QToolButton {{ background: {p.panel}; }}
    QToolButton#tabListButton {{ background: transparent; border-radius: {r_sm}px; margin: 0 {SPACE['sm']}px;
                                 padding: 3px; }}
    QToolButton#tabListButton:hover {{ background: {p.hover}; }}
    QToolButton#tabListButton:pressed {{ background: {p.pressed}; }}
    QToolButton#tabListButton::menu-indicator {{ image: none; width: 0; }}

    /* Integrated editor Find / Replace. The bar is a quiet editor tool row, not
       a dialog: one surface, one divider, and toggle buttons with reserved
       borders so their checked/hover states never move the text. */
    QFrame#findBar {{ background: {p.panel}; border: none;
                      border-bottom: 1px solid {p.divider}; }}
    QFrame#findBar QLineEdit {{ background: {p.editor}; min-height: 26px;
                               padding: 0 {SPACE['md']}px; }}
    QFrame#findBar QLineEdit[error="true"] {{ border-color: {p.error}; }}
    QFrame#findBar QWidget#findReplaceRow, QFrame#findBar QWidget#findTools {{ background: transparent; }}
    QLabel#findStatus {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt;
                         padding: 0 {SPACE['xs']}px; }}
    QLabel#findStatus[state="error"] {{ color: {p.error}; }}
    QToolButton#findOption {{ background: transparent; color: {p.text_secondary};
                              border: 1px solid transparent; border-radius: {r_sm}px;
                              min-height: 22px; max-height: 24px; padding: 0 {SPACE['xs']}px;
                              font-weight: 600; }}
    QToolButton#findOption:hover {{ background: {p.hover}; color: {p.text}; }}
    QToolButton#findOption:checked {{ background: {accent_soft}; color: {p.accent};
                                      border-color: {alpha(p.accent, 0.45)}; }}
    QToolButton#findOption:pressed {{ background: {p.pressed}; }}
    QToolButton#findOption[focusVisible="true"]:focus {{ border-color: {p.focus}; }}
    QFrame#findBar QPushButton[compact="true"] {{ min-height: 24px; padding-top: 2px;
                                                 padding-bottom: 2px; }}

    /* Project-wide Find in Files: the same quiet tool-row language as the editor bar,
       with filters laid out as compact fields rather than a stack of nested boxes. */
    QWidget#searchPanel {{ background: {p.panel}; }}
    QWidget#searchControls {{ background: {p.panel}; border-bottom: 1px solid {p.divider}; }}
    QWidget#searchControls QLineEdit {{ min-height: 26px; }}
    QWidget#searchControls QComboBox {{ min-height: 26px; }}
    QWidget#searchControls QPushButton[compact="true"] {{ min-height: 26px; }}
    QWidget#searchReplaceRow {{ background: transparent; }}
    QLabel#searchStatus {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt;
                           padding: {SPACE['xxs']}px 0; }}
    QTreeWidget#searchResults {{ background: {p.panel}; }}
    QDialog#replacePreview {{ background: {p.panel}; }}
    QFrame#replaceDiff QLabel {{ color: {p.text_muted}; font-size: {TYPE['small']}pt;
                                 font-weight: 500; }}
    QFrame#replaceDiff QPlainTextEdit {{ background: {p.editor}; border: 1px solid {p.divider};
                                         border-radius: {r_md}px; padding: {SPACE['sm']}px; }}
    QTabWidget#editorTabWidget::pane {{ border: none; }}   /* the tab strip draws the line itself */
    QWidget#tabCorner {{ background: {p.panel}; border-bottom: 1px solid {p.divider}; }}
    QTabWidget::right-corner {{ background: {p.panel}; }}

    /* --------------------------------------------------------------- tool bar
       A 40 px chrome band.  Buttons are flat until hovered; the hover surface is inset (margin) so
       it never touches a neighbour or a separator.  Groups are separated by space and a short
       divider; execution control is one segmented strip (QFrame#execStrip). */
    QToolBar {{ background: {p.chrome}; border: none; border-bottom: 1px solid {p.divider};
                spacing: 2px; padding: 0 {SPACE['md']}px; min-height: {SIZE['toolbar_h'] - 1}px; }}
    QToolBar::separator {{ background: {p.divider}; width: 1px; margin: 11px {SPACE['md']}px; }}
    QToolBar::handle {{ width: 0; image: none; }}
    QToolButton {{ background: transparent; color: {p.text}; border: none; border-radius: {r_md}px;
                   padding: {SPACE['xs']}px {SPACE['sm']}px; }}
    QToolBar QToolButton {{ margin: 0; padding: 0 {SPACE['sm']}px; min-height: {tb_btn}px;
                            max-height: {tb_btn}px; min-width: {tb_btn - 2 * SPACE['sm']}px; }}
    QToolButton:hover {{ background: {p.hover}; }}
    QToolButton:pressed {{ background: {p.pressed}; }}
    QToolButton:checked {{ background: {accent_soft}; color: {p.accent}; }}
    QToolButton:disabled {{ color: {p.text_muted}; }}
    QToolButton[focusVisible="true"]:focus {{ background: {p.hover}; }}
    QToolBar QToolButton[labelled="true"] {{ font-weight: 500; padding: 0 {SPACE['md'] + 2}px 0 {SPACE['md']}px; }}
    {hue_rules}
    QToolBar QToolButton[primary="true"] {{ background: {alpha(p.act_debug, 0.13 if t.dark else 0.11)};
                                            color: {p.text}; }}
    QToolBar QToolButton[primary="true"]:hover {{ background: {alpha(p.act_debug, 0.21 if t.dark else 0.18)}; }}
    QToolBar QToolButton[primary="true"]:pressed {{ background: {alpha(p.act_debug, 0.28 if t.dark else 0.25)}; }}
    QToolBar QToolButton[primary="true"]:disabled {{ background: transparent; color: {p.text_muted}; }}
    QToolBar QToolButton[state="active"] {{ background: {danger_soft}; color: {p.text}; }}
    QToolBar QToolButton[state="active"]:hover {{ background: {danger_strong}; }}
    QFrame#execStrip {{ background: {p.panel}; border: 1px solid {p.divider}; border-radius: {r_md + 1}px; }}
    QFrame#execStrip QToolButton {{ min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px;
                                   padding: 0; margin: 0; border-radius: {r_sm + 1}px; }}
    QWidget#toolbarRight {{ background: transparent; }}
    QLabel#toolbarCaption {{ color: {p.text_muted}; font-size: {TYPE['small']}pt; padding-right: 2px; }}
    QComboBox#targetCombo {{ background: transparent; border-color: transparent; font-weight: 500;
                             padding-left: {SPACE['md']}px; padding-right: 2px; }}
    QComboBox#targetCombo::drop-down {{ width: 20px; }}
    QComboBox#targetCombo:hover {{ background: {p.hover}; border-color: transparent; }}
    QComboBox#targetCombo:on, QComboBox#targetCombo[focusVisible="true"]:focus {{ border-color: {p.border}; }}
    QComboBox#targetCombo:disabled {{ background: transparent; border-color: transparent; }}
    QToolButton[popupMode="1"], QToolButton[popupMode="2"] {{ padding-right: 18px; }}
    QToolButton::menu-indicator {{ image: url({g['down']}); subcontrol-origin: padding;
                                   subcontrol-position: right center; width: 12px; height: 12px; right: 3px; }}
    QToolButton::menu-button {{ border: none; width: 16px; }}
    QToolButton[iconOnly="true"] {{ margin: {SPACE['xxs']}px; padding: {SPACE['xs'] - 1}px;
        border: 1px solid transparent; border-radius: {r_sm}px; }}
    QToolButton[iconOnly="true"][focusVisible="true"]:focus {{ border-color: {p.focus}; }}
    QToolButton[overflow="true"]::menu-indicator {{ image: none; width: 0; height: 0; }}

    /* ------------------------------------------------------------------ menus
       One flat surface; items are inset selection surfaces.  A 30 px gutter on the left holds the
       icon or the check (centred in it), shortcuts align on the right. */
    QMenuBar {{ background: {p.chrome}; color: {p.text_secondary}; padding: {SPACE['xs']}px {SPACE['sm']}px 0 {SPACE['sm']}px;
                border: none; }}
    QMenuBar::item {{ background: transparent; padding: {SPACE['xs']}px {SPACE['md'] + 1}px;
                      border-radius: {r_sm + 1}px; }}
    QMenuBar::item:selected {{ background: {menubar_hover}; color: {p.text}; }}
    QMenuBar::item:pressed {{ background: {menubar_open}; color: {p.text}; }}
    QMenu {{ background: {p.elevated}; color: {p.text}; border: 1px solid {p.border}; border-radius: {r_lg}px;
             padding: {SPACE['xs']}px; }}
    QMenu::item {{ background: transparent; padding: {SPACE['sm'] - 1}px {SPACE['xxl']}px {SPACE['sm'] - 1}px 30px;
                   border-radius: {r_sm + 1}px; margin: 0; }}
    QMenu::item:selected {{ background: {menu_hover}; color: {p.text}; }}
    QMenu::item:selected:disabled {{ background: transparent; color: {p.text_muted}; }}
    QMenu::item:disabled {{ color: {p.text_muted}; }}
    QMenu::icon {{ padding-left: 8px; }}
    QMenu::separator {{ height: 1px; background: {p.divider}; margin: {SPACE['xs']}px {SPACE['sm']}px; }}
    QMenu::indicator {{ width: 16px; height: 16px; padding-left: 4px; background: transparent; }}
    QMenu::indicator:checked {{ image: url({g['menu_check']}); }}
    QMenu::indicator:checked:disabled {{ image: url({g['menu_check_disabled']}); }}
    QMenu::indicator:unchecked {{ image: none; }}
    QLabel#menuSection {{ color: {p.text_muted}; font-size: {TYPE['caption']}pt; font-weight: 600;
                          padding: {SPACE['xs']}px {SPACE['sm']}px 2px 30px; background: transparent; }}
    QMenu::right-arrow {{ image: url({g['right']}); width: 12px; height: 12px; padding-right: {SPACE['sm']}px; }}

    /* ---------------------------------------------------------------- buttons
       Variants: neutral (default look), primary (property primary=true: the dialog's main action),
       flat, danger (property variant=danger: destructive), icon-only (QToolButton). */
    QPushButton {{ background: {btn_bg}; color: {p.text}; border: 1px solid {p.border}; border-radius: {r_md}px;
                   padding: {m['pad_v'] + 1}px {SPACE['lg'] + 2}px; min-height: {btn_inner}px; min-width: 64px;
                   font-weight: 500; }}
    QPushButton:hover {{ background: {btn_hover}; border-color: {input_hover}; }}
    QPushButton:pressed {{ background: {btn_pressed}; }}
    QPushButton[focusVisible="true"]:focus {{ border-color: {p.focus}; }}
    QPushButton:checked {{ background: {accent_soft}; border-color: {p.accent}; color: {p.text}; }}
    QPushButton#primary, QPushButton[primary="true"] {{
        background: {p.accent_fill}; color: {p.text_on_accent}; border-color: {p.accent_fill}; font-weight: 600; }}
    QPushButton#primary:hover, QPushButton[primary="true"]:hover {{
        background: {p.accent_fill_hover}; border-color: {p.accent_fill_hover}; }}
    QPushButton#primary:pressed, QPushButton[primary="true"]:pressed {{
        background: {mix(p.accent_fill, "#000000", 0.12)}; border-color: {mix(p.accent_fill, "#000000", 0.12)}; }}
    QPushButton#primary[focusVisible="true"]:focus, QPushButton[primary="true"][focusVisible="true"]:focus {{ border-color: {p.text}; }}
    QPushButton[variant="danger"] {{ color: {p.error}; }}
    QPushButton[variant="danger"]:hover {{ background: {danger_soft}; border-color: {alpha(p.error, 0.6)}; }}
    QPushButton[variant="danger"]:pressed {{ background: {danger_strong}; }}
    QPushButton:disabled, QPushButton#primary:disabled, QPushButton[primary="true"]:disabled {{
        background: {p.panel}; color: {p.text_muted}; border-color: {p.divider}; }}
    QPushButton[compact="true"] {{ min-width: 0; padding-left: {SPACE['md'] + 2}px;
        padding-right: {SPACE['md'] + 2}px; }}
    QPushButton[flat="true"], QPushButton:flat {{ background: transparent; border-color: transparent; }}
    QPushButton[flat="true"]:hover, QPushButton:flat:hover {{ background: {p.hover}; }}
    QPushButton[flat="true"]:pressed, QPushButton:flat:pressed {{ background: {p.pressed}; }}
    QPushButton[flat="true"][focusVisible="true"]:focus {{ border-color: {p.focus}; }}
    QPushButton[danger="true"] {{ color: {p.error}; }}
    QPushButton[link="true"] {{ background: transparent; border: none; color: {p.accent}; padding: 0;
                                min-width: 0; min-height: 0; font-weight: 500; }}
    QPushButton[link="true"]:hover {{ color: {p.accent_hover}; text-decoration: underline; }}

    /* ----------------------------------------------------------------- inputs
       Height and padding come from the font (control_metrics): text never touches the border,
       and controls in one row line up. */
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit#input, QTextEdit#input {{
        background: {p.input}; color: {p.text}; border: 1px solid {p.border}; border-radius: {r_md}px;
        padding: {m['pad_v']}px {m['pad_h']}px; min-height: {ctl_inner}px;
        selection-background-color: {accent_softer}; selection-color: {p.text}; }}
    QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {input_hover}; }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:editable:focus,
    QComboBox[focusVisible="true"]:focus, QComboBox:on,
    QPlainTextEdit#input:focus {{ border-color: {p.focus}; }}
    QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
        color: {p.text_muted}; background: {p.panel}; border-color: {p.divider}; }}
    QLineEdit[error="true"], QComboBox[error="true"], QSpinBox[error="true"] {{ border-color: {p.error}; }}
    QLineEdit[search="true"] {{ border-radius: {r_md}px; }}

    /* combo box: a 26 px arrow area with a centred chevron; text keeps its left padding.  Qt
       already takes the drop-down width out of the text field, so the right padding is only the
       gap before the chevron: reserving the arrow here too would clip short labels. */
    QComboBox {{ padding-right: {SPACE['xs']}px; }}
    QComboBox:editable {{ padding-right: {SPACE['xs']}px; }}
    QComboBox::drop-down {{ subcontrol-origin: border; subcontrol-position: top right; width: 26px;
                            border: none; background: transparent; border-top-right-radius: {r_md}px;
                            border-bottom-right-radius: {r_md}px; }}
    QComboBox::down-arrow {{ image: url({g['down']}); width: 14px; height: 14px; }}
    QComboBox::down-arrow:hover, QComboBox::down-arrow:on {{ image: url({g['down_hover']}); }}
    QComboBox::down-arrow:disabled {{ image: url({g['down_disabled']}); }}
    /* the dropdown: a list below the field (combobox-popup: 0, so no scroll-arrow strips), on an
       elevated, rounded popup (widgets.PopupFrame masks its corners).  Items are painted by
       widgets.ComboPopupDelegate: inset hover surface, check on the current value. */
    QComboBox {{ combobox-popup: 0; }}
    QComboBox QAbstractItemView {{ background: {p.elevated}; color: {p.text}; border: none; outline: 0;
        padding: 0; margin: 0; selection-background-color: transparent; selection-color: {p.text};
        show-decoration-selected: 0; }}
    QComboBox QAbstractItemView QScrollBar:vertical {{ background: transparent; margin: 0 2px 0 0; }}

    /* spin boxes: two stacked buttons inside the field, chevrons centred, own hover/pressed.
       The value is edited by an inner QLineEdit: it must not get the text-field box itself, only
       the field's left padding, so the number never touches the border. */
    QSpinBox, QDoubleSpinBox {{ padding-right: 26px; }}
    QAbstractSpinBox > QLineEdit {{ border: none; background: transparent; margin: 0; min-height: 0;
        border-radius: 0; padding: 0; }}
    QComboBox > QLineEdit {{ border: none; background: transparent; padding: 0; margin: 0; min-height: 0;
        border-radius: 0; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right;
        width: 20px; border: none; background: transparent; margin: 3px 3px 1px 0;
        border-top-right-radius: {r_sm}px; }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border;
        subcontrol-position: bottom right; width: 20px; border: none; background: transparent;
        margin: 1px 3px 3px 0; border-bottom-right-radius: {r_sm}px; }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover,
    QDoubleSpinBox::down-button:hover {{ background: {step_hover}; }}
    QSpinBox::up-button:pressed, QSpinBox::down-button:pressed, QDoubleSpinBox::up-button:pressed,
    QDoubleSpinBox::down-button:pressed {{ background: {step_pressed}; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({g['up']}); width: 11px; height: 11px; }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({g['down']}); width: 11px; height: 11px; }}
    QSpinBox::up-arrow:hover, QDoubleSpinBox::up-arrow:hover {{ image: url({g['up_hover']}); }}
    QSpinBox::down-arrow:hover, QDoubleSpinBox::down-arrow:hover {{ image: url({g['down_hover']}); }}
    QSpinBox::up-arrow:disabled, QSpinBox::up-arrow:off, QDoubleSpinBox::up-arrow:disabled,
    QDoubleSpinBox::up-arrow:off {{ image: url({g['up_disabled']}); }}
    QSpinBox::down-arrow:disabled, QSpinBox::down-arrow:off, QDoubleSpinBox::down-arrow:disabled,
    QDoubleSpinBox::down-arrow:off {{ image: url({g['down_disabled']}); }}

    /* check boxes and radios: the whole indicator is one image (box + mark drawn together) */
    QCheckBox, QRadioButton {{ spacing: {SPACE['md']}px; color: {p.text}; background: transparent; }}
    QCheckBox:disabled, QRadioButton:disabled {{ color: {p.text_muted}; }}
    QCheckBox::indicator, QRadioButton::indicator, QTreeView::indicator, QListView::indicator,
    QTableView::indicator, QGroupBox::indicator {{ width: 16px; height: 16px; border: none; background: transparent; }}
    QCheckBox::indicator:unchecked, QTreeView::indicator:unchecked, QListView::indicator:unchecked,
    QTableView::indicator:unchecked, QGroupBox::indicator:unchecked {{ image: url({g['box']}); }}
    QCheckBox::indicator:unchecked:hover, QCheckBox[focusVisible="true"]::indicator:unchecked:focus,
    QGroupBox::indicator:unchecked:hover {{ image: url({g['box_hover']}); }}
    QCheckBox::indicator:checked, QTreeView::indicator:checked, QListView::indicator:checked,
    QTableView::indicator:checked, QGroupBox::indicator:checked {{ image: url({g['box_checked']}); }}
    QCheckBox::indicator:checked:hover, QCheckBox[focusVisible="true"]::indicator:checked:focus {{ image: url({g['box_checked_hover']}); }}
    QCheckBox::indicator:indeterminate, QTreeView::indicator:indeterminate {{ image: url({g['box_partial']}); }}
    QCheckBox::indicator:unchecked:disabled {{ image: url({g['box_disabled']}); }}
    QCheckBox::indicator:checked:disabled {{ image: url({g['box_checked_disabled']}); }}
    QRadioButton::indicator {{ image: url({g['radio']}); }}
    QRadioButton::indicator:unchecked:hover, QRadioButton[focusVisible="true"]::indicator:unchecked:focus {{
        image: url({g['radio_hover']}); }}
    QRadioButton::indicator:checked {{ image: url({g['radio_checked']}); }}
    QRadioButton::indicator:unchecked:disabled {{ image: url({g['radio_disabled']}); }}
    QRadioButton::indicator:checked:disabled {{ image: url({g['radio_checked_disabled']}); }}

    QSlider::groove:horizontal {{ height: 4px; background: {p.divider}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {p.accent_fill}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
                                  background: {p.text}; border: 2px solid {p.accent}; }}

    QGroupBox {{ border: 1px solid {p.divider}; border-radius: {r_lg}px; margin-top: {SPACE['xl']}px;
                 padding: {SPACE['lg']}px {SPACE['md']}px {SPACE['md']}px {SPACE['md']}px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: {SPACE['md']}px; padding: 0 {SPACE['xs']}px;
                        color: {p.text_secondary}; font-weight: 600; }}

    /* -------------------------------------------------------------- item views
       Flat rows: hover and selection paint one continuous surface across the row
       (show-decoration-selected), items have no border and no radius, no focus rect. */
    QAbstractItemView {{ background: {p.panel}; color: {p.text}; border: none; outline: 0;
                         selection-background-color: {p.selected}; selection-color: {p.text};
                         alternate-background-color: {p.alt_row}; }}
    QTreeView, QTreeWidget, QTableView, QTableWidget, QListView, QListWidget {{
        background: {p.panel}; border: none; outline: 0; show-decoration-selected: 1;
        gridline-color: {p.divider}; }}
    QTreeView::item, QTableView::item, QListView::item {{ border: none; padding: 0 {SPACE['sm']}px; }}
    QTreeView::item:hover, QTableView::item:hover, QListView::item:hover {{ background: {p.hover}; }}
    QTreeView::item:selected, QTableView::item:selected, QListView::item:selected {{
        background: {p.selected_inactive}; color: {p.text}; }}
    QTreeView::item:selected:active, QTableView::item:selected:active, QListView::item:selected:active {{
        background: {p.selected}; }}
    QTreeView::branch {{ background: transparent; }}
    QTreeView::branch:hover {{ background: {p.hover}; }}
    QTreeView::branch:selected {{ background: {p.selected_inactive}; }}
    QTreeView::branch:selected:active {{ background: {p.selected}; }}
    QTreeView::branch:has-children:!has-siblings:closed,
    QTreeView::branch:closed:has-children:has-siblings {{ image: url({g['branch_closed']}); }}
    QTreeView::branch:open:has-children:!has-siblings,
    QTreeView::branch:open:has-children:has-siblings {{ image: url({g['branch_open']}); }}
    QHeaderView {{ background: {p.panel}; border: none; }}
    QHeaderView::section {{ background: {p.panel}; color: {p.text_muted}; border: none;
                            border-bottom: 1px solid {p.divider}; padding: {SPACE['xs']}px {SPACE['sm']}px;
                            font-size: {TYPE['small']}pt; font-weight: 500; }}
    QHeaderView::section:hover {{ color: {p.text_secondary}; }}
    QTableCornerButton::section {{ background: {p.panel}; border: none; }}
    QTreeView#projectTree {{ background: {p.panel}; }}
    /* inline cell editors fill the cell exactly: no radius, no extra padding, no jump */
    QAbstractItemView QLineEdit#cellEditor, QAbstractItemView QLineEdit {{ border-radius: 0; padding: 0 4px;
        min-height: 0; border: 1px solid {p.focus}; background: {p.input}; }}

    QPlainTextEdit, QTextEdit, QTextBrowser {{ border: none; background: {p.editor}; color: {p.text};
        selection-background-color: {accent_softer}; selection-color: {p.text}; }}

    /* ------------------------------------------------------------- scrollbars */
    QScrollBar:vertical {{ background: transparent; width: {SIZE['scrollbar']}px; margin: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: {SIZE['scrollbar']}px; margin: 0; }}
    QScrollBar::handle {{ background: {handle}; border-radius: {(SIZE['scrollbar'] - 4) // 2}px;
                          min-height: 28px; min-width: 28px; margin: 2px; }}
    QScrollBar::handle:hover, QScrollBar::handle:pressed {{ background: {handle_hover}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QAbstractScrollArea::corner {{ background: transparent; }}
    QScrollArea {{ background: transparent; border: none; }}

    /* --------------------------------------------------------------- progress */
    QProgressBar {{ background: {p.divider}; border: none; border-radius: {r_sm}px; text-align: center;
                    color: {p.text}; font-size: {TYPE['small']}pt; min-height: 14px; }}
    QProgressBar::chunk {{ background: {p.accent_fill}; border-radius: {r_sm}px; }}
    QProgressBar[state="ok"]::chunk {{ background: {p.success}; }}
    QProgressBar[danger="true"]::chunk {{ background: {p.error}; }}
    QProgressBar[slim="true"] {{ min-height: 4px; max-height: 4px; border-radius: 2px; }}

    /* ------------------------------------------------------------- status bar */
    QStatusBar {{ background: {p.chrome}; color: {p.text_secondary}; border-top: 1px solid {p.divider};
                  font-size: {TYPE['small']}pt; min-height: {SIZE['statusbar_h'] - 1}px;
                  max-height: {SIZE['statusbar_h'] - 1}px; }}
    QStatusBar::item {{ border: none; }}
    QStatusBar QLabel {{ color: {p.text_secondary}; padding: 0 {SPACE['sm']}px; }}
    QStatusBar QLabel#targetLabel {{ color: {p.text}; font-weight: 500; }}
    QStatusBar QLabel[state="ok"] {{ color: {p.success}; }}
    QStatusBar QLabel[state="warning"] {{ color: {p.warning}; }}
    QStatusBar QLabel[state="error"] {{ color: {p.error}; }}
    QStatusBar QLabel[state="active"] {{ color: {p.accent}; }}
    QStatusBar QFrame#statusSep {{ background: {p.divider}; max-width: 1px; min-width: 1px; margin: 6px 2px; }}

    /* --------------------------------------------------------- transient popups */
    QToolTip {{ background: {p.elevated}; color: {p.text}; border: 1px solid {p.border}; border-radius: {r_md}px;
                padding: {SPACE['xs']}px {SPACE['md']}px; font-size: {TYPE['body']}pt; }}
    QFrame#hoverCard, QFrame#signatureHint {{ background: {p.elevated}; border: 1px solid {p.border};
                                              border-radius: {r_lg}px; }}
    QLabel#hoverText {{ color: {p.text}; background: transparent; }}
    QFrame#completionPopup {{ background: {p.elevated}; border: 1px solid {p.border}; border-radius: {r_lg}px; }}
    QListWidget#completionList {{ background: transparent; border: none; padding: {SPACE['xs']}px; }}
    QListWidget#completionList::item {{ padding: 0 {SPACE['sm']}px; min-height: 22px; border-radius: {r_sm}px; }}
    QListWidget#completionList::item:hover {{ background: {p.hover}; }}
    QListWidget#completionList::item:selected {{ background: {p.pressed if t.dark else p.selected}; }}
    QLabel#completionDetails {{ background: transparent; color: {p.text_secondary};
                                border-top: 1px solid {p.divider}; padding: {SPACE['sm']}px {SPACE['md']}px; }}

    /* ------------------------------------------------------------ empty states */
    QWidget#emptyStateBox {{ background: transparent; }}
    QLabel#emptyTitle {{ color: {p.text}; font-weight: 600; }}
    QLabel#emptyText {{ color: {p.text_secondary}; }}
    QLabel#emptyState {{ color: {p.text_secondary}; padding: {SPACE['xxl']}px; }}

    /* ------------------------------------------------------- compact panel bars */
    QWidget#panelBar {{ background: {p.panel}; border-bottom: 1px solid {p.divider}; }}
    QWidget#panelBar QLineEdit, QWidget#panelBar QComboBox, QWidget#panelBar QSpinBox,
    QWidget#panelBar QDoubleSpinBox, QWidget#panelBar QPushButton {{ min-height: {SIZE['control_h_sm'] - 8}px;
        padding-top: 2px; padding-bottom: 2px; }}
    QWidget#panelBar QToolButton {{ padding: 3px; border-radius: {r_sm + 1}px; }}

    /* build panel header */
    QWidget#buildHeader {{ background: {p.panel}; border-bottom: 1px solid {p.divider}; }}
    QLabel#buildSummary {{ color: {p.text}; }}
    QLabel#buildSummary[state="ok"] {{ color: {p.text}; }}
    QLabel#buildSummary[state="error"] {{ color: {p.error}; }}
    QLabel#buildFacts {{ color: {p.text_secondary}; font-family: {mono}; font-size: {TYPE['small']}pt; }}

    /* --------------------------------------------------------------- start page */
    QWidget#startPage, QWidget#startCanvas, QScrollArea#startScroll {{ background: {p.editor}; }}
    QLabel#bannerTitle {{ font-size: {TYPE['display']}pt; font-weight: 600; color: {p.text}; }}
    QLabel#bannerSub {{ color: {p.text_secondary}; font-size: {TYPE['body'] + 1}pt; }}
    QLabel#bannerChip, QLabel#chip {{ background: {accent_soft}; color: {p.accent}; border-radius: {r_sm}px;
                                       padding: 1px {SPACE['sm']}px; font-size: {TYPE['small']}pt; font-weight: 600; }}
    QFrame#pillOk, QFrame#pillMissing, QFrame#pillChecking {{ background: {p.panel};
                                         border: 1px solid {p.divider}; border-radius: {r_md}px; }}
    QFrame#pillOk QLabel {{ color: {p.text}; font-weight: 500; }}
    QFrame#pillMissing QLabel, QFrame#pillChecking QLabel {{ color: {p.text_secondary}; font-weight: 500; }}
    QFrame#pillOk:hover, QFrame#pillMissing:hover, QFrame#pillChecking:hover {{ border-color: {p.border};
                                                                                background: {p.hover}; }}
    QLabel#sectionTitle {{ font-size: {TYPE['small']}pt; font-weight: 600; color: {p.text_secondary};
                           padding: {SPACE['xxs']}px 0 {SPACE['sm']}px 0; }}
    QFrame#actionCard, QFrame#recentCard {{ background: {p.panel}; border: 1px solid {p.divider};
                                            border-radius: {r_lg}px; }}
    QFrame#actionCard:hover, QFrame#recentCard:hover {{ background: {p.hover}; border-color: {p.border}; }}
    QFrame#actionCard[focusVisible="true"]:focus, QFrame#recentCard[focusVisible="true"]:focus {{ border-color: {p.focus}; }}
    QLabel#cardIcon {{ background: {accent_soft}; border-radius: {r_md}px; }}
    QLabel#cardTitle {{ font-weight: 600; color: {p.text}; }}
    QLabel#cardSub {{ color: {p.text_secondary}; }}
    QLabel#cardMissing {{ color: {p.error}; }}
    QLabel#cardNote {{ color: {p.text_muted}; font-size: {TYPE['small']}pt; }}
    QLabel#cardNote[blocked="true"] {{ color: {p.warning}; font-weight: 600; }}
    QFrame#actionCard[blocked="true"] {{ border-style: dashed; }}
    QFrame#recentCard[missing="true"] {{ background: transparent; border-style: dashed; }}
    QFrame#recentCard[missing="true"] QLabel#cardTitle {{ color: {p.text_secondary}; }}
    QToolButton#cardRemove {{ color: {p.text_muted}; border-radius: {r_sm}px; padding: 2px 6px; }}
    QToolButton#cardRemove:hover {{ color: {p.error}; background: {danger_soft}; }}
    QToolButton#cardRemove:pressed {{ background: {danger_strong}; }}
    QWidget#recentHolder, QScrollArea#recentScroll {{ background: transparent; }}

    /* -------------------------------------------- status chips (widgets.StatusChip) */
    QFrame#statusChip {{ border: none; border-radius: {r_md}px; }}
    QLabel#statusChipText {{ font-size: {TYPE['small']}pt; font-weight: 600; background: transparent; }}
    {chip_rules}
    QLabel#reqBadge {{ color: {p.text_secondary}; border: 1px solid {p.divider}; border-radius: {r_sm}px;
                       padding: 0 {SPACE['sm']}px; font-size: {TYPE['small']}pt; }}
    QLabel#reqBadge[required="true"] {{ color: {p.accent}; border-color: {alpha(p.accent, 0.45)}; }}

    /* ------------------------------------------------ Tool Manager (tool_manager.py) */
    QScrollArea#toolScroll, QWidget#toolCanvas {{ background: transparent; }}
    QFrame#toolRow {{ background: {p.panel}; border: 1px solid {p.divider}; border-radius: {r_lg}px; }}
    QFrame#toolRow:hover {{ border-color: {p.border}; }}
    QFrame#toolRow[focusVisible="true"]:focus {{ border-color: {p.focus}; }}
    QFrame#toolRow[busy="true"] {{ border-color: {alpha(p.accent, 0.5)}; }}
    QLabel#toolIcon {{ background: {accent_soft}; border-radius: {r_md}px; }}
    QLabel#toolName {{ font-weight: 600; color: {p.text}; }}
    QLabel#toolDesc {{ color: {p.text_secondary}; }}
    QLabel#toolMeta {{ color: {p.text_secondary}; font-family: {mono}; font-size: {TYPE['small']}pt; }}
    QLabel#toolDetail {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt; }}
    QLabel#toolDetail[tone="error"] {{ color: {p.error}; }}
    QLabel#toolDetail[tone="warning"] {{ color: {p.warning}; }}
    QLabel#toolSummary {{ color: {p.text}; font-weight: 500; }}
    QLabel#toolFootnote {{ color: {p.text_muted}; font-size: {TYPE['small']}pt; }}

    /* ------------------------------------------- Preferences Center (preferences.py) */
    QWidget#prefSidebar {{ background: {p.panel}; border-right: 1px solid {p.divider}; }}
    QListWidget#prefCategories {{ background: transparent; border: none; outline: 0; }}
    QListWidget#prefCategories::item {{ border-radius: {r_md}px; padding: {SPACE['sm']}px {SPACE['md']}px;
                                        margin: 1px {SPACE['md']}px; color: {p.text}; }}
    QListWidget#prefCategories::item:hover {{ background: {raised_hover(p.panel, p.accent, t.dark)}; }}
    QListWidget#prefCategories::item:selected {{ background: {accent_soft}; color: {p.text}; }}
    QListWidget#prefCategories::item:disabled {{ color: {p.text_muted}; }}
    QScrollArea#prefScroll, QWidget#prefPage {{ background: transparent; }}
    QLabel#prefPageTitle {{ font-size: {TYPE['title'] + 2}pt; font-weight: 600; color: {p.text}; }}
    QLabel#prefPageSub {{ color: {p.text_secondary}; }}
    QLabel#prefSection {{ font-size: {TYPE['small']}pt; font-weight: 600; color: {p.text_secondary};
                          padding-top: {SPACE['md']}px; }}
    QFrame#prefRow {{ background: transparent; border: none; border-bottom: 1px solid {p.divider}; }}
    QFrame#prefRow[modified="true"] {{ border-left: 2px solid {p.accent}; }}
    QLabel#prefLabel {{ color: {p.text}; font-weight: 500; }}
    QLabel#prefDesc {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt; }}
    QLabel#prefNote {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt; }}
    QLabel#prefNote[tone="error"] {{ color: {p.error}; }}
    QLabel#prefNote[tone="warning"] {{ color: {p.warning}; }}
    QLabel#prefPreview {{ background: {p.editor}; color: {p.text}; border: 1px solid {p.divider};
                          border-radius: {r_md}px; padding: {SPACE['md']}px {SPACE['lg']}px; }}
    QLabel#prefMatches {{ color: {p.text_secondary}; font-size: {TYPE['small']}pt; }}
    QFrame#prefBanner {{ background: {alpha(p.warning, 0.12)}; border-radius: {r_md}px; }}
    QFrame#prefBanner QLabel {{ color: {p.text}; background: transparent; }}

    /* steppers: [−] value [+], three separate controls with a fixed gap; the value has no arrows */
    QWidget#stepper QSpinBox {{ padding-right: {m['pad_h']}px; }}
    QWidget#stepper QSpinBox::up-button, QWidget#stepper QSpinBox::down-button {{ width: 0px; margin: 0px;
        border: none; }}
    QWidget#stepper QSpinBox::up-arrow, QWidget#stepper QSpinBox::down-arrow {{ image: none; width: 0px;
        height: 0px; }}
    QToolButton#stepperButton {{ margin: 0; background: {p.input}; border: 1px solid {p.border};
        border-radius: {r_md}px; }}
    QToolButton#stepperButton:hover {{ background: {raised_hover(p.input, p.accent, t.dark)};
        border-color: {input_hover}; }}
    QToolButton#stepperButton:pressed {{ background: {accent_soft}; }}
    QToolButton#stepperButton:disabled {{ background: {p.panel}; border-color: {p.divider}; }}
    QToolButton#stepperButton[focusVisible="true"]:focus {{ border-color: {p.focus}; }}

    /* --------------------------------------------------------------- RTOS view */
    QFrame#rtosCard {{ background: {p.panel}; border: none; border-bottom: 1px solid {p.divider}; }}
    QLabel#rtosTick {{ font-size: {TYPE['display'] - 6}pt; font-weight: 500; color: {p.text};
                       font-family: {mono}; }}
    QLabel#rtosCaption {{ color: {p.text_muted}; font-size: {TYPE['caption']}pt; font-weight: 600; }}
    QLabel#rtosFact {{ color: {p.text}; }}
    QLabel#rtosHint {{ color: {p.text_secondary}; }}
    QWidget#rtosInfo, QWidget#rtosActions {{ background: {p.panel}; }}
    QLabel#rtosStatus {{ color: {p.text}; font-weight: 600; }}

    /* ----------------------------------------------------------- about dialog */
    QDialog#aboutDialog {{ background: {p.panel}; }}
    QLabel#aboutName {{ font-size: {TYPE['display'] - 4}pt; font-weight: 600; color: {p.text}; }}
    QLabel#aboutVersion {{ color: {p.text_secondary}; font-family: {mono}; font-size: {TYPE['small']}pt; }}
    QLabel#aboutTagline {{ color: {p.text_secondary}; }}
    QLabel#aboutBody {{ color: {p.text}; }}
    QFrame#aboutFacts {{ background: {p.editor}; border: 1px solid {p.divider}; border-radius: {r_lg}px; }}
    QFrame#aboutFacts QLabel {{ color: {p.text_secondary}; }}
    QFrame#aboutFacts QLabel[role="value"] {{ color: {p.text}; font-family: {mono}; font-size: {TYPE['small']}pt; }}
    QFrame#dialogFooter {{ background: {p.chrome}; border-top: 1px solid {p.divider}; }}

    /* ------------------------------------------------- message dialogs (message.ForgeMessage)
       badge + title + message + detail on the dialog surface, actions on a footer band */
    QDialog#forgeMessage {{ background: {p.elevated if t.dark else p.editor}; }}
    QLabel#messageTitle {{ color: {p.text}; font-size: {TYPE['title']}pt; font-weight: 600; }}
    QLabel#messageText {{ color: {p.text}; }}
    QLabel#messageDetail {{ color: {p.text_secondary}; }}
    QFrame#messageFooter {{ background: {p.panel if t.dark else p.panel}; border-top: 1px solid {p.divider}; }}
    QDialog#forgeMessage QPushButton {{ min-height: {btn_inner}px; }}
    """
