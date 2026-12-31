"""Focused budget and externally requested cancellation measurements."""

import json
import sys
import threading
import time

from forgem.core.events import Budget
from forgem.debug import live


class Memory(live.LiveMemory):
    def read(self, address, size):
        return address.to_bytes(size, "little")


def invariants(facts):
    assert facts["observed"] == (facts["accepted"] + facts["rejected"] +
                                 facts["aborted"] + facts["in_flight"])
    assert facts["accepted"] == facts["retained"] + facts["evicted"]
    assert facts["retention_bytes"] <= facts["retention_limit_bytes"]


def cancellation_under_load():
    sampler = live.Sampler(Memory, rate_hz=1e9, retention_bytes=1 << 20)
    for index in range(16):
        sampler.add(live.Signal(f"signal-{index}", index))
    subscriber = sampler.events.subscribe(capacity=Budget(8, 256 << 10))
    entered, release = threading.Event(), threading.Event()
    rounds = 0

    def checkpoint(*_):
        nonlocal rounds
        rounds += 1
        if rounds == 5000:
            entered.set()
            assert release.wait(5)

    sampler.extra_reads.append(checkpoint)
    sampler.start()
    try:
        assert entered.wait(10)
        before = sampler.accounting()
        assert before["in_flight"] == 1 and before["budget_evicted_rounds"] > 0
        assert sum(before["delivery_dropped"].values()) > 0
        began = time.perf_counter()
        sampler.request_stop()
        requested = time.perf_counter()
        release.set()
        assert sampler.wait_closed(5) and not sampler.error
        closed = time.perf_counter()
        after = sampler.accounting()
        assert after["accepted"] == before["accepted"] and after["aborted"] == 1
        invariants(after)
        assert not sampler.closing
        return {"before": before, "after": after,
                "request_stop_ms": (requested - began) * 1000,
                "request_to_join_ms": (closed - began) * 1000,
                "queue": sampler.events.pending()}
    finally:
        release.set()
        sampler.dispose()
        sampler.wait_closed(5)
        subscriber.close()


def channel_changes():
    sampler = live.Sampler(Memory, rate_hz=1e9, retention_bytes=512 << 10)
    signals = [live.Signal(f"signal-{index}", index) for index in range(8)]
    for signal in signals:
        sampler.add(signal)
    rounds = 0

    def checkpoint(*_):
        nonlocal rounds
        rounds += 1
        if rounds % 2000 == 0:
            sampler.request_stop()

    sampler.extra_reads.append(checkpoint)
    sampler.start()
    assert sampler.wait_closed(10) and not sampler.error
    before = sampler.accounting()
    for signal in signals[4:]:
        sampler.remove(signal.label)
    removed = sampler.accounting()
    assert removed["retention_bytes"] < before["retention_bytes"]
    for index in range(8, 12):
        sampler.add(live.Signal(f"signal-{index}", index))
    sampler.start()
    assert sampler.wait_closed(10) and not sampler.error
    after = sampler.accounting()
    for facts in (before, removed, after):
        invariants(facts)
    sampler.clear()
    for trace in sampler.traces[:]:
        sampler.remove(trace.signal.label)
    cleared = sampler.accounting()
    assert cleared["retention_bytes"] == 0
    invariants(cleared)
    sampler.dispose()
    return {"before": before, "after_removal": removed, "after_reconfiguration": after,
            "after_clear": cleared}


def oversized_round():
    signal = live.Signal("one", 1)
    metadata = (32 << 10) + sum(sys.getsizeof(value) for value in vars(signal).values())
    sampler = live.Sampler(Memory, rate_hz=1e9, retention_bytes=metadata + 1)
    sampler.add(signal)
    rounds = 0

    def checkpoint(*_):
        nonlocal rounds
        rounds += 1
        if rounds == 10:
            sampler.request_stop()

    sampler.extra_reads.append(checkpoint)
    sampler.start()
    assert sampler.wait_closed(5) and not sampler.error
    facts = sampler.accounting()
    assert facts["retained"] == 0 and facts["budget_evicted_rounds"] == facts["accepted"] == 9
    invariants(facts)
    sampler.dispose()
    return facts


if __name__ == "__main__":
    print(json.dumps({"external_cancellation": [cancellation_under_load() for _ in range(3)],
                      "channel_changes": channel_changes(), "oversized_round": oversized_round()}, indent=2))
