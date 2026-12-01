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
    "minimap_w": 88,        # editor minimap
    "tab_h": 35,            # editor tab strip (dock headers and tab strips match it)
    "panel_tab_h": 35,      # dock / bottom-panel tab strips
    "dock_header_h": 35,    # title row of a panel that stands alone
    "toolbar_h": 40,
    "statusbar_h": 24,
    "toolbar_icon": 16,
    "panel_icon": 16,
    "menu_icon": 16,
    "tree_icon": 22,        # Project Explorer file and folder icons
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
    accent: str           # lines, links, focus, active tab: readable on every surface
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
    # brand (the logo and brand moments: start page, About; not an interface accent)
    brand: str
    # editor
    gutter_fg: str
    gutter_fg_active: str
    current_line: str
    exec_line: str
    exec_marker: str
    breakpoint: str
    search_match: str
    search_current: str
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
    # filled accent surfaces: the primary button, checked boxes, progress (label: text_on_accent)
    accent_fill: str = ""
    accent_fill_hover: str = ""
    # the brand's second colour (the cyan probe arm of the logo)
    brand_signal: str = ""
    # semantic action hues: important engineering actions are recognisable by shape *and*
    # colour.  Everything else (files, steps, clean) stays in the neutral outline colour.
    act_build: str = ""       # Build, Rebuild
    act_flash: str = ""       # Flash / program the board, Logic Analyzer
    act_debug: str = ""       # Start Debug
    act_run: str = ""         # Run / Continue
    act_pause: str = ""       # Halt / Pause
    act_stop: str = ""        # Stop, Stop Debug
    act_sim: str = ""         # Simulator, RTOS


DARK_PALETTE = Palette(
    # Cobalt: cool graphite surfaces with a faint blue undertone.  The editor is the lightest
    # region so it reads as the centre of the window; chrome (menu, tool bar, status bar) is
    # the darkest frame.  Cobalt is the brand and the primary accent, signal cyan its second
    # colour; both are used sparingly.
    editor="#191A20", panel="#15161B", chrome="#101115", elevated="#1F2129", input="#121318",
    alt_row="#17181E",
    text="#E4E6EE", text_secondary="#A3A8B8", text_muted="#7E8396", text_on_accent="#FFFFFF",
    border="#2C2F3A", divider="#22242C",
    accent="#8792FF", accent_hover="#A0A9FF", hover="#1E2028", pressed="#272A35",
    selected="#262B4A", selected_inactive="#23252E", focus="#8792FF",
    success="#4FD18B", warning="#F2B84B", error="#F26560", info="#6CA9F0",
    brand="#82B9F5",
    gutter_fg="#646879", gutter_fg_active="#B9BDCB", current_line="#1D1E26", exec_line="#2E2B1C",
    exec_marker="#F2B84B", breakpoint="#F26560", search_match="#3D3824", search_current="#364578",
    bracket_match="#2F3447",
    indent_guide="#23242C",
    keyword="#B79CFF", type="#5ED3D0", preproc="#F09ABB", string="#A6D08A", number="#F0B872",
    comment="#878B9C", function="#82AAFF", register="#5ED3D0", directive="#B79CFF", label="#F0B872",
    series=("#82AAFF", "#F09ABB", "#A6D08A", "#F0B872", "#B79CFF", "#5ED3D0", "#F49A7A", "#8FD9BD",
            "#B5BEFF", "#DCC58C"),
    state_running="#4FD18B", state_ready="#6CA9F0", state_blocked="#F2B84B", state_suspended="#B79CFF",
    state_deleted="#7E8396", changed="#F5B65E",
    accent_fill="#4E5CEB", accent_fill_hover="#5A68F3", brand_signal="#4FE3EF",
    act_build="#7C8CFF", act_flash="#3FD0DE", act_debug="#4FD18B", act_run="#4FD18B", act_pause="#F2B84B",
    act_stop="#F26560", act_sim="#B48CFF",
)

LIGHT_PALETTE = Palette(
    editor="#FFFFFF", panel="#F6F7F9", chrome="#EDEFF3", elevated="#FFFFFF", input="#FFFFFF",
    alt_row="#F9FAFB",
    text="#1A1C24", text_secondary="#555A6A", text_muted="#737889", text_on_accent="#FFFFFF",
    border="#D4D7E0", divider="#E3E5EB",
    accent="#4351E0", accent_hover="#3542C9", hover="#ECEEF3", pressed="#E1E4EB",
    selected="#E1E5FC", selected_inactive="#E9EBF0", focus="#4351E0",
    success="#157A45", warning="#9A6400", error="#C92D36", info="#0B65CF",
    brand="#245B97",
    gutter_fg="#878B9B", gutter_fg_active="#2E313B", current_line="#F7F8FB", exec_line="#FFF3C4",
    exec_marker="#A57E00", breakpoint="#C92D36", search_match="#FCE5AC", search_current="#D7DDFD",
    bracket_match="#DCE0F5",
    indent_guide="#ECEDF1",
    keyword="#7449D1", type="#0A7380", preproc="#B0306E", string="#2F6E1A", number="#A0450C",
    comment="#646979", function="#2B55C8", register="#0A7380", directive="#7449D1", label="#A0450C",
    series=("#2B55C8", "#B0306E", "#157A45", "#9A6400", "#7449D1", "#0A7F8D", "#C24E00", "#2E8B6E",
            "#4D5FD6", "#8A6D1F"),
    state_running="#157A45", state_ready="#0B65CF", state_blocked="#9A6400", state_suspended="#7449D1",
    state_deleted="#737889", changed="#B35900",
    accent_fill="#4351E0", accent_fill_hover="#3846D2", brand_signal="#0FB5C4",
    act_build="#3F4DDB", act_flash="#0A8796", act_debug="#157A45", act_run="#157A45", act_pause="#A26A00",
    act_stop="#C92D36", act_sim="#7449D1",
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


def raised_hover(base: str, accent: str, dark: bool, pressed: bool = False) -> str:
    """Hover (or pressed) surface for items on a raised surface: menus, popups, lists.

    The general ``hover`` token is tuned for panels.  On a menu it can be *darker* than
    the menu itself (dark theme: hover #1E2028 on elevated #1F2129), which made the item
    under the pointer almost impossible to see.  This tints the actual surface towards
    the accent, so the row stays clearly visible on any base colour without becoming a
    saturated selection."""
    amount = (0.30 if pressed else 0.21) if dark else (0.24 if pressed else 0.16)
    return mix(base, accent, amount)


def channel_distance(a: str, b: str) -> int:
    """Largest RGB channel difference between two colours (tests use it for visibility)."""
    a, b = a.lstrip("#"), b.lstrip("#")
    return max(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (0, 2, 4))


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
