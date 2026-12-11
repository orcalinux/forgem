"""The start page shown while no project is open.

Layout (all ForgeM's own design)::

    ┌──────────────────────────── hero banner ─────────────────────────────┐
    │  logo  ForgeM                                  GCC ✓  GDB ✓  Sim ✓     │
    │        Open Embedded Systems Engineering Platform                      │
    └────────────────────────────────────────────────────────────────────────┘
    Get started                              Recent projects   [search…]
    ┌──────────┐ ┌──────────┐                ┌─────────────────────────────┐
    │ New      │ │ Open     │                │ blinky   STM32F103C8 · Debug │ ×
    └──────────┘ └──────────┘                │ ~/proj/blinky · 2 h ago      │
    ┌──────────┐ ┌──────────┐                └─────────────────────────────┘
    │ FreeRTOS │ │ Import   │                 ...
    └──────────┘ └──────────┘

Cards are plain ``QFrame`` widgets styled by the theme's style sheet
(object names ``actionCard`` / ``recentCard``), so both themes apply.
"""

from __future__ import annotations

import json
import os
import time

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from forgem import APP_NAME, __version__
from forgem.ui import themes
from forgem.ui.icons import icon
from forgem.core import workflows
from forgem.ui.design import SPACE


def _ago(ts: float) -> str:
    d = max(0, time.time() - ts)
    for unit, sec in (("day", 86400), ("h", 3600), ("min", 60)):
        if d >= sec:
            n = int(d // sec)
            return f"{n} {unit}{'s' if unit == 'day' and n > 1 else ''} ago"
    return "just now"


def project_summary(path: str) -> dict:
    """Name, device and target of a project file, read cheaply (never raises)."""
    info = {"name": os.path.splitext(os.path.basename(path))[0], "device": "", "target": "", "exists": False,
            "modified": 0.0, "kind": "forgem"}
    try:
        info["modified"] = os.path.getmtime(path)
        info["exists"] = True
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        info["name"] = str(data.get("name") or info["name"])
        targets = data.get("targets") or []
        active = data.get("active_target")
        t = next((x for x in targets if isinstance(x, dict) and x.get("name") == active), targets[0] if targets else {})
        if isinstance(t, dict):
            info["device"] = str(t.get("device", ""))
            info["target"] = str(t.get("name", ""))
            dbg = t.get("debug") or {}
            if isinstance(dbg, dict) and dbg.get("probe") in ("simulator", "qemu"):
                info["kind"] = "simulator"
    except (OSError, ValueError, AttributeError):
        pass
    return info


TOOL_TIPS = {
    "GCC": "arm-none-eabi-gcc compiles and links your code",
    "GDB": "arm-none-eabi-gdb or gdb-multiarch drives the debugger",
    "Probe": "OpenOCD or pyOCD talks to a debug probe on a real board",
    "Simulator": "Renode / QEMU run your program without a board",
}


class Banner(QWidget):
    """Gradient hero banner with the logo, name and tool status pills."""

    pillClicked = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.pills: list[tuple[str, bool]] = []
        logo = self.logo = QLabel()
        logo.setPixmap(icon("logo_mark").pixmap(72, 72))
        title = QLabel(f"{APP_NAME}")
        title.setObjectName("bannerTitle")
        sub = QLabel("Open Embedded Systems Engineering Platform")
        sub.setObjectName("bannerSub")
        motto = QLabel("Build · Simulate · Debug · Verify · Engineer")
        motto.setObjectName("bannerSub")
        ver = QLabel(f"v{__version__}")
        ver.setObjectName("bannerChip")
        text = QVBoxLayout()
        text.setSpacing(SPACE["xxs"])
        row = QHBoxLayout()
        row.addWidget(title)
        row.addWidget(ver, 0, Qt.AlignVCenter)
        row.addStretch(1)
        text.addStretch(1)
        text.addLayout(row)
        text.addWidget(sub)
        text.addWidget(motto)
        text.addStretch(1)
        self.status = QHBoxLayout()
        self.status.setSpacing(SPACE["sm"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(SPACE["xxl"], SPACE["xl"], SPACE["xxl"], SPACE["xl"])
        lay.setSpacing(SPACE["xl"])
        lay.addWidget(logo)
        lay.addLayout(text, 1)
        lay.addLayout(self.status)

    def set_tools(self, tools: list[tuple[str, bool | None]], details: dict[str, str] | None = None) -> None:
        """One pill per tool: found, not installed, or (``None``) still being looked for."""
        self.logo.setPixmap(icon("logo_mark").pixmap(72, 72))
        while self.status.count():
            w = self.status.takeAt(0).widget()
            if w:
                w.deleteLater()
        for name, ok in tools:
            checking = ok is None
            pill = ClickCard("pillChecking" if checking else ("pillOk" if ok else "pillMissing"))
            pl = QHBoxLayout(pill)
            pl.setContentsMargins(SPACE["lg"], SPACE["xs"], SPACE["lg"], SPACE["xs"])
            txt = QLabel(("○ " if checking else "✓ " if ok else "✗ ") + name)
            txt.setObjectName("pillText")
            pl.addWidget(txt)
            tip = TOOL_TIPS.get(name, name)
            if details and details.get(name):
                tip = f"{tip}<br>{details[name]}"
            state = "looking for it…" if checking else ("found" if ok else "not installed")
            action = "install it" if name == "Simulator" and ok is False else "show tool details"
            pill.setToolTip(f"<b>{name}</b> - {state}<br>{tip}<br><i>Click: {action}</i>")
            pill.clicked.connect(lambda name=name: self.pillClicked.emit(name))
            self.status.addWidget(pill, 0, Qt.AlignTop)

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        # A quiet surface: the panel colour with the faintest brand warmth in one corner.
        from forgem.ui.design import mix
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, QColor(mix(t.panel, t.brand, 0.06 if t.dark else 0.04)))
        g.setColorAt(0.5, QColor(t.panel))
        g.setColorAt(1.0, QColor(t.panel))
        p.fillPath(path, g)
        p.setPen(QColor(t.divider))
        p.drawPath(path)


class ClickCard(QFrame):
    """A frame that behaves like a big button."""

    clicked = Signal()

    def __init__(self, object_name: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setFocusPolicy(Qt.StrongFocus)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


def action_card(ic: str, title: str, subtitle: str, slot, tip: str = "") -> ClickCard:
    card = ClickCard("actionCard")
    card.setToolTip(f"<b>{title}</b><br>{tip or subtitle}")
    card.base_tip = card.toolTip()
    card.setMinimumSize(QSize(230, 84))
    ico = QLabel()
    ico.setPixmap(icon(ic).pixmap(30, 30))
    ico.setProperty("iconName", ic)
    ico.setObjectName("cardIcon")
    ico.setFixedSize(46, 46)
    ico.setAlignment(Qt.AlignCenter)
    t = QLabel(title)
    t.setObjectName("cardTitle")
    s = QLabel(subtitle)
    s.setObjectName("cardSub")
    s.setWordWrap(True)
    note = QLabel()
    note.setObjectName("cardNote")
    note.setWordWrap(True)
    note.setContentsMargins(0, SPACE["xxs"], 0, 0)
    note.hide()
    card.note = note
    text = QVBoxLayout()
    text.setSpacing(SPACE["xxs"])
    text.addWidget(t)
    text.addWidget(s)
    text.addWidget(note)
    text.addStretch(1)
    lay = QHBoxLayout(card)
    lay.setContentsMargins(SPACE["xl"], SPACE["lg"], SPACE["xl"], SPACE["lg"])
    lay.setSpacing(SPACE["lg"])
    lay.addWidget(ico, 0, Qt.AlignTop)
    lay.addLayout(text, 1)
    card.clicked.connect(slot)
    return card


class RecentCard(ClickCard):
    removeRequested = Signal(str)

    def __init__(self, path: str, parent=None) -> None:
        super().__init__("recentCard", parent)
        self.path = path
        info = project_summary(path)
        self.missing = not info["exists"]
        self.search_text = " ".join([info["name"], info["device"], path]).lower()
        self.setToolTip(f"<b>{info['name']}</b><br>{path}<br>"
                        + (f"Chip: {info['device']} · target {info['target']}<br>" if info["device"] else "")
                        + ("<i>Click to open</i>" if info["exists"]
                           else "<i>This file no longer exists. Click to remove it from the list.</i>"))
        name = QLabel(info["name"])
        name.setObjectName("cardTitle")
        chips = QHBoxLayout()
        chips.setSpacing(SPACE["sm"])
        chips.addWidget(name)
        for text in (info["device"], info["target"], "simulator" if info["kind"] == "simulator" else ""):
            if text:
                c = QLabel(text)
                c.setObjectName("chip")
                chips.addWidget(c)
        chips.addStretch(1)
        when = QLabel(_ago(info["modified"]) if info["exists"] else "missing")
        when.setObjectName("cardSub" if info["exists"] else "cardMissing")
        chips.addWidget(when)
        where = QLabel(os.path.dirname(path).replace(os.path.expanduser("~"), "~", 1))
        where.setObjectName("cardSub")
        where.setToolTip(path)
        text = QVBoxLayout()
        text.setSpacing(SPACE["xs"])
        text.addLayout(chips)
        text.addWidget(where)
        ico = QLabel()
        ico.setPixmap(icon("project").pixmap(26, 26))
        ico.setObjectName("cardIcon")
        ico.setFixedSize(40, 40)
        ico.setAlignment(Qt.AlignCenter)
        from forgem.ui.widgets import danger_button
        rm = danger_button("close", "Remove from this list (the project stays on disk)")
        rm.setIconSize(QSize(14, 14))
        rm.setObjectName("cardRemove")
        rm.setToolTip("Remove from this list (the project stays on disk)")
        rm.setAccessibleName(f"Remove {info['name']} from recent projects")
        rm.setAutoRaise(True)
        rm.clicked.connect(lambda: self.removeRequested.emit(self.path))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(SPACE["lg"], SPACE["lg"], SPACE["md"], SPACE["lg"])
        lay.setSpacing(SPACE["lg"])
        lay.addWidget(ico)
        lay.addLayout(text, 1)
        lay.addWidget(rm, 0, Qt.AlignTop)
        self.remove_button = rm
        if self.missing:
            # Do not disable the card: a disabled parent disables its remove button too, which
            # left missing projects stuck in the list.  Dim it instead and keep it actionable.
            self.setProperty("missing", True)
            name.setProperty("role", "secondary")


class StartPage(QWidget):
    """Welcome screen: actions and recent projects."""

    def __init__(self, window) -> None:
        super().__init__()
        self.window_ = window
        self.banner = Banner()
        self.banner.pillClicked.connect(
            lambda name: window.install_simulators() if name == "Simulator" and hasattr(window, "install_simulators")
            else window.show_toolchain())

        slots = {
            "new": window.new_project,
            "open": window.open_project_dialog,
            "freertos": getattr(window, "new_freertos_example", window.new_project),
            "import": window.import_uvprojx,
            "check": getattr(window, "check_folder", window.open_project_dialog),
            "packs": window.show_pack_manager,
            "tools": getattr(window, "open_tool_manager", window.show_toolchain),
            "docs": lambda: window.show_help("home"),
        }
        self.workflow_cards: dict[str, ClickCard] = {}
        left = QVBoxLayout()
        left.setSpacing(SPACE["sm"])
        self._left_head = None
        for gi, group in enumerate(workflows.GROUPS):
            h = QLabel(group if gi else "Get started")
            h.setObjectName("sectionTitle")
            if gi:
                h.setContentsMargins(0, SPACE["md"], 0, 0)
            lh = QHBoxLayout()                # the first one shares its row height with "Recent projects"
            lh.addWidget(h)
            lh.addStretch(1)
            if self._left_head is None:
                self._left_head = h
            left.addLayout(lh)
            grid = QGridLayout()
            grid.setSpacing(SPACE["lg"])
            grid.setColumnStretch(0, 1)       # equal columns in every group, so the groups line up
            grid.setColumnStretch(1, 1)
            for i, wf in enumerate(w for w in workflows.WORKFLOWS if w.group == group):
                card = action_card(wf.icon, wf.title, wf.subtitle, lambda wid=wf.id: self._launch(wid), wf.tip)
                card.setProperty("workflow", wf.id)
                card.setSizePolicy(QSizePolicy.Ignored, card.sizePolicy().verticalPolicy())
                self.workflow_cards[wf.id] = card
                grid.addWidget(card, i // 2, i % 2)
            left.addLayout(grid)
        self._slots = slots
        self._readiness: dict[str, workflows.Readiness] = {}
        h = self._left_head
        left.addStretch(1)

        self.search = QLineEdit(placeholderText="Search recent projects")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.setObjectName("searchBox")
        self.search.setMinimumWidth(260)
        h.setMinimumHeight(self.search.sizeHint().height())
        self.search.setToolTip("Type part of a project name, chip or folder to filter the list")
        rh = QHBoxLayout()
        r_title = QLabel("Recent projects")
        r_title.setObjectName("sectionTitle")
        rh.addWidget(r_title)
        rh.addStretch(1)
        rh.addWidget(self.search)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(SPACE["md"])
        self.recent_box.setContentsMargins(0, 0, 0, 0)
        recent_holder = QWidget()
        recent_holder.setObjectName("recentHolder")
        recent_holder.setLayout(self.recent_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(recent_holder)
        scroll.setObjectName("recentScroll")
        self.empty = QLabel("No recent projects yet.\nCreate one, or try the FreeRTOS example in the simulator.")
        self.empty.setObjectName("emptyState")
        self.empty.setAlignment(Qt.AlignCenter)
        right = QVBoxLayout()
        right.addLayout(rh)
        right.addWidget(self.empty)
        right.addWidget(scroll, 1)
        self.cards: list[RecentCard] = []

        body = QHBoxLayout()
        body.setSpacing(SPACE["xxl"])
        body.addLayout(left, 5)
        body.addLayout(right, 6)
        content = QWidget()
        content.setMaximumWidth(1180)
        cl = QVBoxLayout(content)
        cl.setContentsMargins(SPACE["xxl"], SPACE["xxl"], SPACE["xxl"], SPACE["xl"])
        cl.setSpacing(SPACE["xxl"])
        cl.addWidget(self.banner)
        cl.addLayout(body, 1)
        foot = QLabel("Tip: every panel can be dragged, tabbed or floated · F7 build · F8 download · "
                      "Ctrl+F5 debug · View › Switch Light/Dark Theme")
        foot.setProperty("role", "muted")
        foot.setWordWrap(True)
        cl.addWidget(foot)
        # The page scrolls instead of insisting on its size, so the window (which also holds
        # the editors in this place) can shrink to a laptop screen.
        self.setObjectName("startPage")
        canvas = QWidget()
        canvas.setObjectName("startCanvas")
        row = QHBoxLayout(canvas)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(content, 30)
        row.addStretch(1)
        area = QScrollArea()
        area.setObjectName("startScroll")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(canvas)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)

    def refresh(self, recent: list[str], tools: list[tuple[str, bool]] | None = None) -> None:
        for label in self.findChildren(QLabel):
            name = label.property("iconName")
            if name:
                label.setPixmap(icon(name).pixmap(30, 30))
        if tools is not None:
            self.banner.set_tools(tools, self._tool_details())
        self.apply_readiness()
        for c in self.cards:
            c.deleteLater()
        self.cards = []
        while self.recent_box.count():
            self.recent_box.takeAt(0)
        for p in recent:
            card = RecentCard(p)
            if card.missing:
                card.clicked.connect(lambda p=p: self._remove_missing(p))
            else:
                card.clicked.connect(lambda p=p: self.window_.open_project(p))
            card.removeRequested.connect(self._remove)
            self.recent_box.addWidget(card)
            self.cards.append(card)
        self.recent_box.addStretch(1)
        self.empty.setVisible(not recent)
        self._filter(self.search.text())

    def _filter(self, text: str) -> None:
        t = text.strip().lower()
        for c in self.cards:
            c.setVisible(not t or t in c.search_text)

    # ------------------------------------------------------------ workflows
    def _toolchain(self):
        """The tools found so far, or ``None`` until the first answer (no card may claim a tool is missing)."""
        if not getattr(self.window_, "tools_known", True):
            return None
        return getattr(self.window_, "tc", None)

    def set_tools(self, tools: list[tuple[str, bool | None]]) -> None:
        """New discovery answer: update the pills and the workflow cards, keep everything else."""
        self.banner.set_tools(tools, self._tool_details())
        self.apply_readiness()

    def _tool_details(self) -> dict[str, str]:
        tc = self._toolchain()
        if tc is None:
            return {}
        engines = [row.name for row in workflows.environment(tc) if row.key in ("renode", "qemu") and row.found]
        missing = [workflows.tool_name(k) for k in ("renode", "qemu") if not workflows.present(tc, k)]
        text = ("Found: " + ", ".join(engines)) if engines else ""
        if engines and missing:
            text += " · not installed: " + ", ".join(missing)
        return {"Simulator": text} if text else {}

    def apply_readiness(self) -> None:
        """Name what each workflow is missing, from the tools found right now."""
        tc = self._toolchain()
        if tc is None:
            return
        self._readiness = {r.workflow.id: r for r in workflows.readiness(tc)}
        for wid, card in self.workflow_cards.items():
            r = self._readiness.get(wid)
            if r is None:
                continue
            card.note.setText(r.chip)
            card.note.setVisible(bool(r.chip))
            card.setProperty("blocked", not r.ready)
            card.note.setProperty("blocked", not r.ready)
            extra = ""
            if not r.ready:
                extra = (f"<br><br><b>{r.chip}.</b> Click to open the Tool Manager and install it.")
            elif r.notes:
                extra = "<br><br>" + "<br>".join(r.notes) + " (install it from the Tool Manager)."
            card.setToolTip(card.base_tip + extra)
            card.setAccessibleDescription(r.chip)
            for w in (card, card.note):
                w.style().unpolish(w)
                w.style().polish(w)

    def _launch(self, workflow_id: str) -> None:
        r = self._readiness.get(workflow_id)
        if r is not None and not r.ready:
            self._slots["tools"]()
            return
        self._slots[workflow_id]()

    def _remove_missing(self, path: str) -> None:
        from forgem.ui import message
        if message.confirm(self, "Project not found",
                           "This project was moved, renamed or deleted, so it cannot be opened.",
                           path, action="Remove from List", kind="warning",
                           window_title="Recent projects"):
            self._remove(path)

    def _remove(self, path: str) -> None:
        s = self.window_.settings
        s.recent_projects = [p for p in s.recent_projects if p != path]
        s.save()
        self.refresh(s.recent_projects)
