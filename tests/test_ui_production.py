"""Production geometry contracts: content-aware popups and deterministic editor tabs."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFontMetrics, QHelpEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QStyleOptionViewItem, QTabBar, QToolTip  # noqa: E402

from forgem.ui import themes  # noqa: E402
from forgem.ui.widgets import ComboPopupDelegate, polish_combo  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


def spin(app, count=4):
    for _ in range(count):
        app.processEvents()


def combo(app, labels, width=72):
    widget = QComboBox()
    widget.setMinimumWidth(0)
    widget.resize(width, 28)
    widget.addItems(labels)
    polish_combo(widget)
    widget.show()
    spin(app)
    return widget


def shown_popup(app, widget):
    widget.showPopup()
    spin(app)
    return widget.view(), widget.view().window()


def test_debug_and_release_popup_uses_content_width(app):
    widget = combo(app, ["Debug", "Release"], width=72)
    try:
        view, popup = shown_popup(app, widget)
        delegate = widget.itemDelegate()
        required = delegate.widest_item()
        assert popup.width() >= required
        assert popup.width() > widget.width()
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, view.viewport().width(), view.sizeHintForRow(0))
        for row, label in enumerate(("Debug", "Release")):
            index = widget.model().index(row, 0)
            box = delegate.text_box(option, index)
            assert box.width() >= QFontMetrics(delegate.item_font(index)).horizontalAdvance(label), label
    finally:
        widget.hide()
        widget.deleteLater()
        spin(app)


def test_long_item_expands_popup_and_short_item_does_not(app):
    short = combo(app, ["A", "B"], width=160)
    long = combo(app, ["A firmware configuration with a deliberately long name"], width=100)
    try:
        _, short_popup = shown_popup(app, short)
        _, long_popup = shown_popup(app, long)
        assert short_popup.width() >= short.width()
        assert long_popup.width() > long.width()
        assert long_popup.width() >= long.itemDelegate().widest_item()
    finally:
        for widget in (short, long):
            widget.hide()
            widget.deleteLater()
        spin(app)


def test_popup_tooltip_only_when_the_row_is_elided(app):
    widget = combo(app, ["A complete firmware target name"], width=100)
    try:
        delegate = widget.itemDelegate()
        assert isinstance(delegate, ComboPopupDelegate)
        index = widget.model().index(0, 0)
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 72, 28)
        assert delegate.is_elided(index, delegate.text_box(option, index).width())
        view = widget.view()
        event = QHelpEvent(QEvent.ToolTip, QPoint(4, 4), QPoint(100, 100))
        delegate.helpEvent(event, view, option, index)
        spin(app)
        assert QToolTip.text() == "A complete firmware target name"
        option.rect = QRect(0, 0, delegate.widest_item() + 40, 28)
        assert not delegate.is_elided(index, delegate.text_box(option, index).width())
        delegate.helpEvent(event, view, option, index)
    finally:
        QToolTip.hideText()
        widget.hide()
        widget.deleteLater()
        spin(app)


class MoveRecorder(QObject):
    def __init__(self):
        super().__init__()
        self.moves: list[tuple[str, QRect]] = []

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Move:
            self.moves.append((watched.accessibleName(), QRect(watched.geometry())))
        return False


@pytest.fixture
def editor_tabs(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    tabs = EditorTabs()
    tabs.resize(1000, 500)
    paths = []
    for name in ("alpha.c", "beta.c", "a_deliberately_long_firmware_filename.c"):
        path = tmp_path / name
        path.write_text("int main(void) { return 0; }\n", encoding="utf-8")
        paths.append(str(path))
        tabs.open_file(str(path))
    tabs.show()
    spin(app, 6)
    yield tabs, paths
    tabs.hide()
    tabs.deleteLater()
    spin(app)


def test_editor_tab_and_close_geometry_never_moves_on_activation(app, editor_tabs):
    tabs, _paths = editor_tabs
    bar = tabs.tabs.tabBar()
    for i in range(bar.count()):
        bar.tabButton(i, QTabBar.RightSide).setAccessibleName(f"close-{i}")
    recorder = MoveRecorder()
    for i in range(bar.count()):
        bar.tabButton(i, QTabBar.RightSide).installEventFilter(recorder)
    initial_tabs = [QRect(bar.tabRect(i)) for i in range(bar.count())]
    initial_buttons = [QRect(bar.tabButton(i, QTabBar.RightSide).geometry()) for i in range(bar.count())]
    for target in (0, 1, 2, 0, 2, 1):
        bar.setCurrentIndex(target)
        spin(app)
    assert [bar.tabRect(i) for i in range(bar.count())] == initial_tabs
    assert [bar.tabButton(i, QTabBar.RightSide).geometry() for i in range(bar.count())] == initial_buttons
    assert recorder.moves == [], recorder.moves


def test_editor_tab_hover_and_close_hover_do_not_change_geometry(app, editor_tabs):
    tabs, _paths = editor_tabs
    bar = tabs.tabs.tabBar()
    for i in range(bar.count()):
        bar.tabButton(i, QTabBar.RightSide).setAccessibleName(f"close-{i}")
    recorder = MoveRecorder()
    for i in range(bar.count()):
        bar.tabButton(i, QTabBar.RightSide).installEventFilter(recorder)
    initial_tabs = [QRect(bar.tabRect(i)) for i in range(bar.count())]
    initial_buttons = [QRect(bar.tabButton(i, QTabBar.RightSide).geometry()) for i in range(bar.count())]
    for i in range(bar.count()):
        QTest.mouseMove(bar, bar.tabRect(i).center())
        spin(app)
        close = bar.tabButton(i, QTabBar.RightSide)
        QTest.mouseMove(close, close.rect().center())
        spin(app)
        QTest.mouseMove(bar, QPoint(bar.width() - 1, bar.height() // 2))
        spin(app)
    assert [bar.tabRect(i) for i in range(bar.count())] == initial_tabs
    assert [bar.tabButton(i, QTabBar.RightSide).geometry() for i in range(bar.count())] == initial_buttons
    assert recorder.moves == [], recorder.moves


def test_inserting_a_file_does_not_move_existing_close_buttons(app, editor_tabs, tmp_path):
    tabs, _paths = editor_tabs
    bar = tabs.tabs.tabBar()
    for i in range(bar.count()):
        bar.tabButton(i, QTabBar.RightSide).setAccessibleName(f"close-{i}")
    recorder = MoveRecorder()
    for i in range(bar.count()):
        bar.tabButton(i, QTabBar.RightSide).installEventFilter(recorder)
    initial_buttons = [QRect(bar.tabButton(i, QTabBar.RightSide).geometry()) for i in range(bar.count())]
    path = tmp_path / "gamma.c"
    path.write_text("int gamma;\n", encoding="utf-8")
    tabs.open_file(str(path))
    spin(app, 4)
    assert [bar.tabButton(i, QTabBar.RightSide).geometry()
            for i in range(len(initial_buttons))] == initial_buttons
    assert recorder.moves == [], recorder.moves


def _visible_close_buttons(bar):
    from forgem.ui.tabs import TabCloseButton
    return [b for b in bar.findChildren(TabCloseButton) if b.isVisibleTo(bar)]


def _assert_one_close_button_per_tab(bar):
    visible = _visible_close_buttons(bar)
    owners = sorted(bar.close_button_index(b) for b in visible)
    assert owners == list(range(bar.count())), owners
    for i in range(bar.count()):
        assert bar.tabRect(i).contains(bar.close_button(i).geometry().center())


def test_closing_tabs_never_leaves_a_ghost_close_button(app, editor_tabs, tmp_path):
    """Reported: after closing a tab, its × stayed on the strip where the tab had been.

    Qt lays the tabs out inside insertTab before tabInserted runs; a button created in that
    layout was shifted past the last tab and never hidden again."""
    tabs, _paths = editor_tabs
    bar = tabs.tabs.tabBar()
    _assert_one_close_button_per_tab(bar)
    extra = tmp_path / "delta.c"
    extra.write_text("int delta;\n", encoding="utf-8")
    tabs.open_file(str(extra))
    bar.moveTab(3, 1)                                           # a moved tab keeps its own ×
    spin(app)
    _assert_one_close_button_per_tab(bar)
    for which in (bar.count() - 1, 0, 1, 0):                    # last, first, middle, the only one
        button = bar.close_button(which)
        point = button.rect().center()
        QTest.mouseMove(button, point)
        spin(app)
        QTest.mouseClick(button, Qt.LeftButton, Qt.NoModifier, point)
        spin(app)
        _assert_one_close_button_per_tab(bar)
    assert bar.count() == 0 and _visible_close_buttons(bar) == []


@pytest.mark.parametrize("source, destination", [(0, 2), (2, 0)])
def test_moving_tabs_keeps_close_controls_with_their_files(app, editor_tabs, source, destination):
    tabs, _paths = editor_tabs
    bar = tabs.tabs.tabBar()
    controls = {bar.tabText(index): bar.close_button(index) for index in range(bar.count())}
    moved_control = bar.close_button(source)
    bar.set_modified(source, True)
    bar.moveTab(source, destination)
    spin(app)
    assert bar.close_button(destination) is moved_control
    assert moved_control.modified
    for index in range(bar.count()):
        assert bar.close_button(index) is controls[bar.tabText(index)]
    closed = []
    bar.tabCloseRequested.connect(closed.append)
    moved_control.click()
    assert closed == [destination]


def test_closed_dropdown_gives_its_label_all_the_room_up_to_the_chevron(app):
    """The style sheet used to reserve the arrow twice, clipping "Debug" in a narrow field."""
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox

    widget = combo(app, ["Debug", "Release"], width=96)
    option = QStyleOptionComboBox()
    widget.initStyleOption(option)
    field = widget.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, widget)
    arrow = widget.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxArrow, widget)
    assert field.width() >= widget.fontMetrics().horizontalAdvance("Release")
    assert 0 <= arrow.left() - field.right() <= 12
    widget.close()


def test_find_and_replace_fields_line_up_and_results_do_not_resize_them(app):
    from forgem.ui.editor import CodeEditor, EditorTabs

    tabs = EditorTabs()
    editor = CodeEditor()
    editor.setPlainText("alpha beta alpha\n")
    tabs.tabs.addTab(editor, "main.c")
    tabs.resize(760, 300)
    tabs.show()
    bar = tabs.find_bar
    bar.open(replace=True)
    spin(app)
    width = bar.find_edit.width()
    assert bar.replace_edit.width() == width
    assert bar.replace_edit.mapTo(bar, QPoint()).x() == bar.find_edit.mapTo(bar, QPoint()).x()
    for query in ("alpha", "nothing-here", ""):
        bar.find_edit.setText(query)
        bar.find_next()
        spin(app)
        assert bar.find_edit.width() == width
    tabs.close()


@pytest.mark.parametrize("percent, factor", [(100, ""), (125, "1.25"), (150, "1.5"), (900, "2"), ("150", "")])
def test_interface_size_becomes_a_qt_scale_factor(percent, factor):
    from forgem.ui.app import scale_factor

    assert scale_factor(percent) == factor


def test_interface_size_is_saved_by_the_settings_dialog(app):
    from forgem.core.settings import Settings
    from forgem.ui.dialogs import SettingsDialog

    dialog = SettingsDialog(Settings())
    dialog.ui_scale.setCurrentIndex(dialog.ui_scale.findData(125))
    result = dialog.result_settings()
    result.save()
    assert Settings.load().ui_scale == 125
    dialog.close()


def test_a_window_bigger_than_the_screen_is_fitted_to_it(app):
    from PySide6.QtWidgets import QWidget

    from forgem.ui.app import fit_to_screen

    window = QWidget()
    area = app.primaryScreen().availableGeometry()
    window.resize(area.width() + 400, area.height() + 200)
    fit_to_screen(window)
    assert window.width() <= area.width() and window.height() <= area.height()


def test_project_tree_icons_use_the_shared_visible_size(app):
    from forgem.ui.design import SIZE
    from forgem.ui.project_tree import ProjectTree

    tree = ProjectTree()
    assert tree.tree.iconSize().width() == tree.tree.iconSize().height() == SIZE["tree_icon"] >= 20


@pytest.fixture
def demo_window(app, monkeypatch):
    from PySide6.QtTest import QTest as _QTest

    from forgem.core.settings import Settings
    from forgem.ui import app as gui
    from forgem.ui.main_window import MainWindow
    monkeypatch.setattr(Settings, "save", lambda self: None)
    window = MainWindow(Settings())
    window.resize(1440, 900)
    window.show()
    gui._prepare_demo(window)
    _QTest.qWait(600)
    yield window
    window.intel.shutdown()
    window.close()
    window.deleteLater()
    spin(app)


def test_dock_tab_labels_are_never_elided(app, demo_window):
    """The first dock tab once read "Proj…": a margin on ::tab:first is not counted when Qt fits
    the label.  A bar painted with eliding on must look exactly like one painted with it off."""
    bars = [bar for bar in demo_window.findChildren(QTabBar) if bar.parent() is demo_window and bar.count()]
    assert bars
    for bar in bars:
        mode = bar.elideMode()
        assert mode != Qt.ElideNone
        shipped = bar.grab().toImage()
        bar.setElideMode(Qt.ElideNone)
        spin(app)
        full = bar.grab().toImage()
        bar.setElideMode(mode)
        spin(app)
        assert shipped == full, [bar.tabText(i) for i in range(bar.count())]


@pytest.mark.parametrize("name", ["dark", "light"])
def test_tab_margins_never_depend_on_the_tab_position(app, name):
    """Qt resolves ::tab:first/:last/:middle differently when it sizes a tab and when it paints
    it, so a margin there takes room from the label ("Proj…").  Insets belong on the bar."""
    import re
    themes.apply_theme(app, name)
    sheet = themes.style_sheet(themes.current())
    themes.apply_theme(app, "dark")
    for rule in re.findall(r"QTabBar::tab:(?:first|last|middle|only-one)[^{]*\{([^}]*)\}", sheet):
        assert "margin" not in rule and "padding" not in rule, rule


def test_checkable_commands_show_their_checkmark_not_an_icon(demo_window):
    """With a style sheet Qt draws a menu icon in place of the check indicator."""
    commands = demo_window.action_registry.commands
    checkable = [c.action for c in commands.values() if c.action.isCheckable()]
    assert demo_window.a_word_wrap in checkable and commands["view.panel.project"].action in checkable
    for action in checkable:
        assert not action.isIconVisibleInMenu(), action.text()
    assert commands["edit.undo"].action.isIconVisibleInMenu()


def test_view_menu_checks_stay_truthful_after_toggles_and_theme_change(app, demo_window):
    window = demo_window
    window._prepare_view_menu()
    for key, dock in window.docks.items():
        action = dock.toggleViewAction()
        assert not action.isIconVisibleInMenu(), key
        assert action.isChecked() == dock.isVisible(), key
        assert "checkmark" in action.toolTip(), key

    watch = window.docks["watch"]
    action = watch.toggleViewAction()
    action.trigger()
    spin(app)
    assert not watch.isVisible() and not action.isChecked()
    assert "Watch panel hidden" in window.statusBar().currentMessage()

    action.trigger()
    spin(app)
    assert watch.isVisible() and action.isChecked()
    assert "Watch panel shown" in window.statusBar().currentMessage()

    window.apply_theme("light")
    spin(app)
    try:
        assert not action.isIconVisibleInMenu()
        window._prepare_view_menu()
        assert action.isChecked() == watch.isVisible()
    finally:
        window.apply_theme("dark")
        spin(app)
