import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QComboBox, QDialogButtonBox

from forgem.core.settings import Settings
from forgem.ui.dialogs import SettingsDialog


def test_editor_font_picker_discovers_installed_fixed_pitch_families():
    app = QApplication.instance() or QApplication([])
    settings = Settings()
    dialog = SettingsDialog(settings)
    assert isinstance(dialog.font_family, QComboBox)
    assert dialog.font_family.isEditable()
    actual = {dialog.font_family.itemText(index) for index in range(dialog.font_family.count())}
    expected = {family for family in QFontDatabase.families() if QFontDatabase.isFixedPitch(family)}
    assert expected <= actual
    dialog.font_family.setCurrentText("Custom Mono Family")
    assert dialog.result_settings().editor_font_family == "Custom Mono Family"
    assert any(box.button(QDialogButtonBox.Help) for box in dialog.findChildren(QDialogButtonBox))
    dialog.reject()


def test_help_opened_from_a_modal_dialog_is_usable_and_returns_home(monkeypatch, tmp_path):
    """Qt blocks every window except a modal dialog and its children, so Help opened from a
    dialog's Help button must be lent to that dialog and handed back when it finishes."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QWidget
    from forgem.ui import help as help_module

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(help_module, "webengine_available", lambda: False)
    home = QWidget()
    home.show()
    dialog = QDialog(home)
    dialog.setWindowModality(Qt.ApplicationModal)
    dialog.show()
    app.processEvents()
    assert QApplication.activeModalWidget() is dialog

    center = help_module.HelpCenter(home, root=tmp_path)
    center.show()
    center.setGeometry(120, 90, 900, 640)
    before = center.geometry()
    center.follow_modal(home)
    assert center.parentWidget() is dialog
    assert center.isWindow() and center.isVisible()

    dialog.reject()
    app.processEvents()
    assert center.parentWidget() is home
    assert center.isWindow() and center.isVisible()
    assert center.geometry().size() == before.size()

    center.follow_modal(home)
    assert center.parentWidget() is home
    center.close()
    home.close()


def test_settings_shows_every_detected_tool_without_an_inner_scroll():
    app = QApplication.instance() or QApplication([])
    dialog = SettingsDialog(Settings())
    dialog.show()
    app.processEvents()
    tree = dialog.found
    rows = tree.topLevelItemCount()
    assert rows == 11
    assert tree.verticalScrollBar().maximum() == 0
    last = tree.visualItemRect(tree.topLevelItem(rows - 1))
    assert tree.viewport().rect().contains(last)
    screen = dialog.screen().availableGeometry()
    assert dialog.height() <= max(480, int(screen.height() * 0.9))
    dialog.reject()
