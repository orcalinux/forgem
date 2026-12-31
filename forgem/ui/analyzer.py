"""Logic Analyzer (oscilloscope) and live RTOS graphs.

While a debug session runs, a :class:`LiveHub` keeps one connection to the
debug server's memory side channel (see :mod:`forgem.debug.live`) and one
:class:`~forgem.debug.live.Sampler` that reads, without stopping the CPU:

* the signals added to the **Logic Analyzer** - variables, SVD registers,
  addresses; analog values or single bits;
* ``pxCurrentTCB`` / ``xTickCount`` for the **RTOS live graphs** - which task
  is observed, each task's share of observations, the tick rate and observed
  task changes.

:class:`ScopeView` draws lanes with QPainter: analog curves auto-scaled per
lane (min/max per pixel column, so long captures stay fast), digital signals
as square waves, a time axis, and a crosshair that shows every lane's value
under the mouse.  Wheel zooms the time window; *Pause* freezes the picture
while sampling goes on.
"""

from __future__ import annotations

import bisect
import functools
import math
import os
import json
import threading

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QColorDialog, QInputDialog, QComboBox, QCompleter, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QSizePolicy, QToolButton,
                               QPushButton, QSpinBox, QSplitter, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from forgem.debug import live
from forgem.ui import message, themes
from forgem.ui.analyzer_state import (Acquisition, AnalyzerControls, AnalyzerState, Link, derive,
                                      from_session_state)
from forgem.ui.icons import icon
from forgem.ui.widgets import AdaptiveLineEdit, icon_button, StateButton, set_state
from forgem.ui.layouts import ControlFlowLayout, control_group
from forgem.ui.design import SPACE

def series_color(spec: str | int) -> str:
    """A data-series colour from the theme: ``"@3"`` / ``3`` is series colour 3; other strings pass through."""
    series = themes.current().p.series
    if isinstance(spec, int):
        return series[spec % len(series)]
    if isinstance(spec, str) and spec.startswith("@") and spec[1:].isdigit():
        return series[int(spec[1:]) % len(series)]
    return spec or series[0]


def _mono_font(base: QFont, delta: float = -0.5) -> QFont:
    from forgem.ui import design
    f = QFont(base)
    f.setFamily(design.code_family())
    f.setPointSizeF(max(7.5, base.pointSizeF() + delta))
    return f
WINDOWS = [("0.5 s", 0.5), ("1 s", 1.0), ("2 s", 2.0), ("5 s", 5.0), ("10 s", 10.0), ("30 s", 30.0),
           ("60 s", 60.0)]
MIN_WINDOW_S, MAX_WINDOW_S = 0.05, 600.0


def window_label(seconds: float) -> str:
    """'450 ms', '3.2 s', '120 s': the label of a time span that is not a preset."""
    if seconds < 1.0:
        return f"{seconds * 1000:.0f} ms"
    return f"{seconds:.2g} s" if seconds < 10 else f"{seconds:.0f} s"


def nice_step(span: float, target: int = 8) -> float:
    raw = span / max(1, target)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def fmt_value(v: float, display_format: str = "decimal") -> str:
    if v != v:          # NaN
        return "—"
    if math.isinf(v):
        return str(v)
    if display_format in ("hex", "binary"):
        return format(int(v), "#x" if display_format == "hex" else "#b")
    if isinstance(v, int):
        return str(v)
    if float(v).is_integer() and abs(v) < 1e12:
        return f"{int(v)}"
    return f"{v:.4g}"


# ===================================================================== hub
class LiveHub(QObject):
    """One live-memory sampler per debug session, shared by the analyzer views.

    Nothing here waits for a sampler: stopping returns at once and the worker
    closes its side channel in the background, then ``_workerFinished`` (queued
    to this object's thread) re-derives the views.
    """

    stateChanged = Signal()
    _workerFinished = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.session = None
        self.project = None
        self.target = None
        self.sampler: live.Sampler | None = None
        self.recorded: live.Sampler | None = None    # the last session's samples, kept after it ends
        self.channel: tuple[str, int] | None = None
        self.users: set[str] = set()
        self.session_state = ""
        self._elf = None
        self._elf_mtime = 0.0
        self._elf_path = ""
        self.rate_hz = 200
        self._workerFinished.connect(self.stateChanged, Qt.QueuedConnection)

    def set_context(self, project, target=None) -> None:
        self.project, self.target = project, target
        self._elf = None
        self._elf_path = ""

    def set_session(self, session, project=None, target=None) -> None:
        previous = self.sampler
        if self.session is not None and previous is not None and hasattr(self.session, "samplingDiscontinuity"):
            self.session.samplingDiscontinuity.disconnect(self._sampling_discontinuity)
        self.stop_all()
        if previous is not None:
            previous.dispose()
        if session is None and previous is not None and previous.has_samples():
            self.recorded = previous          # disconnecting keeps the waveform to inspect and export
        elif session is not None:
            self.recorded = None
        self.session, self.project, self.target = session, project, target
        self.session_state = getattr(session, "state", "") if session is not None else ""
        self.channel = session.live_channel() if session is not None else None
        self.sampler = live.Sampler(functools.partial(live.connect, *self.channel), self.rate_hz,
                                    on_finished=self._worker_finished) if self.channel else None
        if session is not None and self.sampler is not None and hasattr(session, "samplingDiscontinuity"):
            session.samplingDiscontinuity.connect(self._sampling_discontinuity)
        self.stateChanged.emit()

    def _sampling_discontinuity(self, reason):
        if self.sender() is self.session and self.sampler is not None:
            self.sampler.discontinuity(reason)

    def _worker_finished(self) -> None:
        """Called on a sampler thread once its connection is closed."""
        try:
            self._workerFinished.emit()
        except RuntimeError:          # the hub was destroyed first (application exit)
            pass

    def set_session_state(self, state: str) -> None:
        """Target execution state (running/stopped); independent of acquisition."""
        if state != self.session_state:
            self.session_state = state
            self.stateChanged.emit()

    @property
    def available(self) -> bool:
        return self.sampler is not None

    @property
    def data(self) -> live.Sampler | None:
        """Where recorded samples live: the current sampler, or the ended session's."""
        return self.sampler or self.recorded

    def clear_recorded(self) -> None:
        if self.sampler:
            self.sampler.clear()
        self.recorded = None
        self.stateChanged.emit()

    def why_unavailable(self) -> str:
        if self.session is None:
            return "Start debugging (on a board with OpenOCD, or in the simulator) to sample live."
        if getattr(self.session, "attached", False) is True:
            return ("Live sampling is not available while attached to an external GDB server; values update "
                    "when the program halts.")
        return ("Live sampling needs OpenOCD or the simulator (pyOCD has no side channel); values update "
                "when the program halts.")

    def elf(self):
        """The firmware's ELF (symbols), re-read when it was rebuilt."""
        from forgem.core.elfinfo import ElfError, read_elf
        if not self.project:
            return None
        path = self.project.elf_path(self.target)
        try:
            m = os.path.getmtime(path)
            if self._elf is None or m != self._elf_mtime or path != self._elf_path:
                self._elf, self._elf_mtime = read_elf(path), m
                self._elf_path = path
        except (OSError, ElfError):
            return None
        return self._elf

    def acquire(self, who: str) -> None:
        if not self.sampler:
            return
        self.users.add(who)
        self.sampler.rate_hz = self.rate_hz
        self.sampler.start()
        self.stateChanged.emit()

    def release(self, who: str) -> None:
        self.users.discard(who)
        if not self.users and self.sampler:
            self.sampler.request_stop()
        self.stateChanged.emit()

    def stop_all(self) -> None:
        self.users.clear()
        if self.sampler:
            self.sampler.request_stop()
        self.stateChanged.emit()

    @property
    def running(self) -> bool:
        return bool(self.sampler and self.sampler.running)

    @property
    def closing(self) -> bool:
        """A stopped acquisition is still closing its side channel in the background."""
        return any(sampler is not None and sampler.closing for sampler in (self.sampler, self.recorded))


# ================================================================== scope
class ScopeView(QWidget):
    """Lanes of analog/digital traces against time."""

    LABEL_W = 168
    AXIS_H = 24
    windowChanged = Signal(float)       # the mouse wheel zoomed the time span

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.lanes: list[dict] = []      # {label, color, digital, times, values}
        self.window_s = 5.0
        self.end_time = 0.0               # right edge (seconds since start)
        self.follow = True
        self.hover_x: float | None = None
        self._pan_origin = None
        self.empty_title = "No signals yet"
        self.empty_text = "Type a variable, register bit or address above and press Enter, then Start while debugging."
        self.setMouseTracking(True)
        self.setMinimumHeight(140)

    def set_lanes(self, lanes: list[dict], now: float) -> None:
        self.lanes = lanes
        if self.follow:
            self.end_time = max(now, self.window_s * 0.98)
        self.update()

    # ------------------------------------------------------------ geometry
    def _lane_rects(self) -> list[QRectF]:
        """Every lane fits the view: digital lanes are slim, analog lanes share the rest."""
        rects = []
        y = 4.0
        w = self.width() - self.LABEL_W - 10
        gap = 4.0
        n_dig = sum(1 for x in self.lanes if x["digital"])
        n_ana = len(self.lanes) - n_dig
        free = self.height() - self.AXIS_H - 8 - gap * len(self.lanes)
        dig_h = max(22.0, min(34.0, free / max(1, len(self.lanes))))
        ana_h = max(34.0, min(160.0, (free - dig_h * n_dig) / max(1, n_ana)))
        for lane in self.lanes:
            h = dig_h if lane["digital"] else ana_h
            rects.append(QRectF(self.LABEL_W, y, w, h))
            y += h + gap
        return rects

    def _x_of(self, t: float, plot: QRectF) -> float:
        start = self.end_time - self.window_s
        return plot.left() + (t - start) / self.window_s * plot.width()

    def _t_of(self, x: float, plot: QRectF) -> float:
        return self.end_time - self.window_s + (x - plot.left()) / max(1.0, plot.width()) * self.window_s

    def empty_geometry(self) -> tuple[QRectF, QRectF]:
        """Measure the wrapped empty state; its body must never use a fixed text height."""
        width = max(1, self.width() - 2 * SPACE["xl"])
        heading = QFont(self.font())
        heading.setBold(True)
        flags = Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap
        title_height = QFontMetrics(heading).boundingRect(QRect(0, 0, width, 10000), flags,
                                                        self.empty_title).height()
        body_height = self.fontMetrics().boundingRect(QRect(0, 0, width, 10000), flags,
                                                     self.empty_text).height()
        top = max(SPACE["md"], (self.height() - title_height - SPACE["xs"] - body_height) / 2)
        return (QRectF(SPACE["xl"], top, width, title_height),
                QRectF(SPACE["xl"], top + title_height + SPACE["xs"], width, body_height))

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _event) -> None:  # noqa: N802
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(t.base))
        p.fillRect(QRectF(0, 0, self.LABEL_W, self.height()), QColor(t.panel))
        p.setPen(QColor(t.divider))
        p.drawLine(QPointF(self.LABEL_W - 0.5, 0), QPointF(self.LABEL_W - 0.5, self.height()))
        if not self.lanes:
            p.fillRect(self.rect(), QColor(t.base))
            title_box, body_box = self.empty_geometry()
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(t.text))
            p.drawText(title_box, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.empty_title)
            p.setFont(self.font())
            p.setPen(QColor(t.dim_text))
            p.drawText(body_box, Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.empty_text)
            return
        rects = self._lane_rects()
        plot_all = QRectF(self.LABEL_W, 0, self.width() - self.LABEL_W - 10, rects[-1].bottom() + 4)
        start = self.end_time - self.window_s
        step = nice_step(self.window_s)
        grid = QColor(t.text)
        grid.setAlpha(14)
        p.setPen(QPen(grid, 1))
        first = math.ceil(start / step) * step
        k = first
        while k <= self.end_time + 1e-9:
            x = self._x_of(k, plot_all)
            p.drawLine(QPointF(x, plot_all.top()), QPointF(x, plot_all.bottom()))
            k += step
        hover_t = self._t_of(self.hover_x, plot_all) if self.hover_x is not None else None
        mono = _mono_font(self.font())
        for n, (lane, r) in enumerate(zip(self.lanes, rects)):
            color = QColor(series_color(lane["color"]))
            # lanes are rows separated by a hairline, not boxes
            p.setPen(QPen(QColor(t.divider), 1))
            y_sep = r.bottom() + 2.5
            p.drawLine(QPointF(0, y_sep), QPointF(self.width(), y_sep))
            p.fillRect(QRectF(0, r.top() + 4, 3, r.height() - 8), color)
            times, values = lane["times"], lane["values"]
            i0 = max(0, bisect.bisect_left(times, start) - 1)
            i1 = min(len(times), bisect.bisect_right(times, self.end_time) + 1)
            ts, vs = times[i0:i1], values[i0:i1]
            label_val = vs[-1] if vs else float("nan")
            if hover_t is not None and times:
                j = bisect.bisect_right(times, hover_t) - 1
                label_val = values[j] if j >= 0 else float("nan")
            # label column: name and the value now (or under the crosshair)
            shown = (("HIGH" if label_val == 1 else "LOW" if label_val == 0 else "—") if lane["digital"]
                     else fmt_value(label_val, lane.get("format", "decimal")))
            p.setFont(self.font())
            if r.height() < 38:      # slim lane: name left, value right, one line
                p.setPen(color)
                p.drawText(QRectF(8, r.top(), self.LABEL_W - 70, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                           lane["label"])
                p.setPen(QColor(t.text))
                p.setFont(mono)
                p.drawText(QRectF(self.LABEL_W - 66, r.top(), 58, r.height()), Qt.AlignRight | Qt.AlignVCenter,
                           shown)
            else:
                p.setPen(color)
                p.drawText(QRectF(8, r.top(), self.LABEL_W - 14, 18), Qt.AlignLeft | Qt.AlignVCenter, lane["label"])
                p.setPen(QColor(t.text))
                p.setFont(mono)
                p.drawText(QRectF(8, r.top() + 17, self.LABEL_W - 14, 18), Qt.AlignLeft | Qt.AlignVCenter, shown)
            if not ts:
                continue
            pen = QPen(color, 1.6)
            p.setPen(pen)
            inner = r.adjusted(2, 6, -2, -6)
            if lane["digital"]:
                hi, lo = inner.top() + 4, inner.bottom() - 4
                path = QPainterPath()
                fill = QPainterPath()
                prev_y = None
                for tt, vv in zip(ts, vs):
                    x = min(max(self._x_of(tt, r), r.left()), r.right())
                    y = hi if vv else lo
                    if prev_y is None:
                        path.moveTo(x, y)
                    else:
                        path.lineTo(x, prev_y)
                        path.lineTo(x, y)
                    prev_y = y
                path.lineTo(min(self._x_of(ts[-1], r), r.right()), prev_y)
                fill.addPath(path)
                p.drawPath(path)
            else:
                finite = [value for value in vs if math.isfinite(value)]
                if not finite:
                    continue
                vmin, vmax = min(finite), max(finite)
                scale = 1 if math.isfinite(vmax - vmin) else 0.5
                span = vmax * scale - vmin * scale

                def y_of(v):
                    if span == 0:
                        return inner.center().y()
                    relative = (v * scale - vmin * scale) / span
                    return inner.bottom() - (relative + 0.08) / 1.16 * inner.height()
                # min/max per pixel column keeps big captures fast and spikes visible
                cols: dict[int, list[float]] = {}
                order: list[int | None] = []
                for tt, vv in zip(ts, vs):
                    if not math.isfinite(vv):
                        if order and order[-1] is not None:
                            order.append(None)
                        continue
                    x = int(self._x_of(tt, r))
                    if x not in cols:
                        cols[x] = [vv, vv, vv]
                        order.append(x)
                    else:
                        c = cols[x]
                        c[0] = min(c[0], vv)
                        c[1] = max(c[1], vv)
                        c[2] = vv
                path = QPainterPath()
                move = True
                for x in order:
                    if x is None:
                        move = True
                        continue
                    lo_v, hi_v, last = cols[x]
                    xx = min(max(float(x), r.left()), r.right())
                    if move:
                        path.moveTo(xx, y_of(lo_v))
                        move = False
                    else:
                        path.lineTo(xx, y_of(lo_v))
                    if hi_v != lo_v:
                        path.lineTo(xx, y_of(hi_v))
                    path.lineTo(xx, y_of(last))
                p.setClipRect(r)
                p.drawPath(path)
                p.setClipping(False)
                p.setPen(QColor(t.dim_text))
                p.setFont(mono)
                p.drawText(QRectF(r.right() - 90, r.top() + 2, 86, 14), Qt.AlignRight, fmt_value(vmax))
                p.drawText(QRectF(r.right() - 90, r.bottom() - 16, 86, 14), Qt.AlignRight, fmt_value(vmin))
        # time axis
        p.setFont(mono)
        p.setPen(QColor(t.muted_text))
        y_axis = rects[-1].bottom() + 4
        k = first
        while k <= self.end_time + 1e-9:
            x = self._x_of(k, plot_all)
            p.drawText(QRectF(x - 40, y_axis, 80, 16), Qt.AlignCenter, f"{k:.3g} s")
            k += step
        if self.hover_x is not None and plot_all.left() <= self.hover_x <= plot_all.right():
            p.setPen(QPen(QColor(t.accent), 1, Qt.DashLine))
            p.drawLine(QPointF(self.hover_x, 0), QPointF(self.hover_x, y_axis))
            p.drawText(QRectF(self.hover_x + 4, y_axis, 90, 16), Qt.AlignLeft, f"t={hover_t:.4f} s")

    # ---------------------------------------------------------------- mouse
    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        x = event.position().x()
        if self._pan_origin is not None:
            original_x, original_end = self._pan_origin
            width = max(1, self.width() - self.LABEL_W - 10)
            self.end_time = max(0, original_end - (x - original_x) * self.window_s / width)
        self.hover_x = x if x > self.LABEL_W else None
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and not self.follow and event.position().x() > self.LABEL_W:
            self._pan_origin = (event.position().x(), self.end_time)
            self.setCursor(Qt.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._pan_origin = None
        self.unsetCursor()
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hover_x = None
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        factor = 0.8 if event.angleDelta().y() > 0 else 1.25
        self.window_s = min(MAX_WINDOW_S, max(MIN_WINDOW_S, self.window_s * factor))
        self.windowChanged.emit(self.window_s)
        self.update()


# ============================================================ logic analyzer
class LogicAnalyzer(QWidget):
    """Keil-style logic analyzer: plot variables, register bits and addresses live."""

    helpRequested = Signal()
    configurationChanged = Signal()

    def __init__(self, hub: LiveHub, svd_provider=None, decl_provider=None, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.svd_provider = svd_provider or (lambda: None)
        self.decl_provider = decl_provider or (lambda: {})
        self.signals: list[live.Signal] = []
        self.paused = False

        self.entry = AdaptiveLineEdit(("Add signal: g_counter · g_flags.3 (one bit) · GPIOC.ODR.13 · 0x4001100C",
                                       "Add signal: g_counter · g_flags.3 · GPIOC.ODR.13",
                                       "Add signal: g_counter",
                                       "Add signal…"))
        self.entry.setToolTip("<b>Add a signal</b><br>A global or static variable (<code>g_ticks</code>), one bit "
                              "of it (<code>g_flags.3</code>), a peripheral register from the SVD file "
                              "(<code>GPIOC.ODR</code>, or <code>GPIOC.ODR.13</code> for pin 13) or an address "
                              "(<code>0x20000100</code>, <code>*(uint16_t *)0x40012C24</code>).")
        self.entry.returnPressed.connect(self.add_from_entry)
        self.entry.setClearButtonEnabled(True)
        add = QPushButton("Add")
        add.setToolTip("Add the signal to the analyzer")
        add.clicked.connect(self.add_from_entry)
        self.run_btn = StateButton(("Start", "Stop"))
        self.run_btn.setProperty("primary", True)
        self.run_btn.clicked.connect(self.toggle_run)
        self.pause_btn = StateButton(("Pause View", "Resume View"))
        self.pause_btn.setCheckable(True)
        self.pause_btn.toggled.connect(self._pause)
        self._controls = None
        self.clear_btn = clear = icon_button("clear", "Clear recording: delete every sample recorded so far")
        clear.clicked.connect(self.clear)
        self.export_btn = export = icon_button("export", "Export samples: legacy CSV or versioned observations")
        export.clicked.connect(self.export)
        self.window = QComboBox()
        for label, secs in WINDOWS:
            self.window.addItem(label, secs)
        self.window.setCurrentIndex(3)
        self.window.setToolTip("Time span shown (mouse wheel over the plot zooms too)")
        self.window.currentIndexChanged.connect(self._window_changed)
        self.rate = QSpinBox()
        self.rate.setRange(5, 2000)
        self.rate.setValue(200)
        self.rate.setSuffix(" Hz")
        self.rate.setToolTip("Wanted samples per second (the real rate depends on the probe or simulator)")
        self.rate.valueChanged.connect(lambda v: setattr(self.hub, "rate_hz", v))
        self.status = QLabel()
        self.status.setProperty("role", "muted")
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # long text never widens the panel

        bar = QWidget()
        bar.setObjectName("panelBar")
        top = ControlFlowLayout(bar)
        signal_group, execution_group, format_group = QWidget(), QWidget(), QWidget()
        signal_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        signal_row, execution_row, format_row = [QHBoxLayout(group)
                                               for group in (signal_group, execution_group, format_group)]
        for row in (signal_row, execution_row, format_row):
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(SPACE["sm"])
        for b in (add, self.run_btn, self.pause_btn):
            b.setProperty("compact", True)           # an instrument bar: tight but even buttons
        signal_row.addWidget(self.entry, 1)
        signal_row.addWidget(add)
        execution_row.addWidget(self.run_btn)
        execution_row.addWidget(self.pause_btn)
        execution_row.addWidget(clear)
        format_row.addWidget(self.window)
        format_row.addWidget(self.rate)
        format_row.addWidget(export)
        self.tools = icon_button("more", "More actions: zoom, signal profiles and the Logic Analyzer guide")
        self.tools.setPopupMode(QToolButton.InstantPopup)
        tools_menu = QMenu(self.tools)
        tools_menu.addAction(icon("plus"), "Zoom in", lambda: self.zoom(0.8))
        tools_menu.addAction(icon("minus"), "Zoom out", lambda: self.zoom(1.25))
        tools_menu.addAction(icon("expand_all"), "Fit recorded data", self.fit_data)
        tools_menu.addAction(icon("forward"), "Follow latest samples", self.follow_latest)
        tools_menu.addSeparator()
        tools_menu.addAction(icon("open"), "Import visualization profile…", self.import_profile)
        tools_menu.addAction(icon("save"), "Export visualization profile…", self.export_profile)
        tools_menu.addSeparator()
        tools_menu.addAction(icon("help"), "Logic Analyzer Guide", self.helpRequested.emit)
        self.tools.setMenu(tools_menu)
        format_row.addWidget(self.tools)
        for group in (signal_group, execution_group, format_group):
            top.addWidget(group)

        from forgem.ui.widgets import flat_tree
        self.list = flat_tree(["Signal", "Address", "Type", "Value"])
        self.list.setRootIsDecorated(False)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemChanged.connect(self._item_changed)
        self.list.setToolTip("Right-click a signal to change how it is shown or to remove it")
        self.list.setMaximumWidth(380)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # columns squeeze; values elide
        hdr = self.list.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, hdr.ResizeMode.Stretch)
        for col in (1, 3):
            hdr.setSectionResizeMode(col, hdr.ResizeMode.ResizeToContents)
        self.list.setMinimumWidth(120)
        self.scope = ScopeView()
        self.scope.windowChanged.connect(lambda _s: self._sync_window_combo())
        split = QSplitter()
        split.setHandleWidth(1)
        split.addWidget(self.list)
        split.addWidget(self.scope)
        split.setStretchFactor(1, 1)
        split.setSizes([340, 1000])
        split.setCollapsible(0, True)
        self.footer = QWidget()
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(SPACE["lg"], SPACE["xs"], SPACE["lg"], SPACE["xs"])
        foot.addWidget(self.status)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(bar)
        lay.addWidget(split, 1)
        lay.addWidget(self.footer)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self.hub.stateChanged.connect(self._update_state)
        self.window.currentIndexChanged.connect(lambda: self.configurationChanged.emit())
        self.rate.valueChanged.connect(lambda: self.configurationChanged.emit())
        self._update_state()

    def _window_changed(self, *_args) -> None:
        if self.window.currentData() is not None:
            self.set_window(self.window.currentData())

    def set_window(self, seconds: float) -> None:
        """The one way the visible time span changes; the selector always shows it."""
        self.scope.window_s = max(MIN_WINDOW_S, min(MAX_WINDOW_S, float(seconds)))
        self._sync_window_combo()
        self.scope.update()

    def _sync_window_combo(self) -> None:
        seconds = self.scope.window_s
        index = next((i for i, (_label, value) in enumerate(WINDOWS) if abs(value - seconds) < 1e-9), -1)
        changed = index != self.window.currentIndex() or index < 0
        self.window.blockSignals(True)
        if self.window.count() > len(WINDOWS):
            self.window.removeItem(len(WINDOWS))
        if index < 0:
            self.window.addItem(window_label(seconds), seconds)
            self.window.setItemData(len(WINDOWS), "Custom span set by zooming or Fit recorded data",
                                    Qt.ToolTipRole)
            index = len(WINDOWS)
        self.window.setCurrentIndex(index)
        self.window.blockSignals(False)
        if changed:
            self.configurationChanged.emit()

    # ------------------------------------------------------------- signals
    def add_from_entry(self) -> None:
        text = self.entry.text().strip()
        if not text:
            return
        try:
            sig = live.resolve_signal(text, self.hub.elf(), self.svd_provider(), self.decl_provider())
        except live.LiveError as exc:
            message.info(self, "Signal not added", str(exc), window_title="Logic Analyzer")
            return
        self.add_signal(sig)
        self.entry.clear()

    def add_signal(self, sig: live.Signal) -> None:
        if any(s.label == sig.label for s in self.signals):
            return
        sig.color = sig.color or f"@{len(self.signals)}"
        sig.expression = sig.expression or sig.label
        if self.hub.sampler:
            try:
                self.hub.sampler.add(sig)
            except live.LiveError as exc:
                message.info(self, "Signal not added", str(exc), window_title="Logic Analyzer")
                return
        self.signals.append(sig)
        it = QTreeWidgetItem([sig.label, f"0x{sig.address:08X}",
                              f"bit {sig.bit}" if sig.digital else f"{sig.kind} {8 * sig.size}-bit", ""])
        it.setForeground(0, QColor(series_color(sig.color)))
        it.setFont(1, _mono_font(self.list.font(), 0))
        it.setFont(3, _mono_font(self.list.font(), 0))
        it.setTextAlignment(3, Qt.AlignRight | Qt.AlignVCenter)
        it.setToolTip(0, f"{sig.label} at 0x{sig.address:08X}, {sig.size} byte(s)")
        it.setToolTip(1, it.text(1))
        it.setToolTip(2, it.text(2))
        it.setData(0, Qt.UserRole, sig.label)
        it.setText(0, sig.display_label or sig.label)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(0, Qt.Checked if sig.enabled else Qt.Unchecked)
        self.list.addTopLevelItem(it)
        self._update_state()
        self.configurationChanged.emit()

    def _item_changed(self, item, column) -> None:
        if column != 0:
            return
        signal = next((signal for signal in self.signals if signal.label == item.data(0, Qt.UserRole)), None)
        if signal:
            signal.enabled = item.checkState(0) == Qt.Checked
            self._update_state()
            self.configurationChanged.emit()

    def profile(self) -> dict:
        from forgem.core.visualization import make_profile
        return make_profile(self.signals, self.scope.window_s, self.rate.value())

    def load_profile(self, data: dict) -> None:
        from forgem.core.visualization import resolve_profile
        signals, window, rate = resolve_profile(data, self.hub.elf(), self.svd_provider(), self.decl_provider())
        if "analyzer" in self.hub.users:
            self.hub.release("analyzer")
        for signal in list(self.signals):
            self.remove_signal(signal.label)
        for signal in signals:
            self.add_signal(signal)
        self.rate.setValue(rate)
        self.set_window(window)
        self.pause_btn.setChecked(False)
        self.scope.update()
        self.configurationChanged.emit()

    def import_profile(self) -> None:
        from forgem.core.visualization import read_profile
        path, _ = QFileDialog.getOpenFileName(self, "Import visualization profile", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.load_profile(read_profile(path))
        except (OSError, ValueError) as exc:
            message.warning(self, "Profile not loaded", str(exc))

    def export_profile(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export visualization profile", "signals.json", "JSON (*.json)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as stream:
                    json.dump(self.profile(), stream, indent=2)
            except OSError as exc:
                message.error(self, "Profile not saved", str(exc))

    def zoom(self, factor: float) -> None:
        self.set_window(self.scope.window_s * factor)

    def fit_data(self) -> None:
        self._tick(force=True)
        times = [value for lane in self.scope.lanes for value in (lane["times"][:1] + lane["times"][-1:])]
        if not times:
            return
        if self.pause_btn.isEnabled():
            self.pause_btn.setChecked(True)      # live: stop following so the fitted span stays put
        self.scope.follow = False
        self.set_window((max(times) - min(times)) * 1.05)
        self.scope.end_time = max(times) + self.scope.window_s * 0.02
        self.scope.update()

    def follow_latest(self) -> None:
        self.pause_btn.setChecked(False)
        self.scope.follow = True
        self._tick(force=True)

    def retheme(self) -> None:
        for i in range(self.list.topLevelItemCount()):
            it = self.list.topLevelItem(i)
            sig = next((s for s in self.signals if s.label == it.data(0, Qt.UserRole)), None)
            if sig:
                it.setForeground(0, QColor(series_color(sig.color)))
        self._update_state()
        self.scope.update()

    def remove_signal(self, label: str) -> None:
        self.signals = [s for s in self.signals if s.label != label]
        if self.hub.sampler:
            self.hub.sampler.remove(label)
        for i in range(self.list.topLevelItemCount()):
            if self.list.topLevelItem(i).data(0, Qt.UserRole) == label:
                self.list.takeTopLevelItem(i)
                break
        self._update_state()
        self.configurationChanged.emit()

    def _menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if not it:
            return
        sig = next(s for s in self.signals if s.label == it.data(0, Qt.UserRole))
        m = QMenu(self)
        m.addAction(icon("settings"), "Rename display label…", lambda: self.rename_signal(sig))
        m.addAction(icon("info"), "Signal details", lambda: message.info(
            self, sig.display_label or sig.label,
            f"Expression: {sig.expression}\nAddress: 0x{sig.address:08X}\n"
            f"{sig.size * 8}-bit {sig.kind}; bit offset {sig.bit}\n"
            "Source: sampled live memory. Host timestamps; reads are sequential."))
        m.addAction(icon("find_prev"), "Move up", lambda: self.move_signal(sig, -1))
        m.addAction(icon("find_next"), "Move down", lambda: self.move_signal(sig, 1))
        m.addAction(icon("analyzer"), "Waveform color…", lambda: self.choose_color(sig))
        formats = m.addMenu("Value format")
        for name in ("decimal", "hex", "binary"):
            action = formats.addAction(name.capitalize())
            action.setCheckable(True)
            action.setChecked(sig.display_format == name)
            action.setEnabled(name == "decimal" or sig.kind != "float" or sig.bit >= 0)
            action.triggered.connect(lambda checked=False, value=name: self.set_format(sig, value))
        m.addSeparator()
        for kind in ("unsigned", "signed", "float"):
            a = m.addAction(f"Show as {kind}")
            a.setEnabled(kind != "float" or sig.size in (4, 8))
            a.setCheckable(True)
            a.setChecked(sig.kind == kind and not sig.digital)
            a.triggered.connect(lambda _c=False, k=kind: self._retype(sig, k, -1))
        bits = m.addMenu("Show one bit (digital)")
        for b in range(8 * sig.size):
            a = bits.addAction(f"bit {b}")
            a.triggered.connect(lambda _c=False, b=b: self._retype(sig, sig.kind, b))
        m.addSeparator()
        m.addAction(icon("close"), "Remove", lambda: self.remove_signal(sig.label))
        m.exec(self.list.viewport().mapToGlobal(pos))
        m.deleteLater()

    def rename_signal(self, signal: live.Signal) -> None:
        label, ok = QInputDialog.getText(self, "Signal display label", "Label:",
                                        text=signal.display_label or signal.label)
        if ok and label.strip():
            signal.display_label = label.strip()[:256]
            self._rebuild_list()

    def move_signal(self, signal: live.Signal, delta: int) -> None:
        old = self.signals.index(signal)
        new = max(0, min(len(self.signals) - 1, old + delta))
        self.signals.insert(new, self.signals.pop(old))
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        signals = list(self.signals)
        self.list.clear()
        self.signals.clear()
        for signal in signals:
            self.add_signal(signal)

    def choose_color(self, signal: live.Signal) -> None:
        color = QColorDialog.getColor(QColor(series_color(signal.color)), self, "Waveform color")
        if color.isValid():
            signal.color = color.name()
            self.retheme()
            self._tick()
            self.configurationChanged.emit()

    def set_format(self, signal: live.Signal, name: str) -> None:
        if signal.kind == "float" and signal.bit < 0 and name != "decimal":
            return
        signal.display_format = name
        self._tick()
        self.configurationChanged.emit()

    def _retype(self, sig: live.Signal, kind: str, bit: int) -> None:
        if kind == "float" and sig.size not in (4, 8):
            return
        sig.kind, sig.bit = kind, bit
        if kind == "float" and bit < 0:
            sig.display_format = "decimal"
        for i in range(self.list.topLevelItemCount()):
            it = self.list.topLevelItem(i)
            if it.data(0, Qt.UserRole) == sig.label:
                it.setText(2, f"bit {bit}" if bit >= 0 else f"{kind} {8 * sig.size}-bit")
        if self.hub.sampler:      # recorded values were decoded the old way: start fresh
            self.hub.sampler.clear()
        sig.bit_width = 1
        self.configurationChanged.emit()

    # ---------------------------------------------------------- run / view
    def toggle_run(self) -> None:
        if not self.hub.available:
            message.info(self, "Live sampling is not available", self.hub.why_unavailable(), window_title="Logic Analyzer")
            return
        if self.analyzer_state().acquisition is Acquisition.ACTIVE:
            self.hub.release("analyzer")
        else:
            self.hub.users.discard("analyzer")      # a failed run left its claim behind: start afresh
            from forgem.core.visualization import resolve_profile
            try:
                resolved, _window, _rate = resolve_profile(self.profile(), self.hub.elf(), self.svd_provider(),
                                                           self.decl_provider())
            except ValueError as exc:
                message.warning(self, "Signals need attention", str(exc))
                return
            for old, current in zip(self.signals, resolved):
                if (old.address, old.size) != (current.address, current.size):
                    self.hub.sampler.remove(old.label)
                    old.address, old.size = current.address, current.size
            self._rebuild_list()
            for s in self.signals:
                if not any(t.signal.label == s.label for t in self.hub.sampler.traces):
                    try:
                        self.hub.sampler.add(s)
                    except live.LiveError as exc:
                        self._say(str(exc))
                        return
            self.follow_latest()
            self.hub.acquire("analyzer")

    def _pause(self, on: bool) -> None:
        self.paused = on
        self.scope.follow = not on
        if not on:
            self._tick(force=True)
        self._apply_controls()

    def clear(self) -> None:
        self.hub.clear_recorded()
        self._tick()

    def export(self) -> None:
        data = self.hub.data
        if not data or (hasattr(self, "_export_loader") and self._export_loader.pending):
            return
        path, selected = QFileDialog.getSaveFileName(self, "Export samples", "analyzer.csv",
                                                   "CSV (*.csv);;Observations v1 (*.jsonl)")
        if path:
            from forgem.ui.health_model import LatestLoad
            if not hasattr(self, "_export_loader"):
                def write(snapshot):
                    sampler, destination, versioned, cancel = snapshot
                    count = (sampler.export_observations(destination, cancel) if versioned
                             else sampler.export_csv(destination, cancel))
                    return count, destination
                self._export_loader = LatestLoad(self, write, "forgem-sample-export")
                self._export_loader.found.connect(self._export_finished)
                self._export_loader.failed.connect(self._export_failed)
                self._export_cancel_slot = [None]
                self.destroyed.connect(lambda *_args, slot=self._export_cancel_slot: slot[0].set()
                                       if slot[0] is not None else None)
            self._export_cancel = threading.Event()
            self._export_cancel_slot[0] = self._export_cancel
            self._export_session = self.hub.session
            self._export_loader.request((data, path, selected.startswith("Observations"), self._export_cancel))
            self.export_btn.setEnabled(False)
            self._say("Exporting samples…")

    def _export_finished(self, result):
        self._apply_controls()
        self._say(f"{result[0]} samples written to {result[1]}")

    def _export_failed(self, exc):
        self._apply_controls()
        message.error(self, "Samples not exported", str(exc))

    def cancel_export(self, closing=False):
        if hasattr(self, "_export_loader"):
            self._export_cancel.set()
            if closing:
                self._export_loader.close()
            else:
                self._export_loader.cancel()
                self._apply_controls()
                self._say("Sample export cancelled")

    def closeEvent(self, event):
        self.cancel_export()
        super().closeEvent(event)

    def _say(self, text: str) -> None:
        """The one-line status under the plot; the line goes away when there is nothing to say."""
        self.status.setText(text)
        self.footer.setVisible(bool(text))

    def analyzer_state(self) -> AnalyzerState:
        """The facts every control is derived from (see ``analyzer_state``)."""
        hub = self.hub
        wanted = "analyzer" in hub.users
        error = hub.sampler.error if hub.sampler is not None else ""
        if wanted and hub.running:
            acquisition = Acquisition.ACTIVE
        elif wanted and error:
            acquisition = Acquisition.FAILED
        else:
            acquisition = Acquisition.IDLE
        if hub.session is None:
            link = Link.DISCONNECTED
        else:
            link = Link.CONNECTED if hub.available else Link.NO_CHANNEL
        data = hub.data
        return AnalyzerState(link=link, target=from_session_state(hub.session_state), acquisition=acquisition,
                             view_paused=self.paused, enabled_signals=sum(s.enabled for s in self.signals),
                             signals=len(self.signals), recorded=bool(data and data.has_samples()),
                             channel=hub.channel[0] if hub.channel else "", error=error, closing=hub.closing)

    def _apply_controls(self) -> AnalyzerControls:
        state = self.analyzer_state()
        c = derive(state, self.hub.why_unavailable())
        accent = themes.current().p.text_on_accent
        active = state.acquisition is Acquisition.ACTIVE
        set_state(self.run_btn, "primary", not active)
        set_state(self.run_btn, "variant", "danger" if active else "")
        self.run_btn.setText(c.start_text)
        self.run_btn.setIcon(icon(c.start_icon, themes.current().p.error if active else accent))
        self.run_btn.setToolTip(c.start_tooltip)
        self.run_btn.setEnabled(c.start_enabled)
        if self.pause_btn.isChecked() != c.pause_checked:
            self.pause_btn.blockSignals(True)
            self.pause_btn.setChecked(c.pause_checked)
            self.pause_btn.blockSignals(False)
            self.paused = c.pause_checked
            if not self.paused and state.acquisition is Acquisition.ACTIVE:
                self.scope.follow = True
        self.pause_btn.setEnabled(c.pause_enabled)
        self.pause_btn.setText(c.pause_text)
        self.pause_btn.setIcon(icon(c.pause_icon))
        self.pause_btn.setToolTip(c.pause_tooltip)
        self.clear_btn.setEnabled(c.clear_enabled)
        self.export_btn.setEnabled(c.export_enabled and not
                                   (hasattr(self, "_export_loader") and self._export_loader.pending))
        self.scope.empty_title, self.scope.empty_text = c.empty_title, c.empty_text
        self._acquisition = state.acquisition
        self._controls = c
        return c

    def _update_state(self) -> None:
        if (hasattr(self, "_export_loader") and self._export_loader.pending and
                self._export_session is not self.hub.session):
            self.cancel_export()
        c = self._apply_controls()
        if self._acquisition is Acquisition.ACTIVE:
            self.timer.start()
        else:
            self.timer.stop()
            self._tick()
            self._say(c.status + self._retention_note(self.hub.data))
        self.scope.update()
        if self.hub.sampler is not None:
            for s in self.signals:     # a new session: keep the same signals
                if not any(t.signal.label == s.label for t in self.hub.sampler.traces):
                    try:
                        self.hub.sampler.add(s)
                    except live.LiveError as exc:
                        self._say(str(exc))
                        break

    def _tick(self, force: bool = False) -> None:
        smp = self.hub.data
        lanes = []
        now = 0.0
        if getattr(self, "_acquisition", None) is Acquisition.ACTIVE and not self.hub.running:
            self._update_state()      # the sampler stopped by itself (error or target gone)
            return
        if self._controls is not None and bool(smp and smp.has_samples()) != self._controls.export_enabled:
            self._apply_controls()    # the first samples arrived (or were cleared): Clear and Export follow the data
        for s in self.signals:
            times, values = smp.snapshot(s.label) if smp else ([], [])
            if times:
                now = max(now, times[-1])
            if s.enabled:
                lanes.append({"label": s.display_label or s.label, "color": s.color, "digital": s.digital, "times": times,
                              "values": values, "format": s.display_format})
            for i in range(self.list.topLevelItemCount()):
                it = self.list.topLevelItem(i)
                if it.data(0, Qt.UserRole) == s.label:
                    it.setText(3, fmt_value(values[-1], s.display_format) if values else "")
                    it.setToolTip(3, it.text(3))
        if not self.paused or force:
            self.scope.set_lanes(lanes, now)
        if smp and smp.running and getattr(self, "_acquisition", None) is Acquisition.ACTIVE:
            note = " · simulated time runs faster than real time" if self.hub.channel[0] in ("qemu", "renode") \
                else ""
            if self.hub.session_state == "stopped":
                note += " · target halted: values hold"
            if self.paused:
                note += " · view paused"
            self._say(f"● Live via {smp.backend or self.hub.channel[0]} · {smp.actual_rate:.0f} "
                                f"effective rounds/s · requested {self.hub.rate_hz} Hz · {smp.samples:,} rounds"
                                f"{note}{self._retention_note(smp)}")

    @staticmethod
    def _retention_note(sampler) -> str:
        if sampler is None:
            return ""
        facts = sampler.accounting()
        window = facts["retained_window_ns"]
        if window is None:
            duration = 0
        else:
            duration = (window[1] - window[0]) / 1e9
        budget = f" ({facts['budget_evicted_rounds']:,} budget)" if facts["budget_evicted_rounds"] else ""
        return (f" · retained {facts['retained']:,} rounds / {duration:.2f} s"
                f" · {facts['evicted']:,} evicted{budget} · source loss unknown")


# ============================================================== RTOS graphs
class RtosGraphs(QWidget):
    """Live FreeRTOS graphs: running task over time, CPU share, tick count/rate."""

    def __init__(self, hub: LiveHub, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.rt: live.RtosSampler | None = None
        self.window_s = 2.0
        self.run_btn = StateButton(("Start Live Graphs", "Stop Live Graphs"))
        self.run_btn.setProperty("primary", True)
        self.run_btn.setIcon(icon("play", themes.current().p.text_on_accent))
        self.run_btn.setToolTip("Sample which task runs (pxCurrentTCB) and the tick count while the program runs")
        self.run_btn.clicked.connect(self.toggle)
        self.window = QComboBox()
        for label, secs in WINDOWS[:6]:
            self.window.addItem(label, secs)
        self.window.setCurrentIndex(2)
        self.window.currentIndexChanged.connect(lambda _i: setattr(self, "window_s", self.window.currentData()))
        self.window.setToolTip("Time span of the task timeline")
        self.clear_btn = QPushButton("Clear History")
        self.clear_btn.setIcon(icon("clear"))
        self.clear_btn.setToolTip("Clear only recorded task observations and tick history. The target is not reset.")
        self.clear_btn.clicked.connect(self.clear_history)
        self.help_btn = icon_button("help", "FreeRTOS sampled live graphs help")
        self.help_btn.clicked.connect(lambda: QWidget.window(self).show_help("freertos")
                                     if hasattr(QWidget.window(self), "show_help") else None)
        self.info = QLabel("Start debugging a FreeRTOS program, then start the live graphs.")
        self.info.setProperty("role", "secondary")
        self.info.setWordWrap(True)
        top = ControlFlowLayout()
        top.addWidget(control_group(self.run_btn, self.clear_btn))
        top.addWidget(control_group(QLabel("Window"), self.window))
        top.addWidget(control_group(self.help_btn))
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setAccessibleName("RTOS graph acquisition state")
        self.rate = QLabel()
        self.rate.setWordWrap(True)
        self.rate.setProperty("role", "secondary")
        self.canvas = _RtosCanvas(self)
        from PySide6.QtWidgets import QFrame, QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.canvas)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SPACE["md"])
        lay.addLayout(top)
        details = QWidget()
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(SPACE["md"], 0, SPACE["md"], 0)
        detail_layout.setSpacing(SPACE["xs"])
        detail_layout.addWidget(self.status)
        detail_layout.addWidget(self.info)
        detail_layout.addWidget(self.rate)
        lay.addWidget(details)
        lay.addWidget(scroll, 1)
        self._recording_session = None
        self._name_request = None
        self._name_offset_value = None
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._tick)
        self.hub.stateChanged.connect(self._state)
        self._state()

    def toggle(self) -> None:
        if "rtos" in self.hub.users and self.hub.running:
            if self.rt is not None:
                self.rt.discontinuity("RTOS sampling stopped")
            if self.hub.sampler:
                self.hub.sampler.extra_reads = [reader for reader in self.hub.sampler.extra_reads if reader is not self.rt]
            self.hub.release("rtos")
            return
        if not self.hub.available:
            message.info(self, "Live sampling is not available", self.hub.why_unavailable(),
                         window_title="RTOS live graphs")
            return
        elf = self.hub.elf()
        syms = elf.symbols if elf else {}
        if "pxCurrentTCB" not in syms:
            message.info(self, "No FreeRTOS kernel in this program",
                         "The RTOS graphs need FreeRTOS (the symbol pxCurrentTCB was not found).",
                         window_title="RTOS live graphs")
            return
        tick = syms.get("xTickCount")
        if self._recording_session is not self.hub.session or self.rt is None:
            self.rt = live.RtosSampler(syms["pxCurrentTCB"].value, tick.value if tick else 0,
                                      self._name_offset_value)
            self._recording_session = self.hub.session
        self.hub.sampler.extra_reads = [f for f in self.hub.sampler.extra_reads
                                        if not isinstance(f, live.RtosSampler)] + [self.rt]
        self.hub.acquire("rtos")

    def _resolve_names(self) -> None:
        """Resolve the TCB field only from debug metadata; never guess a struct layout."""
        s = self.hub.session
        if s is not None and s.state == "stopped" and self._name_request is not s:
            self._name_request = s
            def got(rec):
                if s is not self.hub.session:
                    return
                if not rec.is_error:
                    try:
                        offset = int(str(rec.results.get("value", "")).split()[0], 0)
                        if not 0 <= offset <= 65536:
                            return
                        self._name_offset_value = offset
                        if self.rt is not None and self._recording_session is s:
                            with self.rt._lock:
                                self.rt.name_offset = offset
                                self.rt.names.clear()
                    except ValueError:
                        pass
            s.mi.evaluate("(int)&((TCB_t *)0)->pcTaskName", got)

    def retheme(self) -> None:
        self._state()
        self.canvas.update()

    def _state(self) -> None:
        from forgem.ui.rtos_graph_state import GraphState, derive
        if self._name_request is not None and self._name_request is not self.hub.session:
            self._name_request = None
            self._name_offset_value = None
        self._resolve_names()
        elf = self.hub.elf()
        recorded = bool(self.rt and self.rt.retained_task_count())
        state = GraphState(connected=self.hub.session is not None, available=self.hub.available,
                           kernel=bool(elf and "pxCurrentTCB" in elf.symbols), target=self.hub.session_state,
                           requested="rtos" in self.hub.users, running=self.hub.running, recorded=recorded,
                           error=self.hub.sampler.error if self.hub.sampler else "", closing=self.hub.closing)
        controls = derive(state, self.hub.why_unavailable())
        self.run_btn.setText(controls.label)
        self.run_btn.setIcon(icon(controls.glyph, themes.current().p.text_on_accent))
        self.run_btn.setEnabled(controls.start_enabled)
        self.run_btn.setToolTip("Stop only RTOS acquisition; keep its recording." if controls.active
                               else controls.explanation)
        self.clear_btn.setEnabled(controls.clear_enabled)
        self.status.setText(controls.status)
        self.info.setText(controls.explanation)
        self._controls = controls
        if controls.active:
            self.timer.start()
        else:
            self.timer.stop()
            self.rate.setText(self._retention_text() if recorded else "")
        self.canvas.refresh_geometry()
        self.canvas.update()

    def _tick(self) -> None:
        if not self.hub.running:
            self._state()
            return
        if self.rt:
            count = self.rt.accounting()["retained"]
            self.clear_btn.setEnabled(count > 0)
            sampler = self.hub.sampler
            self.rate.setText(f"{self._retention_text()} · {sampler.actual_rate:.0f} effective rounds/s · "
                              f"{self.hub.rate_hz} Hz requested")
        self.canvas.refresh_geometry()
        self.canvas.update()

    def clear_history(self) -> None:
        if self.rt:
            self.rt.reset()
        self._state()

    def _retention_text(self) -> str:
        facts = self.rt.accounting()
        window = facts["retained_window_s"]
        duration = window[1] - window[0] if window else 0
        budget = facts["budget_evicted_tasks"] + facts["budget_evicted_ticks"]
        budget_text = f" · {budget:,} budget evictions (task/tick)" if budget else ""
        return (f"{facts['retained']:,} retained task observations / {duration:.2f} s · "
                f"{facts['evicted']:,} evicted · {facts['observed']:,} total reads"
                f"{budget_text} · source loss unknown")


class _RtosCanvas(QWidget):
    def __init__(self, owner: RtosGraphs) -> None:
        super().__init__(owner)
        self.owner = owner
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self._task_rows = []

    def refresh_geometry(self) -> None:
        count = self.owner.rt.retained_task_count() if self.owner.rt else 0
        lane = max(24, self.fontMetrics().height() + SPACE["xs"])
        height = 6 * lane + 2 * lane * max(1, count) + 130
        if height != self.minimumHeight():
            self.setMinimumHeight(height)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        for rect, text in self._task_rows:
            if rect.contains(event.position()):
                self.setToolTip(text)
                return
        self.setToolTip("")

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.base))
        self._task_rows = []
        rt = self.owner.rt
        if rt is None:
            p.setPen(QColor(t.dim_text))
            title = getattr(self.owner, "_controls", None)
            p.drawText(self.rect().adjusted(SPACE["xl"], SPACE["xl"], -SPACE["xl"], -SPACE["xl"]),
                       Qt.AlignCenter | Qt.TextWordWrap,
                       title.status + "\n" + title.explanation if title else "No observations yet")
            return
        timeline, counts, ticks, names, switches = rt.sampled_data()
        smp = self.owner.hub.data
        now = max(timeline[-1][0] if timeline else 0, ticks[-1][0] if ticks else 0)
        if smp and smp.running and smp.started and self.owner._recording_session is self.owner.hub.session:
            now = rt.display_time()
        tasks = sorted(counts, key=lambda k: names.get(k, ""))
        colors = {k: series_color(i) for i, k in enumerate(tasks)}
        W, H = self.width(), self.height()
        fm = self.fontMetrics()
        label_w = min(max(fm.horizontalAdvance(names.get(k, hex(k))) + SPACE["xxl"] for k in tasks)
                      if tasks else 100, W * 0.36)
        lane_h = max(24, fm.height() + SPACE["xs"])
        y = SPACE["md"]
        p.setFont(self.font())
        p.setPen(QColor(t.text))
        p.drawText(QRectF(SPACE["md"], y, W - 2 * SPACE["md"], lane_h), Qt.AlignLeft, "Sampled running task")
        y += lane_h
        start = now - self.owner.window_s
        plot = QRectF(label_w, y, max(1, W - label_w - SPACE["lg"]), lane_h * max(1, len(tasks)))
        grid = QColor(t.text)
        grid.setAlpha(20)
        for i, k in enumerate(tasks):
            ly = y + i * lane_h
            p.setPen(QColor(colors[k]))
            name = names.get(k, f"TCB@{k:#x}")
            p.drawText(QRectF(SPACE["md"], ly, label_w - SPACE["lg"], lane_h), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(name, Qt.ElideRight, int(label_w - SPACE["lg"])))
            self._task_rows.append((QRectF(0, ly, W, lane_h),
                                    f"{name} · TCB {k:#x} · {counts[k]:,} observations"))
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(plot.left(), ly + lane_h - 1), QPointF(plot.right(), ly + lane_h - 1))
        lanes = {task: index for index, task in enumerate(tasks)}
        for tt, task in reversed(timeline):
            if tt < start:
                break
            xpos = plot.left() + min(1.0, (tt - start) / self.owner.window_s) * plot.width()
            p.setPen(QColor(colors[task]))
            p.drawLine(QPointF(xpos, y + lanes[task] * lane_h + 3),
                       QPointF(xpos, y + (lanes[task] + 1) * lane_h - 3))
        p.setPen(QColor(t.dim_text))
        for index in range(3):
            axis_x = plot.left() + index * plot.width() / 2
            label = f"{-(1 - index / 2) * self.owner.window_s:g} s" if index < 2 else "now"
            box = QRectF(axis_x - 30, plot.bottom() + SPACE["xs"], 60, lane_h)
            if index == 0:
                box.moveLeft(plot.left())
            elif index == 2:
                box.moveRight(plot.right())
            p.drawText(box, Qt.AlignCenter, label)
        y = plot.bottom() + lane_h + SPACE["lg"]
        # CPU share bars
        total = sum(counts.values()) or 1
        p.setPen(QColor(t.text))
        share_title = "Observed sample share · not CPU utilization"
        title_rect = fm.boundingRect(QRect(0, 0, W - 2 * SPACE["md"], 200),
                                    Qt.TextWordWrap, share_title)
        p.drawText(QRectF(SPACE["md"], y, W - 2 * SPACE["md"], title_rect.height()), Qt.TextWordWrap, share_title)
        y += title_rect.height() + SPACE["sm"]
        value_width = fm.horizontalAdvance("100.0%") + SPACE["lg"]
        bar_w = max(1, W - label_w - value_width)
        for k in sorted(counts, key=lambda k: -counts[k]):
            share = counts[k] / total
            p.setPen(QColor(colors[k]))
            name = names.get(k, f"TCB@{k:#x}")
            p.drawText(QRectF(SPACE["md"], y, label_w - SPACE["lg"], lane_h),
                       Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(name, Qt.ElideRight, int(label_w - SPACE["lg"])))
            self._task_rows.append((QRectF(0, y, W, lane_h),
                                    f"{name} · {counts[k]:,} / {total:,} observations · {share:.1%}"))
            bg = QColor(t.text)
            bg.setAlpha(18)
            p.fillRect(QRectF(label_w, y + SPACE["sm"], bar_w, SPACE["lg"]), bg)
            p.fillRect(QRectF(label_w, y + SPACE["sm"], max(1.0, bar_w * share), SPACE["lg"]), QColor(colors[k]))
            p.setPen(QColor(t.text))
            p.drawText(QRectF(label_w + bar_w + SPACE["sm"], y, value_width, lane_h),
                       Qt.AlignVCenter | Qt.AlignLeft, f"{share * 100:.1f}%")
            y += lane_h
        y += SPACE["md"]
        # tick count
        if ticks:
            rate = rt.tick_rate()
            p.setPen(QColor(t.text))
            tick_text = f"Tick {ticks[-1][1]:,} · {rate:,.0f} ticks/s · {switches:,} observed task changes"
            tick_height = fm.boundingRect(QRect(0, 0, W - 2 * SPACE["md"], 200),
                                          Qt.TextWordWrap, tick_text).height()
            p.drawText(QRectF(SPACE["md"], y, W - 2 * SPACE["md"], tick_height),
                       Qt.TextWordWrap, tick_text)
            y += tick_height + SPACE["sm"]
            area = QRectF(label_w, y, W - label_w - 12, max(40.0, H - y - 8))
            pts = [(tt, k) for tt, k in ticks if tt >= now - max(10.0, self.owner.window_s)]
            if len(pts) > 1:
                t0, t1 = pts[0][0], pts[-1][0]
                k0, k1 = pts[0][1], pts[-1][1]
                path = QPainterPath()
                for n, (tt, k) in enumerate(pts):
                    x = area.left() + (tt - t0) / max(1e-9, t1 - t0) * area.width()
                    yy = area.bottom() - (k - k0) / max(1, k1 - k0) * area.height()
                    if n == 0:
                        path.moveTo(x, yy)
                    else:
                        path.lineTo(x, yy)
                p.setPen(QPen(QColor(t.accent), 1.6))
                p.drawPath(path)
                p.setPen(QColor(t.dim_text))
                p.drawText(QRectF(8, area.top(), label_w - 12, 16), Qt.AlignLeft, f"{k1:,}")
                p.drawText(QRectF(8, area.bottom() - 16, label_w - 12, 16), Qt.AlignLeft, f"{k0:,}")


def make_completer(names: list[str], parent) -> QCompleter:
    c = QCompleter(sorted(set(names)), parent)
    c.setCaseSensitivity(Qt.CaseInsensitive)
    c.setFilterMode(Qt.MatchContains)
    return c
