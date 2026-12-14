"""Qt views of tool discovery and the shared tool-health service: nothing blocks the GUI thread.

Worker threads only ever call :meth:`HealthModel._deliver`, which posts a queued signal under
a lock.  :meth:`close` takes the same lock, so once it returns no emission is in progress and
none follows; the probes nobody else wants are cancelled (their process trees are killed).

:class:`ToolchainDiscovery` does the same for finding the executables
(:func:`forgem.core.toolchain.detect`, filesystem only), which a slow or unreachable folder on
``PATH`` could otherwise stall.
"""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal

from forgem.core import health as hs
from forgem.core.toolchain import Toolchain


class LatestLoad(QObject):
    """Run a loader off the GUI thread and deliver the newest result.

    One worker per loader bounds thread use even when a filesystem call stalls.
    Cancellation drops pending work and suppresses delivery from a running call.
    Callers pass an input snapshot and keep the loader independent of widgets.
    """

    found = Signal(object)
    failed = Signal(object)
    _arrived = Signal(object)

    def __init__(self, parent, load: Callable[[object], object], name: str) -> None:
        super().__init__(parent)
        self._load = load
        self._name = name
        self._lock = threading.Lock()
        self._closed = False
        self._requested = 0
        self._answered = 0
        self._running = False
        self._queued: tuple[int, object] | None = None
        self.jobs_started = 0
        self._arrived.connect(self._on_arrived, Qt.ConnectionType.QueuedConnection)

    @property
    def pending(self) -> bool:
        """A requested answer has not been published yet."""
        return not self._closed and self._answered < self._requested

    @property
    def closed(self) -> bool:
        return self._closed

    def request(self, snapshot) -> None:
        with self._lock:
            if self._closed:
                return
            self._requested += 1
            job = (self._requested, snapshot)
            if self._running:
                self._queued = job
                return
            self._running = True
        threading.Thread(target=self._work, args=(job,), name=self._name, daemon=True).start()

    def _work(self, job) -> None:
        while job is not None:
            generation, snapshot = job
            self.jobs_started += 1
            result, error = None, None
            try:
                result = self._load(snapshot)
            except Exception as exc:
                error = exc
            with self._lock:
                if self._closed:
                    self._running = False
                    return
                job, self._queued = self._queued, None
                self._running = job is not None
                try:
                    self._arrived.emit((generation, result, error))
                except RuntimeError:          # the Qt object is gone
                    self._closed = True
                    self._running = False
                    return

    def _on_arrived(self, reply) -> None:
        generation, result, error = reply
        if self._closed or generation != self._requested:
            return
        self._answered = generation
        if error is None:
            self.found.emit(result)
        else:
            self.failed.emit(error)

    def cancel(self) -> None:
        with self._lock:
            self._requested += 1
            self._answered = self._requested
            self._queued = None

    def close(self) -> None:
        """Idempotent: no answer is published after this returns."""
        with self._lock:
            self._closed = True
            self._queued = None


class ToolchainDiscovery(LatestLoad):
    """Discover tool executables with a snapshot of the current settings."""

    def __init__(self, parent=None, detector: Callable[[object], Toolchain] | None = None) -> None:
        from forgem.core.toolchain import detect

        def discover(settings):
            try:
                return (detector or detect)(settings)
            except Exception as exc:
                return Toolchain(problems=[f"Looking for the tools failed: {exc}"])

        super().__init__(parent, discover, "forgem-tool-discovery")

    @property
    def searches(self) -> int:
        return self.jobs_started

    def request(self, settings=None) -> None:
        super().request(settings.copy() if hasattr(settings, "copy") else settings)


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
