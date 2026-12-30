"""EVT-01 M4.1: session-scoped streams, bounded queues, policies, loss accounting, cancellation
and lifecycle (EVT-AC3, AC7, AC9-AC13).  All data is test-authored and deterministic.

Threads are synchronized with events and observable counters, never with fixed sleeps.
"""

from __future__ import annotations

import contextlib
import gc
import os
import random
import sys
import threading
import time
import weakref

import pytest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from event_fixtures import SESSION, descriptor, event, provenance  # noqa: E402

from forgem.core.events import (
    ArtifactRef, Budget, BulkBlock, CancelToken, Cancelled, Clock, Column, ConsumerPolicy,
    Delivery, DescriptorRefused, Event, EventError, EventSession, Outcome, ProducerPolicy,
    Provenance, RejectReason, SampledSeries, SessionClosed, Shape, Span, StreamEnd, StreamLimits,
    SubscriptionClosed, SubscriptionRefused, TransitionSeries)

LOSSLESS, LATEST = ConsumerPolicy.LOSSLESS, ConsumerPolicy.LATEST
PAUSABLE, LIVE = ProducerPolicy.PAUSABLE, ProducerPolicy.LIVE
CANCEL_BOUND_S = 0.5     # EVT-AC12 proposed bound (2 x tests/test_live_stop.py FAST_S)
SMALL = Budget(4, 64 * 1024 * 1024)


@contextlib.contextmanager
def _session(**options):
    """A session closed without a drain wait: these tests leave items pending on purpose."""
    session = EventSession(SESSION, **options)
    try:
        yield session
    finally:
        session.close(drain_timeout=0)


def _until(predicate, timeout: float = 5.0) -> None:
    """Wait for an observable condition, yielding the CPU between checks."""
    deadline = time.monotonic() + timeout
    wake = threading.Event()
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        wake.wait(0.0005)


def _drain(sub, expect_ends: int):
    out, ends = [], 0
    while ends < expect_ends:
        got = sub.get(timeout=5)
        assert got is not None
        if isinstance(got, StreamEnd):
            ends += 1
        else:
            out.append(got)
    return out


# ---------------------------------------------------------------- registration


def test_open_stream_checks_identity_and_session():
    with _session() as session:
        session.open_stream(descriptor("a"))
        with pytest.raises(DescriptorRefused):
            session.open_stream(descriptor("a"))
        with pytest.raises(DescriptorRefused):
            session.open_stream(descriptor("b", session_id="other"))
        with pytest.raises(DescriptorRefused):
            session.open_stream("not a descriptor")
    with pytest.raises(SessionClosed):
        session.open_stream(descriptor("c"))
    with pytest.raises(SessionClosed):
        session.subscribe()
    with pytest.raises(EventError):
        EventSession("../bad")


def test_max_streams_bounds_the_session():
    with _session(max_streams=2) as session:
        session.open_stream(descriptor("a"))
        session.open_stream(descriptor("b"))
        with pytest.raises(DescriptorRefused):
            session.open_stream(descriptor("c"))


def test_derived_streams_need_existing_inputs_and_keep_semantics():
    derived = Provenance("derived", "change detection", inputs=("rtos-current",),
                         assumptions=("a change is reported only when consecutive samples differ",))
    with _session() as session:
        with pytest.raises(DescriptorRefused):
            session.open_stream(descriptor("changes", category="rtos", prov=derived))
        session.open_stream(descriptor("rtos-current", category="rtos",
                                       prov=Provenance("sampled", "pxCurrentTCB reads",
                                                       assumptions=("switches between samples are not observed",))))
        changes = session.open_stream(descriptor("changes", category="rtos", prov=derived))
        assert changes.write(event(0, 5, type_="rtos.current-task.change-observed")).accepted
        bad = changes.write(event(1, 6, type_="rtos.task-switch"))
        assert bad.reason is RejectReason.SEMANTICS
        assert changes.write(event(2, 7, type_="rtos.cpu-utilization")).reason is RejectReason.SEMANTICS
        with pytest.raises(DescriptorRefused):
            session.open_stream(descriptor("switches", category="rtos.task-switch", prov=derived))
        unknown = Provenance("derived", "from a raw file", inputs=("raw.bin",), assumptions=("x",))
        raw = session.open_stream(descriptor("raw", category="rtos", prov=unknown,
                                             artifact_refs=(ArtifactRef("raw", "raw.bin"),)))
        assert raw.write(event(0, 1, type_="rtos.scheduler.ready")).reason is RejectReason.SEMANTICS


def test_executed_trace_may_carry_scheduler_events():
    with _session() as session:
        writer = session.open_stream(descriptor("sched", category="rtos", prov=provenance("executed")))
        assert writer.write(event(0, 1, type_="rtos.task-switch")).accepted


# ---------------------------------------------------------------- validation on write


def test_invalid_items_are_rejected_counted_and_never_forwarded():
    d = descriptor("a", time_ordered=True,
                   limits=StreamLimits(max_item_bytes=4096, max_payload_elements=10))
    with _session() as session:
        writer = session.open_stream(d)
        sub = session.subscribe(["a"], LOSSLESS, Budget(100, 1 << 20))
        assert writer.write(event(0, 10)).accepted
        results = [
            writer.write(event(0, 11)),                                    # seq-order
            writer.write(event(1, 9)),                                     # time-order
            writer.write(event(1, None)),                                  # time-order: no time
            writer.write(event(1, 12, type_="other.tick")),                # schema: wrong category
            writer.write(event(1, 12, payload=list(range(20)))),           # size: elements
            writer.write(event(1, 12, payload=b"x" * 5000)),               # size: bytes
            writer.write(Event(1, "test.tick", t=12, epoch=3)),            # clock: future epoch
            writer.write(Span(1, "test.isr", begin=1)),                    # shape
            writer.write_fields(seq=1, type="test.tick", t=-5),            # clock
            writer.write_fields(seq=1, type="test.tick", bogus=1),         # schema
            writer.write_fields(seq=1, type="test.tick", payload=object()),  # payload
        ]
        reasons = [r.reason.value for r in results]
        assert reasons == ["seq-order", "time-order", "time-order", "schema", "size", "size",
                           "clock", "shape", "clock", "schema", "payload"]
        assert all(r.outcome is Outcome.REJECTED and len(r.detail) <= 200 for r in results)
        status = writer.status()
        assert status.captured == 12 and status.accepted == 1 and status.rejected_total == 11
        assert status.balanced()
        writer.close()
        assert len(_drain(sub, 1)) == 1


def test_clock_constraints_per_shape():
    with _session() as session:
        untimed = session.open_stream(descriptor("u", clock_=Clock.unknown()))
        assert untimed.write(event(0, None)).accepted
        assert untimed.write(event(1, 5)).reason is RejectReason.CLOCK
        index = session.open_stream(descriptor("idx", shape=Shape.SAMPLED_SERIES,
                                               clock_=Clock("sample-index", "capture", "samples"),
                                               time_ordered=True))
        assert index.write(SampledSeries(0, "test.s", ("a",), (Column.of("B", [1, 0, 1]),))).accepted
        assert index.write(SampledSeries(3, "test.s", ("a",), (Column.of("B", [1]),))).accepted
        host = session.open_stream(descriptor("host", shape=Shape.SAMPLED_SERIES))
        assert host.write(SampledSeries(0, "test.s", ("a",), (Column.of("B", [1]),))).reason \
            is RejectReason.CLOCK
        cyc = session.open_stream(descriptor("cyc", clock_=Clock("target-cycle", "dwt", "cycles",
                                                                 wraps_at=256)))
        assert cyc.write(event(0, 255)).accepted
        assert cyc.write(event(1, 256)).reason is RejectReason.CLOCK
        blocks = session.open_stream(descriptor("blk", shape=Shape.BULK_BLOCK,
                                                artifact_refs=(ArtifactRef("trace", "t.trace"),)))
        assert blocks.write(BulkBlock(0, "test.seg", "t.trace", 0, 128)).accepted
        assert blocks.write(BulkBlock(1, "test.seg", "other.trace", 0, 1)).reason is RejectReason.PAYLOAD
        assert blocks.status().artifact_bytes == 128 and blocks.status().unit_name == "blocks"


def test_seq_gaps_are_counted_in_seq_units():
    with _session() as session:
        writer = session.open_stream(descriptor("s", shape=Shape.SAMPLED_SERIES,
                                                clock_=Clock("sample-index", "c", "samples")))
        col = Column.of("B", [1, 2, 3, 4])
        for seq in (100, 104, 110, 114):
            assert writer.write(SampledSeries(seq, "test.s", ("a",), (col,))).accepted
        status = writer.status()
        assert (status.seq_gaps, status.seq_missing, status.accepted_units) == (1, 2, 16)
        assert writer.write(SampledSeries(117, "test.s", ("a",), (col,))).reason is RejectReason.SEQ_ORDER


def test_discontinuity_starts_a_new_epoch_and_rejects_stale_items():
    with _session() as session:
        writer = session.open_stream(descriptor("e", time_ordered=True))
        assert writer.write(event(0, 1000)).accepted
        epoch = writer.discontinuity("target reset")
        assert epoch == 1 == writer.epoch
        assert writer.write(event(1, 2000)).reason is RejectReason.CLOCK
        assert writer.write(Event(1, "test.tick", t=5, epoch=1)).accepted
        assert writer.status().discontinuities == 1
        with pytest.raises(EventError):
            writer.discontinuity("")


# ---------------------------------------------------------------- policies and budgets


def test_admission_control_keeps_every_bound():
    with _session(budget=Budget(100, 4 << 20)) as session:
        session.open_stream(descriptor("a"), queue=Budget(10, 2 << 20))
        session.open_stream(descriptor("live"), LIVE)
        with pytest.raises(SubscriptionRefused):
            session.subscribe(["a"], LOSSLESS, Budget(11, 1 << 20))
        with pytest.raises(SubscriptionRefused):
            session.subscribe(["a"], LOSSLESS, Budget(5, 1 << 10))
        first = session.subscribe(["a"], LOSSLESS, Budget(6, 1 << 20))
        with pytest.raises(SubscriptionRefused):
            session.subscribe(["a"], LATEST, Budget(5, 1 << 20))
        first.close()
        full = session.subscribe(["a"], LATEST, Budget(10, 2 << 20))
        with pytest.raises(SubscriptionRefused):
            session.subscribe(["live"], LOSSLESS, Budget(5, 1 << 20))
        with pytest.raises(SubscriptionRefused):
            session.subscribe(None, LOSSLESS, Budget(5, 1 << 20))
        with pytest.raises(SubscriptionRefused):
            session.subscribe(["missing"])
        with pytest.raises(SubscriptionRefused):
            session.subscribe(["live"], LATEST, Budget(95, 1 << 20))
        with pytest.raises(SubscriptionRefused):
            session.subscribe(None, LATEST, Budget(2, 1 << 20))
        full.close()
        session.subscribe(None, LATEST, Budget(2, 1 << 20))
        with pytest.raises(DescriptorRefused):
            session.open_stream(descriptor("tiny"), queue=Budget(1, 1 << 20))


def test_live_producers_never_block_and_latest_consumers_count_drops():
    with _session() as session:
        writer = session.open_stream(descriptor("live"), LIVE)
        sub = session.subscribe(["live"], LATEST, Budget(10, 1 << 20), name="gui")
        started = time.monotonic()
        results = [writer.write(event(i, i)) for i in range(1000)]
        assert time.monotonic() - started < 2.0
        assert all(r.accepted for r in results)
        status, sub_status = writer.status(), sub.status()
        assert status.dropped == {"gui": 990} and sub_status.pending_items == 10
        assert sub_status.balanced() and status.peak_pending_items == 10
        got = [sub.get(timeout=1).item.seq for _ in range(10)]
        assert got == list(range(990, 1000))


def test_pausable_producer_blocks_for_a_full_lossless_consumer():
    with _session() as session:
        writer = session.open_stream(descriptor("p"))
        sub = session.subscribe(["p"], LOSSLESS, SMALL)
        for i in range(4):
            assert writer.write(event(i, i)).accepted
        timed_out = writer.write(event(4, 4), timeout=0.02)
        assert timed_out.outcome is Outcome.ABORTED and timed_out.detail == "timeout"
        done = {}
        thread = threading.Thread(target=lambda: done.setdefault("r", writer.write(event(5, 5))))
        thread.start()
        _until(lambda: writer.status().captured == 6)
        assert thread.is_alive()
        assert sub.get(timeout=1).item.seq == 0
        thread.join(5)
        assert done["r"].accepted and writer.status().seq_gaps == 1
        status = writer.status()
        assert status.balanced() and status.aborted == 1


def test_slow_consumer_never_causes_loss_in_another_consumer():
    with _session() as session:
        writer = session.open_stream(descriptor("p"))
        lossless = session.subscribe(["p"], LOSSLESS, Budget(1000, 1 << 20), name="indexer")
        gui = session.subscribe(["p"], LATEST, Budget(3, 1 << 20), name="gui")
        for i in range(200):
            assert writer.write(event(i, i)).accepted
        writer.close()
        assert [d.item.seq for d in _drain(lossless, 1)] == list(range(200))
        assert lossless.status().dropped == 0 and gui.status().dropped == 197
        assert writer.status().dropped == {"gui": 197}


def test_byte_budget_is_enforced_for_large_payloads():
    with _session(budget=Budget(10_000, 8 << 20)) as session:
        writer = session.open_stream(descriptor("big"), LIVE)
        cap = Budget(10_000, 2 << 20)
        sub = session.subscribe(["big"], LATEST, cap)
        payload = b"\xa5" * 200_000
        for i in range(100):
            assert writer.write(event(i, i, payload)).accepted
        status = sub.status()
        assert status.peak_bytes <= cap.max_bytes and status.pending_bytes <= cap.max_bytes
        assert status.pending_items < 11 and status.dropped == 100 - status.pending_items
        _, _, peak_items, peak_bytes = session.pending()
        assert peak_bytes <= cap.max_bytes and peak_items <= 11


def test_unrouted_items_are_counted():
    with _session() as session:
        writer = session.open_stream(descriptor("x"))
        assert writer.write(event(0, 1)).accepted
        assert writer.status().unrouted == 1 and writer.status().accepted == 1


def test_ingest_seq_is_session_wide_arrival_order():
    with _session() as session:
        a, b = session.open_stream(descriptor("a")), session.open_stream(descriptor("b"))
        sub = session.subscribe(None, LATEST)
        order = [a.write(event(0, 9)), b.write(event(0, 1)), a.write(event(1, 10))]
        assert [r.ingest_seq for r in order] == [1, 2, 3]
        got = [sub.get(timeout=1) for _ in range(3)]
        assert [(d.stream_id, d.ingest_seq) for d in got] == [("a", 1), ("b", 2), ("a", 3)]


# ---------------------------------------------------------------- loss reporting


def test_source_loss_unknown_is_never_zero():
    with _session() as session:
        sampler = session.open_stream(descriptor("rtos", loss_measurable=False,
                                                 loss_reason="task switches between samples are not observable"))
        status = sampler.status()
        assert status.source_loss is None and status.source_loss_state == "unknown"
        assert status.loss_reason.startswith("task switches")
        with pytest.raises(EventError):
            sampler.report_source_loss(0)
        engine = session.open_stream(descriptor("engine", loss_measurable=True))
        assert engine.status().source_loss_state == "not-reported"
        engine.report_source_loss(3)
        engine.report_evicted(5)
        engine.report_truncated(2, 4096)
        status = engine.status()
        assert (status.source_loss, status.source_loss_state, status.evicted,
                status.truncated_items, status.truncated_bytes) == (3, "reported", 5, 2, 4096)
        with pytest.raises(EventError):
            engine.report_evicted(-1)
        assert status.persisted is None


# ---------------------------------------------------------------- lifecycle


def test_close_is_idempotent_and_late_items_are_counted():
    with _session() as session:
        writer = session.open_stream(descriptor("x"))
        sub = session.subscribe(["x"], LOSSLESS, Budget(10, 1 << 20))
        writer.write(event(0, 1))
        first = writer.close()
        assert first.state == "closing" and first.reason == "completed"
        assert writer.close().reason == "completed"
        late = writer.write(event(1, 2))
        assert late.outcome is Outcome.LATE and writer.status().late == 1
        assert writer.write_fields(seq=1, type="bad type").outcome is Outcome.LATE
        assert writer.status().captured == 1
        with pytest.raises(EventError):
            writer.discontinuity("after close")
        delivery = sub.get(timeout=1)
        assert isinstance(delivery, Delivery) and writer.status().state == "closed"
        end = sub.get(timeout=1)
        assert isinstance(end, StreamEnd) and end.reason == "completed"
        with pytest.raises(SubscriptionClosed):
            sub.get(timeout=1)
        with pytest.raises(EventError):
            writer.close("session-ended")


def test_failed_producer_closes_only_its_own_stream():
    with _session() as session:
        good, bad = session.open_stream(descriptor("good")), session.open_stream(descriptor("bad"))
        with pytest.raises(RuntimeError):
            with bad:
                bad.write(event(0, 1))
                raise RuntimeError("adapter crashed")
        assert bad.status().state == "closed" and bad.status().reason == "failed"
        assert bad.status().error == "RuntimeError: adapter crashed"
        assert good.write(event(0, 1)).accepted and good.status().state == "open"
        with good:
            pass
        assert good.status().reason == "completed"


def test_session_close_drains_then_abandons_within_bounds():
    session = EventSession(SESSION)
    writer = session.open_stream(descriptor("x"))
    idle = session.subscribe(["x"], LOSSLESS, Budget(100, 1 << 20), name="idle")
    for i in range(5):
        writer.write(event(i, i))
    started = time.monotonic()
    report = session.close(drain_timeout=0.05)
    assert time.monotonic() - started < 0.05 + CANCEL_BOUND_S
    assert not report.drained and report.subscriptions[0].abandoned == 5
    assert report.subscriptions[0].balanced()
    assert report.streams[0].reason == "session-ended" and report.streams[0].state == "closed"
    assert session.close() is report
    assert isinstance(idle.get(timeout=1), StreamEnd)
    with pytest.raises(SubscriptionClosed):
        idle.get(timeout=1)
    assert writer.write(event(9, 9)).outcome is Outcome.LATE


def test_session_close_waits_for_an_active_consumer():
    session = EventSession(SESSION)
    writer = session.open_stream(descriptor("x"))
    sub = session.subscribe(["x"], LOSSLESS, Budget(1000, 1 << 20))
    for i in range(500):
        writer.write(event(i, i))
    seen = []
    consumer = threading.Thread(target=lambda: seen.extend(sub))
    consumer.start()
    report = session.close(drain_timeout=2.0)
    consumer.join(5)
    assert report.drained and report.drain_seconds < 2.0
    assert len([d for d in seen if isinstance(d, Delivery)]) == 500
    assert isinstance(seen[-1], StreamEnd) and seen[-1].reason == "session-ended"


def test_wildcard_subscriptions_see_every_stream_end():
    session = EventSession(SESSION)
    sub = session.subscribe(None, LATEST)
    session.open_stream(descriptor("a")).write(event(0, 1))
    session.open_stream(descriptor("b"))
    session.close(drain_timeout=0)
    got = []
    with pytest.raises(SubscriptionClosed):
        while True:
            got.append(sub.get(timeout=1))
    assert sorted(g.stream_id for g in got if isinstance(g, StreamEnd)) == ["a", "b"]


def test_get_batch_and_iteration():
    with _session() as session:
        writer = session.open_stream(descriptor("x"))
        sub = session.subscribe(["x"], LOSSLESS, Budget(100, 1 << 20))
        assert sub.get_batch(5, timeout=0) == []
        for i in range(7):
            writer.write(event(i, i))
        assert [d.item.seq for d in sub.get_batch(5, timeout=1)] == [0, 1, 2, 3, 4]
        writer.close()
        rest = list(sub)
        assert [d.item.seq for d in rest[:2]] == [5, 6] and isinstance(rest[-1], StreamEnd)
        with pytest.raises(EventError):
            sub.get_batch(0)


# ---------------------------------------------------------------- cancellation


def test_cancelling_a_blocked_producer_returns_within_the_bound():
    with _session() as session:
        token = CancelToken()
        writer = session.open_stream(descriptor("p"), cancel=token)
        session.subscribe(["p"], LOSSLESS, SMALL)
        for i in range(4):
            writer.write(event(i, i))
        result = {}
        thread = threading.Thread(target=lambda: result.setdefault("r", writer.write(event(4, 4))))
        thread.start()
        _until(lambda: writer.status().captured == 5)
        started = time.monotonic()
        token.cancel("user stop")
        thread.join(5)
        assert time.monotonic() - started < CANCEL_BOUND_S
        assert result["r"].outcome is Outcome.ABORTED and result["r"].detail == "cancelled"
        status = writer.status()
        assert status.reason == "cancelled" and status.balanced()
        assert writer.write(event(5, 5)).outcome is Outcome.LATE


def test_cancelling_a_blocked_consumer_returns_within_the_bound():
    with _session() as session:
        session.open_stream(descriptor("x"))
        token = CancelToken()
        sub = session.subscribe(["x"], LOSSLESS, Budget(10, 1 << 20), cancel=token)
        caught = {}

        def consume():
            try:
                sub.get()
            except Cancelled as error:
                caught["e"] = error

        thread = threading.Thread(target=consume)
        thread.start()
        _until(lambda: thread.is_alive())
        started = time.monotonic()
        token.cancel()
        thread.join(5)
        assert time.monotonic() - started < CANCEL_BOUND_S and "e" in caught
        assert sub.status().closed
        session.subscribe(["x"], LOSSLESS, Budget(10, 1 << 20))


def test_cancelled_consumer_releases_a_blocked_producer():
    with _session() as session:
        writer = session.open_stream(descriptor("p"))
        token = CancelToken()
        sub = session.subscribe(["p"], LOSSLESS, SMALL, cancel=token)
        for i in range(4):
            writer.write(event(i, i))
        result = {}
        thread = threading.Thread(target=lambda: result.setdefault("r", writer.write(event(4, 4))))
        thread.start()
        _until(lambda: writer.status().captured == 5)
        token.cancel()
        thread.join(5)
        assert result["r"].accepted and writer.status().unrouted == 1
        assert sub.status().abandoned == 4 and sub.status().balanced()


def test_session_cancel_ends_every_stream_under_load():
    token = CancelToken()
    session = EventSession(SESSION, cancel=token)
    writers = [session.open_stream(descriptor(f"s{i}")) for i in range(4)]
    sub = session.subscribe([w.stream_id for w in writers], LOSSLESS, Budget(8, 1 << 20))
    ready = threading.Barrier(5)
    results: dict[int, list] = {i: [] for i in range(4)}

    def produce(index):
        ready.wait()
        seq = 0
        while True:
            r = writers[index].write(event(seq, seq))
            results[index].append(r)
            if r.outcome in (Outcome.LATE, Outcome.ABORTED):
                return
            seq += 1

    threads = [threading.Thread(target=produce, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    ready.wait()
    _until(lambda: sum(len(v) for v in results.values()) >= 8)
    started = time.monotonic()
    token.cancel()
    for thread in threads:
        thread.join(5)
    assert time.monotonic() - started < CANCEL_BOUND_S
    assert all(w.status().reason == "cancelled" and w.status().balanced() for w in writers)
    with pytest.raises(SessionClosed):
        session.open_stream(descriptor("after"))
    report = session.close(drain_timeout=0)
    assert report.subscriptions[0].balanced()
    del sub


# ---------------------------------------------------------------- concurrency and flood


def test_concurrent_producers_deliver_every_item_in_seq_order():
    per_stream, streams = 3000, 4
    with _session(budget=Budget(20_000, 32 << 20)) as session:
        writers = [session.open_stream(descriptor(f"s{i}", time_ordered=True)) for i in range(streams)]
        ids = [w.stream_id for w in writers]
        lossless = session.subscribe(ids, LOSSLESS, Budget(64, 1 << 20), name="indexer")
        gui = session.subscribe(None, LATEST, Budget(16, 1 << 20), name="gui")
        start = threading.Barrier(streams + 2)
        received: list = []
        gui_seen: list = []

        def produce(writer):
            start.wait()
            for seq in range(per_stream):
                assert writer.write(event(seq, seq * 10)).accepted
            writer.close()

        def consume(sub, sink, ends):
            start.wait()
            sink.extend(_drain(sub, ends))

        threads = [threading.Thread(target=produce, args=(w,)) for w in writers]
        threads.append(threading.Thread(target=consume, args=(lossless, received, streams)))
        threads.append(threading.Thread(target=consume, args=(gui, gui_seen, streams)))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        assert not any(t.is_alive() for t in threads)
        by_stream: dict[str, list] = {}
        for delivery in received:
            by_stream.setdefault(delivery.stream_id, []).append(delivery.item.seq)
        assert all(seqs == list(range(per_stream)) for seqs in by_stream.values())
        assert len(by_stream) == streams
        ingest = [d.ingest_seq for d in received]
        assert ingest == sorted(ingest) and len(set(ingest)) == len(ingest)
        assert lossless.status().peak_items <= 64 and lossless.status().balanced()
        assert gui.status().peak_items <= 16 and gui.status().balanced()
        for writer in writers:
            status = writer.status()
            assert status.accepted == per_stream and status.balanced() and status.seq_gaps == 0
            assert status.peak_pending_items <= 64 + 16
        _, _, peak_items, peak_bytes = session.pending()
        assert peak_items <= 64 + 16 and peak_bytes <= (1 << 20) * 2


def test_seeded_flood_never_exceeds_any_bound():
    rng = random.Random(1230)
    session_budget = Budget(500, 6 << 20)
    with _session(budget=session_budget) as session:
        writers = [session.open_stream(descriptor(f"f{i}"), LIVE, queue=Budget(300, 4 << 20))
                   for i in range(3)]
        subs = [session.subscribe(None, LATEST, Budget(100, 1 << 20), name=f"c{i}") for i in range(2)]
        subs.append(session.subscribe(["f0"], LATEST, Budget(50, 1 << 20), name="f0only"))
        seqs = [0, 0, 0]
        for _ in range(20_000):
            index = rng.randrange(3)
            size = rng.choice((0, 16, 1024, 60_000))
            result = writers[index].write(event(seqs[index], None, b"\x5a" * size))
            assert result.accepted
            seqs[index] += rng.choice((1, 1, 1, 2))
            if rng.random() < 0.05:
                for sub in subs:
                    sub.get_batch(rng.randrange(1, 40), timeout=0)
        for writer in writers:
            status = writer.status()
            assert status.peak_pending_items <= 300 and status.peak_pending_bytes <= 4 << 20
            assert status.balanced() and status.seq_gaps > 0
        for sub in subs:
            status = sub.status()
            assert status.peak_items <= status.capacity.max_items
            assert status.peak_bytes <= status.capacity.max_bytes and status.balanced()
        _, _, peak_items, peak_bytes = session.pending()
        assert peak_items <= session_budget.max_items and peak_bytes <= session_budget.max_bytes


def test_series_and_transitions_route_as_single_items():
    with _session() as session:
        sampled = session.open_stream(descriptor("la", shape=Shape.SAMPLED_SERIES, category="signal"))
        edges = session.open_stream(descriptor("gpio", shape=Shape.TRANSITION_SERIES, category="signal"))
        sub = session.subscribe(None, LATEST)
        times = Column.of("Q", range(0, 10_000, 10))
        values = Column.of("B", [i % 2 for i in range(1000)])
        assert sampled.write(SampledSeries(0, "signal.sample", ("pa5",), (values,), times=times)).accepted
        assert edges.write(TransitionSeries(0, "signal.edge", "pa5", times, values)).accepted
        assert sampled.status().accepted_units == 1000 and edges.status().unit_name == "transitions"
        assert len(sub.get_batch(10, timeout=1)) == 2


# ---------------------------------------------------------------- cleanup


def _fds() -> int | None:
    path = "/proc/self/fd"
    return len(os.listdir(path)) if os.path.isdir(path) else None


def test_repeated_sessions_leak_no_threads_descriptors_or_references():
    gc.collect()
    threads_before, fds_before = threading.active_count(), _fds()
    token = CancelToken()
    refs = []
    for round_ in range(200):
        session = EventSession(f"leak-{round_}", cancel=token)
        writer = session.open_stream(descriptor("x", session_id=f"leak-{round_}"), cancel=token)
        sub = session.subscribe(["x"], LOSSLESS, Budget(4, 1 << 20), cancel=token)
        writer.write(event(0, 1))
        session.close(drain_timeout=0)
        refs.append(weakref.ref(session))
        del session, writer, sub
    gc.collect()
    assert threading.active_count() == threads_before
    if fds_before is not None:
        assert _fds() == fds_before
    assert all(ref() is None for ref in refs)
    assert not token._callbacks


def test_cancel_token_callbacks():
    token = CancelToken()
    calls = []
    handle = token.add_callback(lambda: calls.append("a"))
    token.add_callback(lambda: 1 / 0)
    token.remove_callback(token.add_callback(lambda: calls.append("removed")))
    token.cancel("stop")
    token.cancel("again")
    assert calls == ["a"] and token.reason == "stop" and token.callback_errors == 1
    assert token.add_callback(lambda: calls.append("late")) is None and calls[-1] == "late"
    with pytest.raises(Cancelled):
        token.raise_if_cancelled()
    assert token.wait(0) and handle == 1
