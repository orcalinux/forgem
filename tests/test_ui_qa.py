"""Phase-2 UI quality checks, driven with QtTest where it helps (offscreen).

Covers: continuous row rendering (no per-cell boxes), the row focus marker, inline
cell editing, icon states and HiDPI pixmaps, the editor tab list, real key/mouse
input for tabs and popups, the debugger value hover and its stale answers,
repeated theme switching, repeated window creation and destruction, and that the
command line never imports the GUI.
"""

import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QHelpEvent, QIcon  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow, QTreeWidgetItem  # noqa: E402

from forgem.ui import themes, transient  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    transient.manager()
    return a


def spin(app, n=5):
    for _ in range(n):
        app.processEvents()


def close_widget(app, w):
    w.close()
    w.deleteLater()
    spin(app)


# ----------------------------------------------------------- inspector rows
def make_watch_like(app):
    from forgem.ui.widgets import flat_tree
    t = flat_tree(["Name", "Value", "Type"])
    t.resize(480, 200)
    group = QTreeWidgetItem(["Locals", "", ""])
    t.addTopLevelItem(group)
    for name, value, typ in (("count", "12", "int"), ("ptr", "0x20000010", "uint8_t *"), ("flag", "", "")):
        group.addChild(QTreeWidgetItem([name, value, typ]))
    group.setExpanded(True)
    t.show()
    spin(app)
    return t, group


def test_selected_row_is_one_continuous_surface(app):
    t, group = make_watch_like(app)
    try:
        row = group.child(2)                      # "flag": its Value and Type cells are empty
        t.setCurrentItem(row)
        t.setFocus()
        spin(app)
        img = t.viewport().grab().toImage()
        rect = t.visualItemRect(row)
        y = rect.center().y()
        dpr = img.devicePixelRatio()
        sel = QColor(themes.current().p.selected)
        # sample across every column, the gaps between columns and the empty cells
        xs = list(range(t.columnViewportPosition(1) - 3, t.viewport().width() - 4, 7))
        def near(c, ref, tol=3):
            return all(abs(a - b) <= tol for a, b in zip(c.getRgb()[:3], ref.getRgb()[:3]))
        colours = [img.pixelColor(int(x * dpr), int(y * dpr)) for x in xs]
        assert all(near(c, sel) for c in colours), {c.name() for c in colours}   # no borders, boxes or gaps
        # the row above is not tinted: selection stays on its row
        above = img.pixelColor(int(xs[3] * dpr), int((rect.top() - 4) * dpr))
        assert not near(above, sel)
    finally:
        close_widget(app, t)


def test_keyboard_focus_marker_is_row_level(app):
    t, group = make_watch_like(app)
    try:
        t.setFocus()
        t.setCurrentItem(group.child(0))
        QTest.keyClick(t, Qt.Key_Down)                    # keyboard navigation still works
        spin(app)
        assert t.currentItem() is group.child(1)
        img = t.viewport().grab().toImage()
        dpr = img.devicePixelRatio()
        r = t.visualItemRect(group.child(1))
        assert img.pixelColor(0, int(r.center().y() * dpr)).name() == QColor(themes.current().p.focus).name()
        assert img.pixelColor(0, int(t.visualItemRect(group.child(0)).center().y() * dpr)).name() != \
            QColor(themes.current().p.focus).name()
    finally:
        close_widget(app, t)


def test_editable_cells_still_edit_in_place(app):
    t, group = make_watch_like(app)
    try:
        it = group.child(0)
        it.setFlags(it.flags() | Qt.ItemIsEditable)
        t.editItem(it, 1)
        spin(app)
        from PySide6.QtWidgets import QLineEdit
        editor = t.viewport().findChild(QLineEdit)
        assert editor is not None and editor.isVisible() and editor.objectName() == "cellEditor"
        assert editor.geometry().height() == t.visualItemRect(it).height()     # fits the row, no jump
        editor.selectAll()
        QTest.keyClicks(editor, "42")
        QTest.keyClick(editor, Qt.Key_Return)
        spin(app)
        assert it.text(1) == "42"
    finally:
        close_widget(app, t)


def test_row_height_follows_the_font(app):
    from forgem.ui.widgets import row_height
    small, big = QApplication.font(), QApplication.font()
    big.setPointSizeF(small.pointSizeF() * 2)
    assert row_height(big) > row_height(small) >= 20
    t, group = make_watch_like(app)
    try:
        assert t.visualItemRect(group.child(0)).height() >= row_height(t.font())
    finally:
        close_widget(app, t)


# ------------------------------------------------------------------ icons
def test_icons_have_states_and_render_for_hidpi(app):
    from forgem.ui import icons
    ic = icons.icon("build")
    normal = ic.pixmap(QSize(18, 18), 2.0, QIcon.Normal)
    disabled = ic.pixmap(QSize(18, 18), 2.0, QIcon.Disabled)
    active = ic.pixmap(QSize(18, 18), 2.0, QIcon.Active)
    assert normal.devicePixelRatio() == 2.0 and normal.width() == 36     # sharp on a 2x screen
    assert normal.toImage() != disabled.toImage() and normal.toImage() != active.toImage()
    img = disabled.toImage()
    dis_max = max(img.pixelColor(x, y).alpha() for x in range(img.width()) for y in range(img.height()))
    n_img = normal.toImage()
    assert dis_max < 0.75 * max(n_img.pixelColor(x, y).alpha() for x in range(36) for y in range(36))
    assert icons.render("app", 64).width() == 64
    themes.apply_theme(app, "light")
    assert icons.icon("build") is not ic                 # new colours after a theme change
    themes.apply_theme(app, "dark")


# ------------------------------------------------------------------- tabs
@pytest.fixture
def editors(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    w = QMainWindow()
    tabs = EditorTabs()
    w.setCentralWidget(tabs)
    w.resize(700, 400)
    for i in range(12):
        p = tmp_path / f"module_{i:02d}.c"
        p.write_text("int g_counter;\nstruct s { int a; } g_s;\nint main(void) { return g_counter + g_s.a; }\n")
        tabs.open_file(str(p))
    w.show()
    spin(app)
    yield w, tabs
    transient.dismiss_all()
    close_widget(app, w)


def test_tab_list_button_lists_every_open_file(app, editors):
    _w, tabs = editors
    tw = tabs.tabs
    assert tw.list_button.isVisible()
    tw._fill_menu()
    actions = tw._menu.actions()
    assert len(actions) == 12 and [a for a in actions if a.isChecked()][0].text() == tw.tabText(tw.currentIndex())
    actions[3].trigger()
    assert tw.currentIndex() == 3


def test_click_switches_and_close_button_closes(app, editors):
    from PySide6.QtWidgets import QTabBar
    _w, tabs = editors
    bar = tabs.tabs.tabBar()
    tabs.tabs.setCurrentIndex(0)
    spin(app)
    QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, bar.tabRect(1).center())
    assert tabs.tabs.currentIndex() == 1
    n = bar.count()
    btn = bar.tabButton(1, QTabBar.RightSide)
    QTest.mouseClick(btn, Qt.LeftButton)
    spin(app)
    assert bar.count() == n - 1
    # every remaining tab has exactly one close button, and none overlaps the tab text
    for i in range(bar.count()):
        b = bar.tabButton(i, QTabBar.RightSide)
        assert b is not None and bar.tabButton(i, QTabBar.LeftSide) is None
        assert bar.tabRect(i).contains(b.geometry())


def test_close_button_never_changes_tab_width(app, editors):
    from PySide6.QtWidgets import QTabBar
    _w, tabs = editors
    bar = tabs.tabs.tabBar()
    w0 = bar.tabRect(2).width()
    btn = bar.tabButton(2, QTabBar.RightSide)
    btn.modified = True                                    # dot instead of ×
    btn.update()
    bar.hovered = 2
    spin(app)
    assert bar.tabRect(2).width() == w0


# --------------------------------------------------- popups via real input
def hover_at(app, ed, word):
    block = ed.document().findBlockByNumber(0)
    col = block.text().index(word) + 1
    from PySide6.QtGui import QTextCursor
    c = QTextCursor(block)
    c.setPosition(block.position() + col)
    pos = ed.cursorRect(c).center()
    QApplication.sendEvent(ed.viewport(), QHelpEvent(QEvent.ToolTip, pos, ed.viewport().mapToGlobal(pos)))
    spin(app, 2)


def test_escape_key_closes_hover(app, editors):
    _w, tabs = editors
    ed = tabs.current_editor()
    ed.hover_text = lambda pos: "<b>int g_counter</b>"
    hover_at(app, ed, "g_counter")
    assert ed.hover_visible()
    ed.setFocus()
    QTest.keyClick(ed, Qt.Key_Escape)
    assert not ed.hover_visible() and not transient.manager().visible_popups()


def test_tab_change_by_keyboard_shortcut_closes_hover(app, editors):
    _w, tabs = editors
    ed = tabs.current_editor()
    ed.hover_text = lambda pos: "<b>int g_counter</b>"
    hover_at(app, ed, "g_counter")
    assert ed.hover_visible()
    QTest.mouseClick(tabs.tabs.tabBar(), Qt.LeftButton, Qt.NoModifier, tabs.tabs.tabBar().tabRect(0).center())
    spin(app)
    assert not transient.manager().visible_popups()


def test_debugger_value_hover_and_stale_answers(app, editors):
    _w, tabs = editors
    ed = tabs.current_editor()
    pending = []
    tabs.set_evaluator(lambda expr, cb: pending.append((expr, cb)))
    ed.hover_text = lambda pos: ""
    # 1. a normal answer fills in the value
    hover_at(app, ed, "g_counter")
    assert ed.hover_visible() and pending[-1][0] == "g_counter"
    pending[-1][1]("41")
    assert "41" in ed._hover.label.text()
    # 2. the answer arrives after the user minimized / switched apps: dropped
    hover_at(app, ed, "g_counter")
    expr, cb = pending[-1]
    transient.manager()._state_changed(Qt.ApplicationInactive)
    cb("99")
    assert not ed.hover_visible() and not transient.manager().visible_popups()
    # 3. the mouse moved to another word before the first answer came back: dropped
    hover_at(app, ed, "g_counter")
    cb_old = pending[-1][1]
    line = ed.document().findBlockByNumber(1)
    from PySide6.QtGui import QTextCursor
    c = QTextCursor(line)
    c.setPosition(line.position() + line.text().index("g_s") + 1)
    pos = ed.cursorRect(c).center()
    QApplication.sendEvent(ed.viewport(), QHelpEvent(QEvent.ToolTip, pos, ed.viewport().mapToGlobal(pos)))
    assert pending[-1][0] == "g_s"
    cb_old("123")
    assert "123" not in ed._hover.label.text()
    # 4. the debug session ends (or the target runs): the card goes and no new request is made
    n = len(pending)
    tabs.set_evaluator(None)
    assert not transient.manager().visible_popups()
    hover_at(app, ed, "g_counter")
    assert len(pending) == n and ed.evaluator is None


def test_debug_word_follows_member_chains(app, editors):
    _w, tabs = editors
    ed = tabs.current_editor()
    ed.setPlainText("x = dev->regs.ctrl + g_s.a;")
    from PySide6.QtGui import QTextCursor
    block = ed.document().firstBlock()

    def word_at(sub, off=1):
        c = QTextCursor(block)
        c.setPosition(block.text().index(sub) + off)
        return ed._debug_word_at(ed.cursorRect(c).center())

    assert word_at("dev") == "dev"
    assert word_at("regs") == "dev->regs"
    assert word_at("ctrl") == "dev->regs.ctrl"
    assert word_at("a;", 0) == "g_s.a"


# -------------------------------------------------------- churn and themes
def test_repeated_theme_switching_keeps_everything_consistent(app):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    s = Settings()
    s.save = lambda: None
    w = MainWindow(s)
    w.show()
    spin(app)
    try:
        for name in ("light", "dark", "system", "light", "dark"):
            w.apply_theme(name)
            spin(app, 2)
            t = themes.current()
            assert app.palette().window().color().name().lower() == t.p.panel.lower()
            assert t.p.panel.lower() in app.styleSheet().lower()
        assert themes.current().dark
    finally:
        w.intel.shutdown()
        close_widget(app, w)


def test_repeated_window_and_editor_churn(app, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.editor import EditorTabs
    from forgem.ui.main_window import MainWindow
    for _ in range(4):
        s = Settings()
        s.save = lambda: None
        w = MainWindow(s)
        w.show()
        spin(app, 3)
        w.intel.shutdown()
        close_widget(app, w)
    tabs = EditorTabs()
    tabs.show()
    p = tmp_path / "churn.c"
    p.write_text("int v;\n")
    for _ in range(25):
        ed = tabs.open_file(str(p))
        assert ed.show_hover(ed.viewport().mapToGlobal(QPoint(5, 5)), "v")
        assert tabs.close_tab(tabs.tabs.currentIndex())
        spin(app, 2)
    assert tabs.tabs.count() == 0 and not transient.manager().visible_popups()
    close_widget(app, tabs)


# ------------------------------------------------------- architecture
def test_command_line_does_not_import_the_gui():
    code = "import sys, forgem.cli; print(any(m.startswith('PySide6') for m in sys.modules))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert out.returncode == 0 and out.stdout.strip() == "False", out.stderr


def test_changed_values_recolour_on_theme_switch(app):
    from forgem.ui.debug_views import WatchView, _mark_changed
    v = WatchView()
    v.set_watches(["g_ticks"])
    it = v.watch_item.child(0)
    _mark_changed(it, 1, True)
    themes.apply_theme(app, "light")
    v.retheme()
    assert it.foreground(1).color().name().lower() == themes.current().p.changed.lower()
    assert v.locals_item.foreground(1).color().name().lower() == themes.current().muted_text.lower()
    themes.apply_theme(app, "dark")
    v.retheme()
    assert it.foreground(1).color().name().lower() == themes.current().p.changed.lower()
    v.deleteLater()
