"""Clock domains, timestamps, epochs, alignment mappings and ordered merge (EVT-01, ADR 0003).

A :class:`Clock` names one time base: its *domain* (what kind of clock), its *scope* (which
instance: a process, a machine, a CPU, a sampler), its *epoch* (incremented on every reset,
restart or unresolved discontinuity), its *unit* and its *resolution*.  Timestamps are plain
``int`` values in the clock's unit, between 0 and 2**64 - 1.  Floats are never accepted as
timestamps; they are for display only.

Rules this module enforces:

* Two timestamps are comparable only when their clocks are identical (domain, scope, epoch,
  unit, resolution and wrap width) **and** the domain is orderable.  ``host-wallclock`` can
  jump and ``unknown`` has no time, so neither is ever used for ordering.
  :func:`require_comparable` raises :class:`ClockMismatch` otherwise.  Equal numbers in
  different domains are never treated as the same instant.
* A wrapping counter is unwrapped only when the caller proves that at most ``max_step`` raw
  units can pass between consecutive observations and ``max_step`` is below the wrap width.
  Without that proof :class:`Unwrapper` keeps raw values, labels them unproven, and starts a
  new epoch whenever the value decreases.
* A :class:`ClockMapping` is an explicit, derived object: model, segments, anchors,
  uncertainty (``None`` means unbounded), method, inputs and assumptions.  Mapping a value
  outside its validity range raises :class:`OutsideValidity`; nothing is extrapolated.  The
  result keeps the original clock and timestamp.  ForgeM derives no production mapping in
  Phase 04; this module only provides the object and the refusals.
* :func:`merge` orders items from several streams only when every stream uses the same
  orderable clock and declares time order.  Ties across streams are flagged ``unordered``;
  adjacent positions never imply causality.

The module is Qt-free and touches no filesystem.  All objects are immutable.
"""

from __future__ import annotations

import functools
import heapq
import re
from dataclasses import dataclass, field, replace
from enum import Enum
from fractions import Fraction
from typing import Any, Iterable, Iterator

U64 = 2 ** 64


class Domain(str, Enum):
    """The closed clock-domain vocabulary (Phase 04 specification section 4)."""

    HOST_MONOTONIC = "host-monotonic"
    HOST_WALLCLOCK = "host-wallclock"
    RENODE_VIRTUAL = "renode-virtual"
    QEMU_VIRTUAL = "qemu-virtual"
    INSTRUCTION_ORDER = "instruction-order"
    INSTRUCTION_COUNT = "instruction-count"
    TARGET_CYCLE = "target-cycle"
    RTOS_TICK = "rtos-tick"
    DEVICE_LOCAL = "device-local"
    HDL_SIM = "hdl-sim"
    SAMPLE_INDEX = "sample-index"
    UNKNOWN = "unknown"


TIME_UNITS = ("fs", "ps", "ns", "us", "ms", "s")

#: allowed units per domain; ``None`` means the producer declares its own unit token
UNITS: dict[Domain, tuple[str, ...] | None] = {
    Domain.HOST_MONOTONIC: ("ns",),
    Domain.HOST_WALLCLOCK: ("ns",),
    Domain.RENODE_VIRTUAL: TIME_UNITS,
    Domain.QEMU_VIRTUAL: ("ns",),
    Domain.INSTRUCTION_ORDER: ("ordinal",),
    Domain.INSTRUCTION_COUNT: ("instructions",),
    Domain.TARGET_CYCLE: ("cycles",),
    Domain.RTOS_TICK: ("ticks",),
    Domain.DEVICE_LOCAL: None,
    Domain.HDL_SIM: TIME_UNITS,
    Domain.SAMPLE_INDEX: ("samples",),
    Domain.UNKNOWN: ("none",),
}

#: domains whose counters may declare a wrap width
COUNTER_DOMAINS = frozenset({Domain.INSTRUCTION_COUNT, Domain.TARGET_CYCLE, Domain.RTOS_TICK,
                             Domain.DEVICE_LOCAL})
#: domains that never order events
UNORDERED_DOMAINS = frozenset({Domain.HOST_WALLCLOCK, Domain.UNKNOWN})
#: domains that carry ordering only, with no duration, so they never take part in a mapping
ORDINAL_DOMAINS = frozenset({Domain.INSTRUCTION_ORDER})

_SCOPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}$")
_UNIT = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TEXT_MAX = 512


class ClockError(ValueError):
    """Base class for clock refusals."""


class ClockMismatch(ClockError):
    """Two values are not comparable, or a mapping was applied to the wrong clock or epoch."""


class OutsideValidity(ClockError):
    """A mapping was asked to convert a value outside the source range it covers."""


class OrderingRefused(ClockError):
    """A merge was requested that the declared clocks and orderings cannot support."""


def check_timestamp(value: Any, what: str = "timestamp") -> int:
    """Return ``value`` if it is an integer in ``[0, 2**64)``; raise :class:`ClockError` otherwise."""
    if type(value) is not int:
        raise ClockError(f"{what} must be an int, not {type(value).__name__}")
    if not 0 <= value < U64:
        raise ClockError(f"{what} {value} is outside 0..2**64-1")
    return value


def _exact(value: Any, what: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise ClockError(f"{what} must be an int or Fraction, not {type(value).__name__}")
    return Fraction(value)


def _text(value: Any, what: str, *, required: bool = True) -> str:
    if not isinstance(value, str) or (required and not value.strip()):
        raise ClockError(f"{what} must be a non-empty string")
    if len(value) > _TEXT_MAX or any(ord(ch) < 0x20 for ch in value):
        raise ClockError(f"{what} is too long or contains control characters")
    return value


def _guard(method):
    """Turn any unexpected failure while validating a clock object into :class:`ClockError`."""
    @functools.wraps(method)
    def guarded(self):
        try:
            method(self)
        except ClockError:
            raise
        except (TypeError, ValueError, OverflowError, AttributeError, RecursionError) as error:
            raise ClockError(f"{type(error).__name__}: {error}"[:300]) from None
    return guarded


@dataclass(frozen=True, slots=True)
class Clock:
    """One time base.  ``resolution`` is the smallest step a timestamp can resolve, in ``unit``."""

    domain: Domain
    scope: str
    unit: str
    resolution: Fraction = Fraction(1)
    epoch: int = 0
    wraps_at: int | None = None

    @_guard
    def __post_init__(self) -> None:
        try:
            domain = Domain(self.domain)
        except ValueError:
            raise ClockError(f"unknown clock domain {self.domain!r}") from None
        object.__setattr__(self, "domain", domain)
        if not isinstance(self.scope, str) or not _SCOPE.match(self.scope):
            raise ClockError(f"clock scope {self.scope!r} is not a portable identifier")
        allowed = UNITS[domain]
        if not isinstance(self.unit, str) or not _UNIT.match(self.unit) or (
                allowed is not None and self.unit not in allowed):
            raise ClockError(f"unit {self.unit!r} is not valid for {domain.value}")
        resolution = _exact(self.resolution, "resolution")
        if resolution <= 0:
            raise ClockError("resolution must be positive")
        object.__setattr__(self, "resolution", resolution)
        if type(self.epoch) is not int or self.epoch < 0:
            raise ClockError("epoch must be a non-negative int")
        if self.wraps_at is not None:
            if domain not in COUNTER_DOMAINS:
                raise ClockError(f"{domain.value} is not a counter domain and cannot wrap")
            if type(self.wraps_at) is not int or not 2 <= self.wraps_at <= U64:
                raise ClockError("wraps_at must be an int between 2 and 2**64")
        if domain is Domain.UNKNOWN and (self.scope != "none" or self.wraps_at is not None):
            raise ClockError("the unknown clock has scope 'none' and no wrap width")

    @classmethod
    def unknown(cls) -> "Clock":
        """The clock of a stream whose items carry no time."""
        return cls(Domain.UNKNOWN, "none", "none")

    @property
    def known(self) -> bool:
        return self.domain is not Domain.UNKNOWN

    @property
    def orderable(self) -> bool:
        """Whether timestamps on this clock may be used to order items."""
        return self.domain not in UNORDERED_DOMAINS

    def identity(self) -> tuple:
        """Everything that must match for two timestamps to be comparable."""
        return (self.domain, self.scope, self.epoch, self.unit, self.resolution, self.wraps_at)

    def at_epoch(self, epoch: int) -> "Clock":
        return replace(self, epoch=epoch)

    def label(self) -> str:
        """A short human-readable label, for example ``renode-virtual[machine-0]#0 (ps)``."""
        return f"{self.domain.value}[{self.scope}]#{self.epoch} ({self.unit})"

    def check(self, value: Any, what: str = "timestamp") -> int:
        """Validate a timestamp for this clock (raw counter values must be below ``wraps_at``)."""
        if not self.known:
            raise ClockError("the unknown clock carries no timestamps")
        value = check_timestamp(value, what)
        if self.wraps_at is not None and value >= self.wraps_at:
            raise ClockError(f"{what} {value} is not below the wrap width {self.wraps_at}")
        return value


def comparable(a: Clock, b: Clock) -> bool:
    """True only for one identical, orderable clock."""
    return a.orderable and b.orderable and a.identity() == b.identity()


def require_comparable(a: Clock, b: Clock) -> None:
    if not a.orderable or not b.orderable:
        raise ClockMismatch(f"{a.label()} or {b.label()} is not orderable")
    if a.identity() != b.identity():
        raise ClockMismatch(f"{a.label()} and {b.label()} are different clocks; "
                            "an explicit mapping is required")


def compare(a: Clock, ta: int, b: Clock, tb: int) -> int:
    """-1, 0 or 1 for two timestamps on the same orderable clock; :class:`ClockMismatch` otherwise.

    0 means *equal timestamp*, never *same instant causally*."""
    require_comparable(a, b)
    ta, tb = a.check(ta), b.check(tb)
    return (ta > tb) - (ta < tb)


@dataclass(frozen=True, slots=True)
class Unwrapped:
    """One unwrapped observation.  ``proven`` is False when no step bound was supplied, so the
    value is the raw counter and differences within the epoch are not proven durations."""

    epoch: int
    value: int
    proven: bool
    discontinuity: bool


class Unwrapper:
    """Turn raw readings of a wrapping counter into monotonic values, without guessing.

    ``max_step`` is a *proven* bound on how far the raw counter can advance between two
    consecutive readings (for example sample period x counter rate, both known).  It must be
    below ``wraps_at``.  With the bound, a step ``(raw - previous) mod wraps_at`` within it is
    unwrapped; any other step is a discontinuity and starts a new epoch.  Without the bound,
    values stay raw (``proven`` is False) and a decrease starts a new epoch.

    One instance belongs to one producer; it is not shared between threads.
    """

    def __init__(self, clock: Clock, max_step: int | None = None) -> None:
        if clock.wraps_at is None:
            raise ClockError(f"{clock.label()} does not declare wraps_at")
        if max_step is not None and (type(max_step) is not int or not 0 < max_step < clock.wraps_at):
            raise ClockError("max_step must be a positive int below wraps_at")
        self.clock = clock
        self.max_step = max_step
        self.epoch = clock.epoch
        self._raw: int | None = None
        self._value = 0

    def reset(self) -> int:
        """Record a known reset of the source counter; returns the new epoch."""
        self.epoch += 1
        self._raw = None
        return self.epoch

    def feed(self, raw: int) -> Unwrapped:
        raw = self.clock.check(raw, "counter reading")
        wraps = self.clock.wraps_at
        if self._raw is None:
            self._raw, self._value = raw, raw
            return Unwrapped(self.epoch, raw, self.max_step is not None, False)
        previous, self._raw = self._raw, raw
        if self.max_step is not None:
            step = (raw - previous) % wraps
            if step <= self.max_step and self._value + step < U64:
                self._value += step
                return Unwrapped(self.epoch, self._value, True, False)
        elif raw >= previous:
            self._value = raw
            return Unwrapped(self.epoch, raw, False, False)
        self.epoch += 1
        self._value = raw
        return Unwrapped(self.epoch, raw, self.max_step is not None, True)


@dataclass(frozen=True, slots=True)
class Anchor:
    """One observed correspondence ``source_t`` <-> ``target_t``.  ``target_before`` and
    ``target_after`` optionally bracket the target observation (for example host time before and
    after a Renode Monitor query)."""

    source_t: int
    target_t: int
    target_before: int | None = None
    target_after: int | None = None

    @_guard
    def __post_init__(self) -> None:
        check_timestamp(self.source_t, "anchor source_t")
        check_timestamp(self.target_t, "anchor target_t")
        low = self.target_t if self.target_before is None else check_timestamp(self.target_before)
        high = self.target_t if self.target_after is None else check_timestamp(self.target_after)
        if not low <= self.target_t <= high:
            raise ClockError("an anchor bracket must contain its target time")


@dataclass(frozen=True, slots=True)
class Segment:
    """``target = offset + rate * (source - start)`` for ``start <= source < end``."""

    start: int
    end: int
    offset: Fraction
    rate: Fraction = Fraction(1)

    @_guard
    def __post_init__(self) -> None:
        check_timestamp(self.start, "segment start")
        if type(self.end) is not int or not self.start < self.end <= U64:
            raise ClockError("a segment must have start < end <= 2**64")
        object.__setattr__(self, "offset", _exact(self.offset, "segment offset"))
        rate = _exact(self.rate, "segment rate")
        if rate <= 0:
            raise ClockError("a segment rate must be positive")
        object.__setattr__(self, "rate", rate)

    def contains(self, t: int) -> bool:
        return self.start <= t < self.end

    def apply(self, t: int) -> Fraction:
        return self.offset + self.rate * (t - self.start)


MAPPING_MODELS = ("offset", "linear", "piecewise")


@dataclass(frozen=True, slots=True)
class AlignedTime:
    """A derived timestamp.  The original clock and value are always kept beside it."""

    original_clock: Clock
    original_t: int
    clock: Clock
    value: Fraction
    uncertainty: Fraction | None
    mapping_id: str

    @property
    def floor(self) -> int:
        return self.value.numerator // self.value.denominator


@dataclass(frozen=True, slots=True)
class ClockMapping:
    """An explicit alignment from ``source`` to ``target`` (provenance class ``derived``)."""

    mapping_id: str
    source: Clock
    target: Clock
    model: str
    segments: tuple[Segment, ...]
    anchors: tuple[Anchor, ...]
    uncertainty: Fraction | None
    method: str
    inputs: tuple[str, ...]
    assumptions: tuple[str, ...] = field(default=())

    @_guard
    def __post_init__(self) -> None:
        if not isinstance(self.mapping_id, str) or not _ID.match(self.mapping_id):
            raise ClockError("mapping_id must be a portable identifier")
        for side in (self.source, self.target):
            if not isinstance(side, Clock):
                raise ClockError("mapping clocks must be Clock instances")
            if not side.known or side.domain in ORDINAL_DOMAINS:
                raise ClockError(f"{side.domain.value} cannot take part in a time mapping")
        if self.source.identity() == self.target.identity():
            raise ClockError("a mapping needs two different clocks")
        if self.model not in MAPPING_MODELS:
            raise ClockError(f"mapping model must be one of {MAPPING_MODELS}")
        segments = tuple(self.segments)
        if not segments or not all(isinstance(seg, Segment) for seg in segments):
            raise ClockError("a mapping needs at least one Segment")
        if self.model != "piecewise" and len(segments) != 1:
            raise ClockError(f"the {self.model} model has exactly one segment")
        if self.model == "offset" and segments[0].rate != 1:
            raise ClockError("the offset model has rate 1")
        for left, right in zip(segments, segments[1:]):
            if left.end != right.start:
                raise ClockError("piecewise segments must be contiguous and in order")
        object.__setattr__(self, "segments", segments)
        if self.uncertainty is not None:
            bound = _exact(self.uncertainty, "uncertainty")
            if bound < 0:
                raise ClockError("uncertainty must be non-negative, or None for unbounded")
            object.__setattr__(self, "uncertainty", bound)
        _text(self.method, "method")
        inputs = tuple(self.inputs)
        if not inputs:
            raise ClockError("a mapping is derived and must list its inputs")
        object.__setattr__(self, "inputs", tuple(_text(i, "input") for i in inputs))
        object.__setattr__(self, "assumptions",
                           tuple(_text(a, "assumption") for a in tuple(self.assumptions)))
        anchors = tuple(self.anchors)
        if not anchors or not all(isinstance(a, Anchor) for a in anchors):
            raise ClockError("a mapping needs at least one Anchor")
        object.__setattr__(self, "anchors", anchors)
        for anchor in anchors:
            segment = self._segment(anchor.source_t)
            if segment is None:
                raise ClockError("every anchor must lie inside the mapping's validity range")
            if self.uncertainty is not None:
                error = abs(segment.apply(anchor.source_t) - anchor.target_t)
                if error > self.uncertainty:
                    raise ClockError(f"anchor at {anchor.source_t} disagrees with the model by "
                                     f"{error}, more than the stated uncertainty")

    @property
    def validity(self) -> tuple[int, int]:
        """Half-open source range ``[start, end)`` the mapping covers."""
        return self.segments[0].start, self.segments[-1].end

    def _segment(self, t: int) -> Segment | None:
        for segment in self.segments:
            if segment.contains(t):
                return segment
        return None

    def map(self, clock: Clock, t: int) -> AlignedTime:
        if not isinstance(clock, Clock) or clock.identity() != self.source.identity():
            raise ClockMismatch(f"mapping {self.mapping_id} applies to {self.source.label()}, "
                                f"not {getattr(clock, 'label', lambda: clock)()}")
        t = clock.check(t)
        segment = self._segment(t)
        if segment is None:
            start, end = self.validity
            raise OutsideValidity(f"{t} is outside [{start}, {end}) of mapping {self.mapping_id}")
        return AlignedTime(clock, t, self.target, segment.apply(t), self.uncertainty, self.mapping_id)


@dataclass(frozen=True, slots=True)
class Merged:
    """One item from :func:`merge`.  ``unordered`` marks a tie with another stream's item."""

    stream_id: str
    item: Any
    unordered: bool


def merge(*streams: tuple[Any, Iterable[Any]], epoch: int | None = None) -> Iterator[Merged]:
    """Merge ``(descriptor, items)`` pairs by ``(start time, stream_id, seq)``.

    Every descriptor must use one identical orderable clock and declare ``time_ordered``.
    Items are taken in the given epoch (default: the descriptors' clock epoch) and are ordered
    by their start time (``item.start_time``); the interior samples of series and blocks are
    not interleaved.  An item without a start time, in another epoch, or out of its stream's
    declared order raises :class:`OrderingRefused` during iteration.  Items from different
    streams with equal start times are flagged ``unordered``.  The tie buffer holds one group
    of equal timestamps at a time.
    """
    if not streams:
        return iter(())
    clocks = [descriptor.clock for descriptor, _ in streams]
    for descriptor, _ in streams:
        if not descriptor.time_ordered:
            raise OrderingRefused(f"stream {descriptor.stream_id} does not declare time order")
        require_comparable(clocks[0], descriptor.clock)
    want = clocks[0].epoch if epoch is None else epoch
    return _merge(streams, want)


def _keyed(descriptor: Any, items: Iterable[Any], epoch: int) -> Iterator[tuple]:
    last = None
    default_epoch = descriptor.clock.epoch
    for item in items:
        start = getattr(item, "start_time", None)
        if start is None:
            raise OrderingRefused(f"an item of {descriptor.stream_id} has no time")
        item_epoch = default_epoch if item.epoch is None else item.epoch
        if item_epoch != epoch:
            raise OrderingRefused(f"an item of {descriptor.stream_id} is in epoch {item_epoch}, "
                                  f"not {epoch}")
        if last is not None and start < last:
            raise OrderingRefused(f"{descriptor.stream_id} broke its declared time order")
        last = start
        yield start, descriptor.stream_id, item.seq, item


def _merge(streams, epoch: int) -> Iterator[Merged]:
    merged = heapq.merge(*(_keyed(d, items, epoch) for d, items in streams),
                         key=lambda entry: entry[:3])
    group: list[tuple] = []
    for entry in merged:
        if group and entry[0] != group[0][0]:
            yield from _flush(group)
            group = []
        group.append(entry)
    yield from _flush(group)


def _flush(group: list[tuple]) -> Iterator[Merged]:
    tie = len({entry[1] for entry in group}) > 1
    for _, stream_id, _, item in group:
        yield Merged(stream_id, item, tie)
