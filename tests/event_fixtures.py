"""Test-authored, deterministic builders for the event core (EVT-01 M4.1).

Kept under ``tests/`` on purpose: fixtures are never production data, and every stream they
build carries ``fixture`` provenance so it can never be mistaken for a real observation.
"""

from __future__ import annotations

from forgem.core.events import (
    Clock, Event, PayloadSchema, Producer, Provenance, Shape, Source, StreamDescriptor)

SESSION = "sess-test"
FIXTURE_METHOD = "test-authored, deterministic"


def clock(domain: str = "host-monotonic", scope: str = "test", unit: str = "ns", **extra) -> Clock:
    return Clock(domain, scope, unit, **extra)


def provenance(represents: str = "observed", **extra) -> Provenance:
    return Provenance("fixture", FIXTURE_METHOD, represents=represents, **extra)


def descriptor(stream_id: str = "s-0", *, session_id: str = SESSION, shape: Shape = Shape.EVENT,
               category: str = "test", clock_: Clock | None = None, prov: Provenance | None = None,
               **extra) -> StreamDescriptor:
    return StreamDescriptor(
        stream_id, session_id, Source("fixture", f"test/{stream_id}"), Producer("forgem.test", 1),
        shape, category, PayloadSchema(f"{category}.item", 1), clock_ or clock(),
        prov or provenance(), **extra)


def event(seq: int, t: int | None = None, payload=None, type_: str = "test.tick", **extra) -> Event:
    return Event(seq, type_, payload, t=t, **extra)
