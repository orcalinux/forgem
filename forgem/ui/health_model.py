"""Qt view of the shared tool-health service: requests never block, results arrive queued.

Worker threads only ever call :meth:`HealthModel._deliver`, which posts a queued signal under
a lock.  :meth:`close` takes the same lock, so once it returns no emission is in progress and
none follows; the probes nobody else wants are cancelled (their process trees are killed).
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal

from forgem.core import health as hs


class HealthModel(QObject):
    #: A tool's answer changed (tool id).
    changed = Signal(str)
    _arrived = Signal(object)

    def __init__(self, parent=None, service: hs.HealthService | None = None) -> None:
        super().__init__(parent)
        self.service = service or hs.default_service()
        self.results: dict[str, hs.ToolHealth] = {}
        self._generations: dict[str, int] = {}
        self._tickets: dict[str, hs.Ticket] = {}
        self._released: list[hs.Ticket] = []
        self._lock = threading.Lock()
        self._closed = False
        self._arrived.connect(self._on_arrived, Qt.ConnectionType.QueuedConnection)

    @property
    def closed(self) -> bool:
        return self._closed

    def request(self, requests, force: bool = False) -> None:
        """Ask for ``requests`` (:class:`~forgem.core.health.ToolRequest`); answers come via :attr:`changed`."""
        if self._closed:
            return
        for request in requests:
            previous = self._tickets.pop(request.tool_id, None)
            if previous is not None:
                self._released = [ticket for ticket in self._released if not ticket.done.is_set()] + [previous]
                self.service.release(previous)
            generation = self._generations.get(request.tool_id, 0) + 1
            self._generations[request.tool_id] = generation
            self.results[request.tool_id] = hs.ToolHealth(request.tool_id, hs.HealthState.CHECKING, request.path,
                                                          request.source, alternatives=request.alternatives)
            self._tickets[request.tool_id] = self.service.request(
                request, force=force, on_done=lambda health, current=generation: self._deliver(current, health))

    def refresh_toolchain(self, tc, force: bool = False, ids: tuple[str, ...] | None = None) -> None:
        self.request(hs.toolchain_requests(tc, ids=ids), force=force)

    def health(self, tool_id: str) -> hs.ToolHealth | None:
        return self.results.get(tool_id)

    def pending(self) -> int:
        """Probes this model asked for that have not finished (cancelled ones count until their worker returns)."""
        return sum(not ticket.done.is_set() for ticket in [*self._tickets.values(), *self._released])

    def _deliver(self, generation: int, health: hs.ToolHealth) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                self._arrived.emit((generation, health))
            except RuntimeError:
                self._closed = True

    def _on_arrived(self, reply: tuple[int, hs.ToolHealth]) -> None:
        generation, health = reply
        if self._closed or self._generations.get(health.tool_id) != generation:
            return
        self.results[health.tool_id] = health
        self.changed.emit(health.tool_id)

    def close(self) -> None:
        """Idempotent and immediate: stop emitting and give up this model's interest in running probes."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        tickets, self._tickets = list(self._tickets.values()), {}
        self._released.extend(tickets)
        for ticket in tickets:
            self.service.release(ticket)
