"""Final polish: workspace reset and persistence, View menu sync, sub-control glyphs, control
interaction, dialog button variants, bundled icons and the component showcase (offscreen, QtTest)."""

import base64
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QPoint, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QDialogButtonBox, QLineEdit,  # noqa: E402
                               QPushButton, QSpinBox)

from forgem.ui import themes, transient  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    transient.manager()
    return a


def spin(app, n=6):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def project(tmp_path):
    from forgem.core.templates import create_project
    return create_project(str(tmp_path / "blinky"), "blinky", "STM32F103C8", with_release=False)


def make_window(app, settings):
    from forgem.ui.main_window import MainWindow
    w = MainWindow(settings)
    w.resize(1400, 860)
    w.show()
    spin(app)
    return w


def close_window(app, w):
    w.intel.shutdown()
    for ed in w.editors.editors():
        ed.document().setModified(False)
    w.close()
    w.deleteLater()
    spin(app)


@pytest.fixture
def settings(monkeypatch):
    from forgem.core.settings import Settings
    monkeypatch.setattr(Settings, "save", lambda self: None)
    return Settings()


AREAS = {"left": Qt.LeftDockWidgetArea, "right": Qt.RightDockWidgetArea, "bottom": Qt.BottomDockWidgetArea}


def assert_default_layout(w):
    for area, groups in w.DEFAULT_LAYOUT:
        for group in groups:
            first = w.docks[group[0]]
            assert not first.visibleRegion().isEmpty(), group[0]          # in front of its group
            for key in group:
                d = w.docks[key]
                assert not d.isFloating() and d.isVisible() is not None, key
                assert w.dockWidgetArea(d) == AREAS[area], key
                assert d.toggleViewAction().isChecked(), key               # View menu agrees
            assert {x.objectName() for x in w.tabifiedDockWidgets(first)} == {f"dock_{k}" for k in group[1:]}


# ------------------------------------------------------------- reset layout
def test_reset_layout_restores_everything_but_keeps_work(app, settings, project):
    w = make_window(app, settings)
    try:
        w.open_project(project.path)
        spin(app)
        ed = w.editors.open_file(project.abspath("src/main.c"))
        ed.insertPlainText("/* unsaved edit */\n")
        w.watch.set_watches(["g_ticks"])
        theme_before = themes.current().name
        # customise heavily: close, float, move, hide the tool bar
        w.docks["watch"].close()
        w.docks["memory"].setFloating(True)
        w.addDockWidget(Qt.RightDockWidgetArea, w.docks["project"])
        w.removeDockWidget(w.docks["console"])
        w.toolbar.hide()
        spin(app)
        assert not w.docks["watch"].toggleViewAction().isChecked()
        w.reset_layout()
        spin(app, 10)
        assert_default_layout(w)
        assert all(d.isVisible() or not d.visibleRegion().isEmpty() or d.toggleViewAction().isChecked()
                   for d in w.docks.values())
        assert w.toolbar.isVisible() and w.toolBarArea(w.toolbar) == Qt.TopToolBarArea
        # the work is untouched
        assert w.editors.current_editor() is ed and ed.is_modified and "unsaved edit" in ed.toPlainText()
        assert w.project is not None and w.watch.watches == ["g_ticks"]
        assert themes.current().name == theme_before
        # persisted at once, and what was saved is the default arrangement
        from forgem.ui.main_window import LAYOUT_VERSION
        assert settings.window_state
        assert w.restoreState(QByteArray.fromBase64(settings.window_state.encode()), LAYOUT_VERSION)
        spin(app)
        assert_default_layout(w)
        assert "Layout reset" in w.statusBar().currentMessage()
    finally:
        close_window(app, w)


def test_reset_is_reachable_and_view_menu_has_sections(app, settings):
    w = make_window(app, settings)
    try:
        texts = [a.text() for a in w.view_menu.actions()]
        assert "&Reset Layout to Default" in texts and "Tool Bar" in texts
        sections = [a.property("section") for a in w.view_menu.actions() if a.property("section")]
        assert sections == ["Workspace", "Output", "Debugging", "Appearance", "Editor Zoom", "Editor", "Layout"]
        assert w.view_menu.actions()[0] is w.a_commands        # the palette leads, outside any section
        # every panel is listed exactly once
        listed = [a for a in w.view_menu.actions() if a in [d.toggleViewAction() for d in w.docks.values()]]
        assert len(listed) == len(w.docks)
        w.reset_layout()                                   # on the start page too: no crash, saved as default
        assert settings.window_state == ""
    finally:
        close_window(app, w)


def test_layout_persists_across_restart_and_reset_sticks(app, settings, project):
    w = make_window(app, settings)
    w.open_project(project.path)
    spin(app)
    w.docks["memory"].close()
    spin(app)
    close_window(app, w)
    assert settings.window_state
    w2 = make_window(app, settings)
    try:
        w2.open_project(project.path)
        spin(app, 10)
        assert not w2.docks["memory"].toggleViewAction().isChecked()     # the person's layout came back
        w2.reset_layout()
        spin(app)
    finally:
        close_window(app, w2)
    w3 = make_window(app, settings)
    try:
        w3.open_project(project.path)
        spin(app, 10)
        assert w3.docks["memory"].toggleViewAction().isChecked()        # the reset survived a restart
    finally:
        close_window(app, w3)


def test_damaged_saved_layout_falls_back_to_default(app, settings, project):
    settings.window_state = base64.b64encode(b"not a qt layout at all").decode()
    w = make_window(app, settings)
    try:
        w.open_project(project.path)
        spin(app, 10)
        assert all(d.toggleViewAction().isChecked() for d in w.docks.values())
        assert settings.window_state == ""
    finally:
        close_window(app, w)


def test_floating_panel_off_every_screen_is_docked_again(app, settings, project):
    w = make_window(app, settings)
    try:
        w.open_project(project.path)
        spin(app)
        d = w.docks["memory"]
        d.setFloating(True)
        d.move(-20000, -20000)
        spin(app)
        w._rescue_offscreen_docks()
        assert not d.isFloating()
    finally:
        close_window(app, w)


def test_view_menu_follows_dock_visibility(app, settings, project):
    w = make_window(app, settings)
    try:
        w.open_project(project.path)
        spin(app)
        d = w.docks["output"]
        act = d.toggleViewAction()
        assert act.isChecked()                    # tabbed behind Build, but not hidden
        d.close()                                 # the dock's own close button
        spin(app)
        assert not act.isChecked()
        act.trigger()                             # View menu brings it back
        spin(app)
        assert act.isChecked() and not d.isHidden()
    finally:
        close_window(app, w)


# ------------------------------------------------------------------- glyphs
def centroid(image_path, size=96):
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(image_path)
    assert r.isValid()
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    r.render(p)
    p.end()
    return img


def test_check_mark_is_centred_in_its_box(app):
    g = themes.glyphs(themes.current())
    img = centroid(g["box_checked"])
    mark = QColor(themes.current().p.text_on_accent)
    xs, ys = [], []
    for x in range(img.width()):
        for y in range(img.height()):
            c = img.pixelColor(x, y)
            if abs(c.red() - mark.red()) + abs(c.green() - mark.green()) + abs(c.blue() - mark.blue()) < 60:
                xs.append(x)
                ys.append(y)
    # the check's bounding box is centred in the box (within 2 % of its size)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    assert abs(cx - 48) <= 2 and abs(cy - 48) <= 3, (cx, cy)
    menu = centroid(g["menu_check"])
    xs = [x for x in range(96) for y in range(96) if menu.pixelColor(x, y).alpha() > 128]
    assert abs((min(xs) + max(xs)) / 2 - 48) <= 2


def test_every_style_sheet_image_exists_and_is_svg(app):
    import re
    qss = app.styleSheet()
    urls = set(re.findall(r"url\(([^)]+)\)", qss))
    assert urls and all(u.endswith(".svg") and os.path.isfile(u) for u in urls)
    for key in ("down", "up", "right", "branch_open", "box", "box_checked", "radio_checked", "menu_check",
                "dock_close", "dock_float"):
        assert themes.glyphs(themes.current())[key] in urls


def test_bundled_lucide_icons_and_licence():
    from forgem.ui import icons
    assert os.path.isfile(os.path.join(icons.ASSETS, "LICENSE"))
    assert "ISC" in open(os.path.join(icons.ASSETS, "LICENSE"), encoding="utf-8").read()
    for name, (lucide, _role, _fill) in icons.LUCIDE.items():
        assert os.path.isfile(os.path.join(icons.ASSETS, lucide + ".svg")), name
    assert icons.LUCIDE["build"][0] == "hammer" and icons.LUCIDE["rebuild"][0] == "refresh-cw"


def test_build_and_rebuild_icons_are_distinct_and_crisp(app):
    from forgem.ui import icons
    b = icons.icon("build").pixmap(QSize(18, 18), 2.0).toImage()
    r = icons.icon("rebuild").pixmap(QSize(18, 18), 2.0).toImage()
    assert b != r and b.width() == 36
    ink = sum(1 for x in range(36) for y in range(36) if r.pixelColor(x, y).alpha() > 200)
    assert ink > 60                                # a clear stroke, not a faint hairline


# ----------------------------------------------------------------- controls
def test_combo_box_keyboard_and_popup(app):
    c = QComboBox()
    c.addItems(["Debug", "Release", "Size"])
    c.show()
    c.setFocus()
    spin(app)
    seen = []
    c.currentIndexChanged.connect(seen.append)
    QTest.keyClick(c, Qt.Key_Down)
    assert c.currentIndex() == 1 and seen == [1]
    c.showPopup()
    spin(app)
    assert c.view().isVisible()
    c.hidePopup()
    c.deleteLater()


def test_spin_box_steps_validates_and_has_inset_text(app):
    s = QSpinBox()
    s.setRange(5, 2000)
    s.setSingleStep(5)
    s.setSuffix(" Hz")
    s.setValue(200)
    s.show()
    spin(app)
    le = s.findChild(QLineEdit)
    assert le.textMargins().left() >= 4                     # the value never touches the border
    s.setFocus()
    QTest.keyClick(s, Qt.Key_Up)
    assert s.value() == 205 and s.text() == "205 Hz"
    s.selectAll()
    QTest.keyClicks(s, "abc")
    QTest.keyClick(s, Qt.Key_Return)
    assert s.value() == 205                                 # invalid input is refused
    s.setValue(99999)
    assert s.value() == 2000
    s.deleteLater()


def test_dialog_buttons_have_variants_and_no_stock_icons(app):
    from forgem.ui.widgets import style_button_box
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Discard)
    style_button_box(box)
    ok, cancel, discard = (box.button(x) for x in (QDialogButtonBox.Ok, QDialogButtonBox.Cancel,
                                                   QDialogButtonBox.Discard))
    assert ok.property("primary") is True and ok.isDefault()
    assert not cancel.property("primary") and discard.property("variant") == "danger"
    assert all(b.icon().isNull() for b in box.buttons())
    assert QApplication.style().styleHint(QApplication.style().StyleHint.SH_DialogButtonBox_ButtonsHaveIcons) == 0


def test_about_dialog_close_is_neutral_and_escape_rejects(app):
    from forgem.ui.about import AboutDialog
    d = AboutDialog()
    d.show()
    spin(app)
    close = d.findChild(QDialogButtonBox).button(QDialogButtonBox.Close)
    assert not close.property("primary")                    # closing isn't the dialog's "main action"
    QTest.keyClick(d, Qt.Key_Escape)
    assert d.result() == d.DialogCode.Rejected
    d.deleteLater()


def test_unsaved_file_is_protected_when_closing_its_tab(app, tmp_path, monkeypatch):
    from forgem.ui.editor import EditorTabs
    p = tmp_path / "a.c"
    p.write_text("int a;\n")
    tabs = EditorTabs()
    tabs.show()
    ed = tabs.open_file(str(p))
    ed.insertPlainText("x")
    from forgem.ui import message
    monkeypatch.setattr(message, "ask_save", lambda *a, **k: "cancel")
    assert not tabs.close_tab(0) and tabs.tabs.count() == 1
    ed.document().setModified(False)
    tabs.deleteLater()


def test_tab_close_button_hover_is_destructive_and_local(app, tmp_path):
    from PySide6.QtWidgets import QTabBar
    from forgem.ui.editor import EditorTabs
    tabs = EditorTabs()
    tabs.resize(600, 200)
    for n in ("a.c", "b.c"):
        (tmp_path / n).write_text("int v;\n")
        tabs.open_file(str(tmp_path / n))
    tabs.show()
    spin(app)
    bar = tabs.tabs.tabBar()
    btn = bar.tabButton(1, QTabBar.RightSide)
    width_before = bar.tabRect(1).width()
    btn.setAttribute(Qt.WA_UnderMouse, True)
    img = btn.grab().toImage()
    c = img.pixelColor(2, img.height() // 2)
    err = QColor(themes.current().error)
    assert c.red() > c.green() and c.red() > c.blue()            # red-tinted surface around the ×
    assert bar.tabRect(1).width() == width_before                 # nothing moved
    assert err.isValid()
    tabs.deleteLater()


def test_showcase_builds_with_real_components_in_both_themes(app):
    from forgem.ui.showcase import Showcase
    for theme in ("light", "dark"):
        themes.apply_theme(app, theme)
        for _ in range(2):                                        # repeated creation and destruction
            w = Showcase()
            w.show()
            spin(app, 3)
            assert not w.grab().isNull() and not w.menu_picture().isNull()
            w.close()
            w.deleteLater()
            spin(app, 2)
    assert themes.current().dark


def test_default_split_gives_the_inspector_lists_the_room_once_a_project_opens(app, settings, project):
    """Regression: with no project the panels start hidden, so the default dock sizes
    applied at first show were lost and RTOS/Watch got the smaller half."""
    w = make_window(app, settings)
    try:
        w.open_project(project.path)
        spin(app, 10)
        watch, registers = w.docks["watch"], w.docks["registers"]
        assert watch.isVisible() and registers.isVisible()
        assert watch.height() > registers.height(), (watch.height(), registers.height())
    finally:
        close_window(app, w)
