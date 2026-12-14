"""Design system, themes, flat item views, empty states and the transient-popup lifecycle (offscreen).

The popup tests reproduce the reported bug: a hover card stayed on screen after
ForgeM was minimized or another application took the focus.  Each scenario
shows a card (or the suggestion list), changes the context, and checks that
nothing transient is left visible - and that hovering still works afterwards.
"""

import os
import re

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow  # noqa: E402

from forgem.ui import design, themes, transient  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    transient.manager()
    return a


def spin(app, n=5):
    for _ in range(n):
        app.processEvents()


# ------------------------------------------------------------- design tokens
@pytest.mark.parametrize("pal", [design.DARK_PALETTE, design.LIGHT_PALETTE], ids=["dark", "light"])
def test_palette_contrast(pal):
    c = design.contrast
    for bg in (pal.panel, pal.editor, pal.elevated):
        assert c(pal.text, bg) >= 7, bg                    # body text: AAA
        assert c(pal.text_secondary, bg) >= 4.5, bg        # secondary text: AA
    for bg in (pal.panel, pal.editor):
        assert c(pal.text_muted, bg) >= 3                  # captions and hints
        assert c(pal.accent, bg) >= 4.5                    # links, active tab line, focus
        assert c(pal.comment, bg) >= 4.5
        assert c(pal.gutter_fg, bg) >= 2.8                 # line numbers stay quiet but legible
        for status in (pal.error, pal.warning, pal.success, pal.changed):
            assert c(status, bg) >= 4.5
    assert c(pal.text_on_accent, pal.accent_fill) >= 4.5   # primary button label
    for hue in (pal.act_build, pal.act_flash, pal.act_debug, pal.act_run, pal.act_pause, pal.act_stop,
                pal.act_sim):
        assert c(hue, pal.chrome) >= 3, hue                 # action icons on the tool bar (non-text 3:1)
    assert c(pal.text, pal.selected) >= 7                  # selected rows stay readable
    assert len(pal.series) >= 8 and len(set(pal.series)) == len(pal.series)


def test_tokens_and_fonts(app):
    assert design.SPACE["md"] == 8 and design.RADIUS["none"] == 0
    assert design.ui_family() and design.code_family()
    assert design.mix("#000000", "#ffffff", 0.5) == "#808080"
    assert design.alpha("#ff0000", 0.5) == "rgba(255, 0, 0, 0.500)"


def test_style_sheet_has_flat_rows_and_no_per_item_boxes(app):
    qss = themes.style_sheet(themes.current())
    # the old bug: every tree/table cell got its own rounded border
    for rule in re.findall(r"(Q(?:Tree|Table|List)View::item[^{]*)\{([^}]*)\}", qss):
        selector, body = rule
        if "completionList" in selector or "QComboBox" in selector:
            continue                                     # single-column lists inside popups
        assert "border-radius" not in body, selector
        assert "border: 1px" not in body, selector
    assert "show-decoration-selected: 1" in qss and "outline: 0" in qss
    # no global font rule that would override the editor's code font
    assert not re.search(r"^\s*QWidget\s*\{[^}]*font", qss, re.M)
    assert "#f08a24" not in qss.lower()                  # brand orange is not an interface colour


def test_theme_switch_and_system(app):
    t = themes.apply_theme(app, "light")
    assert t.name == "light" and themes.choice() == "light"
    assert app.palette().window().color().name().lower() == design.LIGHT_PALETTE.panel.lower()
    t = themes.apply_theme(app, "system")
    assert themes.choice() == "system" and t.name in ("dark", "light")
    t = themes.apply_theme(app, "dark")
    assert t.dark and app.palette().base().color().name().lower() == design.DARK_PALETTE.editor.lower()
    assert [k for k, _ in themes.CHOICES] == ["system", "dark", "light"]


def test_icons_render_and_file_roles(app):
    from forgem.ui import icons
    for name in icons._PAINTERS:
        pm = icons.icon(name).pixmap(24, 24)
        assert not pm.isNull() and not pm.toImage().allGray() or name in ("close",), name
    f = icons.file_kind_icon
    assert f("src/main.c") == "file_c" and f("inc/board.h") == "file_header" and f("x.cpp") == "file_cpp"
    assert f("startup/startup_stm32f103.s") == "file_startup" and f("STM32F103.ld") == "file_ld"
    assert f("freertos/tasks.c") == "file_c" and f("FreeRTOSConfig.h") == "file_rtos"
    assert f("build/Debug/app.map") == "file_map"
    assert f("cfg/board.json") == "file_json" and f("Makefile") == "file_make"


# ------------------------------------------------------------ popup lifecycle
@pytest.fixture
def editor_window(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    w = QMainWindow()
    tabs = EditorTabs()
    w.setCentralWidget(tabs)
    w.resize(900, 600)
    for n in ("a.c", "b.c"):
        (tmp_path / n).write_text("int g_value;\nint main(void) { return g_value; }\n")
        tabs.open_file(str(tmp_path / n))
    tabs.tabs.setCurrentIndex(0)
    w.show()
    spin(app)
    yield w, tabs
    transient.dismiss_all("test end")
    w.close()
    w.deleteLater()
    spin(app)


def hover(ed):
    pos = ed.viewport().mapToGlobal(QPoint(40, 8))
    assert ed.show_hover(pos, "<b>int g_value</b>")
    return ed._hover


def visible_transients():
    return transient.manager().visible_popups()


def test_hover_card_lives_inside_the_window(editor_window):
    w, tabs = editor_window
    card = hover(tabs.editors()[0])
    assert card.isVisible() and not card.isWindow()          # an overlay, not a floating window
    assert card.window() is w
    assert w.rect().contains(card.geometry())                # kept inside the window


def test_minimize_dismisses_and_hover_works_after_restore(app, editor_window):
    w, tabs = editor_window
    ed = tabs.editors()[0]
    hover(ed)
    w.showMinimized()
    QApplication.sendEvent(w, QEvent(QEvent.WindowStateChange))
    spin(app)
    assert not visible_transients()
    assert not ed.show_hover(ed.viewport().mapToGlobal(QPoint(5, 5)), "x")   # refused while minimized
    assert not visible_transients()
    w.showNormal()
    spin(app)
    assert hover(ed).isVisible()                             # scenario 10: works again after restore


def test_application_switch_dismisses(app, editor_window):
    _w, tabs = editor_window
    hover(tabs.editors()[0])
    transient.manager()._state_changed(Qt.ApplicationInactive)   # what Alt+Tab delivers
    assert not visible_transients()


def test_window_deactivation_dismisses(app, editor_window):
    w, tabs = editor_window
    hover(tabs.editors()[0])
    QApplication.sendEvent(w, QEvent(QEvent.WindowDeactivate))
    assert not visible_transients()


def test_tab_switch_dismisses(app, editor_window):
    _w, tabs = editor_window
    hover(tabs.editors()[0])
    tabs.tabs.setCurrentIndex(1)
    spin(app)
    assert not visible_transients()


def test_closing_the_editor_dismisses(app, editor_window):
    _w, tabs = editor_window
    card = hover(tabs.editors()[0])
    assert tabs.close_tab(0)
    spin(app)
    assert not visible_transients()
    try:
        assert not card.isVisible()
    except RuntimeError:
        pass                                                 # deleted with its editor: also fine


def test_escape_dismisses(app, editor_window):
    _w, tabs = editor_window
    ed = tabs.editors()[0]
    hover(ed)
    ed.setFocus()
    QApplication.sendEvent(ed, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert not visible_transients()


def test_stale_response_cannot_reopen(app, editor_window):
    _w, tabs = editor_window
    ed = tabs.editors()[0]
    tok = transient.token()                                  # a hover request starts...
    transient.dismiss_all("minimized meanwhile")             # ...the context goes away...
    assert not ed.show_hover(ed.viewport().mapToGlobal(QPoint(5, 5)), "late", None, tok)   # ...answer arrives
    assert not visible_transients()
    assert ed.show_hover(ed.viewport().mapToGlobal(QPoint(5, 5)), "fresh", None, transient.token())


def test_rapid_hovers_reuse_one_card(app, editor_window):
    _w, tabs = editor_window
    ed = tabs.editors()[0]
    cards = {id(hover(ed)) for _ in range(10)}
    assert len(cards) == 1 and len(visible_transients()) == 1


def test_real_hover_event_shows_symbol_help(app, editor_window):
    from PySide6.QtGui import QHelpEvent
    _w, tabs = editor_window
    ed = tabs.editors()[0]
    ed.hover_text = lambda pos: "<b>int g_value</b>"         # no index in this test: fixed help text
    local = ed.cursorRect(ed.textCursor()).center()
    QApplication.sendEvent(ed.viewport(), QHelpEvent(QEvent.ToolTip, local, ed.viewport().mapToGlobal(local)))
    assert ed.hover_visible()
    QApplication.sendEvent(ed.viewport(), QEvent(QEvent.Leave))
    ed._hover._leave_timer.timeout.emit()                    # pointer left the word (not into the card)
    assert not ed.hover_visible()


def test_completion_popup_is_an_overlay_and_dismissed(app, editor_window):
    from forgem.ui.code_intel import CompletionPopup
    _w, tabs = editor_window
    ed = tabs.editors()[0]
    popup = CompletionPopup(ed)
    popup.show_items([("g_value", "variable", "int g_value", None)], "g_", ed.cursorRect())
    assert popup.isVisible() and not popup.isWindow()
    transient.manager()._state_changed(Qt.ApplicationInactive)    # scenario 8
    assert not popup.isVisible()


def test_debug_end_and_project_close_dismiss(app, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    w = MainWindow(Settings())
    w.show()
    spin(app)
    try:
        from forgem.ui.transient import HoverCard
        card = HoverCard(w.centre.currentWidget())
        assert card.show_text(w.mapToGlobal(QPoint(200, 200)), "value of g_ticks = 12")
        w._debug_ended()                                     # scenario 9: the session stops
        assert not visible_transients()
        assert card.show_text(w.mapToGlobal(QPoint(200, 200)), "again")
        w.close_project()
        assert not visible_transients()
    finally:
        w.intel.shutdown()
        w.close()
        w.deleteLater()
        spin(app)


# ---------------------------------------------------------------- components
def test_empty_states(app, tmp_path):
    from conftest import wait_for_gui
    from forgem.ui.debug_views import CallStackView, PeripheralView
    cs = CallStackView()
    cs.resize(400, 300)
    cs.show()
    cs.set_session(None)
    spin(app)
    assert cs.empty.isVisible() and "halt" in cs.empty.text.text().lower()
    pv = PeripheralView()
    pv.resize(500, 300)
    pv.show()
    pv.load_svd("")
    spin(app)
    assert pv.empty.isVisible() and pv.empty.button.isVisible() and pv.empty.button.text() == "Load SVD…"
    from importlib import resources
    svd = str(resources.files("forgem.data") / "demo.svd")
    if os.path.exists(svd):
        pv.load_svd(svd)
        wait_for_gui(app, lambda: not pv.svd_loader.pending)
        assert not pv.empty.isVisible() and pv.tree.topLevelItemCount() > 0
    for wdg in (cs, pv):
        wdg.close()
        wdg.deleteLater()
    spin(app)


def test_slow_svd_load_keeps_event_loop_running_and_clear_cancels(app, monkeypatch):
    import threading
    import time
    from test_tool_discovery_async import Ticks, settle, spin as wait_until
    from forgem.ui import debug_views

    entered, release, done = threading.Event(), threading.Event(), threading.Event()

    def slow_parse(_path):
        entered.set()
        try:
            assert release.wait(10)
            raise OSError("stale SVD")
        finally:
            done.set()

    monkeypatch.setattr(debug_views, "parse_svd_file", slow_parse)
    panel = debug_views.PeripheralView()
    try:
        requested = time.perf_counter()
        panel.load_svd("old.svd")
        assert time.perf_counter() - requested < 0.25
        assert wait_until(app, entered.is_set)
        timer = Ticks()
        started = time.perf_counter()
        settle(app, 0.8)
        gap = timer.worst(started, time.perf_counter())
        print(f"SVD parsing maximum Qt event-loop gap: {gap * 1000:.1f} ms")
        assert gap < 0.25
        panel.load_svd("")
    finally:
        release.set()
    assert wait_until(app, done.is_set)
    assert panel.device is None and panel.title.text() == "No SVD file loaded"
    panel.svd_loader.close()
    panel.deleteLater()


def test_flat_tree_setup(app):
    from forgem.ui.widgets import flat_tree
    t = flat_tree(["Name", "Value"])
    assert not t.alternatingRowColors() and t.allColumnsShowFocus()
    assert t.selectionBehavior() == t.SelectionBehavior.SelectRows


def test_about_dialog(app):
    from forgem import __version__
    from forgem.ui.about import AboutDialog, version_text
    d = AboutDialog()
    assert __version__ in version_text() and "MIT" in " ".join(v for _k, v in __import__(
        "forgem.ui.about", fromlist=["FACTS"]).FACTS)
    d.copy_version()
    assert QApplication.clipboard().text() == version_text()
    d.deleteLater()


def test_layout_is_saved_on_close(app, tmp_path, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    s = Settings()
    monkeypatch.setattr(Settings, "save", lambda self: None)
    w = MainWindow(s)
    w.show()
    spin(app)
    w.intel.shutdown()
    w.close()
    spin(app)
    assert s.window_geometry                                  # size and position kept for next time
    w.deleteLater()
    spin(app)
