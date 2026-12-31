"""Deterministic local producer measurements; not M4.3 storage benchmarks."""

import gc
import io
import json
import platform
import sys
import tempfile
import threading
import time
import tracemalloc

from forgem.core import records
from forgem.core.event_import import ArtifactImporter
from forgem.core.events import Budget, CancelToken, ConsumerPolicy, EventSession
from forgem.core.retrace import TraceReader
from forgem.debug import live


class Memory(live.LiveMemory):
    def read(self, address, size):
        return address.to_bytes(size, "little")


def sampler_trial(retention, subscribe):
    rounds = 20_000
    gc.collect()
    tracemalloc.start()
    sampler = live.Sampler(Memory, rate_hz=1e9, retention_rounds=retention)
    for index in range(16):
        sampler.add(live.Signal(f"signal-{index}", index))
    subscriber = sampler.events.subscribe(capacity=Budget(32, 1 << 20)) if subscribe else None
    observed, stop_begin = 0, None

    def finish(memory, stamp):
        nonlocal observed, stop_begin
        observed += 1
        if observed == rounds:
            stop_begin = time.perf_counter()
            sampler.request_stop()

    sampler.extra_reads.append(finish)
    started = time.perf_counter()
    sampler.start()
    joined = sampler.wait_closed(120)
    ended = time.perf_counter()
    assert joined and observed == rounds and not sampler.error
    retained, peak = tracemalloc.get_traced_memory()
    facts = sampler.accounting()
    queue = sampler.events.pending()
    close_start = time.perf_counter()
    sampler.dispose()
    close_ms = (time.perf_counter() - close_start) * 1000
    if subscriber is not None:
        subscriber.close()
    tracemalloc.stop()
    return {"requested_rounds": rounds, "retention_rounds": retention, "slow_consumer": subscribe,
            "seconds": ended - started, "rounds_per_second": facts["accepted"] / (ended - started),
            "current_bytes": retained, "peak_bytes": peak, "accounting": facts,
            "queue_items_bytes_peak_items_peak_bytes": queue,
            "stop_to_join_ms": (ended - stop_begin) * 1000, "dispose_ms": close_ms}


def trace_trial():
    count = 500_000
    raw = b"ReTrace\x05\x04\x01\x01\x09cortex-m3" + b"\x00\x01\x00\x08\x02\x00\xbf\x00" * count
    stream = io.BytesIO(raw)
    gc.collect()
    tracemalloc.start()
    started = time.perf_counter()
    parsed = sum(1 for _ in TraceReader(stream).instructions())
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert parsed == count
    result = {"source": "test-authored ReTrace v5 PCAndOpcode", "bytes": len(raw), "instructions": parsed,
            "seconds": elapsed, "instructions_per_second": parsed / elapsed,
            "peak_parser_bytes_excluding_preallocated_input": peak}
    with tempfile.TemporaryDirectory(prefix="forgem-m42-measure-") as folder:
        with records.RecordStore(folder, create=True) as store:
            record = store.begin(records.Caps(8 << 20, 16 << 20, 32 << 20), 1, {"target": "Debug"})
            writer = record.add_raw("execution-trace", "fixture:cpu", "instruction-order",
                                    {"format": "PCAndOpcode", "format_version": 5,
                                     "binary": True, "compressed": False})
            writer.append(raw)
            writer.flushed = True
            info = record.finalize("ran-to-limit")
            with EventSession(info.record_id) as session:
                importer = ArtifactImporter(store, info.record_id, "execution-trace", session)
                subscriber = session.subscribe(["execution-trace"], ConsumerPolicy.LOSSLESS,
                                               capacity=Budget(256, 4 << 20))
                tracemalloc.start()
                began = time.perf_counter()
                report = importer.run()
                duration = time.perf_counter() - began
                _, memory_peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                assert report.complete and report.records_read == count
                result["verified_import_seconds"] = duration
                result["verified_import_instructions_per_second"] = count / duration
                result["verified_import_peak_bytes"] = memory_peak
                result["import_queue_items_bytes_peak_items_peak_bytes"] = session.pending()
                subscriber.close()
    return result


def cancellation_trial():
    with tempfile.TemporaryDirectory(prefix="forgem-m42-cancel-") as folder:
        with records.RecordStore(folder, create=True) as store:
            record = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"})
            stream = record.add_stream("test", "uart", "fixture:uart")
            for index in range(100):
                stream.append(b"test", index)
            info = record.finalize("ran-to-limit")
            token = CancelToken()
            with EventSession(info.record_id) as session:
                importer = ArtifactImporter(store, info.record_id, "uart-test", session, token)
                subscriber = session.subscribe(["uart-test"], ConsumerPolicy.LOSSLESS,
                                               capacity=Budget(1, 65536))
                reports = []
                worker = threading.Thread(target=lambda: reports.append(importer.run()))
                worker.start()
                deadline = time.perf_counter() + 3
                try:
                    while time.perf_counter() < deadline:
                        status = importer.writer.status()
                        if status.pending_items == 1 and status.captured > status.accepted:
                            break
                        time.sleep(0.001)
                    else:
                        raise RuntimeError("producer did not reach backpressure")
                finally:
                    began = time.perf_counter()
                    token.cancel()
                    worker.join(3)
                latency_ms = (time.perf_counter() - began) * 1000
                assert not worker.is_alive() and len(reports) == 1 and reports[0].status.balanced()
                subscriber.close()
                return {"cancel_to_join_ms": latency_ms, "reason": reports[0].status.reason,
                        "captured": reports[0].status.captured, "accepted": reports[0].status.accepted,
                        "aborted": reports[0].status.aborted, "artifact_integrity": store.check(info.record_id).ok}


def main():
    baseline_threads = threading.active_count()
    result = {"python": sys.version.split()[0], "os": platform.platform(), "machine": platform.machine(),
              "workload": "16 deterministic integer channels, 20000 requested rounds, tracemalloc enabled",
              "trials": [sampler_trial(200_000, False) for _ in range(3)],
              "overflow_trial": sampler_trial(1000, True), "trace_parser": trace_trial(),
              "blocked_import_cancellation": cancellation_trial()}
    gc.collect()
    result["threads_before_after"] = [baseline_threads, threading.active_count()]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
