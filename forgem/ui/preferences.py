"""Preferences: every setting ForgeM really uses, searchable, in categories.

Each preference is declared once (:class:`Pref`) and the pages are built from those
declarations, so a setting cannot appear without a description, a default, a range and
a reset.  Only settings that change behaviour are listed: each key is read somewhere in
the application (``tests/test_settings.py`` checks that).

Behaviour follows the common IDE convention:

* edits are staged on a copy; **Apply** uses them and keeps the window open, **OK**
  applies and closes, **Cancel** closes without applying what was not applied yet;
* a row whose value differs from the default carries a marker and its own reset button;
  **Reset Category** and **Restore Defaults** (confirmed) are staged the same way;
* invalid values (a path that does not exist, a URL that is not http(s), an empty tool
  prefix) are named on their row and block Apply and OK until fixed;
* a setting that only takes effect after a restart (interface size) says so in a banner.

Recent projects, window layout and anything outside these declarations are never
touched by Restore Defaults.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontDatabase, QFontInfo
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QStyle, QVBoxLayout, QWidget)

from forgem.core.settings import Settings
from forgem.ui import message
from forgem.ui.design import SPACE
from forgem.ui.icons import icon
from forgem.ui.widgets import Stepper, field_row, icon_button, set_state


@dataclass(frozen=True)
class Pref:
    """One user-facing setting: a :class:`Settings` attribute and how to edit it."""

    key: str
    label: str
    description: str
    kind: str                      # bool | number | choice | text | path | dir | url | font
    section: str = ""
    minimum: int = 0
    maximum: int = 0
    step: int = 1
    suffix: str = ""
    special: str = ""              # number: text shown for the minimum (0 = automatic)
    choices: tuple = ()            # choice: ((value, label), ...)
    placeholder: str = ""
    restart: bool = False          # takes effect the next time ForgeM starts
    required: bool = False         # text that must not be empty
    keywords: str = ""             # extra search words


@dataclass(frozen=True)
class Category:
    id: str
    title: str
    icon: str
    subtitle: str
    help: str
    prefs: tuple[Pref, ...] = ()
    extra: str = ""                # keymap | tools | simulators | packs


def _theme_choices() -> tuple:
    from forgem.ui.themes import CHOICES
    return tuple(CHOICES)


SCALES = tuple((p, f"{p}%") for p in (75, 90, 100, 110, 125, 150, 175, 200))

CATEGORIES: tuple[Category, ...] = (
    Category("general", "General", "settings", "How ForgeM starts and saves your work.", "preferences", (
        Pref("reopen_last_project", "Reopen the last project at startup",
             "Start where you left off when ForgeM is opened without a project. The Start page is "
             "shown when the project folder no longer exists.", "bool", "Startup", keywords="restore session"),
    )),
    Category("appearance", "Appearance", "palette", "Theme, interface size and the code font.", "appearance", (
        Pref("theme", "Theme", "System follows the desktop's light or dark setting and switches with it.",
             "choice", "Interface", choices=(), keywords="dark light color colour"),
        Pref("ui_scale", "Interface size",
             "Text, icons and panels together. Takes effect the next time ForgeM starts.",
             "choice", "Interface", choices=SCALES, restart=True, keywords="scale zoom dpi"),
        Pref("editor_font_family", "Editor font",
             "Installed fonts, including Nerd Fonts. Programming ligatures stay off so -> and != look "
             "like what was typed.", "font", "Code font", keywords="typeface nerd mono"),
        Pref("editor_font_size", "Font size", "Size of code in the editor, before zoom.", "number", "Code font",
             6, 40, 1, " pt"),
        Pref("editor_zoom", "Editor zoom", "Ctrl+Plus, Ctrl+Minus and Ctrl+0 change this too. Code only; the "
             "interface keeps its size.", "number", "Code font", 60, 250, 10, "%", keywords="magnify"),
    )),
    Category("editor", "Editor", "file_code", "Typing, display and saving in source editors.", "editor", (
        Pref("tab_width", "Tab width", "Columns per indentation level.", "number", "Indentation", 1, 16, 1,
             " columns", keywords="indent spaces"),
        Pref("editor_insert_spaces", "Insert spaces instead of tabs",
             "Tab and automatic indentation insert spaces. Existing tabs are kept.", "bool", "Indentation"),
        Pref("editor_auto_indent", "Automatic indentation",
             "Enter keeps the indentation of the line above and indents after an opening brace.", "bool",
             "Indentation"),
        Pref("editor_word_wrap", "Wrap long lines", "Same as View › Word Wrap.", "bool", "Display"),
        Pref("editor_show_whitespace", "Show spaces and tabs", "Same as View › Show Whitespace.", "bool",
             "Display"),
        Pref("editor_highlight_current_line", "Highlight the current line", "A soft band behind the line "
             "with the cursor.", "bool", "Display"),
        Pref("editor_indent_guides", "Indentation guides", "Faint vertical lines at each indentation level.",
             "bool", "Display"),
        Pref("editor_match_brackets", "Highlight matching brackets",
             "With the cursor beside a bracket, its partner is highlighted.", "bool", "Display",
             keywords="braces parentheses"),
        Pref("editor_minimap", "Minimap", "A miniature of the file beside the scroll bar; click or drag it "
             "to scroll. It gives way in narrow editors.", "bool", "Display", keywords="overview map"),
        Pref("editor_cursor_width", "Cursor width", "Width of the text cursor.", "number", "Display", 1, 4, 1,
             " px", keywords="caret"),
        Pref("editor_auto_completion", "Suggest while typing",
             "Show completions as you type. Ctrl+Space always opens them.", "bool", "Code assistance",
             keywords="autocomplete intellisense"),
        Pref("editor_completion_delay", "Suggestion delay", "Pause before suggestions appear.", "number",
             "Code assistance", 0, 2000, 20, " ms"),
        Pref("editor_hover_info", "Information on hover",
             "Hover a name to see its declaration and documentation.", "bool", "Code assistance",
             keywords="tooltip"),
        Pref("editor_line_endings", "Line endings when saving",
             "Preserve keeps each file's own endings (a file with CRLF stays CRLF).", "choice", "Saving",
             choices=(("preserve", "Preserve each file's endings"), ("lf", "LF (Linux, macOS)"),
                      ("crlf", "CRLF (Windows)")), keywords="eol newline crlf lf"),
        Pref("editor_trim_trailing_whitespace", "Remove trailing spaces when saving",
             "Spaces and tabs at the end of lines are removed when the file is saved.", "bool", "Saving"),
        Pref("editor_final_newline", "End files with a newline",
             "Add a line break at the end of the file when saving, if it is missing.", "bool", "Saving"),
    )),
    Category("keymap", "Keyboard Shortcuts", "keyboard", "Every command, its keys, and your changes.",
             "shortcuts", extra="keymap"),
    Category("build", "Build", "build", "How projects are compiled.", "build", (
        Pref("save_before_build", "Save open files before building",
             "Unsaved editors are saved first, so the build uses what you see.", "bool", "Build"),
        Pref("parallel_jobs", "Parallel compile jobs", "Source files compiled at the same time. Automatic "
             "uses one per processor.", "number", "Build", 0, 128, 1, "", "Automatic", keywords="cpu threads -j"),
    )),
    Category("toolchains", "Toolchains", "tools", "Where ForgeM finds the compiler, GDB and probe tools.",
             "toolchains", (
        Pref("toolchain_dir", "Toolchain folder", "Folder that contains arm-none-eabi-gcc. Empty: search PATH "
             "and the usual install folders.", "dir", "Compiler", placeholder="Automatic detection",
             keywords="gcc compiler arm-none-eabi"),
        Pref("toolchain_prefix", "Tool prefix", "Start of every tool name, for example arm-none-eabi-.", "text",
             "Compiler", required=True),
        Pref("gdb_path", "GDB", "Empty: arm-none-eabi-gdb, then gdb-multiarch.", "path", "Debugging tools",
             placeholder="Automatic detection", keywords="debugger"),
        Pref("openocd_path", "OpenOCD", "Programs and debugs boards through ST-LINK, CMSIS-DAP and J-Link.",
             "path", "Debugging tools", placeholder="Automatic detection", keywords="probe"),
        Pref("openocd_scripts_dir", "OpenOCD scripts folder", "Extra folder searched for interface and target "
             "scripts (passed with -s).", "dir", "Debugging tools", placeholder="None"),
        Pref("pyocd_path", "pyOCD", "Debug server for CMSIS-DAP probes with CMSIS-Pack targets.", "path",
             "Debugging tools", placeholder="Automatic detection", keywords="probe"),
    ), extra="tools"),
    Category("debugger", "Debugger", "debug", "Behaviour while a program is halted.", "debugging", (
        Pref("debug_hover_values", "Show values on hover while halted",
             "Hover a variable in the editor to read its current value from the target.", "bool", "Editor",
             keywords="tooltip watch"),
    )),
    Category("simulation", "Simulation", "simulate", "Run and debug firmware without a board.", "tools", (
        Pref("renode_path", "Renode", "Whole-chip simulator with peripherals. Empty: the copy the Simulator "
             "Manager installed, then PATH.", "path", "Simulators", placeholder="Automatic detection"),
        Pref("qemu_path", "QEMU for Arm", "Cortex-M core simulator (qemu-system-arm). Empty: automatic.", "path",
             "Simulators", placeholder="Automatic detection"),
    ), extra="simulators"),
    Category("packs", "Devices and Packs", "pack", "Where device support packs come from.", "targets", (
        Pref("pack_index_url", "Pack index", "The CMSIS-Pack index the Pack Manager reads.", "url", "Packs",
             keywords="cmsis keil index url"),
    ), extra="packs"),
)

#: Every settings key that Preferences edits (Restore Defaults touches only these).
PREF_KEYS: tuple[str, ...] = tuple(p.key for c in CATEGORIES for p in c.prefs)


def category(cid: str) -> Category:
    return next(c for c in CATEGORIES if c.id == cid)


def matches(pref: Pref, cat: Category, words: list[str]) -> bool:
    text = " ".join((pref.label, pref.description, pref.section, pref.keywords, cat.title)).casefold()
    return all(w in text for w in words)


def problem(pref: Pref, value) -> str:
    """Why ``value`` cannot be used ("" when it can)."""
    if pref.kind in ("path", "dir") and value:
        path = os.path.expanduser(value)
        if pref.kind == "dir" and not os.path.isdir(path):
            return "This folder does not exist."
        if pref.kind == "path" and not os.path.isfile(path):
            return "This file does not exist."
    if pref.kind == "url" and value and not value.startswith(("https://", "http://")):
        return "Enter an address that starts with https:// or http://."
    if pref.required and not str(value).strip():
        return "This cannot be empty."
    return ""


def font_families(monospaced_only: bool = True) -> list[str]:
    return sorted(f for f in QFontDatabase.families() if not monospaced_only or QFontDatabase.isFixedPitch(f))


# ---------------------------------------------------------------- one row
class PrefRow(QFrame):
    """Label, description, control, its validation note and a reset button."""

    edited = Signal(str, object)                 # key, value

    def __init__(self, pref: Pref, value, default, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("prefRow")
        self.pref, self.default = pref, default
        self.control = self._build_control(pref, value)
        for target in (self.control, getattr(self.control, "spin", None), getattr(self, "font_combo", None)):
            if target is not None:                               # read out with the control's name
                target.setAccessibleDescription(pref.description)
        self.label = QLabel(pref.label, self)
        self.label.setObjectName("prefLabel")
        self.label.setBuddy(self.control)
        self.desc = QLabel(pref.description)
        self.desc.setObjectName("prefDesc")
        self.desc.setWordWrap(True)
        self.note = QLabel()
        self.note.setObjectName("prefNote")
        self.note.setWordWrap(True)
        self.note.hide()
        self.reset = icon_button("reset", f"Reset {pref.label} to its default")
        self.reset.clicked.connect(lambda: self.set_value(self.default, emit=True))
        keep = self.reset.sizePolicy()
        keep.setRetainSizeWhenHidden(True)                       # appearing never moves the row
        self.reset.setSizePolicy(keep)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["md"], SPACE["md"], SPACE["sm"], SPACE["md"])
        lay.setSpacing(SPACE["xs"])
        head = QHBoxLayout()
        head.setSpacing(SPACE["sm"])
        if pref.kind == "bool":
            self.label.hide()                                    # the checkbox carries the label
            head.addWidget(self.control)
            head.addStretch(1)
            head.addWidget(self.reset)
            lay.addLayout(head)
            indicator = self.control.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth, None, self.control)
            self.desc.setContentsMargins(indicator + SPACE["sm"], 0, 0, 0)
            lay.addWidget(self.desc)
        else:
            head.addWidget(self.label)
            head.addStretch(1)
            head.addWidget(self.reset)
            lay.addLayout(head)
            lay.addWidget(self.desc)
            lay.addSpacing(SPACE["xs"])
            lay.addWidget(self.control)
        lay.addWidget(self.note)
        self.setAccessibleName(pref.label)
        self.label.setBuddy(self.control.focusProxy() or self.control)
        self.refresh_state()

    # .................................................................. control
    def _build_control(self, pref: Pref, value) -> QWidget:
        kind = pref.kind
        if kind == "bool":
            box = QCheckBox(pref.label)
            box.setChecked(bool(value))
            box.toggled.connect(lambda on: self._changed(bool(on)))
            self.read = box.isChecked
            self.write = box.setChecked
            return box
        if kind == "number":
            stepper = Stepper(pref.minimum, pref.maximum, pref.step, pref.suffix, pref.special, pref.label)
            stepper.setValue(int(value))
            stepper.valueChanged.connect(self._changed)
            self.read, self.write = stepper.value, stepper.setValue
            return stepper
        if kind == "choice":
            combo = QComboBox()
            for data, label in pref.choices or (_theme_choices() if pref.key == "theme" else ()):
                combo.addItem(label, data)
            if combo.findData(value) < 0:
                combo.addItem(str(value) + (pref.suffix or ("%" if pref.key == "ui_scale" else "")), value)
            combo.setCurrentIndex(combo.findData(value))
            combo.setAccessibleName(pref.label)
            combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            combo.currentIndexChanged.connect(lambda _i: self._changed(combo.currentData()))
            self.read = combo.currentData
            self.write = lambda v: combo.setCurrentIndex(max(0, combo.findData(v)))
            self.combo = combo
            return combo
        if kind == "font":
            return self._font_control(value)
        edit = QLineEdit(str(value))
        edit.setPlaceholderText(pref.placeholder)
        edit.setAccessibleName(pref.label)
        edit.textChanged.connect(lambda text: self._changed(text.strip()))
        self.read = lambda: edit.text().strip()
        self.write = edit.setText
        self.edit = edit
        if kind not in ("path", "dir"):
            return edit
        browse = QPushButton("Browse…")
        browse.setToolTip(f"Choose the {pref.label} {'folder' if kind == 'dir' else 'program'}")
        browse.clicked.connect(self._browse)
        holder = QWidget()
        holder.setLayout(field_row(edit, browse))
        holder.setFocusProxy(edit)
        return holder

    def _font_control(self, value: str) -> QWidget:
        """Searchable list of installed fonts, a monospaced filter and a live preview."""
        self.font_combo = combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.NoInsert)
        combo.setAccessibleName("Editor font family")
        combo.setToolTip("Type to search installed fonts. You may also enter a family name.")
        combo.setMinimumWidth(320)
        self.mono_only = QCheckBox("Monospaced fonts only")
        self.mono_only.setChecked(True)
        self.mono_only.setToolTip("Code is easiest to read in a font where every character has the same width.")
        self.preview = QLabel("int main(void) {  /* 0O 1lI {}[] -> != <= */  }")
        self.preview.setObjectName("prefPreview")
        self.preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._fill_fonts(value)
        combo.currentTextChanged.connect(lambda text: self._changed(text.strip() or "Monospace"))
        self.mono_only.toggled.connect(lambda _on: self._fill_fonts(combo.currentText()))
        self.read = lambda: combo.currentText().strip() or "Monospace"
        self.write = combo.setCurrentText
        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(SPACE["sm"])
        col.addLayout(field_row(combo, self.mono_only, spacing="lg"))
        col.addWidget(self.preview)
        holder.setFocusProxy(combo)
        return holder

    def _fill_fonts(self, current: str) -> None:
        combo = self.font_combo
        combo.blockSignals(True)
        combo.clear()
        families = font_families(self.mono_only.isChecked())
        combo.addItems(families)
        completer = QCompleter(families, combo)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        combo.setCompleter(completer)
        combo.setCurrentText(current)
        combo.blockSignals(False)
        self._update_preview(current)

    def _update_preview(self, family: str) -> None:
        if not hasattr(self, "preview"):
            return
        from forgem.ui.editor import editor_font
        font = editor_font(family, 11)
        self.preview.setFont(font)
        installed = family.lower() == "monospace" or family in QFontDatabase.families()
        self.font_note = "" if installed else (f"{family} is not installed here; the editor uses "
                                               f"{QFontInfo(font).family()} instead.")

    def _browse(self) -> None:
        start = os.path.expanduser(self.read()) or os.path.expanduser("~")
        if self.pref.kind == "dir":
            chosen = QFileDialog.getExistingDirectory(self, self.pref.label, start)
        else:
            chosen, _ = QFileDialog.getOpenFileName(self, self.pref.label, os.path.dirname(start) or start)
        if chosen:
            self.set_value(chosen, emit=True)

    # .................................................................. state
    def _changed(self, value) -> None:
        if self.pref.kind == "font":
            self._update_preview(value)
        self.refresh_state()
        self.edited.emit(self.pref.key, value)

    def value(self):
        return self.read()

    def set_value(self, value, emit: bool = False) -> None:
        if self.value() == value:
            return
        if not emit:
            self.blockSignals(True)
        self.write(value)
        if not emit:
            self.blockSignals(False)
            if self.pref.kind == "font":
                self._update_preview(value)
            self.refresh_state()

    def error(self) -> str:
        return problem(self.pref, self.value())

    def refresh_state(self) -> None:
        modified = self.value() != self.default
        set_state(self, "modified", modified)
        self.reset.setVisible(modified)
        self.reset.setToolTip(f"Reset to the default ({self._describe(self.default)})")
        text, tone = self.error(), "error"
        if not text and self.pref.kind == "font":
            text, tone = getattr(self, "font_note", ""), "warning"
        self.note.setText(text)
        self.note.setVisible(bool(text))
        set_state(self.note, "tone", tone if text else "")
        if hasattr(self, "edit"):
            set_state(self.edit, "error", bool(self.error()))

    def _describe(self, value) -> str:
        if self.pref.kind == "bool":
            return "on" if value else "off"
        if self.pref.kind == "number" and value == self.pref.minimum and self.pref.special:
            return self.pref.special
        if self.pref.kind == "choice" and hasattr(self, "combo"):
            index = self.combo.findData(value)
            return self.combo.itemText(index) if index >= 0 else str(value)
        return f"{value}{self.pref.suffix}" if value not in ("", None) else "empty"


# ---------------------------------------------------------------- the dialog
class PreferencesDialog(QDialog):
    """Tools › Preferences (Ctrl+,)."""

    applied = Signal(object)                    # Settings: the values just applied

    def __init__(self, settings: Settings, parent=None, registry=None, actions: dict | None = None,
                 running_scale: int | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("preferences")
        self.setWindowTitle("Preferences")
        self.live = settings
        self.baseline = settings.copy()
        self.working = settings.copy()
        self.defaults = Settings.defaults()
        self.registry = registry
        self.actions = actions or {}
        self.running_scale = settings.ui_scale if running_scale is None else running_scale
        self.rows: dict[str, PrefRow] = {}
        self.sections: dict[str, list[tuple[QLabel, list[PrefRow]]]] = {}
        self.pages: dict[str, QWidget] = {}
        self.keymap = None
        self.tool_summary: QLabel | None = None
        self._detector = None

        self.search = QLineEdit(placeholderText="Search preferences")
        self.search.setClearButtonEnabled(True)
        self.search.setProperty("search", True)
        self.search.setAccessibleName("Search preferences")
        self.search.addAction(icon("find"), QLineEdit.LeadingPosition)
        self.match_count = QLabel()
        self.match_count.setObjectName("prefMatches")
        self.list = QListWidget()
        self.list.setObjectName("prefCategories")
        self.list.setIconSize(QSize(16, 16))
        self.list.setAccessibleName("Preference categories")
        sidebar = QWidget()
        sidebar.setObjectName("prefSidebar")
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(SPACE["md"], SPACE["lg"], SPACE["md"], SPACE["md"])
        side.setSpacing(SPACE["sm"])
        side.addWidget(self.search)
        side.addWidget(self.match_count)
        side.addWidget(self.list, 1)

        self.stack = QStackedWidget()
        # Row height is set here, not left to the stylesheet's ::item padding: opening on a
        # category (show_category before show) lays the rows out before the dialog is polished,
        # and the list then keeps rows without their padding.
        row_height = max(self.list.fontMetrics().height(), 16) + 2 * SPACE["sm"] + 2
        for cat in CATEGORIES:
            item = QListWidgetItem(icon(cat.icon), cat.title)
            item.setSizeHint(QSize(0, row_height))
            item.setData(Qt.UserRole, cat.id)
            item.setToolTip(cat.subtitle)
            self.list.addItem(item)
            page = self._page(cat)
            self.pages[cat.id] = page
            self.stack.addWidget(page)
        self.list.currentRowChanged.connect(self._show_row)
        # Sidebar width comes from its content: the widest category row (item margin and padding on
        # both sides, icon, icon gap, text) and the whole search placeholder.  QLineEdit's size hint
        # assumes 17 "x" characters of text, so the placeholder's extra width is added to it.
        list_fm, search_fm = self.list.fontMetrics(), self.search.fontMetrics()
        widest_title = max(list_fm.horizontalAdvance(cat.title) for cat in CATEGORIES)
        row_width = widest_title + self.list.iconSize().width() + SPACE["sm"] + 4 * SPACE["md"] + 2
        placeholder_extra = (search_fm.horizontalAdvance(self.search.placeholderText())
                             - 17 * search_fm.horizontalAdvance("x") + SPACE["sm"])
        search_width = self.search.sizeHint().width() + max(0, placeholder_extra)
        sidebar.setFixedWidth(max(row_width, search_width) + 2 * SPACE["md"])

        self.banner = QFrame()
        self.banner.setObjectName("prefBanner")
        banner_lay = QHBoxLayout(self.banner)
        banner_lay.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        banner_lay.setSpacing(SPACE["sm"])
        banner_icon = QLabel()
        banner_icon.setPixmap(icon("warning").pixmap(16, 16))
        self.banner_text = QLabel()
        self.banner_text.setWordWrap(True)
        banner_lay.addWidget(banner_icon)
        banner_lay.addWidget(self.banner_text, 1)
        self.banner.hide()

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply
                                        | QDialogButtonBox.Help)
        self.reset_category = self.buttons.addButton("Reset Category", QDialogButtonBox.ResetRole)
        self.reset_category.setToolTip("Every setting on this page gets its default value (applied with Apply or OK)")
        self.restore_all = self.buttons.addButton("Restore Defaults…", QDialogButtonBox.ResetRole)
        self.restore_all.setToolTip("Every preference and shortcut gets its default. Recent projects and the "
                                    "window layout are kept.")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.Apply).clicked.connect(self.apply)
        self.buttons.helpRequested.connect(self._help)
        self.reset_category.clicked.connect(self.reset_current_category)
        self.restore_all.clicked.connect(self.restore_defaults)

        content = QVBoxLayout()
        content.setContentsMargins(SPACE["xl"], SPACE["lg"], SPACE["xl"], SPACE["lg"])
        content.setSpacing(SPACE["md"])
        content.addWidget(self.banner)
        content.addWidget(self.stack, 1)
        content.addWidget(self.buttons)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(sidebar)
        lay.addLayout(content, 1)

        self.search.textChanged.connect(self.filter)
        self.list.setCurrentRow(0)
        self.filter("")
        self._update_buttons()
        screen = (parent.screen() if parent is not None else None) or self.screen()
        area = screen.availableGeometry() if screen else None
        width, height = 1000, 700
        if area is not None:
            width, height = min(width, int(area.width() * 0.92)), min(height, int(area.height() * 0.88))
        self.resize(width, height)

    # ................................................................ pages
    def _page(self, cat: Category) -> QWidget:
        canvas = QWidget()
        canvas.setObjectName("prefPage")
        col = QVBoxLayout(canvas)
        col.setContentsMargins(0, 0, SPACE["md"], SPACE["lg"])
        col.setSpacing(SPACE["xs"])
        title = QLabel(cat.title)
        title.setObjectName("prefPageTitle")
        sub = QLabel(cat.subtitle)
        sub.setObjectName("prefPageSub")
        sub.setWordWrap(True)
        col.addWidget(title)
        col.addWidget(sub)
        col.addSpacing(SPACE["md"])
        if cat.extra == "keymap":
            if self.registry is not None:
                from forgem.ui.actions import KeymapEditor
                self.keymap = KeymapEditor(self.registry)
                self.keymap.changed.connect(self._update_buttons)
                col.addWidget(self.keymap, 1)
            else:
                note = QLabel("Shortcuts can be changed from the main window's Preferences.")
                note.setObjectName("prefNote")
                col.addWidget(note)
                col.addStretch(1)
            return canvas
        if cat.extra:
            col.addWidget(self._extra(cat))
            col.addSpacing(SPACE["md"])
        groups = self.sections[cat.id] = []
        current_section, members = None, []
        for pref in cat.prefs:
            if pref.section != current_section:
                current_section = pref.section
                heading = QLabel(pref.section)
                heading.setObjectName("prefSection")
                col.addSpacing(SPACE["sm"])
                col.addWidget(heading)
                members = []
                groups.append((heading, members))
            row = PrefRow(pref, getattr(self.working, pref.key), getattr(self.defaults, pref.key))
            row.edited.connect(self._edited)
            self.rows[pref.key] = row
            members.append(row)
            col.addWidget(row)
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setObjectName("prefScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(canvas)
        return scroll

    def _extra(self, cat: Category) -> QWidget:
        """The manager that owns this category's programs: one line of status and a button."""
        texts = {"tools": ("Open Tool Manager…", "Install, verify and update the compiler, GDB and probe tools."),
                 "simulators": ("Open Simulator Manager…", "Install, verify and update Renode and QEMU."),
                 "packs": ("Open Pack Manager…", "Install device support packs from the index or a file.")}
        label, text = texts[cat.extra]
        box = QFrame()
        box.setObjectName("toolRow")
        row = QHBoxLayout(box)
        row.setContentsMargins(SPACE["lg"], SPACE["md"], SPACE["md"], SPACE["md"])
        row.setSpacing(SPACE["md"])
        info = QLabel(text)
        info.setObjectName("toolSummary" if cat.extra == "tools" else "toolDesc")
        info.setWordWrap(True)
        if cat.extra == "tools":
            self.tool_summary = info
        button = QPushButton(icon({"tools": "tools", "simulators": "simulate", "packs": "pack"}[cat.extra]), label)
        callback = self.actions.get(cat.extra)
        button.setEnabled(callback is not None)
        if callback is None:
            button.setToolTip("Open it from the Tools menu of the main window.")
        else:
            button.clicked.connect(lambda: self._open_manager(callback))
        row.addWidget(info, 1)
        row.addWidget(button)
        return box

    def _open_manager(self, callback) -> None:
        callback()
        self.sync_tool_paths()

    def sync_tool_paths(self) -> None:
        """A manager saved paths into the live settings: take them as the new baseline."""
        for cat in CATEGORIES:
            if cat.extra not in ("tools", "simulators"):
                continue
            for pref in cat.prefs:
                live = getattr(self.live, pref.key)
                setattr(self.baseline, pref.key, live)
                setattr(self.working, pref.key, live)
                self.rows[pref.key].set_value(live)
        self._update_buttons()
        self._summarize_tools()

    def _summarize_tools(self) -> None:
        if self.tool_summary is None or (self._detector is not None and self._detector.isRunning()):
            return
        from forgem.core import tools
        from forgem.ui.tool_manager import DetectWorker
        self.tool_summary.setText("Checking tools…")
        live = self.live
        self._detector = DetectWorker(lambda ids=None: tools.discover(live, None, ids), None)
        self._detector.found.connect(self._tools_found)
        self._detector.start_detached()

    def _tools_found(self, statuses) -> None:
        from forgem.core import tools
        if self.tool_summary is None or not statuses:
            return
        info = tools.summary(statuses)
        missing = [tools.SPEC[t].name for t in info["required_missing"]]
        self.tool_summary.setText(f"{info['ready']} of {info['total']} tools ready · "
                                  + ("every required tool works" if not missing
                                     else "required and missing: " + ", ".join(missing)))

    # ................................................................ navigation
    def current_category(self) -> Category:
        item = self.list.currentItem()
        return category(item.data(Qt.UserRole) if item else CATEGORIES[0].id)

    def show_category(self, cid: str) -> None:
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == cid:
                self.list.setCurrentRow(i)
                return
        raise KeyError(cid)

    def _show_row(self, row: int) -> None:
        if row < 0:
            return
        cat = CATEGORIES[row]
        self.stack.setCurrentWidget(self.pages[cat.id])
        self.reset_category.setEnabled(bool(cat.prefs) or cat.extra == "keymap")
        if cat.extra == "tools" and self.tool_summary is not None and "ready" not in self.tool_summary.text():
            self._summarize_tools()
        if cat.extra == "keymap" and self.keymap is not None and self.search.text():
            self.keymap.search.setText(self.search.text())

    def filter(self, text: str) -> None:
        """Show only matching settings; categories without a match are disabled."""
        words = text.casefold().split()
        total, first = 0, -1
        for index, cat in enumerate(CATEGORIES):
            hits = 0
            for heading, members in self.sections.get(cat.id, []):
                shown = 0
                for row in members:
                    visible = not words or matches(row.pref, cat, words)
                    row.setVisible(visible)
                    shown += visible
                heading.setVisible(bool(shown))
                hits += shown
            if cat.extra == "keymap" and self.registry is not None and words:
                hits += len(self.registry.search(text)) or all(w in cat.title.casefold() for w in words)
            elif words and not hits and all(w in (cat.title + " " + cat.subtitle).casefold() for w in words):
                hits = 1
            item = self.list.item(index)
            enabled = not words or bool(hits)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable if enabled else Qt.NoItemFlags)
            if words and hits:
                total += hits
                first = index if first < 0 else first
        if not words:
            self.match_count.setText("")
            self.match_count.hide()
            if self.keymap is not None:
                self.keymap.search.clear()
            return
        self.match_count.show()
        self.match_count.setText(f"{total} match{'es' if total != 1 else ''}" if total else "Nothing matches")
        current = self.list.currentRow()
        if first >= 0 and not (self.list.item(current).flags() & Qt.ItemIsEnabled):
            self.list.setCurrentRow(first)
        elif self.current_category().extra == "keymap" and self.keymap is not None:
            self.keymap.search.setText(text)

    # ................................................................ edits
    def _edited(self, key: str, value) -> None:
        setattr(self.working, key, value)
        self._update_buttons()

    def invalid(self) -> list[str]:
        return [f"{row.pref.label}: {row.error()}" for row in self.rows.values() if row.error()]

    def dirty(self) -> bool:
        changed = any(getattr(self.working, k) != getattr(self.baseline, k) for k in PREF_KEYS)
        if self.keymap is not None:
            changed = changed or self.keymap.overrides() != self.registry.normalized(self.registry.overrides)
        return changed

    def _update_buttons(self) -> None:
        ok = not self.invalid()
        self.buttons.button(QDialogButtonBox.Apply).setEnabled(ok and self.dirty())
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(ok)
        restart = self.working.ui_scale != self.running_scale
        self.banner_text.setText(f"Interface size {self.working.ui_scale}% takes effect the next time ForgeM "
                                 f"starts (now {self.running_scale}%)." if restart else "")
        self.banner.setVisible(restart)

    def reset_current_category(self) -> None:
        cat = self.current_category()
        if cat.extra == "keymap" and self.keymap is not None:
            self.keymap.reset_all()
        for pref in cat.prefs:
            self.rows[pref.key].set_value(getattr(self.defaults, pref.key), emit=True)

    def restore_defaults(self) -> bool:
        if not message.confirm(self, "Restore every preference to its default?",
                               "All settings and keyboard shortcuts on every page get their default values. "
                               "Recent projects and the window layout are kept. Nothing changes until you "
                               "press Apply or OK.", action="Restore Defaults", window_title="Preferences"):
            return False
        for key, row in self.rows.items():
            row.set_value(getattr(self.defaults, key), emit=True)
        if self.keymap is not None:
            self.keymap.reset_all()
        return True

    # ................................................................ apply
    def result_settings(self) -> Settings:
        """The live settings with every preference taken from this dialog."""
        result = self.live.copy()
        for key in PREF_KEYS:
            setattr(result, key, getattr(self.working, key))
        if self.keymap is not None:
            result.shortcuts = self.keymap.overrides()
        return result.validated()

    def apply(self) -> bool:
        problems = self.invalid()
        if problems:
            message.warning(self, "Some preferences need attention", "Fix these before applying:",
                            "\n".join(problems), window_title="Preferences")
            return False
        if self.keymap is not None:
            errors = self.registry.validate_keymap(self.keymap.overrides())
            if errors:
                message.warning(self, "Shortcuts conflict", "Two commands would share a key:", "\n".join(errors),
                                window_title="Preferences")
                return False
        result = self.result_settings()
        self.applied.emit(result)
        self.baseline = result.copy()
        self.working = result.copy()
        self._update_buttons()
        return True

    def accept(self) -> None:
        if self.dirty() and not self.apply():
            return
        if self.invalid():
            return
        super().accept()

    def _help(self) -> None:
        from forgem.ui.help import open_help
        open_help(self.current_category().help, self)

    # ................................................................ compatibility
    @property
    def font_family(self) -> QComboBox:
        return self.rows["editor_font_family"].font_combo

    @property
    def ui_scale(self) -> QComboBox:
        return self.rows["ui_scale"].combo

    @property
    def theme(self) -> QComboBox:
        return self.rows["theme"].combo
