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
Per-project working state (open files, breakpoints, watches, the Logic Analyzer
profile) is kept in ``<project folder>/.forgem/session.json`` through
:mod:`forgem.core.workspace`, so it never clutters the project file itself.
"""

from __future__ import annotations

import os
from collections import defaultdict

from PySide6.QtCore import QByteArray, QProcess, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QMainWindow, QMenu, QStackedWidget, QTabWidget, QToolBar, QWidget)

from forgem import APP_NAME
from forgem.core import builder, flasher, workspace
from forgem.core.project import Project, ProjectError
from forgem.core.settings import Settings
from forgem.core.templates import create_project
from forgem.core.health import COMPAT_TEXT, STATE_TEXT, HealthState
from forgem.core.toolchain import Toolchain, detect
from forgem.ui import message, themes, transient
from forgem.ui.debug_session import DebugSession
from forgem.ui.health_model import HealthModel, LatestLoad, ToolchainDiscovery
from forgem.ui.debug_views import CallStackView, MemoryView, PeripheralView, RegistersView, RtosView, WatchView
from forgem.ui.dialogs import NewProjectDialog, PackManagerDialog, ProjectOptionsDialog
from forgem.ui.editor import EditorTabs, read_source_text
from forgem.ui.icons import icon
from forgem.ui.panels import BuildPanel, DebugConsole, OutputPanel
from forgem.ui.project_tree import ProjectTree
from forgem.ui.search_panel import ProjectSearchPanel
from forgem.ui.start_page import StartPage


class BuildWorker(QThread):
    """Runs :func:`forgem.core.builder.run_plan` off the UI thread."""

    line = Signal(str, str)        # kind, text
    finishedBuild = Signal(object)  # BuildResult

    def __init__(self, project: Project, tc: Toolchain, rebuild: bool, jobs: int, parent=None,
                 clean_only: bool = False) -> None:
        super().__init__(parent)
        self.project, self.tc, self.rebuild, self.jobs = project, tc, rebuild, jobs
        self.token = builder.CancelToken()
        self.clean_only = clean_only
        self.clean_error = ""
        self.cleaned = []

    def run(self) -> None:
        if self.clean_only:
            try:
                self.cleaned = builder.clean(self.project)
            except (OSError, ValueError) as exc:
                self.clean_error = str(exc)
            return
        result = builder.build(self.project, self.tc, lambda k, t: self.line.emit(k, t),
                               rebuild=self.rebuild, jobs=self.jobs, token=self.token)
        self.finishedBuild.emit(result)


class CheckWorker(QThread):
    """Runs :func:`forgem.core.checker.check_project` off the UI thread."""

    line = Signal(str, str)        # kind, text
    finishedCheck = Signal(object)  # ProjectReport

    def __init__(self, project_path: str, tc: Toolchain, settings: Settings, on_board: bool, parent=None,
                 many: bool = False, simulate: bool = False, record: bool | None = False) -> None:
        super().__init__(parent)
        self.project_path, self.tc, self.settings, self.on_board = project_path, tc, settings, on_board
        self.many, self.simulate = many, simulate
        #: ``None``: this computer's recording setting for the project; ``False``: never record
        self.record = record

    def run(self) -> None:
        import tempfile

        from forgem.core import checker
        from forgem.core.workspace import RecordOverrides
        work = tempfile.mkdtemp(prefix="forgem-check-")
        emit = lambda k, t: self.line.emit(k, t)  # noqa: E731
        unrecorded = RecordOverrides(record=False)
        if self.many:
            reps = checker.check_many([self.project_path], self.tc, work, emit, settings=self.settings,
                                      simulate=self.simulate, record=unrecorded)
            self.finishedCheck.emit(reps)
            return
        record = RecordOverrides(record=self.record) if self.simulate else unrecorded
        rep = checker.check_project(self.project_path, self.tc, work, emit, on_board=self.on_board,
                                    settings=self.settings, simulate=self.simulate, record=record)
        self.finishedCheck.emit(rep)


#: Bump when the dock layout changes so an old saved layout is ignored.
LAYOUT_VERSION = 6
#: how long closing the window waits for a debug session to end before closing anyway
CLOSE_DEBUG_TIMEOUT_MS = 20000


def _load_workspace_session(request):
    project, fallback = request
    loaded = workspace.load_session(project)
    state = loaded.state
    notes = workspace.missing_files(project, state)
    paths = [project.abspath(path) for path in state.open_files or fallback]
    current = project.abspath(state.current) if state.current else ""
    files = {}
    for path in dict.fromkeys([*paths, current]):
        if not path or not os.path.isfile(path):
            continue
        try:
            files[path] = read_source_text(path)
        except OSError as exc:
            notes.append(workspace.Diagnostic("warning", project.relpath(path),
                                              f"could not restore editor text ({exc.strerror or exc})"))
    return loaded, notes, files, current


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__()
        self.settings = settings or Settings.load()
        self.health = HealthModel(self)
        self.health.changed.connect(self._health_changed)
        self.tc: Toolchain = Toolchain()
        #: False until the first discovery answer arrives: nothing may claim a tool is missing yet.
        self.tools_known = False
        self._tools_then = None
        self._tools_message = ""
        self.discovery = ToolchainDiscovery(self, lambda settings: detect(settings))
        self.discovery.found.connect(self._tools_found)
        self._detect_tools()
        self.project: Project | None = None
        self.session_loader = LatestLoad(self, _load_workspace_session, "forgem-workspace-load")
        self.session_loader.found.connect(self._apply_session)
        self.session_loader.failed.connect(self._session_failed)
        self._debug_after_restore = False
        self.build_worker: BuildWorker | None = None
        self.check_worker: CheckWorker | None = None
        self.records_dialog = None
        self.flash_proc: QProcess | None = None
        self.session: DebugSession | None = None
        # Closing the window during a debug session: unsaved files were resolved, the window
        # closes when the session ends, or the wait timed out (CLOSE_DEBUG_TIMEOUT_MS).
        self._close_confirmed = False
        self._close_after_debug = False
        self._close_forced = False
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
                                    self.settings.tab_width, self.settings.editor_zoom)
        from forgem.ui.editor import EditorOptions
        self.editors.set_options(EditorOptions.from_settings(self.settings))
        self.editors.set_word_wrap(self.settings.editor_word_wrap)
        self.editors.set_show_whitespace(self.settings.editor_show_whitespace)
        #: Interface size in use since startup (a new size needs a restart).
        self.running_ui_scale = self.settings.ui_scale
        self.editors.zoomChanged.connect(self._editor_zoom_changed)
        self.editors.project_provider = lambda: self.project
        from forgem.ui.breakpoint_manager import BreakpointManager
        from forgem.ui.breakpoint_panel import BreakpointsPanel
        self.breakpoint_manager = BreakpointManager(self)
        self.editors.set_breakpoint_manager(self.breakpoint_manager)
        self.breakpoint_panel = BreakpointsPanel(self.breakpoint_manager)
        self.breakpoint_panel.navigate.connect(lambda path, line: self.editors.open_file(path, line))
        self._breakpoints_save_timer = QTimer(self)
        self._breakpoints_save_timer.setSingleShot(True)
        self._breakpoints_save_timer.setInterval(150)
        self._breakpoints_save_timer.timeout.connect(self._save_session)
        self.breakpoint_manager.changed.connect(self._breakpoints_save_timer.start)
        self.start_page = StartPage(self)
        self.centre = QStackedWidget()
        self.centre.addWidget(self.start_page)
        self.centre.addWidget(self.editors)
        self.setCentralWidget(self.centre)

        # panels
        self.project_tree = ProjectTree()
        self.search_panel = ProjectSearchPanel(lambda: self.project, self.editors.editors,
                                               self.editors.current_editor)
        self.registers = RegistersView()
        self.output = OutputPanel()
        self.breakpoint_manager.error.connect(lambda text: self.output.write("Breakpoint: " + text, "error"))
        self.build_panel = BuildPanel()
        self.console = DebugConsole()
        self.watch = WatchView()
        self.stack = CallStackView()
        self.memory = MemoryView()
        self.peripherals = PeripheralView()
        self.rtos = RtosView()
        from forgem.ui.disassembly_view import DisassemblyView
        self.disassembly = DisassemblyView()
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
        self.rtos_tabs.setTabToolTip(1, "Sampled running-task observations and tick rate — not CPU utilization or a scheduling trace")
        self.debug_views = [self.registers, self.watch, self.stack, self.memory, self.peripherals, self.rtos,
                            self.disassembly]
        self.docks: dict[str, QDockWidget] = {}
        self._make_docks()
        self._make_actions()
        self._make_toolbars()
        self._make_menus()
        self._make_statusbar()
        from forgem.ui.tips import apply_action_tips, apply_dock_tips
        apply_action_tips(self)
        apply_dock_tips(self.docks)
        self.action_registry.refresh_metadata()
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
        ("left", [["project", "search"]]),
        ("bottom", [["build", "output", "console", "analyzer"]]),
        ("right", [["watch", "stack", "breakpoints", "rtos"], ["registers", "peripherals", "memory", "disassembly"]]),
    ]

    def _schedule_header_sync(self, *_args) -> None:
        if not getattr(self, "_header_sync_pending", False):
            self._header_sync_pending = True
            QTimer.singleShot(0, self, self._sync_dock_headers)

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
        self._dock("search", "Search", self.search_panel, L)
        self._dock("registers", "Registers", self.registers, R)
        self._dock("build", "Build", self.build_panel, B)
        self._dock("output", "Output", self.output, B)
        self._dock("console", "Debug Console", self.console, B)
        self._dock("analyzer", "Logic Analyzer", self.analyzer, B)
        self._dock("watch", "Watch", self.watch, R)
        self._dock("peripherals", "Peripherals", self.peripherals, R)
        self._dock("stack", "Call Stack", self.stack, R)
        self._dock("breakpoints", "Breakpoints", self.breakpoint_panel, R)
        self._dock("memory", "Memory", self.memory, R)
        self._dock("rtos", "RTOS", self.rtos_tabs, R)
        self._dock("disassembly", "Disassembly", self.disassembly, R)
        # Floor widths so the window manager's first resize can't squeeze the side panels.
        self.project_tree.setMinimumWidth(230)
        self.search_panel.setMinimumWidth(260)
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
        self.resizeDocks([d["watch"], d["registers"]], [440, 320], Qt.Vertical)   # variables, stack and RTOS lists get the room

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
        from forgem.ui.actions import ActionRegistry
        self.action_registry = ActionRegistry(self, self.settings.shortcuts)
        A = self._act
        ed = lambda name: (lambda: getattr(self.editors.current_editor(), name)() if self.editors.current_editor() else None)  # noqa: E731
        self.a_new = A("&New Project…", self.new_project, "Ctrl+Shift+N", "new")
        self.a_open = A("&Open Project…", self.open_project_dialog, "Ctrl+Shift+O", "open")
        self.a_import = A("&Import .uvprojx…", self.import_uvprojx, None, "import")
        self.a_open_file = A("Open &File…", self.open_file_dialog, QKeySequence.Open)
        self.a_new_file = A("New File…", self.new_file, "Ctrl+N", "new")
        self.a_close_file = self.editors.tab_commands["close"]
        self.a_close_others = self.editors.tab_commands["close_others"]
        self.a_close_all = self.editors.tab_commands["close_all"]
        self.a_close_saved = self.editors.tab_commands["close_saved"]
        self.a_close_left = self.editors.tab_commands["close_left"]
        self.a_close_right = self.editors.tab_commands["close_right"]
        self.a_reopen = self.editors.tab_commands["reopen"]
        self.a_next_tab = self.editors.tab_commands["next"]
        self.a_prev_tab = self.editors.tab_commands["previous"]
        self.a_copy_path = self.editors.tab_commands["copy_path"]
        self.a_copy_relative = self.editors.tab_commands["copy_relative"]
        self.a_reveal_file = self.editors.tab_commands["reveal"]
        self.a_open_dir = self.editors.tab_commands["open_directory"]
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
        self.a_find_next = A("Find &Next", self.editors.find_bar.find_next, "F3")
        self.a_find_prev = A("Find Previous", self.editors.find_bar.find_prev, "Shift+F3")
        self.a_find_in_files = A("Find in F&iles…", lambda: self.show_find_in_files(False),
                                 "Ctrl+Shift+F", "find")
        self.a_replace_in_files = A("Replace in Fi&les…", lambda: self.show_find_in_files(True),
                                    "Ctrl+Shift+H", "replace")
        self.a_goto = A("&Go to Line…", self.go_to_line, "Ctrl+G")
        self.a_complete = A("Code &Suggestions", ed("show_completions"), "Ctrl+Space")
        self.a_goto_def = A("Go to &Definition", self.editors.go_to_definition, "F12")
        self.a_go_back = A("Go &Back", self.editors.go_back, "Alt+Left")
        self.a_go_forward = A("Go Forward", self.editors.go_forward, "Alt+Right")
        self.a_complete.setShortcuts([QKeySequence("Ctrl+Space"), QKeySequence("Meta+Space")])
        self.a_comment = A("Toggle &Comment", ed("toggle_comment"), "Ctrl+/")
        self.a_duplicate = A("&Duplicate Line or Selection", ed("duplicate_line"), "Ctrl+D", "duplicate",
                             "Copy the current line (or the selection) right below it")
        self.a_line_up = A("Move Line &Up", ed("move_lines_up"), "Alt+Up", "line_up",
                           "Move the current line or selected lines up")
        self.a_line_down = A("Move Line Do&wn", ed("move_lines_down"), "Alt+Down", "line_down",
                             "Move the current line or selected lines down")
        self.a_delete_line = A("De&lete Line", ed("delete_lines"), "Ctrl+Shift+K", "delete_line",
                               "Delete the current line or selected lines")
        self.a_indent = A("&Indent Lines", ed("indent_lines"), "Ctrl+]", "indent",
                          "Indent the current lines (Tab also indents a multi-line selection)")
        self.a_outdent = A("&Outdent Lines", ed("outdent_lines"), "Ctrl+[", "outdent",
                           "Remove one indentation level (also Shift+Tab)")
        self.a_bracket = A("Go to &Matching Bracket", ed("go_to_matching_bracket"), "Ctrl+Shift+M", "bracket",
                           "Jump between a bracket and its partner")
        self.a_fold = A("&Fold", ed("fold_current"), "Ctrl+Alt+[", "chevron_right",
                        "Fold the block that starts on, or contains, the current line")
        self.a_unfold = A("&Unfold", ed("unfold_current"), "Ctrl+Alt+]", "chevron_down",
                          "Unfold the block at the current line")
        self.a_fold_all = A("Fold &All", ed("fold_all"), "Ctrl+K, Ctrl+0", "collapse_all",
                            "Fold every block in this file")
        self.a_unfold_all = A("U&nfold All", ed("unfold_all"), "Ctrl+K, Ctrl+J", "expand_all",
                              "Show every folded line again")
        self.a_cursor_above = A("Add Cursor &Above", ed("add_cursor_above"), "Alt+Shift+Up", "line_up",
                                "Add a caret on the line above; typing then edits every caret")
        self.a_cursor_above.setShortcuts([QKeySequence("Alt+Shift+Up"), QKeySequence("Ctrl+Alt+Up")])
        self.a_cursor_below = A("Add Cursor &Below", ed("add_cursor_below"), "Alt+Shift+Down", "line_down",
                                "Add a caret on the line below; typing then edits every caret")
        self.a_cursor_below.setShortcuts([QKeySequence("Alt+Shift+Down"), QKeySequence("Ctrl+Alt+Down")])
        self.a_next_occurrence = A("Add &Next Occurrence", ed("add_next_occurrence"), "Alt+J", "multi_cursor",
                                   "Select the word, then add a caret at each further occurrence")
        self.a_all_occurrences = A("Select All &Occurrences", ed("select_all_occurrences"),
                                   "Ctrl+Alt+Shift+J", "select_all",
                                   "A caret on every occurrence of the selection or word")
        self.a_word_wrap = A("&Word Wrap", self._set_word_wrap, "Alt+Z", "wrap",
                             "Wrap long lines at the editor width")
        self.a_word_wrap.setCheckable(True)
        self.a_word_wrap.setChecked(self.settings.editor_word_wrap)
        self.a_whitespace = A("Show &Whitespace", self._set_show_whitespace, None, "whitespace",
                              "Show spaces and tabs as faint marks")
        self.a_whitespace.setCheckable(True)
        self.a_whitespace.setChecked(self.settings.editor_show_whitespace)
        self.a_minimap = A("&Minimap", self._set_minimap, None, "panel_right",
                           "Show a miniature of the file beside the scroll bar")
        self.a_minimap.setCheckable(True)
        self.a_minimap.setChecked(self.settings.editor_minimap)
        self.a_zoom_in = A("Zoom &In", self.editors.zoom_in, "Ctrl++", "zoom_in",
                           "Increase the source editor font size")
        self.a_zoom_in.setShortcuts([QKeySequence("Ctrl++"), QKeySequence("Ctrl+=")])
        self.a_zoom_out = A("Zoom &Out", self.editors.zoom_out, "Ctrl+-", "zoom_out",
                            "Decrease the source editor font size")
        self.a_zoom_reset = A("&Reset Zoom", self.editors.reset_zoom, "Ctrl+0", "zoom_reset",
                              "Restore the configured editor font size")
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
        self.a_step_insn = A("Step Into I&nstruction", lambda: self.step_instruction(False), None, "step_instruction",
                             "Run one machine instruction (stepi)")
        self.a_next_insn = A("Step Over Instr&uction", lambda: self.step_instruction(True), None, "step_over",
                             "Run one machine instruction; a call runs to its return (nexti)")
        self.a_disassembly = A("&Disassembly", self.show_disassembly, None, "disassembly",
                               "The machine instructions around the program counter")
        self.a_reset_target = A("Reset &Target", lambda: self.session and self.session.reset(), None, "reset")
        self.a_toggle_bp = A("Toggle &Breakpoint", self.toggle_breakpoint_at_cursor, "F9", "breakpoint")
        self.a_clear_bps = self.breakpoint_panel.commands["remove_all"]
        self.a_enable_bp = A("Enable/Disable Breakpoint", self.enable_breakpoint_at_cursor, "Ctrl+F9", "breakpoint")
        self.a_bp_properties = A("Breakpoint Properties…", self.breakpoint_properties_at_cursor, None, "edit")
        self.a_run_to_cursor = A("Run to Cursor", self.run_to_cursor, "Ctrl+F10", "run")
        for key, action in self.breakpoint_panel.commands.items():
            setattr(self, "a_bp_" + key, action)
        self.a_settings = A("&Preferences…", lambda: self.show_settings(), "Ctrl+,", "settings")
        self.a_packs = A("Device &Packs…", self.show_pack_manager, None, "pack")
        self.a_theme = A("Switch &Light/Dark Theme", self.toggle_theme, "Ctrl+Alt+T")
        self.a_reset_layout = A("&Reset Layout to Default", self.reset_layout, None, "layout_reset",
                                "Put every panel back where it starts: places, sizes, tab groups. "
                                "Open files, the project and settings are not changed.")
        self.a_tools = A("&Tool Manager…", self.open_tool_manager, None, "tools")
        self.a_install_sim = A("&Simulator Manager…", self.install_simulators, None, "simulate")
        self.a_rtos = A("&RTOS Tasks", lambda: (self.docks["rtos"].show(), self.docks["rtos"].raise_(),
                                                 self.rtos.refresh()), None, "rtos", "FreeRTOS tasks and tick")
        self.a_analyzer = A("&Logic Analyzer", self.show_analyzer, "Ctrl+Shift+L", "analyzer")
        self.a_rtos_live = A("RTOS &Live Graphs", self.show_rtos_graphs, None, "rtos")
        self.a_check = A("&Check Project", lambda: self.check_project(False), None, "build",
                         "Build every target from scratch and verify the firmware")
        self.a_check_board = A("Check Project on &Board", lambda: self.check_project(True), None, "download",
                               "Also program the board and debug-run to main")
        self.a_check_sim = A("Check Project in Si&mulator", lambda: self.check_project(False, simulate=True), None,
                             "simulate", "Build every target, run it in the simulator and check it; the run is "
                                         "recorded when recording is on for this project on this computer")
        self.a_records = A("Session &Records…", self.show_records, None, "history",
                           "Reopen, check, pin and delete this project's session records")
        self.a_about = A("&About ForgeM", self.about, None, "app")
        self.a_commands = A("Command Palette…", self.show_commands, "Ctrl+Shift+P", "command")
        self.a_shortcuts = A("Keyboard Shortcuts…", self.show_shortcuts, "Ctrl+Alt+K", "keyboard")
        self.a_help = A("Getting Started", lambda: self.show_help("getting-started"), "F1", "doc_start")
        self.a_guide = A("User Guide", lambda: self.show_help("user-guide"), None, "help")
        self.a_debug_help = A("Debugging Guide", lambda: self.show_help("debugging"), None, "bug")
        self.a_logic_help = A("Logic Analyzer Guide", lambda: self.show_help("logic-analyzer"), None, "analyzer")
        self.a_rtos_help = A("FreeRTOS Guide", lambda: self.show_help("freertos"), None, "rtos")
        self.a_troubleshoot = A("Troubleshooting", lambda: self.show_help("troubleshooting"), None,
                                "doc_troubleshoot")
        self.a_release_notes = A("Release Notes", lambda: self.show_help("release-notes"), None, "doc_releases")
        self.a_licenses = A("License and Third-Party Notices", lambda: self.show_help("licenses"), None,
                            "doc_legal")
        self.a_issue = A("Report an Issue…", self.report_issue, None, "report")
        self.a_analysis = A("Firmware Memory Analysis…", self.show_analysis, "Ctrl+Alt+M", "analysis")
        self.a_capabilities = A("Target Capabilities", self.show_capabilities, None, "chip")
        groups = {
            "File": ("file", "workspace", {
                "new": "new", "new_file": "new", "open": "open", "import": "import", "open_file": "open",
                "save": "save", "save_all": "save_all", "close": "project", "close_file": "close_file",
                "close_others": "close_all", "close_saved": "close_file", "close_all": "close_all",
                "close_left": "back", "close_right": "forward", "reopen": "refresh",
                "copy_path": "copy", "copy_relative": "copy", "reveal_file": "project",
                "open_dir": "folder", "quit": "quit"}),
            "Edit": ("edit", "workspace", {
                "undo": "undo", "redo": "redo", "cut": "cut", "copy": "copy", "paste": "paste",
                "find": "find", "replace": "replace", "find_next": "find_next", "find_prev": "find_prev",
                "find_in_files": "find", "replace_in_files": "replace", "next_tab": "chevron_right",
                "prev_tab": "chevron_left",
                "goto": "goto", "complete": "suggest", "goto_def": "target", "go_back": "back",
                "go_forward": "forward", "comment": "comment", "duplicate": "duplicate",
                "line_up": "line_up", "line_down": "line_down", "delete_line": "delete_line",
                "indent": "indent", "outdent": "outdent", "bracket": "bracket",
                "fold": "chevron_right", "unfold": "chevron_down", "fold_all": "collapse_all",
                "unfold_all": "expand_all", "cursor_above": "line_up", "cursor_below": "line_down",
                "next_occurrence": "multi_cursor", "all_occurrences": "select_all"}),
            "Project": ("project", "getting-started", {
                "add_files": "new", "add_group": "folder", "options": "settings", "add_target": "chip",
                "makefile": "export", "capabilities": "chip"}),
            "Build": ("build", "memory-analysis", {
                "build": "build", "rebuild": "rebuild", "clean": "clean", "stop_build": "stop",
                "download": "download", "erase": "clean", "reset_board": "reset", "analysis": "analysis"}),
            "Debug": ("debug", "debugging", {
                "debug": "debug", "simulate": "simulate", "run": "run", "halt": "halt",
                "step_over": "step_over", "step_into": "step_into", "step_out": "step_out",
                "step_insn": "step_instruction", "next_insn": "step_over", "disassembly": "disassembly",
                "reset_target": "reset", "toggle_bp": "breakpoint", "clear_bps": "clear",
                "enable_bp": "breakpoint", "bp_properties": "edit", "run_to_cursor": "run",
                "bp_add": "plus", "bp_edit": "edit", "bp_remove": "clear",
                "bp_enable_all": "check", "bp_disable_all": "halt", "bp_navigate": "goto", "bp_copy": "copy",
                "rtos": "rtos", "analyzer": "analyzer", "rtos_live": "rtos"}),
            "View": ("view", "workspace", {
                "theme": "settings", "reset_layout": "layout_reset", "commands": "command",
                "zoom_in": "zoom_in", "zoom_out": "zoom_out", "zoom_reset": "zoom_reset",
                "word_wrap": "wrap", "whitespace": "whitespace", "minimap": "panel_right"}),
            "Tools": ("tools", "getting-started", {
                "settings": "settings", "packs": "pack", "tools": "tools", "install_sim": "simulate",
                "check": "ok", "check_board": "download", "check_sim": "simulate", "records": "history",
                "shortcuts": "keyboard"}),
            "Help": ("help", "getting-started", {
                "help": "doc_start", "guide": "help", "debug_help": "bug", "logic_help": "analyzer",
                "rtos_help": "rtos", "troubleshoot": "doc_troubleshoot", "release_notes": "doc_releases",
                "licenses": "doc_legal", "issue": "report", "about": "app"}),
        }
        editor_scoped = {"duplicate", "line_up", "line_down", "delete_line", "indent", "outdent", "bracket",
                         "fold", "unfold", "fold_all", "unfold_all", "cursor_above", "cursor_below",
                         "next_occurrence", "all_occurrences"}
        topic_overrides = {"tools.settings": "preferences", "tools.tools": "tools", "tools.install_sim": "tools",
                           "tools.shortcuts": "shortcuts", "view.theme": "appearance",
                           "tools.check_sim": "session-records", "tools.records": "session-records"}
        for category, (prefix, documentation, entries) in groups.items():
            for attribute, icon_name in entries.items():
                action = getattr(self, "a_" + attribute)
                topic = ("breakpoints" if prefix == "debug" and (
                    attribute.startswith("bp_") or attribute in ("toggle_bp", "clear_bps", "enable_bp", "run_to_cursor"))
                    else topic_overrides.get(prefix + "." + attribute, documentation))
                self.action_registry.register(prefix + "." + attribute, action, category, icon_name, topic,
                                      "engineering" if category in ("Build", "Debug") else "neutral",
                                      editor_scoped=category == "Edit" and attribute in editor_scoped)
        self.editors.action_registry = self.action_registry
        self.action_registry.apply_overrides()
        self.project_actions = [self.a_save_all, self.a_close, self.a_add_files, self.a_add_group, self.a_options,
                                self.a_add_target, self.a_makefile, self.a_build, self.a_rebuild, self.a_clean,
                                self.a_download, self.a_erase, self.a_reset_board, self.a_debug,
                                self.a_check, self.a_check_board, self.a_check_sim, self.a_records,
                                self.a_simulate]
        self.exec_actions = [self.a_run, self.a_halt, self.a_step_over, self.a_step_into, self.a_step_out,
                             self.a_reset_target]

    def _make_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_new, self.a_open, self.a_import, None, self.a_new_file, self.a_open_file,
                  self.a_save, self.a_save_all, None, self.a_close_file, self.a_close_others,
                  self.a_close_all, self.a_close_saved, self.a_close_left, self.a_close_right,
                  self.a_reopen, None, self.a_copy_path, self.a_copy_relative, self.a_reveal_file,
                  self.a_open_dir, None):
            m.addAction(a) if a else m.addSeparator()
        self.recent_menu = m.addMenu("Recent Projects")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        m.addSeparator()
        m.addAction(self.a_close)
        m.addAction(self.a_quit)
        m = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_cut, self.a_copy, self.a_paste, None, self.a_find,
                  self.a_replace, self.a_find_next, self.a_find_prev, None, self.a_find_in_files,
                  self.a_replace_in_files, None, self.a_next_tab, self.a_prev_tab, None, self.a_goto, None,
                  self.a_complete, self.a_goto_def, self.a_go_back, self.a_go_forward, self.a_bracket, None,
                  self.a_comment, self.a_duplicate, self.a_line_up, self.a_line_down, self.a_delete_line,
                  self.a_indent, self.a_outdent):
            m.addAction(a) if a else m.addSeparator()
        folding = m.addMenu("Fol&ding")
        folding.addActions([self.a_fold, self.a_unfold])
        folding.addSeparator()
        folding.addActions([self.a_fold_all, self.a_unfold_all])
        carets = m.addMenu("&Multiple Cursors")
        carets.addActions([self.a_cursor_above, self.a_cursor_below])
        carets.addSeparator()
        carets.addActions([self.a_next_occurrence, self.a_all_occurrences])
        m = mb.addMenu("&Project")
        for a in (self.a_add_files, self.a_add_group, None, self.a_options, self.a_add_target,
                  self.a_capabilities, None, self.a_makefile):
            m.addAction(a) if a else m.addSeparator()
        m = mb.addMenu("&Build")
        for a in (self.a_build, self.a_rebuild, self.a_clean, self.a_stop_build, None, self.a_download,
                  self.a_erase, self.a_reset_board, None, self.a_analysis):
            m.addAction(a) if a else m.addSeparator()
        m = mb.addMenu("&Debug")
        for a in (self.a_debug, self.a_simulate, None, self.a_analyzer, self.a_rtos, self.a_rtos_live, None,
                  self.a_run, self.a_halt, self.a_step_over, self.a_step_into, self.a_step_out,
                  self.a_step_insn, self.a_next_insn, self.a_disassembly, None,
                  self.a_reset_target, self.a_run_to_cursor, None, self.a_toggle_bp, self.a_enable_bp,
                  self.a_bp_properties, self.a_bp_add, self.a_bp_enable_all, self.a_bp_disable_all, self.a_clear_bps):
            m.addAction(a) if a else m.addSeparator()
        self.view_menu = vm = mb.addMenu("&View")
        sections = [("Workspace", ["project", "search"]), ("Output", ["build", "output", "console"]),
                    ("Debugging", ["registers", "watch", "stack", "breakpoints", "memory", "disassembly", "peripherals", "rtos",
                                   "analyzer"])]
        from forgem.ui.widgets import menu_section
        vm.addAction(self.a_commands)
        for title, keys in sections:
            menu_section(vm, title)
            for k in keys:
                action = self.docks[k].toggleViewAction()
                action.setToolTip(f"Show or hide the {self.docks[k].windowTitle()} panel. "
                                  "A checkmark means it is open; if it is tabbed behind another "
                                  "panel, choosing it brings it to the front.")
                self.action_registry.register("view.panel." + k, action, "Panels", "dock")
                action.triggered.connect(lambda checked, key=k: self._after_panel_toggle(key, checked))
                vm.addAction(action)
            if title == "Workspace":
                tb_action = self.toolbar.toggleViewAction()
                tb_action.setText("Tool Bar")
                self.action_registry.register("view.toolbar", tb_action, "Panels", "dock")
                vm.addAction(tb_action)
        menu_section(vm, "Appearance")
        vm.addAction(self.a_theme)
        menu_section(vm, "Editor Zoom")
        vm.addAction(self.a_zoom_in)
        vm.addAction(self.a_zoom_out)
        vm.addAction(self.a_zoom_reset)
        menu_section(vm, "Editor")
        vm.addAction(self.a_word_wrap)
        vm.addAction(self.a_whitespace)
        vm.addAction(self.a_minimap)
        menu_section(vm, "Layout")
        vm.addAction(self.a_reset_layout)
        from forgem.ui.widgets import ensure_menu_check
        vm.aboutToShow.connect(self._prepare_view_menu)
        for menu in mb.findChildren(QMenu):
            menu.aboutToShow.connect(lambda menu=menu: self._prepare_menu(menu))
        m = mb.addMenu("&Tools")
        m.addAction(self.a_settings)
        m.addAction(self.a_shortcuts)
        m.addSeparator()
        m.addAction(self.a_tools)
        m.addAction(self.a_install_sim)
        m.addAction(self.a_packs)
        m.addSeparator()
        m.addAction(self.a_check)
        m.addAction(self.a_check_board)
        m.addAction(self.a_check_sim)
        m.addSeparator()
        m.addAction(self.a_records)
        m = mb.addMenu("&Help")
        for action in (self.a_help, self.a_guide, self.a_debug_help, self.a_logic_help, self.a_rtos_help, None,
                       self.a_shortcuts, self.a_troubleshoot, self.a_release_notes, None,
                       self.a_issue, self.a_licenses, self.a_about):
            m.addAction(action) if action else m.addSeparator()
        self.action_registry.apply_overrides()

    def _make_toolbars(self) -> None:
        """One 40 px tool bar in groups, left to right:

        files (New, Open, Save) | build (Build, Rebuild All, Clean) | Flash |
        Start Debug, Simulate | execution control as one segmented strip | ... | Target

        Build, Flash and Start Debug keep a short label next to the icon; Start Debug is the
        bar's one primary action (a soft green surface).  Everything else is icon-only with
        a tooltip naming the action and its shortcut.  Important actions carry a semantic hue
        (icon colour, and a hover tinted with it: property ``hue``); files and Clean stay
        neutral.  The execution strip (Run, Halt, the steps, Reset) is grey until a debug
        session is running."""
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
        hues = {self.a_build: "build", self.a_rebuild: "build", self.a_download: "flash", self.a_debug: "debug",
                self.a_simulate: "sim"}
        for i, group in enumerate(groups):
            if i:
                tb.addSeparator()
            for a, labelled in group:
                tb.addAction(a)
                btn = tb.widgetForAction(a)
                btn.setCursor(Qt.PointingHandCursor)
                if a in hues:
                    btn.setProperty("hue", hues[a])
                if labelled:
                    btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                    btn.setProperty("labelled", True)
        tb.widgetForAction(self.a_debug).setProperty("primary", True)
        tb.addSeparator()
        # execution control: one segmented strip that reads as a single instrument
        strip = QFrame()
        strip.setObjectName("execStrip")
        strip_lay = QHBoxLayout(strip)
        strip_lay.setContentsMargins(*([SPACE["xxs"]] * 4))
        strip_lay.setSpacing(1)
        self.exec_buttons = []
        for a in self.exec_actions:
            b = QToolButton()
            b.setDefaultAction(a)
            b.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.TabFocus)
            b.setProperty("hue", {self.a_run: "run", self.a_halt: "pause"}.get(a, ""))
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
        rlay.setSpacing(SPACE["xxs"])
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

    def _detect_tools(self) -> None:
        """Look for the tools again on a worker thread; :meth:`_tools_found` takes the answer.

        Discovery reads only the filesystem, but a slow or unreachable folder on ``PATH`` must
        not freeze the window, so nothing here waits for it."""
        self.discovery.request(self.settings)

    def _with_tools(self, label: str, action) -> None:
        """Run ``action`` once the tools have been found again with the current settings.

        Only the newest request runs: asking for another action while the tools are being found
        replaces the earlier one. The action is dropped if the project changes or the window
        closes meanwhile."""
        project = self.project

        def run() -> None:
            if self.project is project and not self.discovery.closed:
                action()
        self._tools_then = run
        self._tools_message = f"Finding tools for {label}…"
        self.statusBar().showMessage(self._tools_message)
        self._detect_tools()

    def _tools_found(self, tc: Toolchain) -> None:
        first = not self.tools_known
        gcc_changed = tc.gcc != self.tc.gcc
        self.tc, self.tools_known = tc, True
        self.health.refresh_toolchain(tc)
        if first:
            for p in tc.problems:
                self.output.write(p, "warning")
        self._update_tool_status()
        if getattr(self, "start_page", None) is not None:
            self.start_page.set_tools(self._tool_pills())
        if gcc_changed and self.project:
            self._reindex()
        then, self._tools_then = self._tools_then, None
        if self._tools_message and self.statusBar().currentMessage() == self._tools_message:
            self.statusBar().clearMessage()
        self._tools_message = ""
        if then is not None:
            then()

    def _health_changed(self, _tool_id: str) -> None:
        if getattr(self, "st_tools", None) is not None:
            self._update_tool_status()

    def _tool_problem(self, tool_id: str) -> bool:
        found = self.health.health(tool_id)
        return found is not None and found.state in (HealthState.INCOMPATIBLE, HealthState.PROBE_FAILED,
                                                     HealthState.UNRESPONSIVE)

    def _update_tool_status(self) -> None:
        if getattr(self, "st_tools", None) is None:
            return
        t = themes.current()

        if not self.tools_known:
            self.st_tools.setText(f"<span style='color:{t.muted_text}'>○ Finding tools…</span>")
            self.st_tools.setToolTip("Looking for GCC, GDB, the probe tools and the simulators "
                                     "(files only; no program is run)")
            return

        def item(name: str, ok: bool, problem: bool = False) -> str:
            colour = t.warning if problem else (t.success if ok else t.muted_text)
            mark = f"<span style='color:{colour}'>●</span>"
            return f"{mark} <span style='color:{t.dim_text if ok else t.muted_text}'>{name}</span>"

        probe = "OpenOCD" if self.tc.openocd else ("pyOCD" if self.tc.pyocd else "Probe")
        probe_id = "openocd" if self.tc.openocd else "pyocd"
        sim = "Simulator" if (self.tc.renode or self.tc.qemu) else ""
        parts = [item("GCC", bool(self.tc.gcc), self._tool_problem("arm-gcc")),
                 item("GDB", bool(self.tc.gdb), self._tool_problem("gdb")),
                 item(probe, bool(self.tc.openocd or self.tc.pyocd), self._tool_problem(probe_id))]
        if sim:
            engines = [tool_id for tool_id in ("renode", "qemu") if getattr(self.tc, tool_id)]
            parts.append(item(sim, True, all(self._tool_problem(tool_id) for tool_id in engines)))
        self.st_tools.setText("&nbsp;&nbsp;".join(parts))
        lines = []
        for name, path in self.tc.summary():
            lines.append(f"{name}: {path}")
        for tool_id, found in sorted(self.health.results.items()):
            if found.path:
                version = f" {found.version_text}" if found.version_text else ""
                compat = f" · {COMPAT_TEXT[found.compat]}" if found.usable else ""
                lines.append(f"{tool_id}{version}: {STATE_TEXT[found.state]}{compat}")
        self.st_tools.setToolTip("\n".join(lines))

    def _update_evaluator(self) -> None:
        """While the target is halted, hovering a variable shows its value (asked from GDB)."""
        s = self.session
        if s is not None and s.state == "stopped" and getattr(s, "mi", None) is not None:
            if getattr(self, "_evaluator_session", None) is not s:
                def evaluate(expr, cb, s=s):
                    if self.session is not s or s.state != "stopped":
                        return                              # the session moved on: no request
                    s.mi.evaluate(expr, lambda rec: cb(None if rec.is_error else rec.results.get("value")))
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
            "stopping": ("Stopping…", t.info),
            "ended": ("Session ended", t.muted_text), "error": ("Debug error", t.error),
        }.get(state, (state.capitalize(), t.dim_text))
        self.st_debug.setText(f"<span style='color:{color}'>●</span>&nbsp; {text}")
        self.st_debug.setToolTip("Debugger: " + text)
        btn = self.toolbar.widgetForAction(self.a_debug) if hasattr(self, "toolbar") else None
        if btn is not None:
            active = state in ("starting", "running", "stopped", "stopping")
            if bool(btn.property("state") == "active") != active:
                btn.setProperty("state", "active" if active else "")
                btn.style().unpolish(btn)
                btn.style().polish(btn)

    def _connect(self) -> None:
        self.editors.currentFileChanged.connect(self._update_edit_actions)
        self.editors.editingStateChanged.connect(self._update_edit_actions)
        QApplication.clipboard().dataChanged.connect(self._update_edit_actions)
        self.editors.watchRequested.connect(self.add_watch)
        self.editors.plotRequested.connect(self.plot_expression)
        self.editors.memoryRequested.connect(self.inspect_memory)
        self.editors.revealRequested.connect(self.reveal_file_in_project)
        self.watch.plotRequested.connect(self.plot_expression)
        self.watch.memoryRequested.connect(self.inspect_memory)
        self.registers.watchRequested.connect(self.add_watch)
        self.registers.memoryRequested.connect(self.inspect_memory)
        self.peripherals.plotRequested.connect(self.plot_expression)
        self.memory.plotRequested.connect(self.plot_expression)
        self.analyzer.helpRequested.connect(lambda: self.show_help("logic-analyzer"))
        self.search_panel.locationActivated.connect(self._jump_to)
        self.search_panel.filesChanged.connect(self._search_files_changed)
        self.search_panel.helpRequested.connect(lambda: self.show_help("find-replace"))
        self.analyzer.configurationChanged.connect(lambda: setattr(self, "_pending_visualization", None))
        self.peripherals.helpRequested.connect(lambda: self.show_help("peripherals"))
        self.rtos.helpRequested.connect(lambda: self.show_help("freertos"))
        self.rtos.memoryRequested.connect(self.inspect_memory)
        self.project_tree.openFileRequested.connect(lambda p: self.editors.open_file(p))
        self.project_tree.projectChanged.connect(self.save_project)
        self.project_tree.targetChanged.connect(lambda _n: self._project_loaded_ui())
        self.project_tree.optionsRequested.connect(self.project_options)
        self.build_panel.locationActivated.connect(self._jump_to)
        self.editors.cursorMoved.connect(self._show_cursor_position)
        self.editors.cursorMoved.connect(self._update_edit_actions)
        self.editors.breakpointToggled.connect(self._breakpoint_toggled)
        self.breakpoint_manager.changed.connect(self._update_edit_actions)
        self.stack.frameSelected.connect(self._frame_selected)
        self.disassembly.sourceRequested.connect(lambda path, line: self.editors.open_file(path, line))
        self.disassembly.memoryRequested.connect(self.inspect_memory)
        self.disassembly.stepRequested.connect(self.step_instruction)
        self.watch.elf_provider = self.live_hub.elf
        self.console.commandEntered.connect(self._console_command)
        self.peripherals.svdLoaded.connect(self._svd_loaded)
        self.peripherals.svd_loader.found.connect(self._retry_visualization)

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
        state = self.session.state if self.session else "none"
        stopping = state == "stopping"
        for a in self.project_actions:
            a.setEnabled(has and not building and not flashing)
        self.a_stop_build.setEnabled(building and not self.build_worker.clean_only)
        self.a_debug.setEnabled(has and not building and not flashing and not stopping)
        self.a_debug.setText("Stop &Debugging" if debugging else "Start &Debugging")
        self.a_debug.setIcon(icon("stop" if debugging else "debug"))
        self.a_debug.setIconText("Stop Debug" if debugging else "Start Debug")
        self.a_run.setEnabled(state == "stopped")
        self.a_halt.setEnabled(state == "running")
        for a in (self.a_step_over, self.a_step_into, self.a_step_out, self.a_step_insn, self.a_next_insn):
            a.setEnabled(state == "stopped")
        self.a_reset_target.setEnabled(state in ("stopped", "running"))
        self.a_run_to_cursor.setEnabled(self.breakpoint_manager.can_run_to and self.editors.current_editor() is not None)
        if hasattr(self, "toolbar_target"):
            self.toolbar_target.setVisible(has)
            self.project_tree.target_combo.setEnabled(has and not building and not debugging)
        for a in (self.a_build, self.a_rebuild, self.a_download, self.a_check, self.a_check_board, self.a_check_sim):
            if debugging:
                a.setEnabled(False)
        if self.check_worker is not None:
            self.a_check.setEnabled(False)
            self.a_check_board.setEnabled(False)
            self.a_check_sim.setEnabled(False)
        if self.project:
            t = self.project.target()
            self.st_target.setText(f"{self.project.name} › {t.name}")
            self.st_device.setText(t.device or t.cpu)
            self.st_device.setToolTip(f"Target device: {t.device or '—'} ({t.cpu})")
        else:
            self.st_target.setText("No project")
            self.st_device.setText("")
        self._set_debug_state(state)
        self._update_edit_actions()
        self.a_analysis.setEnabled(has and not building)
        self.a_capabilities.setEnabled(has)
        for command in self.action_registry.commands.values():
            action = command.action
            if action.property("capabilityBaseTip") is not None:
                action.setToolTip(action.property("capabilityBaseTip"))
                action.setStatusTip(action.property("capabilityBaseTip"))
            if not action.isEnabled():
                reason = ("Open a project first." if not has and command.category in ("Project", "Build", "Debug")
                          else "Stop the active operation, or halt the target when inspecting runtime data.")
                action.setProperty("unavailableReason", reason)
        if stopping:
            self.a_debug.setProperty("unavailableReason",
                                     "The debug session is stopping; it can be started again once it has ended.")
        if self.session:
            from forgem.engines.contracts import Capability
            for action, capability in (
                (self.a_run, Capability.EXECUTION), (self.a_halt, Capability.EXECUTION),
                (self.a_step_over, Capability.EXECUTION), (self.a_step_into, Capability.EXECUTION),
                (self.a_step_out, Capability.EXECUTION), (self.a_step_insn, Capability.EXECUTION),
                (self.a_next_insn, Capability.EXECUTION), (self.a_reset_target, Capability.RESET),
            ):
                status = self.session.capability_status(capability)
                base_tip = action.property("capabilityBaseTip")
                if base_tip is None:
                    base_tip = action.toolTip()
                    action.setProperty("capabilityBaseTip", base_tip)
                if not status.available:
                    action.setEnabled(False)
                    action.setProperty("unavailableReason", status.reason)
                    action.setStatusTip(status.reason)
                    action.setToolTip(f"{base_tip}\n{status.reason}")
                else:
                    if action.isEnabled():
                        action.setProperty("unavailableReason", "")
                    action.setToolTip(base_tip)
                    action.setStatusTip(base_tip)

    def _update_edit_actions(self, *_args) -> None:
        editor = self.editors.current_editor()
        breakpoint = (self.breakpoint_manager.at(editor.path, editor.cursor_line_col()[0]) if editor else None)
        self.a_enable_bp.setEnabled(breakpoint is not None)
        self.a_bp_properties.setEnabled(breakpoint is not None)
        self.a_run_to_cursor.setEnabled(bool(editor and self.breakpoint_manager.can_run_to))
        if not self.project:
            self.centre.setCurrentWidget(self.editors if editor else self.start_page)
        document = editor.document() if editor else None
        for action in (self.a_save, self.a_close_file, self.a_cut, self.a_copy, self.a_paste, self.a_find,
                       self.a_replace, self.a_find_next, self.a_find_prev, self.a_goto, self.a_complete,
                       self.a_goto_def, self.a_comment, self.a_toggle_bp, self.a_duplicate, self.a_line_up,
                       self.a_line_down, self.a_delete_line, self.a_indent, self.a_outdent, self.a_bracket,
                       self.a_fold, self.a_unfold, self.a_fold_all, self.a_unfold_all, self.a_cursor_above,
                       self.a_cursor_below, self.a_next_occurrence, self.a_all_occurrences):
            action.setEnabled(editor is not None)
            action.setProperty("unavailableReason", "Open a source file first.")
        self.a_undo.setEnabled(bool(document and document.isUndoAvailable()))
        self.a_redo.setEnabled(bool(document and document.isRedoAvailable()))
        self.a_copy.setEnabled(bool(editor and editor.textCursor().hasSelection()))
        self.a_cut.setEnabled(self.a_copy.isEnabled() and not editor.isReadOnly() if editor else False)
        self.a_paste.setEnabled(bool(editor and editor.canPaste() and not editor.isReadOnly()))
        self.a_close_all.setEnabled(bool(self.editors.tabs.count()))
        self.a_save_all.setEnabled(bool(self.editors.tabs.count()))
        can_search = self.project is not None or bool(self.editors.tabs.count())
        self.a_find_in_files.setEnabled(can_search)
        self.a_replace_in_files.setEnabled(can_search)
        self.a_find_in_files.setProperty("unavailableReason", "Open a project or a source file first.")
        self.a_replace_in_files.setProperty("unavailableReason", "Open a project or a source file first.")
        self.a_go_back.setEnabled(bool(self.editors.history))
        self.a_go_forward.setEnabled(bool(self.editors.forward_history))

    def new_file(self) -> None:
        if self.project:
            self.project_tree.new_file()
            return
        path, _ = QFileDialog.getSaveFileName(self, "New source file",
                                             self.project.directory if self.project else "", "All files (*)")
        if not path:
            return
        try:
            with open(path, "x", encoding="utf-8"):
                pass
        except FileExistsError:
            pass
        except OSError as exc:
            message.error(self, "Could not create the file", str(exc))
            return
        self.editors.open_file(path)
        self.centre.setCurrentWidget(self.editors)

    def add_watch(self, expression: str) -> None:
        self.watch.expr_edit.setText(expression)
        self.watch._add_from_edit()
        self.docks["watch"].show()
        self.docks["watch"].raise_()

    def plot_expression(self, expression: str) -> None:
        self.show_analyzer()
        self.analyzer.entry.setText(expression)
        self.analyzer.add_from_entry()

    def inspect_memory(self, expression: str) -> None:
        self.docks["memory"].show()
        self.docks["memory"].raise_()
        self.memory.show_address(expression)

    def show_commands(self) -> None:
        from forgem.ui.actions import CommandPalette
        dialog = CommandPalette(self.action_registry, self)
        dialog.exec()
        dialog.deleteLater()

    def show_find_in_files(self, replace: bool = False) -> None:
        self.docks["search"].show()
        self.docks["search"].raise_()
        self.search_panel.open(replace)

    def reveal_file_in_project(self, path: str) -> None:
        from forgem.ui.project_tree import ROLE_KIND, ROLE_VALUE
        project = self.project
        if project is None:
            return
        relative = project.relpath(path)
        self.docks["project"].show()
        self.docks["project"].raise_()
        tree = self.project_tree.tree
        for i in range(tree.topLevelItemCount()):
            root = tree.topLevelItem(i)
            for j in range(root.childCount()):
                group = root.child(j)
                for k in range(group.childCount()):
                    item = group.child(k)
                    if item.data(0, ROLE_KIND) == "file" and item.data(0, ROLE_VALUE) == relative:
                        tree.setCurrentItem(item)
                        tree.scrollToItem(item)
                        return

    def _search_files_changed(self, paths: list[str]) -> None:
        for path in paths:
            editor = self.editors.editor_for(path)
            if editor is not None:
                self.intel.update_text(path, editor.toPlainText())
        self.project_tree.refresh()

    def show_shortcuts(self) -> None:
        """Help › Keyboard Shortcuts: the keymap page of Preferences."""
        self.show_settings("keymap")

    def show_help(self, page: str = "getting-started") -> None:
        from forgem.ui.help import HelpCenter
        from shiboken6 import isValid
        if not hasattr(self, "help_window") or not isValid(self.help_window):
            self.help_window = HelpCenter(self)
        self.help_window.follow_modal(self)
        self.help_window.open_page(page)
        self.help_window.show()
        self.help_window.raise_()
        self.help_window.activateWindow()

    def report_issue(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from forgem.ui.about import SOURCE_URL
        QDesktopServices.openUrl(QUrl(SOURCE_URL + "/issues"))

    def show_analysis(self) -> None:
        from forgem.ui.firmware_analysis import FirmwareAnalysisDialog
        if self.project:
            dialog = FirmwareAnalysisDialog(self.project, self)
            dialog.exec()
            dialog.deleteLater()

    def show_capabilities(self) -> None:
        if not self.tools_known:
            self._with_tools("Target Capabilities", self.show_capabilities)
            return
        from forgem.ui.capabilities import CapabilityDialog
        dialog = CapabilityDialog(self.project, self.tc, self.live_hub, self)
        dialog.exec()
        dialog.deleteLater()

    def _jump_to(self, file: str, line: int, col: int = 0) -> None:
        if file and os.path.isfile(file):
            self.editors.open_file(file, line, col)

    # ============================================================= projects
    def new_project(self) -> None:
        self._run_new_project_dialog(NewProjectDialog(self.settings, self))

    def _run_new_project_dialog(self, dlg) -> None:
        try:
            if dlg.exec() != NewProjectDialog.Accepted:
                return
            device = dlg.device.currentData()
            proj = create_project(dlg.project_dir, dlg.name.text().strip(), device,
                                  probe=dlg.probe.currentData(), interface_cfg=dlg.interface.currentText(),
                                  with_release=dlg.release.isChecked(), example=dlg.example.currentData(),
                                  board=dlg.selected_board, device_snapshot=dlg.devices[device])
        except (OSError, ValueError) as exc:
            message.error(self, "Could not create the project", str(exc), window_title="New project")
            return
        finally:
            dlg.catalog_loader.close()
            dlg.deleteLater()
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
            message.error(self, "Could not open the project", str(exc), path, window_title="Open project")
            return False
        self.settings.add_recent(path)
        self.settings.save()
        self._restore_session()
        self._project_loaded_ui()
        self.output.write(f"Opened project {path}", "info")
        for note in self.project.notes:
            if note.startswith("WARNING"):
                self.output.write(note, "warning")
        return True

    def _project_loaded_ui(self) -> None:
        p = self.project
        self.intel.set_project(p, self.tc.gcc if p else "")
        self.project_tree.set_project(p)
        self.search_panel.set_project(p)
        self.centre.setCurrentWidget(self.editors if p else self.start_page)
        self._show_workspace(p is not None)
        self.setWindowTitle(f"{p.name} — {APP_NAME}" if p else APP_NAME)
        if p:
            self.live_hub.set_context(p, p.target())
            svd = p.target().debug.svd_file
            self.peripherals.load_svd(p.abspath(svd) if svd else "")
        else:
            self.live_hub.set_context(None)
            self.peripherals.load_svd("")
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
                else:
                    # The panels were hidden when the window first showed, so the default sizes
                    # applied then were lost: apply them now that the panels are on screen.
                    QTimer.singleShot(0, self._apply_dock_sizes)
            self._schedule_header_sync()

    def _layout_state(self) -> str:
        return bytes(self.saveState(LAYOUT_VERSION).toBase64()).decode()

    def close_project(self) -> bool:
        transient.dismiss_all("project closed")
        self.search_panel.cancel()
        if not self.project:
            return True
        self._save_session()
        if not self.editors.close_all():
            return False
        self.session_loader.cancel()
        self._debug_after_restore = False
        if self.session:
            self.stop_debug()
        self.editors.clear_breakpoints()
        self.editors.set_diagnostics({})
        self.project = None
        self._session_load = None
        for signal in list(self.analyzer.signals):
            self.analyzer.remove_signal(signal.label)
        self._pending_visualization = None
        self.build_panel.start("No build yet", "")
        self.project_tree.set_project(None)
        self.start_page.refresh(self.settings.recent_projects, self._tool_pills())
        if hasattr(self, "help_window"):
            from shiboken6 import isValid
            if isValid(self.help_window):
                self.help_window.set_dark(themes.current().dark)
        self._project_loaded_ui()
        return True

    def save_project(self) -> None:
        if self.project:
            try:
                self.project.save()
            except OSError as exc:
                message.error(self, "Could not save the project", str(exc.strerror or exc), self.project.path,
                              window_title="Save project")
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
            message.error(self, "Could not import the project", str(exc), path, window_title="Import")
            return
        self.open_project(result.project.path)
        msg = (f"{len(result.project.all_files())} files and {len(result.project.targets)} target(s) were "
               f"imported into {result.project.path}")
        detail = ""
        if result.warnings:
            detail = "Please review:\n• " + "\n• ".join(result.warnings[:12])
            if len(result.warnings) > 12:
                detail += f"\n… and {len(result.warnings) - 12} more (see the Output panel)"
        message.ask(self, "warning" if result.warnings else "success", "Project imported", msg, detail,
                    buttons=(message.Button("ok", "OK", "primary"),), window_title="Import finished")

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
        from forgem.core import trust
        was_trusted = trust.is_trusted(self.project, self.settings.trusted_projects)
        if dlg.exec() == ProjectOptionsDialog.Accepted:
            dlg.apply()
            self.save_project()
            if was_trusted:              # what the user typed here is theirs; an untrusted project stays so
                trust.trust(self.project, self.settings.trusted_projects)
                self.settings.save()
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
                message.warning(self, "Could not add the target", str(exc), window_title="Add target")
                return
            self.project.active_target = name.strip()
            self.save_project()
            self._project_loaded_ui()

    def generate_makefile(self) -> None:
        if not self.project:
            return
        if not self.tools_known:
            self._with_tools("the Makefile", self.generate_makefile)
            return
        default = os.path.join(self.project.directory, "Makefile")
        path, _ = QFileDialog.getSaveFileName(self, "Save Makefile", default)
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(builder.generate_makefile(self.project, self.tc))
            self.output.write(f"Makefile written to {path}", "ok")

    # ---------------------------------------------------------- session file
    def _session_path(self) -> str:
        return str(workspace.session_path(self.project)) if self.project else ""

    def _save_session(self) -> None:
        if not self.project or self.session_loader.pending:
            return
        loaded = getattr(self, "_session_load", None)
        if loaded is not None and not loaded.writable:
            return                                  # reported once when the project opened
        state = workspace.WorkspaceState(
            open_files=[self.project.relpath(e.path) for e in self.editors.editors()],
            current=self.project.relpath(self.editors.current_editor().path) if self.editors.current_editor() else "",
            breakpoints=[[self.project.relpath(p), ln] for p, ln in self.editors.all_breakpoints()],
            breakpoint_config=self.breakpoint_manager.save(self.project.directory),
            watches=list(self.watch.watches),
            memory_address=self.memory.addr_edit.text(),
            visualization=getattr(self, "_pending_visualization", None) or self.analyzer.profile(),
            extra=dict(loaded.state.extra) if loaded is not None else {})
        try:
            workspace.save_session(self.project, state)
            self._session_save_error = ""
        except workspace.WorkspaceError as exc:
            if str(exc) != getattr(self, "_session_save_error", ""):
                self._session_save_error = str(exc)
                self.output.write(str(exc), "warning")
                self.statusBar().showMessage("Workspace state not saved; see Output", 8000)

    def _restore_session(self) -> None:
        self._session_load = None
        self._session_save_error = ""
        p = self.project
        fallback = [path for path in p.all_files() if path.endswith(("main.c", "main.cpp"))][:1]
        self._session_initial_watch = list(self.watch.watches)
        self._session_initial_memory = self.memory.addr_edit.text()
        self._session_initial_profile = self.analyzer.profile()
        self.session_loader.request((p, fallback))

    def _session_failed(self, error: Exception) -> None:
        self._session_load = workspace.SessionLoad(workspace.WorkspaceState(), "unreadable", self._session_path())
        self.output.write(f"Workspace state could not be loaded: {error}", "warning")
        self._session_restore_finished()

    def _apply_session(self, result) -> None:
        loaded, notes, files, current_path = result
        p = self.project
        self._session_load = loaded
        state = loaded.state
        for note in [*loaded.diagnostics, *notes]:
            self.output.write(note.message if note.subject == "session" else f"{note.subject}: {note.message}",
                              "info" if note.level == "info" else "warning")
        if not self.session:
            self.breakpoint_manager.restore(state.breakpoint_config, p.directory, state.breakpoints, keep_current=True)
        if self.watch.watches == self._session_initial_watch:
            self.watch.set_watches(state.watches)
        self._pending_visualization = None
        if state.visualization and self.analyzer.profile() == self._session_initial_profile:
            try:
                self.analyzer.load_profile(state.visualization)
            except (ValueError, TypeError) as exc:
                self._pending_visualization = state.visualization
                self.output.write("Saved visualization is waiting for compatible symbols. "
                                  "Build the active target, then open Logic Analyzer. " + str(exc), "warning")
        if state.memory_address and self.memory.addr_edit.text() == self._session_initial_memory:
            self.memory.addr_edit.setText(state.memory_address)
        active = self.editors.current_editor()
        for path, text in files.items():
            self.editors.open_file(path, text=text)
        if active is not None:
            self.editors.tabs.setCurrentWidget(active)
        elif current_path in files:
            self.editors.open_file(current_path, text=files[current_path])
        self._session_restore_finished()

    def _session_restore_finished(self) -> None:
        self._update_actions()
        if self._debug_after_restore:
            self._debug_after_restore = False
            self._start_debug_now()

    # ================================================================ build
    @staticmethod
    def _trust_html(found, limit: int = 6) -> str:
        """The findings as a list: the value in code style, where it is, and why it matters."""
        from html import escape
        dim = themes.current().dim_text
        rows = [f'<p style="margin:0 0 8px 0"><code>{escape(f.value)}</code>'
                f'&nbsp;&nbsp;<span style="color:{dim}">{escape(f.where)}</span><br>{escape(f.reason)}</p>'
                for f in found[:limit]]
        if len(found) > limit:
            rows.append(f'<p style="margin:0 0 8px 0">and {len(found) - limit} more</p>')
        return "".join(rows)

    def ensure_trusted(self, action: str, project=None) -> bool:
        """Ask before a tool runs code that the project supplies (see forgem.core.trust)."""
        from forgem.core import trust
        project = project or self.project
        if project is None:
            return False
        found = trust.findings(project)
        if trust.is_trusted(project, self.settings.trusted_projects, found):
            return True
        choice = message.ask(
            self, "warning", f"Trust “{project.name}”?",
            f"{action} would make a tool run code that comes from this project, not from ForgeM or "
            "your toolchain. Continue only if you know where the project came from.",
            self._trust_html(found) + "<p style=\"margin:0\">ForgeM asks again if these settings change.</p>",
            (message.Button("cancel", "Cancel"), message.Button("trust", "Trust and Continue", "primary")),
            default="cancel", escape="cancel", window_title="Workspace trust", rich=True)
        if choice != "trust":
            self.statusBar().showMessage(f"{action} cancelled: the project is not trusted", 8000)
            return False
        trust.trust(project, self.settings.trusted_projects, found)
        self.settings.save()
        return True

    def _ensure_folder_trusted(self, folder: str) -> bool:
        """One question for every untrusted project in ``folder``; the answer covers this run only."""
        import tempfile
        from forgem.core import checker, trust
        risky: list[tuple[str, list]] = []
        with tempfile.TemporaryDirectory(prefix="forgem-trust-") as work:
            for i, path in enumerate(checker.find_projects([folder])):
                try:
                    project = checker.prepare(path, os.path.join(work, str(i)))[0]
                except Exception:        # noqa: BLE001 - the check itself reports unreadable projects
                    continue
                found = trust.findings(project)
                if path.endswith(".forgem") and trust.is_trusted(project, self.settings.trusted_projects, found):
                    continue
                if found:
                    risky.append((os.path.relpath(path, folder), found))
        if not risky:
            return True
        from html import escape
        lines = []
        for name, found in risky[:6]:
            lines.append(f'<p style="margin:0 0 4px 0"><b>{escape(name)}</b></p>' + self._trust_html(found, 3))
        if len(risky) > 6:
            lines.append(f"<p style=\"margin:0\">and {len(risky) - 6} more projects</p>")
        choice = message.ask(
            self, "warning", "Some projects run their own code",
            f"Checking builds every project. In {len(risky)} of them, building or testing would make a tool "
            "run code that comes from the project. Continue only if you trust where they came from.",
            "".join(lines),
            (message.Button("cancel", "Cancel"), message.Button("trust", "Check Anyway", "primary")),
            default="cancel", escape="cancel", window_title="Workspace trust", rich=True)
        return choice == "trust"

    def start_build(self, rebuild: bool = False, then=None) -> None:
        if not self.project or self.build_worker:
            return
        if not self.ensure_trusted("Building"):
            return
        if self.settings.save_before_build:
            self.editors.save_all()
            if self.editors.unsaved():          # a file could not be saved: don't build stale sources
                self.statusBar().showMessage("Build cancelled - a file could not be saved", 6000)
                return
        self._with_tools("the build", lambda: self._start_build_now(rebuild, then))

    def _start_build_now(self, rebuild: bool, then) -> None:
        if not self.project or self.build_worker:
            return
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
        if not self.project or self.build_worker:
            return
        self.build_panel.start("Clean", self.project.directory)
        self.build_worker = BuildWorker(self.project, self.tc, False, 1, self, clean_only=True)
        self.build_worker.finished.connect(self._clean_finished)
        self.build_worker.start()
        self._update_actions()
        self.docks["build"].raise_()

    def _clean_finished(self) -> None:
        worker, self.build_worker = self.build_worker, None
        if worker.clean_error:
            self.build_panel.append("error", worker.clean_error)
            self.build_panel.set_summary("Clean failed — see the diagnostic above", False)
        else:
            self.build_panel.append("info", "Removed generated files in " + ", ".join(worker.cleaned)
                                    if worker.cleaned else "Nothing to remove (already clean)")
            self.build_panel.set_summary("Generated build artifacts cleaned", True)
        worker.deleteLater()
        self._update_actions()

    # ================================================================ flash
    def download(self) -> None:
        """Build (incrementally), then program the board if the build succeeded."""
        self.start_build(False, then=lambda r: self.run_probe_tool("flash") if r.success else None)

    def run_probe_tool(self, what: str) -> None:
        if not self.project or self.flash_proc:
            return
        if not self.ensure_trusted({"flash": "Downloading", "erase": "Erasing the chip"}.get(what, "Resetting")):
            return
        label = {"flash": "the download", "erase": "the chip erase"}.get(what, "the board reset")
        self._with_tools(label, lambda: self._run_probe_tool_now(what))

    def _run_probe_tool_now(self, what: str) -> None:
        if not self.project or self.flash_proc:
            return
        t = self.project.target()
        try:
            if what == "flash":
                argv = flasher.flash_command(self.project, self.tc, t, self.settings)
            elif what == "erase":
                if not message.confirm(self, "Erase the whole chip?",
                                       f"Every byte of {t.device or 'the target'}'s flash will be erased, "
                                       "including the program on it.", "This cannot be undone.",
                                       action="Erase Chip", destructive=True, window_title="Erase chip"):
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
        if not self.ensure_trusted("Debugging"):
            return
        self._with_tools("debugging", self._start_debug_now)

    def _start_debug_now(self) -> None:
        if not self.project or self.session:
            return
        if self.session_loader.pending:
            self._debug_after_restore = True
            self.statusBar().showMessage("Loading saved breakpoints before debugging…", 6000)
            return
        target = self.project.target()
        if getattr(self, "_force_simulator", False):
            import copy
            target = copy.deepcopy(target)           # this session only; the project keeps its probe
            target.debug.probe = "simulator"
            target.debug.attach = False              # the simulator is started and owned by ForgeM
        self._force_simulator = False
        s = DebugSession(self.project, target, self.tc, self.settings, self)
        s.message.connect(self.output.write)
        s.consoleText.connect(self.console.write)
        s.serialText.connect(lambda _uart, text: self.console.write_raw(text))
        # A session that has been replaced or has ended must not drive the window any more.
        s.stateChanged.connect(lambda state, s=s: self._debug_state(state) if self.session is s else None)
        s.stopped.connect(lambda results, s=s: self._debug_stopped(results) if self.session is s else None)
        s.ended.connect(lambda s=s: self._debug_ended() if self.session is s else None)
        s.channelsReady.connect(lambda s=s, target=target: self._debug_channels_ready(s, target))
        self.session = s
        self.breakpoint_manager.attach(s)
        for v in self.debug_views:
            v.set_session(s)
        self.docks["output"].raise_()
        if not s.start([]):
            self._debug_ended()
        self._update_actions()

    def _debug_channels_ready(self, s: DebugSession, target) -> None:
        """The session planned its server: it now knows its memory side channel."""
        if self.session is s:
            self.live_hub.set_session(s, self.project, target)
            self._fill_analyzer_completer()

    def stop_debug(self) -> None:
        """Ask the session to stop; it ends asynchronously (``ended``)."""
        if self.session:
            self.session.stop()

    def _debug_state(self, state: str) -> None:
        self.live_hub.set_session_state(state)
        for view in self.debug_views:
            view.execution_state_changed(state)
        if state in ("running", "stopping"):
            self.editors.clear_exec_location()
        if state == "running":
            self.statusBar().showMessage("Running · inspectors show cached values from the last halt")
        elif state == "stopping":
            self.statusBar().showMessage("Stopping the debug session…")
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
        self.watch.set_frame(frame, force=True)
        self.disassembly.set_frame(frame, 0)
        for v in self.debug_views:
            if v not in (self.watch, self.disassembly):
                v.refresh()
        self._update_actions()

    def show_analyzer(self) -> None:
        self.docks["analyzer"].show()
        self.docks["analyzer"].raise_()
        self.analyzer.entry.setFocus()
        if not self._retry_visualization():
            self.analyzer._say("Saved signals need compatible ELF/SVD symbols. Build first, then reopen this panel.")

    def _retry_visualization(self) -> bool:
        if getattr(self, "_pending_visualization", None):
            try:
                self.analyzer.load_profile(self._pending_visualization)
            except (ValueError, TypeError):
                return False
            self._pending_visualization = None
        return True

    def show_disassembly(self) -> None:
        self.docks["disassembly"].show()
        self.docks["disassembly"].raise_()

    def step_instruction(self, over: bool = False) -> None:
        if self.session:
            self.session.step_instruction(over)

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
        self.breakpoint_manager.detach()
        self.live_hub.set_session(None, self.project, self.project.target() if self.project else None)
        self.editors.clear_exec_location()
        for v in self.debug_views:
            v.set_session(None)
        if self.session:
            self.session.deleteLater()
        self.session = None
        self.output.write("Debug session ended.", "info")
        self.statusBar().showMessage("Debug session ended.", 5000)
        self._update_actions()
        if self._close_after_debug:
            QTimer.singleShot(0, self.close)

    def _breakpoint_toggled(self, path: str, line: int, on: bool) -> None:
        self._save_session()
        self._update_edit_actions()

    def toggle_breakpoint_at_cursor(self) -> None:
        ed = self.editors.current_editor()
        if ed:
            ed.toggle_breakpoint(ed.cursor_line_col()[0])

    def clear_breakpoints(self) -> None:
        self.breakpoint_manager.clear()

    def enable_breakpoint_at_cursor(self) -> None:
        editor = self.editors.current_editor()
        spec = self.breakpoint_manager.at(editor.path, editor.cursor_line_col()[0]) if editor else None
        if spec:
            self.breakpoint_manager.edit(spec.id, enabled=not spec.enabled)

    def breakpoint_properties_at_cursor(self) -> None:
        from forgem.ui.breakpoint_panel import edit_properties
        editor = self.editors.current_editor()
        spec = self.breakpoint_manager.at(editor.path, editor.cursor_line_col()[0]) if editor else None
        if spec:
            edit_properties(self, self.breakpoint_manager, spec)

    def run_to_cursor(self) -> None:
        editor = self.editors.current_editor()
        if editor:
            self.breakpoint_manager.run_to(editor.path, editor.cursor_line_col()[0])

    def _frame_selected(self, level: int, file: str, line: int, frame: dict | None = None) -> None:
        if self.session and self.session.state == "stopped":
            self.watch.set_frame(frame or {"level": level, "file": file, "line": line})
            self.disassembly.set_frame(frame or {}, level)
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

    def show_settings(self, page: str | None = None) -> None:
        """Tools › Preferences (Ctrl+,), optionally opened on one category."""
        from forgem.ui.preferences import PreferencesDialog
        dlg = PreferencesDialog(self.settings, self, registry=self.action_registry,
                                actions={"tools": self.open_tool_manager, "simulators": self.install_simulators,
                                         "packs": self.show_pack_manager},
                                running_scale=self.running_ui_scale)
        dlg.applied.connect(self.apply_preferences)
        if page:
            dlg.show_category(page)
        dlg.exec()
        dlg.deleteLater()

    def apply_preferences(self, new: Settings) -> None:
        """Use the values Preferences applied.  Only preference keys and shortcuts are
        taken, so the window layout and recent projects saved meanwhile are kept."""
        from forgem.ui.editor import EditorOptions
        from forgem.ui.preferences import PREF_KEYS
        old = self.settings.copy()
        for key in PREF_KEYS:
            setattr(self.settings, key, getattr(new, key))
        self.settings.shortcuts = self.action_registry.apply_keymap(new.shortcuts)
        self.settings.validated()
        self.settings.save()
        self._detect_tools()
        s = self.settings
        self.editors.apply_settings(s.editor_font_family, s.editor_font_size, s.tab_width, s.editor_zoom)
        self.editors.set_options(EditorOptions.from_settings(s))
        self.a_minimap.setChecked(s.editor_minimap)
        if s.editor_word_wrap != old.editor_word_wrap:
            self.a_word_wrap.setChecked(s.editor_word_wrap)
            self.editors.set_word_wrap(s.editor_word_wrap)
        if s.editor_show_whitespace != old.editor_show_whitespace:
            self.a_whitespace.setChecked(s.editor_show_whitespace)
            self.editors.set_show_whitespace(s.editor_show_whitespace)
        if s.theme != old.theme:
            self.apply_theme(s.theme)
        if s.ui_scale != self.running_ui_scale:
            self.statusBar().showMessage(f"Interface size {s.ui_scale}% is used the next time ForgeM starts.", 10000)

    def toggle_theme(self) -> None:
        """Ctrl+Alt+T: switch between dark and light (an explicit choice, no longer "system")."""
        self.settings.theme = "light" if themes.current().dark else "dark"
        self.settings.save()
        self.apply_theme(self.settings.theme)

    def _system_scheme_changed(self, *_a) -> None:
        if self.settings.theme == "system":
            self.apply_theme("system")

    def apply_theme(self, name: str) -> None:
        from forgem.ui.widgets import ensure_menu_check
        themes.apply_theme(QApplication.instance(), name)
        for a in self.findChildren(QAction):
            ic = a.data()
            if isinstance(ic, str) and ic:
                a.setIcon(icon(ic))
            ensure_menu_check(a)
        self._update_actions()
        self._update_tool_status()
        self.editors.retheme()
        self.project_tree.refresh()
        self._fit_target_combo()
        self.setWindowIcon(icon("app"))
        # Widgets that colour items in code (not through the style sheet) recolour themselves.
        for w in [*self.debug_views, self.breakpoint_panel, self.analyzer, self.rtos_graphs, self.build_panel, self.output,
                  self.project_tree]:
            fn = getattr(w, "retheme", None)
            if fn:
                fn()
        self.start_page.refresh(self.settings.recent_projects, self._tool_pills())

    def _after_panel_toggle(self, key: str, checked: bool) -> None:
        """Every View-menu panel click has a visible effect.

        A dock tabbed behind another one counts as visible, so showing it again would
        otherwise change nothing on screen.  Showing always raises it; the status bar names
        the new state so the result is never ambiguous.
        """
        dock = self.docks[key]
        if checked:
            dock.show()
            dock.raise_()
        self._schedule_header_sync()
        self.statusBar().showMessage(f"{dock.windowTitle()} panel {'shown' if checked else 'hidden'}", 2500)

    def _prepare_view_menu(self) -> None:
        """Keep the checkmarks truthful even if an action became checkable after registration."""
        self._prepare_menu(self.view_menu)
        for dock in self.docks.values():
            action = dock.toggleViewAction()
            if action.isChecked() != dock.isVisible():
                action.setChecked(dock.isVisible())

    def _prepare_menu(self, menu: QMenu) -> None:
        from forgem.ui.widgets import ensure_menu_check
        for action in menu.actions():
            ensure_menu_check(action)
            if action.menu() is not None:
                self._prepare_menu(action.menu())

    def _editor_zoom_changed(self, percent: int, effective_size: int) -> None:
        self.settings.editor_zoom = percent
        self.settings.save()
        self.statusBar().showMessage(f"Editor zoom: {percent}% · {effective_size} pt", 2500)

    def _set_word_wrap(self, on: bool) -> None:
        self.editors.set_word_wrap(on)
        self.settings.editor_word_wrap = bool(on)
        self.settings.save()

    def _set_show_whitespace(self, on: bool) -> None:
        self.editors.set_show_whitespace(on)
        self.settings.editor_show_whitespace = bool(on)
        self.settings.save()

    def _set_minimap(self, on: bool) -> None:
        from forgem.ui.editor import EditorOptions
        self.settings.editor_minimap = bool(on)
        self.editors.set_options(EditorOptions.from_settings(self.settings))
        self.settings.save()

    def _tool_pills(self) -> list[tuple[str, bool | None]]:
        """(name, found) for the start page; ``None`` while the tools are still being found."""
        tc = self.tc
        if not self.tools_known:
            return [(name, None) for name in ("GCC", "GDB", "Probe", "Simulator")]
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
        """Tools › Simulator Manager: the Tool Manager limited to Renode and QEMU."""
        from forgem.ui.tool_manager import simulator_manager
        self._run_tool_manager(simulator_manager(self.settings, self))

    def open_tool_manager(self) -> None:
        """Tools › Tool Manager: every program ForgeM drives, with state-aware actions."""
        from forgem.ui.tool_manager import ToolManagerDialog
        self._run_tool_manager(ToolManagerDialog(self.settings, self))

    def _run_tool_manager(self, dlg) -> None:
        dlg.toolsChanged.connect(self._simulators_installed)
        self.install_dialog = dlg
        dlg.exec()
        dlg.deleteLater()
        self.install_dialog = None
        self._simulators_installed()

    show_toolchain = open_tool_manager

    def _simulators_installed(self) -> None:
        self._detect_tools()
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
        if not self._ensure_folder_trusted(folder):
            return
        self._with_tools("the folder check", lambda: self._check_folder_now(folder))

    def _check_folder_now(self, folder: str) -> None:
        if self.check_worker:
            return
        self.docks["output"].raise_()
        self.output.write(f"Checking every project in {folder} (build + firmware checks)…", "info")
        w = CheckWorker(folder, self.tc, self.settings, False, self, many=True)
        w.line.connect(lambda k, t: self.output.write(t, k) if k in ("error", "warning", "info", "ok") else None)
        w.finishedCheck.connect(self._check_finished)
        self.check_worker = w
        w.start()

    def check_project(self, on_board: bool = False, simulate: bool = False, record: bool | None = None) -> None:
        """Tools › Check Project: clean-build every target in a temp folder and verify the firmware.

        ``simulate`` (Check Project in Simulator) also runs each target in the simulator; the run
        is recorded when this computer's setting for the project says so (``record=None``), never
        with ``record=False`` (Run Without Recording)."""
        if not self.project or self.check_worker or self.session:
            return
        if not self.ensure_trusted("Checking the project"):
            return
        if self.settings.save_before_build:
            self.editors.save_all()
        self.save_project()
        self._with_tools("the project check", lambda: self._check_project_now(on_board, simulate, record))

    def _check_project_now(self, on_board: bool, simulate: bool = False, record: bool | None = None) -> None:
        if not self.project or self.check_worker or self.session:
            return
        self.docks["output"].raise_()
        where = " on the board" if on_board else " in the simulator" if simulate else ""
        unrecorded = " without recording" if simulate and record is False else ""
        self.output.write(f"Checking {self.project.name}{where}{unrecorded}…", "info")
        w = CheckWorker(self.project.path, self.tc, self.settings, on_board, self, simulate=simulate,
                        record=record if simulate else False)
        w.line.connect(lambda k, t: self.output.write(t, "info" if k == "notice" else k if k in (
            "error", "warning", "info", "ok") else "out") if k != "out" else None)
        w.finishedCheck.connect(self._check_finished)
        self.check_worker = w
        self.a_check.setEnabled(False)
        self.a_check_board.setEnabled(False)
        self.a_check_sim.setEnabled(False)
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
        worker, self.check_worker = self.check_worker, None
        self._update_actions()
        if worker is not None and worker.simulate and not worker.many:
            self._after_simulated_check(reps, worker.record)

    def _after_simulated_check(self, reps, record) -> None:
        """Point at the new records, or offer Run Without Recording when recording was refused (Q2)."""
        targets = [t for r in reps for t in getattr(r, "targets", [])]
        recorded = [t.record_id for t in targets if t.record_id]
        if recorded:
            self.output.write(f"Session record{'s' if len(recorded) > 1 else ''} {', '.join(recorded)}: "
                              "Tools › Session Records reopens and checks them.", "info")
        refused = [t for t in targets if t.record_refused]
        if not refused or record is False:
            return
        reasons = [c.detail for t in refused for c in t.checks if c.name == "Session record"]
        from forgem.ui.message import Button, ask
        choice = ask(self, "warning", "Recording was refused, so the check did not run",
                     reasons[0] if reasons else "This run cannot be recorded.",
                     "Pinned records are never deleted automatically. You can run the check without a record, "
                     "or open Session Records to unpin or delete records first.",
                     (Button("records", "Session Records…"), Button("cancel", "Cancel"),
                      Button("run", "Run Without Recording", "primary")),
                     default="run", escape="cancel", window_title="Check Project in Simulator")
        if choice == "run":
            self.check_project(False, simulate=True, record=False)
        elif choice == "records":
            self.show_records()

    def show_records(self, select: str = "") -> None:
        """Tools › Session Records: the open project's records (ADR 0011)."""
        if not self.project:
            return
        from forgem.ui.records_view import RecordsDialog
        dialog = RecordsDialog(self.project.path, self, select=select)
        self.records_dialog = dialog
        try:
            dialog.exec()
        finally:
            self.records_dialog = None
            dialog.deleteLater()

    def show_pack_manager(self) -> None:
        dlg = PackManagerDialog(self.settings, self)
        dlg.exec()

    def about(self) -> None:
        from forgem.ui.about import AboutDialog
        dialog = AboutDialog(self)
        dialog.exec()
        dialog.deleteLater()

    # =========================================================== lifecycle
    def closeEvent(self, event) -> None:  # noqa: N802
        if self.build_worker is not None and self.build_worker.clean_only:
            self.statusBar().showMessage("Clean is finishing. Close the window after it completes.", 5000)
            event.ignore()
            return
        transient.dismiss_all("window closed")
        # Ask about unsaved files first: Cancel must leave everything running as it was.
        if not self._close_confirmed:
            if self.project:
                self._save_session()
            if self.editors.unsaved() and not self.editors.resolve_unsaved(self.editors.unsaved()):
                event.ignore()
                return
        if self.session is not None and not self._close_forced:
            # Stop the debug session without freezing the window; close once it has ended.
            self._close_confirmed = True
            if not self._close_after_debug:
                self._close_after_debug = True
                self.stop_debug()
                self.statusBar().showMessage("Stopping the debug session before closing…")
                QTimer.singleShot(CLOSE_DEBUG_TIMEOUT_MS, self._force_close)
            event.ignore()
            return
        self.intel.shutdown()
        self.analyzer.cancel_export(closing=True)
        self.live_hub.stop_all()
        self.discovery.close()
        self.session_loader.close()
        self.peripherals.svd_loader.close()
        self._tools_then = None
        self.health.close()
        if self.build_worker:
            self.build_worker.token.cancel()
            self.build_worker.wait(3000)
        if self.session:
            # Detached: it ends in the background (non-daemon cleanup thread) and no longer signals the window.
            session, self.session = self.session, None
            session.abandon()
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

    def _force_close(self) -> None:
        """The debug session did not end in time: close anyway (its cleanup thread still finishes)."""
        if not self._close_after_debug or self.session is None:
            return
        self._close_forced = True
        self.output.write(f"The debug session did not end within {CLOSE_DEBUG_TIMEOUT_MS // 1000} s; "
                          "closing anyway while its GDB server is stopped in the background.", "warning")
        self.close()
