"""Shared components keep their contracts in every state: focus is shown for keyboard
users only, menu hover is clearly visible, steppers stop at their limits without
moving, status chips never rely on colour alone, and cut text is never lost."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton, QVBoxLayout  # noqa: E402

from forgem.ui import design, themes  # noqa: E402
from forgem.ui.widgets import ElidedLabel, Stepper, StatusChip, STATUS_TONES  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    yield application
    themes.apply_theme(application, "dark")
    application.processEvents()


# ---------------------------------------------------------------- focus-visible
@pytest.fixture
def two_buttons(app):
    dlg = QDialog()
    lay = QVBoxLayout(dlg)
    first, second = QPushButton("First"), QPushButton("Second")
    lay.addWidget(first)
    lay.addWidget(second)
    dlg.show()
    dlg.activateWindow()
    app.processEvents()
    yield dlg, first, second
    dlg.close()
    dlg.deleteLater()


def test_automatic_and_mouse_focus_show_no_ring(app, two_buttons):
    dlg, first, second = two_buttons
    QTest.mouseClick(second, Qt.LeftButton)                  # the person is using the pointer
    first.setFocus(Qt.OtherFocusReason)                      # what a dialog does when it opens
    app.processEvents()
    assert first.hasFocus() and not first.property("focusVisible")
    first.setFocus(Qt.TabFocusReason)                        # Qt moving focus on by itself
    app.processEvents()
    assert not first.property("focusVisible")


def test_keyboard_navigation_shows_the_ring_until_the_pointer_is_used(app, two_buttons):
    dlg, first, second = two_buttons
    first.setFocus(Qt.OtherFocusReason)
    app.processEvents()
    QTest.keyClick(first, Qt.Key_Tab)
    app.processEvents()
    assert second.hasFocus() and second.property("focusVisible")
    QTest.mouseClick(first, Qt.LeftButton)
    app.processEvents()
    assert not second.property("focusVisible")
    assert not first.property("focusVisible")


def test_text_fields_keep_their_editing_focus():
    from PySide6.QtWidgets import QComboBox, QLineEdit
    from forgem.ui.widgets import wants_focus_ring
    assert not wants_focus_ring(QLineEdit())                 # always shows where typing goes
    editable = QComboBox()
    editable.setEditable(True)
    assert not wants_focus_ring(editable)
    assert wants_focus_ring(QPushButton()) and wants_focus_ring(QComboBox())


# ---------------------------------------------------------------- menu hover
def _luminance(color) -> float:
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(color.red()) + 0.7152 * channel(color.green()) + 0.0722 * channel(color.blue())


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_menu_item_under_the_pointer_is_clearly_visible(app, theme):
    themes.apply_theme(app, theme)
    menu = QMenu()
    hovered, other = menu.addAction("Open Project…"), menu.addAction("Close Project")
    menu.resize(menu.sizeHint())
    menu.show()
    menu.setActiveAction(hovered)
    app.processEvents()
    image = menu.grab().toImage()
    try:
        a, b = menu.actionGeometry(hovered), menu.actionGeometry(other)
        bg_hover = image.pixelColor(a.left() + 6, a.center().y())
        bg_plain = image.pixelColor(b.left() + 6, b.center().y())
        high, low = sorted((_luminance(bg_hover), _luminance(bg_plain)), reverse=True)
        ratio = (high + 0.05) / (low + 0.05)
        # The row stays a calm tint, but it is unmistakable (the old light hover was 1.21:1).
        assert ratio >= 1.25, f"{theme}: hover {bg_hover.name()} on {bg_plain.name()} is {ratio:.2f}:1"
        p = themes.current().p
        assert design.contrast(p.text, bg_hover.name()) >= 7.0     # the text on it stays readable
        # Hover does not move the row or change its height.
        menu.setActiveAction(other)
        app.processEvents()
        assert menu.actionGeometry(hovered) == a and menu.actionGeometry(other) == b
    finally:
        menu.close()
        menu.deleteLater()
        themes.apply_theme(app, "dark")


def test_menu_bar_hover_differs_from_the_bar(app):
    for name in ("dark", "light"):
        themes.apply_theme(app, name)
        p = themes.current().p
        hover = design.raised_hover(p.chrome, p.accent, themes.current().dark)
        assert design.channel_distance(hover, p.chrome) >= 20, name
    themes.apply_theme(app, "dark")


# ---------------------------------------------------------------- stepper
def test_stepper_stops_at_its_limits_and_never_moves(app):
    stepper = Stepper(1, 3, 1, " px", name="Cursor width")
    stepper.setValue(2)
    stepper.resize(stepper.sizeHint())
    stepper.show()
    app.processEvents()
    geometry = [w.geometry() for w in (stepper.minus, stepper.spin, stepper.plus)]
    seen = []
    stepper.valueChanged.connect(seen.append)
    stepper.plus.click()
    assert stepper.value() == 3 and not stepper.plus.isEnabled() and stepper.minus.isEnabled()
    stepper.minus.click()
    stepper.minus.click()
    assert stepper.value() == 1 and not stepper.minus.isEnabled() and stepper.plus.isEnabled()
    assert seen == [3, 2, 1]
    app.processEvents()
    assert [w.geometry() for w in (stepper.minus, stepper.spin, stepper.plus)] == geometry
    gap = stepper.spin.geometry().left() - stepper.minus.geometry().right() - 1
    assert gap == design.SPACE["xs"]                         # separate targets, never touching
    stepper.setEnabled(False)
    assert not stepper.minus.isEnabled() and not stepper.plus.isEnabled()
    stepper.setEnabled(True)
    assert stepper.plus.isEnabled() and not stepper.minus.isEnabled()
    assert stepper.minus.toolTip() == "Decrease Cursor width"
    stepper.close()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_stepper_value_is_drawn_with_room_for_its_widest_text(app, theme):
    """The number is drawn by the spin box's inner line edit.  Qt's stylesheet style once gave
    that line edit a 1 px width (NoButtons plus the theme's ::up-button rules), so every
    preference stepper showed an empty box: measure the line edit and the pixels, not the box."""
    themes.apply_theme(app, theme)
    try:
        for args, value, text in (((0, 128, 1, "", "Automatic"), 0, "Automatic"),
                                  ((1, 16, 1, " columns"), 16, "16 columns")):
            stepper = Stepper(*args)
            stepper.setValue(value)
            stepper.show()
            app.processEvents()
            edit = stepper.spin.lineEdit()
            assert edit.text() == text
            assert edit.width() >= edit.fontMetrics().horizontalAdvance(text)
            image = stepper.spin.grab().toImage()
            background = image.pixelColor(3, image.height() // 2)
            row = image.height() // 2
            inked = sum(1 for x in range(image.width() // 4, 3 * image.width() // 4)
                        for y in range(row - 4, row + 4)
                        if abs(image.pixelColor(x, y).lightness() - background.lightness()) > 60)
            assert inked > 10, f"no text drawn in the {theme} stepper for {text!r}"
            stepper.close()
    finally:
        themes.apply_theme(app, "dark")


# ---------------------------------------------------------------- status chip
def test_status_chips_carry_a_word_and_an_icon_for_every_state(app):
    chip = StatusChip()
    for kind in STATUS_TONES:
        chip.set_status(kind)
        assert chip.text() and chip.icon.pixmap() is not None and not chip.icon.pixmap().isNull()
        assert chip.accessibleName() == f"Status: {chip.text()}"
    chip.set_status("installed", "Installed")
    assert chip.frame.property("tone") == "success"
    chip.set_status("failed", "Failed")
    assert chip.frame.property("tone") == "error"


# ---------------------------------------------------------------- elided text
def test_cut_text_is_available_as_a_tooltip_and_only_while_cut(app):
    label = ElidedLabel("/home/someone/projects/blinky/build/debug/firmware.elf", mode=Qt.ElideMiddle)
    label.resize(120, 24)
    label.show()
    label.repaint()
    app.processEvents()
    assert label.toolTip() == label.text()
    label.resize(label.sizeHint().width() + 10, 24)
    label.repaint()
    app.processEvents()
    assert label.toolTip() == ""
    label.setToolTip("An explicit explanation")
    label.resize(120, 24)
    label.repaint()
    app.processEvents()
    assert label.toolTip() == "An explicit explanation"
    assert label.minimumSizeHint().width() == 0
    label.close()
