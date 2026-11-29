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
    "tab_h": 34,            # editor tabs
    "panel_tab_h": 30,      # dock / bottom-panel tabs
    "toolbar_icon": 18,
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

#: Preferred families, first one installed wins.  None are bundled: Inter (OFL),
#: JetBrains Mono (OFL) and the others are common on Linux desktops, and the last
#: entries are always present.
UI_FONTS = ["Inter", "Inter Variable", "Noto Sans", "Cantarell", "Segoe UI", "SF Pro Text",
            "Helvetica Neue", "Ubuntu", "DejaVu Sans", "Arial", "sans-serif"]
CODE_FONTS = ["JetBrains Mono", "Cascadia Code", "Cascadia Mono", "Source Code Pro", "Fira Code",
              "Noto Sans Mono", "Ubuntu Mono", "DejaVu Sans Mono", "Consolas", "Menlo", "monospace"]


def _first_installed(candidates: list[str]) -> str:
    try:
        from PySide6.QtGui import QFontDatabase
        have = {f.lower() for f in QFontDatabase.families()}
    except Exception:                       # no QGuiApplication yet
        return candidates[0]
    for c in candidates:
        if c.lower() in have:
            return c
    return candidates[-1]


_cache: dict[str, str] = {}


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
    editor="#101318", panel="#161B22", chrome="#13171E", elevated="#202631", input="#0F1216",
    alt_row="#191F27",
    text="#E6EDF3", text_secondary="#8B98A8", text_muted="#687586", text_on_accent="#0B1220",
    border="#303844", divider="#232A34",
    accent="#699BFF", accent_hover="#88B0FF", hover="#1D232C", pressed="#28303C",
    selected="#253449", selected_inactive="#1F2733", focus="#699BFF",
    success="#3FB950", warning="#D29922", error="#F85149", info="#58A6FF",
    brand="#F08A24",
    gutter_fg="#5D6878", gutter_fg_active="#AEB9C6", current_line="#151A21", exec_line="#2B2A17",
    exec_marker="#E5C07B", breakpoint="#F85149", search_match="#3A4A2A", bracket_match="#2C3B55",
    indent_guide="#1E242D",
    keyword="#C792EA", type="#6CC4E8", preproc="#F2A3B8", string="#A8D58B", number="#F2C177",
    comment="#7A8699", function="#82AAFF", register="#5FD3E0", directive="#C792EA", label="#F2C177",
    series=("#6CB6FF", "#F2A3B8", "#A8D58B", "#F2C177", "#C792EA", "#5FD3E0", "#FF9E7A", "#8BD5C0",
            "#B8C4FF", "#E6C384"),
    state_running="#3FB950", state_ready="#58A6FF", state_blocked="#D29922", state_suspended="#B392F0",
    state_deleted="#687586", changed="#F2C177",
)

LIGHT_PALETTE = Palette(
    editor="#FFFFFF", panel="#F6F7F9", chrome="#EEF0F3", elevated="#FFFFFF", input="#FFFFFF",
    alt_row="#F9FAFB",
    text="#1F2328", text_secondary="#57606A", text_muted="#818B98", text_on_accent="#FFFFFF",
    border="#D0D7DE", divider="#E1E5EA",
    accent="#1F62DA", accent_hover="#1A55C0", hover="#EAEEF2", pressed="#DDE3EA",
    selected="#DBE7FD", selected_inactive="#E8ECF1", focus="#1F62DA",
    success="#1A7F37", warning="#9A6700", error="#CF222E", info="#0969DA",
    brand="#D9731A",
    gutter_fg="#8A939E", gutter_fg_active="#3B434C", current_line="#F5F8FC", exec_line="#FFF5C2",
    exec_marker="#B08800", breakpoint="#CF222E", search_match="#FFF0A8", bracket_match="#D8E6FF",
    indent_guide="#EEF0F3",
    keyword="#8250DF", type="#0550AE", preproc="#BF3989", string="#116329", number="#953800",
    comment="#636C76", function="#0A3069", register="#0969DA", directive="#8250DF", label="#953800",
    series=("#0969DA", "#BF3989", "#1A7F37", "#9A6700", "#8250DF", "#0B7B8B", "#C24E00", "#2E8B6E",
            "#4D5FD6", "#8A6D1F"),
    state_running="#1A7F37", state_ready="#0969DA", state_blocked="#9A6700", state_suspended="#8250DF",
    state_deleted="#818B98", changed="#B35900",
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
