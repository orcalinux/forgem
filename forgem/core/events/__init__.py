"""Unified engineering events (EVT-01, ADR 0003, Phase 04 specification).

A Qt-free, filesystem-free core shared by the GUI, the CLI, tests and future in-process
producers:

* :mod:`~forgem.core.events.clocks`: clock domains, integer timestamps, epochs, wraparound,
  explicit alignment mappings and the ordered merge.
* :mod:`~forgem.core.events.model`: the five typed item shapes, stream descriptors,
  provenance, validation and reserved semantics.
* :mod:`~forgem.core.events.streams`: session-scoped producers and consumers with bounded
  queues, backpressure, loss accounting and cancellation.

M4.1 provides the in-memory core only.  Importers, persistence, indexes and queries are later
milestones (M4.2 and M4.3); see ``docs/development/phase-04-specification.md``.
"""

from forgem.core.events.clocks import (
    AlignedTime, Anchor, Clock, ClockError, ClockMapping, ClockMismatch, Domain, Merged,
    OrderingRefused, OutsideValidity, Segment, Unwrapped, Unwrapper, check_timestamp, compare,
    comparable, merge, require_comparable)
from forgem.core.events.model import (
    EVT_SCHEMA, ArtifactRef, BulkBlock, Column, DescriptorRefused, Event, EventError, ItemInvalid,
    PayloadSchema, Producer, Provenance, ProvenanceClass, Quality, RejectReason, SampledSeries,
    Shape, Source, Span, StreamDescriptor, StreamLimits, TransitionSeries, UnsupportedSchema,
    freeze_payload, schema_status, semantic_violation)
from forgem.core.events.streams import (
    Budget, CancelToken, Cancelled, ConsumerPolicy, Delivery, EventSession, Outcome,
    ProducerPolicy, SessionClosed, SessionReport, StreamEnd, StreamStatus, StreamWriter,
    Subscription, SubscriptionClosed, SubscriptionRefused, SubscriptionStatus, WriteResult)

__all__ = [
    "AlignedTime", "Anchor", "ArtifactRef", "Budget", "BulkBlock", "CancelToken", "Cancelled",
    "Clock", "ClockError", "ClockMapping", "ClockMismatch", "Column", "ConsumerPolicy",
    "Delivery", "DescriptorRefused", "Domain", "EVT_SCHEMA", "Event", "EventError",
    "EventSession", "ItemInvalid", "Merged", "OrderingRefused", "Outcome", "OutsideValidity",
    "PayloadSchema", "Producer", "ProducerPolicy", "Provenance", "ProvenanceClass", "Quality",
    "RejectReason", "SampledSeries", "Segment", "SessionClosed", "SessionReport", "Shape",
    "Source", "Span", "StreamDescriptor", "StreamEnd", "StreamLimits", "StreamStatus",
    "StreamWriter", "Subscription", "SubscriptionClosed", "SubscriptionRefused",
    "SubscriptionStatus", "TransitionSeries", "Unwrapped", "Unwrapper", "UnsupportedSchema",
    "WriteResult", "check_timestamp", "comparable", "compare", "freeze_payload", "merge",
    "require_comparable", "schema_status", "semantic_violation",
]
