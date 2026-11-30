"""Download window for the simulators (Renode and QEMU).

Shows one row per tool with what it does, whether it is already installed, a
progress bar with megabytes, speed and time left, and the current stage
(Downloading / Checking SHA-256 / Unpacking).  The work runs in a thread;
*Cancel* stops the download at the next chunk and removes the partial file.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QVBoxLayout)

from forgem.core import simulator
from forgem.core.toolchain import detect
from forgem.ui.design import SPACE


class Cancelled(Exception):
    """Raised from the progress callback to stop a download."""


TOOLS = [
    ("renode", "Renode", f"v{simulator.RENODE_VERSION} · about 70 MB",
     "Simulates whole chips - STM32F103, STM32F4, nRF52 - with GPIO, UART, timers and interrupts, "
     "like a board on your desk.", simulator.install_renode),
    ("qemu", "QEMU for Arm", f"xPack v{simulator.XPACK_QEMU_VERSION} · about 25 MB · SHA-256 checked",
     "Simulates the Cortex-M core, interrupts and SysTick for other chips (no vendor peripherals).",
     simulator.install_qemu),
]


def _mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


class _Worker(QThread):
    progress = Signal(str, int, int)        # tool, done, total
    status = Signal(str, str)               # tool, text
    done = Signal(str, bool, str)           # tool, ok, message

    def __init__(self, keys: list[str], parent=None) -> None:
        super().__init__(parent)
        self.keys = keys
        self.cancelled = False

    def run(self) -> None:
        for key, _name, _size, _desc, fn in TOOLS:
            if key not in self.keys:
                continue
            if self.cancelled:
                self.done.emit(key, False, "cancelled")
                continue

            def progress(done: int, total: int, key=key) -> None:
                if self.cancelled:
                    raise Cancelled()
                self.progress.emit(key, done, total)

            try:
                path = fn(progress=progress, status=lambda t, key=key: self.status.emit(key, t))
                self.done.emit(key, True, path)
            except Cancelled:
                self.done.emit(key, False, "cancelled")
            except Exception as exc:  # noqa: BLE001 - every failure is shown to the person
                self.done.emit(key, False, str(exc) or type(exc).__name__)


class InstallDialog(QDialog):
    """Pick simulators, watch them download, close when done."""

    installed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Install Simulators")
        self.setMinimumWidth(620)
        self.worker: _Worker | None = None
        self.rows: dict[str, dict] = {}
        self._t0: dict[str, tuple[float, int]] = {}
        tc = detect()
        present = {"renode": tc.renode, "qemu": tc.qemu}

        intro = QLabel("Run and debug your programs without a board. Both simulators are open source and are "
                       "installed into ForgeM's own folder - no administrator password is needed.")
        intro.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.setSpacing(SPACE["lg"])
        lay.addWidget(intro)

        for key, name, size, desc, _fn in TOOLS:
            card = QFrame()
            card.setObjectName("actionCard")
            g = QGridLayout(card)
            g.setContentsMargins(SPACE["xl"], SPACE["lg"], SPACE["xl"], SPACE["lg"])
            check = QCheckBox(name)
            check.setObjectName("cardTitle")
            check.setChecked(not present[key])
            check.setToolTip(f"Download and install {name}")
            sz = QLabel(size)
            sz.setObjectName("cardSub")
            d = QLabel(desc)
            d.setWordWrap(True)
            d.setObjectName("cardSub")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(100 if present[key] else 0)
            bar.setFormat("installed" if present[key] else "not installed")
            bar.setToolTip("Download progress")
            state = QLabel(f"Installed: {present[key]}" if present[key] else "Ready to download")
            state.setObjectName("cardSub")
            state.setWordWrap(True)
            state.setTextInteractionFlags(Qt.TextSelectableByMouse)
            g.addWidget(check, 0, 0)
            g.addWidget(sz, 0, 1, Qt.AlignRight)
            g.addWidget(d, 1, 0, 1, 2)
            g.addWidget(bar, 2, 0, 1, 2)
            g.addWidget(state, 3, 0, 1, 2)
            lay.addWidget(card)
            self.rows[key] = {"check": check, "bar": bar, "state": state, "present": bool(present[key])}

        self.start_btn = QPushButton("Download and install")
        self.start_btn.setObjectName("primary")
        self.start_btn.setToolTip("Start downloading the selected simulators")
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setToolTip("Stop the download; nothing half-finished is kept")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        for b in (self.cancel_btn, self.close_btn):
            b.setAutoDefault(False)
        self.start_btn.setDefault(True)
        self.close_btn.setToolTip("Close this window")
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.close_btn)
        buttons.addWidget(self.start_btn)
        lay.addLayout(buttons)
        self._update_start()
        for r in self.rows.values():
            r["check"].toggled.connect(self._update_start)

    def _selected(self) -> list[str]:
        return [k for k, r in self.rows.items() if r["check"].isChecked()]

    def _update_start(self) -> None:
        self.start_btn.setEnabled(bool(self._selected()) and self.worker is None)

    # ------------------------------------------------------------ running
    def start(self) -> None:
        keys = self._selected()
        if not keys or self.worker:
            return
        for k in keys:
            r = self.rows[k]
            r["bar"].setRange(0, 0)          # busy until the size is known
            r["bar"].setFormat("starting…")
            r["state"].setText("Connecting…")
            self._t0[k] = (time.monotonic(), 0)
        for r in self.rows.values():
            r["check"].setEnabled(False)
        self.worker = _Worker(keys, self)
        self.worker.progress.connect(self._progress)
        self.worker.status.connect(self._status)
        self.worker.done.connect(self._done)
        self.worker.finished.connect(self._all_done)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.close_btn.setEnabled(False)
        self.worker.start()

    def _progress(self, key: str, done: int, total: int) -> None:
        r = self.rows[key]
        t0, _ = self._t0.get(key, (time.monotonic(), 0))
        elapsed = max(0.001, time.monotonic() - t0)
        speed = done / elapsed
        if total:
            r["bar"].setRange(0, 1000)
            r["bar"].setValue(int(1000 * done / total))
            left = (total - done) / speed if speed > 0 else 0
            r["bar"].setFormat(f"{100 * done / total:.0f}%")
            r["state"].setText(f"Downloading: {_mb(done)} of {_mb(total)} · {speed / 1048576:.1f} MB/s · "
                               f"about {int(left)} s left")
        else:
            r["state"].setText(f"Downloading: {_mb(done)} · {speed / 1048576:.1f} MB/s")

    def _status(self, key: str, text: str) -> None:
        r = self.rows[key]
        if text in ("Unpacking", "Checking SHA-256"):
            r["bar"].setRange(0, 0)
            r["bar"].setFormat(text + "…")
            r["state"].setText(text + "…")
        elif text == "Downloading":
            self._t0[key] = (time.monotonic(), 0)

    def _done(self, key: str, ok: bool, msg: str) -> None:
        r = self.rows[key]
        r["bar"].setRange(0, 100)
        r["bar"].setValue(100 if ok else 0)
        r["bar"].setFormat("installed ✓" if ok else ("cancelled" if msg == "cancelled" else "failed"))
        r["bar"].setProperty("danger", not ok and msg != "cancelled")
        r["bar"].style().unpolish(r["bar"])
        r["bar"].style().polish(r["bar"])
        r["state"].setText(f"Installed: {msg}" if ok else ("Cancelled - nothing was kept." if msg == "cancelled"
                                                         else f"Could not install: {msg}"))
        if ok:
            r["present"] = True
            r["check"].setChecked(False)

    def _all_done(self) -> None:
        self.worker = None
        self.cancel_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        for r in self.rows.values():
            r["check"].setEnabled(True)
        self._update_start()
        self.installed.emit()

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancelled = True
            self.cancel_btn.setEnabled(False)
            for k in self.worker.keys:
                self.rows[k]["state"].setText("Cancelling…")

    def reject(self) -> None:
        if self.worker:          # don't close mid-download; cancel first
            self.cancel()
            return
        super().reject()
