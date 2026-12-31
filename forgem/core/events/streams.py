"""Session-scoped, bounded, in-process event streaming (EVT-01 M4.1).

An :class:`EventSession` owns its streams and subscriptions; nothing is global.  Producers open
a stream with a :class:`~forgem.core.events.model.StreamDescriptor` and get a
:class:`StreamWriter`; consumers :meth:`~EventSession.subscribe` and get a bounded
:class:`Subscription` they pull from.  The core starts **no threads**: a producer's
:meth:`StreamWriter.write` routes the item into every covering subscription's queue under one
session lock, and consumers take from their own queue.  No user callback is ever invoked while
an internal lock is held; the only callbacks are :class:`CancelToken` callbacks, and those run
after the token releases its own lock.

**Memory bounds (admission control).**  Every subscription has a :class:`Budget` (items and
accounted bytes).  A subscription is admitted only if, for every stream it covers, the sum of
the covering subscriptions' budgets fits the stream's queue budget, the sum of all
subscriptions' budgets fits the session budget, and its byte budget is at least the stream's
``max_item_bytes`` (so a valid item always fits an empty queue).  Each queue enforces its own
budget, so the per-stream and per-session bounds hold at every instant by construction.  Bytes
are charged per queued copy (``item.nbytes``), a conservative figure because copies share one
immutable item.

**Policies.**  A ``pausable`` producer (importers, replay, file readers) blocks while any
``lossless`` subscriber is full, and wakes on room, on cancellation, on close or on its
timeout.  A ``live`` producer (samplers, engine-fed adapters) never blocks: ``latest``
subscribers evict their oldest pending item, counted as ``dropped`` for that consumer only.
``lossless`` subscriptions are refused on live streams and on wildcard subscriptions, so a
live producer can never be paused and a slow consumer never causes loss elsewhere.

**Accounting** (all counts in items; ``*_units`` in the shape's unit: events, spans, samples,
transitions or blocks; bytes are accounted bytes unless named ``artifact_bytes``):

* per stream: ``captured = accepted + rejected + aborted``.  ``late`` items (written after
  close) are counted separately and are not captured.  ``unrouted`` counts accepted items that
  had no subscriber.  ``persisted`` is ``None``: nothing persists in M4.1.  ``seq_gaps`` and
  ``seq_missing`` (in seq units) come from gaps in the producer's ``seq``.  ``evicted``,
  ``truncated_*`` and ``source_loss`` are reported by the producer and kept separate from queue
  drops, so no loss is counted twice.  If the descriptor says ``loss_measurable=False``, source
  loss is ``unknown``, never zero.
* per subscription: ``enqueued = taken + dropped + abandoned + pending``.

**Lifecycle.**  A stream is ``open``, then ``closing`` (no more writes, items still pending),
then ``closed``, with reason ``completed``, ``cancelled``, ``failed``, ``truncated`` or
``session-ended``.  :meth:`EventSession.close` ends every open stream, lets consumers drain for
at most ``drain_timeout`` seconds, then abandons what is left (counted).  It is idempotent and
bounded.  Cancelling a stream's token closes it as ``cancelled`` and wakes its blocked writers;
cancelling a subscription's token closes it and makes :meth:`Subscription.get` raise
:class:`Cancelled`.

Every public method is thread-safe.  Items are immutable, so delivering one object to many
consumers is safe.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Callable, Iterator, Mapping

from forgem.core.events.clocks import ClockError, Domain
from forgem.core.events.model import (
    BulkBlock, DescriptorRefused, EventError, ItemInvalid, ProvenanceClass, RejectReason,
    SampledSeries, Shape, StreamDescriptor, TransitionSeries, _ID, semantic_violation)

_DETAIL_MAX = 200
CLOSE_REASONS = ("completed", "cancelled", "failed", "truncated", "session-ended")


class Cancelled(Exception):
    """The operation's own cancellation token fired."""


class SessionClosed(EventError):
    """The session no longer accepts streams or subscriptions."""


class SubscriptionRefused(EventError):
    """A subscription would break a policy or a memory budget."""


class SubscriptionClosed(Exception):
    """Nothing more can arrive on this subscription."""


class CancelToken:
    """A thread-safe, one-shot cancellation flag with callbacks.

    Callbacks run once, in the cancelling thread, after the token's lock is released.  A callback
    added after cancellation runs immediately in the adding thread.  Exceptions from callbacks
    are swallowed so every callback runs; :attr:`callback_errors` counts them."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._next = 0
        self.reason: str | None = None
        self.callback_errors = 0

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self, reason: str = "cancelled") -> None:
        with self._lock:
            if self._event.is_set():
                return
            self.reason = str(reason)[:_DETAIL_MAX]
            callbacks = list(self._callbacks.values())
            self._callbacks.clear()
            self._event.set()
        for callback in callbacks:
            self._run(callback)

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise Cancelled(self.reason)

    def add_callback(self, callback: Callable[[], None]) -> int | None:
        with self._lock:
            if not self._event.is_set():
                self._next += 1
                self._callbacks[self._next] = callback
                return self._next
        self._run(callback)
        return None

    def remove_callback(self, handle: int | None) -> None:
        if handle is not None:
            with self._lock:
                self._callbacks.pop(handle, None)

    def _run(self, callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception:
            self.callback_errors += 1


class ProducerPolicy(str, Enum):
    PAUSABLE = "pausable"
    LIVE = "live"


class ConsumerPolicy(str, Enum):
    LOSSLESS = "lossless"
    LATEST = "latest"


@dataclass(frozen=True, slots=True)
class Budget:
    """A memory bound: at most ``max_items`` items and ``max_bytes`` accounted bytes."""

    max_items: int
    max_bytes: int

    def __post_init__(self) -> None:
        for name in ("max_items", "max_bytes"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise EventError(f"{name} must be a positive int")

    def holds(self, items: int, nbytes: int) -> bool:
        return items <= self.max_items and nbytes <= self.max_bytes


SESSION_BUDGET = Budget(1_000_000, 64 * 1024 * 1024)
SUBSCRIPTION_BUDGET = Budget(10_000, 8 * 1024 * 1024)


class Outcome(str, Enum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    ABORTED = "aborted"
    LATE = "late"


@dataclass(frozen=True, slots=True)
class WriteResult:
    """What happened to one write.  ``ingest_seq`` is the session-wide arrival order of an
    accepted item; it is never execution order."""

    outcome: Outcome
    reason: RejectReason | None = None
    detail: str | None = None
    ingest_seq: int | None = None

    @property
    def accepted(self) -> bool:
        return self.outcome is Outcome.ACCEPTED


@dataclass(frozen=True, slots=True)
class Delivery:
    stream_id: str
    ingest_seq: int
    item: Any


@dataclass(frozen=True, slots=True)
class StreamStatus:
    """A consistent snapshot of one stream's state and counters (see the module docstring)."""

    stream_id: str
    state: str
    reason: str | None
    error: str | None
    policy: ProducerPolicy
    unit_name: str
    epoch: int
    discontinuities: int
    captured: int
    accepted: int
    rejected: Mapping[str, int]
    aborted: int
    late: int
    unrouted: int
    persisted: int | None
    accepted_units: int
    accepted_bytes: int
    artifact_bytes: int
    seq_gaps: int
    seq_missing: int
    evicted: int
    truncated_items: int
    truncated_bytes: int
    source_loss: int | None
    source_loss_state: str
    loss_reason: str | None
    dropped: Mapping[str, int]
    pending_items: int
    pending_bytes: int
    peak_pending_items: int
    peak_pending_bytes: int

    @property
    def rejected_total(self) -> int:
        return sum(self.rejected.values())

    def balanced(self) -> bool:
        return self.captured == self.accepted + self.rejected_total + self.aborted


@dataclass(frozen=True, slots=True)
class StreamEnd:
    """The last thing a subscription delivers for a stream: why it ended, with its final status
    at the moment it closed."""

    stream_id: str
    reason: str
    error: str | None
    status: StreamStatus


@dataclass(frozen=True, slots=True)
class SubscriptionStatus:
    sub_id: str
    name: str
    policy: ConsumerPolicy
    capacity: Budget
    streams: tuple[str, ...] | None
    closed: bool
    enqueued: int
    taken: int
    dropped: int
    abandoned: int
    pending_items: int
    pending_bytes: int
    peak_items: int
    peak_bytes: int

    def balanced(self) -> bool:
        return self.enqueued == self.taken + self.dropped + self.abandoned + self.pending_items


@dataclass(frozen=True, slots=True)
class SessionReport:
    session_id: str
    drained: bool
    drain_seconds: float
    streams: tuple[StreamStatus, ...]
    subscriptions: tuple[SubscriptionStatus, ...]
    peak_pending_items: int
    peak_pending_bytes: int


class _Stream:
    def __init__(self, descriptor: StreamDescriptor, policy: ProducerPolicy, budget: Budget,
                 basis: frozenset | None) -> None:
        self.descriptor = descriptor
        self.id = descriptor.stream_id
        self.policy = policy
        self.budget = budget
        self.basis = basis
        self.state = "open"
        self.reason: str | None = None
        self.error: str | None = None
        self.epoch = descriptor.clock.epoch
        self.discontinuities = 0
        self.next_seq: int | None = None
        self.last_time: int | None = None
        self.captured = self.accepted = self.aborted = self.late = self.unrouted = 0
        self.rejected: dict[str, int] = {}
        self.accepted_units = self.accepted_bytes = self.artifact_bytes = 0
        self.seq_gaps = self.seq_missing = 0
        self.evicted = self.truncated_items = self.truncated_bytes = 0
        self.source_loss: int | None = None
        self.dropped: dict[str, int] = {}
        self.pending_items = self.pending_bytes = 0
        self.peak_items = self.peak_bytes = 0
        self.subs: list[_Sub] = []
        self.token: CancelToken | None = None
        self.handle: int | None = None

    def reject(self, reason: RejectReason, detail: str) -> WriteResult:
        self.rejected[reason.value] = self.rejected.get(reason.value, 0) + 1
        return WriteResult(Outcome.REJECTED, reason, detail[:_DETAIL_MAX])

    def snapshot(self) -> StreamStatus:
        d = self.descriptor
        if d.loss_measurable is False:
            loss, loss_state = None, "unknown"
        elif self.source_loss is None:
            loss, loss_state = None, "not-reported"
        else:
            loss, loss_state = self.source_loss, "reported"
        return StreamStatus(
            self.id, self.state, self.reason, self.error, self.policy, d.unit_name, self.epoch,
            self.discontinuities, self.captured, self.accepted, MappingProxyType(dict(self.rejected)),
            self.aborted, self.late, self.unrouted, None, self.accepted_units, self.accepted_bytes,
            self.artifact_bytes, self.seq_gaps, self.seq_missing, self.evicted,
            self.truncated_items, self.truncated_bytes, loss, loss_state, d.loss_reason,
            MappingProxyType(dict(self.dropped)), self.pending_items, self.pending_bytes,
            self.peak_items, self.peak_bytes)


class _Sub:
    def __init__(self, sub_id: str, name: str, policy: ConsumerPolicy, capacity: Budget,
                 streams: frozenset | None) -> None:
        self.id, self.name, self.policy, self.capacity, self.streams = sub_id, name, policy, capacity, streams
        self.queue: deque[Delivery] = deque()
        self.ends: deque[StreamEnd] = deque()
        self.marked: set[str] = set()
        self.delivered_ends: set[str] = set()
        self.per_stream: dict[str, int] = {}
        self.pending_bytes = 0
        self.enqueued = self.taken = self.dropped = self.abandoned = 0
        self.peak_items = self.peak_bytes = 0
        self.closed = False
        self.token: CancelToken | None = None
        self.handle: int | None = None

    def covers(self, stream_id: str) -> bool:
        return self.streams is None or stream_id in self.streams

    def room(self, nbytes: int) -> bool:
        return self.capacity.holds(len(self.queue) + 1, self.pending_bytes + nbytes)

    def snapshot(self) -> SubscriptionStatus:
        return SubscriptionStatus(
            self.id, self.name, self.policy, self.capacity,
            None if self.streams is None else tuple(sorted(self.streams)), self.closed,
            self.enqueued, self.taken, self.dropped, self.abandoned, len(self.queue),
            self.pending_bytes, self.peak_items, self.peak_bytes)


def _position(item: Any, descriptor: StreamDescriptor) -> tuple[int | None, int | None]:
    """(first, last) position of an item on its stream's clock."""
    if isinstance(item, SampledSeries) and item.times is None and \
            descriptor.clock.domain is Domain.SAMPLE_INDEX:
        return item.seq, item.seq + len(item) - 1
    return item.start_time, item.end_time


def _clock_problem(item: Any, descriptor: StreamDescriptor) -> str | None:
    clock = descriptor.clock
    if isinstance(item, (SampledSeries, TransitionSeries)):
        times = item.times
        if times is None:
            if clock.domain not in (Domain.SAMPLE_INDEX, Domain.UNKNOWN):
                return f"sampled series on {clock.domain.value} need times"
            return None
        if not clock.known:
            return "the stream clock is unknown, so items carry no times"
        values = [times.view()[-1]] + ([item.t_end] if item.t_end is not None else [])
    else:
        values = list(item.times)
        if not clock.known:
            return "the stream clock is unknown, so items carry no times" if values else None
    try:
        for value in values:
            clock.check(value)
    except ClockError as error:
        return str(error)
    return None


class EventSession:
    """Owner of one session's streams and subscriptions.  Use as a context manager, or call
    :meth:`close`.  ``cancel`` (optional) cancels every stream of the session."""

    def __init__(self, session_id: str, budget: Budget = SESSION_BUDGET,
                 cancel: CancelToken | None = None, max_streams: int = 1024) -> None:
        if not isinstance(session_id, str) or not _ID.match(session_id):
            raise EventError("session_id must be a portable identifier")
        if not isinstance(budget, Budget) or type(max_streams) is not int or max_streams < 1:
            raise EventError("budget must be a Budget and max_streams a positive int")
        self.session_id = session_id
        self.budget = budget
        self.max_streams = max_streams
        self._lock = threading.Lock()
        self._space = threading.Condition(self._lock)
        self._data = threading.Condition(self._lock)
        self._close_lock = threading.Lock()
        self._streams: dict[str, _Stream] = {}
        self._subs: dict[str, _Sub] = {}
        self._next_sub = 0
        self._ingest = 0
        self._pending_items = self._pending_bytes = 0
        self._peak_items = self._peak_bytes = 0
        self._state = "open"
        self._cancelled = False
        self._report: SessionReport | None = None
        self._token = cancel
        self._handle = cancel.add_callback(self._on_session_cancel) if cancel else None

    # ------------------------------------------------------------ registration

    def open_stream(self, descriptor: StreamDescriptor,
                    policy: ProducerPolicy = ProducerPolicy.PAUSABLE,
                    queue: Budget | None = None, cancel: CancelToken | None = None) -> "StreamWriter":
        if not isinstance(descriptor, StreamDescriptor):
            raise DescriptorRefused("open_stream needs a StreamDescriptor")
        policy = ProducerPolicy(policy)
        queue = self.budget if queue is None else queue
        if not isinstance(queue, Budget):
            raise DescriptorRefused("queue must be a Budget")
        if descriptor.session_id != self.session_id:
            raise DescriptorRefused("the descriptor belongs to another session")
        with self._lock:
            if self._state != "open" or self._cancelled:
                raise SessionClosed(f"session {self.session_id} is {self._state}")
            if descriptor.stream_id in self._streams:
                raise DescriptorRefused(f"stream {descriptor.stream_id} already exists in this session")
            if len(self._streams) >= self.max_streams:
                raise DescriptorRefused(f"the session already has {self.max_streams} streams")
            basis = self._basis(descriptor)
            problem = semantic_violation(descriptor.category, basis)
            if problem:
                raise DescriptorRefused(problem)
            wildcard = [s for s in self._subs.values() if not s.closed and s.streams is None]
            try:
                self._admit(wildcard, queue, descriptor.limits.max_item_bytes, "the stream's queue")
            except SubscriptionRefused as error:
                raise DescriptorRefused(f"existing wildcard subscriptions do not fit: {error}") from None
            stream = _Stream(descriptor, policy, queue, basis)
            stream.subs = wildcard
            self._streams[stream.id] = stream
        if cancel is not None:
            stream.token = cancel
            stream.handle = cancel.add_callback(lambda: self._on_stream_cancel(stream))
        return StreamWriter(self, stream)

    def _basis(self, descriptor: StreamDescriptor) -> frozenset | None:
        provenance = descriptor.provenance
        if provenance.semantic is not ProvenanceClass.DERIVED:
            return frozenset({provenance.semantic})
        basis: set | None = set()
        for name in provenance.inputs:
            if name in self._streams:
                upstream = self._streams[name].basis
                basis = None if basis is None or upstream is None else basis | upstream
            elif name in descriptor.files:
                basis = None
            else:
                raise DescriptorRefused(f"derived input {name!r} is neither a stream of this "
                                        "session nor a declared artifact file")
        return None if basis is None else frozenset(basis)

    @staticmethod
    def _admit(subs, budget: Budget, max_item_bytes: int, what: str, extra: Budget | None = None) -> None:
        items = sum(s.capacity.max_items for s in subs) + (extra.max_items if extra else 0)
        nbytes = sum(s.capacity.max_bytes for s in subs) + (extra.max_bytes if extra else 0)
        if not budget.holds(items, nbytes):
            raise SubscriptionRefused(f"subscription budgets ({items} items, {nbytes} bytes) "
                                      f"exceed {what} ({budget.max_items}, {budget.max_bytes})")
        small = [s.name for s in subs if s.capacity.max_bytes < max_item_bytes]
        if (extra and extra.max_bytes < max_item_bytes) or small:
            raise SubscriptionRefused(f"a subscription byte budget is below max_item_bytes "
                                      f"{max_item_bytes}, so a valid item could never fit")

    def subscribe(self, streams=None, policy: ConsumerPolicy = ConsumerPolicy.LATEST,
                  capacity: Budget = SUBSCRIPTION_BUDGET, cancel: CancelToken | None = None,
                  name: str = "consumer") -> "Subscription":
        """Receive items written *after* subscribing.  ``streams=None`` subscribes to every stream,
        present and future (``latest`` only)."""
        policy = ConsumerPolicy(policy)
        if not isinstance(capacity, Budget):
            raise SubscriptionRefused("capacity must be a Budget")
        if not isinstance(name, str) or not _ID.match(name):
            raise SubscriptionRefused("name must be a portable identifier")
        wanted = None if streams is None else frozenset(streams)
        if wanted is not None and (not wanted or not all(isinstance(s, str) for s in wanted)):
            raise SubscriptionRefused("streams must be a non-empty collection of stream ids")
        if wanted is None and policy is ConsumerPolicy.LOSSLESS:
            raise SubscriptionRefused("wildcard subscriptions are 'latest' only")
        with self._lock:
            if self._state != "open":
                raise SessionClosed(f"session {self.session_id} is {self._state}")
            if wanted is None:
                covered = [s for s in self._streams.values() if s.state == "open"]
            else:
                missing = [s for s in wanted if s not in self._streams or self._streams[s].state != "open"]
                if missing:
                    raise SubscriptionRefused(f"streams {sorted(missing)} are not open in this session")
                covered = [self._streams[s] for s in sorted(wanted)]
            for stream in covered:
                if policy is ConsumerPolicy.LOSSLESS and stream.policy is ProducerPolicy.LIVE:
                    raise SubscriptionRefused(f"{stream.id} is live and can never wait for a "
                                              "lossless consumer; subscribe with 'latest'")
                self._admit([s for s in stream.subs if not s.closed], stream.budget,
                            stream.descriptor.limits.max_item_bytes, f"the queue of {stream.id}",
                            capacity)
            self._admit([s for s in self._subs.values() if not s.closed], self.budget, 1,
                        "the session budget", capacity)
            self._next_sub += 1
            sub = _Sub(f"sub-{self._next_sub}", name, policy, capacity, wanted)
            self._subs[sub.id] = sub
            for stream in covered:
                stream.subs = [*stream.subs, sub]
        if cancel is not None:
            sub.token = cancel
            sub.handle = cancel.add_callback(lambda: self._on_sub_cancel(sub))
        return Subscription(self, sub)

    # ------------------------------------------------------------ inspection

    def streams(self) -> tuple[StreamStatus, ...]:
        with self._lock:
            return tuple(s.snapshot() for s in self._streams.values())

    def stream(self, stream_id: str) -> StreamStatus:
        with self._lock:
            return self._streams[stream_id].snapshot()

    def descriptor(self, stream_id: str) -> StreamDescriptor:
        with self._lock:
            return self._streams[stream_id].descriptor

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def pending(self) -> tuple[int, int, int, int]:
        """(items, bytes, peak items, peak bytes) queued across the whole session."""
        with self._lock:
            return self._pending_items, self._pending_bytes, self._peak_items, self._peak_bytes

    # ------------------------------------------------------------ shutdown

    def close(self, drain_timeout: float = 2.0) -> SessionReport:
        """End every open stream (``session-ended``), let consumers drain for at most
        ``drain_timeout`` seconds, abandon what is left, and return the final report.
        Idempotent; concurrent callers get the same report."""
        with self._close_lock:
            if self._report is not None:
                return self._report
            started = time.monotonic()
            with self._lock:
                self._state = "closing"
                for stream in list(self._streams.values()):
                    if stream.state == "open":
                        self._end_stream(stream, "session-ended")
                deadline = started + max(0.0, float(drain_timeout))
                while self._pending_items:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._space.wait(remaining)
                drained = self._pending_items == 0
                for sub in self._subs.values():
                    self._abandon(sub)
                self._state = "closed"
                self._space.notify_all()
                self._data.notify_all()
                report = SessionReport(
                    self.session_id, drained, time.monotonic() - started,
                    tuple(s.snapshot() for s in self._streams.values()),
                    tuple(s.snapshot() for s in self._subs.values()),
                    self._peak_items, self._peak_bytes)
                handles = [(s.token, s.handle) for s in (*self._streams.values(), *self._subs.values())]
            for token, handle in handles + [(self._token, self._handle)]:
                if token is not None:
                    token.remove_callback(handle)
            self._report = report
            return report

    def __enter__(self) -> "EventSession":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ internals (lock held)

    def _end_stream(self, stream: _Stream, reason: str, error: str | None = None) -> None:
        if stream.state != "open":
            return
        stream.state = "closing" if stream.pending_items else "closed"
        stream.reason, stream.error = reason, error
        status = stream.snapshot()
        for sub in stream.subs:
            if not sub.closed and stream.id not in sub.marked:
                sub.marked.add(stream.id)
                sub.ends.append(StreamEnd(stream.id, reason, error, status))
        if stream.token is not None:
            stream.token.remove_callback(stream.handle)
        self._space.notify_all()
        self._data.notify_all()

    def _enqueue(self, sub: _Sub, delivery: Delivery, stream: _Stream, nbytes: int) -> None:
        sub.queue.append(delivery)
        sub.enqueued += 1
        sub.pending_bytes += nbytes
        sub.per_stream[stream.id] = sub.per_stream.get(stream.id, 0) + 1
        sub.peak_items = max(sub.peak_items, len(sub.queue))
        sub.peak_bytes = max(sub.peak_bytes, sub.pending_bytes)
        stream.pending_items += 1
        stream.pending_bytes += nbytes
        stream.peak_items = max(stream.peak_items, stream.pending_items)
        stream.peak_bytes = max(stream.peak_bytes, stream.pending_bytes)
        self._pending_items += 1
        self._pending_bytes += nbytes
        self._peak_items = max(self._peak_items, self._pending_items)
        self._peak_bytes = max(self._peak_bytes, self._pending_bytes)

    def _release(self, sub: _Sub, delivery: Delivery) -> None:
        stream = self._streams[delivery.stream_id]
        nbytes = delivery.item.nbytes
        sub.pending_bytes -= nbytes
        sub.per_stream[stream.id] -= 1
        stream.pending_items -= 1
        stream.pending_bytes -= nbytes
        self._pending_items -= 1
        self._pending_bytes -= nbytes
        if stream.state == "closing" and not stream.pending_items:
            stream.state = "closed"

    def _evict(self, sub: _Sub) -> None:
        delivery = sub.queue.popleft()
        self._release(sub, delivery)
        sub.dropped += 1
        stream = self._streams[delivery.stream_id]
        stream.dropped[sub.name] = stream.dropped.get(sub.name, 0) + 1

    def _abandon(self, sub: _Sub) -> None:
        while sub.queue:
            self._release(sub, sub.queue.popleft())
            sub.abandoned += 1

    def _detach(self, sub: _Sub) -> None:
        sub.closed = True
        self._abandon(sub)
        sub.ends.clear()
        for stream in self._streams.values():
            if sub in stream.subs:
                stream.subs = [s for s in stream.subs if s is not sub]
        if sub.token is not None:
            sub.token.remove_callback(sub.handle)
        self._space.notify_all()
        self._data.notify_all()

    def _take(self, sub: _Sub) -> Delivery | StreamEnd | None:
        for index, end in enumerate(sub.ends):
            if not sub.per_stream.get(end.stream_id):
                del sub.ends[index]
                sub.delivered_ends.add(end.stream_id)
                return end
        if sub.queue:
            delivery = sub.queue.popleft()
            self._release(sub, delivery)
            sub.taken += 1
            self._space.notify_all()
            return delivery
        return None

    def _exhausted(self, sub: _Sub) -> bool:
        if sub.closed:
            return True
        if sub.streams is not None:
            return sub.streams <= sub.delivered_ends or (
                self._state == "closed" and not sub.queue and not sub.ends)
        return self._state != "open" and not sub.queue and not sub.ends and all(
            s.state != "open" for s in self._streams.values())

    # ------------------------------------------------------------ cancellation callbacks

    def _on_session_cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            for stream in list(self._streams.values()):
                self._end_stream(stream, "cancelled")

    def _on_stream_cancel(self, stream: _Stream) -> None:
        with self._lock:
            self._end_stream(stream, "cancelled")

    def _on_sub_cancel(self, sub: _Sub) -> None:
        with self._lock:
            if not sub.closed:
                self._detach(sub)


class StreamWriter:
    """The producer side of one stream.  Thread-safe; normally owned by one producer."""

    def __init__(self, session: EventSession, stream: _Stream) -> None:
        self._session = session
        self._stream = stream
        self.descriptor = stream.descriptor

    @property
    def stream_id(self) -> str:
        return self._stream.id

    @property
    def epoch(self) -> int:
        with self._session._lock:
            return self._stream.epoch

    def _check(self, item: Any) -> tuple[RejectReason, str] | None:
        """Checks that need no stream state; run before taking the session lock."""
        d, stream = self.descriptor, self._stream
        if not isinstance(item, d.item_type()):
            return RejectReason.SHAPE, f"{d.stream_id} carries {d.shape.value} items"
        limits = d.limits
        if item.nbytes > limits.max_item_bytes:
            return RejectReason.SIZE, f"item has {item.nbytes} accounted bytes, over {limits.max_item_bytes}"
        if d.shape in (Shape.EVENT, Shape.SPAN) and item.elements > limits.max_payload_elements:
            return RejectReason.SIZE, f"payload has {item.elements} elements, over {limits.max_payload_elements}"
        if d.shape in (Shape.SAMPLED_SERIES, Shape.TRANSITION_SERIES) and len(item) > limits.max_block_samples:
            return RejectReason.SIZE, f"block has {len(item)} rows, over {limits.max_block_samples}"
        if d.shape is Shape.SAMPLED_SERIES and len(item.channels) > limits.max_channels:
            return RejectReason.SIZE, f"block has {len(item.channels)} channels, over {limits.max_channels}"
        if item.type != d.category and not item.type.startswith(d.category + "."):
            return RejectReason.SCHEMA, f"type {item.type!r} is outside category {d.category!r}"
        problem = semantic_violation(item.type, stream.basis)
        if problem:
            return RejectReason.SEMANTICS, problem
        if isinstance(item, BulkBlock) and item.file not in d.files:
            return RejectReason.PAYLOAD, f"block file {item.file!r} is not a declared artifact"
        problem = _clock_problem(item, d)
        if problem:
            return RejectReason.CLOCK, problem
        return None

    def _order(self, item: Any) -> tuple[RejectReason, str] | None:
        stream, d = self._stream, self.descriptor
        epoch = d.clock.epoch if item.epoch is None else item.epoch
        if epoch != stream.epoch:
            return RejectReason.CLOCK, f"item epoch {epoch} is not the current epoch {stream.epoch}"
        if stream.next_seq is not None and item.seq < stream.next_seq:
            return RejectReason.SEQ_ORDER, f"seq {item.seq} is below the next expected {stream.next_seq}"
        if d.time_ordered:
            first, _ = _position(item, d)
            if first is None:
                return RejectReason.TIME_ORDER, "items of a time-ordered stream need a time"
            if stream.last_time is not None and first < stream.last_time:
                return RejectReason.TIME_ORDER, f"time {first} precedes {stream.last_time}"
        return None

    def write(self, item: Any, timeout: float | None = None) -> WriteResult:
        """Validate, order-check and route one item.  Pausable streams wait while a lossless
        subscriber is full (until room, cancel, close or ``timeout``); live streams never wait."""
        problem = self._check(item)
        session, stream = self._session, self._stream
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with session._lock:
            if stream.state != "open":
                stream.late += 1
                return WriteResult(Outcome.LATE, detail=f"stream is {stream.state}")
            stream.captured += 1
            if problem:
                return stream.reject(*problem)
            while True:
                problem = self._order(item)
                if problem:
                    return stream.reject(*problem)
                targets = stream.subs
                if stream.policy is ProducerPolicy.PAUSABLE and any(
                        s.policy is ConsumerPolicy.LOSSLESS and not s.room(item.nbytes) for s in targets):
                    remaining = None if deadline is None else deadline - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        stream.aborted += 1
                        return WriteResult(Outcome.ABORTED, detail="timeout")
                    session._space.wait(remaining)
                    if stream.state != "open":
                        stream.aborted += 1
                        return WriteResult(Outcome.ABORTED, detail=stream.reason or stream.state)
                    continue
                break
            if stream.next_seq is not None and item.seq > stream.next_seq:
                stream.seq_gaps += 1
                stream.seq_missing += item.seq - stream.next_seq
            stream.next_seq = item.seq + item.units
            if self.descriptor.time_ordered:
                stream.last_time = _position(item, self.descriptor)[1]
            session._ingest += 1
            stream.accepted += 1
            stream.accepted_units += item.units
            stream.accepted_bytes += item.nbytes
            if isinstance(item, BulkBlock):
                stream.artifact_bytes += item.length
            if not targets:
                stream.unrouted += 1
                return WriteResult(Outcome.ACCEPTED, ingest_seq=session._ingest)
            delivery = Delivery(stream.id, session._ingest, item)
            for sub in targets:
                if sub.closed:
                    continue
                while not sub.room(item.nbytes) and sub.queue:
                    session._evict(sub)
                session._enqueue(sub, delivery, stream, item.nbytes)
            if targets:
                session._data.notify_all()
            return WriteResult(Outcome.ACCEPTED, ingest_seq=delivery.ingest_seq)

    def write_fields(self, timeout: float | None = None, **fields: Any) -> WriteResult:
        """Build an item of the stream's shape from untrusted ``fields``; construction failures are
        captured and counted as rejections like any other invalid item."""
        try:
            item = self.descriptor.item_type()(**fields)
        except ItemInvalid as error:
            return self._count_rejection(error.reason, str(error))
        except ClockError as error:
            return self._count_rejection(RejectReason.CLOCK, str(error))
        except (TypeError, ValueError) as error:
            return self._count_rejection(RejectReason.SCHEMA, f"{type(error).__name__}: {error}")
        return self.write(item, timeout)

    def _count_rejection(self, reason: RejectReason, detail: str) -> WriteResult:
        with self._session._lock:
            stream = self._stream
            if stream.state != "open":
                stream.late += 1
                return WriteResult(Outcome.LATE, detail=f"stream is {stream.state}")
            stream.captured += 1
            return stream.reject(reason, detail)

    def discontinuity(self, reason: str) -> int:
        """Record a reset, restart or unresolved wrap: the epoch increments, time order restarts,
        and later items must carry the new ``epoch``.  Returns the new epoch."""
        if not isinstance(reason, str) or not reason.strip():
            raise EventError("a discontinuity needs a reason")
        with self._session._lock:
            stream = self._stream
            if stream.state != "open":
                raise EventError(f"stream {stream.id} is {stream.state}")
            stream.epoch += 1
            stream.discontinuities += 1
            stream.last_time = None
            return stream.epoch

    def _add(self, name: str, count: int) -> None:
        if type(count) is not int or count < 0:
            raise EventError(f"{name} must be a non-negative int")
        with self._session._lock:
            setattr(self._stream, name, (getattr(self._stream, name) or 0) + count)

    def report_source_loss(self, count: int) -> None:
        """Loss the source itself reports (for example an engine's dropped-event counter)."""
        if self.descriptor.loss_measurable is False:
            raise EventError("this stream declared that source loss cannot be measured")
        self._add("source_loss", count)

    def report_evicted(self, count: int) -> None:
        """Items the producer's own ring buffer discarded before writing them here."""
        self._add("evicted", count)

    def report_truncated(self, items: int, nbytes: int = 0) -> None:
        """Items and bytes not captured because a producer cap was reached."""
        self._add("truncated_items", items)
        self._add("truncated_bytes", nbytes)

    def close(self, reason: str = "completed") -> StreamStatus:
        if reason not in CLOSE_REASONS or reason == "session-ended":
            raise EventError(f"close reason must be one of {CLOSE_REASONS[:4]}")
        return self._close(reason, None)

    def fail(self, error: BaseException | str) -> StreamStatus:
        """Close this stream as ``failed``; other streams continue."""
        text = error if isinstance(error, str) else f"{type(error).__name__}: {error}"
        return self._close("failed", text[:512])

    def _close(self, reason: str, error: str | None) -> StreamStatus:
        with self._session._lock:
            self._session._end_stream(self._stream, reason, error)
            return self._stream.snapshot()

    def status(self) -> StreamStatus:
        with self._session._lock:
            return self._stream.snapshot()

    def __enter__(self) -> "StreamWriter":
        return self

    def __exit__(self, kind, error, _tb) -> None:
        if error is not None:
            self.fail(error)
        else:
            self._close("completed", None)


class Subscription:
    """The consumer side: a bounded queue pulled with :meth:`get`.  Thread-safe."""

    def __init__(self, session: EventSession, sub: _Sub) -> None:
        self._session = session
        self._sub = sub

    @property
    def sub_id(self) -> str:
        return self._sub.id

    def get(self, timeout: float | None = None) -> Delivery | StreamEnd | None:
        """The next :class:`Delivery` or :class:`StreamEnd`; ``None`` on timeout.  Raises
        :class:`Cancelled` if this subscription's token fired and :class:`SubscriptionClosed`
        when nothing more can arrive."""
        session, sub = self._session, self._sub
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with session._lock:
            while True:
                if sub.token is not None and sub.token.cancelled:
                    raise Cancelled(sub.token.reason)
                got = session._take(sub)
                if got is not None:
                    return got
                if session._exhausted(sub):
                    raise SubscriptionClosed(sub.id)
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return None
                session._data.wait(remaining)

    def get_batch(self, max_items: int, timeout: float | None = None) -> list:
        """Up to ``max_items`` deliveries and ends: waits for the first, then takes what is ready."""
        if type(max_items) is not int or max_items < 1:
            raise EventError("max_items must be a positive int")
        first = self.get(timeout)
        if first is None:
            return []
        batch = [first]
        with self._session._lock:
            while len(batch) < max_items:
                got = self._session._take(self._sub)
                if got is None:
                    break
                batch.append(got)
        return batch

    def __iter__(self) -> Iterator[Delivery | StreamEnd]:
        while True:
            try:
                yield self.get()
            except SubscriptionClosed:
                return

    def close(self) -> SubscriptionStatus:
        """Stop receiving; pending items are abandoned (counted) and capacity is released."""
        with self._session._lock:
            if not self._sub.closed:
                self._session._detach(self._sub)
            return self._sub.snapshot()

    def status(self) -> SubscriptionStatus:
        with self._session._lock:
            return self._sub.snapshot()

    def __enter__(self) -> "Subscription":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
