"""Logic Analyzer (oscilloscope) and live RTOS graphs.

While a debug session runs, a :class:`LiveHub` keeps one connection to the
debug server's memory side channel (see :mod:`forgem.debug.live`) and one
:class:`~forgem.debug.live.Sampler` that reads, without stopping the CPU:

* the signals added to the **Logic Analyzer** - variables, SVD registers,
  addresses; analog values or single bits;
* ``pxCurrentTCB`` / ``xTickCount`` for the **RTOS live graphs** - which task
  runs (timeline), each task's share of the CPU, the tick rate and context
  switches.

:class:`ScopeView` draws lanes with QPainter: analog curves auto-scaled per
lane (min/max per pixel column, so long captures stay fast), digital signals
as square waves, a time axis, and a crosshair that shows every lane's value
under the mouse.  Wheel zooms the time window; *Pause* freezes the picture
while sampling goes on.
"""

from __future__ import annotations

import bisect
import math
import os

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QComboBox, QCompleter, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QSizePolicy, QToolButton,
                               QMessageBox, QPushButton, QSpinBox, QSplitter, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from forgem.debug import live
from forgem.ui import themes
from forgem.ui.icons import icon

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


def nice_step(span: float, target: int = 8) -> float:
    raw = span / max(1, target)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def fmt_value(v: float) -> str:
    if v != v:          # NaN
        return "—"
    if float(v).is_integer() and abs(v) < 1e12:
        return f"{int(v)}"
    return f"{v:.4g}"


# ===================================================================== hub
class LiveHub(QObject):
    """One live-memory sampler per debug session, shared by the analyzer views."""

    stateChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.session = None
        self.project = None
        self.target = None
        self.sampler: live.Sampler | None = None
        self.channel: tuple[str, int] | None = None
        self.users: set[str] = set()
        self._elf = None
        self._elf_mtime = 0.0
        self.rate_hz = 200

    def set_session(self, session, project=None, target=None) -> None:
        self.stop_all()
        self.session, self.project, self.target = session, project, target
        self.channel = session.live_channel() if session is not None else None
        self.sampler = live.Sampler(self._open, self.rate_hz) if self.channel else None
        self.stateChanged.emit()

    def _open(self):
        return live.connect(*self.channel)

    @property
    def available(self) -> bool:
        return self.sampler is not None

    def why_unavailable(self) -> str:
        if self.session is None:
            return "Start debugging (on a board with OpenOCD, or in the simulator) to sample live."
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
            if self._elf is None or m != self._elf_mtime:
                self._elf, self._elf_mtime = read_elf(path), m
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
            self.sampler.stop()
        self.stateChanged.emit()

    def stop_all(self) -> None:
        self.users.clear()
        if self.sampler:
            self.sampler.stop()
        self.stateChanged.emit()

    @property
    def running(self) -> bool:
        return bool(self.sampler and self.sampler.running)


# ================================================================== scope
class ScopeView(QWidget):
    """Lanes of analog/digital traces against time."""

    LABEL_W = 168
    AXIS_H = 24

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.lanes: list[dict] = []      # {label, color, digital, times, values}
        self.window_s = 5.0
        self.end_time = 0.0               # right edge (seconds since start)
        self.follow = True
        self.hover_x: float | None = None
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
            box = QRectF(self.rect()).adjusted(24, 0, -24, 0)
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(t.text))
            p.drawText(QRectF(box.left(), box.center().y() - 26, box.width(), 22), Qt.AlignCenter, self.empty_title)
            p.setFont(self.font())
            p.setPen(QColor(t.dim_text))
            p.drawText(QRectF(box.left(), box.center().y() - 2, box.width(), 40),
                       Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.empty_text)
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
                     else fmt_value(label_val))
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
                vmin, vmax = min(vs), max(vs)
                if vmax == vmin:
                    vmin, vmax = vmin - 1, vmax + 1
                pad = (vmax - vmin) * 0.08
                vmin, vmax = vmin - pad, vmax + pad

                def y_of(v):
                    return inner.bottom() - (v - vmin) / (vmax - vmin) * inner.height()
                # min/max per pixel column keeps big captures fast and spikes visible
                cols: dict[int, list[float]] = {}
                order: list[int] = []
                for tt, vv in zip(ts, vs):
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
                for n, x in enumerate(order):
                    lo_v, hi_v, last = cols[x]
                    xx = min(max(float(x), r.left()), r.right())
                    if n == 0:
                        path.moveTo(xx, y_of(lo_v))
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
                p.drawText(QRectF(r.right() - 90, r.top() + 2, 86, 14), Qt.AlignRight, fmt_value(vmax - pad))
                p.drawText(QRectF(r.right() - 90, r.bottom() - 16, 86, 14), Qt.AlignRight, fmt_value(vmin + pad))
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
        self.hover_x = x if x > self.LABEL_W else None
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hover_x = None
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        factor = 0.8 if event.angleDelta().y() > 0 else 1.25
        self.window_s = min(600.0, max(0.05, self.window_s * factor))
        self.update()


# ============================================================ logic analyzer
class LogicAnalyzer(QWidget):
    """Keil-style logic analyzer: plot variables, register bits and addresses live."""

    def __init__(self, hub: LiveHub, svd_provider=None, decl_provider=None, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.svd_provider = svd_provider or (lambda: None)
        self.decl_provider = decl_provider or (lambda: {})
        self.signals: list[live.Signal] = []
        self.paused = False

        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Add signal: g_counter · g_flags.3 (one bit) · GPIOC.ODR.13 · 0x4001100C")
        self.entry.setToolTip("<b>Add a signal</b><br>A global or static variable (<code>g_ticks</code>), one bit "
                              "of it (<code>g_flags.3</code>), a peripheral register from the SVD file "
                              "(<code>GPIOC.ODR</code>, or <code>GPIOC.ODR.13</code> for pin 13) or an address "
                              "(<code>0x20000100</code>, <code>*(uint16_t *)0x40012C24</code>).")
        self.entry.returnPressed.connect(self.add_from_entry)
        self.entry.setMinimumWidth(150)
        self.entry.setClearButtonEnabled(True)
        add = QPushButton("Add")
        add.setToolTip("Add the signal to the analyzer")
        add.clicked.connect(self.add_from_entry)
        self.run_btn = QPushButton("Start")
        self.run_btn.setProperty("primary", True)
        self.run_btn.setIcon(icon("play", themes.current().p.text_on_accent))
        self.run_btn.setToolTip("Start reading the signals while the program runs (the CPU is not stopped)")
        self.run_btn.clicked.connect(self.toggle_run)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setIcon(icon("halt"))
        self.pause_btn.setCheckable(True)
        self.pause_btn.setToolTip("Freeze the picture to look at it; sampling continues in the background")
        self.pause_btn.toggled.connect(self._pause)
        clear = QToolButton()
        clear.setIcon(icon("clear"))
        clear.setToolTip("Clear - delete everything recorded so far")
        clear.clicked.connect(self.clear)
        export = QToolButton()
        export.setIcon(icon("export"))
        export.setToolTip("Export CSV… - save the recorded samples as a CSV file (time, signal, value)")
        export.clicked.connect(self.export)
        self.window = QComboBox()
        for label, secs in WINDOWS:
            self.window.addItem(label, secs)
        self.window.setCurrentIndex(3)
        self.window.setToolTip("Time span shown (mouse wheel over the plot zooms too)")
        self.window.currentIndexChanged.connect(lambda _i: setattr(self.scope, "window_s", self.window.currentData()))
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
        top = QHBoxLayout(bar)
        top.setContentsMargins(8, 6, 8, 6)
        top.setSpacing(6)
        for b in (add, self.run_btn, self.pause_btn):
            b.setProperty("compact", True)           # an instrument bar: tight but even buttons
        top.addWidget(self.entry, 1)
        top.addWidget(add)
        top.addSpacing(12)
        top.addWidget(self.run_btn)
        top.addWidget(self.pause_btn)
        top.addWidget(clear)
        top.addSpacing(8)
        top.addWidget(self.window)        # "5 s", "200 Hz": the values name themselves; tooltips explain
        top.addWidget(self.rate)
        top.addWidget(export)

        from forgem.ui.widgets import flat_tree
        self.list = flat_tree(["Signal", "Address", "Type", "Value"])
        self.list.setRootIsDecorated(False)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.setToolTip("Right-click a signal to change how it is shown or to remove it")
        self.list.setMaximumWidth(380)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # columns squeeze; values elide
        hdr = self.list.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        for col in (1, 2, 3):
            hdr.setSectionResizeMode(col, hdr.ResizeMode.ResizeToContents)
        self.list.setMinimumWidth(120)
        self.scope = ScopeView()
        split = QSplitter()
        split.setHandleWidth(1)
        split.addWidget(self.list)
        split.addWidget(self.scope)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 1000])
        split.setCollapsible(0, True)
        self.footer = QWidget()
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(10, 3, 10, 4)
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
        self._update_state()

    # ------------------------------------------------------------- signals
    def add_from_entry(self) -> None:
        text = self.entry.text().strip()
        if not text:
            return
        try:
            sig = live.resolve_signal(text, self.hub.elf(), self.svd_provider(), self.decl_provider())
        except live.LiveError as exc:
            QMessageBox.information(self, "Logic Analyzer", str(exc))
            return
        self.add_signal(sig)
        self.entry.clear()

    def add_signal(self, sig: live.Signal) -> None:
        if any(s.label == sig.label for s in self.signals):
            return
        sig.color = sig.color or f"@{len(self.signals)}"
        self.signals.append(sig)
        if self.hub.sampler:
            self.hub.sampler.add(sig)
        it = QTreeWidgetItem([sig.label, f"0x{sig.address:08X}",
                              f"bit {sig.bit}" if sig.digital else f"{sig.kind} {8 * sig.size}-bit", ""])
        it.setForeground(0, QColor(series_color(sig.color)))
        it.setFont(1, _mono_font(self.list.font(), 0))
        it.setFont(3, _mono_font(self.list.font(), 0))
        it.setToolTip(0, f"{sig.label} at 0x{sig.address:08X}, {sig.size} byte(s)")
        self.list.addTopLevelItem(it)
        self._tick()

    def retheme(self) -> None:
        for i in range(self.list.topLevelItemCount()):
            it = self.list.topLevelItem(i)
            sig = next((s for s in self.signals if s.label == it.text(0)), None)
            if sig:
                it.setForeground(0, QColor(series_color(sig.color)))
        self._update_state()
        self.scope.update()

    def remove_signal(self, label: str) -> None:
        self.signals = [s for s in self.signals if s.label != label]
        if self.hub.sampler:
            self.hub.sampler.remove(label)
        for i in range(self.list.topLevelItemCount()):
            if self.list.topLevelItem(i).text(0) == label:
                self.list.takeTopLevelItem(i)
                break
        self._tick()

    def _menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if not it:
            return
        sig = next(s for s in self.signals if s.label == it.text(0))
        m = QMenu(self)
        for kind in ("unsigned", "signed", "float"):
            a = m.addAction(f"Show as {kind}")
            a.setCheckable(True)
            a.setChecked(sig.kind == kind and not sig.digital)
            a.triggered.connect(lambda _c=False, k=kind: self._retype(sig, k, -1))
        bits = m.addMenu("Show one bit (digital)")
        for b in range(8 * sig.size):
            a = bits.addAction(f"bit {b}")
            a.triggered.connect(lambda _c=False, b=b: self._retype(sig, sig.kind, b))
        m.addSeparator()
        m.addAction("Remove", lambda: self.remove_signal(sig.label))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def _retype(self, sig: live.Signal, kind: str, bit: int) -> None:
        sig.kind, sig.bit = kind, bit
        for i in range(self.list.topLevelItemCount()):
            it = self.list.topLevelItem(i)
            if it.text(0) == sig.label:
                it.setText(2, f"bit {bit}" if bit >= 0 else f"{kind} {8 * sig.size}-bit")
        if self.hub.sampler:      # recorded values were decoded the old way: start fresh
            self.hub.sampler.clear()

    # ---------------------------------------------------------- run / view
    def toggle_run(self) -> None:
        if not self.hub.available:
            QMessageBox.information(self, "Logic Analyzer", self.hub.why_unavailable())
            return
        if "analyzer" in self.hub.users:
            self.hub.release("analyzer")
        else:
            for s in self.signals:
                if not any(t.signal.label == s.label for t in self.hub.sampler.traces):
                    self.hub.sampler.add(s)
            self.hub.acquire("analyzer")

    def _pause(self, on: bool) -> None:
        self.paused = on
        self.scope.follow = not on

    def clear(self) -> None:
        if self.hub.sampler:
            self.hub.sampler.clear()
        self._tick()

    def export(self) -> None:
        if not self.hub.sampler:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export samples", "analyzer.csv", "CSV (*.csv)")
        if path:
            n = self.hub.sampler.export_csv(path)
            self._say(f"{n} samples written to {path}")

    def _say(self, text: str) -> None:
        """The one-line status under the plot; the line goes away when there is nothing to say."""
        self.status.setText(text)
        self.footer.setVisible(bool(text))

    def _update_state(self) -> None:
        on = "analyzer" in self.hub.users and self.hub.running
        self.run_btn.setText("Stop" if on else "Start")
        self.run_btn.setIcon(icon("square" if on else "play", themes.current().p.text_on_accent))
        self.run_btn.setToolTip("Stop reading the signals" if on else
                                "Start reading the signals while the program runs (the CPU is not stopped)")
        self.run_btn.setEnabled(True)
        if on:
            self.timer.start()
        else:
            self.timer.stop()
            self._tick()
        if not self.hub.available:
            self._say("")          # the plot's empty state already says why
            self.scope.empty_title = "Not connected"
            self.scope.empty_text = self.hub.why_unavailable()
        elif not on:
            self._say(f"Ready - live reading through {self.hub.channel[0]} (port {self.hub.channel[1]}).")
        if self.hub.sampler is not None:
            for s in self.signals:     # a new session: keep the same signals
                if not any(t.signal.label == s.label for t in self.hub.sampler.traces):
                    self.hub.sampler.add(s)

    def _tick(self) -> None:
        smp = self.hub.sampler
        lanes = []
        now = 0.0
        for s in self.signals:
            times, values = smp.snapshot(s.label) if smp else ([], [])
            if times:
                now = max(now, times[-1])
            lanes.append({"label": s.label, "color": s.color, "digital": s.digital, "times": times,
                          "values": values})
            for i in range(self.list.topLevelItemCount()):
                it = self.list.topLevelItem(i)
                if it.text(0) == s.label:
                    it.setText(3, fmt_value(values[-1]) if values else "")
        if not self.paused:
            self.scope.set_lanes(lanes, now)
        if smp and smp.running:
            note = " · simulated time runs faster than real time" if self.hub.channel[0] in ("qemu", "renode") \
                else ""
            self._say(f"● Live via {smp.backend or self.hub.channel[0]} · {smp.actual_rate:.0f} "
                                f"samples/s · {smp.samples:,} samples{note}")
        if smp and smp.error:
            self._say(f"Stopped: {smp.error}")


# ============================================================== RTOS graphs
class RtosGraphs(QWidget):
    """Live FreeRTOS graphs: running task over time, CPU share, tick count/rate."""

    def __init__(self, hub: LiveHub, parent=None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.rt: live.RtosSampler | None = None
        self.window_s = 2.0
        self.run_btn = QPushButton("Start live graphs")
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
        reset = QPushButton("Reset")
        reset.setToolTip("Forget what was recorded and start counting again")
        reset.clicked.connect(lambda: self.rt and self.rt.reset())
        self.info = QLabel("Start debugging a FreeRTOS program, then start the live graphs.")
        self.info.setProperty("role", "secondary")
        self.info.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(self.run_btn)
        top.addWidget(reset)
        top.addStretch(1)
        top.addWidget(QLabel("Window"))
        top.addWidget(self.window)
        self.canvas = _RtosCanvas(self)
        from PySide6.QtWidgets import QFrame, QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(self.canvas)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.info)
        lay.addWidget(scroll, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.canvas.update)
        self.hub.stateChanged.connect(self._state)
        self._state()

    def toggle(self) -> None:
        if not self.hub.available:
            QMessageBox.information(self, "RTOS live graphs", self.hub.why_unavailable())
            return
        if "rtos" in self.hub.users:
            self.hub.release("rtos")
            return
        elf = self.hub.elf()
        syms = elf.symbols if elf else {}
        if "pxCurrentTCB" not in syms:
            QMessageBox.information(self, "RTOS live graphs", "This program has no FreeRTOS kernel (pxCurrentTCB).")
            return
        tick = syms.get("xTickCount")
        self.rt = live.RtosSampler(syms["pxCurrentTCB"].value, tick.value if tick else 0, self._name_offset())
        self.hub.sampler.extra_reads = [f for f in self.hub.sampler.extra_reads
                                        if not isinstance(f, live.RtosSampler)] + [self.rt]
        self.hub.acquire("rtos")

    def _name_offset(self) -> int:
        """Offset of pcTaskName in the TCB: asked from GDB when the target is halted (else 52)."""
        s = self.hub.session
        if s is not None and s.state == "stopped":
            def got(rec):
                if not rec.is_error and self.rt is not None:
                    try:
                        self.rt.name_offset = int(str(rec.results.get("value", "52")).split()[0], 0)
                        self.rt.names.clear()
                    except ValueError:
                        pass
            s.ctl.evaluate("(int)&((TCB_t *)0)->pcTaskName", got)
        return 52

    def retheme(self) -> None:
        self._state()
        self.canvas.update()

    def _state(self) -> None:
        on = "rtos" in self.hub.users and self.hub.running
        self.run_btn.setText("Stop live graphs" if on else "Start live graphs")
        self.run_btn.setIcon(icon("square" if on else "play", themes.current().p.text_on_accent))
        (self.timer.start if on else self.timer.stop)()
        if not self.hub.available:
            self.info.setText(self.hub.why_unavailable())
        elif on:
            self.info.setText("Sampling which task runs, without stopping the CPU. Short tasks may be missed "
                              "between samples: shares are statistical.")
        self.canvas.update()


class _RtosCanvas(QWidget):
    def __init__(self, owner: RtosGraphs) -> None:
        super().__init__(owner)
        self.owner = owner
        self.setMinimumHeight(220)

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(t.base))
        rt = self.owner.rt
        if rt is None:
            p.setPen(QColor(t.dim_text))
            p.drawText(self.rect(), Qt.AlignCenter, "No data yet")
            return
        timeline, counts, ticks, names, switches = rt.data()
        smp = self.owner.hub.sampler
        now = (smp.samples and timeline and max(timeline[-1][0], ticks[-1][0] if ticks else 0)) or 0
        if smp and smp.running and smp.started:
            import time as _t
            now = _t.monotonic() - smp.started
        tasks = sorted(counts, key=lambda k: names.get(k, ""))
        colors = {k: series_color(i) for i, k in enumerate(tasks)}
        needed = 8 + 22 + 20 * max(1, len(tasks)) + 16 + 22 + 20 * len(counts) + 10 + 22 + 130
        if needed != self.minimumHeight():
            self.setMinimumHeight(needed)       # the scroll area shows everything
        W, H = self.width(), self.height()
        label_w = 120
        lane_h = 20
        y = 8
        p.setFont(self.font())
        p.setPen(QColor(t.text))
        p.drawText(QRectF(8, y, 400, 18), Qt.AlignLeft, "Running task over time")
        y += 22
        start = now - self.owner.window_s
        plot = QRectF(label_w, y, W - label_w - 12, lane_h * max(1, len(tasks)))
        grid = QColor(t.text)
        grid.setAlpha(20)
        for i, k in enumerate(tasks):
            ly = y + i * lane_h
            p.setPen(QColor(colors[k]))
            p.drawText(QRectF(8, ly, label_w - 12, lane_h), Qt.AlignVCenter | Qt.AlignLeft, names.get(k, hex(k)))
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(plot.left(), ly + lane_h - 1), QPointF(plot.right(), ly + lane_h - 1))
        # bars: each change starts a run of that task until the next change
        for n, (tt, k) in enumerate(timeline):
            t_end = timeline[n + 1][0] if n + 1 < len(timeline) else now
            if t_end < start or k not in tasks:
                continue
            x0 = plot.left() + max(0.0, (tt - start) / self.owner.window_s) * plot.width()
            x1 = plot.left() + min(1.0, (t_end - start) / self.owner.window_s) * plot.width()
            i = tasks.index(k)
            c = QColor(colors[k])
            c.setAlpha(210)
            p.fillRect(QRectF(x0, y + i * lane_h + 3, max(1.0, x1 - x0), lane_h - 7), c)
        y = plot.bottom() + 16
        # CPU share bars
        total = sum(counts.values()) or 1
        p.setPen(QColor(t.text))
        p.drawText(QRectF(8, y, 400, 18), Qt.AlignLeft, "CPU share (samples in which the task was running)")
        y += 22
        bar_w = (W - label_w - 80)
        for k in sorted(counts, key=lambda k: -counts[k]):
            share = counts[k] / total
            p.setPen(QColor(colors[k]))
            p.drawText(QRectF(8, y, label_w - 12, 18), Qt.AlignVCenter | Qt.AlignLeft, names.get(k, hex(k)))
            bg = QColor(t.text)
            bg.setAlpha(18)
            p.fillRect(QRectF(label_w, y + 3, bar_w, 12), bg)
            p.fillRect(QRectF(label_w, y + 3, max(1.0, bar_w * share), 12), QColor(colors[k]))
            p.setPen(QColor(t.text))
            p.drawText(QRectF(label_w + bar_w + 6, y, 70, 18), Qt.AlignVCenter | Qt.AlignLeft, f"{share * 100:.1f}%")
            y += 20
        y += 10
        # tick count
        if ticks:
            rate = rt.tick_rate()
            p.setPen(QColor(t.text))
            p.drawText(QRectF(8, y, W - 16, 18), Qt.AlignLeft,
                       f"Tick count {ticks[-1][1]:,}  ·  {rate:,.0f} ticks/s  ·  {switches:,} task switches seen")
            y += 22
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
