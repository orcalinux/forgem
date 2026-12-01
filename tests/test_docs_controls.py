import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QComboBox, QDialogButtonBox, QPushButton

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


def test_tool_manager_lists_every_registered_tool_and_fits_the_screen():
    """Preferences › Toolchains hands tools to the Tool Manager, which shows every tool
    ForgeM drives (one row each) and never opens taller than the screen."""
    from forgem.core import tools
    from forgem.core.tools import ToolState, ToolStatus
    from forgem.ui.tool_manager import ToolManagerDialog

    app = QApplication.instance() or QApplication([])
    prefs = SettingsDialog(Settings(), actions={"tools": lambda: None})
    prefs.show_category("toolchains")
    button = next(b for b in prefs.pages["toolchains"].findChildren(QPushButton) if "Tool Manager" in b.text())
    assert button.isEnabled()
    prefs.reject()

    def discover(ids=None):
        return [ToolStatus(s, state=ToolState.NOT_DETECTED) for s in tools.TOOLS if ids is None or s.id in ids]
    dialog = ToolManagerDialog(Settings(), discover=discover, save=lambda: None)
    dialog.wait_for_detection(10000)
    dialog.show()
    app.processEvents()
    assert list(dialog.rows) == [s.id for s in tools.TOOLS if s.category in dialog.categories]
    assert set(dialog.rows) == set(tools.SPEC)
    assert dialog.scroll.horizontalScrollBar().maximum() == 0
    screen = dialog.screen().availableGeometry()
    assert dialog.height() <= screen.height()
    dialog.reject()
