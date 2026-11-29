"""The ForgeM design system: every colour, size, spacing and font in one place.

Nothing in ``forgem.ui`` should hard-code a colour or a size.  Widgets read:

* **colours** from the active :class:`forgem.ui.themes.Theme` (``themes.current()``),
  whose values come from the palettes below (``DARK_PALETTE`` / ``LIGHT_PALETTE``);
* **geometry** from :data:`SPACE`, :data:`RADIUS` and :data:`SIZE`;
* **type** from :data:`TYPE` and the families chosen by :func:`ui_family` /
  :func:`code_family`.

The application style sheet (``themes.style_sheet``) is generated from these
tokens, so changing a value here changes every component that uses it.  See
``DESIGN.md`` for the rules (where borders and rounded corners are allowed,
interaction states, how to add a component).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- geometry
#: Spacing scale (px). Use these for margins, paddings and layout spacing.
SPACE = {"xxs": 2, "xs": 4, "sm": 6, "md": 8, "lg": 12, "xl": 16, "xxl": 24, "xxxl": 32}

#: Corner radii (px).  ``none`` for anything that sits next to a neighbour
#: (table rows, tree items, adjacent tabs, docked panels, toolbar strips).
RADIUS = {"none": 0, "sm": 4, "md": 6, "lg": 8, "xl": 12}

#: Component dimensions (px).
SIZE = {
    "control_h": 28,        # buttons, inputs, combo boxes
    "control_h_sm": 24,     # compact controls inside panels (analyzer, filters)
    "row_h": 24,            # tree/table rows
    "tab_h": 35,            # editor tab strip (dock headers and tab strips match it)
    "panel_tab_h": 35,      # dock / bottom-panel tab strips
    "dock_header_h": 35,    # title row of a panel that stands alone
    "toolbar_h": 40,
    "statusbar_h": 24,
    "toolbar_icon": 16,
    "panel_icon": 16,
    "menu_icon": 16,
    "close_button": 18,
    "scrollbar": 10,
    "splitter": 3,
    "focus_ring": 1,
}

# --------------------------------------------------------------------------- type
#: Font sizes in points, by role.  The UI is dense on purpose: an IDE shows a lot.
TYPE = {
    "body": 9.5,            # labels, menus, inputs, table values
    "small": 8.5,           # status bar, captions, table headers, hints
    "caption": 8.0,         # dock titles, section captions (bold, letter-spaced)
    "title": 11.5,          # dialog titles
    "heading": 14.0,        # start page section headings
    "display": 22.0,        # start page banner
    "code": 10.5,           # default editor size (the person can change it)
}
WEIGHT = {"regular": 400, "medium": 500, "semibold": 600, "bold": 700}

#: Preferred families, first one installed wins.  Inter and JetBrains Mono (both OFL) are
#: bundled in ``assets/fonts`` and registered by :func:`register_fonts`, so ForgeM looks the
#: same on Linux, Windows and macOS; the rest are fallbacks.
UI_FONTS = ["Inter", "Inter Variable", "Noto Sans", "Cantarell", "Segoe UI", "SF Pro Text",
            "Helvetica Neue", "Ubuntu", "DejaVu Sans", "Arial", "sans-serif"]
CODE_FONTS = ["JetBrains Mono", "Cascadia Code", "Cascadia Mono", "Source Code Pro", "Fira Code",
              "Noto Sans Mono", "Ubuntu Mono", "DejaVu Sans Mono", "Consolas", "Menlo", "monospace"]


def _first_installed(candidates: list[str]) -> str:
    try:
        from PySide6.QtGui import QFontDatabase
        # A family installed twice (system + bundled) is listed with its foundry: "JetBrains Mono [JB]".
        have = {f.split(" [")[0].lower() for f in QFontDatabase.families()}
    except Exception:                       # no QGuiApplication yet
        return candidates[0]
    for c in candidates:
        if c.lower() in have:
            return c
    return candidates[-1]


_cache: dict[str, str] = {}
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
_registered: list[str] = []


def register_fonts() -> list[str]:
    """Register the bundled fonts with Qt once (needs a QGuiApplication). Returns their families."""
    if _registered:
        return _registered
    try:
        from PySide6.QtGui import QFontDatabase, QGuiApplication
    except ImportError:
        return _registered
    if QGuiApplication.instance() is None:
        return _registered
    for name in sorted(os.listdir(FONT_DIR)) if os.path.isdir(FONT_DIR) else []:
        if name.lower().endswith((".ttf", ".otf")):
            fid = QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, name))
            if fid >= 0:
                for fam in QFontDatabase.applicationFontFamilies(fid):
                    if fam not in _registered:
                        _registered.append(fam)
    _cache.clear()
    return _registered


def ui_family() -> str:
    if "ui" not in _cache:
        _cache["ui"] = _first_installed(UI_FONTS)
    return _cache["ui"]


def code_family() -> str:
    if "code" not in _cache:
        _cache["code"] = _first_installed(CODE_FONTS)
    return _cache["code"]


def qss_family(primary: str, fallbacks: list[str]) -> str:
    """A CSS font-family list for style sheets."""
    names = [primary] + [f for f in fallbacks if f != primary]
    return ", ".join(f'"{n}"' if " " in n else n for n in names[:5])


# --------------------------------------------------------------------------- colour
@dataclass(frozen=True)
class Palette:
    """Semantic colour tokens.  Names say what a colour is *for*, never what it looks like."""

    # surfaces, darkest/lightest first
    editor: str           # code editor and data views that show content
    panel: str            # sidebars, docks, bottom panels
    chrome: str           # menu bar, toolbar, status bar, tab strips
    elevated: str         # menus, popups, hover cards, dialogs' raised areas
    input: str            # text fields, combo boxes
    alt_row: str          # alternate rows where a table really needs them
    # text
    text: str
    text_secondary: str
    text_muted: str
    text_on_accent: str
    # lines
    border: str           # around standalone controls (inputs, buttons, popups)
    divider: str          # between regions (panels, header bottom, status bar top)
    # interaction
    accent: str
    accent_hover: str
    hover: str            # row / button hover surface
    pressed: str
    selected: str         # selected row (focused view)
    selected_inactive: str
    focus: str            # keyboard focus ring
    # status
    success: str
    warning: str
    error: str
    info: str
    # brand (the logo only; not an interface accent)
    brand: str
    # editor
    gutter_fg: str
    gutter_fg_active: str
    current_line: str
    exec_line: str
    exec_marker: str
    breakpoint: str
    search_match: str
    bracket_match: str
    indent_guide: str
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
    # data series (analyzer lanes, charts) - distinct at a glance, same lightness
    series: tuple = field(default_factory=tuple)
    # RTOS task states
    state_running: str = ""
    state_ready: str = ""
    state_blocked: str = ""
    state_suspended: str = ""
    state_deleted: str = ""
    # a value that changed since the last halt (watch, registers, peripherals)
    changed: str = ""


DARK_PALETTE = Palette(
    # Graphite surfaces with almost no hue; the editor is the lightest region so it reads as
    # the centre of the window, chrome (menu, tool bar, status bar) is the darkest frame.
    editor="#1B1C1F", panel="#17181A", chrome="#121315", elevated="#232427", input="#131416",
    alt_row="#1A1B1E",
    text="#E6E4E1", text_secondary="#A3A09B", text_muted="#86837E", text_on_accent="#1A120C",
    border="#303136", divider="#25262A",
    # Ember: a desaturated forge copper, used sparingly (active tab line, focus, primary action).
    accent="#E0915A", accent_hover="#EBA373", hover="#202124", pressed="#2A2B2F",
    selected="#322B25", selected_inactive="#26272A", focus="#E0915A",
    success="#5CC27E", warning="#DDB045", error="#F2665C", info="#6CA9F0",
    brand="#F08A24",
    gutter_fg="#67655F", gutter_fg_active="#BAB7B1", current_line="#1F2023", exec_line="#2F2B1B",
    exec_marker="#E6B96F", breakpoint="#F2665C", search_match="#43392A", bracket_match="#34373E",
    indent_guide="#242528",
    keyword="#C8A2EC", type="#7CC6C2", preproc="#EBA3A3", string="#AACB8A", number="#E8BA72",
    comment="#8D8A84", function="#8FB6EC", register="#7CC6C2", directive="#C8A2EC", label="#E8BA72",
    series=("#7CB4F0", "#EBA3A3", "#AACB8A", "#E8BA72", "#C8A2EC", "#7CC6C2", "#F0A27A", "#94D4BE",
            "#B6C0F4", "#DCC58C"),
    state_running="#5CC27E", state_ready="#6CA9F0", state_blocked="#DDB045", state_suspended="#B89AE8",
    state_deleted="#86837E", changed="#F0B45E",
)

LIGHT_PALETTE = Palette(
    editor="#FFFFFF", panel="#F7F7F5", chrome="#EFEFEC", elevated="#FFFFFF", input="#FFFFFF",
    alt_row="#FAFAF8",
    text="#1D1C1A", text_secondary="#5D5A55", text_muted="#7E7A74", text_on_accent="#FFFFFF",
    border="#D6D4CF", divider="#E5E3DF",
    accent="#B0521C", accent_hover="#994515", hover="#EDECE9", pressed="#E3E1DD",
    selected="#F5E2D4", selected_inactive="#EBEAE7", focus="#B0521C",
    success="#1A7F37", warning="#8F6000", error="#C8242F", info="#0B65CF",
    brand="#D9731A",
    gutter_fg="#8E8A84", gutter_fg_active="#3B3935", current_line="#FAF8F5", exec_line="#FFF3C4",
    exec_marker="#A57E00", breakpoint="#C8242F", search_match="#FCE5AC", bracket_match="#EADFD3",
    indent_guide="#EEEDEA",
    keyword="#7F48C9", type="#0B6E79", preproc="#AE3473", string="#2F6E1A", number="#A0450C",
    comment="#69665F", function="#1F4FA0", register="#0B6E79", directive="#7F48C9", label="#A0450C",
    series=("#0B65CF", "#AE3473", "#1A7F37", "#8F6000", "#7F48C9", "#0B7B8B", "#C24E00", "#2E8B6E",
            "#4D5FD6", "#8A6D1F"),
    state_running="#1A7F37", state_ready="#0B65CF", state_blocked="#8F6000", state_suspended="#7F48C9",
    state_deleted="#7E7A74", changed="#B35900",
)


def mix(a: str, b: str, f: float) -> str:
    """Blend colour ``a`` towards ``b`` by ``f`` (0..1)."""
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(ca, cb))


def alpha(color: str, a: float) -> str:
    """``rgba(...)`` for style sheets."""
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {a:.3f})"


def contrast(fg: str, bg: str) -> float:
    """WCAG contrast ratio (used by the tests to keep text readable)."""
    def lum(c: str) -> float:
        c = c.lstrip("#")
        out = []
        for i in (0, 2, 4):
            v = int(c[i:i + 2], 16) / 255
            out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]
    la, lb = lum(fg), lum(bg)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
