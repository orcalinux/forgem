"""Cobalt identity, message safety, content sizing and production dropdown interaction."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialogButtonBox, QSpinBox, QWidget

from forgem.ui import message, themes
from forgem.ui.editor import EditorTabs
from forgem.ui.widgets import ComboPopupDelegate, install_dialog_polisher, style_button_box


def spin(app):
    for _ in range(12):
        app.processEvents()


@pytest.fixture
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    install_dialog_polisher(application)
    yield application
    themes.apply_theme(application, "dark")


@pytest.fixture
def editors(app, tmp_path):
    tabs = EditorTabs()
    tabs.resize(700, 250)
    tabs.show()
    for name in ("main.c", "clock_config.c"):
        path = tmp_path / name
        path.write_text("int count;\n")
        editor = tabs.open_file(str(path))
        editor.insertPlainText("/* changed */\n")
    spin(app)
    yield tabs
    for editor in tabs.editors():
        editor.document().setModified(False)
    tabs.close()
    tabs.deleteLater()
    spin(app)


@pytest.mark.parametrize("outcome", ["save", "discard", "cancel", "escape", "close"])
def test_unsaved_dialog_returns_only_the_explicit_outcome(app, outcome):
    dialog = message.save_changes_dialog(None, "main.c")
    assert dialog.default_key == "save"
    assert dialog.escape_key == "cancel"

    def choose():
        if outcome == "escape":
            QTest.keyClick(dialog, Qt.Key_Escape)
        elif outcome == "close":
            dialog.close()
        else:
            QTest.mouseClick(dialog.buttons[outcome], Qt.LeftButton)

    QTimer.singleShot(0, choose)
    assert dialog.run() == ("cancel" if outcome in ("escape", "close") else outcome)
    dialog.deleteLater()
    spin(app)


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_long_filename_and_translated_button_labels_fit(app, scale):
    original = QFont(app.font())
    enlarged = QFont(original)
    enlarged.setPointSizeF(original.pointSizeF() * scale)
    app.setFont(enlarged)
    for widget_class in themes.THEMED_FONT_CLASSES:
        app.setFont(enlarged, widget_class)
    try:
        filename = "stm32f4xx_hal_peripheral_clock_configuration_overrides_" + "x" * 90 + ".c"
        dialog = message.save_changes_dialog(None, filename)
        dialog.buttons["discard"].setText("Änderungen nicht speichern")
        for button in dialog.buttons.values():
            message.fit_button(button)
        dialog.show()
        spin(app)
        for button in dialog.buttons.values():
            assert button.width() >= button.fontMetrics().horizontalAdvance(button.text()) + 28
            assert button.height() >= button.fontMetrics().height() + 6
        assert filename in dialog.text.text().replace("\u200b", "")
        assert "\u200b" in dialog.text.text()
        assert dialog.text.height() >= dialog.text.heightForWidth(dialog.text.width())
        assert dialog.width() <= app.primaryScreen().availableGeometry().width()
        dialog.close()
        dialog.deleteLater()
    finally:
        themes.apply_theme(app, "dark")
    spin(app)


@pytest.mark.parametrize("focused,expected", [("save", "save"), ("cancel", "cancel"), ("discard", "discard")])
def test_enter_respects_the_focused_dialog_action(app, focused, expected):
    dialog = message.save_changes_dialog(None, "main.c")

    def press_enter():
        dialog.buttons[focused].setFocus()
        QTest.keyClick(dialog.buttons[focused], Qt.Key_Return)

    QTimer.singleShot(0, press_enter)
    assert dialog.run() == expected
    dialog.deleteLater()
    spin(app)


def test_standard_dialog_box_buttons_are_content_sized(app):
    box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel | QDialogButtonBox.Discard)
    box.button(QDialogButtonBox.Discard).setText("Close without saving any changes")
    style_button_box(box)
    box.show()
    spin(app)
    for button in box.buttons():
        assert button.width() >= button.fontMetrics().horizontalAdvance(button.text()) + 28
        assert button.icon().isNull()
    box.close()
    box.deleteLater()


def test_destructive_confirm_defaults_to_cancel(app, monkeypatch):
    observed = []

    def inspect(dialog):
        observed.append(dialog)
        assert dialog.default_key == "cancel"
        assert dialog.buttons["ok"].property("variant") == "danger"
        return "cancel"

    monkeypatch.setattr(message.ForgeMessage, "run", inspect)
    assert not message.confirm(None, "Erase chip?", action="Erase chip", destructive=True)
    observed[0].deleteLater()


def test_save_completes_before_the_tab_is_removed(app, editors, monkeypatch):
    editor = editors.tabs.widget(0)
    path = editor.path
    expected = editor.toPlainText()
    monkeypatch.setattr(message, "ask_save", lambda *args: "save")
    assert editors.close_tab(0)
    assert editors.tabs.indexOf(editor) == -1
    with open(path, encoding="utf-8") as stream:
        assert stream.read() == expected


def test_failed_save_keeps_the_tab_and_its_changes(app, editors, monkeypatch):
    editor = editors.tabs.widget(0)
    errors = []
    original = editor.toPlainText()

    def cannot_save():
        raise PermissionError("Read-only target")

    monkeypatch.setattr(editor, "save", cannot_save)
    monkeypatch.setattr(message, "ask_save", lambda *args: "save")
    monkeypatch.setattr(message, "error", lambda *args, **kwargs: errors.append(args))
    assert not editors.close_tab(0)
    assert editors.tabs.indexOf(editor) == 0
    assert editor.is_modified and editor.toPlainText() == original
    assert errors and "still in the editor" in errors[0][2]


def test_cancel_after_discard_keeps_all_tabs_and_prompts_again(app, editors, monkeypatch):
    choices = iter(["discard", "cancel", "cancel"])
    calls = []

    def ask(*args):
        calls.append(args[1])
        return next(choices)

    monkeypatch.setattr(message, "ask_save", ask)
    assert not editors.close_all()
    assert editors.tabs.count() == 2
    assert len(editors.unsaved()) == 2
    assert not editors.close_tab(0)
    assert len(calls) == 3
    assert editors.tabs.count() == 2


def test_discard_requires_explicit_selection_and_leaves_disk_unchanged(app, editors, monkeypatch):
    editor = editors.tabs.widget(0)
    path = editor.path
    monkeypatch.setattr(message, "ask_save", lambda *args: "discard")
    assert editors.close_tab(0)
    with open(path, encoding="utf-8") as stream:
        assert stream.read() == "int count;\n"


def test_cancelled_application_exit_keeps_services_alive(app, tmp_path, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    window = MainWindow(settings)
    window.show()
    path = tmp_path / "main.c"
    path.write_text("int main(void) {}\n")
    editor = window.editors.open_file(str(path))
    editor.insertPlainText("/* unsaved */\n")
    stopped = []
    shutdown = window.intel.shutdown
    monkeypatch.setattr(window.intel, "shutdown", lambda: stopped.append("intel"))
    monkeypatch.setattr(window.live_hub, "stop_all", lambda: stopped.append("live"))
    monkeypatch.setattr(message, "ask_save", lambda *args: "cancel")
    try:
        assert not window.close()
        assert not stopped and editor.is_modified
        assert window.editors.tabs.indexOf(editor) >= 0
    finally:
        editor.document().setModified(False)
        shutdown()
        window.close()
        window.deleteLater()
        spin(app)


def test_cancelled_project_close_keeps_the_debug_session(app, tmp_path, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.core.templates import create_project
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    project = create_project(str(tmp_path / "project"), "blinky", "STM32F103C8")
    window = MainWindow(settings)
    window.show()
    window.open_project(project.path)
    editor = window.editors.open_file(project.abspath("src/main.c"))
    editor.insertPlainText("/* keep my changes */\n")
    stopped = []
    monkeypatch.setattr(window, "stop_debug", lambda: stopped.append(True))
    monkeypatch.setattr(message, "ask_save", lambda *args: "cancel")
    window.session = object()
    try:
        assert not window.close_project()
        assert window.project is not None and window.session is not None
        assert not stopped and editor.is_modified
    finally:
        window.session = None
        editor.document().setModified(False)
        window.close()
        window.deleteLater()
        spin(app)


def test_message_helpers_release_closed_widgets(app):
    parent = QWidget()

    def dismiss():
        QApplication.activeModalWidget().reject()

    QTimer.singleShot(0, dismiss)
    assert message.ask_save(parent, "main.c") == "cancel"
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not parent.findChildren(message.ForgeMessage)
    QTimer.singleShot(0, dismiss)
    message.info(parent, "Build finished")
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not parent.findChildren(message.ForgeMessage)
    parent.deleteLater()


def test_start_page_mark_and_action_icons_refresh_with_theme(app, monkeypatch):
    from PySide6.QtWidgets import QLabel
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    window = MainWindow(settings)
    page = window.start_page
    labels = [label for label in page.findChildren(QLabel) if label.property("iconName")]
    before = [label.pixmap().toImage() for label in labels]
    mark = page.banner.logo.pixmap().toImage()
    try:
        window.apply_theme("light")
        assert mark != page.banner.logo.pixmap().toImage()
        assert all(image != label.pixmap().toImage() for image, label in zip(before, labels))
    finally:
        window.close()
        window.deleteLater()
        spin(app)


@pytest.mark.parametrize("editable", [False, True])
def test_dropdown_keeps_keyboard_selection_and_escape(app, editable):
    combo = QComboBox()
    combo.setEditable(editable)
    combo.addItems(["Debug", "Release", "Size"])
    combo.show()
    spin(app)
    assert isinstance(combo.itemDelegate(), ComboPopupDelegate)
    assert "combobox-popup: 0" in app.styleSheet()
    combo.showPopup()
    spin(app)
    QTest.keyClick(combo.view(), Qt.Key_Down)
    QTest.keyClick(combo.view(), Qt.Key_Return)
    spin(app)
    assert combo.currentText() == "Release"
    combo.showPopup()
    QTest.keyClick(combo.view(), Qt.Key_Down)
    QTest.keyClick(combo.view(), Qt.Key_Escape)
    assert combo.currentText() == "Release"
    combo.close()
    combo.deleteLater()
    spin(app)


def test_popup_is_bounded_by_the_screen_and_restyles(app):
    host = QWidget()
    combo = QComboBox(host)
    combo.addItems([f"Target {number}" for number in range(80)])
    combo.setMaxVisibleItems(12)
    host.resize(220, 50)
    screen = host.screen().availableGeometry()
    host.move(screen.right() - 230, screen.bottom() - 60)
    host.show()
    spin(app)
    combo.showPopup()
    spin(app)
    popup = combo.view().window()
    assert screen.contains(popup.geometry())
    assert popup.objectName() == "comboPopup"
    assert not popup.mask().isEmpty()
    combo.hidePopup()
    themes.apply_theme(app, "light")
    assert themes.current().p.elevated in popup.styleSheet()
    host.close()
    host.deleteLater()
    spin(app)


def test_numeric_control_preserves_suffix_validation_and_steps(app):
    spinbox = QSpinBox()
    spinbox.setRange(5, 2000)
    spinbox.setSuffix(" Hz")
    spinbox.setValue(200)
    spinbox.show()
    spin(app)
    QTest.keyClick(spinbox, Qt.Key_Up)
    assert spinbox.value() == 201 and spinbox.text() == "201 Hz"
    spinbox.setValue(2000)
    QTest.keyClick(spinbox, Qt.Key_Up)
    assert spinbox.value() == 2000
    assert spinbox.lineEdit().textMargins().left() > 0
    spinbox.close()
    spinbox.deleteLater()


def test_analyzer_keeps_the_value_column_visible_in_a_narrow_signal_list(app):
    from PySide6.QtWidgets import QSplitter
    from forgem.debug.live import Signal
    from forgem.ui.analyzer import LiveHub, LogicAnalyzer
    analyzer = LogicAnalyzer(LiveHub())
    analyzer.resize(900, 350)
    analyzer.add_signal(Signal("long_peripheral_counter_name", 0x20000020))
    analyzer.show()
    spin(app)
    analyzer.findChild(QSplitter).setSizes([260, 640])
    spin(app)
    header = analyzer.list.header()
    assert header.sectionPosition(3) + header.sectionSize(3) <= analyzer.list.viewport().width()
    assert analyzer.list.topLevelItem(0).toolTip(2) == "unsigned 32-bit"
    analyzer.close()
    analyzer.deleteLater()
    spin(app)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_engineering_icons_have_hues_and_disabled_icons_are_muted(app, theme):
    from forgem.ui.icons import icon
    themes.apply_theme(app, theme)
    for name in ("build", "rebuild", "download", "debug", "simulate", "run", "halt", "stop"):
        enabled = icon(name).pixmap(QSize(32, 32), QIcon.Normal).toImage()
        disabled = icon(name).pixmap(QSize(32, 32), QIcon.Disabled).toImage()
        colorful = [enabled.pixelColor(x, y) for y in range(32) for x in range(32)
                    if enabled.pixelColor(x, y).alpha() > 100]
        muted = [disabled.pixelColor(x, y) for y in range(32) for x in range(32)
                 if disabled.pixelColor(x, y).alpha() > 100]
        assert colorful and muted
        assert max(color.hsvSaturationF() for color in colorful) > 0.3
        assert max(color.hsvSaturationF() for color in muted) < 0.3
    for side in (16, 24, 32, 48, 64, 128, 256):
        image = icon("app").pixmap(side, side).toImage()
        assert not image.isNull() and image.pixelColor(side // 2, side // 2).alpha() > 0
