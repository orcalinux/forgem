"""Preliminary in-memory measurements of the EVT-01 event core (M4.1).

These are *not* the M4.3 storage benchmark: nothing is persisted, indexed or queried, and the
workloads are test-authored, deterministic data rather than real captures.  They measure the
in-process ingestion path only (validation, routing, bounded queues, accounting, cancellation
and shutdown) so later milestones have a baseline.  Results depend on the machine; the
environment is recorded beside them.

    python scripts/bench_event_core.py --out results.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import threading
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from forgem.core.events import (  # noqa: E402
    Budget, CancelToken, Clock, Column, ConsumerPolicy, Event, EventSession, Outcome,
    PayloadSchema, Producer, ProducerPolicy, Provenance, SampledSeries, Shape, Source,
    StreamDescriptor, StreamEnd, SubscriptionClosed)

SESSION = "bench"
PAYLOAD = bytes(range(16))


def _descriptor(stream_id: str, shape: Shape = Shape.EVENT) -> StreamDescriptor:
    return StreamDescriptor(
        stream_id, SESSION, Source("fixture", f"bench/{stream_id}"), Producer("forgem.bench", 1),
        shape, "bench", PayloadSchema("bench.item", 1), Clock("host-monotonic", "bench", "ns"),
        Provenance("fixture", "test-authored, deterministic", represents="observed"),
        time_ordered=True)


def _consume(sub, sink: dict) -> None:
    taken = 0
    try:
        while True:
            batch = sub.get_batch(1024, timeout=10)
            if not batch:
                break
            taken += sum(1 for got in batch if not isinstance(got, StreamEnd))
    except SubscriptionClosed:
        pass
    sink["taken"] = taken


def discrete(count: int) -> dict:
    events = [Event(i, "bench.tick", PAYLOAD, t=i) for i in range(count)]
    session = EventSession(SESSION, budget=Budget(1_000_000, 64 << 20))
    writer = session.open_stream(_descriptor("d"))
    sub = session.subscribe(["d"], ConsumerPolicy.LOSSLESS, Budget(4096, 8 << 20))
    sink: dict = {}
    consumer = threading.Thread(target=_consume, args=(sub, sink))
    consumer.start()
    started = time.perf_counter()
    for item in events:
        writer.write(item)
    writer.close()
    consumer.join()
    elapsed = time.perf_counter() - started
    report = session.close()
    status = report.streams[0]
    return {"items": count, "seconds": round(elapsed, 4), "items_per_s": round(count / elapsed),
            "delivered": sink["taken"], "peak_pending_items": status.peak_pending_items,
            "peak_pending_bytes": status.peak_pending_bytes, "balanced": status.balanced()}


def bulk(blocks: int, samples: int, channels: int) -> dict:
    times = Column.of("Q", range(samples))
    columns = tuple(Column.of("B", (j % 2 for j in range(samples))) for _ in range(channels))
    names = tuple(f"ch{c}" for c in range(channels))
    built = time.perf_counter()
    items = [SampledSeries(b * samples, "bench.sample", names, columns,
                           times=Column.of("Q", range(b * samples, (b + 1) * samples)))
             for b in range(blocks)]
    construct = time.perf_counter() - built
    session = EventSession(SESSION, budget=Budget(1_000_000, 64 << 20))
    writer = session.open_stream(_descriptor("b", Shape.SAMPLED_SERIES))
    sub = session.subscribe(["b"], ConsumerPolicy.LOSSLESS, Budget(64, 16 << 20))
    sink: dict = {}
    consumer = threading.Thread(target=_consume, args=(sub, sink))
    consumer.start()
    started = time.perf_counter()
    for item in items:
        writer.write(item)
    writer.close()
    consumer.join()
    elapsed = time.perf_counter() - started
    status = session.close().streams[0]
    del times
    total = blocks * samples
    return {"blocks": blocks, "samples_per_block": samples, "channels": channels,
            "construct_seconds": round(construct, 4), "route_seconds": round(elapsed, 4),
            "samples_per_s": round(total / elapsed), "blocks_per_s": round(blocks / elapsed),
            "item_accounted_bytes": items[0].nbytes, "accepted_units": status.accepted_units,
            "peak_pending_bytes": status.peak_pending_bytes, "balanced": status.balanced()}


def concurrent(producers: int, per_producer: int) -> dict:
    session = EventSession(SESSION, budget=Budget(1_000_000, 64 << 20))
    writers = [session.open_stream(_descriptor(f"p{i}")) for i in range(producers)]
    lossless = session.subscribe([w.stream_id for w in writers], ConsumerPolicy.LOSSLESS,
                                 Budget(4096, 8 << 20), name="indexer")
    gui = session.subscribe(None, ConsumerPolicy.LATEST, Budget(256, 1 << 20), name="gui")
    sink: dict = {}
    consumer = threading.Thread(target=_consume, args=(lossless, sink))
    gate = threading.Barrier(producers + 1)

    def produce(writer):
        batch = [Event(i, "bench.tick", PAYLOAD, t=i) for i in range(per_producer)]
        gate.wait()
        for item in batch:
            writer.write(item)
        writer.close()

    threads = [threading.Thread(target=produce, args=(w,)) for w in writers]
    consumer.start()
    for thread in threads:
        thread.start()
    gate.wait()
    started = time.perf_counter()
    for thread in threads:
        thread.join()
    consumer.join()
    elapsed = time.perf_counter() - started
    report = session.close(drain_timeout=0)
    total = producers * per_producer
    return {"producers": producers, "items": total, "seconds": round(elapsed, 4),
            "items_per_s": round(total / elapsed), "delivered_lossless": sink["taken"],
            "gui_dropped": report.subscriptions[1].dropped,
            "session_peak_pending_items": report.peak_pending_items,
            "session_peak_pending_bytes": report.peak_pending_bytes,
            "balanced": all(s.balanced() for s in report.streams)}


def overflow(count: int, capacity: int) -> dict:
    session = EventSession(SESSION)
    writer = session.open_stream(_descriptor("live"), ProducerPolicy.LIVE)
    sub = session.subscribe(["live"], ConsumerPolicy.LATEST, Budget(capacity, 8 << 20), name="gui")
    events = [Event(i, "bench.tick", PAYLOAD, t=i) for i in range(count)]
    tracemalloc.start()
    baseline = tracemalloc.get_traced_memory()[0]
    started = time.perf_counter()
    worst = 0.0
    for item in events:
        begin = time.perf_counter()
        writer.write(item)
        worst = max(worst, time.perf_counter() - begin)
    elapsed = time.perf_counter() - started
    peak = tracemalloc.get_traced_memory()[1] - baseline
    tracemalloc.stop()
    status, sub_status = writer.status(), sub.status()
    session.close(drain_timeout=0)
    return {"items": count, "capacity_items": capacity, "seconds_traced": round(elapsed, 4),
            "worst_single_write_ms": round(worst * 1000, 3), "dropped": sub_status.dropped,
            "peak_pending_items": status.peak_pending_items,
            "peak_pending_accounted_bytes": status.peak_pending_bytes,
            "tracemalloc_peak_bytes_during_writes": peak, "balanced": status.balanced()}


def cancel_under_load(rounds: int, producers: int) -> dict:
    latencies = []
    for _ in range(rounds):
        token = CancelToken()
        session = EventSession(SESSION, cancel=token)
        writers = [session.open_stream(_descriptor(f"c{i}")) for i in range(producers)]
        sub = session.subscribe([w.stream_id for w in writers], ConsumerPolicy.LOSSLESS,
                                Budget(64, 1 << 20))
        running = threading.Barrier(producers + 1)

        def produce(writer):
            running.wait()
            seq = 0
            while writer.write(Event(seq, "bench.tick", PAYLOAD, t=seq)).outcome is Outcome.ACCEPTED:
                seq += 1

        threads = [threading.Thread(target=produce, args=(w,)) for w in writers]
        for thread in threads:
            thread.start()
        running.wait()
        while sub.status().enqueued < 64:
            sub.get(timeout=1)
        started = time.perf_counter()
        token.cancel("bench")
        for thread in threads:
            thread.join()
        latencies.append(time.perf_counter() - started)
        session.close(drain_timeout=0)
    return {"rounds": rounds, "producers": producers,
            "median_ms": round(statistics.median(latencies) * 1000, 3),
            "max_ms": round(max(latencies) * 1000, 3), "proposed_bound_ms": 500}


def shutdown(pending: int) -> dict:
    session = EventSession(SESSION)
    writer = session.open_stream(_descriptor("s"))
    sub = session.subscribe(["s"], ConsumerPolicy.LOSSLESS, Budget(pending, 8 << 20))
    for i in range(pending):
        writer.write(Event(i, "bench.tick", PAYLOAD, t=i))
    sink: dict = {}
    consumer = threading.Thread(target=_consume, args=(sub, sink))
    consumer.start()
    started = time.perf_counter()
    report = session.close(drain_timeout=2.0)
    drained = time.perf_counter() - started
    consumer.join()
    idle = EventSession(SESSION)
    idle_writer = idle.open_stream(_descriptor("i"))
    idle.subscribe(["i"], ConsumerPolicy.LOSSLESS, Budget(100, 1 << 20))
    idle_writer.write(Event(0, "bench.tick", t=0))
    started = time.perf_counter()
    idle_report = idle.close(drain_timeout=2.0)
    bounded = time.perf_counter() - started
    return {"pending_items": pending, "active_consumer_close_ms": round(drained * 1000, 3),
            "drained": report.drained, "idle_consumer_close_ms": round(bounded * 1000, 3),
            "idle_abandoned": idle_report.subscriptions[0].abandoned,
            "proposed_drain_bound_ms": 2000, "threads_after": threading.active_count()}


def environment() -> dict:
    cpu = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "os": f"{platform.system()} {platform.release()}", "machine": platform.machine(),
            "cpu": cpu, "logical_cpus": os.cpu_count()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the JSON results here")
    args = parser.parse_args()
    threads_before = threading.active_count()
    results = {
        "kind": "preliminary-in-memory (M4.1); not the M4.3 storage benchmark",
        "data": "test-authored, deterministic",
        "environment": environment(),
        "discrete_events": discrete(200_000),
        "bulk_sample_blocks": bulk(200, 10_000, 4),
        "concurrent_producers": concurrent(4, 50_000),
        "sustained_overflow": overflow(200_000, 1000),
        "cancel_under_load": cancel_under_load(20, 4),
        "shutdown": shutdown(10_000),
    }
    results["threads_before"] = threads_before
    results["threads_after"] = threading.active_count()
    text = json.dumps(results, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
