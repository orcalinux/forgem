"""Deterministic sampler measurements, independent of the M4.3 storage work."""

import argparse
import gc
import importlib.util
import json
import os
import platform
import statistics
import sys
import threading
import time
import tracemalloc
from pathlib import Path

from forgem.core.events import Budget
from forgem.debug import live


def load(path):
    if not path:
        return live
    spec = importlib.util.spec_from_file_location("sampler_snapshot", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def rss_bytes():
    try:
        return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def trial(module, channels, rate, rounds, tracing, consumer, overflow, retention_bytes=None):
    class Memory(module.LiveMemory):
        def read(self, address, size):
            return address.to_bytes(size, "little")

    gc.collect()
    rss_before = rss_bytes()
    if tracing:
        tracemalloc.start()
    options = {"retention_rounds": 64} if overflow else {}
    if retention_bytes is not None:
        options["retention_bytes"] = retention_bytes
    sampler = module.Sampler(Memory, rate_hz=rate, **options)
    for index in range(channels):
        sampler.add(module.Signal(f"signal-{index}", index))
    subscriber = None
    drain = None
    stopped = threading.Event()
    delivered = 0
    if consumer != "none":
        subscriber = sampler.events.subscribe(capacity=Budget(32, 1 << 20))
        if consumer == "fast":
            def consume():
                nonlocal delivered
                while not stopped.is_set():
                    if subscriber.get(timeout=.01) is not None:
                        delivered += 1
            drain = threading.Thread(target=consume)
            drain.start()
    requests = []
    stop_time = 0.0

    def finish(memory, stamp):
        nonlocal stop_time
        requests.append(stamp)
        if len(requests) == rounds:
            stop_time = time.perf_counter()
            sampler.request_stop()

    sampler.extra_reads.append(finish)
    cpu_start, began = time.process_time(), time.perf_counter()
    sampler.start()
    assert sampler.wait_closed(180), "sampler did not finish"
    joined = time.perf_counter()
    elapsed, cpu = joined - began, time.process_time() - cpu_start
    assert not sampler.error and len(requests) == rounds, sampler.error
    stopped.set()
    if drain:
        drain.join(2)
        assert not drain.is_alive()
    current, peak = tracemalloc.get_traced_memory() if tracing else (None, None)
    rss_after = rss_bytes()
    gaps = [b - a for a, b in zip(requests, requests[1:])]
    period = 1 / rate
    facts = sampler.accounting() if hasattr(sampler, "accounting") else None
    windows = getattr(sampler.traces[0], "windows", ())
    durations = [window.end_ns - window.begin_ns for window in windows]
    queue = sampler.events.pending() if subscriber else None
    result = dict(channels=channels, requested_hz=rate, requested_rounds=rounds,
                  accepted=sampler.samples, consumer=consumer, overflow=overflow, tracing=tracing,
                  elapsed_s=elapsed, cpu_s=cpu, achieved_hz=sampler.samples / elapsed,
                  cpu_percent_one_core=100 * cpu / elapsed,
                  retained=len(sampler.traces[0].times), traced_current=current, traced_peak=peak,
                  rss_before=rss_before, rss_after=rss_after, configured_retention_bytes=retention_bytes,
                  median_interval_s=statistics.median(gaps), max_interval_s=max(gaps),
                  late_intervals=sum(gap > period * 1.1 for gap in gaps) if rate < 1e8 else None,
                  median_retained_read_window_ns=statistics.median(durations) if durations else None,
                  max_retained_read_window_ns=max(durations) if durations else None,
                  stop_to_join_ms=(joined - stop_time) * 1000,
                  accounting=facts, queue=queue, delivered=delivered)
    if subscriber:
        subscriber.close()
    if hasattr(sampler, "dispose"):
        sampler.dispose()
    if tracing:
        tracemalloc.stop()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--module")
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    module = load(args.module)
    scenarios = [(n, 1e9, 20000 if n == 16 else 2000, mode, False, None)
                 for n in (1, 16, 64, 128) for mode in ("none", "fast", "slow")]
    scenarios += [(n, rate, 100, "none", False, None)
                  for n in (1, 16, 64, 128) for rate in (200, 500, 1000, 2000)]
    if not args.baseline:
        scenarios += [(16, 1e9, 2000, "slow", True, None)]
        if hasattr(module, "RETENTION_BYTES"):
            scenarios += [(n, 1e9, 10000, mode, False, 8 << 20)
                          for n in (16, 128) for mode in ("none", "slow")]
            scenarios += [(n, 2000, 500, mode, False, None)
                          for n in (16, 128) for mode in ("fast", "slow")]
    results = []
    for n, rate, rounds, consumer, overflow, retention_bytes in scenarios:
        if args.baseline and consumer != "none":
            continue
        for tracing in (False, True):
            for repeat in range(2):
                result = trial(module, n, rate, rounds, tracing, consumer, overflow, retention_bytes)
                result["repeat"] = repeat
                results.append(result)
                args.out.write_text(json.dumps({"label": args.label, "python": sys.version,
                    "platform": platform.platform(), "logical_cpus": os.cpu_count(),
                    "trials": results}, indent=2) + "\n")
                print(args.label, n, rate, consumer, tracing, repeat, result["elapsed_s"], flush=True)


if __name__ == "__main__":
    main()
