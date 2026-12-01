"""Asynchronous tool version detection without including private installation paths."""

from __future__ import annotations

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


class ToolDiagnostics(QObject):
    changed = Signal()

    def __init__(self, toolchain, parent=None) -> None:
        super().__init__(parent)
        self.versions = {}
        self.processes = []
        self._stopped = False
        for name in ("gcc", "gdb", "openocd", "pyocd", "qemu", "renode"):
            path = getattr(toolchain, name, "") if toolchain else ""
            self.versions[name] = "Checking…" if path else "Unavailable (not detected)"
            if path:
                process = QProcess(self)
                process.setProcessChannelMode(QProcess.MergedChannels)
                timer = QTimer(process)
                timer.setSingleShot(True)
                timer.setInterval(2500)
                timer.timeout.connect(process.kill)
                process.finished.connect(lambda code, status, key=name, proc=process, clock=timer:
                                         self._finished(key, proc, clock, code))
                process.errorOccurred.connect(lambda error, key=name, proc=process: self._error(key, proc, error))
                self.processes.append(process)
                process.start(path, ["--version"])
                timer.start()

    def _error(self, name, process, error) -> None:
        if self._stopped:
            return
        if error == QProcess.FailedToStart:
            self.versions[name] = "Detected; version unavailable (could not start)"
            self.changed.emit()

    def _finished(self, name, process, timer, code) -> None:
        if self._stopped:
            return
        try:
            timer.stop()
            raw = bytes(process.readAllStandardOutput()).decode("utf-8", "replace")
        except RuntimeError:
            # The owner is being destroyed and QProcess reports the kill from its destructor.
            self._stopped = True
            return
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        self.versions[name] = (lines[0][:240] if code == 0 and lines
                               else "Detected; version unavailable (timeout or unsuccessful response)")
        self.changed.emit()

    def stop(self) -> None:
        """Kill unfinished probes without blocking the GUI thread; late output is ignored."""
        if self._stopped:
            return
        self._stopped = True
        for process in self.processes:
            try:
                process.finished.disconnect()
                process.errorOccurred.disconnect()
            except (RuntimeError, TypeError):
                pass
            if process.state() != QProcess.NotRunning:
                process.kill()
