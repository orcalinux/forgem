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

        # tool bar with the real icons
        tb = QToolBar()
        tb.setIconSize(QSize(18, 18))
        for name, text in (("new", "New"), ("open", "Open"), ("save", "Save")):
            tb.addAction(icons.icon(name), text)
        tb.addSeparator()
        for name, text, labelled in (("build", "Build", True), ("rebuild", "Rebuild All", False),
                                     ("download", "Download to Board", True)):
            a = tb.addAction(icons.icon(name), text)
            if labelled:
                b = tb.widgetForAction(a)
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.setProperty("primary", True)
        tb.addSeparator()
        for name in ("run", "halt", "step_over", "step_into", "step_out", "reset"):
            tb.addAction(icons.icon(name), name)
        _hover(tb.widgetForAction(tb.actions()[4]))
        dis = tb.addAction(icons.icon("stop"), "Stop")
        dis.setEnabled(False)
        put("TOOL BAR", tb)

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
        put("COMBO / SPIN", c1, c2, c3, c4, s1, s2, s3, s4)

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
        tabs.setFixedHeight(80)
        tabs.setMinimumWidth(520)
        put("EDITOR TABS", tabs)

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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ForgeM component showcase (developers)")
    ap.add_argument("--theme", default="dark", choices=["dark", "light", "system"])
    ap.add_argument("--screenshot", default="", help="save a picture here and quit")
    args = ap.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from forgem.ui import themes
    themes.apply_theme(app, args.theme)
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
