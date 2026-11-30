"""The Ember redesign: dock headers, the toolbar target, fonts, menu alignment, build panel,
tab geometry, the showcase's picture set, and the per-platform folders (offscreen, QtTest)."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from forgem.ui import themes, transient  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    themes.apply_theme(a, "dark")
    transient.manager()
    return a


def spin(app, n=8):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def settings(monkeypatch):
    from forgem.core.settings import Settings
    monkeypatch.setattr(Settings, "save", lambda self: None)
    return Settings()


@pytest.fixture
def window(app, settings, tmp_path):
    from forgem.core.templates import create_project
    from forgem.ui.main_window import MainWindow
    proj = create_project(str(tmp_path / "blinky"), "blinky", "STM32F103C8")
    w = MainWindow(settings)
    w.resize(1400, 860)
    w.show()
    w.open_project(proj.path)
    spin(app, 20)
    yield w
    w.intel.shutdown()
    for ed in w.editors.editors():
        ed.document().setModified(False)
    w.close()
    w.deleteLater()
    spin(app)


# ------------------------------------------------------------------ dock headers
def test_tabbed_panels_hide_their_header_and_get_it_back_when_alone(app, window):
    w = window
    watch = w.docks["watch"]
    assert w.tabifiedDockWidgets(watch)                          # Watch shares a group by default
    assert watch.titleBarWidget() is watch.header.empty()
    assert watch.titleBarWidget().height() <= 1                    # no header row above the content
    project, search = w.docks["project"], w.docks["search"]
    assert search in w.tabifiedDockWidgets(project)              # Project + Search share the left group
    assert project.titleBarWidget() is project.header.empty()
    search.toggleViewAction().trigger()                          # hide Search: Project is alone again
    spin(app, 20)
    assert project.titleBarWidget() is project.header
    assert project.header.height() == themes.control_metrics()["header_h"]
    search.toggleViewAction().trigger()
    spin(app, 20)
    assert project.titleBarWidget() is project.header.empty()
    watch.setFloating(True)
    spin(app, 20)
    assert watch.titleBarWidget() is watch.header                # floating: a real title bar again
    watch.setFloating(False)
    spin(app, 20)


# ------------------------------------------------------------------ toolbar target
def test_target_combo_sits_in_the_toolbar_and_switches_the_target(app, window):
    w = window
    combo = w.project_tree.target_combo
    assert combo.parent() is not w.project_tree and w.toolbar.isAncestorOf(combo)
    assert w.toolbar_target.isVisible()
    names = [combo.itemText(i) for i in range(combo.count())]
    assert len(names) >= 2
    fm = combo.fontMetrics()
    assert combo.width() >= max(fm.horizontalAdvance(n) for n in names)      # never clipped
    assert combo.width() < max(fm.horizontalAdvance(n) for n in names) + 80  # and not a wide box
    other = next(n for n in names if n != w.project.active_target)
    combo.setCurrentText(other)
    spin(app)
    assert w.project.active_target == other


def test_toolbar_groups_label_the_key_actions(app, window):
    tb = window.toolbar
    for act in (window.a_build, window.a_download, window.a_debug):
        assert tb.widgetForAction(act).toolButtonStyle() == Qt.ToolButtonTextBesideIcon
    assert tb.widgetForAction(window.a_rebuild).toolButtonStyle() == Qt.ToolButtonIconOnly
    assert tb.widgetForAction(window.a_debug).property("primary") is True
    assert len(window.exec_buttons) == len(window.exec_actions)


# ------------------------------------------------------------------ fonts
def test_bundled_fonts_register_and_are_chosen(app):
    from forgem.ui import design
    fams = design.register_fonts()
    assert "Inter" in fams and "JetBrains Mono" in fams
    assert design._first_installed(["JetBrains Mono", "Monospace"]) == "JetBrains Mono"


def test_family_listed_with_a_foundry_still_matches(app, monkeypatch):
    from PySide6.QtGui import QFontDatabase
    from forgem.ui import design
    monkeypatch.setattr(QFontDatabase, "families", staticmethod(lambda *a: ["JetBrains Mono [JB]", "Sans"]))
    assert design._first_installed(["JetBrains Mono", "Sans"]) == "JetBrains Mono"


# ------------------------------------------------------------------ menus
def _text_left(img, row_top, row_h):
    for x in range(36, img.width()):
        for y in range(row_top, row_top + row_h):
            if img.pixelColor(x, y).lightness() > 150:
                return x
    return -1


def test_menu_text_lines_up_for_checkable_icon_and_plain_items(app):
    from forgem.ui.icons import icon
    themes.apply_theme(app, "dark")
    m = QMenu()
    a = m.addAction("Watch")
    a.setCheckable(True)
    a.setChecked(True)
    m.addAction(icon("layout_reset"), "Watch")
    m.addAction("Watch")
    m.adjustSize()
    img = m.grab().toImage()
    geoms = [m.actionGeometry(act) for act in m.actions()]
    lefts = {_text_left(img, g.top(), g.height()) for g in geoms}
    assert len(lefts) == 1 and -1 not in lefts, lefts


# ------------------------------------------------------------------ build panel
def test_problems_list_appears_only_with_problems(app):
    from forgem.core.diagnostics import Diagnostic
    from forgem.ui.panels import BuildPanel
    p = BuildPanel()
    p.resize(700, 300)
    p.show()
    spin(app)
    assert not p.problems_button.isVisible() and not p.problems.isVisible()
    p.set_diagnostics([Diagnostic(file="main.c", line=3, column=1, severity="error", message="boom")])
    spin(app)
    assert p.problems_button.isVisible() and p.problems.isVisible()
    assert "1" in p.problems_button.text()
    p.problems_button.setChecked(False)
    spin(app)
    assert not p.problems.isVisible()
    p.set_summary("Build succeeded in 0.4 s | Flash: 820 bytes   RAM: 3120 bytes", True)
    assert p.summary.text() == "Build succeeded in 0.4 s"
    assert "Flash" in p.facts.text()
    assert p.summary.minimumSizeHint().width() == 0                 # a long line never widens the dock
    p.set_diagnostics([])
    spin(app)
    assert not p.problems_button.isVisible() and not p.problems.isVisible()
    p.deleteLater()


# ------------------------------------------------------------------ editor tabs
def test_tab_and_close_hover_never_change_tab_geometry(app, tmp_path):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTabBar
    from forgem.ui.editor import EditorTabs
    tabs = EditorTabs()
    tabs.resize(700, 200)
    for n in ("main.c", "startup_stm32f103.s", "c.h"):
        (tmp_path / n).write_text("int v;\n")
        tabs.open_file(str(tmp_path / n))
    tabs.show()
    spin(app)
    bar = tabs.tabs.tabBar()
    before = [bar.tabRect(i) for i in range(bar.count())]
    QTest.mouseMove(bar, bar.tabRect(1).center())
    spin(app)
    btn = bar.tabButton(1, QTabBar.RightSide)
    btn.setAttribute(Qt.WA_UnderMouse, True)
    btn.update()
    spin(app)
    assert [bar.tabRect(i) for i in range(bar.count())] == before
    r = bar.tabRect(1)
    assert r.contains(btn.geometry())                             # the close target stays inside its tab
    assert btn.geometry().right() <= r.right() - 4                # with a visible inset from the edge
    QTest.mouseMove(bar, QPoint(1, 1))
    tabs.deleteLater()


# ------------------------------------------------------------------ showcase
def test_showcase_writes_both_themes(app, tmp_path):
    from forgem.ui import showcase
    assert showcase._shots(app, str(tmp_path)) == 0
    for theme in ("dark", "light"):
        for suffix in ("", "-menu"):
            path = tmp_path / f"showcase-{theme}{suffix}.png"
            assert path.is_file() and path.stat().st_size > 1000, path
    themes.apply_theme(app, "dark")


# ------------------------------------------------------------------ platforms
def test_config_dir_follows_each_platform(tmp_path):
    from forgem.core.settings import default_config_dir
    home = os.path.expanduser("~")
    assert default_config_dir("win32", {"APPDATA": r"C:\Users\me\AppData\Roaming"}) == \
        os.path.join(r"C:\Users\me\AppData\Roaming", "ForgeM")
    assert default_config_dir("darwin", {}) == os.path.join(home, "Library", "Application Support", "ForgeM")
    assert default_config_dir("linux", {"XDG_CONFIG_HOME": "/x"}) == os.path.join("/x", "forgem")
    assert default_config_dir("linux", {}) == os.path.join(home, ".config", "forgem")


def test_config_dir_override_wins(monkeypatch, tmp_path):
    from forgem.core import settings
    monkeypatch.setenv("FORGEM_CONFIG_DIR", str(tmp_path / "cfg"))
    assert settings.config_dir() == str(tmp_path / "cfg")
    assert (tmp_path / "cfg").is_dir()


def test_toolchain_search_folders_per_platform():
    from forgem.core.toolchain import candidate_patterns
    win = candidate_patterns("win32", {"ProgramFiles": r"C:\Program Files"})
    assert any("Arm GNU Toolchain" in p for p in win) and any("xPacks" in p for p in win)
    mac = candidate_patterns("darwin", {})
    assert "/opt/homebrew/bin" in mac and any("ArmGNUToolchain" in p for p in mac)
    lin = candidate_patterns("linux", {})
    assert "/opt/*arm*/bin" in lin


def test_windows_finds_tools_with_exe(monkeypatch, tmp_path):
    from forgem.core import toolchain
    exe = tmp_path / "arm-none-eabi-gcc.exe"
    exe.write_text("")
    exe.chmod(0o755)
    monkeypatch.setattr(toolchain.os, "name", "nt")
    assert toolchain._executable_in(str(tmp_path), "arm-none-eabi-gcc") == str(exe)


def test_one_click_simulator_download_refuses_other_platforms(monkeypatch):
    import sys
    from forgem.core import simulator
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(simulator.SimulatorError, match="Linux x86-64"):
        simulator.install_qemu("9.9.9-1")
    with pytest.raises(simulator.SimulatorError, match="Linux x86-64"):
        simulator.install_renode("1.0.0")


def test_interface_font_reaches_every_widget_class(app):
    """Desktop themes give labels, buttons and menus their own font; ForgeM's must win,
    also after a theme switch (a new style sheet reloads the desktop's fonts)."""
    from forgem.ui import design
    themes.apply_theme(app, "light")
    themes.apply_theme(app, "dark")
    family = design.ui_family()
    for cls in themes.THEMED_FONT_CLASSES:
        assert QApplication.font(cls).family() == family, cls


def test_qt_binding_keeps_none_alive():
    """PySide6 6.12.0 on Python < 3.12 drops a reference to None on every call to a method that
    returns nothing; the interpreter aborts within minutes.  pyproject excludes it there and
    the GUI refuses to start on it with a clear message; this guards the test environment too."""
    from forgem.ui.app import qt_binding_leaks_none
    assert not qt_binding_leaks_none()
