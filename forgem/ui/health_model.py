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


class ToolchainDiscovery(QObject):
    """Find the tools on a worker thread and publish the newest answer through :attr:`found`.

    At most one search runs at a time, so a folder that never answers cannot pile up threads.
    A request made during a search is remembered (only the newest one) and runs as soon as the
    current search ends; the answer to any superseded request is dropped, never shown.  Each
    request uses a copy of the settings taken when it was made."""

    #: The newest requested discovery finished (:class:`~forgem.core.toolchain.Toolchain`).
    found = Signal(object)
    _arrived = Signal(object)

    def __init__(self, parent=None, detector: Callable[[object], Toolchain] | None = None) -> None:
        super().__init__(parent)
        self._detector = detector
        self._lock = threading.Lock()
        self._closed = False
        self._requested = 0
        self._answered = 0
        self._running = False
        self._queued: tuple[int, object] | None = None
        self.searches = 0
        self._arrived.connect(self._on_arrived, Qt.ConnectionType.QueuedConnection)

    @property
    def pending(self) -> bool:
        """A requested answer has not been published yet."""
        return not self._closed and self._answered < self._requested

    @property
    def closed(self) -> bool:
        return self._closed

    def request(self, settings=None) -> None:
        """Look for the tools again with ``settings`` (copied now); returns at once."""
        snapshot = settings.copy() if settings is not None and hasattr(settings, "copy") else settings
        with self._lock:
            if self._closed:
                return
            self._requested += 1
            job = (self._requested, snapshot)
            if self._running:
                self._queued = job
                return
            self._running = True
        threading.Thread(target=self._work, args=(job,), name="forgem-tool-discovery", daemon=True).start()

    def _detect(self, settings) -> Toolchain:
        if self._detector is not None:
            return self._detector(settings)
        from forgem.core.toolchain import detect
        return detect(settings)

    def _work(self, job) -> None:
        while job is not None:
            generation, settings = job
            self.searches += 1
            try:
                tc = self._detect(settings)
            except Exception as exc:          # never lose the answer: report why discovery failed
                tc = Toolchain(problems=[f"Looking for the tools failed: {exc}"])
            with self._lock:
                if self._closed:
                    self._running = False
                    return
                job, self._queued = self._queued, None
                self._running = job is not None
                try:
                    self._arrived.emit((generation, tc))
                except RuntimeError:          # the Qt object is gone
                    self._closed = True
                    self._running = False
                    return

    def _on_arrived(self, reply) -> None:
        generation, tc = reply
        if self._closed or generation != self._requested:
            return
        self._answered = generation
        self.found.emit(tc)

    def close(self) -> None:
        """Idempotent: no answer is published after this returns (a running search is abandoned)."""
        with self._lock:
            self._closed = True
            self._queued = None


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
