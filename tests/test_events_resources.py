"""EVT-01 M4.1 engineering acceptance: buffer ownership, memory accounting and shutdown
(EVT-AC3, AC9, AC11, AC12).  All data is test-authored and deterministic.

Memory is measured with ``tracemalloc`` (Python allocations only).  The claim under test is that
the accounted ``nbytes`` the queues charge is never less than what queued items actually retain,
and that the core retains nothing once items are taken, evicted, abandoned or the session closes.
"""

from __future__ import annotations

import dataclasses
import gc
import sys
import threading
import time
import tracemalloc

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from event_fixtures import SESSION, clock, descriptor, event  # noqa: E402

from forgem.core.events import (
    Budget, BulkBlock, CancelToken, Column, ConsumerPolicy, Event, EventSession, ItemInvalid,
    Outcome, ProducerPolicy, RejectReason, SampledSeries, Shape, Span, StreamEnd, StreamLimits,
    TransitionSeries, freeze_payload)
from forgem.core.events import model

LOSSLESS, LATEST = ConsumerPolicy.LOSSLESS, ConsumerPolicy.LATEST
PAUSABLE, LIVE = ProducerPolicy.PAUSABLE, ProducerPolicy.LIVE
CANCEL_BOUND_S = 0.5     # EVT-AC12 proposed bound (2 x tests/test_live_stop.py FAST_S)
MIB = 1024 * 1024


class _ShortBytes(bytearray):
    """A buffer whose ``len()`` misreports its size, as an untrusted producer could."""

    def __len__(self) -> int:
        return 1


def _reason(build):
    with pytest.raises(ItemInvalid) as caught:
        build()
    return caught.value.reason


@pytest.fixture
def traced():
    tracemalloc.start()
    try:
        yield
    finally:
        tracemalloc.stop()


def _current() -> int:
    gc.collect()
    return tracemalloc.get_traced_memory()[0]


# ---------------------------------------------------------------- buffer ownership


def test_buffer_size_comes_from_the_buffer_not_len():
    assert _reason(lambda: Column("H", _ShortBytes(b"\x01\x02\x03"))) is RejectReason.PAYLOAD
    assert _reason(lambda: freeze_payload(_ShortBytes(b"x" * 100), max_bytes=10)) is RejectReason.SIZE
    column = Column("H", _ShortBytes(b"\x01\x00\x02\x00"))
    assert type(column.data) is bytes and len(column) == 2 and list(column.view()) == [1, 2]
    frozen, _, _ = freeze_payload(memoryview(_ShortBytes(b"abc")))
    assert frozen == b"abc" and type(frozen) is bytes


def test_multidimensional_and_typed_views_are_copied_as_raw_bytes():
    source = bytearray(range(8))
    column = Column("H", memoryview(source).cast("B", (2, 4)))
    source[0] = 0xFF
    assert column.data == bytes(range(8)) and len(column) == 4


def test_oversized_buffers_are_refused_before_a_copy_is_allocated(traced):
    big = bytearray(model.HARD_MAX_BYTES + 8)
    payload = bytearray(4 * MIB)
    tracemalloc.reset_peak()
    base = tracemalloc.get_traced_memory()[0]
    assert _reason(lambda: Column("B", big)) is RejectReason.SIZE
    assert _reason(lambda: Column("B", memoryview(big))) is RejectReason.SIZE
    assert _reason(lambda: freeze_payload(payload, max_bytes=MIB)) is RejectReason.SIZE
    assert tracemalloc.get_traced_memory()[1] - base < 256 * 1024
    del big, payload


def test_items_are_independent_of_the_producer_and_shared_read_only_by_consumers():
    raw, items = bytearray(b"\x00\x01"), [1, 2]
    with EventSession(SESSION) as session:
        writer = session.open_stream(descriptor("x"))
        first = session.subscribe(["x"], LOSSLESS, Budget(10, MIB), name="first")
        second = session.subscribe(["x"], LOSSLESS, Budget(10, MIB), name="second")
        assert writer.write(event(0, 1, {"raw": raw, "items": items})).accepted
        raw[0], items[0] = 0xFF, 99
        items.append(3)
        one, two = first.get(timeout=1), second.get(timeout=1)
        assert one.item is two.item
        assert one.item.payload["raw"] == b"\x00\x01" and one.item.payload["items"] == (1, 2)
        with pytest.raises(dataclasses.FrozenInstanceError):
            one.item.payload = None
        with pytest.raises(TypeError):
            one.item.payload["raw"] = b""
        with pytest.raises(dataclasses.FrozenInstanceError):
            one.ingest_seq = 0
        column = Column.of("B", [1, 2, 3])
        with pytest.raises(TypeError):
            column.view()[0] = 9
        writer.close()


# ---------------------------------------------------------------- memory accounting


def _metadata_heavy(i: int) -> Event:
    return Event(i, "test." + "t" * 120 + str(i % 10), {"n": i, "text": f"value-{i:06d}"},
                 t=i, correlation=tuple(f"corr-{i}-{k}" for k in range(16)),
                 quality="estimated", quality_note="assumed " + "x" * 200 + str(i),
                 observed_times=((clock("host-wallclock", unit="ns"), i),), t_window=(i, i + 1))


def _nested(i: int) -> Event:
    return Event(i, "test.tick", {"list": [i, i + 1, {"k": bytes([i % 256]) * 64}],
                                  "f": i / 3, "s": "abc" * (i % 7)}, t=i)


def _span(i: int) -> Span:
    return Span(i, "test.isr", begin=i, end=i + 5, payload=("irq", i))


@pytest.mark.parametrize("build, count", [(_metadata_heavy, 2000), (_nested, 2000), (_span, 2000)])
def test_accounted_bytes_cover_what_queued_items_retain(traced, build, count):
    shape = Shape.SPAN if build is _span else Shape.EVENT
    session = EventSession(SESSION, budget=Budget(10_000, 256 * MIB))
    writer = session.open_stream(descriptor("x", shape=shape))
    sub = session.subscribe(["x"], LOSSLESS, Budget(10_000, 128 * MIB))
    base = _current()
    for i in range(count):
        assert writer.write(build(i)).accepted
    retained = _current() - base
    items, nbytes, _, _ = session.pending()
    assert items == count and nbytes >= retained, (nbytes, retained)
    assert sub.status().pending_bytes == nbytes
    session.close(drain_timeout=0)


def test_accounted_bytes_cover_columnar_items(traced):
    base = _current()
    kept = []
    for i in range(200):
        times = Column.of("Q", range(i, i + 1000))
        kept.append(SampledSeries(i * 1000, "signal.sample", tuple(f"ch{k}" for k in range(4)),
                                  tuple(Column.of("H", [(i + k) % 65536] * 1000) for k in range(4)),
                                  times=times))
        kept.append(TransitionSeries(i, "signal.edge", f"bus{i}", times, Column.of("Q", [i] * 2000, width=2),
                                     mask=Column.of("Q", [0] * 2000, width=2)))
        kept.append(BulkBlock(i, "trace.segment", "renode-trace.trace", offset=i * 64, length=64))
        del times
    retained = _current() - base
    accounted = sum(item.nbytes for item in kept)
    assert accounted >= retained, (accounted, retained)
    assert accounted <= 2 * retained, "the accounting should stay close to real usage for bulk data"


def test_memory_is_released_by_take_eviction_and_close(traced):
    payload_size, count = 50_000, 200
    session = EventSession(SESSION, budget=Budget(10_000, 64 * MIB))
    pausable = session.open_stream(descriptor("held", limits=StreamLimits(max_item_bytes=MIB)))
    live = session.open_stream(descriptor("live", limits=StreamLimits(max_item_bytes=MIB)), LIVE)
    held = session.subscribe(["held"], LOSSLESS, Budget(1000, 32 * MIB), name="held")
    latest = session.subscribe(["live"], LATEST, Budget(10, 4 * MIB), name="latest")
    base = _current()
    for i in range(count):
        assert pausable.write(event(i, i, bytes([i % 256]) * payload_size)).accepted
        assert live.write(event(i, i, bytes([i % 256]) * payload_size)).accepted
    grown = _current() - base
    assert count * payload_size <= grown < (count + 12) * payload_size + MIB, grown
    assert latest.status().dropped == count - 10
    for _ in range(count // 2):
        held.get(timeout=1)
    assert _current() - base < (count // 2 + 12) * payload_size + MIB
    report = session.close(drain_timeout=0)
    assert _current() - base < MIB, "queued payloads must be released at close"
    assert session.pending()[:2] == (0, 0)
    assert all(s.pending_bytes == 0 and s.balanced() for s in report.subscriptions)
    assert report.subscriptions[0].abandoned == count // 2


# ---------------------------------------------------------------- shutdown


def test_concurrent_close_returns_one_report_and_wakes_every_blocked_thread():
    session = EventSession(SESSION)
    writer = session.open_stream(descriptor("full"))
    full = session.subscribe(["full"], LOSSLESS, Budget(1, MIB), name="full")
    idle_stream = session.open_stream(descriptor("idle"))
    idle = session.subscribe(["idle"], LOSSLESS, name="idle")
    assert writer.write(event(0, 0)).accepted
    results, started = {}, threading.Event()

    def blocked_write():
        started.set()
        results["write"] = writer.write(event(1, 1))

    def blocked_get():
        results["get"] = idle.get()

    threads = [threading.Thread(target=blocked_write), threading.Thread(target=blocked_get)]
    for thread in threads:
        thread.start()
    started.wait(5)
    deadline = time.monotonic() + 5
    while not (session.stream("full").pending_items == 1 and threads[0].is_alive()):
        assert time.monotonic() < deadline
    reports, closers = [], []
    begin = time.monotonic()
    for _ in range(8):
        closers.append(threading.Thread(target=lambda: reports.append(session.close(drain_timeout=0.1))))
        closers[-1].start()
    for thread in threads + closers:
        thread.join(5)
        assert not thread.is_alive()
    assert time.monotonic() - begin < 0.1 + CANCEL_BOUND_S
    assert len(reports) == 8 and all(report is reports[0] for report in reports)
    assert results["write"].outcome is Outcome.ABORTED and results["write"].detail == "session-ended"
    assert isinstance(results["get"], StreamEnd) and results["get"].stream_id == "idle"
    status = session.stream("full")
    assert status.balanced() and status.aborted == 1 and status.pending_items == 0
    assert full.status().abandoned == 1
    del idle_stream


def test_cancel_callbacks_may_reenter_the_session_without_deadlock():
    token = CancelToken()
    session = EventSession(SESSION, cancel=token)
    writer = session.open_stream(descriptor("x"))
    seen = []
    token.add_callback(lambda: seen.append((len(session.streams()), writer.status().state)))
    token.add_callback(lambda: seen.append(session.close(drain_timeout=0).drained))
    worker = threading.Thread(target=token.cancel)
    begin = time.monotonic()
    worker.start()
    worker.join(5)
    assert not worker.is_alive() and time.monotonic() - begin < CANCEL_BOUND_S
    assert seen[0][0] == 1 and seen[1] is True and token.callback_errors == 0
    assert session.state == "closed" and writer.write(event(0, 0)).outcome is Outcome.LATE


def test_close_with_zero_drain_never_waits_for_an_idle_consumer():
    session = EventSession(SESSION)
    writer = session.open_stream(descriptor("x"))
    session.subscribe(["x"], LOSSLESS, Budget(100, MIB))
    for i in range(50):
        writer.write(event(i, i))
    begin = time.monotonic()
    report = session.close(drain_timeout=0)
    assert time.monotonic() - begin < 0.05
    assert not report.drained and report.subscriptions[0].abandoned == 50
