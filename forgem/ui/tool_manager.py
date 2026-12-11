"""Tool Manager: find, verify, install, update and remove the programs ForgeM drives.

The model is :mod:`forgem.core.tools` (registry, discovery, ownership, install plans and
the lifecycle state machine).  This module only presents it:

* one row per tool showing what it is for, whether it is required, its status chip, version,
  who owns it and where it lives;
* one primary action derived from the state (``tools.primary_action``): an installed tool
  is never offered an ordinary *Install*; reinstalling is an explicit More-menu choice;
* a progress bar only while work is under way, in the same slot as the detail line, so a row
  does not grow or jump when an installation starts;
* installing always shows the plan first (method, location, size, privileges).  System
  packages go through the package manager with the desktop's own authorization prompt
  (``pkexec``); ForgeM never stores a password, never adds repositories and never removes
  anything it did not install.

The *Simulator Manager* is the same dialog limited to the Simulators category.
"""

from __future__ import annotations

import atexit
import os
import shutil
import threading

from PySide6.QtCore import QSize, QThread, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMenu, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from forgem.core import health as hs
from forgem.core import tools
from forgem.core.settings import Settings
from forgem.core.toolchain import SOURCE_TEXT
from forgem.core.tools import Requirement, ToolState, ToolStatus
from forgem.ui import message
from forgem.ui.design import SPACE
from forgem.ui.icons import icon
from forgem.ui.widgets import ElidedLabel, StateButton, StatusChip, icon_button, set_state

#: Status chip (kind, word) for each idle state.  Busy states use the stage word.
CHIP = {
    ToolState.INSTALLED: ("installed", "Installed"),
    ToolState.SUCCEEDED: ("installed", "Installed"),
    ToolState.UPDATE_AVAILABLE: ("update", "Update available"),
    ToolState.NOT_DETECTED: ("not_installed", "Not installed"),
    ToolState.REPAIR_REQUIRED: ("repair", "Repair required"),
    ToolState.MISSING_DEPENDENCY: ("warning", "Incomplete"),
    ToolState.INCOMPATIBLE: ("incompatible", "Incompatible"),
    ToolState.FAILED: ("failed", "Failed"),
    ToolState.CANCELLED: ("cancelled", "Cancelled"),
}
BUSY_WORD = {
    ToolState.DETECTING: "Detecting…", ToolState.DOWNLOADING: "Downloading…", ToolState.VERIFYING: "Verifying…",
    ToolState.EXTRACTING: "Unpacking…", ToolState.INSTALLING: "Installing…", ToolState.CANCELLING: "Cancelling…",
    ToolState.REMOVING: "Removing…",
}
REQUIREMENT_TEXT = {Requirement.REQUIRED: "Required", Requirement.RECOMMENDED: "Recommended",
                    Requirement.OPTIONAL: "Optional"}
PRIMARY_LABELS = ("Install", "Verify", "Update", "Repair", "Browse…", "Cancel")


def chip_for(status: ToolStatus) -> tuple[str, str]:
    if status.state in tools.BUSY:
        return "busy", BUSY_WORD[status.state]
    return CHIP.get(status.state, ("missing", status.state.value.replace("_", " ").capitalize()))


def compat_text(status: ToolStatus) -> str:
    """Compatibility of the checked version ("" before a check answered)."""
    found = status.health
    if found is None or found.state in (hs.HealthState.MISSING, hs.HealthState.PROBE_FAILED,
                                        hs.HealthState.UNRESPONSIVE, hs.HealthState.CHECKING):
        return ""
    return hs.COMPAT_TEXT.get(found.compat, found.compat.value)


def health_lines(status: ToolStatus) -> list[str]:
    """How the program was found, what the check saw and what it restricts."""
    found = status.health
    lines = [f"Found by: {SOURCE_TEXT.get(status.source, status.source)}"] if status.source else []
    lines += [f"Other installation: {path}" for path in status.alternatives]
    if found is None:
        return lines + (["Check: not run yet"] if status.path else [])
    lines.append(f"Check: {hs.STATE_TEXT[found.state]}"
                 + (f" ({found.outcome}, {found.seconds:.2f} s)" if found.outcome else ""))
    if compat_text(status):
        lines.append(f"Compatibility: {compat_text(status)}" + (f" - {found.reason}" if found.reason else ""))
    if found.negotiated:
        lines.append("Features: " + (", ".join(found.features) or "none reported"))
    lines += [f"Restricted: {text}" for _key, text in found.restrictions]
    lines += [f"Diagnostic: {text}" for text in found.diagnostics]
    return lines


def _mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


def offer_text(spec: tools.ToolSpec, info: tuple[str, str] | None = None, which=shutil.which) -> str:
    """What the meta line says about a tool that is not found: how it would be installed."""
    plat, machine = info or tools.platform_info()
    method, reason = tools.choose_method(spec, plat, machine, which=which)
    if method is None:
        return "Not found  ·  install it with your system's tools, then press Detect Again"
    if method.kind == "apt":
        return "Not found  ·  Install adds the system package " + ", ".join(method.packages)
    size = f", {method.size}" if method.size else ""
    return f"Not found  ·  Install downloads version {method.version}{size} into ForgeM's own folder"


# ---------------------------------------------------------------- workers
class InstallWorker(QThread):
    """Carries out plan steps one after another, off the GUI thread."""

    progress = Signal(object, int, int)        # tool ids, bytes done, bytes total (0 = unknown)
    stage = Signal(object, str)                # tool ids, what is happening
    finished_step = Signal(object, bool, str)  # tool ids, ok, message ("cancelled" when cancelled)

    def __init__(self, steps: list[tools.PlanStep], run=None, parent=None) -> None:
        super().__init__(parent)
        self.steps = steps
        self._run_command = run
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        for step in self.steps:
            ids = list(step.tools or [step.tool])
            if self._cancel.is_set():
                self.finished_step.emit(ids, False, "cancelled")
                continue

            def progress(done: int, total: int, ids=ids) -> None:
                if self._cancel.is_set():
                    raise tools.Cancelled()
                self.progress.emit(ids, done, total)

            try:
                result = tools.run_step(step, progress, lambda text, ids=ids: self.stage.emit(ids, text),
                                        self._run_command)
                self.finished_step.emit(ids, True, result or "")
            except tools.Cancelled:
                self.finished_step.emit(ids, False, "cancelled")
            except Exception as exc:  # noqa: BLE001 - every failure is shown in its row
                self.finished_step.emit(ids, False, str(exc) or type(exc).__name__)


class DetectWorker(QThread):
    """Runs discovery (each tool is started once with ``--version``) off the GUI thread.

    Discovery only reads, so a window may close while it runs.  Start it with
    :meth:`start_detached`: the thread has no Qt parent and is kept here until it ends.
    A thread parented to its window was deleted with that window, and Qt aborts the whole
    process when a running ``QThread`` is destroyed; the window also had to block for up
    to 20 s in ``done()`` waiting for it."""

    found = Signal(object)                      # list[ToolStatus]
    commands = Signal(object)                   # dict: package command -> path (when asked to resolve)
    _alive: set = set()

    def __init__(self, discover, ids: list[str] | None, parent=None, resolve=None) -> None:
        super().__init__(parent)
        self._discover, self.ids, self._resolve = discover, ids, resolve

    def start_detached(self) -> "DetectWorker":
        """Start without an owner window.  Results reach only receivers still alive, so
        connect ``found`` to a bound method of the window, never to a lambda."""
        cls = type(self)
        for done in [t for t in cls._alive if t.isFinished()]:
            done.wait()
            cls._alive.discard(done)
        if not getattr(cls, "_exit_hooked", False):
            # Also at interpreter exit, which does not always pass through aboutToQuit
            # (tests, scripts). Registered after PySide's own handler, so it runs first,
            # while QApplication still exists.
            atexit.register(cls.wait_all)
            cls._exit_hooked = True
        app = QGuiApplication.instance()
        if app is not None and not getattr(cls, "_quit_hooked", False):
            app.aboutToQuit.connect(cls.wait_all)
            cls._quit_hooked = True
        cls._alive.add(self)
        self.start()
        return self

    @classmethod
    def wait_all(cls, timeout_ms: int = 20000) -> None:
        """At quit: let running probes end before Python tears the threads down."""
        for thread in list(cls._alive):
            if thread.wait(timeout_ms):
                cls._alive.discard(thread)

    def run(self) -> None:
        if self._resolve is not None:
            try:
                self.commands.emit(self._resolve())
            except Exception:  # noqa: BLE001 - install offers stay unknown, rows stay honest
                pass
        try:
            self.found.emit(self._discover(self.ids))
        except Exception:  # noqa: BLE001 - a failed probe leaves the rows as they were
            self.found.emit([])


# ---------------------------------------------------------------- one tool
class ToolRow(QFrame):
    """A tool: icon, name, requirement, status chip, one primary action and a More menu."""

    primaryClicked = Signal(str, str)           # tool id, action key
    menuRequested = Signal(str, object)         # tool id, QToolButton

    def __init__(self, status: ToolStatus, installable: bool, parent=None, offer: str = "") -> None:
        super().__init__(parent)
        self.setObjectName("toolRow")
        self.status = status
        self.installable = installable
        self.offer = offer                      # meta line while the tool is not found
        self.note = ""                          # last outcome ("Verified just now…"), shown in the detail slot
        self.note_tone = ""
        spec = status.spec

        self.icon = QLabel()
        self.icon.setObjectName("toolIcon")
        self.icon.setFixedSize(32, 32)
        self.icon.setAlignment(Qt.AlignCenter)
        self.icon.setPixmap(icon(spec.icon).pixmap(QSize(18, 18), self.devicePixelRatioF()))
        self.name = QLabel(spec.name)
        self.name.setObjectName("toolName")
        self.badge = QLabel(REQUIREMENT_TEXT[spec.requirement])
        self.badge.setObjectName("reqBadge")
        self.badge.setProperty("required", spec.requirement is Requirement.REQUIRED)
        self.badge.setToolTip({Requirement.REQUIRED: "The default build and debug workflow needs this tool.",
                               Requirement.RECOMMENDED: "Needed for flashing and debugging real boards.",
                               Requirement.OPTIONAL: "Only needed for: " + (spec.used_for or "optional work")
                               }[spec.requirement])
        self.chip = StatusChip()
        self.primary = StateButton(PRIMARY_LABELS)
        self.primary.clicked.connect(lambda: self.primaryClicked.emit(spec.id, self.primary.property("action")))
        self.more = icon_button("more", f"More actions for {spec.name}")
        self.more.clicked.connect(lambda: self.menuRequested.emit(spec.id, self.more))

        self.desc = QLabel(spec.description)
        self.desc.setObjectName("toolDesc")
        self.desc.setWordWrap(True)
        self.meta = ElidedLabel(mode=Qt.ElideMiddle)
        self.meta.setObjectName("toolMeta")
        self.meta.setTextInteractionFlags(Qt.TextSelectableByMouse)

        # Detail line and progress share one slot of fixed height: starting work swaps the
        # page instead of inserting a widget, so neither this row nor its neighbours move.
        self.slot = QStackedWidget()
        self.detail = ElidedLabel()
        self.detail.setObjectName("toolDetail")
        busy = QWidget()
        busy_lay = QHBoxLayout(busy)
        busy_lay.setContentsMargins(0, 0, 0, 0)
        busy_lay.setSpacing(SPACE["md"])
        self.stage = QLabel()
        self.stage.setObjectName("toolDetail")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setAccessibleName(f"{spec.name} progress")
        self.amount = QLabel()
        self.amount.setObjectName("toolMeta")
        busy_lay.addWidget(self.stage)
        busy_lay.addWidget(self.bar, 1)
        busy_lay.addWidget(self.amount)
        self.slot.addWidget(self.detail)
        self.slot.addWidget(busy)
        self.slot.setFixedHeight(max(self.detail.sizeHint().height(), self.stage.sizeHint().height()))

        top = QHBoxLayout()
        top.setSpacing(SPACE["md"])
        top.addWidget(self.name)
        top.addWidget(self.badge)
        top.addStretch(1)
        top.addWidget(self.chip)
        top.addSpacing(SPACE["sm"])
        top.addWidget(self.primary)
        top.addWidget(self.more)

        text = QVBoxLayout()
        text.setSpacing(SPACE["xs"])
        text.addLayout(top)
        text.addWidget(self.desc)
        if capabilities := tools.capabilities(spec.id):
            self.capabilities = QLabel(capabilities)
            self.capabilities.setObjectName("toolDetail")
            self.capabilities.setWordWrap(True)
            text.addWidget(self.capabilities)
        text.addWidget(self.meta)
        text.addWidget(self.slot)

        grid = QGridLayout(self)
        grid.setContentsMargins(SPACE["lg"], SPACE["md"], SPACE["md"], SPACE["md"])
        grid.setHorizontalSpacing(SPACE["lg"])
        grid.addWidget(self.icon, 0, 0, Qt.AlignTop)
        grid.addLayout(text, 0, 1)
        grid.setColumnStretch(1, 1)
        self.setAccessibleName(spec.name)
        self.refresh()

    # .................................................................. state
    def set_status(self, status: ToolStatus, note: str = "", tone: str = "") -> None:
        self.status, self.note, self.note_tone = status, note, tone
        self.refresh()

    def move(self, event: str, detected: ToolState | None = None) -> bool:  # noqa: A003 - lifecycle step
        try:
            self.status.state = tools.transition(self.status.state, event, detected)
        except tools.TransitionError:
            return False
        self.refresh()
        return True

    def refresh(self) -> None:
        s, spec = self.status, self.status.spec
        kind, word = chip_for(s)
        self.chip.set_status(kind, word)
        key, text = tools.primary_action(s, self.installable)
        self.primary.setText(text)
        self.primary.setProperty("action", key)
        self.primary.setToolTip({
            "install": f"Install {spec.name}", "verify": f"Run {spec.name} once to check that it works",
            "update": "Install the version ForgeM ships", "repair": f"Install {spec.name} again",
            "browse": f"Choose the {spec.name} program yourself",
            "cancel": "Cancel tool detection" if s.state is ToolState.DETECTING else "Stop this installation",
        }[key])
        set_state(self.primary, "primary", key in ("install", "update", "repair"))
        self.primary.setEnabled(key != "browse" or bool(spec.setting))
        self.more.setEnabled(not s.busy)
        parts = [f"v{s.version}" if s.version else ("version unknown" if s.path else "")]
        parts.append(compat_text(s) if s.path else "")
        parts.append(tools.OWNERSHIP_TEXT[s.ownership] if s.path else "")
        parts.append(s.path)
        fallback = "Looking for the executable…" if s.state is ToolState.DETECTING else self.offer or "Not found"
        self.meta.setText("  ·  ".join(p for p in parts if p) or fallback)
        self.meta.setToolTip(s.path)
        set_state(self, "busy", s.busy)
        if s.busy:
            self.slot.setCurrentIndex(1)
            self.stage.setText(BUSY_WORD[s.state])
            return
        self.slot.setCurrentIndex(0)
        tone = self.note_tone or {ToolState.FAILED: "error", ToolState.REPAIR_REQUIRED: "warning",
                                  ToolState.MISSING_DEPENDENCY: "warning",
                                  ToolState.INCOMPATIBLE: "warning"}.get(s.state, "")
        used = f"Used for: {spec.used_for}" if spec.used_for else ""
        # A missing tool already says "Not found" (and how to get it) on the meta line.
        text = self.note or (used if s.state is ToolState.NOT_DETECTED else (s.detail or used))
        self.detail.setText(text)
        set_state(self.detail, "tone", tone)

    def show_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(min(done, total))
            self.amount.setText(f"{_mb(done)} of {_mb(total)}")
        else:
            self.bar.setRange(0, 0)               # indeterminate: never a made-up percentage
            self.amount.setText(_mb(done) if done else "")


# ---------------------------------------------------------------- the dialog
class ToolManagerDialog(QDialog):
    """Every tool ForgeM uses, grouped by category, with state-aware actions."""

    toolsChanged = Signal()

    def __init__(self, settings: Settings, parent=None, categories: list[str] | None = None,
                 title: str = "Tool Manager", save=None, runner=None, discover=None, run=None,
                 info: tuple[str, str] | None = None, which=None) -> None:
        super().__init__(parent)
        self.setObjectName("toolManager")
        self.setWindowTitle(title)
        self.settings = settings
        self.categories = [c for c in tools.CATEGORIES if categories is None or c in categories]
        self._save = save or settings.save
        self._runner, self._run_command, self._info = runner, run, info
        # ``which=None``: look up the package manager on the detection worker, never on the
        # GUI thread; until it answers no install method is offered.  A given ``which`` is
        # used as it is (tests pass pure functions).
        self._resolve_commands = which is None
        self._which = tools.which_snapshot({}) if which is None else which
        self._discover = discover or (lambda ids=None: tools.discover(self.settings, self._runner, ids, force=True))
        self.worker: InstallWorker | None = None
        self.detector: DetectWorker | None = None
        self.rows: dict[str, ToolRow] = {}
        self.help_route = "tools"
        self._close_when_idle = False

        self.summary = QLabel()
        self.summary.setObjectName("toolSummary")
        self.summary.setWordWrap(True)
        intro = QLabel("ForgeM finds these programs automatically. Install what is missing here; a tool "
                       "installed by your system's package manager stays owned by it." if categories is None else
                       "Run and debug firmware without a board. ForgeM installs the simulators into its own "
                       "folder - no administrator password is needed.")
        intro.setObjectName("prefPageSub")
        intro.setWordWrap(True)
        self.detect_button = QPushButton(icon("refresh"), "Detect Again")
        self.detect_button.setToolTip("Search PATH, the configured folders and ForgeM's tools folder again")
        self.detect_button.clicked.connect(lambda: self.detect())
        self.install_button = StateButton(("Install Required (00)", "Install Recommended (00)", "Install All (00)"))
        set_state(self.install_button, "primary", True)
        self.install_button.clicked.connect(self._install_suggested)
        self.header_more = icon_button("more", "More tool actions")
        self.header_more.clicked.connect(self._header_menu)
        head = QHBoxLayout()
        head.setSpacing(SPACE["md"])
        head.addWidget(self.summary, 1)
        head.addWidget(self.detect_button)
        head.addWidget(self.install_button)
        head.addWidget(self.header_more)

        canvas = QWidget()
        canvas.setObjectName("toolCanvas")
        body = QVBoxLayout(canvas)
        body.setContentsMargins(0, 0, SPACE["sm"], 0)
        body.setSpacing(SPACE["sm"])
        statuses = (self._discover(None) if discover is not None else
                    [ToolStatus(spec, state=ToolState.DETECTING) for spec in tools.TOOLS])
        for category in self.categories:
            members = [s for s in statuses if s.spec.category == category]
            if not members:
                continue
            heading = QLabel(category)
            heading.setObjectName("prefSection")
            body.addWidget(heading)
            for status in members:
                row = ToolRow(status, tools.can_install(status.spec, self._info, self._which),
                              offer=offer_text(status.spec, self._info, self._which))
                row.primaryClicked.connect(self._primary)
                row.menuRequested.connect(self._row_menu)
                self.rows[status.spec.id] = row
                body.addWidget(row)
        if categories is None:
            note = QLabel("Not integrated yet (never shown as missing): " + "  ·  ".join(
                f"{name} - {why}" for name, why in tools.NOT_INTEGRATED))
            note.setObjectName("toolFootnote")
            note.setWordWrap(True)
            body.addSpacing(SPACE["sm"])
            body.addWidget(note)
        body.addStretch(1)
        scroll = self.scroll = QScrollArea()
        scroll.setObjectName("toolScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(canvas)

        buttons = QDialogButtonBox(QDialogButtonBox.Close | QDialogButtonBox.Help)
        buttons.rejected.connect(self.reject)
        buttons.helpRequested.connect(self._help)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["xl"], SPACE["xl"], SPACE["xl"], SPACE["lg"])
        lay.setSpacing(SPACE["lg"])
        lay.addWidget(intro)
        lay.addLayout(head)
        lay.addWidget(scroll, 1)
        lay.addWidget(buttons)
        self._update_header()
        # Size to the content: the rows plus the chrome around the scroll area.  A small
        # category (the Simulator Manager) gets a short window, not a fixed floor of space.
        margins = lay.contentsMargins()
        chrome = (intro.heightForWidth(820 - 2 * SPACE["xl"]) + max(self.summary.sizeHint().height(),
                                                                    self.detect_button.sizeHint().height())
                  + buttons.sizeHint().height() + 3 * lay.spacing() + margins.top() + margins.bottom())
        # Wrapped descriptions: measure the rows at the width they will really get, before
        # the window is shown, so it never resizes itself after appearing.
        inner = 820 - 2 * SPACE["xl"] - scroll.verticalScrollBar().sizeHint().width()
        content = body.totalHeightForWidth(inner) if body.hasHeightForWidth() else canvas.sizeHint().height()
        wanted = content + chrome + SPACE["sm"]
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        limit = int(screen.availableGeometry().height() * 0.85) if screen else wanted
        self.resize(820, min(wanted, limit))
        waiting = [tid for tid, row in self.rows.items() if row.status.state is ToolState.DETECTING]
        if waiting:
            self._start_detection(waiting, waiting, "")

    # ................................................................ helpers
    def busy(self) -> bool:
        return any(row.status.busy for row in self.rows.values())

    def _missing(self, requirement: Requirement | None = None) -> list[str]:
        """Installable tools that are not found (of one requirement level, or all)."""
        return [tid for tid, row in self.rows.items()
                if (requirement is None or row.status.spec.requirement is requirement) and not row.status.present
                and not row.status.busy and row.installable]

    def _suggested(self) -> tuple[str, list[str]]:
        """The header's bulk action: required first, then recommended; a dialog limited to
        some categories (the Simulator Manager) offers everything missing in one go."""
        if need := self._missing(Requirement.REQUIRED):
            return "Install Required", need
        if rec := self._missing(Requirement.RECOMMENDED):
            return "Install Recommended", rec
        everything = self._missing()
        if len(self.categories) < len(tools.CATEGORIES) and len(everything) > 1:
            return "Install All", everything
        return "", []

    def _update_header(self) -> None:
        statuses = [row.status for row in self.rows.values()]
        info = tools.summary(statuses)
        required = [s for s in statuses if s.spec.requirement is Requirement.REQUIRED]
        text = f"{info['ready']} of {info['total']} tools ready"
        if required:
            pending = any(s.state is ToolState.DETECTING for s in required)
            missing = [s.spec.name for s in required if not s.present and not s.busy]
            if pending:
                text += " · checking required tools…"
            elif missing:
                text += " · required and missing: " + ", ".join(missing)
            elif all(s.present for s in required):
                text += " · every required tool works"
        self.summary.setText(text)
        label, ids = self._suggested()
        if ids:
            self.install_button.setText(f"{label} ({len(ids)})")
        self.install_button.setVisible(bool(ids))
        working = self.busy()
        self.install_button.setEnabled(not working)
        self.detect_button.setEnabled(not working)

    def _help(self, route: str | None = None) -> None:
        from forgem.ui.help import open_help
        open_help(route or self.help_route, self)

    # ................................................................ detection
    def detect(self, ids: list[str] | None = None, note: str = "") -> None:
        """Find (or re-check) tools without blocking the window."""
        if self.detector is not None and self.detector.isRunning():
            return
        targets = [tid for tid in (ids or list(self.rows)) if tid in self.rows and not self.rows[tid].status.busy]
        for tid in targets:
            self.rows[tid].move("detect")
        self._start_detection(targets, ids, note)

    def _start_detection(self, targets: list[str], ids: list[str] | None, note: str) -> None:
        self._update_header()
        self._detect_request = (targets, note)
        resolve = (lambda: tools.package_commands(shutil.which)) if self._resolve_commands else None
        self.detector = DetectWorker(self._discover, ids, resolve=resolve)
        self.detector.commands.connect(self._commands_resolved)
        self.detector.found.connect(self._detected)
        self.detector.start_detached()

    def _commands_resolved(self, found: dict) -> None:
        """The worker's package-manager answer: install offers can be decided now."""
        self._which = tools.which_snapshot(found)
        for row in self.rows.values():
            row.installable = tools.can_install(row.status.spec, self._info, self._which)
            row.offer = offer_text(row.status.spec, self._info, self._which)
            row.refresh()
        self._update_header()

    def _detected(self, found: list[ToolStatus]) -> None:
        targets, note = self._detect_request
        by_id = {s.spec.id: s for s in found}
        for tid in targets:
            row = self.rows[tid]
            new = by_id.get(tid)
            if new is None:                          # discovery failed: back to an honest idle state
                row.status.state = ToolState.NOT_DETECTED if not row.status.path else ToolState.REPAIR_REQUIRED
                row.set_status(row.status, "Detection did not finish; try Detect Again.", "warning")
                continue
            text = ""
            if note and new.present:
                text = note.format(version=new.version or "a version")
            row.set_status(new, text)
        self._update_header()
        self.toolsChanged.emit()

    def wait_for_detection(self, timeout_ms: int = 30000) -> None:
        """Tests and scripts: let a running detection finish and deliver its result."""
        if self.detector is not None:
            self.detector.wait(timeout_ms)
            QGuiApplication.processEvents()

    # ................................................................ actions
    def _primary(self, tool_id: str, key: str) -> None:
        if key == "cancel":
            self.cancel()
        elif key == "verify":
            self.detect([tool_id], "Verified just now: {version} starts and answers.")
        elif key in ("install", "update", "repair"):
            self.install([tool_id], mode=key)
        elif key == "browse":
            self.choose_path(tool_id)

    def _install_suggested(self) -> None:
        ids = self._suggested()[1]
        if ids:
            self.install(ids)

    def _header_menu(self) -> None:
        menu = QMenu(self)
        both = self._missing(Requirement.REQUIRED) + self._missing(Requirement.RECOMMENDED)
        act = menu.addAction(icon("install"), f"Install Required and Recommended ({len(both)})",
                             lambda: self.install(both))
        act.setEnabled(bool(both) and not self.busy())
        menu.addSeparator()
        menu.addAction(icon("open"), "Open ForgeM Tools Folder", self._open_tools_folder)
        menu.addAction(icon("copy"), "Copy Tool Report", self.copy_report)
        menu.addSeparator()
        menu.addAction(icon("help"), "Tool Manager Guide", self._help)
        menu.exec(self.header_more.mapToGlobal(self.header_more.rect().bottomLeft()))

    def _row_menu(self, tool_id: str, anchor) -> None:
        row = self.rows[tool_id]
        s, spec = row.status, row.status.spec
        menu = QMenu(self)
        if s.path:
            menu.addAction(icon("ok"), "Verify", lambda: self._primary(tool_id, "verify"))
        if tools.can_reinstall(s, self._info, self._which):
            menu.addAction(icon("install"), "Reinstall…", lambda: self.install([tool_id], mode="reinstall"))
        if spec.setting:
            menu.addSeparator()
            label = "Set Toolchain Folder…" if spec.setting == "toolchain_dir" else "Set Custom Path…"
            menu.addAction(icon("open"), label, lambda: self.choose_path(tool_id))
            if getattr(self.settings, spec.setting, ""):
                menu.addAction(icon("reset"), "Use Automatic Detection", lambda: self.clear_path(tool_id))
        if s.path:
            menu.addSeparator()
            menu.addAction(icon("open"), "Open Installation Folder", lambda: self._open(tools.install_folder(s)))
            menu.addAction(icon("copy"), "Copy Path", lambda: QGuiApplication.clipboard().setText(s.path))
        menu.addAction(icon("info"), "Installation Details", lambda: self.show_details(tool_id))
        if s.ownership is tools.Ownership.MANAGED and s.path:
            menu.addSeparator()
            menu.addAction(icon("clean"), "Remove…", lambda: self.remove(tool_id))
        menu.addSeparator()
        menu.addAction(icon("help"), f"{spec.name} Help", lambda: self._help(spec.docs))
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _open(self, folder: str) -> None:
        if folder and os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _open_tools_folder(self) -> None:
        os.makedirs(tools.managed_root(), exist_ok=True)
        self._open(tools.managed_root())

    def report(self) -> str:
        lines = []
        for row in self.rows.values():
            s = row.status
            lines.append(f"{s.spec.name}: {chip_for(s)[1]}"
                         + (f", {s.version}" if s.version else "")
                         + (f", {compat_text(s)}" if compat_text(s) else "")
                         + (f", {tools.OWNERSHIP_TEXT[s.ownership]}, {s.path}" if s.path else "")
                         + (f" ({s.detail})" if s.detail else ""))
        return "\n".join(lines)

    def copy_report(self) -> None:
        QGuiApplication.clipboard().setText(self.report())

    def show_details(self, tool_id: str) -> None:
        s = self.rows[tool_id].status
        spec = s.spec
        method, reason = tools.choose_method(spec, *(self._info or tools.platform_info()), which=self._which)
        how = ("not available here: " + reason) if method is None else (
            f"system packages ({', '.join(method.packages)})" if method.kind == "apt"
            else f"ForgeM download, version {method.version}" + (f", {method.checksum} checked" if method.checksum
                                                                  else ", HTTPS"))
        detail = "\n".join([
            f"Status: {chip_for(s)[1]}", f"Version: {s.version or 'unknown'}",
            f"Program: {s.path or 'not found'}", f"Owner: {tools.OWNERSHIP_TEXT[s.ownership]}",
            *health_lines(s),
            *(f"Companion {name}: {path or 'missing'}" for name, path in s.companions.items()),
            f"Requirement: {REQUIREMENT_TEXT[spec.requirement]}", f"Used for: {spec.used_for or '-'}",
            f"ForgeM can install it: {how}",
            *([f"Note: {s.detail}"] if s.detail else []),
        ])
        message.info(self, spec.name, spec.description, detail, window_title="Installation Details")

    def choose_path(self, tool_id: str) -> None:
        spec = self.rows[tool_id].status.spec
        if not spec.setting:
            return
        current = getattr(self.settings, spec.setting, "") or self.rows[tool_id].status.path
        start = os.path.dirname(current) if current else os.path.expanduser("~")
        if spec.setting == "toolchain_dir":
            chosen = QFileDialog.getExistingDirectory(self, "Folder with arm-none-eabi-gcc", start)
        else:
            chosen, _ = QFileDialog.getOpenFileName(self, f"{spec.name} program", start)
        if chosen:
            self.set_path(tool_id, chosen)

    def set_path(self, tool_id: str, path: str) -> None:
        spec = self.rows[tool_id].status.spec
        setattr(self.settings, spec.setting, path)
        self._save()
        related = [tid for tid, row in self.rows.items() if row.status.spec.setting == spec.setting]
        self.detect(related, "Using your choice: {version} starts and answers.")

    def clear_path(self, tool_id: str) -> None:
        self.set_path(tool_id, "")

    def remove(self, tool_id: str) -> None:
        s = self.rows[tool_id].status
        folder = tools.install_folder(s)
        if not message.confirm(self, f"Remove {s.spec.name}?",
                               "ForgeM deletes the copy it installed. Projects and settings are not touched.",
                               folder, action="Remove", destructive=True, window_title="Remove Tool"):
            return
        row = self.rows[tool_id]
        row.move("remove")
        try:
            tools.remove_managed(s)
        except (OSError, PermissionError) as exc:
            row.move("fail")
            row.set_status(row.status, str(exc), "error")
            return
        self.detect([tool_id])

    # ................................................................ installing
    def install(self, ids: list[str], mode: str = "install", confirm: bool = True) -> bool:
        """Show the plan, then install.  Returns whether work was started.

        ``mode``: ``install`` (missing tools), ``update`` (a newer managed version beside the
        old one), ``repair`` (a broken copy: a ForgeM-managed one is removed first, a system
        package is reinstalled) or ``reinstall`` (system packages, ``apt-get --reinstall``)."""
        if self.busy() or not ids:
            return False
        rows = {t: self.rows[t] for t in ids if t in self.rows}
        managed_repair = [t for t, r in rows.items() if mode == "repair"
                          and r.status.ownership is tools.Ownership.MANAGED]
        system_redo = mode == "reinstall" or (mode == "repair" and any(
            r.status.ownership is tools.Ownership.SYSTEM for r in rows.values()))
        prefer = {t: "apt" for t in ids} if mode == "reinstall" else None
        plan = tools.plan_install(ids, prefer=prefer, which=self._which, info=self._info, reinstall=system_redo)
        for tid, reason in plan.unavailable.items():
            row = self.rows.get(tid)
            if row is not None:
                row.set_status(row.status, f"Cannot install here: {reason}", "warning")
        if not plan.steps:
            message.info(self, "Nothing ForgeM can install here",
                         "Install these tools with your system's own tools, then press Detect Again.",
                         "\n".join(f"{tools.SPEC[t].name}: {r}" for t, r in plan.unavailable.items()),
                         window_title=self.windowTitle())
            return False
        if plan.needs_admin and not self._which("pkexec") and not (hasattr(os, "geteuid") and os.geteuid() == 0):
            packages = " ".join(p for step in plan.steps if step.method.kind == "apt" for p in step.method.packages)
            message.info(self, "Administrator rights are needed",
                         "This desktop has no authorization prompt (pkexec), so ForgeM cannot install system "
                         "packages itself. Run this in a terminal, then press Detect Again:",
                         f"sudo apt install {packages}", window_title=self.windowTitle())
            return False
        verb = {"install": "Install", "update": "Update", "repair": "Repair", "reinstall": "Reinstall"}[mode]
        detail = self.describe(plan)
        if managed_repair:
            detail = ("The broken copy ForgeM installed is removed first:\n"
                      + "\n".join("  " + tools.install_folder(rows[t].status) for t in managed_repair)
                      + "\n" + detail)
        if confirm and not message.confirm(self, f"{verb} " + ", ".join(tools.SPEC[t].name for s in plan.steps
                                                                        for t in (s.tools or [s.tool])) + "?",
                                           "ForgeM will do the following:", detail,
                                           action=verb, window_title=self.windowTitle()):
            return False
        for t in managed_repair:
            try:
                tools.remove_managed(rows[t].status)
            except (OSError, PermissionError) as exc:
                rows[t].set_status(rows[t].status, f"Could not remove the broken copy: {exc}", "error")
                return False
        for step in plan.steps:
            for tid in step.tools or [step.tool]:
                row = self.rows.get(tid)
                if row is not None:
                    row.note = ""
                    row.move("reinstall" if (mode != "install" or row.status.present) else "start")
                    row.show_progress(0, 0)
        first = next((self.rows[t] for s in plan.steps for t in (s.tools or [s.tool]) if t in self.rows), None)
        if first is not None:
            self.scroll.ensureWidgetVisible(first, 0, SPACE["sm"])
        self.worker = InstallWorker(plan.steps, self._run_command, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.stage.connect(self._on_stage)
        self.worker.finished_step.connect(self._on_step_done)
        self.worker.finished.connect(self._update_header)
        self.worker.start()
        self._update_header()
        return True

    @staticmethod
    def describe(plan: tools.InstallPlan) -> str:
        lines = []
        for step in plan.steps:
            names = ", ".join(tools.SPEC[t].name for t in (step.tools or [step.tool]))
            m = step.method
            if m.kind == "apt":
                lines += [f"{names}", f"  Method: system packages through apt-get ({' '.join(m.packages)})",
                          f"  Location: {step.location}",
                          f"  Download: {m.size or 'size reported by apt'}",
                          "  Privileges: administrator - your desktop asks for authorization; "
                          "ForgeM never sees the password"]
            else:
                lines += [f"{names} {m.version}", "  Method: download from the project's official release",
                          f"  Location: {step.location}", f"  Download: {m.size or 'unknown size'}",
                          f"  Verification: {m.checksum + ' checksum' if m.checksum else 'HTTPS'}",
                          "  Privileges: none (ForgeM's own folder)"]
        for tid, reason in plan.unavailable.items():
            lines.append(f"Skipped {tools.SPEC[tid].name}: {reason}")
        return "\n".join(lines)

    def _rows_for(self, ids) -> list[ToolRow]:
        return [self.rows[t] for t in ids if t in self.rows]

    def _on_progress(self, ids, done: int, total: int) -> None:
        for row in self._rows_for(ids):
            if row.status.state is not ToolState.CANCELLING:
                row.show_progress(done, total)

    def _on_stage(self, ids, text: str) -> None:
        event = tools.stage_event(text)
        for row in self._rows_for(ids):
            if event:
                row.move(event)
            if row.status.busy:
                row.stage.setText(text if text.endswith("…") else text + "…")

    def _on_step_done(self, ids, ok: bool, msg: str) -> None:
        rows = self._rows_for(ids)
        if ok:
            for row in rows:
                row.move("succeed")
            self.detect(list(ids), "Installed and verified: {version} starts and answers.")
            return
        cancelled = msg == "cancelled"
        for row in rows:
            if cancelled:
                row.move("cancelled")
                row.set_status(row.status, "Cancelled. Nothing was left half-installed.", "")
            else:
                row.move("fail")
                first = msg.strip().splitlines()[0] if msg.strip() else "the installer stopped"
                row.set_status(row.status, f"Installation failed: {first}", "error")
                row.detail.setToolTip(msg)
        self._update_header()

    def cancel(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            return
        self.worker.cancel()
        for row in self.rows.values():
            if row.status.state in (ToolState.DOWNLOADING, ToolState.VERIFYING, ToolState.EXTRACTING,
                                    ToolState.INSTALLING):
                apt = row.status.state is ToolState.INSTALLING and row.status.spec.methods and \
                    row.status.spec.methods[0].kind == "apt"
                row.move("cancel")
                row.stage.setText("Waiting for the package manager to finish…" if apt else "Cancelling…")

    def wait_for_install(self, timeout_ms: int = 30000) -> None:
        if self.worker is not None:
            self.worker.wait(timeout_ms)
            QGuiApplication.processEvents()
        self.wait_for_detection(timeout_ms)

    def reject(self) -> None:
        """Closing while an installation runs cancels it first (the window stays until it stops)."""
        if self.worker is not None and self.worker.isRunning():
            self.cancel()
            if not self._close_when_idle:
                self._close_when_idle = True
                self.worker.finished.connect(self.reject)
            return
        super().reject()


def simulator_manager(settings: Settings, parent=None, **kwargs) -> ToolManagerDialog:
    dialog = ToolManagerDialog(settings, parent, categories=["Simulators"], title="Simulator Manager", **kwargs)
    dialog.help_route = "tools"
    return dialog
