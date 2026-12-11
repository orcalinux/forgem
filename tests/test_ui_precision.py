"""Global precision checks: the analyzer state model, the time-window selector,
the ellipsis icons and the field-plus-action spacing."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from forgem.ui.analyzer_state import (Acquisition, AnalyzerState, Link, Target, derive, from_session_state)


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------- state model
def test_pause_is_unavailable_with_nothing_connected():
    c = derive(AnalyzerState())
    assert not c.pause_enabled and not c.pause_checked
    assert c.start_text == "Start" and not c.start_enabled
    assert c.empty_title == "Not connected"
    assert c.status == ""


def test_pause_view_only_while_acquiring_and_resuming_restores_following():
    idle = derive(AnalyzerState(link=Link.CONNECTED, signals=1, enabled_signals=1))
    assert not idle.pause_enabled and idle.pause_text == "Pause View"
    active = derive(AnalyzerState(link=Link.CONNECTED, acquisition=Acquisition.ACTIVE,
                                  signals=1, enabled_signals=1))
    assert active.pause_enabled and active.start_text == "Stop" and active.start_icon == "square"
    paused = derive(AnalyzerState(link=Link.CONNECTED, acquisition=Acquisition.ACTIVE,
                                  view_paused=True, signals=1, enabled_signals=1))
    assert paused.pause_checked and paused.pause_text == "Resume View"
    assert paused.pause_icon == "play" and "Resume" in paused.pause_tooltip


def test_disconnect_keeps_recorded_data_available():
    c = derive(AnalyzerState(link=Link.DISCONNECTED, recorded=True))
    assert c.empty_title == "Recorded samples"
    assert c.export_enabled and c.clear_enabled
    assert not c.pause_enabled


def test_start_needs_a_connected_link_and_an_enabled_signal():
    assert not derive(AnalyzerState(link=Link.CONNECTED, signals=1)).start_enabled
    assert "Add or enable" in derive(AnalyzerState(link=Link.CONNECTED, signals=1)).start_tooltip
    assert derive(AnalyzerState(link=Link.CONNECTED, signals=1, enabled_signals=1)).start_enabled
    no_channel = derive(AnalyzerState(link=Link.NO_CHANNEL))
    assert "live sampling" in no_channel.start_tooltip.lower() or "side channel" in no_channel.start_tooltip
    assert no_channel.empty_title == "Live sampling unavailable"


def test_failed_acquisition_reports_and_reoffers_start():
    c = derive(AnalyzerState(link=Link.CONNECTED, acquisition=Acquisition.FAILED,
                             signals=1, enabled_signals=1, error="connection reset"))
    assert "connection reset" in c.status
    assert c.start_text == "Start"
    assert not c.pause_enabled


def test_halted_target_is_described_without_implying_a_paused_view():
    c = derive(AnalyzerState(link=Link.CONNECTED, target=Target.HALTED, signals=1, enabled_signals=1))
    assert "halted" in c.status
    assert not c.pause_enabled


def test_session_states_map_to_target_states():
    assert from_session_state("running") is Target.RUNNING
    assert from_session_state("stopped") is Target.HALTED
    assert from_session_state(None) is Target.UNKNOWN


def test_disconnected_state_cannot_expose_live_pause_even_with_a_late_active_snapshot():
    controls = derive(AnalyzerState(link=Link.DISCONNECTED, acquisition=Acquisition.ACTIVE, view_paused=True))
    assert not controls.pause_enabled and not controls.pause_checked
    assert controls.start_text == "Start" and not controls.start_enabled


def test_connecting_target_cannot_start_acquisition():
    controls = derive(AnalyzerState(link=Link.CONNECTED, target=Target.STARTING, signals=1, enabled_signals=1))
    assert not controls.start_enabled


# ------------------------------------------------------- the real analyzer UI
def test_time_window_is_never_blank(app):
    from forgem.ui.analyzer import LiveHub, LogicAnalyzer
    la = LogicAnalyzer(LiveHub())
    for seconds in (0.5, 2.0, 3.2, 0.075, 120.0):
        la.set_window(seconds)
        assert la.window.currentIndex() >= 0
        assert la.window.currentText().strip(), f"blank selector at {seconds}s"
        assert la.window.currentData() == pytest.approx(seconds)
    la.deleteLater()


def test_idle_analyzer_disables_pause(app):
    from forgem.ui.analyzer import LiveHub, LogicAnalyzer
    la = LogicAnalyzer(LiveHub())
    la._apply_controls()
    assert not la.pause_btn.isEnabled()
    assert la.pause_btn.text() == "Pause View"
    assert not la.run_btn.isEnabled()
    la.deleteLater()


# ------------------------------------------------------------ icon geometry
def _ink(pm):
    img = pm.toImage()
    xs, ys, area = [], [], 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixelColor(x, y).alpha() > 40:
                xs.append(x)
                ys.append(y)
                area += 1
    return (min(xs), min(ys), max(xs), max(ys), area) if xs else None


def test_ellipsis_is_three_equal_dots(app):
    from forgem.ui.icons import render
    pm = render("more", 24)
    img = pm.toImage()
    runs: list[tuple[int, int]] = []
    mid = img.height() // 2
    x = 0
    while x < img.width():
        if img.pixelColor(x, mid).alpha() > 60:
            start = x
            while x < img.width() and img.pixelColor(x, mid).alpha() > 60:
                x += 1
            runs.append((start, x - start))
        x += 1
    assert len(runs) == 3, f"expected three dots, drew {runs}"
    widths = [w for _start, w in runs]
    assert max(widths) - min(widths) <= 1


@pytest.mark.parametrize("name,vertical", [("more", False), ("more_vertical", True)])
@pytest.mark.parametrize("scale", [1.0, 1.5, 2.0])
def test_overflow_icons_have_three_identical_clusters_at_supported_virtual_scales(app, name, vertical, scale):
    from forgem.ui.icons import render
    image = render(name, 16, scale=scale).toImage()
    mid = image.width() // 2
    pixels = [image.pixelColor(mid, position) if vertical else image.pixelColor(position, mid)
              for position in range(image.width())]
    clusters, cluster = [], []
    for position, pixel in enumerate(pixels):
        if pixel.alpha() > 60:
            cluster.append(position)
        elif cluster:
            clusters.append(cluster)
            cluster = []
    if cluster:
        clusters.append(cluster)
    assert len(clusters) == 3
    assert max(map(len, clusters)) - min(map(len, clusters)) <= 1
    assert clusters[1][0] - clusters[0][0] == clusters[2][0] - clusters[1][0]


@pytest.mark.parametrize("name", ["run", "halt", "stop", "more", "help", "chip"])
def test_transport_icons_stay_inside_their_box(app, name):
    from forgem.ui.icons import render
    box = _ink(render(name, 16))
    assert box is not None
    left, top, right, bottom, area = box
    assert left >= 0 and top >= 0 and right <= 15 and bottom <= 15
    width, height = right - left + 1, bottom - top + 1
    assert 3 <= width <= 16, (name, box)
    assert (2 <= height <= 16) if name == "more" else (5 <= height <= 16), (name, box)
    assert area >= 12


def test_pause_and_stop_have_similar_optical_weight(app):
    from forgem.ui.icons import render
    pause = _ink(render("halt", 16))
    stop = _ink(render("stop", 16))
    assert pause and stop
    ratio = pause[4] / stop[4]
    assert 0.55 <= ratio <= 1.6, (pause, stop)


# ------------------------------------------------- field plus action geometry
def test_field_row_keeps_the_action_apart(app):
    from PySide6.QtWidgets import QLineEdit, QPushButton, QWidget
    from forgem.ui.widgets import field_row
    host = QWidget()
    field, button = QLineEdit(), QPushButton("Browse…")
    lay = field_row(field, button)
    host.setLayout(lay)
    host.adjustSize()
    assert lay.spacing() >= 8
    assert field.geometry().right() + 8 <= button.geometry().left() + 1


def test_new_file_dialog_is_content_sized(tmp_path, app):
    from PySide6.QtWidgets import QPushButton
    from forgem.core.settings import Settings
    from forgem.core.templates import create_project
    from forgem.ui.file_dialogs import NewFileDialog
    project = create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False)
    d = NewFileDialog(project)
    assert abs(d.height() - d.sizeHint().height()) <= 40, (d.height(), d.sizeHint().height())
    browse = d.findChild(QPushButton, "newFileBrowse")
    assert browse is not None
    directory = d.findChild(type(d.name), "newFileDirectory") or d.findChild(type(d.name))
    assert directory is not None
    d.deleteLater()


def test_icon_button_keeps_geometry_and_focus_during_interactions(app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    from forgem.ui import themes
    from forgem.ui.widgets import icon_button
    from forgem.ui.design import SIZE
    themes.apply_theme(app, "dark")
    host = QWidget()
    row = QHBoxLayout(host)
    button = icon_button("help", "Open guide")
    row.addWidget(button)
    host.show()
    app.processEvents()
    original = button.geometry()
    assert button.iconSize().width() == SIZE["panel_icon"]
    assert button.accessibleName() == "Open guide"
    button.setFocus()
    QTest.mouseMove(button, button.rect().center())
    assert button.geometry() == original
    QTest.mousePress(button, Qt.LeftButton, pos=button.rect().center())
    assert button.geometry() == original
    QTest.mouseRelease(button, Qt.LeftButton, pos=button.rect().center())
    QTest.mouseMove(host, QPoint(1, 1))
    assert button.geometry() == original
    host.close()
    host.deleteLater()


def test_overflow_menu_does_not_add_an_arrow_or_squeeze_the_three_dots(app):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget
    from forgem.ui import themes
    from forgem.ui.widgets import icon_button
    themes.apply_theme(app, "dark")
    host = QWidget()
    row = QHBoxLayout(host)
    plain = icon_button("more", "More actions")
    popup = icon_button("more", "More actions")
    popup.setPopupMode(QToolButton.InstantPopup)
    popup.setMenu(QMenu(popup))
    row.addWidget(plain)
    row.addWidget(popup)
    host.show()
    app.processEvents()
    QTest.mouseMove(host, QPoint(1, 1))
    plain.clearFocus()
    popup.clearFocus()
    assert plain.size() == popup.size()
    first, second = plain.grab().toImage(), popup.grab().toImage()
    differences = [(column, line, first.pixelColor(column, line).name(), second.pixelColor(column, line).name())
                   for line in range(first.height()) for column in range(first.width())
                   if first.pixelColor(column, line) != second.pixelColor(column, line)]
    assert first == second, (plain.hasFocus(), popup.hasFocus(), plain.underMouse(), popup.underMouse(),
                             differences[:8])
    host.close()
    host.deleteLater()


def test_state_button_labels_reserve_identical_width(app):
    from forgem.ui.widgets import StateButton
    from forgem.ui.icons import icon
    from forgem.ui import themes
    themes.apply_theme(app, "dark")
    button = StateButton(("Pause View", "Resume View"))
    button.setIcon(icon("pause"))
    before = button.sizeHint()
    button.setText("Resume View")
    button.setIcon(icon("play"))
    assert button.sizeHint() == before
    button.setEnabled(False)
    assert button.sizeHint() == before


@pytest.mark.parametrize("width", [320, 600, 1000])
def test_instrument_groups_wrap_without_clipping_or_overlap(app, width):
    from forgem.ui.analyzer import LogicAnalyzer, LiveHub
    from forgem.ui.layouts import ControlFlowLayout
    analyzer = LogicAnalyzer(LiveHub())
    analyzer.resize(width, 400)
    analyzer.show()
    app.processEvents()
    flow = analyzer.findChild(ControlFlowLayout)
    assert flow is not None
    flow.setGeometry(flow.parentWidget().contentsRect())
    rectangles = [flow.itemAt(index).geometry() for index in range(flow.count())]
    for index, rect in enumerate(rectangles):
        assert rect.left() >= 0 and rect.right() < flow.parentWidget().width()
        assert rect.width() >= flow.itemAt(index).minimumSize().width()
        assert all(not rect.intersects(other) for other in rectangles[index + 1:])
    if width == 320:
        assert len({rect.top() for rect in rectangles}) == 3
    analyzer.close()
    analyzer.deleteLater()


def test_narrow_waveform_empty_state_fits_its_complete_explanation(app):
    from forgem.ui.analyzer import ScopeView
    scope = ScopeView()
    scope.resize(260, 160)
    scope.empty_title = "Not connected"
    scope.empty_text = "Start debugging on a board with OpenOCD or in the simulator to sample live."
    title, body = scope.empty_geometry()
    assert title.bottom() < body.top()
    assert body.bottom() <= scope.height()
    assert body.height() >= scope.fontMetrics().height() * 3


class _AliveThread:
    def is_alive(self):
        return True


def test_clear_and_export_enable_when_the_first_samples_arrive_during_acquisition(app):
    """Regression: the controls were derived once at Start (no samples yet) and
    Clear/Export stayed disabled for the whole run until Pause View re-derived them."""
    from forgem.debug import live
    from forgem.ui.analyzer import LiveHub, LogicAnalyzer
    hub = LiveHub()
    analyzer = LogicAnalyzer(hub)
    sampler = live.Sampler(lambda: None)
    trace = sampler.add(live.Signal("g_ticks", 0x20000000))
    sampler._thread = _AliveThread()
    sampler._workers.add(sampler._thread)
    hub.session, hub.sampler, hub.channel = object(), sampler, ("renode", "")
    hub.session_state = "running"
    hub.users.add("analyzer")
    controls = analyzer._apply_controls()
    assert controls.start_text == "Stop" and not controls.export_enabled
    assert not analyzer.export_btn.isEnabled() and not analyzer.clear_btn.isEnabled()
    trace.times.append(0.01)
    trace.values.append(1.0)
    analyzer._tick()
    assert analyzer.export_btn.isEnabled() and analyzer.clear_btn.isEnabled()
    assert analyzer.pause_btn.isEnabled() and not analyzer.pause_btn.isChecked()
    sampler.clear()
    analyzer._tick()
    assert not analyzer.export_btn.isEnabled() and not analyzer.clear_btn.isEnabled()
    sampler._workers.discard(sampler._thread)
    sampler._thread = None
    analyzer.deleteLater()


@pytest.mark.parametrize("width", [300, 400, 700])
def test_memory_bar_never_clips_the_address_or_read_button(app, width):
    from PySide6.QtWidgets import QLabel
    from forgem.ui.debug_views import MemoryView
    from forgem.ui.layouts import ControlFlowLayout
    view = MemoryView()
    view.resize(width, 360)
    view.show()
    app.processEvents()
    flow = view.findChild(ControlFlowLayout)
    rectangles = [flow.itemAt(index).geometry() for index in range(flow.count())]
    for index, rect in enumerate(rectangles):
        assert rect.left() >= 0 and rect.right() < flow.parentWidget().width()
        assert all(not rect.intersects(other) for other in rectangles[index + 1:])
    edit = view.addr_edit
    text_room = edit.width() - edit.minimumSizeHint().width()
    assert text_room >= 0, "address field narrower than its full sample text"
    assert edit.cursorRect().right() < edit.width()
    read = view.read_button
    assert read.width() >= read.sizeHint().width(), "Read button squeezed below its label"
    assert view.unit.geometry().right() + 4 <= view.endian.geometry().left(), "format selectors touch"
    margins = view.provenance.contentsMargins()
    assert margins.left() >= 8 and margins.right() >= 8
    if width >= 700:
        assert max(rect.top() for rect in rectangles) < min(rect.bottom() for rect in rectangles), "one row"
    view.close()
    view.deleteLater()


@pytest.mark.parametrize("width", [300, 400])
def test_peripheral_bar_shows_the_whole_filter_hint_and_spaces_its_actions(app, width):
    """Regression: the filter shared one row with the title and two actions and read
    "Find periphe…"; Load SVD… touched the Help button."""
    from PySide6.QtWidgets import QToolButton
    from forgem.ui import debug_views
    view = next(getattr(debug_views, name) for name in ("PeripheralView", "PeripheralsView")
                if hasattr(debug_views, name))()
    view.resize(width, 400)
    view.show()
    app.processEvents()
    hint = view.filter.placeholderText()
    assert view.filter.width() >= view.filter.fontMetrics().horizontalAdvance(hint) + 16
    assert not view.filter.isEnabled(), "nothing to search before an SVD is loaded"
    buttons = sorted((b for b in view.findChildren(QToolButton) if b.isVisible() and b.parent() is view.filter.parent()),
                     key=lambda b: b.x())
    assert len(buttons) >= 2
    for left, right in zip(buttons, buttons[1:]):
        assert left.geometry().right() + 6 <= right.geometry().left(), "actions touch"
    assert view.title.text() == "No SVD file loaded"
    view.close()
    view.deleteLater()


@pytest.mark.parametrize("width", [320, 600, 1000])
def test_signal_entry_shows_a_whole_placeholder_instead_of_cutting_an_example(app, width):
    """Regression: at 150 % the analyzer entry read "Add signal: g_cou…"."""
    from forgem.ui.analyzer import LogicAnalyzer, LiveHub
    analyzer = LogicAnalyzer(LiveHub())
    analyzer.resize(width, 400)
    analyzer.show()
    app.processEvents()
    entry = analyzer.entry
    shown = entry.placeholderText()
    assert shown in entry._placeholders
    assert entry._fit(shown).width() <= entry._room() or shown == entry._placeholders[-1]
    assert entry.width() >= entry._fit(entry._placeholders[-1]).width() - 1
    if width == 1000:
        assert shown != entry._placeholders[-1], "a wide bar should show the examples"
    analyzer.close()
    analyzer.deleteLater()
