"""Command discovery, offline Help, safe visualization and real artifact presentation."""

import csv
import json
import os
import struct
import time
from types import SimpleNamespace

import pytest
from conftest import checked_mi, wait_for_gui

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from forgem.core.elfinfo import ElfImage, Section, Segment, Symbol
from forgem.debug.live import Signal, Sampler, LiveError, resolve_signal
from forgem.core.visualization import make_profile, resolve_profile
from forgem.svd.parser import parse_svd, safe_register_read
from forgem.ui import themes


@pytest.fixture
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    yield application
    application.processEvents()


@pytest.fixture
def window(app, monkeypatch):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    widget = MainWindow(settings)
    widget.show()
    app.processEvents()
    yield widget
    for editor in widget.editors.editors():
        editor.document().setModified(False)
    widget.close()
    widget.deleteLater()
    app.processEvents()


def elf():
    image = ElfImage(40, 0x08000001, 0)
    image.symbols = {"counter": Symbol("counter", 0x20000000, 4, 1),
                     "large": Symbol("large", 0x20000020, 32, 1)}
    return image


def svd():
    return parse_svd("""<device><name>Test</name><peripherals><peripheral>
    <name>PORT</name><baseAddress>0x40000000</baseAddress><registers>
    <register><name>DATA</name><addressOffset>0</addressOffset><fields>
      <field><name>MODE</name><bitOffset>4</bitOffset><bitWidth>3</bitWidth></field>
    </fields></register>
    <register><name>STATUS</name><addressOffset>4</addressOffset><readAction>clear</readAction></register>
    <register><name>COMMAND</name><addressOffset>8</addressOffset><access>write-only</access></register>
    <register><name>FLAGS</name><addressOffset>12</addressOffset><fields>
      <field><name>IRQ</name><bitOffset>0</bitOffset><bitWidth>1</bitWidth>
        <readAction>modifyExternal</readAction><modifiedWriteValues>oneToClear</modifiedWriteValues></field>
    </fields></register>
    </registers></peripheral></peripherals></device>""")


def test_registered_commands_share_actions_and_have_icons(window):
    assert len(window.action_registry.commands) >= 70
    assert window.action_registry.commands["build.build"].action is window.a_build
    assert window.toolbar.widgetForAction(window.a_build) is not None
    for key, command in window.action_registry.commands.items():
        assert command.action.objectName() == key
        assert not command.action.icon().isNull()
        assert command.description and command.documentation
        if command.action.property("editorScoped"):
            # line-editing commands answer only inside a source editor (see test_editor_lines)
            assert command.action not in window.actions()
            assert command.action.shortcutContext() == Qt.WidgetShortcut
        else:
            assert command.action in window.actions()


def test_shortcut_defaults_are_unambiguous(window):
    assert window.a_find_next.shortcut().toString() == "F3"
    assert window.a_goto.shortcut().toString() == "Ctrl+G"
    for identifier, command in window.action_registry.commands.items():
        for shortcut in command.action.shortcuts():
            assert not window.action_registry.conflicts(identifier, shortcut), (identifier, shortcut.toString())


def test_shortcut_customization_rejects_conflicts_and_persists(window, tmp_path):
    registry = window.action_registry
    with pytest.raises(ValueError, match="already assigned"):
        registry.set_shortcut("edit.goto", "F3")
    registry.set_shortcut("edit.goto", "Ctrl+Alt+G")
    assert registry.overrides["edit.goto"] == "Ctrl+Alt+G"
    from forgem.core.settings import Settings
    settings = Settings(shortcuts=registry.overrides)
    settings.save()
    assert Settings.load().shortcuts == registry.overrides


def test_palette_uses_real_enabled_actions_and_supports_keyboard(app, window):
    from forgem.ui.actions import CommandPalette
    palette = CommandPalette(window.action_registry, window)
    palette.show()
    palette.search.setText("rebuild")
    app.processEvents()
    assert palette.list.count() == 1
    assert palette.list.currentItem().data(Qt.UserRole) == "build.rebuild"
    assert "Unavailable:" in palette.detail.text()
    palette.execute()
    assert palette.isVisible()
    palette.search.setText("help")
    QTest.keyClick(palette.search, Qt.Key_Down)
    assert palette.list.currentRow() == 1
    QTest.keyClick(palette, Qt.Key_Escape)
    assert not palette.isVisible()
    palette.deleteLater()


def test_edit_enable_state_and_history_navigation(app, window, tmp_path):
    first, second = tmp_path / "a.c", tmp_path / "b.c"
    first.write_text("int a;\n")
    second.write_text("int b;\n")
    assert not window.a_undo.isEnabled()
    editor = window.editors.open_file(str(first))
    editor.insertPlainText("test")
    app.processEvents()
    assert window.a_undo.isEnabled()
    editor.selectAll()
    assert window.a_copy.isEnabled()
    window.editors.jump_to(str(second), 1)
    assert window.editors.go_back()
    assert window.editors.current_editor().path == str(first)
    assert window.editors.go_forward()
    assert window.editors.current_editor().path == str(second)


def test_editor_context_reuses_commands_and_emits_plot(app, window, tmp_path):
    from PySide6.QtGui import QContextMenuEvent
    path = tmp_path / "main.c"
    path.write_text("int counter;\n")
    editor = window.editors.open_file(str(path))
    editor.selectAll()
    editor.textCursor().clearSelection()
    cursor = editor.textCursor()
    cursor.setPosition(4)
    cursor.setPosition(11, QTextCursor.KeepAnchor)
    editor.setTextCursor(cursor)
    observed = []
    editor.plotRequested.connect(observed.append)

    def interact():
        menu = QApplication.activePopupWidget()
        assert isinstance(menu, QMenu)
        assert window.a_copy in menu.actions()
        next(action for action in menu.actions() if action.text() == "Add to Logic Analyzer").trigger()
        menu.close()

    window.editors.plotRequested.disconnect(window.plot_expression)
    QTimer.singleShot(0, interact)
    editor.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, editor.rect().center(),
                                             editor.mapToGlobal(editor.rect().center())))
    assert observed == ["counter"]


def test_offline_help_resources_search_links_and_history(app):
    from PySide6.QtCore import QUrl
    from pathlib import Path
    from forgem.docs_site import ROUTES, page_for
    from forgem.ui.help import TOPICS, allowed_url
    root = Path(__file__).resolve().parents[1] / "docs"
    assert TOPICS == ROUTES
    for route in TOPICS:
        source = root / page_for(route).replace(".html", ".md")
        assert source.is_file()
        assert "# " in source.read_text()
    assert allowed_url(QUrl.fromLocalFile(str(root / "index.md")), root)
    assert not allowed_url(QUrl("file:///etc/passwd"), root)
    assert not allowed_url(QUrl("https://example.com"), root)


def test_about_diagnostics_omit_paths_and_close_workers(app, window):
    from forgem.ui.about import AboutDialog
    dialog = AboutDialog(window)
    dialog.show()
    assert dialog.tabs.count() == 3
    assert "Python" in dialog.diagnostic_text()
    assert window.project is None
    assert os.path.expanduser("~") not in dialog.diagnostic_text()
    dialog.copy_diagnostics()
    assert QApplication.clipboard().text() == dialog.diagnostic_text()
    dialog.reject()
    # Closing gives up the probes without blocking; the health workers finish or kill them.
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and dialog.diagnostics.pending():
        QTest.qWait(10)
    assert dialog.diagnostics.pending() == 0
    dialog.deleteLater()


def test_profile_roundtrip_re_resolves_symbols_without_stale_addresses():
    image = elf()
    signal = resolve_signal("counter", image)
    signal.display_label, signal.display_format, signal.enabled = "Ticks", "hex", False
    data = make_profile([signal], 2.0, 150)
    assert "address" not in data["signals"][0]
    image.symbols["counter"].value += 64
    signals, window, rate = resolve_profile(json.loads(json.dumps(data)), image)
    assert signals[0].address == 0x20000040
    assert signals[0].display_label == "Ticks" and signals[0].display_format == "hex"
    assert not signals[0].enabled and window == 2.0 and rate == 150


@pytest.mark.parametrize("mutation", [
    {"forgem_visualization": 99}, {"window_s": float("nan")}, {"rate_hz": 9000},
    {"signals": [{"expression": "counter", "color": "url(x)"}]},
    {"signals": [{"expression": "counter", "bit": 34}]},
    {"signals": [{"expression": "no_such_symbol"}]},
])
def test_invalid_profiles_are_rejected(mutation):
    data = make_profile([resolve_signal("counter", elf())], 5.0, 200)
    data.update(mutation)
    with pytest.raises(ValueError):
        resolve_profile(data, elf())


def test_analyzer_profile_failure_is_atomic_and_signal_management_works(app):
    from forgem.ui.analyzer import LiveHub, LogicAnalyzer
    hub = LiveHub()
    analyzer = LogicAnalyzer(hub)
    first, second = Signal("0x20000000", 0x20000000), Signal("0x20000004", 0x20000004)
    analyzer.add_signal(first)
    analyzer.add_signal(second)
    original = analyzer.profile()
    with pytest.raises(ValueError):
        analyzer.load_profile({"forgem_visualization": 9})
    assert analyzer.profile() == original
    analyzer.move_signal(second, -1)
    assert analyzer.signals[0] is second
    analyzer.list.topLevelItem(0).setCheckState(0, Qt.Unchecked)
    assert not second.enabled
    analyzer.set_format(first, "hex")
    analyzer.load_profile(analyzer.profile())
    assert analyzer.signals[1].display_format == "hex"
    analyzer.remove_signal(analyzer.signals[0].label)
    assert len(analyzer.signals) == 1
    analyzer.deleteLater()


def test_svd_access_semantics_and_field_resolution():
    device = svd()
    peripheral = device.peripherals[0]
    assert safe_register_read(peripheral, peripheral.registers[0])
    for register in peripheral.registers[1:]:
        assert not safe_register_read(peripheral, register)
        with pytest.raises(LiveError, match="side effects"):
            resolve_signal(f"PORT.{register.name}", None, device)
    field = resolve_signal("PORT.DATA.MODE", None, device)
    assert field.bit == 4 and field.bit_width == 3 and not field.digital
    assert field.decode(struct.pack("<I", 0b1010000)) == 5
    assert peripheral.registers[3].write_semantics == "oneToClear"
    with pytest.raises(LiveError):
        resolve_signal("PORT.DATA.35", None, device)
    with pytest.raises(LiveError):
        resolve_signal("large", elf())


def test_unsafe_aligned_register_neighbor_is_not_polled():
    device = parse_svd("""<device><peripherals><peripheral><name>P</name><baseAddress>0x40000000</baseAddress>
    <registers><register><name>A</name><size>8</size><addressOffset>0</addressOffset></register>
    <register><name>B</name><size>8</size><addressOffset>1</addressOffset>
    <readAction>clear</readAction></register></registers></peripheral></peripherals></device>""")
    assert not safe_register_read(device.peripherals[0], device.peripherals[0].registers[0])


def test_peripheral_reads_skip_side_effects_and_do_not_sweep_gaps(app):
    from forgem.debug.mi_parser import MiRecord
    from forgem.ui.debug_views import PeripheralView
    view = PeripheralView()
    device = svd()
    view.device = device
    from PySide6.QtWidgets import QTreeWidgetItem
    parent = QTreeWidgetItem(["PORT"])
    parent.setData(0, Qt.UserRole, ("p", "PORT"))
    view.tree.addTopLevelItem(parent)
    reads = []
    controller = SimpleNamespace(read_memory=lambda address, length, callback: reads.append((address, length)))
    view.session = SimpleNamespace(state="stopped", ctl=controller, mi=checked_mi(controller))
    view._read_peripheral(parent)
    assert reads == [(0x40000000, 4)]
    view.deleteLater()


def test_integer_precision_and_csv_escaping(tmp_path):
    large = (1 << 63) + 31
    signal = Signal("counter", 0, 8, display_label='counter, "raw"')
    assert signal.decode(struct.pack("<Q", large)) == large
    sampler = Sampler(lambda: None)
    trace = sampler.add(signal)
    assert sampler.add(signal) is trace
    trace.times.append(0.5)
    trace.values.append(large)
    path = tmp_path / "capture.csv"
    assert sampler.export_csv(str(path)) == 1
    with path.open(newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[1][1] == 'counter, "raw"' and int(rows[1][2]) == large


def test_static_analysis_counts_data_load_and_runtime_and_nobits():
    from forgem.core.analysis import analyze_image
    from forgem.core.devices import MemoryRegion
    image = elf()
    image.segments = [Segment(0x20000000, 0x08000100, 8, 24, 6)]
    image.sections = [
        Section(".text", 1, 2, 0x08000000, 0, 0x100),
        Section(".data", 1, 3, 0x20000000, 0, 8),
        Section(".bss", 8, 3, 0x20000008, 0, 16),
    ]
    report = analyze_image(image, [MemoryRegion("Flash", 0x08000000, 0x1000, "rx"),
                                  MemoryRegion("RAM", 0x20000000, 0x100, "rwx")])
    assert [region["used"] for region in report["regions"]] == [264, 24]
    assert report["sections"][2]["stored"] is False
    assert report["measurement"] == "static ELF allocation"


def test_memory_grouping_endian_and_changed_bytes(app):
    from forgem.debug.mi_parser import MiRecord
    from forgem.ui.debug_views import MemoryView, hex_dump
    assert "1234" in hex_dump(0, b"\x34\x12", unit=2)
    assert "3412" in hex_dump(0, b"\x34\x12", unit=2, endian="big")
    view = MemoryView()
    view._current = (0x20000000, b"\x02" + b"\x00" * 15)
    view._previous = (0x20000000, b"\x01" + b"\x00" * 15)
    view._render()
    assert len(view.view.extraSelections()) == 1
    assert "20000000" in view.view.toPlainText()
    view.unit.setCurrentIndex(1)
    assert "0002" in view.view.toPlainText()
    view.deleteLater()


def test_firmware_analysis_worker_render_sort_and_export_data(app, tmp_path):
    from elfmaker import make_elf, Sec
    from forgem.core.templates import create_project
    from forgem.ui.firmware_analysis import FirmwareAnalysisDialog
    project = create_project(str(tmp_path / "project"), "analysis", "STM32F103C8")
    path = project.elf_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as stream:
        stream.write(make_elf([Sec(".text", 0x08000000, b"\x00" * 64),
                               Sec(".data", 0x20000000, b"\x00" * 12, lma=0x08000040)],
                              {"small": (0x20000000, 4), "larger": (0x20000004, 8)}))
    dialog = FirmwareAnalysisDialog(project)
    dialog.show()
    for _ in range(100):
        app.processEvents()
        if dialog.result_data is not None:
            break
        QTest.qWait(5)
    assert dialog.result_data is not None
    assert dialog.sections.topLevelItemCount() == 2
    assert dialog.symbols.topLevelItem(0).text(0) == "larger"
    dialog.symbols.sortItems(3, Qt.AscendingOrder)
    assert dialog.symbols.topLevelItem(0).text(0) == "small"
    dialog.filter_symbols("larger")
    assert dialog.symbols.topLevelItem(0).isHidden()
    assert dialog.export.isEnabled()
    dialog.reject()
    dialog.deleteLater()


def test_disabled_signals_do_not_poll_and_active_rate_excludes_idle_time():
    import threading
    import time
    reads = []
    acquired = threading.Event()
    class Memory:
        name = "test memory"
        def read(self, address, size):
            reads.append(address)
            acquired.set()
            return bytes(size)
        def close(self):
            pass
    sampler = Sampler(Memory, 500)
    sampler.add(Signal("on", 0x20000000))
    sampler.add(Signal("off", 0x20000004, enabled=False))
    try:
        sampler.start()
        assert acquired.wait(1)
        sampler.stop()
        assert reads and set(reads) == {0x20000000}
        rate = sampler.actual_rate
        time.sleep(0.03)
        assert sampler.actual_rate == rate
    finally:
        sampler.stop()


def test_stale_halted_memory_callback_cannot_replace_current_context(app):
    from forgem.debug.mi_parser import MiRecord
    from forgem.ui.debug_views import MemoryView
    callbacks = []
    controller = SimpleNamespace(read_memory=lambda address, length, callback: callbacks.append(callback))
    view = MemoryView()
    view.set_session(SimpleNamespace(state="stopped", ctl=controller, mi=checked_mi(controller)))
    view.refresh()
    view.set_session(None)
    callbacks[0](MiRecord("result", "done", {"memory": [
        {"begin": "0x20000000", "contents": "01020304"}]}))
    assert view._current is None
    view.deleteLater()


def test_resuming_invalidates_pending_snapshots_and_labels_cached_values(window):
    from forgem.debug.mi_parser import MiRecord
    callbacks = []
    controller = SimpleNamespace(read_memory=lambda address, length, callback: callbacks.append(callback))
    session = SimpleNamespace(state="stopped", ctl=controller, mi=checked_mi(controller))
    view = window.memory
    view.set_session(session)
    view._current = (0x20000000, b"\x01" * 16)
    view.refresh()
    session.state = "running"
    window._debug_state("running")
    assert window.statusBar().currentMessage().startswith("Running")
    assert "Cached" in view.provenance.text()
    assert "cached" in window.watch.watch_item.text(1).lower() or not window.watch.watches
    session.state = "stopped"
    view.execution_state_changed("stopped")
    callbacks[0](MiRecord("result", "done", {"memory": [
        {"begin": "0x20000000", "contents": "02020202"}]}))
    assert view._current[1] == b"\x01" * 16
    view.set_session(None)


def test_register_bit_view_is_metadata_only_until_value_is_acquired(app):
    from forgem.ui.register_bits import RegisterBits
    bits = RegisterBits()
    register = svd().peripherals[0].registers[0]
    bits.set_register(register)
    bits.resize(400, bits.minimumHeight())
    assert "Value unavailable" in bits.accessibleDescription()
    assert not bits.grab().isNull()
    bits.set_register(register, 0x50)
    assert "Value 0x50" in bits.accessibleDescription()
    assert "MODE" in bits.toolTip()
    bits.deleteLater()


def test_project_session_restores_visualization_and_close_clears_it(app, window, tmp_path):
    from forgem.core.templates import create_project
    project = create_project(str(tmp_path / "profile"), "profile", "STM32F103C8")
    window.open_project(project.path)
    wait_for_gui(app, lambda: not window.session_loader.pending)
    window.analyzer.add_signal(Signal("0x20000000", 0x20000000, display_label="Counter"))
    window.analyzer.rate.setValue(100)
    window._save_session()
    assert window.close_project()
    assert not window.analyzer.signals
    assert window.open_project(project.path)
    wait_for_gui(app, lambda: not window.session_loader.pending)
    assert len(window.analyzer.signals) == 1
    assert window.analyzer.signals[0].display_label == "Counter"
    assert window.analyzer.rate.value() == 100


def test_analyzer_stops_with_disabled_signals_and_fit_refreshes_paused_history(app, window):
    analyzer = window.analyzer
    hub = window.live_hub
    hub.channel = ("renode", 1234)
    hub.sampler = Sampler(lambda: None)
    signal = Signal("0x20000000", 0x20000000)
    analyzer.add_signal(signal)
    trace = hub.sampler.add(signal)
    trace.times.extend([1.0, 2.0])
    trace.values.extend([1, 2])
    analyzer._tick()
    analyzer.pause_btn.setChecked(True)
    trace.times.append(6.0)
    trace.values.append(6)
    analyzer.fit_data()
    assert analyzer.scope.lanes[0]["times"][-1] == 6
    assert 5 <= analyzer.scope.window_s < 6
    assert analyzer.window.currentText() and analyzer.window.currentData() == analyzer.scope.window_s

    class Memory:
        name = "fake"

        def read(self, _address, size):
            time.sleep(0.001)
            return bytes(size)

        def close(self):
            pass

    hub.session = type("Session", (), {"state": "running"})()
    hub.sampler.open_memory = Memory
    try:
        hub.acquire("analyzer")
        signal.enabled = False
        analyzer._update_state()
        # an acquisition with every signal disabled can still be stopped
        assert analyzer.run_btn.isEnabled() and analyzer.run_btn.text() == "Stop"
        assert analyzer.pause_btn.isEnabled()
        hub.release("analyzer")
        assert not analyzer.run_btn.isEnabled() and not analyzer.pause_btn.isEnabled()
    finally:
        hub.stop_all()
        hub.users.clear()
        hub.session = None
        hub.sampler = None
        hub.channel = None


def test_float_profile_cannot_silently_truncate_to_hex_and_scope_handles_nonfinite(app, window):
    from forgem.ui.analyzer import ScopeView
    signal = Signal("0x20000000", 0x20000000, kind="float")
    profile = make_profile([signal], 5, 100)
    profile["signals"][0]["format"] = "hex"
    with pytest.raises(ValueError, match="Invalid interpretation"):
        resolve_profile(profile)
    window.analyzer.set_format(signal, "hex")
    assert signal.display_format == "decimal"
    scope = ScopeView()
    scope.resize(640, 240)
    for values in ([float("nan"), float("inf"), -float("inf")], [1, float("nan"), 3],
                   [2**63, 2**63 + 1, 2**63 + 2], [2**64 - 1] * 3, [-1e308, 0, 1e308]):
        scope.set_lanes([dict(label="Non-finite float", color="@0", digital=False,
                              times=[1, 2, 3], values=values)], 3)
        assert not scope.grab().isNull()
    scope.deleteLater()


def test_help_menu_icons_are_distinct_and_match_the_documentation_pages(window, monkeypatch):
    """Every Help entry shows the icon of the page it opens, so the menu, the Help Center
    sidebar and search results agree, and no two entries share an icon (no wall of books)."""
    from forgem.docs_site import documentation_icon
    from forgem.ui.icons import LUCIDE
    menu = next(action.menu() for action in window.menuBar().actions()
                if action.text().replace("&", "") == "Help")
    opened = []
    monkeypatch.setattr(window, "show_help", lambda route: opened.append(route))
    entries = [action for action in menu.actions() if not action.isSeparator()]
    names = [action.data() for action in entries]
    assert len(set(names)) == len(names), names
    checked = 0
    for action in entries:
        assert not action.icon().isNull(), action.text()
        opened.clear()
        if action in (window.a_issue, window.a_about, window.a_shortcuts):
            continue
        action.trigger()
        assert len(opened) == 1, action.text()
        assert LUCIDE[action.data()][0] == documentation_icon(opened[0]), (action.text(), opened[0])
        checked += 1
    assert checked >= 8
