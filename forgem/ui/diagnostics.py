"""Asynchronous tool version detection without including private installation paths."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from forgem.core import health as hs
from forgem.core import tools
from forgem.ui.health_model import HealthModel

ROWS = (("gcc", "arm-gcc"), ("gdb", "gdb"), ("openocd", "openocd"), ("pyocd", "pyocd"), ("qemu", "qemu"),
        ("renode", "renode"))


def describe(health: hs.ToolHealth | None) -> str:
    """One line for the About dialog: version and compatibility, never a path."""
    if health is None or health.state in (hs.HealthState.CHECKING, hs.HealthState.NOT_CHECKED):
        return "Checking…"
    if health.state is hs.HealthState.MISSING:
        return "Unavailable (not detected)"
    if health.state in (hs.HealthState.PROBE_FAILED, hs.HealthState.UNRESPONSIVE):
        return f"Detected; version unavailable ({hs.STATE_TEXT[health.state].lower()})"
    line = (health.raw_version or health.version_text or "version text not recognised")[:200]
    compat = hs.COMPAT_TEXT.get(health.compat, health.compat.value)
    if health.state is hs.HealthState.INCOMPATIBLE:
        return f"{line} — Incompatible"
    return f"{line} — {compat}"


class ToolDiagnostics(QObject):
    """The About dialog's tool rows, answered by the shared :class:`~forgem.core.health.HealthService`."""

    changed = Signal()

    def __init__(self, toolchain, parent=None, service: hs.HealthService | None = None) -> None:
        super().__init__(parent)
        self.versions: dict[str, str] = {}
        self.model = HealthModel(self, service)
        self.model.changed.connect(self._changed)
        self._stopped = False
        self._rows = dict((tool_id, name) for name, tool_id in ROWS)
        specs = {spec.id: spec for spec in tools.TOOLS}
        requests = []
        for name, tool_id in ROWS:
            path = getattr(toolchain, name, "") if toolchain else ""
            self.versions[name] = "Checking…" if path else "Unavailable (not detected)"
            if path:
                requests.append(hs.ToolRequest(tool_id, path, version_args=specs[tool_id].version_args))
        self.model.request(requests)

    def _changed(self, tool_id: str) -> None:
        name = self._rows.get(tool_id)
        if self._stopped or name is None:
            return
        self.versions[name] = describe(self.model.health(tool_id))
        self.changed.emit()

    def pending(self) -> int:
        return self.model.pending()

    def stop(self) -> None:
        """Give up unfinished probes without blocking the GUI thread; late answers are ignored."""
        if self._stopped:
            return
        self._stopped = True
        self.model.close()
