"""Capture production Qt windows with an isolated profile.

Example: xvfb-run -a -s '-screen 0 1600x1000x24' .venv/bin/python
scripts/capture_ui.py --out shots/review --theme dark
Set QT_SCALE_FACTOR=1.5 and use a 2600x1600 screen for fractional-DPI review.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp(prefix="forgem-visual-")

from PySide6.QtCore import QCoreApplication, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu


SCENES = ("start", "workspace", "toolbar", "toolbar-hover", "toolbar-pressed", "tab-close",
          "analyzer", "analyzer-popup", "target-popup", "view-menu", "about", "unsaved",
          "unsaved-long", "unsaved-hover", "unsaved-pressed", "warning", "error", "info",
          "settings", "theme-popup", "new-project", "project-options", "device-popup", "context-menu",
          "debug-live", "debug-halted", "edit-menu", "commands", "shortcuts", "help",
          "firmware-analysis", "firmware-symbols", "capabilities", "memory-live", "analyzer-menu", "about-system",
          "peripheral-bits", "tree", "new-file", "find-replace", "search-panel", "replace-preview",
          "tab-menu", "appearance", "rtos-snapshot", "debug-vars", "context-vars", "analyzer-states", "engineering-empty",
          "breakpoints", "breakpoint-properties", "gutter-menu", "gutter-sequence", "rtos-graphs", "debug-menu",
          "debug-breakpoints", "help-menu", "simulators", "menu-hover", "menubar-hover", "tools", "tools-busy",
          "tools-menu", "prefs-editor", "prefs-keymap", "prefs-search", "prefs-restart", "prefs-font",
          "prefs-toolchains", "tab-lifecycle")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--theme", choices=("dark", "light"), default="dark")
    parser.add_argument("--size", default="1440x900", help="Logical workspace size, WIDTHxHEIGHT")
    parser.add_argument("--renode", default="", help="Renode executable for optional debug-live/debug-halted scenes")
    parser.add_argument("--qemu", default="", help="QEMU for Arm executable for the debug-vars scene")
    parser.add_argument("--project", type=Path,
                        help="copy an existing project into a private capture directory, for example for RTOS")
    parser.add_argument("--tight", action="store_true",
                        help="capture dialogs as their own pixels, without the 28 px of surrounding screen")
    parser.add_argument("scenes", nargs="*", choices=SCENES)
    args = parser.parse_args()
    try:
        width, height = (int(value) for value in args.size.lower().split("x"))
        if width < 960 or height < 600:
            raise ValueError
    except ValueError:
        parser.error("--size needs WIDTHxHEIGHT, at least 960x600")
    output = Path(args.out).resolve()
    output.mkdir(parents=True, exist_ok=True)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("ForgeM")
    from forgem.core.settings import Settings
    from forgem.ui import app as gui, message, themes, transient
    from forgem.ui.icons import icon
    from forgem.ui.main_window import MainWindow
    from forgem.ui.widgets import install_dialog_polisher
    settings = Settings()
    settings.theme = args.theme
    settings.renode_path = args.renode
    if args.qemu:
        settings.qemu_path = args.qemu
    settings.save = lambda: None
    themes.apply_theme(app, args.theme)
    transient.manager()
    install_dialog_polisher(app)
    app.setWindowIcon(icon("app"))
    window = MainWindow(settings)
    window.resize(width, height)
    window.move(0, 0)
    window.show()
    failures = []

    def settle(duration=80):
        QTest.qWait(duration)

    def grab(name, rect):
        settle()
        image = app.primaryScreen().grabWindow(0)
        scale = image.devicePixelRatio()
        region = QRect(round(rect.x() * scale), round(rect.y() * scale),
                       round(rect.width() * scale), round(rect.height() * scale))
        destination = output / f"{name}-{args.theme}.png"
        assert image.copy(region).save(str(destination))
        print(destination, flush=True)

    def grab_widget(name, widget):
        if "hover" not in name and "pressed" not in name:
            QCursor.setPos(0, 0)
        settle()
        destination = output / f"{name}-{args.theme}.png"
        assert widget.grab().save(str(destination))
        print(destination, flush=True)

    def demo():
        if not window.project:
            if args.project:
                source = args.project.resolve()
                folder = Path(tempfile.mkdtemp(prefix="forgem-capture-project-")) / source.parent.name
                shutil.copytree(source.parent, folder, ignore=shutil.ignore_patterns("build", ".git"))
                window.open_project(str(folder / source.name))
                window.editors.open_file(window.project.abspath("src/main.c"))
                window.start_build(False)
            else:
                gui._prepare_demo(window)
            settle(800)
            wait_for(lambda: window.build_worker is None)

    def wait_for(condition, seconds=45):
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            settle(30)
        if not condition():
            raise RuntimeError("The requested simulator state was not reached before the capture deadline.")

    def capture_debug_vars(scene):
        """Real variables: build with GCC, halt in the simulator, capture the Variables dock."""
        if not window.project:
            raise ValueError("The variables capture needs --project pointing at a built .forgem project.")
        source = window.project.abspath("src/main.c")
        editor = window.editors.open_file(source)
        text = editor.toPlainText()
        lines = text.splitlines()
        queue_context = scene == "context-vars"
        if queue_context:
            line = next(n for n, row in enumerate(lines, 1) if "s_queue = xQueueCreate" in row)
        else:
            line = next((n for n, row in enumerate(lines, 1) if "return (int)box.counter" in row),
                        next(n for n, row in enumerate(lines, 1) if "g_ticks +=" in row))
        window.editors.clear_breakpoints()      # a copied project may restore old line numbers
        editor.set_breakpoints({line})
        window._save_session()                     # make the breakpoint reach the debug session
        stops = []
        original_stopped = window._debug_stopped

        def record_stop(results):
            stops.append(results)
            original_stopped(results)

        window._debug_stopped = record_stop
        wait_for(lambda: window.build_worker is None, 120)
        window.start_simulator()
        if window.session is None:
            from forgem.core.simulator import SimulatorError, plan_simulation
            try:
                plan_simulation(window.project, window.project.target(), window.tc)
            except SimulatorError as error:
                raise RuntimeError(f"No simulator plan: {error}") from error
        wait_for(lambda: window.session is not None, 90)
        window.session.message.connect(lambda text, kind="": print("DEBUG:", text, flush=True))
        # The simulator connects halted at the reset vector; run until the breakpoint.
        wait_for(lambda: window.session and window.session.state == "stopped"
                 and any((stop.get("frame") or {}).get("func") == "main" for stop in stops), 30)
        stops[:] = [stop for stop in stops if stop.get("reason") == "breakpoint-hit"
                    and int((stop.get("frame") or {}).get("line", 0)) == line]
        for _attempt in range(3):
            if stops:
                break
            window.session.run()
            try:
                wait_for(lambda: any(s.get("reason") == "breakpoint-hit"
                                     and int((s.get("frame") or {}).get("line", 0)) == line
                                     for s in stops), 25)
                break
            except RuntimeError:
                continue
        print("Debug stops:", [(s.get("reason"), (s.get("frame") or {}).get("func"), (s.get("frame") or {}).get("line"))
                               for s in stops], flush=True)
        if not any(stop.get("reason") == "breakpoint-hit" for stop in stops):
            raise RuntimeError("The breakpoint was never hit; refusing a capture without real variables.")
        # Pick the frame that has arguments and a structure, so the capture shows
        # every group with real values.
        wait_for(lambda: window.stack.tree.topLevelItemCount() >= 1, 30)
        for index in range(0 if queue_context else window.stack.tree.topLevelItemCount()):
            item = window.stack.tree.topLevelItem(index)
            window.stack.tree.setCurrentItem(item)
            settle(400)
            names = [window.watch.locals_item.child(i).text(0)
                     for i in range(window.watch.locals_item.childCount())]
            if "box" in names:
                break
        window.watch.set_watches(["g_consumed"] if queue_context else ["g_ticks", "counter_bias"])
        window.docks["watch"].show()
        window.docks["watch"].raise_()
        window.watch.globals_item.setExpanded(True)
        window.watch.filter_edit.setText("s_queue" if queue_context else "g_")
        for index in range(window.watch.globals_item.childCount()):
            item = window.watch.globals_item.child(index)
            if item.text(0) == ("s_queue" if queue_context else "g_ticks"):
                window.watch.tree.setCurrentItem(item)
                settle(300)
                break
        wait_for(lambda: window.watch.autos_item.childCount() >= 1 if queue_context
                 else window.watch.locals_item.childCount() >= 1, 30)
        for i in range(window.watch.locals_item.childCount()):
            row = window.watch.locals_item.child(i)
            if row.text(0) == "box":
                row.setExpanded(True)
        for _ in range(40):
            settle(60)
        print("Variables: args=" + ",".join(window.watch.args_item.child(i).text(0)
                                          for i in range(window.watch.args_item.childCount()))
              + " locals=" + ",".join(window.watch.locals_item.child(i).text(0)
                                     for i in range(window.watch.locals_item.childCount()))
              + " globals=" + ",".join(window.watch.globals_item.child(i).text(0)
                                      for i in range(window.watch.globals_item.childCount())), flush=True)
        if window.watch.locals_item.childCount() == 0 and not queue_context:
            raise RuntimeError("No locals were read from the real debugger; refusing a fake capture.")
        if queue_context:
            rows = [window.watch.autos_item.child(index) for index in range(window.watch.autos_item.childCount())]
            queue = next(row for row in rows if row.text(0) == "s_queue")
            if queue.text(3) != "static" or queue.text(1) in ("—", "unavailable", "not in scope"):
                raise RuntimeError("s_queue was not resolved as a real file-scope static.")
            (output / f"context-vars-{args.theme}.json").write_text(json.dumps({
                "frame": window.watch.frame_info, "autos": [
                    {"name": row.text(0), "value": row.text(1), "type": row.text(2), "scope": row.text(3)}
                    for row in rows], "locals": window.watch.locals_item.childCount(),
                "source": "real Arm GCC + GDB/MI + Renode; no physical hardware"}, indent=2))
        dock = window.docks["watch"]
        dock.setFloating(True)
        dock.resize(560, 820)
        dock.move(140, 60)
        window.watch.tree.scrollToTop()
        settle(200)
        grab_widget(scene, dock)
        grab(scene + "-workspace", window.frameGeometry())
        if window.stack.tree.topLevelItemCount() > 1:
            window.stack.tree.setCurrentItem(window.stack.tree.topLevelItem(1))
            wait_for(lambda: not window.watch._frame_pending
                     and str(window.watch.frame_info.get("level")) == "1")
            settle(400)
            window.watch.tree.scrollToTop()
            grab_widget(scene + "-caller", dock)
        dock.setFloating(False)
        window.session.stop()

    def start_live():
        if not args.renode:
            raise ValueError("Pass --renode with an installed Renode executable for debugger captures.")
        if window.session:
            if window.session.state == "stopped":
                window.session.run()
            wait_for(lambda: window.session and window.session.state == "running", 10)
            window.analyzer.pause_btn.setChecked(False)
            settle(600)
            return
        window.editors.clear_breakpoints()
        stops = []
        original_stopped = window._debug_stopped

        def record_stop(results):
            stops.append(results)
            original_stopped(results)

        window._debug_stopped = record_stop
        wait_for(lambda: window.build_worker is None, 120)
        window.start_simulator()
        if window.session is None:
            from forgem.core.simulator import SimulatorError, plan_simulation
            try:
                plan_simulation(window.project, window.project.target(), window.tc)
            except SimulatorError as error:
                raise RuntimeError(f"No simulator plan: {error}") from error
        wait_for(lambda: window.session and window.session.state == "stopped"
                 and any((stop.get("frame") or {}).get("func") == "main" for stop in stops))
        settle(300)
        window.show_analyzer()
        for signal in ("g_ticks", "g_seconds"):
            window.analyzer.entry.setText(signal)
            window.analyzer.add_from_entry()
        window.session.run()
        wait_for(lambda: window.session and window.session.state == "running", 10)
        window.analyzer.toggle_run()
        settle(2200)
        sampler = window.live_hub.sampler
        if not sampler or sampler.error or len(sampler.snapshot("g_ticks")[0]) < 10:
            raise RuntimeError("No real signal samples were acquired; refusing to produce a live capture.")
        print(f"Live Renode samples: {len(sampler.snapshot('g_ticks')[0])}", flush=True)

    def dropdown(name, combo):
        combo.showPopup()
        settle()
        region = QRect(combo.mapToGlobal(QPoint()), combo.size()).united(combo.view().window().frameGeometry())
        grab(name, region.adjusted(-36, -20, 36, 24))
        QTest.keyClick(combo.view(), Qt.Key_Escape)

    def modal(name, trigger, prepare=None):
        def capture():
            dialog = QApplication.activeModalWidget()
            if dialog is None:
                QTimer.singleShot(40, capture)
                return
            settle()
            if prepare:
                prepare(dialog)
            if args.tight:
                grab_widget(name, dialog)
            else:
                grab(name, dialog.frameGeometry().adjusted(-28, -28, 28, 28))
            if isinstance(dialog, message.ForgeMessage) and name == "unsaved-pressed":
                QTest.mouseRelease(dialog.buttons["discard"], Qt.LeftButton, pos=QPoint(-10, -10))
            dialog.reject()
        QTimer.singleShot(100, capture)
        trigger()

    def scenes():
        try:
            for scene in args.scenes or [name for name in SCENES if not name.startswith("debug-")
                                         and name not in ("memory-live", "rtos-snapshot", "analyzer-states", "context-vars",
                                                          "rtos-graphs", "tab-lifecycle")]:
                if scene == "start":
                    grab(scene, window.frameGeometry())
                    continue
                demo()
                if scene in ("debug-vars", "context-vars"):
                    capture_debug_vars(scene)
                    continue
                if scene == "debug-breakpoints":
                    from forgem.debug.breakpoints import BreakpointSpec
                    manager = window.breakpoint_manager
                    manager.clear()
                    source = window.project.abspath("src/main.c")
                    spec = BreakpointSpec(file=source, line=42, condition="g_seconds >= 0")
                    manager.add(spec)
                    manager.add(BreakpointSpec(kind="function", expression="delay_ms", enabled=False))
                    window.start_simulator()
                    wait_for(lambda: window.session and window.session.state == "stopped")
                    wait_for(lambda: manager.can_run_to)
                    window.session.run()
                    wait_for(lambda: window.session and window.session.state == "stopped"
                             and manager.installed[spec.id].hits > 0)
                    window.docks["breakpoints"].raise_()
                    grab("breakpoints-halted", window.frameGeometry())
                    dock = window.docks["breakpoints"]
                    dock.setFloating(True)
                    dock.resize(780, 420)
                    grab_widget("breakpoints-installed", dock)
                    (output / f"breakpoint-session-{args.theme}.json").write_text(json.dumps({
                        "states": manager.summary(),
                        "installations": [
                            {"location": manager.specs[key].label, "number": value.number,
                             "address": value.address, "hits": value.hits, "status": value.status}
                            for key, value in manager.installed.items()]}, indent=2))
                    window.session.stop()
                    wait_for(lambda: window.session is None)
                    dock.setFloating(False)
                    continue
                if scene == "workspace":
                    grab(scene, window.frameGeometry())
                elif scene.startswith("toolbar"):
                    button = window.toolbar.widgetForAction(window.a_build)
                    if scene != "toolbar":
                        QTest.mouseMove(button, button.rect().center())
                    if scene == "toolbar-pressed":
                        QTest.mousePress(button, Qt.LeftButton)
                    grab(scene, QRect(window.toolbar.mapToGlobal(QPoint()), window.toolbar.size()))
                    if scene == "toolbar-pressed":
                        QTest.mouseRelease(button, Qt.LeftButton, pos=QPoint(-10, -10))
                    QTest.mouseMove(window.menuBar(), QPoint(2, 2))
                elif scene == "tab-close":
                    bar = window.editors.tabs.tabBar()
                    close = bar.tabButton(1, bar.ButtonPosition.RightSide)
                    QTest.mouseMove(close, close.rect().center())
                    grab(scene, QRect(bar.mapToGlobal(QPoint()), bar.size()).adjusted(0, 0, 0, 12))
                    QTest.mouseMove(window.menuBar(), QPoint(2, 2))
                elif scene == "tab-lifecycle":
                    from forgem.ui.tabs import TabCloseButton
                    bar = window.editors.tabs.tabBar()
                    records = []

                    def record_tabs(stage):
                        settle()
                        controls = bar.findChildren(TabCloseButton)
                        visible = [control for control in controls if control.isVisibleTo(bar)]
                        owners = sorted(bar.close_button_index(control) for control in visible)
                        assert all(owner >= 0 for owner in owners), owners
                        assert len(visible) <= bar.count(), owners
                        for index in owners:
                            assert bar.tabRect(index).contains(bar.close_button(index).geometry().center())
                        records.append({"stage": stage, "tabs": bar.count(), "visible_close_owners": owners})
                        grab(f"tab-lifecycle-{stage}", window.frameGeometry())

                    record_tabs("opened")
                    controls = {bar.tabText(index): bar.close_button(index) for index in range(bar.count())}
                    window.editors.tabs.widget(0).insertPlainText("\n")
                    bar.moveTab(0, bar.count() - 1)
                    for index in range(bar.count()):
                        assert bar.close_button(index) is controls[bar.tabText(index)]
                    assert bar.close_button(bar.count() - 1).modified
                    record_tabs("moved-modified")
                    for editor in window.editors.editors():
                        editor.document().setModified(False)
                    while bar.count():
                        count = bar.count()
                        control = bar.close_button(count - 1)
                        QTest.mouseClick(control, Qt.LeftButton, pos=control.rect().center())
                        settle()
                        assert bar.count() == count - 1
                        record_tabs(f"remaining-{bar.count()}")
                    assert not any(control.isVisibleTo(bar) for control in bar.findChildren(TabCloseButton))
                    (output / f"tab-lifecycle-{args.theme}.json").write_text(json.dumps(records, indent=2))
                elif scene == "analyzer":
                    window.show_analyzer()
                    grab(scene, window.frameGeometry())
                elif scene == "analyzer-popup":
                    window.show_analyzer()
                    dropdown(scene, window.analyzer.window)
                elif scene == "target-popup":
                    dropdown(scene, window.project_tree.target_combo)
                elif scene in ("view-menu", "edit-menu", "debug-menu", "help-menu"):
                    action = next(action for action in window.menuBar().actions()
                                  if action.text().replace("&", "").lower() == scene.removesuffix("-menu"))
                    menu = action.menu()
                    menu.popup(window.menuBar().mapToGlobal(window.menuBar().actionGeometry(action).bottomLeft()))
                    grab(scene, menu.frameGeometry().adjusted(-20, -20, 20, 20))
                    menu.hide()
                elif scene in ("menu-hover", "menubar-hover"):
                    bar = window.menuBar()
                    action = next(action for action in bar.actions()
                                  if action.text().replace("&", "").lower() == "build")
                    if scene == "menubar-hover":
                        QTest.mouseMove(bar, bar.actionGeometry(action).center())
                        settle(200)
                        grab(scene, QRect(bar.mapToGlobal(QPoint(0, 0)), bar.size()).adjusted(0, 0, -bar.width() // 2, 4))
                    else:
                        menu = action.menu()
                        menu.popup(bar.mapToGlobal(bar.actionGeometry(action).bottomLeft()))
                        settle(150)
                        items = [item for item in menu.actions() if not item.isSeparator() and item.isEnabled()]
                        target = items[1] if len(items) > 1 else menu.actions()[0]
                        QTest.mouseMove(menu, menu.actionGeometry(target).center())
                        menu.setActiveAction(target)
                        settle(200)
                        grab(scene, menu.frameGeometry().adjusted(-20, -20, 20, 20))
                        menu.hide()
                elif scene == "simulators":
                    modal(scene, window.install_simulators)
                elif scene == "tools":
                    modal(scene, window.open_tool_manager)
                elif scene == "tools-busy":
                    def prepare_busy(dialog):
                        # A real row in the middle of an installation (no download is started):
                        # the stage word, the progress bar in the detail slot, Cancel as the action.
                        # Detection first: a row in Detecting refuses to start an installation.
                        dialog.wait_for_detection()
                        row = dialog.rows["pyocd"]
                        if not row.move("reinstall" if row.status.present else "start"):
                            print(f"tools-busy: pyOCD cannot start from {row.status.state.value}", file=sys.stderr)
                        row.show_progress(13 * 1048576, 30 * 1048576)
                        dialog._update_header()
                        dialog.scroll.ensureWidgetVisible(row, 0, 8)
                        settle(150)
                    modal(scene, window.open_tool_manager, prepare_busy)
                elif scene == "tools-menu":
                    def prepare_tools_menu(dialog):
                        row = dialog.rows["renode"]
                        QTimer.singleShot(250, lambda: (grab(scene, QApplication.activePopupWidget().frameGeometry()
                                                             .united(row.frameGeometry().translated(
                                                                 row.mapToGlobal(QPoint(0, 0)) - row.pos()))
                                                             .adjusted(-20, -20, 20, 20)),
                                                        QApplication.activePopupWidget().hide()))
                        dialog._row_menu("renode", row.more)
                    modal("tools-menu-dialog", window.open_tool_manager, prepare_tools_menu)
                elif scene == "about":
                    modal(scene, window.about)
                elif scene == "about-system":
                    def prepare_about(dialog):
                        dialog.tabs.setCurrentIndex(1)
                        settle(2800)
                    modal(scene, window.about, prepare_about)
                elif scene == "commands":
                    modal(scene, window.show_commands)
                elif scene == "shortcuts":
                    modal(scene, window.show_shortcuts)
                elif scene == "capabilities":
                    modal(scene, window.show_capabilities)
                elif scene in ("firmware-analysis", "firmware-symbols"):
                    def prepare_analysis(dialog):
                        wait_for(lambda: dialog.result_data is not None)
                        if scene == "firmware-symbols":
                            dialog.tabs.setCurrentIndex(1)
                    modal(scene, window.show_analysis, prepare_analysis)
                elif scene == "help":
                    window.show_help("logic-analyzer")
                    wait_for(lambda: window.help_window._reading_ready
                             and not window.help_window.reading_surface.isVisible())
                    grab(scene, window.help_window.frameGeometry())
                    window.help_window.hide()
                elif scene == "analyzer-menu":
                    window.show_analyzer()
                    window.analyzer.tools.menu().popup(window.analyzer.tools.mapToGlobal(
                        window.analyzer.tools.rect().bottomLeft()))
                    settle()
                    grab(scene, window.analyzer.tools.menu().frameGeometry().adjusted(-20, -20, 20, 20))
                    window.analyzer.tools.menu().hide()
                elif scene == "peripheral-bits":
                    window.peripherals.load_svd(str(ROOT / "forgem" / "data" / "demo_device.svd"))
                    window.peripherals.title.setText("Fictional SVD demo · metadata only")
                    dock = window.docks["peripherals"]
                    dock.setFloating(True)
                    dock.resize(940, 640)
                    dock.move(160, 120)
                    tree = window.peripherals.tree
                    peripheral = tree.topLevelItem(0)
                    peripheral.setExpanded(True)
                    register = peripheral.child(0)
                    register.setExpanded(True)
                    tree.setCurrentItem(register)
                    if args.tight:
                        grab_widget(scene, dock)
                    else:
                        grab(scene, dock.frameGeometry().adjusted(-10, -10, 10, 10))
                    dock.setFloating(False)
                elif scene.startswith("unsaved"):
                    editor = window.editors.tabs.widget(0)
                    old_path = editor.path
                    if scene == "unsaved-long":
                        editor.path = str(Path(old_path).with_name(
                            "stm32f4xx_hal_peripheral_clock_configuration_overrides.c"))
                    editor.insertPlainText("// capture-only change\n")

                    def prepare(dialog):
                        if scene in ("unsaved-hover", "unsaved-pressed"):
                            button = dialog.buttons["discard"]
                            QTest.mouseMove(button, button.rect().center())
                            if scene == "unsaved-pressed":
                                QTest.mousePress(button, Qt.LeftButton)

                    modal(scene, lambda: window.editors.close_tab(0), prepare)
                    editor.path = old_path
                    editor.document().setModified(False)
                elif scene in ("warning", "error"):
                    title = "Probe not connected" if scene == "warning" else "Could not save the file"
                    text = ("Connect the probe and check the target power before programming."
                            if scene == "warning" else "Your changes are still in the editor; nothing was lost.")
                    detail = "" if scene == "warning" else "The destination is read-only. Choose a writable location."
                    modal(scene, lambda: message.ForgeMessage(window, scene, title, text, detail).exec())
                elif scene == "info":
                    modal(scene, window.show_toolchain)
                elif scene in ("settings", "theme-popup"):
                    if scene == "settings":
                        modal(scene, window.show_settings)
                    else:
                        from forgem.ui.preferences import PreferencesDialog
                        dialog = PreferencesDialog(settings, window)
                        dialog.show()
                        dialog.show_category("appearance")
                        settle()
                        dropdown(scene, dialog.theme)
                        dialog.close()
                        dialog.deleteLater()
                elif scene in ("new-project", "project-options", "device-popup"):
                    from forgem.ui.dialogs import NewProjectDialog, ProjectOptionsDialog
                    if scene == "new-project":
                        modal(scene, lambda: NewProjectDialog(settings, window).exec())
                    else:
                        dialog = ProjectOptionsDialog(window.project, window)
                        if scene == "project-options":
                            modal(scene, dialog.exec)
                        else:
                            dialog.show()
                            settle()
                            dropdown(scene, dialog.device)
                            dialog.close()
                        dialog.deleteLater()
                elif scene == "tree":
                    window.project_tree.tree.expandAll()
                    dock = window.docks["project"]
                    grab(scene, QRect(dock.mapToGlobal(QPoint()), dock.size()))
                elif scene == "new-file":
                    def trigger():
                        window.project_tree.new_file("Source")
                    modal(scene, trigger, lambda dialog: dialog.name.setText("uart.c"))
                elif scene == "find-replace":
                    window.editors.tabs.setCurrentIndex(0)
                    bar = window.editors.find_bar
                    bar.open(replace=True)
                    bar.find_edit.setText("g_ticks")
                    bar.replace_edit.setText("g_millis")
                    bar.find_next()
                    settle(300)
                    grab(scene, window.frameGeometry())
                    bar.close_bar()
                elif scene in ("search-panel", "replace-preview"):
                    window.show_find_in_files(scene == "replace-preview")
                    panel = window.search_panel
                    panel.query.setText("g_ticks")
                    panel.replace_edit.setText("g_millis")
                    panel.search()
                    wait_for(lambda: panel.worker is None and panel.last_result is not None)
                    settle(200)
                    if scene == "search-panel":
                        grab(scene, window.frameGeometry())
                    else:
                        modal(scene, panel.preview_replacements)      # cancelled: nothing is written
                    window.docks["project"].raise_()
                elif scene == "tab-menu":
                    def capture_tab_menu():
                        menu = QApplication.activePopupWidget()
                        if isinstance(menu, QMenu):
                            grab(scene, menu.frameGeometry().adjusted(-20, -20, 20, 20))
                            menu.hide()

                    QTimer.singleShot(100, capture_tab_menu)
                    bar = window.editors.tabs.tabBar()
                    window.editors._tab_context_menu(bar.tabRect(0).center())
                elif scene == "appearance":
                    modal(scene, lambda: window.show_settings("appearance"))
                elif scene.startswith("prefs-"):
                    def prepare_prefs(dialog):
                        if scene == "prefs-editor":
                            dialog.show_category("editor")
                        elif scene == "prefs-keymap":
                            dialog.show_category("keymap")
                            dialog.keymap.search.setText("breakpoint")
                            settle(150)
                        elif scene == "prefs-search":
                            dialog.search.setText("crlf")
                            settle(150)
                        elif scene == "prefs-restart":
                            dialog.show_category("appearance")
                            combo = dialog.ui_scale
                            combo.setCurrentIndex(combo.findData(125))
                            settle(150)
                        elif scene == "prefs-font":
                            dialog.show_category("appearance")
                        elif scene == "prefs-toolchains":
                            dialog.show_category("toolchains")
                            settle(1500)
                    modal(scene, window.show_settings, prepare_prefs)
                elif scene == "context-menu":
                    tree = window.project_tree.tree
                    point = tree.visualItemRect(tree.topLevelItem(0)).center()

                    def capture_menu():
                        menu = QApplication.activePopupWidget()
                        if isinstance(menu, QMenu):
                            grab(scene, menu.frameGeometry().adjusted(-20, -20, 20, 20))
                            menu.hide()

                    QTimer.singleShot(100, capture_menu)
                    window.project_tree._context_menu(point)
                elif scene == "rtos-snapshot":
                    if not args.project or not args.renode:
                        raise ValueError("RTOS capture needs --project with a FreeRTOS project and --renode.")
                    window.editors.clear_breakpoints()
                    stops = []
                    original_stopped = window._debug_stopped

                    def record_rtos_stop(results):
                        stops.append(results)
                        original_stopped(results)

                    window._debug_stopped = record_rtos_stop
                    window.start_simulator()
                    wait_for(lambda: window.session and window.session.state == "stopped"
                             and any((stop.get("frame") or {}).get("func") == "main" for stop in stops))
                    wait_for(lambda: not window.rtos._reading)
                    window.session.run()
                    wait_for(lambda: window.session and window.session.state == "running", 10)
                    settle(1800)
                    window.session.halt()
                    wait_for(lambda: window.session and window.session.state == "stopped", 15)
                    window.docks["rtos"].show()
                    window.docks["rtos"].raise_()
                    window.rtos.refresh()
                    wait_for(lambda: window.rtos.snapshot and window.rtos.snapshot.tasks)
                    snapshot = window.rtos.snapshot
                    print(f"Real FreeRTOS snapshot: tick={snapshot.tick}, "
                          f"tasks={[task.name for task in snapshot.tasks]}", flush=True)
                    if args.tight:
                        window.docks["rtos"].setFloating(True)
                        window.docks["rtos"].resize(860, 460)
                        grab_widget(scene, window.docks["rtos"])
                    else:
                        grab(scene, window.frameGeometry())
                elif scene in ("breakpoints", "breakpoint-properties", "gutter-menu", "gutter-sequence"):
                    from forgem.debug.breakpoints import BreakpointSpec
                    from forgem.ui.breakpoint_panel import BreakpointProperties, gutter_menu
                    manager = window.breakpoint_manager
                    manager.clear()
                    editor = window.editors.open_file(window.project.abspath("src/main.c"))
                    manager.add(BreakpointSpec(file=editor.path, line=21, enabled=False))
                    conditional = BreakpointSpec(file=editor.path, line=42, condition="g_seconds == 5")
                    manager.add(conditional)
                    manager.add(BreakpointSpec(kind="function", expression="delay_ms", temporary=True))
                    editor.go_to_line(35)
                    window.docks["breakpoints"].show()
                    window.docks["breakpoints"].raise_()
                    if scene == "breakpoint-properties":
                        modal(scene, lambda: BreakpointProperties(manager, conditional, window).exec())
                    elif scene == "gutter-menu":
                        menu = gutter_menu(editor, 42)
                        menu.popup(editor.gutter.mapToGlobal(QPoint(12, editor.fontMetrics().height() * 8)))
                        grab(scene, menu.frameGeometry().adjusted(-12, -12, 12, 12))
                        menu.hide()
                    elif scene == "gutter-sequence":
                        short = Path(window.project.directory) / "alignment.h"
                        large = Path(window.project.directory) / "large_file.cpp"
                        short.write_text("extern volatile unsigned g_ticks;\n")
                        large.write_text("\n".join(f"// source line {index}" for index in range(1205)))
                        window.editors.open_file(str(short))
                        window.editors.open_file(str(large))
                        settle()
                        records = []

                        def record(label):
                            records.append({"event": label, "editors": [
                                {"file": os.path.basename(item.path), "gutter": item.gutter_width(),
                                 "viewport_x": item.viewport().x(), "margin": item.viewportMargins().left()}
                                for item in window.editors.editors()]})

                        from PySide6.QtCore import QEvent, QObject

                        class GutterRecorder(QObject):
                            def eventFilter(self, watched, event):
                                if event.type() in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Paint):
                                    record(event.type().name)
                                return False

                        recorder = GutterRecorder(window)
                        for item in window.editors.editors():
                            item.viewport().installEventFilter(recorder)
                        for sequence, path in enumerate((editor.path, str(short), str(large), editor.path,
                                                         str(large), str(short), editor.path)):
                            window.editors.open_file(path)
                            record("activated-before-event-loop")
                            grab(f"gutter-{sequence}", window.editors)
                        expected = records[0]["editors"]
                        assert all(row["editors"] == expected for row in records), "Gutter shifted during activation"
                        (output / f"gutter-sequence-{args.theme}.json").write_text(json.dumps(records, indent=2))
                        window.editors.zoom_in()
                        grab("gutter-zoom", window.editors)
                    else:
                        grab(scene, window.frameGeometry())
                elif scene == "rtos-graphs":
                    if not args.project or not args.renode:
                        raise ValueError("Live RTOS graph capture needs a FreeRTOS project and Renode.")
                    window.editors.clear_breakpoints()
                    window.start_simulator()
                    wait_for(lambda: window.session and window.session.state == "stopped")
                    graphs = window.rtos_graphs
                    window.show_rtos_graphs()
                    dock = window.docks["rtos"]
                    dock.setFloating(True)
                    dock.resize(420, 800)
                    records = []

                    def record_graph(label):
                        records.append({"event": label, "target": window.live_hub.session_state,
                                        "label": graphs.run_btn.text(), "enabled": graphs.run_btn.isEnabled(),
                                        "status": graphs.status.text(), "clear_enabled": graphs.clear_btn.isEnabled(),
                                        "observations": sum(graphs.rt.data()[1].values()) if graphs.rt else 0,
                                        "window": graphs.window.currentText()})
                        grab_widget(label, dock)

                    record_graph("rtos-ready")
                    window.session.run()
                    wait_for(lambda: window.session and window.session.state == "running")
                    settle(1600)
                    graphs.run_btn.click()
                    wait_for(lambda: graphs.rt and bool(graphs.rt.data()[1]))
                    settle(1200)
                    record_graph("rtos-sampling")
                    dock.resize(340, 800)
                    record_graph("rtos-narrow")
                    window.session.halt()
                    wait_for(lambda: window.session and window.session.state == "stopped")
                    record_graph("rtos-sampling-halted")
                    graphs.run_btn.click()
                    record_graph("rtos-stopped")
                    window.session.stop()
                    wait_for(lambda: window.session is None)
                    record_graph("rtos-disconnected-recording")
                    graphs.clear_btn.click()
                    assert graphs.rt.data()[1] == {}
                    record_graph("rtos-cleared")
                    (output / f"rtos-graph-states-{args.theme}.json").write_text(json.dumps(records, indent=2))
                    dock.setFloating(False)
                elif scene == "engineering-empty":
                    if window.session:
                        window.session.stop()
                        wait_for(lambda: window.session is None)
                    for key in ("watch", "stack", "registers", "peripherals", "memory", "rtos"):
                        dock = window.docks[key]
                        dock.setFloating(True)
                        dock.resize(400, 480)
                        dock.show()
                        settle()
                        grab_widget("empty-" + key, dock)
                        dock.setFloating(False)
                elif scene == "analyzer-states":
                    start_live()
                    analyzer = window.analyzer
                    records = []

                    def record_state(label):
                        sampler = window.live_hub.data
                        records.append({
                            "state": label,
                            "target": window.session.state if window.session else "disconnected",
                            "start_enabled": analyzer.run_btn.isEnabled(),
                            "start_text": analyzer.run_btn.text(),
                            "pause_enabled": analyzer.pause_btn.isEnabled(),
                            "pause_text": analyzer.pause_btn.text(),
                            "clear_enabled": analyzer.clear_btn.isEnabled(),
                            "export_enabled": analyzer.export_btn.isEnabled(),
                            "window": analyzer.window.currentText(),
                            "samples": len(sampler.snapshot("g_ticks")[0]) if sampler else 0,
                            "closing": window.live_hub.closing,
                            "status": analyzer._controls.status if analyzer._controls else "",
                        })
                        grab(label, window.frameGeometry())

                    def click_stop():
                        began = time.perf_counter()
                        QTest.mouseClick(analyzer.run_btn, Qt.LeftButton)
                        return round((time.perf_counter() - began) * 1000, 2)

                    assert analyzer.pause_btn.isEnabled() and analyzer.run_btn.text() == "Stop"
                    record_state("acquisition-active")
                    QTest.mouseClick(analyzer.pause_btn, Qt.LeftButton)
                    assert analyzer.pause_btn.text() == "Resume View"
                    record_state("acquisition-paused-view")
                    QTest.mouseClick(analyzer.pause_btn, Qt.LeftButton)
                    assert analyzer.pause_btn.text() == "Pause View"
                    record_state("acquisition-resumed-view")
                    stop_ms = click_stop()
                    assert analyzer.run_btn.text() == "Start" and not analyzer.pause_btn.isEnabled()
                    record_state("acquisition-stopped")
                    records[-1]["stop_click_ms"] = stop_ms
                    # Start again at once: the new run connects after the old side channel has closed
                    before = records[-1]["samples"]
                    QTest.mouseClick(analyzer.run_btn, Qt.LeftButton)
                    assert analyzer.run_btn.text() == "Stop"
                    wait_for(lambda: len(window.live_hub.data.snapshot("g_ticks")[0]) > before + 20)
                    record_state("acquisition-restarted")
                    stop_ms = click_stop()
                    assert analyzer.run_btn.text() == "Start"
                    wait_for(lambda: not window.live_hub.running and not window.live_hub.closing)
                    settle(200)
                    analyzer._update_state()
                    record_state("acquisition-stopped-again")
                    records[-1]["stop_click_ms"] = stop_ms
                    window.session.stop()
                    wait_for(lambda: window.session is None)
                    assert not analyzer.run_btn.isEnabled() and not analyzer.pause_btn.isEnabled()
                    assert analyzer.export_btn.isEnabled()
                    record_state("acquisition-disconnected-recording")
                    (output / f"acquisition-states-{args.theme}.json").write_text(json.dumps(records, indent=2))
                elif scene in ("debug-live", "debug-halted", "memory-live"):
                    start_live()
                    if scene in ("debug-halted", "memory-live"):
                        window.analyzer.pause_btn.setChecked(True)
                        window.session.halt()
                        wait_for(lambda: window.session and window.session.state == "stopped", 15)
                        settle(500)
                        window.docks["watch"].raise_()
                        window.docks["registers"].raise_()
                        if scene == "memory-live":
                            window.inspect_memory("&g_ticks")
                            settle(600)
                    if scene == "memory-live" and args.tight:
                        window.docks["memory"].setFloating(True)
                        window.docks["memory"].resize(900, 560)
                        grab_widget(scene, window.docks["memory"])
                    else:
                        grab(scene, window.frameGeometry())
                settle()
        except Exception as error:
            import traceback
            failures.append(error)
            traceback.print_exc()
        finally:
            for editor in window.editors.editors():
                editor.document().setModified(False)
            window.close()
            app.quit()

    QTimer.singleShot(150, scenes)
    result = app.exec()
    return 1 if failures else result


if __name__ == "__main__":
    raise SystemExit(main())
