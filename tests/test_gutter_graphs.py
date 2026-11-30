"""Real production gutter geometry, sampled graph state and semantic Help icons."""

from dataclasses import replace
from pathlib import Path

import pytest

from forgem.ui.rtos_graph_state import GraphState, derive


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def editors(app, tmp_path):
    from forgem.ui.editor import EditorTabs
    widget = EditorTabs()
    widget.resize(1000, 600)
    for name, count in (("short.c", 9), ("long.cpp", 1205), ("startup.s", 65)):
        path = tmp_path / name
        path.write_text("\n".join(f"item_{number}" for number in range(count)))
        widget.open_file(str(path))
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()


def test_open_editors_share_digits_and_fixed_lanes_without_shrinking_on_switch(app, editors):
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtTest import QTest
    frames = []

    def geometry():
        return [(editor.gutter_width(), editor.viewportMargins().left(), editor.viewport().x())
                for editor in editors.editors()]

    class Recorder(QObject):
        def eventFilter(self, watched, event):
            if event.type() in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Paint):
                frames.append(geometry())
            return False

    recorder = Recorder()
    for editor in editors.editors():
        editor.viewport().installEventFilter(recorder)
        editor.gutter.installEventFilter(recorder)
    baseline = geometry()
    assert len(set(baseline)) == 1
    assert all(editor.gutter_digits == 4 for editor in editors.editors())
    for index in (0, 1, 0, 2, 1, 2, 0):
        editors.tabs.setCurrentIndex(index)
        frames.append(geometry())
        app.processEvents()
        QTest.qWait(5)
    assert frames and all(frame == baseline for frame in frames)
    editors.close_tab(1)
    assert all(editor.gutter_digits == 4 for editor in editors.editors())
    assert all(editor.gutter_width() == baseline[0][0] for editor in editors.editors())


def test_markers_and_diagnostics_never_shift_source_or_number_lane(app, editors):
    editor = editors.editors()[0]
    before = editor.gutter_geometry()
    source = editor.viewportMargins().left()
    editor.toggle_breakpoint(2)
    editor.set_exec_line(2)
    editor.set_diagnostics([(2, "error", "An example diagnostic")])
    app.processEvents()
    assert editor.gutter_geometry() == before
    assert editor.viewportMargins().left() == source
    editor.toggle_breakpoint(2)
    assert editor.gutter_geometry() == before
    assert before.breakpoint.right() <= before.execution.left()
    assert before.execution.right() < before.numbers.left()
    assert before.numbers.right() < before.diagnostics.left()


def test_line_number_click_selects_text_and_only_breakpoint_lane_toggles(app, editors):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    editor = editors.editors()[0]
    editors.tabs.setCurrentWidget(editor)
    app.processEvents()
    top = editor.blockBoundingGeometry(editor.firstVisibleBlock()).translated(editor.contentOffset()).top()
    vertical = int(top + editor.fontMetrics().height() / 2)
    lanes = editor.gutter_geometry()
    QTest.mouseClick(editor.gutter, Qt.LeftButton, pos=QPoint(int(lanes.numbers.center().x()), vertical))
    assert editor.textCursor().hasSelection()
    assert not editor.breakpoints
    QTest.mouseClick(editor.gutter, Qt.LeftButton, pos=QPoint(int(lanes.execution.center().x()), vertical))
    assert not editor.breakpoints
    QTest.mouseClick(editor.gutter, Qt.LeftButton, pos=QPoint(int(lanes.breakpoint.center().x()), vertical))
    assert editor.breakpoints == {1}


def test_zoom_and_font_changes_keep_all_editors_aligned(editors):
    original = editors.editors()[0].gutter_width()
    editors.zoom_in()
    assert len({editor.gutter_width() for editor in editors.editors()}) == 1
    assert editors.editors()[0].gutter_width() >= original
    assert all(editor.gutter_geometry().breakpoint.width() == editor.gutter_geometry().execution.width()
               for editor in editors.editors())
    assert all(editor.viewportMargins().left() == editor.gutter_width() for editor in editors.editors())


def test_sampled_graph_state_keeps_connectivity_execution_and_recordings_separate():
    initial = derive(GraphState())
    assert not initial.start_enabled and not initial.clear_enabled
    assert initial.status == "Not connected"
    ready = GraphState(connected=True, available=True, kernel=True, target="stopped")
    assert derive(ready).start_enabled and not derive(ready).active
    running = replace(ready, requested=True, running=True, recorded=True)
    controls = derive(running)
    assert controls.label == "Stop Live Graphs" and controls.clear_enabled
    assert "halted" in controls.status and "not measured CPU" in controls.explanation
    assert derive(replace(running, target="running")).active
    recorded = derive(replace(running, connected=False, available=False, running=False, requested=False))
    assert recorded.status == "Recorded observations"
    assert recorded.clear_enabled and not recorded.start_enabled
    bare_metal = derive(replace(ready, kernel=False))
    assert bare_metal.status == "FreeRTOS not detected" and not bare_metal.start_enabled
    failed = derive(replace(running, running=False, error="Connection closed"))
    assert failed.status == "Acquisition failed" and "Connection closed" in failed.explanation
    assert not failed.active


@pytest.mark.parametrize("width", [320, 420, 800])
def test_live_graphs_toolbar_is_inset_and_help_opens_the_real_route(app, width):
    from PySide6.QtWidgets import QVBoxLayout, QWidget
    from forgem.ui.analyzer import LiveHub, RtosGraphs
    from forgem.ui.design import SPACE
    owner = QWidget()
    routes = []
    owner.show_help = routes.append
    layout = QVBoxLayout(owner)
    graphs = RtosGraphs(LiveHub())
    layout.addWidget(graphs)
    owner.resize(width, 700)
    owner.show()
    app.processEvents()
    point = graphs.run_btn.mapTo(graphs, graphs.run_btn.rect().topLeft())
    assert point.x() >= SPACE["md"] and point.y() >= SPACE["sm"]
    assert not graphs.run_btn.isEnabled()
    assert not graphs.clear_btn.isEnabled()
    assert graphs.clear_btn.text() == "Clear History"
    assert graphs.window.currentText() and graphs.window.currentData() > 0
    assert graphs.window_s == graphs.window.currentData()
    assert graphs.run_btn.geometry().right() + SPACE["sm"] <= graphs.clear_btn.geometry().left()
    graphs.help_btn.click()
    assert routes == ["freertos"]
    owner.close()
    owner.deleteLater()


def test_every_published_help_page_has_a_semantic_locally_bundled_icon():
    from forgem.docs_site import PAGE_ICONS, ROUTES, documentation_icon
    root = Path(__file__).resolve().parents[1]
    import re
    pages = re.findall(r"^\s+- [^:\n]+:\s+([\w/-]+\.md)\s*$",
                       (root / "mkdocs.yml").read_text(), re.MULTILINE)
    assert len(pages) >= 30
    for page in pages:
        assert page.removesuffix(".md") in PAGE_ICONS, page
    for route in ROUTES:
        asset = root / "forgem/ui/assets/lucide" / (documentation_icon(route) + ".svg")
        assert asset.is_file(), route
    assert len({documentation_icon(route) for route in ROUTES}) >= 16
