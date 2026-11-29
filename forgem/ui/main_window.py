"""The ForgeM main window: menus, toolbar, dockable panels and the workflow glue.

Layout (every panel is a ``QDockWidget`` and can be moved, tabbed or hidden)::

    +-----------+-------------------------------+--------------------------+
    | Project   |                               | Watch / Call Stack / RTOS|
    |           |      editor tabs (centre)     |--------------------------|
    |           |                               | Registers / Peripherals /|
    |           |                               | Memory                   |
    +-----------+-------------------------------+--------------------------+
    |  Build  |  Output  |  Debug Console  |  Logic Analyzer   (bottom)     |
    +-----------------------------------------------------------------------+

Tab groups show their tab strip on top; a panel on its own shows a
:class:`~forgem.ui.widgets.DockHeader` instead (``_sync_dock_headers``).

The window owns the open :class:`~forgem.core.project.Project`, runs builds
in a worker thread (:class:`BuildWorker`), runs the flashing tool with a
``QProcess`` and owns the :class:`~forgem.ui.debug_session.DebugSession`.
Per-project UI state (open files, breakpoints, watches, dock layout) is kept
in ``<project folder>/.forgem/session.json`` so it never clutters the
project file itself.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict

from PySide6.QtCore import QByteArray, QProcess, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QStackedWidget, QTabWidget,
                               QToolBar, QVBoxLayout, QWidget)

from forgem import APP_NAME, __version__
from forgem.core import builder, flasher
from forgem.core.project import Project, ProjectError
from forgem.core.settings import Settings
from forgem.core.templates import create_project
from forgem.core.toolchain import Toolchain, detect
from forgem.ui import themes, transient
from forgem.ui.debug_session import DebugSession
from forgem.ui.debug_views import CallStackView, MemoryView, PeripheralView, RegistersView, RtosView, WatchView
from forgem.ui.dialogs import NewProjectDialog, PackManagerDialog, ProjectOptionsDialog, SettingsDialog
from forgem.ui.editor import EditorTabs
from forgem.ui.icons import icon
from forgem.ui.panels import BuildPanel, DebugConsole, OutputPanel
from forgem.ui.project_tree import ProjectTree
from forgem.ui.start_page import StartPage


class BuildWorker(QThread):
    """Runs :func:`forgem.core.builder.run_plan` off the UI thread."""

    line = Signal(str, str)        # kind, text
    finishedBuild = Signal(object)  # BuildResult

    def __init__(self, project: Project, tc: Toolchain, rebuild: bool, jobs: int, parent=None) -> None:
        super().__init__(parent)
        self.project, self.tc, self.rebuild, self.jobs = project, tc, rebuild, jobs
        self.token = builder.CancelToken()

    def run(self) -> None:
        result = builder.build(self.project, self.tc, lambda k, t: self.line.emit(k, t),
                               rebuild=self.rebuild, jobs=self.jobs, token=self.token)
        self.finishedBuild.emit(result)


class CheckWorker(QThread):
    """Runs :func:`forgem.core.checker.check_project` off the UI thread."""

    line = Signal(str, str)        # kind, text
    finishedCheck = Signal(object)  # ProjectReport

    def __init__(self, project_path: str, tc: Toolchain, settings: Settings, on_board: bool, parent=None,
                 many: bool = False, simulate: bool = False) -> None:
        super().__init__(parent)
        self.project_path, self.tc, self.settings, self.on_board = project_path, tc, settings, on_board
        self.many, self.simulate = many, simulate

    def run(self) -> None:
        import tempfile

        from forgem.core import checker
        work = tempfile.mkdtemp(prefix="forgem-check-")
        emit = lambda k, t: self.line.emit(k, t)  # noqa: E731
        if self.many:
            reps = checker.check_many([self.project_path], self.tc, work, emit, settings=self.settings,
                                      simulate=self.simulate)
            self.finishedCheck.emit(reps)
            return
        rep = checker.check_project(self.project_path, self.tc, work, emit, on_board=self.on_board,
                                    settings=self.settings, simulate=self.simulate)
        self.finishedCheck.emit(rep)


#: Bump when the dock layout changes so an old saved layout is ignored.
LAYOUT_VERSION = 4


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__()
        self.settings = settings or Settings.load()
        self.tc: Toolchain = detect(self.settings)
        self.project: Project | None = None
        self.build_worker: BuildWorker | None = None
        self.check_worker: CheckWorker | None = None
        self.flash_proc: QProcess | None = None
        self.session: DebugSession | None = None
        self._after_build = None  # callable(result) run when the current build ends
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icon("app"))
        self.resize(1440, 900)
        self.setDockOptions(QMainWindow.AnimatedDocks | QMainWindow.AllowTabbedDocks | QMainWindow.AllowNestedDocks)

        # centre
        self.editors = EditorTabs()
        from forgem.ui.code_intel import CodeIntel
        self.intel = CodeIntel(self)
        QApplication.instance().aboutToQuit.connect(self.intel.shutdown)
        self.destroyed.connect(self.intel.shutdown)
        self.editors.set_intel(self.intel)
        self.intel.indexed.connect(lambda files, names: self.statusBar().showMessage(
            f"Code index: {names:,} names in {files} files - Ctrl+Space suggestions, F12 / Ctrl+click definitions",
            6000))
        self.editors.apply_settings(self.settings.editor_font_family, self.settings.editor_font_size,
                                    self.settings.tab_width)
        self.start_page = StartPage(self)
        self.centre = QStackedWidget()
        self.centre.addWidget(self.start_page)
        self.centre.addWidget(self.editors)
        self.setCentralWidget(self.centre)

        # panels
        self.project_tree = ProjectTree()
        self.registers = RegistersView()
        self.output = OutputPanel()
        self.build_panel = BuildPanel()
        self.console = DebugConsole()
        self.watch = WatchView()
        self.stack = CallStackView()
        self.memory = MemoryView()
        self.peripherals = PeripheralView()
        self.rtos = RtosView()
        from forgem.ui.analyzer import LiveHub, LogicAnalyzer, RtosGraphs
        self.live_hub = LiveHub(self)
        self.analyzer = LogicAnalyzer(self.live_hub, svd_provider=lambda: self.peripherals.device,
                                      decl_provider=self._declarations)
        self.rtos_graphs = RtosGraphs(self.live_hub)
        self.rtos_tabs = QTabWidget()
        self.rtos_tabs.setDocumentMode(True)
        self.rtos_tabs.addTab(self.rtos, "Tasks")
        self.rtos_tabs.addTab(self.rtos_graphs, "Live graphs")
        self.rtos_tabs.setTabToolTip(0, "Every task with its state, priority and stack, read when the program halts")
        self.rtos_tabs.setTabToolTip(1, "Which task runs over time, CPU share and tick rate - live, while running")
        self.debug_views = [self.registers, self.watch, self.stack, self.memory, self.peripherals, self.rtos]
        self.docks: dict[str, QDockWidget] = {}
        self._make_docks()
        self._make_actions()
        self._make_toolbars()
        self._make_menus()
        self._make_statusbar()
        from forgem.ui.tips import apply_action_tips, apply_dock_tips
        apply_action_tips(self)
        apply_dock_tips(self.docks)
        for menu in self.menuBar().findChildren(QMenu):
            menu.setToolTipsVisible(True)
        self._connect()
        try:   # follow the desktop's light/dark switch while "Match the system" is chosen
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._system_scheme_changed)
        except (AttributeError, RuntimeError):
            pass
        self._update_actions()
        self.start_page.refresh(self.settings.recent_projects, self._tool_pills())
        if self.settings.window_geometry:
            from PySide6.QtCore import QByteArray
            self.restoreGeometry(QByteArray.fromBase64(self.settings.window_geometry.encode()))
        self._show_workspace(False)
        for p in self.tc.problems:
            self.output.write(p, "warning")

    # ================================================================ layout
    def _dock(self, key: str, title: str, widget: QWidget, area) -> QDockWidget:
        from forgem.ui.widgets import DockHeader
        d = QDockWidget(title, self)
        d.setObjectName(f"dock_{key}")
        d.setWidget(widget)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable)
        d.header = DockHeader(d)
        d.setTitleBarWidget(d.header)
        for sig in (d.topLevelChanged, d.dockLocationChanged, d.visibilityChanged):
            sig.connect(self._schedule_header_sync)
        self.addDockWidget(area, d)
        self.docks[key] = d
        return d

    #: The canonical workspace: (area, tab groups in that area; the first of each group is in front).
    #: Two groups in one area stack vertically.  Reset Layout to Default rebuilds exactly this.
    DEFAULT_LAYOUT = [
        ("left", [["project"]]),
        ("bottom", [["build", "output", "console", "analyzer"]]),
        ("right", [["watch", "stack", "rtos"], ["registers", "peripherals", "memory"]]),
    ]

    def _schedule_header_sync(self, *_args) -> None:
        if not getattr(self, "_header_sync_pending", False):
            self._header_sync_pending = True
            QTimer.singleShot(0, self._sync_dock_headers)

    def _sync_dock_headers(self) -> None:
        """A panel in a tab group uses the tab strip as its header; one on its own (or floating)
        shows its DockHeader.  Also gives every dock tab strip its context menu."""
        self._header_sync_pending = False
        for d in self.docks.values():
            others = [o for o in self.tabifiedDockWidgets(d) if o.toggleViewAction().isChecked()]
            tabbed = bool(others) and not d.isFloating()
            want = d.header.empty() if tabbed else d.header
            if d.titleBarWidget() is not want:
                d.setTitleBarWidget(want)
                want.show()
        from PySide6.QtWidgets import QTabBar
        for tb in self.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
            if not tb.property("_forgem_dock_tabs"):
                tb.setProperty("_forgem_dock_tabs", True)
                tb.setContextMenuPolicy(Qt.CustomContextMenu)
                tb.customContextMenuRequested.connect(lambda pos, tb=tb: self._dock_tab_menu(tb, pos))
                tb.setElideMode(Qt.ElideRight)
                tb.setExpanding(False)

    def _dock_tab_menu(self, bar, pos) -> None:
        i = bar.tabAt(pos)
        dock = next((d for d in self.docks.values() if i >= 0 and d.windowTitle() == bar.tabText(i)), None)
        if dock is None:
            return
        menu = QMenu(self)
        menu.addAction(icon("float"), "Float", lambda: dock.setFloating(True))
        menu.addAction(icon("close"), f"Close {dock.windowTitle()}", dock.close)
        menu.addSeparator()
        menu.addAction(self.a_reset_layout)
        menu.exec(bar.mapToGlobal(pos))

    def _make_docks(self) -> None:
        L, R, B = Qt.LeftDockWidgetArea, Qt.RightDockWidgetArea, Qt.BottomDockWidgetArea
        self.setTabPosition(Qt.AllDockWidgetAreas, QTabWidget.North)
        self._dock("project", "Project", self.project_tree, L)
        self._dock("registers", "Registers", self.registers, R)
        self._dock("build", "Build", self.build_panel, B)
        self._dock("output", "Output", self.output, B)
        self._dock("console", "Debug Console", self.console, B)
        self._dock("analyzer", "Logic Analyzer", self.analyzer, B)
        self._dock("watch", "Watch", self.watch, R)
        self._dock("peripherals", "Peripherals", self.peripherals, R)
        self._dock("stack", "Call Stack", self.stack, R)
        self._dock("memory", "Memory", self.memory, R)
        self._dock("rtos", "RTOS", self.rtos_tabs, R)
        # Floor widths so the window manager's first resize can't squeeze the side panels.
        self.project_tree.setMinimumWidth(230)
        self.registers.setMinimumWidth(230)
        self._arrange_default_layout()
        for d in self.docks.values():              # re-adding a dock leaves it hidden; panels start shown
            d.setVisible(True)
        self._dock_sizes_applied = False

    def _arrange_default_layout(self) -> None:
        """Put every panel where DEFAULT_LAYOUT says: docked, in its area, in its tab group,
        with the group's first tab in front, and the standard sizes.  Visibility is left to
        the caller.  Used at start-up and by Reset Layout to Default."""
        areas = {"left": Qt.LeftDockWidgetArea, "right": Qt.RightDockWidgetArea, "bottom": Qt.BottomDockWidgetArea}
        for d in self.docks.values():
            if d.isFloating():
                d.setFloating(False)
            self.removeDockWidget(d)
        for area, groups in self.DEFAULT_LAYOUT:
            for group in groups:
                first = self.docks[group[0]]
                self.addDockWidget(areas[area], first)
                for key in group[1:]:
                    self.tabifyDockWidget(first, self.docks[key])
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.RightDockWidgetArea)
        self._raise_default_tabs()
        self._apply_dock_sizes()
        self._schedule_header_sync()

    def _raise_default_tabs(self) -> None:
        for _area, groups in self.DEFAULT_LAYOUT:
            for group in groups:
                self.docks[group[0]].raise_()

    def reset_layout(self) -> None:
        """View › Reset Layout to Default: every panel back in its place, size and tab group,
        floating panels docked again, all panels visible, the tool bar back on top.

        Only the arrangement changes: open files (even unsaved), the project, breakpoints,
        watch expressions, the theme and every other setting stay as they are.  The new
        arrangement is saved at once, so a restart keeps it."""
        transient.dismiss_all("layout reset")
        self._arrange_default_layout()
        self.addToolBar(Qt.TopToolBarArea, self.toolbar)
        self.toolbar.show()
        workspace = getattr(self, "_workspace_shown", True) and self.project is not None
        self._dock_visibility = {k: True for k in self.docks}
        for d in self.docks.values():
            d.setVisible(workspace)          # on the start page the panels come back with a project
        if workspace:
            self._raise_default_tabs()
            QTimer.singleShot(0, self._finish_reset)          # sizes once Qt has laid the docks out
        self.settings.window_state = self._layout_state() if workspace else ""
        self._last_layout = self.settings.window_state
        self._layout_restored = True
        try:
            self.settings.save()
        except OSError:
            pass
        self.statusBar().showMessage("Layout reset to default - files, project and settings are unchanged", 5000)

    def _finish_reset(self) -> None:
        self._apply_dock_sizes()
        if getattr(self, "_workspace_shown", True) and self.project is not None:
            self.settings.window_state = self._last_layout = self._layout_state()
            try:
                self.settings.save()
            except OSError:
                pass

    def _rescue_offscreen_docks(self) -> None:
        """Floating panels saved on a monitor that is gone (or off every screen) are docked again."""
        from PySide6.QtGui import QGuiApplication
        screens = [s.availableGeometry() for s in QGuiApplication.screens()]
        for d in self.docks.values():
            if d.isFloating():
                g = d.frameGeometry()
                visible = any(sc.intersected(g).width() >= 80 and sc.intersected(g).height() >= 40 for sc in screens)
                if not visible:
                    d.setFloating(False)

    def _apply_dock_sizes(self) -> None:
        """Give the side and bottom panels sensible starting sizes."""
        d = self.docks
        self.resizeDocks([d["project"], d["watch"]], [260, 400], Qt.Horizontal)
        self.resizeDocks([d["build"]], [240], Qt.Vertical)
        self.resizeDocks([d["watch"], d["registers"]], [300, 460], Qt.Vertical)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if getattr(self, "_hide_panels_when_shown", False) and self.project is None:
            self._hide_panels_when_shown = False
            QTimer.singleShot(0, lambda: self.project is None and self._show_workspace(False))
        # Sizes set before the window has its real size get redistributed by
        # Qt, so apply them once more after the first show.
        if not self._dock_sizes_applied:
            self._dock_sizes_applied = True
            QTimer.singleShot(0, self._apply_dock_sizes)

    def _act(self, text: str, slot, shortcut=None, ic: str | None = None, tip: str = "") -> QAction:
        a = QAction(text, self)
        if ic:
            a.setIcon(icon(ic))
            a.setData(ic)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setToolTip(tip or text.replace("&", "").replace("…", ""))
        a.setStatusTip(a.toolTip())
        a.triggered.connect(slot)
        return a

    def _make_actions(self) -> None:
        A = self._act
        ed = lambda name: (lambda: getattr(self.editors.current_editor(), name)() if self.editors.current_editor() else None)  # noqa: E731
        self.a_new = A("&New Project…", self.new_project, "Ctrl+Shift+N", "new")
        self.a_open = A("&Open Project…", self.open_project_dialog, "Ctrl+Shift+O", "open")
        self.a_import = A("&Import .uvprojx…", self.import_uvprojx, None, "import")
        self.a_open_file = A("Open &File…", self.open_file_dialog, QKeySequence.Open)
        self.a_save = A("&Save", self.editors.save_current, QKeySequence.Save, "save")
        self.a_save_all = A("Save A&ll", self.save_all, "Ctrl+Shift+S")
        self.a_close = A("&Close Project", self.close_project)
        self.a_quit = A("&Quit", self.close, QKeySequence.Quit)
        self.a_undo = A("&Undo", ed("undo"), QKeySequence.Undo)
        self.a_redo = A("&Redo", ed("redo"), QKeySequence.Redo)
        self.a_cut = A("Cu&t", ed("cut"), QKeySequence.Cut)
        self.a_copy = A("&Copy", ed("copy"), QKeySequence.Copy)
        self.a_paste = A("&Paste", ed("paste"), QKeySequence.Paste)
        self.a_find = A("&Find…", lambda: self.editors.find_bar.open(False), QKeySequence.Find, "find")
        self.a_replace = A("R&eplace…", lambda: self.editors.find_bar.open(True), "Ctrl+H")
        self.a_find_next = A("Find &Next", self.editors.find_bar.find_next, QKeySequence.FindNext)
        self.a_goto = A("&Go to Line…", self.go_to_line, "Ctrl+G")
        self.a_complete = A("Code &Suggestions", ed("show_completions"), "Ctrl+Space")
        self.a_goto_def = A("Go to &Definition", self.editors.go_to_definition, "F12")
        self.a_go_back = A("Go &Back", self.editors.go_back, "Alt+Left")
        self.a_complete.setShortcuts([QKeySequence("Ctrl+Space"), QKeySequence("Meta+Space")])
        self.a_comment = A("Toggle &Comment", ed("toggle_comment"), "Ctrl+/")
        self.a_add_files = A("Add &Files…", lambda: self.project_tree.add_files(), None, "new")
        self.a_add_group = A("New &Group…", self.project_tree.add_group, None, "folder")
        self.a_options = A("Project &Options…", self.project_options, "Alt+F7", "settings")
        self.a_add_target = A("Add &Target…", self.add_target)
        self.a_makefile = A("Generate &Makefile…", self.generate_makefile)
        self.a_build = A("&Build", lambda: self.start_build(False), "F7", "build", "Build changed files (F7)")
        self.a_rebuild = A("&Rebuild All", lambda: self.start_build(True), "Ctrl+Alt+F7", "rebuild",
                           "Clean and build everything")
        self.a_clean = A("&Clean", self.clean, None, "clean", "Delete the build output")
        self.a_stop_build = A("&Stop Build", self.stop_build, "Ctrl+Break", "stop")
        self.a_download = A("&Download to Board", self.download, "F8", "download",
                            "Build if needed, then program the board (F8)")
        self.a_erase = A("&Erase Chip", lambda: self.run_probe_tool("erase"))
        self.a_reset_board = A("Reset &Board", lambda: self.run_probe_tool("reset"), None, "reset")
        self.a_debug = A("Start &Debugging", self.toggle_debug, "Ctrl+F5", "debug", "Start/stop a debug session")
        self.a_simulate = A("Start in &Simulator", self.start_simulator, "Ctrl+Shift+F5", "simulate",
                            "Build and debug in the simulator - no board needed")
        self.a_run = A("&Run", lambda: self.session and self.session.run(), "F5", "run", "Continue (F5)")
        self.a_halt = A("&Halt", lambda: self.session and self.session.halt(), "Shift+F5", "halt", "Halt")
        self.a_step_over = A("Step &Over", lambda: self.session and self.session.step_over(), "F10", "step_over")
        self.a_step_into = A("Step &Into", lambda: self.session and self.session.step_into(), "F11", "step_into")
        self.a_step_out = A("Step O&ut", lambda: self.session and self.session.step_out(), "Shift+F11", "step_out")
        self.a_reset_target = A("Reset &Target", lambda: self.session and self.session.reset(), None, "reset")
        self.a_toggle_bp = A("Toggle &Breakpoint", self.toggle_breakpoint_at_cursor, "F9", "breakpoint")
        self.a_clear_bps = A("&Clear All Breakpoints", self.clear_breakpoints)
        self.a_settings = A("&Settings…", self.show_settings, None, "settings")
        self.a_packs = A("Device &Packs…", self.show_pack_manager, None, "pack")
        self.a_theme = A("Switch &Light/Dark Theme", self.toggle_theme, "Ctrl+Shift+T")
        self.a_reset_layout = A("&Reset Layout to Default", self.reset_layout, None, "layout_reset",
                                "Put every panel back where it starts: places, sizes, tab groups. "
                                "Open files, the project and settings are not changed.")
        self.a_tools = A("&Toolchain Status", self.show_toolchain)
        self.a_install_sim = A("Install &Simulators (Renode, QEMU)…", self.install_simulators)
        self.a_rtos = A("&RTOS Tasks", lambda: (self.docks["rtos"].show(), self.docks["rtos"].raise_(),
                                                 self.rtos.refresh()), None, "rtos", "FreeRTOS tasks and tick")
        self.a_analyzer = A("&Logic Analyzer", self.show_analyzer, "Ctrl+Shift+L", "analyzer")
        self.a_rtos_live = A("RTOS &Live Graphs", self.show_rtos_graphs, None, "rtos")
        self.a_check = A("&Check Project", lambda: self.check_project(False), None, "build",
                         "Build every target from scratch and verify the firmware")
        self.a_check_board = A("Check Project on &Board", lambda: self.check_project(True), None, "download",
                               "Also program the board and debug-run to main")
        self.a_about = A("&About ForgeM", self.about, None, "app")
        self.project_actions = [self.a_save_all, self.a_close, self.a_add_files, self.a_add_group, self.a_options,
                                self.a_add_target, self.a_makefile, self.a_build, self.a_rebuild, self.a_clean,
                                self.a_download, self.a_erase, self.a_reset_board, self.a_debug,
                                self.a_check, self.a_check_board, self.a_simulate]
        self.exec_actions = [self.a_run, self.a_halt, self.a_step_over, self.a_step_into, self.a_step_out,
                             self.a_reset_target]

    def _make_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_new, self.a_open, self.a_import, None, self.a_open_file, self.a_save, self.a_save_all, None):
            m.addAction(a) if a else m.addSeparator()
        self.recent_menu = m.addMenu("Recent Projects")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        m.addSeparator()
        m.addAction(self.a_close)
        m.addAction(self.a_quit)
        m = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_cut, self.a_copy, self.a_paste, None, self.a_find,
                  self.a_replace, self.a_find_next, self.a_goto, None, self.a_complete, self.a_goto_def,
                  self.a_go_back, None, self.a_comment):
            m.addAction(a) if a else m.addSeparator()
        m = mb.addMenu("&Project")
        for a in (self.a_add_files, self.a_add_group, None, self.a_options, self.a_add_target, None, self.a_makefile):
            m.addAction(a) if a else m.addSeparator()
        m = mb.addMenu("&Build")
        for a in (self.a_build, self.a_rebuild, self.a_clean, self.a_stop_build, None, self.a_download,
                  self.a_erase, self.a_reset_board):
            m.addAction(a) if a else m.addSeparator()
        m = mb.addMenu("&Debug")
        for a in (self.a_debug, self.a_simulate, None, self.a_analyzer, self.a_rtos, self.a_rtos_live, None,
                  self.a_run, self.a_halt, self.a_step_over, self.a_step_into, self.a_step_out,
                  self.a_reset_target, None, self.a_toggle_bp, self.a_clear_bps):
            m.addAction(a) if a else m.addSeparator()
        self.view_menu = vm = mb.addMenu("&View")
        sections = [("Workspace", ["project"]), ("Output", ["build", "output", "console"]),
                    ("Debugging", ["registers", "watch", "stack", "memory", "peripherals", "rtos", "analyzer"])]
        from forgem.ui.widgets import menu_section
        for title, keys in sections:
            menu_section(vm, title)
            for k in keys:
                vm.addAction(self.docks[k].toggleViewAction())
            if title == "Workspace":
                tb_action = self.toolbar.toggleViewAction()
                tb_action.setText("Tool Bar")
                vm.addAction(tb_action)
        menu_section(vm, "Appearance")
        vm.addAction(self.a_theme)
        menu_section(vm, "Layout")
        vm.addAction(self.a_reset_layout)
        m = mb.addMenu("&Tools")
        m.addAction(self.a_settings)
        m.addAction(self.a_packs)
        m.addAction(self.a_tools)
        m.addSeparator()
        m.addAction(self.a_check)
        m.addAction(self.a_check_board)
        m.addSeparator()
        m.addAction(self.a_install_sim)
        m = mb.addMenu("&Help")
        m.addAction(self.a_about)

    def _make_toolbars(self) -> None:
        """One 40 px tool bar in groups, left to right:

        files (New, Open, Save) | build (Build, Rebuild All, Clean) | Flash |
        Start Debug, Simulate | execution control as one segmented strip | ... | Target

        Build, Flash and Start Debug keep a short label next to the icon; Start Debug is the
        bar's one primary action (a soft accent surface).  Everything else is icon-only with
        a tooltip naming the action and its shortcut.  The execution strip (Run, Halt, the
        steps, Reset) is dimmed until a debug session is running."""
        from forgem.ui.design import SIZE, SPACE
        from PySide6.QtGui import QFont, QFontMetrics
        from PySide6.QtWidgets import QComboBox, QSizePolicy, QStyle, QStyleOptionComboBox, QToolButton
        tb = QToolBar("Main")
        tb.setObjectName("tb_main")
        tb.setMovable(False)
        tb.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
        tb.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.a_download.setIconText("Flash")
        self.a_debug.setIconText("Start Debug")
        groups = [
            [(self.a_new, False), (self.a_open, False), (self.a_save, False)],
            [(self.a_build, True), (self.a_rebuild, False), (self.a_clean, False)],
            [(self.a_download, True)],
            [(self.a_debug, True), (self.a_simulate, False)],
        ]
        for i, group in enumerate(groups):
            if i:
                tb.addSeparator()
            for a, labelled in group:
                tb.addAction(a)
                btn = tb.widgetForAction(a)
                btn.setCursor(Qt.PointingHandCursor)
                if labelled:
                    btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                    btn.setProperty("labelled", True)
        tb.widgetForAction(self.a_debug).setProperty("primary", True)
        tb.addSeparator()
        # execution control: one segmented strip that reads as a single instrument
        strip = QFrame()
        strip.setObjectName("execStrip")
        strip_lay = QHBoxLayout(strip)
        strip_lay.setContentsMargins(2, 2, 2, 2)
        strip_lay.setSpacing(1)
        self.exec_buttons = []
        for a in self.exec_actions:
            b = QToolButton()
            b.setDefaultAction(a)
            b.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.TabFocus)
            strip_lay.addWidget(b)
            self.exec_buttons.append(b)
        tb.addWidget(strip)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        # the active target, moved here from the Project panel: it decides what Build, Flash
        # and Debug use, so it sits with them
        right = QWidget()
        right.setObjectName("toolbarRight")
        right.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        rlay = QHBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(2)
        cap = QLabel("Target")
        cap.setObjectName("toolbarCaption")
        combo: QComboBox = self.project_tree.target_combo
        combo.setObjectName("targetCombo")
        combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        def fit_target(*_args) -> None:
            # Qt's AdjustToContents adds the native style's arrow room on top of the style
            # sheet padding; size it from the longest target name instead.
            f = QFont(combo.font())
            f.setWeight(QFont.Medium)
            fm = QFontMetrics(f)
            longest = max((fm.horizontalAdvance(combo.itemText(i)) for i in range(combo.count())), default=40)
            opt = QStyleOptionComboBox()
            combo.initStyleOption(opt)
            field = combo.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, combo)
            chrome = combo.width() - field.width() if field.width() > 0 else SPACE["md"] + 40
            combo.setFixedWidth(longest + chrome + SPACE["xs"])

        combo.model().rowsInserted.connect(fit_target)
        combo.model().modelReset.connect(fit_target)
        combo.ensurePolished()
        fit_target()
        self._fit_target_combo = fit_target
        combo.setCursor(Qt.PointingHandCursor)
        cap.setBuddy(combo)
        rlay.addWidget(cap)
        rlay.addWidget(combo)
        self.toolbar_target = tb.addWidget(right)          # its QAction controls visibility
        self.addToolBar(tb)
        self.toolbar = tb

    def _show_cursor_position(self, line: int, col: int) -> None:
        self.st_cursor.setText(f"Ln {line}, Col {col}")
        self.st_cursor_sep.show()

    def _make_statusbar(self) -> None:
        """Left: debugger state, project › target, device.  Right: tools, cursor position."""
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)

        def sep() -> QFrame:
            f = QFrame()
            f.setObjectName("statusSep")
            f.setFrameShape(QFrame.NoFrame)
            return f

        self.st_debug = QLabel()
        self.st_debug.setObjectName("debugState")
        self.st_target = QLabel()
        self.st_target.setObjectName("targetLabel")
        self.st_device = QLabel()
        self.st_cursor = QLabel()
        self.st_tools = QLabel()
        self.st_tools.setTextFormat(Qt.RichText)
        sb.addWidget(self.st_debug)
        sb.addWidget(sep())
        sb.addWidget(self.st_target)
        sb.addWidget(self.st_device)
        sb.addPermanentWidget(self.st_tools)
        self.st_cursor_sep = sep()
        self.st_cursor_sep.hide()                 # shown with the first cursor position
        sb.addPermanentWidget(self.st_cursor_sep)
        sb.addPermanentWidget(self.st_cursor)
        self._update_tool_status()

    def _update_tool_status(self) -> None:
        t = themes.current()

        def item(name: str, ok: bool) -> str:
            mark = f"<span style='color:{t.success if ok else t.muted_text}'>●</span>"
            return f"{mark} <span style='color:{t.dim_text if ok else t.muted_text}'>{name}</span>"

        probe = "OpenOCD" if self.tc.openocd else ("pyOCD" if self.tc.pyocd else "Probe")
        sim = "Simulator" if (self.tc.renode or self.tc.qemu) else ""
        parts = [item("GCC", bool(self.tc.gcc)), item("GDB", bool(self.tc.gdb)),
                 item(probe, bool(self.tc.openocd or self.tc.pyocd))]
        if sim:
            parts.append(item(sim, True))
        self.st_tools.setText("&nbsp;&nbsp;".join(parts))
        self.st_tools.setToolTip("\n".join(f"{n}: {p}" for n, p in self.tc.summary()))

    def _update_evaluator(self) -> None:
        """While the target is halted, hovering a variable shows its value (asked from GDB)."""
        s = self.session
        if s is not None and s.state == "stopped" and getattr(s, "ctl", None) is not None:
            if getattr(self, "_evaluator_session", None) is not s:
                def evaluate(expr, cb, s=s):
                    if self.session is not s or s.state != "stopped":
                        return                              # the session moved on: no request
                    s.ctl.evaluate(expr, lambda rec: cb(None if rec.is_error else rec.results.get("value")))
                self._evaluator_session = s
                self.editors.set_evaluator(evaluate)
        elif getattr(self, "_evaluator_session", None) is not None:
            self._evaluator_session = None
            self.editors.set_evaluator(None)

    def _set_debug_state(self, state: str) -> None:
        """Status-bar debugger state with a coloured dot and words (never colour alone)."""
        t = themes.current()
        text, color = {
            "none": ("Not debugging", t.muted_text), "starting": ("Connecting…", t.info),
            "running": ("Running", t.success), "stopped": ("Halted", t.warning),
            "ended": ("Session ended", t.muted_text), "error": ("Debug error", t.error),
        }.get(state, (state.capitalize(), t.dim_text))
        self.st_debug.setText(f"<span style='color:{color}'>●</span>&nbsp; {text}")
        self.st_debug.setToolTip("Debugger: " + text)
        btn = self.toolbar.widgetForAction(self.a_debug) if hasattr(self, "toolbar") else None
        if btn is not None:
            active = state in ("starting", "running", "stopped")
            if bool(btn.property("state") == "active") != active:
                btn.setProperty("state", "active" if active else "")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def _connect(self) -> None:
        self.project_tree.openFileRequested.connect(lambda p: self.editors.open_file(p))
        self.project_tree.projectChanged.connect(self.save_project)
        self.project_tree.targetChanged.connect(lambda _n: self._project_loaded_ui())
        self.project_tree.optionsRequested.connect(self.project_options)
        self.build_panel.locationActivated.connect(self._jump_to)
        self.editors.cursorMoved.connect(self._show_cursor_position)
        self.editors.breakpointToggled.connect(self._breakpoint_toggled)
        self.stack.frameActivated.connect(self._frame_selected)
        self.console.commandEntered.connect(self._console_command)
        self.peripherals.svdLoaded.connect(self._svd_loaded)

    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        for p in self.settings.recent_projects:
            self.recent_menu.addAction(p, lambda p=p: self.open_project(p))
        if not self.settings.recent_projects:
            self.recent_menu.addAction("(empty)").setEnabled(False)

    # =============================================================== state
    def _update_actions(self) -> None:
        self._update_evaluator()
        has = self.project is not None
        building = self.build_worker is not None
        flashing = self.flash_proc is not None
        debugging = self.session is not None
        for a in self.project_actions:
            a.setEnabled(has and not building and not flashing)
        self.a_stop_build.setEnabled(building)
        self.a_debug.setEnabled(has and not building and not flashing)
        self.a_debug.setText("Stop &Debugging" if debugging else "Start &Debugging")
        self.a_debug.setIcon(icon("stop" if debugging else "debug"))
        self.a_debug.setIconText("Stop Debug" if debugging else "Start Debug")
        state = self.session.state if self.session else "none"
        self.a_run.setEnabled(state == "stopped")
        self.a_halt.setEnabled(state == "running")
        for a in (self.a_step_over, self.a_step_into, self.a_step_out):
            a.setEnabled(state == "stopped")
        self.a_reset_target.setEnabled(state in ("stopped", "running"))
        if hasattr(self, "toolbar_target"):
            self.toolbar_target.setVisible(has)
            self.project_tree.target_combo.setEnabled(has and not building and not debugging)
        for a in (self.a_build, self.a_rebuild, self.a_download, self.a_check, self.a_check_board):
            if debugging:
                a.setEnabled(False)
        if self.check_worker is not None:
            self.a_check.setEnabled(False)
            self.a_check_board.setEnabled(False)
        if self.project:
            t = self.project.target()
            self.st_target.setText(f"{self.project.name} › {t.name}")
            self.st_device.setText(t.device or t.cpu)
            self.st_device.setToolTip(f"Target device: {t.device or '—'} ({t.cpu})")
        else:
            self.st_target.setText("No project")
            self.st_device.setText("")
        self._set_debug_state(state)

    def _jump_to(self, file: str, line: int, col: int = 0) -> None:
        if file and os.path.isfile(file):
            self.editors.open_file(file, line, col)

    # ============================================================= projects
    def new_project(self) -> None:
        self._run_new_project_dialog(NewProjectDialog(self.settings, self))

    def _run_new_project_dialog(self, dlg) -> None:
        if dlg.exec() != NewProjectDialog.Accepted:
            return
        try:
            proj = create_project(dlg.project_dir, dlg.name.text().strip(), dlg.device.currentData(),
                                  probe=dlg.probe.currentData(), interface_cfg=dlg.interface.currentText(),
                                  with_release=dlg.release.isChecked(), example=dlg.example.currentData())
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "New project", str(exc))
            return
        self.open_project(proj.path)
        self.editors.open_file(proj.abspath("src/main.c"))

    def open_project_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open ForgeM project", os.path.expanduser("~"),
                                              "ForgeM projects (*.forgem)")
        if path:
            self.open_project(path)

    def open_project(self, path: str) -> bool:
        if not path:
            return False
        if self.project and not self.close_project():
            return False
        try:
            self.project = Project.load(path)
        except ProjectError as exc:
            QMessageBox.critical(self, "Open project", str(exc))
            return False
        self.settings.add_recent(path)
        self.settings.save()
        self._project_loaded_ui()
        self._restore_session()
        self.output.write(f"Opened project {path}", "info")
        for note in self.project.notes:
            if note.startswith("WARNING"):
                self.output.write(note, "warning")
        return True

    def _project_loaded_ui(self) -> None:
        p = self.project
        self.intel.set_project(p, self.tc.gcc if p else "")
        self.project_tree.set_project(p)
        self.centre.setCurrentWidget(self.editors if p else self.start_page)
        self._show_workspace(p is not None)
        self.setWindowTitle(f"{p.name} — {APP_NAME}" if p else APP_NAME)
        if p:
            svd = p.target().debug.svd_file
            self.peripherals.load_svd(p.abspath(svd) if svd else "")
        self._update_actions()

    def _show_workspace(self, show: bool) -> None:
        """The start page gets the whole window; panels come back with a project."""
        if not show and not self.isVisible():
            self._hide_panels_when_shown = True     # done in showEvent: Qt needs a laid-out window
            return
        if show:
            self._hide_panels_when_shown = False
        if show == getattr(self, "_workspace_shown", True):
            return
        self._workspace_shown = show
        from PySide6.QtWidgets import QTabBar
        if not show:
            self._last_layout = self._layout_state()
            self._dock_visibility = {k: not d.isHidden() for k, d in self.docks.items()}
            for d in self.docks.values():
                d.hide()
            # Qt can leave the tab strips of tabbed panels on screen: hide them; when the
            # panels come back Qt shows (or recreates) exactly the strips it uses.
            for tb in self.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
                tb.hide()
        else:
            for k, d in self.docks.items():
                d.setVisible(self._dock_visibility.get(k, True) if hasattr(self, "_dock_visibility") else True)
            # tabbed groups: bring the usual first tabs to the front
            self._raise_default_tabs()
            if not getattr(self, "_layout_restored", False):
                self._layout_restored = True
                saved = self.settings.window_state
                if saved:                      # the person's own panel layout from last time
                    from PySide6.QtCore import QByteArray
                    ok = self.restoreState(QByteArray.fromBase64(saved.encode()), LAYOUT_VERSION)
                    if not ok:                 # an older or damaged layout: start from the default
                        self.settings.window_state = ""
                        self._arrange_default_layout()
                        for d in self.docks.values():
                            d.show()
                    self._rescue_offscreen_docks()
                    if not any(d.isVisible() for d in self.docks.values()):
                        self.reset_layout()    # nothing would be reachable: give the default back
            self._schedule_header_sync()

    def _layout_state(self) -> str:
        return bytes(self.saveState(LAYOUT_VERSION).toBase64()).decode()

    def close_project(self) -> bool:
        transient.dismiss_all("project closed")
        if not self.project:
            return True
        if self.session:
            self.stop_debug()
        self._save_session()
        if not self.editors.close_all():
            return False
        self.editors.clear_breakpoints()
        self.editors.set_diagnostics({})
        self.project = None
        self.build_panel.start("No build yet", "")
        self.project_tree.set_project(None)
        self.start_page.refresh(self.settings.recent_projects, self._tool_pills())
        self._project_loaded_ui()
        return True

    def save_project(self) -> None:
        if self.project:
            try:
                self.project.save()
            except OSError as exc:
                QMessageBox.warning(self, "Save project", f"Could not save the project:\n{exc}")
            self._reindex()
        self._update_actions()

    def _reindex(self) -> None:
        """Files, include paths or headers may have changed: refresh the code index (in the background)."""
        if self.project:
            self.intel.index.configure(self.project, self.tc.gcc)
            self.intel.refresh()

    def save_all(self) -> None:
        self.editors.save_all()
        self.save_project()

    def import_uvprojx(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import a .uvprojx project", os.path.expanduser("~"),
                                              "Project files (*.uvprojx *.uvproj);;All files (*)")
        if not path:
            return
        from forgem.importers.uvprojx import import_uvprojx
        try:
            result = import_uvprojx(path)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Import", str(exc))
            return
        self.open_project(result.project.path)
        msg = (f"Imported {len(result.project.all_files())} files and {len(result.project.targets)} target(s) into\n"
               f"{result.project.path}")
        if result.warnings:
            msg += "\n\nPlease review:\n• " + "\n• ".join(result.warnings[:12])
            if len(result.warnings) > 12:
                msg += f"\n… and {len(result.warnings) - 12} more (see the Output panel)"
        QMessageBox.information(self, "Import finished", msg)

    def open_file_dialog(self) -> None:
        start = self.project.directory if self.project else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Open file", start)
        if path:
            if self.centre.currentWidget() is not self.editors:
                self.centre.setCurrentWidget(self.editors)
            self.editors.open_file(path)

    def project_options(self) -> None:
        if not self.project:
            return
        dlg = ProjectOptionsDialog(self.project, self)
        if dlg.exec() == ProjectOptionsDialog.Accepted:
            dlg.apply()
            self.save_project()
            self._project_loaded_ui()
            self.output.write("Project options saved. The next build recompiles what the changes affect.", "info")

    def add_target(self) -> None:
        if not self.project:
            return
        name, ok = QInputDialog.getText(self, "Add target", "Name of the new target (copied from the current one):")
        if ok and name.strip():
            try:
                self.project.add_target(name.strip(), copy_from=self.project.active_target)
            except ProjectError as exc:
                QMessageBox.warning(self, "Add target", str(exc))
                return
            self.project.active_target = name.strip()
            self.save_project()
            self._project_loaded_ui()

    def generate_makefile(self) -> None:
        if not self.project:
            return
        default = os.path.join(self.project.directory, "Makefile")
        path, _ = QFileDialog.getSaveFileName(self, "Save Makefile", default)
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(builder.generate_makefile(self.project, self.tc))
            self.output.write(f"Makefile written to {path}", "ok")

    # ---------------------------------------------------------- session file
    def _session_path(self) -> str:
        return os.path.join(self.project.directory, ".forgem", "session.json") if self.project else ""

    def _save_session(self) -> None:
        if not self.project:
            return
        data = {
            "open_files": [self.project.relpath(e.path) for e in self.editors.editors()],
            "current": self.project.relpath(self.editors.current_editor().path) if self.editors.current_editor() else "",
            "breakpoints": [[self.project.relpath(p), ln] for p, ln in self.editors.all_breakpoints()],
            "watches": self.watch.watches,
            "memory_address": self.memory.addr_edit.text(),
        }
        try:
            os.makedirs(os.path.dirname(self._session_path()), exist_ok=True)
            with open(self._session_path(), "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1)
        except OSError:
            pass

    def _restore_session(self) -> None:
        try:
            with open(self._session_path(), "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        p = self.project
        for rel, ln in data.get("breakpoints", []):
            self.editors.breakpoints.setdefault(os.path.normpath(p.abspath(rel)), set()).add(int(ln))
        self.watch.set_watches(data.get("watches", []))
        if data.get("memory_address"):
            self.memory.addr_edit.setText(data["memory_address"])
        files = data.get("open_files") or [f for f in p.all_files() if f.endswith(("main.c", "main.cpp"))][:1]
        for rel in files:
            if os.path.isfile(p.abspath(rel)):
                self.editors.open_file(p.abspath(rel))
        if data.get("current") and os.path.isfile(p.abspath(data["current"])):
            self.editors.open_file(p.abspath(data["current"]))

    # ================================================================ build
    def start_build(self, rebuild: bool = False, then=None) -> None:
        if not self.project or self.build_worker:
            return
        if self.settings.save_before_build:
            self.editors.save_all()
        self.tc = detect(self.settings)
        self._update_tool_status()
        self.docks["build"].show()
        self.docks["build"].raise_()
        self.build_panel.start("Building…", self.project.directory)
        self.editors.set_diagnostics({})
        if not self.tc.can_build:
            for p in self.tc.problems[:1]:
                self.build_panel.append("error", p)
            self.build_panel.set_summary("Build not possible: the Arm GCC toolchain was not found "
                                         "(Tools › Settings › Toolchain).", False)
            return
        self._after_build = then
        self.build_worker = BuildWorker(self.project, self.tc, rebuild, self.settings.parallel_jobs, self)
        self.build_worker.line.connect(self.build_panel.append)
        self.build_worker.finishedBuild.connect(self._build_finished)
        self.build_worker.start()
        self._update_actions()

    def _build_finished(self, result: builder.BuildResult) -> None:
        worker, self.build_worker = self.build_worker, None
        if worker:
            worker.wait()
            worker.deleteLater()
        self._reindex()
        self.build_panel.set_diagnostics(result.diagnostics)
        by_file: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
        for d in result.diagnostics:
            if d.file and d.line and d.severity in ("error", "warning"):
                by_file[d.file].append((d.line, d.severity, f"{d.severity}: {d.message}"))
        self.editors.set_diagnostics(dict(by_file))
        summary = (f"{'Build succeeded' if result.success else 'Build failed'} — {result.errors} error(s), "
                   f"{result.warnings} warning(s) in {result.elapsed:.1f} s")
        if result.size:
            from forgem.core.devices import get_device
            dev = get_device(self.project.target().device) if self.project else None
            summary += "   |   " + result.size.describe(dev.flash.size if dev else 0, dev.ram.size if dev else 0)
        self.build_panel.set_summary(summary, result.success)
        self.statusBar().showMessage(summary.split("   |")[0], 8000)
        then, self._after_build = self._after_build, None
        self._update_actions()
        if then:
            then(result)

    def stop_build(self) -> None:
        if self.build_worker:
            self.build_worker.token.cancel()

    def clean(self) -> None:
        if not self.project:
            return
        removed = builder.clean(self.project)
        self.build_panel.start("Clean", self.project.directory)
        self.build_panel.append("info", "Removed " + (", ".join(removed) if removed else "nothing (already clean)"))
        self.build_panel.set_summary("Build output removed", True)
        self.docks["build"].raise_()

    # ================================================================ flash
    def download(self) -> None:
        """Build (incrementally), then program the board if the build succeeded."""
        self.start_build(False, then=lambda r: self.run_probe_tool("flash") if r.success else None)

    def run_probe_tool(self, what: str) -> None:
        if not self.project or self.flash_proc:
            return
        self.tc = detect(self.settings)
        t = self.project.target()
        try:
            if what == "flash":
                argv = flasher.flash_command(self.project, self.tc, t, self.settings)
            elif what == "erase":
                if QMessageBox.question(self, "Erase chip", "Erase the whole flash of the target?") != QMessageBox.Yes:
                    return
                argv = flasher.erase_command(self.project, self.tc, t, self.settings)
            else:
                argv = flasher.reset_command(self.project, self.tc, t, self.settings)
        except flasher.FlashError as exc:
            self.output.write(str(exc), "error")
            self.docks["output"].raise_()
            return
        self.docks["output"].show()
        self.docks["output"].raise_()
        self.output.write("$ " + " ".join(argv), "cmd")
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.setWorkingDirectory(self.project.directory)
        proc.readyReadStandardOutput.connect(
            lambda: self.output.write(bytes(proc.readAllStandardOutput()).decode("utf-8", "replace").rstrip()))
        proc.finished.connect(lambda code, _s: self._probe_tool_done(what, code))
        proc.errorOccurred.connect(lambda e: self._probe_tool_done(what, -1) if e == QProcess.FailedToStart else None)
        self.flash_proc = proc
        proc.start(argv[0], argv[1:])
        self._update_actions()

    def _probe_tool_done(self, what: str, code: int) -> None:
        if not self.flash_proc:
            return
        self.flash_proc.deleteLater()
        self.flash_proc = None
        label = {"flash": "Download", "erase": "Erase", "reset": "Reset"}[what]
        if code == 0:
            self.output.write(f"{label} finished successfully.", "ok")
            self.statusBar().showMessage(f"{label} OK", 6000)
        else:
            self.output.write(f"{label} failed (exit code {code}). Check the probe connection and the "
                              "interface/target settings in Project Options › Debug.", "error")
        self._update_actions()

    # ================================================================ debug
    def toggle_debug(self) -> None:
        self._force_simulator = False
        if self.session:
            self.stop_debug()
        else:
            self.start_build(False, then=lambda r: self._start_debug() if r.success else None)

    def _start_debug(self) -> None:
        if not self.project or self.session:
            return
        self.tc = detect(self.settings)
        target = self.project.target()
        if getattr(self, "_force_simulator", False):
            import copy
            target = copy.deepcopy(target)           # this session only; the project keeps its probe
            target.debug.probe = "simulator"
        self._force_simulator = False
        s = DebugSession(self.project, target, self.tc, self.settings, self)
        s.message.connect(self.output.write)
        s.consoleText.connect(self.console.write)
        s.serialText.connect(lambda _uart, text: self.console.write_raw(text))
        s.stateChanged.connect(self._debug_state)
        s.stopped.connect(self._debug_stopped)
        s.ended.connect(self._debug_ended)
        self.session = s
        for v in self.debug_views:
            v.set_session(s)
        self.docks["output"].raise_()
        if not s.start(self.editors.all_breakpoints()):
            self._debug_ended()
        else:
            # after start(): the session now knows its server and memory side channel
            self.live_hub.set_session(s, self.project, target)
            self._fill_analyzer_completer()
        self._update_actions()

    def stop_debug(self) -> None:
        if self.session:
            self.session.stop()

    def _debug_state(self, state: str) -> None:
        if state == "running":
            self.editors.clear_exec_location()
        self._update_actions()

    def _debug_stopped(self, results: dict) -> None:
        frame = results.get("frame", {}) or {}
        path = frame.get("fullname") or frame.get("file") or ""
        line = int(frame.get("line", 0) or 0)
        if path and line and os.path.isfile(path):
            self.editors.show_exec_location(path, line)
        else:
            self.editors.clear_exec_location()
        reason = results.get("reason", "")
        where = f"{frame.get('func', '??')} at {os.path.basename(path)}:{line}" if path else frame.get("addr", "")
        self.statusBar().showMessage(f"Halted ({reason or 'stopped'}) in {where}", 10000)
        for v in self.debug_views:
            v.refresh()
        self._update_actions()

    def show_analyzer(self) -> None:
        self.docks["analyzer"].show()
        self.docks["analyzer"].raise_()
        self.analyzer.entry.setFocus()

    def show_rtos_graphs(self) -> None:
        self.docks["rtos"].show()
        self.docks["rtos"].raise_()
        self.rtos_tabs.setCurrentWidget(self.rtos_graphs)

    def _declarations(self) -> dict:
        """name -> declaration of global variables (to plot signed/float values correctly)."""
        out = {}
        for name, syms in self.intel.index.by_name.items():
            s = next((x for x in syms if x.kind in ("variable", "extern")), None)
            if s:
                out[name] = s.signature
        return out

    def _fill_analyzer_completer(self) -> None:
        from forgem.ui.analyzer import make_completer
        names = []
        elf = self.live_hub.elf()
        if elf:
            names += [n for n, s in elf.symbols.items() if s.type == 1 and not n.startswith(("$", "."))]
        dev = self.peripherals.device
        if dev:
            names += [f"{p.name}.{r.name}" for p in dev.peripherals for r in p.registers]
        self.analyzer.entry.setCompleter(make_completer(names, self.analyzer.entry))

    def _debug_ended(self) -> None:
        transient.dismiss_all("debug session ended")
        self.live_hub.set_session(None)
        self.editors.clear_exec_location()
        for v in self.debug_views:
            v.set_session(None)
        if self.session:
            self.session.deleteLater()
        self.session = None
        self.output.write("Debug session ended.", "info")
        self._update_actions()

    def _breakpoint_toggled(self, path: str, line: int, on: bool) -> None:
        if self.session:
            self.session.toggle_breakpoint(path, line, on)
        self._save_session()

    def toggle_breakpoint_at_cursor(self) -> None:
        ed = self.editors.current_editor()
        if ed:
            ed.toggle_breakpoint(ed.cursor_line_col()[0])

    def clear_breakpoints(self) -> None:
        for path, line in self.editors.all_breakpoints():
            if self.session:
                self.session.toggle_breakpoint(path, line, False)
        self.editors.clear_breakpoints()

    def _frame_selected(self, level: int, file: str, line: int) -> None:
        if self.session and self.session.state == "stopped":
            self.session.ctl.select_frame(level, lambda _r: self.watch.refresh())
        if file and line and os.path.isfile(file):
            self.editors.open_file(file, line)

    def _console_command(self, text: str) -> None:
        if self.session:
            self.session.console_command(text)
        else:
            self.console.write("Not debugging - start a debug session first (Ctrl+F5).")

    def _svd_loaded(self, path: str) -> None:
        if self.project:
            self.project.target().debug.svd_file = path
            self.save_project()

    # ================================================================ misc
    def go_to_line(self) -> None:
        ed = self.editors.current_editor()
        if not ed:
            return
        line, ok = QInputDialog.getInt(self, "Go to line", f"Line (1 – {ed.blockCount()}):",
                                       ed.cursor_line_col()[0], 1, ed.blockCount())
        if ok:
            ed.go_to_line(line)

    def show_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec() != SettingsDialog.Accepted:
            return
        new = dlg.result_settings()
        theme_changed = new.theme != self.settings.theme
        self.settings = new
        self.settings.save()
        self.tc = detect(self.settings)
        self._update_tool_status()
        self.editors.apply_settings(new.editor_font_family, new.editor_font_size, new.tab_width)
        if theme_changed:
            self.apply_theme(new.theme)

    def toggle_theme(self) -> None:
        """Ctrl+Shift+T: switch between dark and light (an explicit choice, no longer "system")."""
        self.settings.theme = "light" if themes.current().dark else "dark"
        self.settings.save()
        self.apply_theme(self.settings.theme)

    def _system_scheme_changed(self, *_a) -> None:
        if self.settings.theme == "system":
            self.apply_theme("system")

    def apply_theme(self, name: str) -> None:
        themes.apply_theme(QApplication.instance(), name)
        for a in self.findChildren(QAction):
            ic = a.data()
            if isinstance(ic, str) and ic:
                a.setIcon(icon(ic))
        self._update_actions()
        self._update_tool_status()
        self.editors.retheme()
        self.project_tree.refresh()
        self._fit_target_combo()
        self.setWindowIcon(icon("app"))
        # Widgets that colour items in code (not through the style sheet) recolour themselves.
        for w in [*self.debug_views, self.analyzer, self.rtos_graphs, self.build_panel, self.output,
                  self.project_tree]:
            fn = getattr(w, "retheme", None)
            if fn:
                fn()
        self.start_page.refresh(self.settings.recent_projects, self._tool_pills())

    def _tool_pills(self) -> list[tuple[str, bool]]:
        tc = self.tc
        return [("GCC", bool(tc.gcc)), ("GDB", bool(tc.gdb)), ("Probe", bool(tc.openocd or tc.pyocd)),
                ("Simulator", bool(tc.renode or tc.qemu))]

    # ------------------------------------------------------------ simulator
    def start_simulator(self) -> None:
        """Debug the active target in the simulator, whatever its probe setting."""
        if self.session:
            self.stop_debug()
            return
        self._force_simulator = True
        self.start_build(False, then=lambda r: self._start_debug() if r.success else None)

    def install_simulators(self) -> None:
        """Open the download window (progress bars, speed, cancel)."""
        from forgem.ui.install_dialog import InstallDialog
        dlg = InstallDialog(self)
        dlg.installed.connect(self._simulators_installed)
        self.install_dialog = dlg
        dlg.exec()

    def _simulators_installed(self) -> None:
        self.tc = detect(self.settings)
        self._update_tool_status()
        self.start_page.refresh(self.settings.recent_projects, self._tool_pills())

    # ------------------------------------------------------- start page actions
    def new_freertos_example(self) -> None:
        """New Project wizard preset to the FreeRTOS example and the simulator."""
        dlg = NewProjectDialog(self.settings, self)
        dlg.name.setText("freertos_demo")
        dlg.example.setCurrentIndex(max(0, dlg.example.findData("freertos")))
        dlg.probe.setCurrentIndex(max(0, dlg.probe.findData("simulator")))
        self._run_new_project_dialog(dlg)

    def check_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Check every project in a folder", os.path.expanduser("~"))
        if not folder or self.check_worker:
            return
        self.docks["output"].raise_()
        self.output.write(f"Checking every project in {folder} (build + firmware checks)…", "info")
        w = CheckWorker(folder, self.tc, self.settings, False, self, many=True)
        w.line.connect(lambda k, t: self.output.write(t, k) if k in ("error", "info", "ok") else None)
        w.finishedCheck.connect(self._check_finished)
        self.check_worker = w
        w.start()

    def check_project(self, on_board: bool = False) -> None:
        """Tools › Check Project: clean-build every target in a temp folder and verify the firmware."""
        if not self.project or self.check_worker or self.session:
            return
        if self.settings.save_before_build:
            self.editors.save_all()
        self.save_project()
        self.tc = detect(self.settings)
        self.docks["output"].raise_()
        self.output.write(f"Checking {self.project.name}" + (" on the board" if on_board else "") + "…", "info")
        w = CheckWorker(self.project.path, self.tc, self.settings, on_board, self)
        w.line.connect(lambda k, t: self.output.write(t, k if k in ("error", "info", "ok") else "out")
                       if k != "out" else None)
        w.finishedCheck.connect(self._check_finished)
        self.check_worker = w
        self.a_check.setEnabled(False)
        self.a_check_board.setEnabled(False)
        w.start()

    def _check_finished(self, rep) -> None:
        from forgem.core import checker
        reps = rep if isinstance(rep, list) else [rep]
        rep = reps[0] if len(reps) == 1 else type("All", (), {"status": max(
            (r.status for r in reps), key=lambda s: {"pass": 0, "skip": 0, "warn": 1, "fail": 2}[s], default="fail")})()
        for line in checker.render_text(reps).splitlines():
            kind = "error" if "FAIL" in line else "warning" if "WARN" in line else "ok" if "PASS" in line else "info"
            self.output.write(line, kind)
        self.statusBar().showMessage(f"Project check: {rep.status.upper()}", 10000)
        self.check_worker = None
        self._update_actions()

    def show_pack_manager(self) -> None:
        dlg = PackManagerDialog(self.settings, self)
        dlg.exec()

    def show_toolchain(self) -> None:
        self.tc = detect(self.settings)
        self._update_tool_status()
        from forgem.core.toolchain import tool_version
        lines = [f"<tr><td><b>{n}</b></td><td>{p}</td><td>{tool_version(p) if p != 'not found' else ''}</td></tr>"
                 for n, p in self.tc.summary()]
        probs = "".join(f"<li>{p}</li>" for p in self.tc.problems)
        QMessageBox.information(self, "Toolchain status",
                                f"<table cellspacing=6>{''.join(lines)}</table>" + (f"<ul>{probs}</ul>" if probs else ""))

    def about(self) -> None:
        from forgem.ui.about import AboutDialog
        AboutDialog(self).exec()

    # =========================================================== lifecycle
    def closeEvent(self, event) -> None:  # noqa: N802
        transient.dismiss_all("window closed")
        self.intel.shutdown()
        self.live_hub.stop_all()
        if self.build_worker:
            self.build_worker.token.cancel()
            self.build_worker.wait(3000)
        if self.project:
            self._save_session()
        if self.editors.unsaved() and not self.editors.close_all():
            event.ignore()
            return
        if self.session:
            self.session.stop()
        if self.flash_proc:
            self.flash_proc.kill()
        # Window size/position and panel layout for next time (the start page hides the
        # panels, so keep the layout they had while a project was open).
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        layout = self._layout_state() if getattr(self, "_workspace_shown", False) \
            else getattr(self, "_last_layout", "")
        if layout:
            self.settings.window_state = layout
        self.settings.save()
        event.accept()
