"""Typed, versioned engineering events: the five item shapes and the stream descriptor (EVT-01).

One :class:`StreamDescriptor` carries everything that is common to a stream (identity, source,
producer, shape, category, payload schema, clock, provenance, ordering, privacy category,
artifact references, loss measurability and size limits), so the items themselves stay small.

Items take one of five immutable shapes (Phase 04 specification section 3):

=====================  ============================================================  ============
Shape                  Meaning                                                       ``seq`` unit
=====================  ============================================================  ============
:class:`Event`         Something at one point, or with no time                       events
:class:`Span`          An interval; either end may be open                           spans
:class:`SampledSeries` Columnar observations at sample instants; nothing is implied   samples
                       between samples
:class:`TransitionSeries` Columnar value changes; a value holds until the next change transitions
:class:`BulkBlock`     A byte range in a raw record artifact, by reference           blocks
=====================  ============================================================  ============

High-volume data stays columnar (:class:`Column`, packed ``bytes`` in native byte order) or by
reference; no per-sample Python object is ever created.  Event payloads are deep-frozen into
tuples, read-only mappings, ``bytes`` and scalars, and are bounded by hard caps
(:data:`MAX_DEPTH`, :data:`HARD_MAX_ELEMENTS`, :data:`HARD_MAX_BYTES`) at construction and by the
stream's :class:`StreamLimits` when written.

Each item computes ``nbytes``, the *accounted* size the queues charge for one queued copy: the
sum of ``sys.getsizeof`` over every payload node, column object and buffer, and the per-item
metadata (type, correlation ids, quality note, observed times, channel names), plus
:data:`ITEM_OVERHEAD` for its delivery record, ingestion sequence and queue slot.
Shared objects are charged per occurrence, so the figure over- rather than under-estimates
retained memory.

Validation is fail-closed: an invalid descriptor raises :class:`DescriptorRefused`; an invalid
item raises :class:`ItemInvalid` carrying a :class:`RejectReason`.  No payload is deserialized
by this module, nothing is evaluated, and nothing touches the filesystem.
"""

from __future__ import annotations

import functools
import math
import re
import sys
from array import array
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any

from forgem.core.events.clocks import Clock, ClockError, Domain
from forgem.core.records import CATEGORIES

EVT_SCHEMA = 1

MAX_DEPTH = 16
HARD_MAX_ELEMENTS = 1_000_000
HARD_MAX_BYTES = 64 * 1024 * 1024
ITEM_OVERHEAD = 256
MAX_CORRELATION = 16
MAX_OBSERVED_TIMES = 8
I64_MIN, U64_END = -(2 ** 63), 2 ** 64

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_TOKEN = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_DOTTED = re.compile(r"^[a-z][a-z0-9-]*(\.[a-z0-9][a-z0-9-]*)*$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_TEXT_MAX = 512


class Shape(str, Enum):
    EVENT = "event"
    SPAN = "span"
    SAMPLED_SERIES = "sampled-series"
    TRANSITION_SERIES = "transition-series"
    BULK_BLOCK = "bulk-block"


class ProvenanceClass(str, Enum):
    """How the data was obtained.  ``imported`` and ``fixture`` also name what the data
    *represents* (see :class:`Provenance`)."""

    EXECUTED = "executed"
    OBSERVED = "observed"
    SAMPLED = "sampled"
    DERIVED = "derived"
    IMPORTED = "imported"
    FIXTURE = "fixture"
    ANNOTATION = "annotation"


#: what an imported or fixture stream may represent
REPRESENTABLE = frozenset({ProvenanceClass.EXECUTED, ProvenanceClass.OBSERVED,
                           ProvenanceClass.SAMPLED, ProvenanceClass.DERIVED,
                           ProvenanceClass.ANNOTATION})


class Quality(str, Enum):
    EXACT = "exact"
    LOWER_BOUND = "lower-bound"
    ESTIMATED = "estimated"
    PARTIAL = "partial"


class RejectReason(str, Enum):
    SCHEMA = "schema"
    SEQ_ORDER = "seq-order"
    TIME_ORDER = "time-order"
    PAYLOAD = "payload"
    SIZE = "size"
    SHAPE = "shape"
    CLOCK = "clock"
    SEMANTICS = "semantics"


class EventError(ValueError):
    """Base class for event-model refusals."""


class DescriptorRefused(EventError):
    """A stream descriptor is invalid; the stream is not opened."""


class UnsupportedSchema(DescriptorRefused):
    """The descriptor uses an ``evt_schema`` this ForgeM cannot write."""


class ItemInvalid(EventError):
    """An item is invalid.  ``reason`` is the :class:`RejectReason` it is counted under."""

    def __init__(self, reason: RejectReason, message: str) -> None:
        super().__init__(message)
        self.reason = RejectReason(reason)


_UNDEFINED = (TypeError, ValueError, OverflowError, AttributeError, KeyError, IndexError,
              RecursionError, MemoryError)


def _item_guard(method):
    """Turn any unexpected failure while validating an item into :class:`ItemInvalid`."""
    @functools.wraps(method)
    def guarded(self):
        try:
            method(self)
        except EventError:
            raise
        except ClockError as error:
            raise ItemInvalid(RejectReason.CLOCK, str(error)) from None
        except _UNDEFINED as error:
            raise ItemInvalid(RejectReason.SCHEMA, f"{type(error).__name__}: {error}"[:300]) from None
    return guarded


def _descriptor_guard(method):
    """Turn any unexpected failure while validating a descriptor part into :class:`DescriptorRefused`."""
    @functools.wraps(method)
    def guarded(self):
        try:
            method(self)
        except EventError:
            raise
        except (ClockError, *_UNDEFINED) as error:
            raise DescriptorRefused(f"{type(error).__name__}: {error}"[:300]) from None
    return guarded


def schema_status(version: Any) -> str:
    """``current`` for :data:`EVT_SCHEMA`, ``newer`` for a later version (open read-only with an
    explanation, as ADR 0011 does for manifests), ``invalid`` otherwise.  There is no older
    version yet; version 1 is the first."""
    if type(version) is not int or version < 1:
        return "invalid"
    return "current" if version == EVT_SCHEMA else "newer"


def _bad(reason: RejectReason, message: str) -> ItemInvalid:
    return ItemInvalid(reason, message)


def _text(value: Any, what: str, error=DescriptorRefused, limit: int = _TEXT_MAX) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(
            ord(ch) < 0x20 for ch in value):
        raise error(f"{what} must be a short, non-empty single-line string")
    return value


def _match(pattern: re.Pattern, value: Any, what: str, error=DescriptorRefused) -> str:
    if not isinstance(value, str) or not pattern.match(value):
        raise error(f"{what} {value!r} is not valid")
    return value


def _u64(value: Any, what: str) -> int:
    if type(value) is not int or not 0 <= value < U64_END:
        raise _bad(RejectReason.PAYLOAD if what == "seq" else RejectReason.CLOCK,
                   f"{what} must be an int in 0..2**64-1")
    return value


def _opt_time(value: Any, what: str) -> int | None:
    return None if value is None else _u64(value, what)


# ---------------------------------------------------------------- payload freezing


class _Budget:
    __slots__ = ("elements", "nbytes", "max_elements", "max_bytes")

    def __init__(self, max_elements: int, max_bytes: int) -> None:
        self.elements = 0
        self.nbytes = 0
        self.max_elements, self.max_bytes = max_elements, max_bytes

    def charge(self, size: int, elements: int = 1) -> None:
        self.elements += elements
        self.nbytes += size
        if self.elements > self.max_elements:
            raise _bad(RejectReason.SIZE, f"payload has more than {self.max_elements} elements")
        if self.nbytes > self.max_bytes:
            raise _bad(RejectReason.SIZE, f"payload is larger than {self.max_bytes} bytes")


def _freeze(value: Any, budget: _Budget, depth: int) -> Any:
    if depth > MAX_DEPTH:
        raise _bad(RejectReason.PAYLOAD, f"payload is nested deeper than {MAX_DEPTH}")
    if type(value) is tuple and len(value) == 2 and type(value[0]) is str and depth < MAX_DEPTH:
        label, scalar = value
        scalar_type = type(scalar)
        if (scalar_type is int and I64_MIN <= scalar < U64_END or
                scalar_type is float and math.isfinite(scalar)):
            size = sys.getsizeof(value) + sys.getsizeof(label) + sys.getsizeof(scalar)
            if budget.elements + 3 <= budget.max_elements and budget.nbytes + size <= budget.max_bytes:
                try:
                    label.encode("utf-8")
                except UnicodeEncodeError:
                    pass
                else:
                    budget.charge(size, 3)
                    return value
    if value is None or isinstance(value, bool):
        budget.charge(sys.getsizeof(value))
        return value
    if type(value) is int:
        if not I64_MIN <= value < U64_END:
            raise _bad(RejectReason.PAYLOAD, "payload integers must fit in -2**63..2**64-1")
        budget.charge(sys.getsizeof(value))
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise _bad(RejectReason.PAYLOAD, "payload floats must be finite")
        budget.charge(sys.getsizeof(value))
        return value
    if type(value) is str:
        if len(value) > budget.max_bytes:
            raise _bad(RejectReason.SIZE, "payload string is too large")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise _bad(RejectReason.PAYLOAD, "payload strings must be valid Unicode") from None
        budget.charge(sys.getsizeof(value))
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        frozen = _owned_bytes(value, budget.max_bytes, "payload bytes are too large")
        budget.charge(sys.getsizeof(frozen))
        return frozen
    if isinstance(value, (tuple, list)):
        budget.charge(sys.getsizeof(value))
        return tuple(_freeze(v, budget, depth + 1) for v in value)
    if isinstance(value, (dict, MappingProxyType)):
        frozen = {}
        for key, item in value.items():
            if type(key) is not str or not key or len(key) > 256:
                raise _bad(RejectReason.PAYLOAD, "payload keys must be non-empty strings")
            budget.charge(sys.getsizeof(key))
            frozen[key] = _freeze(item, budget, depth + 1)
        result = MappingProxyType(frozen)
        budget.charge(sys.getsizeof(frozen) + sys.getsizeof(result))
        return result
    raise _bad(RejectReason.PAYLOAD, f"payload type {type(value).__name__} is not supported")


def _owned_bytes(value: Any, cap: int, too_large: str) -> bytes:
    """An immutable ``bytes`` copy of a bytes-like ``value`` that the caller can no longer change.

    The size comes from a buffer view, never from ``len()``, which a subclass could misreport.
    Exporting the view also stops a ``bytearray`` from being resized while it is measured and
    copied.  Oversized buffers are refused before the copy is allocated, and every later check
    runs on the copy."""
    if type(value) is bytes:
        if len(value) > cap:
            raise _bad(RejectReason.SIZE, too_large)
        return value
    with memoryview(value) as view:
        if view.nbytes > cap:
            raise _bad(RejectReason.SIZE, too_large)
        copy = view.tobytes()
    if len(copy) > cap:
        raise _bad(RejectReason.SIZE, too_large)
    return copy


def freeze_payload(value: Any, max_elements: int = HARD_MAX_ELEMENTS,
                   max_bytes: int = HARD_MAX_BYTES) -> tuple[Any, int, int]:
    """Deep-freeze ``value``; returns ``(frozen, elements, accounted bytes)``.

    Accepted: ``None``, ``bool``, ``int`` in -2**63..2**64-1, finite ``float``, ``str``, bytes-like
    (copied to ``bytes``), ``tuple``/``list`` (to ``tuple``) and ``dict`` with string keys (to a
    read-only mapping).  Anything else, including arbitrary objects, raises :class:`ItemInvalid`."""
    budget = _Budget(min(max_elements, HARD_MAX_ELEMENTS), min(max_bytes, HARD_MAX_BYTES))
    frozen = _freeze(value, budget, 0)
    return frozen, budget.elements, budget.nbytes


# ---------------------------------------------------------------- columns

TYPECODES = {"b": 1, "B": 1, "h": 2, "H": 2, "i": 4, "I": 4, "q": 8, "Q": 8, "f": 4, "d": 8}
for _code, _size in TYPECODES.items():
    assert array(_code).itemsize == _size, _code


@dataclass(frozen=True, slots=True)
class Column:
    """A packed column of ``len(self)`` rows, each ``width`` values of ``typecode``.

    ``data`` is immutable ``bytes`` in the host's native byte order, row-major.  ``width`` > 1
    carries vectors (for example a 128-bit bus value as two ``Q`` words, least significant
    first).  Float columns must be finite.  Persistence (M4.3) must declare byte order."""

    typecode: str
    data: bytes
    width: int = 1

    @_item_guard
    def __post_init__(self) -> None:
        if self.typecode not in TYPECODES:
            raise _bad(RejectReason.PAYLOAD, f"column typecode {self.typecode!r} is not supported")
        if type(self.width) is not int or not 1 <= self.width <= 4096:
            raise _bad(RejectReason.PAYLOAD, "column width must be an int in 1..4096")
        if not isinstance(self.data, (bytes, bytearray, memoryview)):
            raise _bad(RejectReason.PAYLOAD, "column data must be bytes")
        data = _owned_bytes(self.data, HARD_MAX_BYTES, "column is larger than the hard byte cap")
        object.__setattr__(self, "data", data)
        if len(data) % (TYPECODES[self.typecode] * self.width):
            raise _bad(RejectReason.PAYLOAD, "column data is not a whole number of rows")
        if self.typecode in "fd" and self.data and not all(map(math.isfinite, self.view())):
            raise _bad(RejectReason.PAYLOAD, "float columns must be finite")

    @classmethod
    def of(cls, typecode: str, values, width: int = 1) -> "Column":
        if typecode not in TYPECODES:
            raise _bad(RejectReason.PAYLOAD, f"column typecode {typecode!r} is not supported")
        try:
            return cls(typecode, array(typecode, values).tobytes(), width)
        except (OverflowError, TypeError, ValueError) as error:
            raise _bad(RejectReason.PAYLOAD, f"column values do not fit {typecode!r}: {error}") from None

    def __len__(self) -> int:
        return len(self.data) // (TYPECODES[self.typecode] * self.width)

    def view(self) -> memoryview:
        """A read-only flat view of the values (``len(self) * width`` of them)."""
        return memoryview(self.data).cast(self.typecode)

    @property
    def nbytes(self) -> int:
        """Accounted size: the column object and its buffer."""
        return sys.getsizeof(self) + sys.getsizeof(self.data)


def _times(column: Any, what: str) -> Column:
    if not isinstance(column, Column) or column.typecode != "Q" or column.width != 1:
        raise _bad(RejectReason.CLOCK, f"{what} must be a width-1 'Q' Column")
    view = column.view()
    for left, right in zip(view, view[1:]):
        if right < left:
            raise _bad(RejectReason.TIME_ORDER, f"{what} must be non-decreasing")
    return column


# ---------------------------------------------------------------- items


def _common(item: Any) -> None:
    _u64(item.seq, "seq")
    _match(_DOTTED, item.type, "item type", _schema_error)
    if len(item.type) > 128:
        raise _bad(RejectReason.SCHEMA, "item type is too long")
    if item.epoch is not None and (type(item.epoch) is not int or item.epoch < 0):
        raise _bad(RejectReason.CLOCK, "epoch must be a non-negative int or None")
    correlation = tuple(item.correlation)
    if len(correlation) > MAX_CORRELATION or not all(
            isinstance(c, str) and _ID.match(c) for c in correlation):
        raise _bad(RejectReason.PAYLOAD, "correlation must be up to 16 portable identifiers")
    object.__setattr__(item, "correlation", correlation)
    try:
        object.__setattr__(item, "quality", Quality(item.quality))
    except ValueError:
        raise _bad(RejectReason.SCHEMA, f"unknown quality {item.quality!r}") from None
    if item.quality is Quality.ESTIMATED and item.quality_note is None:
        raise _bad(RejectReason.SCHEMA, "an estimated item must state its assumption in quality_note")
    if item.quality_note is not None:
        _text(item.quality_note, "quality_note", _schema_error, 1024)


def _metadata(item: Any) -> int:
    """Accounted size of the per-item fields shared by every shape (type, correlation ids and
    quality note); :data:`ITEM_OVERHEAD` covers the delivery, ingestion sequence and queue slot."""
    size = sys.getsizeof(item) + sys.getsizeof(item.type) + sys.getsizeof(item.correlation)
    size += sum(map(sys.getsizeof, item.correlation))
    if item.quality_note is not None:
        size += sys.getsizeof(item.quality_note)
    return size


def _schema_error(message: str) -> ItemInvalid:
    return ItemInvalid(RejectReason.SCHEMA, message)


def _payload(item: Any) -> int:
    frozen, elements, nbytes = freeze_payload(item.payload)
    object.__setattr__(item, "payload", frozen)
    object.__setattr__(item, "elements", elements)
    return nbytes


@dataclass(frozen=True, slots=True)
class Event:
    """A point observation (``t``) or an observation over a window (``t_window``), or neither.

    ``t`` absent means *no timestamp*, never zero.  ``observed_times`` are ``(Clock, t)`` pairs
    co-recorded in other domains; they are observations, not a mapping."""

    seq: int
    type: str
    payload: Any = None
    t: int | None = None
    epoch: int | None = None
    t_window: tuple[int, int] | None = None
    observed_times: tuple = ()
    correlation: tuple[str, ...] = ()
    quality: Quality = Quality.EXACT
    quality_note: str | None = None
    elements: int = field(default=0, init=False, compare=False)
    nbytes: int = field(default=0, init=False, compare=False)

    shape = Shape.EVENT

    @_item_guard
    def __post_init__(self) -> None:
        _common(self)
        _opt_time(self.t, "t")
        if self.t_window is not None:
            window = tuple(self.t_window)
            if len(window) != 2 or _u64(window[0], "t_window") > _u64(window[1], "t_window"):
                raise _bad(RejectReason.CLOCK, "t_window must be (begin, end) with begin <= end")
            object.__setattr__(self, "t_window", window)
        observed = tuple(tuple(pair) for pair in self.observed_times)
        if len(observed) > MAX_OBSERVED_TIMES:
            raise _bad(RejectReason.CLOCK, "too many observed_times")
        for pair in observed:
            if len(pair) != 2 or not isinstance(pair[0], Clock) or not pair[0].known:
                raise _bad(RejectReason.CLOCK, "observed_times are (known Clock, t) pairs")
            try:
                pair[0].check(pair[1], "observed time")
            except ClockError as error:
                raise _bad(RejectReason.CLOCK, str(error)) from None
        object.__setattr__(self, "observed_times", observed)
        extra = sys.getsizeof(observed) + sum(sys.getsizeof(p) + sys.getsizeof(p[1]) for p in observed)
        if self.t_window is not None:
            extra += sys.getsizeof(self.t_window) + sum(map(sys.getsizeof, self.t_window))
        object.__setattr__(self, "nbytes", ITEM_OVERHEAD + _metadata(self) + extra + _payload(self))

    @property
    def start_time(self) -> int | None:
        if self.t is not None:
            return self.t
        return None if self.t_window is None else self.t_window[0]

    @property
    def end_time(self) -> int | None:
        if self.t is not None:
            return self.t
        return None if self.t_window is None else self.t_window[1]

    @property
    def times(self) -> tuple[int, ...]:
        return tuple(t for t in (self.t, *(self.t_window or ())) if t is not None)

    units = 1


@dataclass(frozen=True, slots=True)
class Span:
    """An interval.  ``begin`` or ``end`` may be ``None`` (open); when both exist, begin <= end."""

    seq: int
    type: str
    begin: int | None = None
    end: int | None = None
    payload: Any = None
    epoch: int | None = None
    correlation: tuple[str, ...] = ()
    quality: Quality = Quality.EXACT
    quality_note: str | None = None
    elements: int = field(default=0, init=False, compare=False)
    nbytes: int = field(default=0, init=False, compare=False)

    shape = Shape.SPAN

    @_item_guard
    def __post_init__(self) -> None:
        _common(self)
        begin, end = _opt_time(self.begin, "begin"), _opt_time(self.end, "end")
        if begin is not None and end is not None and begin > end:
            raise _bad(RejectReason.CLOCK, "a span must have begin <= end")
        object.__setattr__(self, "nbytes", ITEM_OVERHEAD + _metadata(self) + _payload(self))

    @property
    def start_time(self) -> int | None:
        return self.begin if self.begin is not None else self.end

    @property
    def end_time(self) -> int | None:
        return self.end if self.end is not None else self.begin

    @property
    def times(self) -> tuple[int, ...]:
        return tuple(t for t in (self.begin, self.end) if t is not None)

    units = 1


def _channel(name: Any) -> str:
    if not isinstance(name, str) or not _ID.match(name):
        raise _bad(RejectReason.PAYLOAD, f"channel name {name!r} is not a portable identifier")
    return name


@dataclass(frozen=True, slots=True)
class SampledSeries:
    """``len(self)`` samples of ``len(channels)`` channels.  ``seq`` is the index of the first
    sample, so the stream's next ``seq`` advances by ``len(self)``.  ``times`` is a ``Q`` column of
    sample instants; it may be absent only on ``sample-index`` clocks (position = ``seq + i``) or
    ``unknown`` clocks.  No value is implied between samples."""

    seq: int
    type: str
    channels: tuple[str, ...]
    columns: tuple[Column, ...]
    times: Column | None = None
    t_end: int | None = None
    epoch: int | None = None
    correlation: tuple[str, ...] = ()
    quality: Quality = Quality.EXACT
    quality_note: str | None = None
    elements: int = field(default=0, init=False, compare=False)
    nbytes: int = field(default=0, init=False, compare=False)

    shape = Shape.SAMPLED_SERIES

    @_item_guard
    def __post_init__(self) -> None:
        _common(self)
        channels = tuple(_channel(c) for c in self.channels)
        columns = tuple(self.columns)
        if not channels or len(channels) != len(columns) or len(set(channels)) != len(channels):
            raise _bad(RejectReason.PAYLOAD, "a series needs distinct channels, one column each")
        if not all(isinstance(c, Column) for c in columns):
            raise _bad(RejectReason.PAYLOAD, "series columns must be Column instances")
        count = len(columns[0])
        if count == 0 or any(len(c) != count for c in columns):
            raise _bad(RejectReason.PAYLOAD, "series columns must be non-empty and equally long")
        if self.seq + count > U64_END:
            raise _bad(RejectReason.PAYLOAD, "series seq range exceeds 2**64")
        object.__setattr__(self, "channels", channels)
        object.__setattr__(self, "columns", columns)
        if self.times is not None and len(_times(self.times, "times")) != count:
            raise _bad(RejectReason.CLOCK, "times must have one entry per sample")
        _opt_time(self.t_end, "t_end")
        if self.t_end is not None and self.times is not None and self.t_end < self.times.view()[-1]:
            raise _bad(RejectReason.CLOCK, "t_end must not precede the last sample")
        object.__setattr__(self, "elements", count * len(channels))
        size = sum(c.nbytes for c in columns) + (self.times.nbytes if self.times else 0)
        size += sys.getsizeof(channels) + sum(map(sys.getsizeof, channels)) + sys.getsizeof(columns)
        object.__setattr__(self, "nbytes", ITEM_OVERHEAD + _metadata(self) + size)

    def __len__(self) -> int:
        return len(self.columns[0])

    @property
    def units(self) -> int:
        return len(self)

    @property
    def start_time(self) -> int | None:
        return None if self.times is None else self.times.view()[0]

    @property
    def end_time(self) -> int | None:
        if self.t_end is not None:
            return self.t_end
        return None if self.times is None else self.times.view()[-1]


@dataclass(frozen=True, slots=True)
class TransitionSeries:
    """Value changes of one ``channel``: ``values[i]`` holds from ``times[i]`` until the next
    change.  ``mask`` (same typecode, width and length as ``values``) marks unknown or
    high-impedance bits for multi-state signals.  Times are required and non-decreasing."""

    seq: int
    type: str
    channel: str
    times: Column
    values: Column
    mask: Column | None = None
    t_end: int | None = None
    epoch: int | None = None
    correlation: tuple[str, ...] = ()
    quality: Quality = Quality.EXACT
    quality_note: str | None = None
    elements: int = field(default=0, init=False, compare=False)
    nbytes: int = field(default=0, init=False, compare=False)

    shape = Shape.TRANSITION_SERIES

    @_item_guard
    def __post_init__(self) -> None:
        _common(self)
        _channel(self.channel)
        count = len(_times(self.times, "times"))
        if not isinstance(self.values, Column) or len(self.values) != count or count == 0:
            raise _bad(RejectReason.PAYLOAD, "values must be a Column with one row per transition")
        if self.mask is not None and (not isinstance(self.mask, Column) or (
                self.mask.typecode, self.mask.width, len(self.mask)) != (
                self.values.typecode, self.values.width, count)):
            raise _bad(RejectReason.PAYLOAD, "mask must match the values column")
        if self.seq + count > U64_END:
            raise _bad(RejectReason.PAYLOAD, "series seq range exceeds 2**64")
        _opt_time(self.t_end, "t_end")
        if self.t_end is not None and self.t_end < self.times.view()[-1]:
            raise _bad(RejectReason.CLOCK, "t_end must not precede the last transition")
        object.__setattr__(self, "elements", count * self.values.width)
        size = self.times.nbytes + self.values.nbytes + (self.mask.nbytes if self.mask else 0)
        size += sys.getsizeof(self.channel)
        object.__setattr__(self, "nbytes", ITEM_OVERHEAD + _metadata(self) + size)

    def __len__(self) -> int:
        return len(self.times)

    @property
    def units(self) -> int:
        return len(self)

    @property
    def start_time(self) -> int:
        return self.times.view()[0]

    @property
    def end_time(self) -> int:
        return self.t_end if self.t_end is not None else self.times.view()[-1]


@dataclass(frozen=True, slots=True)
class ArtifactRef:
    """A record artifact file by portable name, optionally with the manifest's SHA-256."""

    kind: str
    file: str
    sha256: str | None = None

    @_descriptor_guard
    def __post_init__(self) -> None:
        _match(_DOTTED, self.kind, "artifact kind")
        _match(_FILE, self.file, "artifact file name")
        if ".." in self.file:
            raise DescriptorRefused("artifact file names must not contain '..'")
        if self.sha256 is not None:
            _match(_HEX64, self.sha256, "artifact sha256")


@dataclass(frozen=True, slots=True)
class BulkBlock:
    """``length`` bytes at ``offset`` of a declared artifact file; ``item_count`` when known.
    The event core never opens the file."""

    seq: int
    type: str
    file: str
    offset: int
    length: int
    item_count: int | None = None
    t_first: int | None = None
    t_last: int | None = None
    epoch: int | None = None
    correlation: tuple[str, ...] = ()
    quality: Quality = Quality.EXACT
    quality_note: str | None = None
    elements: int = field(default=1, init=False, compare=False)
    nbytes: int = field(default=ITEM_OVERHEAD, init=False, compare=False)

    shape = Shape.BULK_BLOCK

    @_item_guard
    def __post_init__(self) -> None:
        _common(self)
        _match(_FILE, self.file, "block file", lambda m: _bad(RejectReason.PAYLOAD, m))
        if type(self.offset) is not int or self.offset < 0 or type(self.length) is not int or \
                self.length <= 0 or self.offset + self.length > U64_END:
            raise _bad(RejectReason.PAYLOAD, "a block needs offset >= 0 and length > 0")
        if self.item_count is not None and (type(self.item_count) is not int or self.item_count < 0):
            raise _bad(RejectReason.PAYLOAD, "item_count must be a non-negative int or None")
        first, last = _opt_time(self.t_first, "t_first"), _opt_time(self.t_last, "t_last")
        if first is not None and last is not None and first > last:
            raise _bad(RejectReason.CLOCK, "t_first must not follow t_last")
        if first is None and last is not None:
            raise _bad(RejectReason.CLOCK, "t_last needs t_first")
        object.__setattr__(self, "nbytes", ITEM_OVERHEAD + _metadata(self) + sys.getsizeof(self.file))

    units = 1

    @property
    def start_time(self) -> int | None:
        return self.t_first

    @property
    def end_time(self) -> int | None:
        return self.t_last if self.t_last is not None else self.t_first

    @property
    def times(self) -> tuple[int, ...]:
        return tuple(t for t in (self.t_first, self.t_last) if t is not None)


ITEM_TYPES = {cls.shape: cls for cls in (Event, Span, SampledSeries, TransitionSeries, BulkBlock)}
UNIT_NAMES = {Shape.EVENT: "events", Shape.SPAN: "spans", Shape.SAMPLED_SERIES: "samples",
              Shape.TRANSITION_SERIES: "transitions", Shape.BULK_BLOCK: "blocks"}


# ---------------------------------------------------------------- descriptor


@dataclass(frozen=True, slots=True)
class Source:
    """What produced the data, for example ``Source("renode", "machine-0/sysbus.usart2")``."""

    kind: str
    instance: str

    @_descriptor_guard
    def __post_init__(self) -> None:
        _match(_TOKEN, self.kind, "source kind")
        _text(self.instance, "source instance", limit=128)


@dataclass(frozen=True, slots=True)
class Producer:
    """The ForgeM adapter (or in-process extension) that wrote the stream."""

    name: str
    version: int

    @_descriptor_guard
    def __post_init__(self) -> None:
        _match(_DOTTED, self.name, "producer name")
        if type(self.version) is not int or self.version < 1:
            raise DescriptorRefused("producer version must be a positive int")


@dataclass(frozen=True, slots=True)
class PayloadSchema:
    name: str
    version: int

    @_descriptor_guard
    def __post_init__(self) -> None:
        _match(_DOTTED, self.name, "payload schema name")
        if type(self.version) is not int or self.version < 1:
            raise DescriptorRefused("payload schema version must be a positive int")


@dataclass(frozen=True, slots=True)
class Provenance:
    """How the data was obtained (``kind``) and, for ``imported`` and ``fixture`` streams, what it
    represents (``represents``): an imported ReTrace file is ``imported`` *and* represents
    ``executed`` instructions; a test-authored stream is ``fixture`` and never real data.
    ``derived`` data (or data representing derived data) lists its ``inputs`` and
    ``assumptions``."""

    kind: ProvenanceClass
    method: str
    inputs: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    represents: ProvenanceClass | None = None

    @_descriptor_guard
    def __post_init__(self) -> None:
        try:
            kind = ProvenanceClass(self.kind)
            represents = None if self.represents is None else ProvenanceClass(self.represents)
        except ValueError:
            raise DescriptorRefused("unknown provenance class") from None
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "represents", represents)
        _text(self.method, "provenance method")
        object.__setattr__(self, "inputs", tuple(_text(i, "provenance input", limit=128)
                                                 for i in tuple(self.inputs)))
        object.__setattr__(self, "assumptions", tuple(_text(a, "assumption")
                                                      for a in tuple(self.assumptions)))
        if kind in (ProvenanceClass.IMPORTED, ProvenanceClass.FIXTURE):
            if represents not in REPRESENTABLE:
                raise DescriptorRefused(f"{kind.value} provenance must say what it represents "
                                        f"(one of {sorted(r.value for r in REPRESENTABLE)})")
        elif represents is not None:
            raise DescriptorRefused("only imported and fixture provenance carry 'represents'")
        if ProvenanceClass.DERIVED in (kind, represents) and (not self.inputs or not self.assumptions):
            raise DescriptorRefused("derived data must list its inputs and assumptions")

    @property
    def semantic(self) -> ProvenanceClass:
        """What the data represents: ``represents`` when set, otherwise ``kind``."""
        return self.represents or self.kind


@dataclass(frozen=True, slots=True)
class StreamLimits:
    """Per-stream size limits, enforced on every write (counted as ``size`` rejections)."""

    max_item_bytes: int = 1024 * 1024
    max_block_samples: int = 1_000_000
    max_payload_elements: int = 10_000
    max_channels: int = 256

    @_descriptor_guard
    def __post_init__(self) -> None:
        for name, hard in (("max_item_bytes", HARD_MAX_BYTES), ("max_block_samples", HARD_MAX_ELEMENTS),
                           ("max_payload_elements", HARD_MAX_ELEMENTS), ("max_channels", 4096)):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= hard:
                raise DescriptorRefused(f"{name} must be an int in 1..{hard}")


def _reserved_scheduler(name: str) -> bool:
    return name.startswith("rtos.task-switch") or name.startswith("rtos.scheduler.") or \
        name == "rtos.scheduler"


def _reserved_utilization(name: str) -> bool:
    return "utilization" in name or "utilisation" in name


def semantic_violation(name: str, basis: frozenset | None) -> str | None:
    """Why ``name`` (a category or item type) is not allowed for data with this semantic
    ``basis`` (``None`` = unknown, which fails closed), or ``None`` if it is allowed.

    * ``rtos.task-switch*`` and ``rtos.scheduler.*`` are reserved for executed scheduler events
      from instrumentation; sampled current-task observations never use them.
    * Nothing whose basis may include sampled data is called utilization: sample share is not
      measured CPU utilization."""
    if _reserved_scheduler(name) and basis != frozenset({ProvenanceClass.EXECUTED}):
        return f"{name!r} is reserved for executed scheduler events"
    if _reserved_utilization(name) and (basis is None or ProvenanceClass.SAMPLED in basis):
        return f"{name!r} must not describe sampled data (sample share is not utilization)"
    return None


@dataclass(frozen=True, slots=True)
class StreamDescriptor:
    """Everything common to one stream.  Construction validates; :class:`EventSession` adds the
    session-level checks (unique ``stream_id``, derived inputs exist, reserved semantics)."""

    stream_id: str
    session_id: str
    source: Source
    producer: Producer
    shape: Shape
    category: str
    payload_schema: PayloadSchema
    clock: Clock
    provenance: Provenance
    time_ordered: bool = False
    privacy_category: str | None = None
    artifact_refs: tuple[ArtifactRef, ...] = ()
    loss_measurable: bool | None = None
    loss_reason: str | None = None
    limits: StreamLimits = field(default_factory=StreamLimits)
    evt_schema: int = EVT_SCHEMA

    @_descriptor_guard
    def __post_init__(self) -> None:
        status = schema_status(self.evt_schema)
        if status == "newer":
            raise UnsupportedSchema(f"evt_schema {self.evt_schema} is newer than {EVT_SCHEMA}; "
                                    "such streams can only be opened read-only")
        if status == "invalid":
            raise DescriptorRefused(f"evt_schema {self.evt_schema!r} is not valid")
        _match(_ID, self.stream_id, "stream_id")
        _match(_ID, self.session_id, "session_id")
        for name, kind in (("source", Source), ("producer", Producer),
                           ("payload_schema", PayloadSchema), ("clock", Clock),
                           ("provenance", Provenance), ("limits", StreamLimits)):
            if not isinstance(getattr(self, name), kind):
                raise DescriptorRefused(f"{name} must be a {kind.__name__}")
        try:
            object.__setattr__(self, "shape", Shape(self.shape))
        except ValueError:
            raise DescriptorRefused(f"unknown shape {self.shape!r}") from None
        _match(_DOTTED, self.category, "category")
        if len(self.category) > 64:
            raise DescriptorRefused("category is too long")
        if type(self.time_ordered) is not bool:
            raise DescriptorRefused("time_ordered must be a bool")
        if self.time_ordered and not self.clock.orderable:
            raise DescriptorRefused(f"{self.clock.domain.value} cannot declare time order")
        if self.shape is Shape.TRANSITION_SERIES and not self.clock.known:
            raise DescriptorRefused("transition series need a known clock")
        if self.privacy_category is not None and self.privacy_category not in CATEGORIES:
            raise DescriptorRefused(f"privacy_category must be one of {CATEGORIES}")
        refs = tuple(self.artifact_refs)
        if not all(isinstance(r, ArtifactRef) for r in refs) or len({r.file for r in refs}) != len(refs):
            raise DescriptorRefused("artifact_refs must be distinct ArtifactRef files")
        object.__setattr__(self, "artifact_refs", refs)
        if self.shape is Shape.BULK_BLOCK and not refs:
            raise DescriptorRefused("bulk-block streams must declare their artifact files")
        if self.loss_measurable not in (None, True, False):
            raise DescriptorRefused("loss_measurable must be None, True or False")
        if self.loss_measurable is False:
            _text(self.loss_reason, "loss_reason")
        elif self.loss_reason is not None:
            raise DescriptorRefused("loss_reason is only given when loss is not measurable")
        if _reserved_scheduler(self.category) or _reserved_utilization(self.category):
            base = self.provenance.semantic
            if base is not ProvenanceClass.DERIVED:
                problem = semantic_violation(self.category, frozenset({base}))
                if problem:
                    raise DescriptorRefused(problem)

    @property
    def unit_name(self) -> str:
        return UNIT_NAMES[self.shape]

    @property
    def files(self) -> frozenset[str]:
        return frozenset(r.file for r in self.artifact_refs)

    def item_type(self) -> type:
        return ITEM_TYPES[self.shape]
