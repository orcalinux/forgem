"""Developer-only component showcase: every ForgeM control family in its states, in one window.

Run ``python -m forgem.ui.showcase`` (``--theme light``, ``--screenshot out.png`` to save
a picture and quit).  It uses the real production pieces - the application style sheet,
:mod:`forgem.ui.icons`, :class:`~forgem.ui.tabs.ModernTabWidget`, :func:`~forgem.ui.widgets.flat_tree`,
:class:`~forgem.ui.transient.HoverCard` - never look-alikes, so whatever looks wrong
here looks wrong in the IDE.  Hover and pressed states are forced (``WA_UnderMouse``,
``setDown``) so they show in a still picture.

Not part of the normal workspace; nothing in the IDE imports it.
"""

from __future__ import annotations

import argparse
import os
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialogButtonBox, QDoubleSpinBox, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QRadioButton,
                               QScrollArea, QSpinBox, QToolBar, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)


def _hover(w: QWidget) -> QWidget:
    """Show a widget in its hover state in a still picture."""
    w.setAttribute(Qt.WA_UnderMouse, True)
    return w


def _section(title: str) -> QLabel:
    lab = QLabel(title)
    lab.setProperty("role", "caption")
    return lab


#: Sample names for the icon sheet: one per file-type family, plus names the registry must
#: classify by exact name rather than extension.
ICON_SAMPLES = (
    "main.c", "driver.cpp", "board.h", "math.hpp", "startup_stm32f103xb.s", "blink.S", "tool.py",
    "STM32F103C8_FLASH.ld", "firmware.elf", "firmware.hex", "firmware.bin", "firmware.srec",
    "main.o", "libdsp.a", "firmware.map", "main.lst", "STM32F103xx.svd", "Keil.STM32F1xx_DFP.pack",
    "ARM.CMSIS.pdsc", "blinky.uvprojx", "blinky.forgem", "FreeRTOSConfig.h", "system_stm32f1xx.c",
    "CMakeLists.txt", "Makefile", "openocd.cfg", ".gdbinit", "settings.json", "ci.yml",
    "pyproject.toml", "board.xml", "README.md", "notes.txt", "build.sh", ".gitignore", "uart.log",
    "capture.csv", "pinout.png", "datasheet.pdf", "unknown.zzz",
)

FOLDER_SAMPLES = ("src", "inc", "startup", "drivers", "freertos", "cmsis", "packs", "config",
                  "docs", "tests", "examples", "build", "generated", "lib", "assets", "misc")


def _icon_sheet(names, icon_for, columns: int, size: int = 20) -> QWidget:
    """A grid of real icons at their production size, each with its name."""
    sheet = QWidget()
    grid = QGridLayout(sheet)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(6)
    for i, name in enumerate(names):
        cell = QHBoxLayout()
        cell.setSpacing(7)
        pic = QLabel()
        pic.setPixmap(icon_for(name).pixmap(size, size))
        pic.setFixedSize(size, size)
        text = QLabel(name)
        text.setProperty("role", "secondary")
        cell.addWidget(pic)
        cell.addWidget(text)
        cell.addStretch(1)
        grid.addLayout(cell, i // columns, i % columns)
    return sheet


class Showcase(QWidget):
    def __init__(self) -> None:
        super().__init__()
        from forgem.ui import icons
        from forgem.ui.tabs import ModernTabWidget
        from forgem.ui.widgets import flat_tree, style_button_box
        self.setWindowTitle("ForgeM component showcase")
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)
        row = 0

        def put(label: str, *widgets: QWidget) -> None:
            nonlocal row
            grid.addWidget(_section(label), row, 0, Qt.AlignTop | Qt.AlignLeft)
            line = QHBoxLayout()
            line.setSpacing(8)
            for w in widgets:
                line.addWidget(w)
            line.addStretch(1)
            grid.addLayout(line, row, 1)
            row += 1

        # buttons
        primary = QPushButton("Build")
        primary.setProperty("primary", True)
        neutral = QPushButton("Cancel")
        hover = _hover(QPushButton("Hovered"))
        pressed = QPushButton("Pressed")
        pressed.setDown(True)
        flat = QPushButton("Flat")
        flat.setProperty("flat", True)
        danger = QPushButton("Delete")
        danger.setProperty("variant", "danger")
        disabled = QPushButton("Disabled")
        disabled.setEnabled(False)
        put("BUTTONS", primary, neutral, hover, pressed, flat, danger, disabled)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Discard)
        style_button_box(box)
        about_box = QDialogButtonBox(QDialogButtonBox.Close)
        style_button_box(about_box)
        put("DIALOG BUTTONS", box, about_box)

        # tool bar built like the IDE's: icon-only actions, labelled key actions, one primary
        from forgem.ui.design import SIZE
        tb = QToolBar()
        tb.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
        for name, text in (("new", "New"), ("open", "Open"), ("save", "Save")):
            tb.addAction(icons.icon(name), text)
        tb.addSeparator()
        labelled = {}
        for name, text, lab in (("build", "Build", True), ("rebuild", "Rebuild All", False), ("clean", "Clean", False),
                                ("download", "Flash", True), ("debug", "Start Debug", True),
                                ("simulate", "Simulate", False)):
            if name in ("download", "debug"):
                tb.addSeparator()
            a = tb.addAction(icons.icon(name), text)
            b = tb.widgetForAction(a)
            if lab:
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.setProperty("labelled", True)
            labelled[name] = b
            hue = {"build": "build", "rebuild": "build", "download": "flash",
                   "debug": "debug", "simulate": "sim"}.get(name)
            if hue:
                b.setProperty("hue", hue)
        labelled["debug"].setProperty("primary", True)
        tb.addSeparator()
        strip = QFrame()
        strip.setObjectName("execStrip")
        sl = QHBoxLayout(strip)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(1)
        for name in ("run", "halt", "step_over", "step_into", "step_out", "reset"):
            b = QToolButton()
            b.setIcon(icons.icon(name))
            b.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
            b.setAutoRaise(True)
            if name in ("run", "halt"):
                b.setProperty("hue", "run" if name == "run" else "pause")
            sl.addWidget(b)
        tb.addWidget(strip)
        put("TOOL BAR", tb)
        hov = _hover(QToolButton())
        hov.setIcon(icons.icon("build"))
        hov.setText("Build")
        hov.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        hov.setProperty("labelled", True)
        prs = QToolButton()
        prs.setIcon(icons.icon("build"))
        prs.setText("Build")
        prs.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        prs.setProperty("labelled", True)
        prs.setDown(True)
        reb = _hover(QToolButton())
        reb.setIcon(icons.icon("rebuild"))
        dis = QToolButton()
        dis.setIcon(icons.icon("stop"))
        dis.setEnabled(False)
        state_bar = QToolBar()
        state_bar.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
        for b in (hov, prs, reb, dis):
            if b is not dis:
                b.setProperty("hue", "build")
            state_bar.addWidget(b)
        put("TOOL STATES", state_bar)

        icon_btns = []
        for name in ("clear", "export", "settings", "find", "refresh", "close"):
            b = QToolButton()
            b.setIcon(icons.icon(name))
            b.setToolTip(name)
            icon_btns.append(b)
        _hover(icon_btns[1])
        menu_btn = QToolButton()
        menu_btn.setText("Menu")
        menu_btn.setPopupMode(QToolButton.InstantPopup)
        menu_btn.setMenu(QMenu(menu_btn))
        put("ICON BUTTONS", *icon_btns, menu_btn)

        # inputs
        e1 = QLineEdit()
        e1.setPlaceholderText("Add watch expression (e.g. g_ticks)")
        e2 = QLineEdit("0x20000000")
        e2.setProperty("error", False)
        e3 = _hover(QLineEdit("hovered"))
        e4 = QLineEdit("invalid value")
        e4.setProperty("error", True)
        e5 = QLineEdit("disabled")
        e5.setEnabled(False)
        self.focused = e2
        put("TEXT FIELDS", e1, e2, e3, e4, e5)

        c1 = QComboBox()
        c1.addItems(["Debug", "Release", "Size-optimised"])
        c2 = QComboBox()
        c2.setEditable(True)
        c2.addItems(["STM32F103C8", "nRF52832"])
        c3 = _hover(QComboBox())
        c3.addItems(["5 s"])
        c4 = QComboBox()
        c4.addItems(["Disabled"])
        c4.setEnabled(False)
        s1 = QSpinBox()
        s1.setRange(5, 2000)
        s1.setValue(200)
        s1.setSuffix(" Hz")
        s2 = QDoubleSpinBox()
        s2.setRange(0, 1000)
        s2.setValue(2.5)
        s2.setSuffix(" ms")
        s3 = QSpinBox()
        s3.setRange(0, 10)
        s3.setValue(10)                         # at maximum: the up arrow shows 'off'
        s4 = QSpinBox()
        s4.setEnabled(False)
        put("DROPDOWNS", c1, c2, c3, c4)
        short = QComboBox()                     # the Debug/Release case: the popup is sized by its items
        short.addItems(["Debug", "Release"])
        short.setMinimumWidth(0)
        short.setFixedWidth(96)
        long_combo = QComboBox()                # one long item: the popup widens, the field does not
        long_combo.addItems(["SWD", "JTAG", "SWD via CMSIS-DAP v2 (bulk endpoint, 4 MHz, connect under reset)"])
        long_combo.setFixedWidth(150)
        put("DROPDOWN EDGES", short, long_combo)
        self.short_combo, self.long_combo = short, long_combo
        put("NUMERIC", s1, s2, s3, s4)
        self.combo = c1

        from forgem.ui.message import ForgeMessage, save_changes_dialog
        save_prompt = QPushButton("Unsaved changes…")
        save_prompt.clicked.connect(lambda: save_changes_dialog(self, "main.c").exec())
        warning_prompt = QPushButton("Warning…")
        warning_prompt.clicked.connect(lambda: ForgeMessage(
            self, "warning", "No target selected", "Select a build target before programming a board.").exec())
        error_prompt = QPushButton("Error…")
        error_prompt.clicked.connect(lambda: ForgeMessage(
            self, "error", "Programming failed", "The probe could not connect to the board.",
            "Check the cable and target power, then try again.").exec())
        put("MESSAGE DIALOGS", save_prompt, warning_prompt, error_prompt)

        # checks and radios
        k1 = QCheckBox("Unchecked")
        k2 = QCheckBox("Checked")
        k2.setChecked(True)
        k3 = QCheckBox("Partial")
        k3.setTristate(True)
        k3.setCheckState(Qt.PartiallyChecked)
        k4 = _hover(QCheckBox("Hovered"))
        k5 = QCheckBox("Disabled")
        k5.setChecked(True)
        k5.setEnabled(False)
        r1 = QRadioButton("Radio")
        r2 = QRadioButton("Selected")
        r2.setChecked(True)
        put("CHECKS", k1, k2, k3, k4, k5, r1, r2)

        # tabs (the editor's own tab widget)
        tabs = ModernTabWidget()
        tabs.tabBar().setObjectName("editorTabs")
        for n in ("main.c", "startup_stm32f103.s", "FreeRTOSConfig.h"):
            tabs.addTab(QFrame(), icons.file_icon(n), n)
        tabs.tabBar().set_modified(2, True)
        tabs.tabBar().hovered = 1
        close_btn = tabs.tabBar().tabButton(1, tabs.tabBar().ButtonPosition.RightSide)
        if close_btn is not None:
            _hover(close_btn)            # the red close state, on the hovered tab
        tabs.setFixedHeight(80)
        tabs.setMinimumWidth(520)
        put("EDITOR TABS", tabs)

        from forgem.ui import filetypes
        put("FILE ICONS", _icon_sheet(ICON_SAMPLES, filetypes.file_icon, 5))
        pairs = [n for name in FOLDER_SAMPLES for n in (name, name + "/")]
        put("FOLDER ICONS", _icon_sheet(
            pairs, lambda n: filetypes.folder_icon(n.rstrip("/"), expanded=n.endswith("/")), 8))

        # the editor's real find bar on a real editor, with live matches
        from forgem.ui.editor import CodeEditor, EditorTabs
        finder = EditorTabs()
        sample = CodeEditor()
        sample.setPlainText("volatile uint32_t g_count;\n\nvoid SysTick_Handler(void)\n{\n"
                            "    g_count++;\n    if (g_count % 1000 == 0) { toggle_led(); }\n}\n")
        finder.tabs.addTab(sample, filetypes.file_icon("main.c"), "main.c")
        finder.setFixedSize(640, 250)
        finder.find_bar.open(replace=True)
        finder.find_bar.find_edit.setText("g_count")
        finder.find_bar.replace_edit.setText("g_ticks")
        finder.find_bar.find_next()             # run the (debounced) search now: highlights + counter
        finder.find_bar.replace_panel.show()    # find_next on a hidden bar reopens it in find-only mode
        finder.find_bar.word_box.setChecked(True)   # one option on, the rest off
        self.finder = finder
        put("FIND AND REPLACE", finder)

        # an inspector list
        tree = flat_tree(["Name", "Value", "Type"])
        group = QTreeWidgetItem(["Locals", "", ""])
        tree.addTopLevelItem(group)
        for n, v, t in (("count", "12", "int"), ("ptr", "0x20000010", "uint8_t *"), ("flag", "", "")):
            group.addChild(QTreeWidgetItem([n, v, t]))
        group.setExpanded(True)
        tree.setCurrentItem(group.child(1))
        tree.setFixedSize(420, 130)
        self.tree = tree
        put("INSPECTOR", tree)

        # a stand-alone panel's header (the real DockHeader on a real dock)
        from PySide6.QtWidgets import QDockWidget
        from forgem.ui.widgets import DockHeader
        dock = QDockWidget("Project")
        dock.setTitleBarWidget(DockHeader(dock))
        dock.setWidget(QFrame())
        dock.setFixedSize(300, 70)
        put("PANEL HEADER", dock)

        # status chips: a word and an icon for every state, never a progress bar as a label
        from forgem.ui.widgets import StatusChip, Stepper
        put("STATUS", *(StatusChip(kind, text) for kind, text in (
            ("installed", "Installed"), ("not_installed", "Not installed"), ("update", "Update available"),
            ("repair", "Repair required"), ("busy", "Installing"), ("failed", "Failed"))))

        # steppers: two separate targets around a real spin box; at a limit the button is disabled
        mid = Stepper(1, 16, 1, " columns", name="Tab width")
        mid.setValue(4)
        at_limit = Stepper(60, 250, 10, "%", name="Editor zoom")
        at_limit.setValue(250)
        off = Stepper(0, 128, 1, "", "Automatic", "Parallel jobs")
        off.setEnabled(False)
        _hover(mid.plus)
        put("STEPPERS", mid, at_limit, off)

        # preference rows exactly as Preferences builds them: default, modified, invalid
        from forgem.ui.preferences import PrefRow, category
        prefs = {p.key: p for p in category("editor").prefs + category("toolchains").prefs}
        plain = PrefRow(prefs["editor_auto_indent"], True, True)
        changed = PrefRow(prefs["tab_width"], 4, 4)
        changed.set_value(2, emit=True)
        invalid = PrefRow(prefs["toolchain_prefix"], "", "arm-none-eabi-")
        invalid.refresh_state()
        rows = QWidget()
        col = QVBoxLayout(rows)
        col.setContentsMargins(0, 0, 0, 0)
        for pref_row in (plain, changed, invalid):
            col.addWidget(pref_row)
        rows.setFixedWidth(560)
        put("PREFERENCE ROWS", rows)

        # Tool Manager rows: an installed system package and a missing installable tool
        from forgem.core import tools
        from forgem.ui.tool_manager import ToolRow
        installed = tools.ToolStatus(tools.SPEC["gdb"], "/usr/bin/gdb-multiarch", "16.3", tools.Ownership.SYSTEM,
                                     tools.ToolState.INSTALLED)
        missing = tools.ToolStatus(tools.SPEC["pyocd"])
        tool_rows = QWidget()
        col = QVBoxLayout(tool_rows)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(ToolRow(installed, True))
        col.addWidget(ToolRow(missing, True, offer="Install adds the system package python3-pyocd"))
        tool_rows.setFixedWidth(720)
        put("TOOL ROWS", tool_rows)

        link = QPushButton("github.com/orcalinux/forgem")
        link.setProperty("link", True)
        put("LINK", link)

        from forgem.ui.widgets import WrapLabel
        short = WrapLabel("Simulation core-only")
        wrapped = WrapLabel("No mapped simulator matches the selected device and its memory layout.")
        wrapped.setMaximumWidth(240)
        put("WRAPPING LABELS", short, wrapped)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        title = QLabel("ForgeM components")
        title.setProperty("role", "title")
        outer.addWidget(title)
        outer.addLayout(grid)
        outer.addStretch(1)

    def menu_picture(self):
        """A rendered menu with checkable items, a sub-menu, shortcuts and a disabled item."""
        from forgem.ui import icons
        m = QMenu()
        m.addSection("Panels")
        for name, on in (("Project", True), ("Watch", True), ("Memory", False)):
            a = m.addAction(name)
            a.setCheckable(True)
            a.setChecked(on)
        m.addSeparator()
        a = m.addAction(icons.icon("layout_reset"), "Reset Layout to Default")
        sub = m.addMenu("Theme")
        sub.addAction("Dark")
        m.addAction(icons.icon("build"), "Build").setShortcut("F7")
        m.addAction("Disabled item").setEnabled(False)
        m.setActiveAction(a)
        m.adjustSize()
        return m.grab()


def _shots(app, folder: str) -> int:
    """Both themes, one picture each plus the menu, for comparing before a change ships."""
    from forgem.ui import themes
    os.makedirs(folder, exist_ok=True)
    for theme in ("dark", "light"):
        themes.apply_theme(app, theme)
        w = Showcase()
        from forgem.ui.widgets import install_dialog_polisher
        install_dialog_polisher(app)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(w)
        area.resize(1280, 900)
        area.show()
        w.tree.setFocus()
        for _ in range(20):
            app.processEvents()
        out = os.path.join(os.path.abspath(folder), f"showcase-{theme}.png")
        w.grab().save(out)                      # the whole gallery, not just the visible part
        w.menu_picture().save(os.path.join(os.path.abspath(folder), f"showcase-{theme}-menu.png"))
        w.combo.showPopup()
        for _ in range(8):
            app.processEvents()
        w.combo.view().window().grab().save(os.path.join(folder, f"showcase-{theme}-dropdown.png"))
        w.combo.hidePopup()
        for tag, combo in (("short", w.short_combo), ("long", w.long_combo)):
            combo.showPopup()
            for _ in range(8):
                app.processEvents()
            combo.view().window().grab().save(os.path.join(folder, f"showcase-{theme}-dropdown-{tag}.png"))
            combo.hidePopup()
        from forgem.ui.message import save_changes_dialog
        prompt = save_changes_dialog(w, "stm32f4xx_hal_peripheral_clock_configuration_overrides.c")
        prompt.show()
        for _ in range(8):
            app.processEvents()
        prompt.grab().save(os.path.join(folder, f"showcase-{theme}-unsaved.png"))
        prompt.close()
        prompt.deleteLater()
        print(f"saved {out}")
        area.close()
        area.deleteLater()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ForgeM component showcase (developers)")
    ap.add_argument("--theme", default="dark", choices=["dark", "light", "system"])
    ap.add_argument("--screenshot", default="", help="save a picture here and quit")
    ap.add_argument("--shots", default="", help="save showcase-<theme>.png and showcase-<theme>-menu.png "
                                                "in this folder for both themes, then quit")
    args = ap.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from forgem.ui import themes
    if args.shots:
        return _shots(app, args.shots)
    themes.apply_theme(app, args.theme)
    from forgem.ui.widgets import install_dialog_polisher
    install_dialog_polisher(app)
    w = Showcase()
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(w)
    area.resize(1280, 760)
    area.show()
    w.focused.setFocus()
    w.tree.setFocus()
    if args.screenshot:
        def shoot() -> None:
            out = os.path.abspath(args.screenshot)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            area.grab().save(out)
            w.menu_picture().save(os.path.splitext(out)[0] + "-menu.png")
            print(f"saved {out}")
            app.quit()
        QTimer.singleShot(300, shoot)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
