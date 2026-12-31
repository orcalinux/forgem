"""M4.2 producer contracts: deterministic test-authored data, not engine evidence."""

import io
import json
import os
import random
import struct
import threading
from types import SimpleNamespace

import pytest

from forgem.core import assertions, records
from forgem.core.event_import import ArtifactImporter, ImportIssue, ImportRefused, parse_peripheral_line
from forgem.core.events import Budget, CancelToken, ConsumerPolicy, Delivery, EventSession
from forgem.core.retrace import TraceFormatError, TraceReader
from forgem.debug import live
from test_assertions import trace_bytes, multi_model_trace


posix = pytest.mark.skipif(os.name == "nt", reason="ADR 0011 confined record reads unavailable on Windows")
ACCESS = (b"[host: 00:46:15.6539 | virt: 00:00:00.000000123]  [INFO] gpioPortC: "
          b"[cpu: 0x8] WriteUInt32 to 0x4 (OutputData), value 0x2000\n")
TRACE_PROVENANCE = {"format": "PCAndOpcode", "format_version": 5, "binary": True, "compressed": False}
LOG_PROVENANCE = {"renode_version": "1.17.1", "format": "renode-log-both"}


def items(subscription):
    return [delivery.item for delivery in subscription.get_batch(10000, timeout=0)
            if isinstance(delivery, Delivery)]


def import_artifact(store, info, identity):
    with EventSession(info.record_id) as session:
        importer = ArtifactImporter(store, info.record_id, identity, session)
        subscriber = session.subscribe([identity], ConsumerPolicy.LOSSLESS)
        report = importer.run()
        return importer.writer.descriptor, report, items(subscriber)


def test_trace_reader_matches_checker_and_preserves_instruction_bytes():
    raw = multi_model_trace([(0, [0x100, 0x104]), (1, []), (1, [0x200])])
    reader = TraceReader(io.BytesIO(raw))
    entries = list(reader.instructions())
    assert [entry.pc for entry in entries] == [0x100, 0x104, 0x200]
    assert [entry.model for entry in entries] == ["cortex-m3", "cortex-m3", "cortex-m4"]
    assert all(entry.opcode == b"\0\xbf" for entry in entries)
    assert assertions.scan_trace(raw, {0x104}).instructions == len(entries)
    assert list(TraceReader(io.BytesIO(trace_bytes([2**40], 8, False))).instructions())[0].pc == 2**40


def test_trace_reader_refuses_unsupported_and_truncated_variants():
    for raw in (b"ReTrace\x06\x04\x00", b"ReTrace\x05\x00\x01", trace_bytes([1], extra=b"\x01")):
        with pytest.raises(TraceFormatError) as error:
            list(TraceReader(io.BytesIO(raw)).instructions())
        assert error.value.unsupported
    raw = trace_bytes([1, 2])[:-1]
    with pytest.raises(TraceFormatError) as error:
        list(TraceReader(io.BytesIO(raw)).instructions())
    assert error.value.partial_bytes > 0
    raw = multi_model_trace([(0, [1, 2])])[:-8]
    with pytest.raises(TraceFormatError):
        list(TraceReader(io.BytesIO(raw)).instructions())


def test_checker_compatibility_does_not_relax_import_validation():
    incomplete_block = multi_model_trace([(0, [1, 2])])[:-8]
    old_result = assertions.scan_trace(incomplete_block, {1})
    assert old_result.instructions == 1 and old_result.found == {1} and not old_result.problem
    empty_models = trace_bytes([1], models=())
    assert assertions.scan_trace(empty_models, set()).instructions == 1
    for raw in (incomplete_block, empty_models):
        with pytest.raises(TraceFormatError):
            list(TraceReader(io.BytesIO(raw)).instructions())


def test_peripheral_parser_preserves_clock_and_does_not_guess():
    timestamp, payload = parse_peripheral_line(ACCESS)
    assert timestamp == 123
    assert payload["value"] == 0x2000 and payload["width_bits"] == 32 and payload["offset"] == 4
    assert payload["direction"] == "write" and payload["host_date_available"] is False
    assert parse_peripheral_line(ACCESS.replace(b", value 0x2000", b""))[1]["value"] is None
    for bad in (b"diagnostic\n", ACCESS.replace(b"WriteUInt32", b"Write"), ACCESS[:-1],
                ACCESS.replace(b"to 0x4", b"from 0x4"), ACCESS.replace(b"00:46:15", b"25:46:15"), b"\xff"):
        with pytest.raises(ImportRefused):
            parse_peripheral_line(bad)


def test_seeded_malformed_trace_and_log_corpus():
    rng = random.Random(4201)
    for _ in range(500):
        raw = rng.randbytes(rng.randrange(128))
        with pytest.raises(ImportRefused):
            parse_peripheral_line(raw)
        try:
            list(TraceReader(io.BytesIO(raw)).instructions())
        except TraceFormatError:
            pass
    valid = trace_bytes([1, 2, 3])
    for length in range(len(valid)):
        try:
            list(TraceReader(io.BytesIO(valid[:length])).instructions())
        except TraceFormatError:
            pass


@posix
def test_all_record_importers_preserve_raw_files_and_semantics(tmp_path):
    raw = bytes(range(256)) + b"\0\xff\xc3\x28"
    caps = records.Caps(artifact=64 << 10, record=1 << 20, project=8 << 20)
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(caps, 5, {"target": "Debug"}, document_bytes=assertions.OBSERVATIONS_LIMIT)
        for kind in records.INDEXED_KINDS:
            writer = active.add_stream("channel", kind, "test:channel")
            writer.append(raw[:17], 2**53 + 1)
            writer.append(raw[17:], 2**53 + 2)
        trace = active.add_raw("execution-trace", "test:cpu", "instruction-order", TRACE_PROVENANCE)
        trace.append(trace_bytes([0x100, 0x104]))
        trace.flushed = True
        log = active.add_raw("peripheral-log", "test:machine", "renode-virtual", LOG_PROVENANCE)
        log.append(ACCESS + b"diagnostic\n" + ACCESS.replace(b"000000123", b"000000001"))
        log.flushed = True
        document = {"format": 1, "clock": "host-monotonic", "source": "gdb", "values_recorded": False,
                    "expressions": [], "stops_dropped": 1,
                    "stops": [{"seq": 0, "t_ns": 2**53 + 1, "reason": "breakpoint-hit",
                               "function": "main", "line": 10, "file": "main.c"}]}
        active.add_document(assertions.OBSERVATIONS_KIND, json.dumps(document).encode(),
                            assertions.OBSERVATIONS_LIMIT)
        info = active.finalize("ran-to-limit")
        with store.sessions.child(info.record_id) as folder:
            before = {name: folder.read(name, 1 << 20) for name in folder.names()}
        for identity, category in (("uart-channel", "uart"), ("semihosting-channel", "semihosting")):
            descriptor, report, events = import_artifact(store, info, identity)
            assert report.complete and report.records_read == 2
            assert descriptor.category == category and descriptor.provenance.semantic.value == "observed"
            assert [event.t for event in events] == [2**53 + 1, 2**53 + 2]
            assert b"".join(before[e.payload["file"]][e.payload["offset"]:e.payload["offset"] + e.payload["length"]]
                            for e in events) == raw
        descriptor, report, blocks = import_artifact(store, info, "execution-trace")
        assert report.complete and report.records_read == sum(block.item_count for block in blocks) == 2
        assert descriptor.provenance.semantic.value == "executed"
        assert descriptor.clock.domain.value == "instruction-order"
        descriptor, report, events = import_artifact(store, info, "peripheral-log")
        assert not report.complete and report.malformed_records == 1
        assert [event.seq for event in events] == [0, 2]
        assert [event.epoch for event in events] == [0, 1]
        assert report.status.seq_missing == 1
        descriptor, report, events = import_artifact(store, info, "gdb-observations")
        assert not report.complete and report.status.truncated_items == 1
        assert events[0].type == "gdb.stop.observed" and events[0].payload["reason"] == "breakpoint-hit"
        assert descriptor.provenance.semantic.value == "observed"
        assert store.check(info.record_id).ok
        with store.sessions.child(info.record_id) as folder:
            assert {name: folder.read(name, 1 << 20) for name in folder.names()} == before


@posix
def test_record_import_cancellation_integrity_and_symlink(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"})
        active.add_stream("one", "uart", "test:uart").append(b"abc", 2)
        info = active.finalize("ran-to-limit")
        with EventSession(info.record_id) as session:
            token = CancelToken()
            importer = ArtifactImporter(store, info.record_id, "uart-one", session, token)
            token.cancel()
            assert importer.run().issues == (ImportIssue.CANCELLED,)
        path = tmp_path / ".forgem" / "sessions" / info.record_id / "uart-one.bin"
        outside = tmp_path / "outside"
        outside.write_bytes(b"abc")
        path.unlink()
        path.symlink_to(outside)
        _, report, events = import_artifact(store, info, "uart-one")
        assert not report.complete and report.issues == (ImportIssue.INTEGRITY,) and not events
        assert outside.read_bytes() == b"abc"


@posix
def test_recovered_uart_tail_preserves_bytes_without_inventing_timestamp(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"})
        writer = active.add_stream("one", "uart", "test:uart")
        writer.append(b"known", 123)
        os.write(writer.bin_fd, b"\x00\xff")
        os.write(writer.idx_fd, b"torn")
        identity = active.record_id
        active.release()
        info = store.recover(identity)
        _, report, events = import_artifact(store, info, "uart-one")
        assert not report.complete and report.source_dropped_bytes is None
        assert report.issues == (ImportIssue.TRUNCATED,)
        assert events[0].t == 123 and events[1].t is None
        assert events[1].payload["offset"] == 5 and events[1].payload["length"] == 2
        assert events[1].quality.value == "partial"
        assert report.status.truncated_bytes == 4
        with store.sessions.child(identity) as folder:
            assert folder.read("uart-one.bin", 64) == b"known\x00\xff"


@posix
def test_import_refuses_a_fifo_instead_of_blocking(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"})
        active.add_stream("one", "uart", "test:uart").append(b"x", 2)
        info = active.finalize("ran-to-limit")
        path = tmp_path / ".forgem" / "sessions" / info.record_id / "uart-one.bin"
        path.unlink()
        os.mkfifo(path)
        _, report, events = import_artifact(store, info, "uart-one")
        assert report.issues == (ImportIssue.INTEGRITY,) and not events


@posix
def test_import_cancellation_while_consumer_is_backpressured(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"})
        writer = active.add_stream("one", "uart", "test:uart")
        for seq in range(10):
            writer.append(b"x", seq)
        info = active.finalize("ran-to-limit")
        token = CancelToken()
        with EventSession(info.record_id) as session:
            importer = ArtifactImporter(store, info.record_id, "uart-one", session, token)
            subscription = session.subscribe(["uart-one"], ConsumerPolicy.LOSSLESS, capacity=Budget(1, 65536))
            reports = []
            worker = threading.Thread(target=lambda: reports.append(importer.run()))
            worker.start()
            try:
                assert subscription.get_batch(1, timeout=3)
                token.cancel()
            finally:
                token.cancel()
                worker.join(3)
            assert not worker.is_alive()
            assert reports and ImportIssue.CANCELLED in reports[0].issues
            assert reports[0].status.balanced()
            assert store.check(info.record_id).ok


@posix
def test_refuse_unauthorized_gdb_values_and_overlong_log(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"},
                             document_bytes=assertions.OBSERVATIONS_LIMIT)
        document = {"format": 1, "clock": "host-monotonic", "source": "gdb", "values_recorded": True,
                    "expressions": ["counter"], "stops_dropped": 0,
                    "stops": [{"seq": 0, "t_ns": 0, "reason": "breakpoint-hit", "values": {"counter": "1"}}]}
        active.add_document(assertions.OBSERVATIONS_KIND, json.dumps(document).encode(),
                            assertions.OBSERVATIONS_LIMIT)
        log = active.add_raw("peripheral-log", "test:machine", "renode-virtual", LOG_PROVENANCE)
        log.append(b"x" * 17000 + b"\n")
        log.flushed = True
        info = active.finalize("ran-to-limit")
        _, report, events = import_artifact(store, info, "gdb-observations")
        assert not report.complete and report.issues == (ImportIssue.MALFORMED,) and not events
        _, report, events = import_artifact(store, info, "peripheral-log")
        assert not report.complete and report.issues == (ImportIssue.LIMIT,) and not events


@posix
def test_import_refuses_invalid_manifest_capture_metadata(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 2, {"target": "Debug"})
        active.add_stream("one", "uart", "test:uart").append(b"x", 0)
        trace = active.add_raw("execution-trace", "test:cpu", "instruction-order",
                               {**TRACE_PROVENANCE, "format_version": 5.0})
        trace.append(trace_bytes([1]))
        trace.flushed = True
        info = active.finalize("ran-to-limit")
        with EventSession(info.record_id) as session:
            with pytest.raises(ImportRefused) as error:
                ArtifactImporter(store, info.record_id, "execution-trace", session)
            assert error.value.issue == ImportIssue.UNSUPPORTED
        with store.sessions.child(info.record_id) as folder:
            manifest = json.loads(folder.read("manifest.json", records.MANIFEST_LIMIT))
            manifest["artifacts"][0]["dropped_bytes"] = False
            folder.write_atomic("manifest.json", json.dumps(manifest).encode())
        with EventSession(info.record_id) as session:
            with pytest.raises(ImportRefused) as error:
                ArtifactImporter(store, info.record_id, "uart-one", session)
            assert error.value.issue == ImportIssue.MALFORMED


class Memory(live.LiveMemory):
    def __init__(self, limit, *, failure=False):
        self.limit, self.failure = limit, failure
        self.calls = 0
        self.sampler = None

    def read(self, addr, n):
        self.calls += 1
        if self.calls > self.limit:
            if self.failure:
                raise live.LiveError("test read failure")
            self.sampler.request_stop()
        return addr.to_bytes(n, "little")


def test_live_round_windows_retention_overflow_and_legacy_export(tmp_path):
    memory = Memory(10)
    sampler = live.Sampler(lambda: memory, rate_hz=1e9, retention_rounds=3)
    memory.sampler = sampler
    sampler.add(live.Signal("a", 1))
    sampler.add(live.Signal("b", 2))
    subscriber = sampler.events.subscribe(capacity=Budget(2, 256 << 10))
    sampler.start()
    assert sampler.wait_closed(5)
    facts = sampler.accounting()
    assert (facts["observed"], facts["accepted"], facts["retained"], facts["evicted"], facts["aborted"]) == (
        6, 5, 3, 2, 1)
    assert facts["source_loss"] is None and facts["in_flight"] == 0
    assert sum(facts["delivery_dropped"].values()) == 3
    events = items(subscriber)
    assert [e.seq for e in events] == [3, 4]
    for event in events:
        assert event.t is None and event.payload["request_ns"] <= event.t_window[0] <= event.t_window[1]
        assert event.payload["samples"] == (("a", 1), ("b", 2))
    csv_path = tmp_path / "samples.csv"
    sampler.export_csv(str(csv_path))
    expected = b"time_s,signal,value\r\n"
    for label in ("a", "b"):
        times, values = sampler.snapshot(label)
        expected += "".join(f"{stamp:.6f},{label},{value}\r\n" for stamp, value in zip(times, values)).encode()
    assert csv_path.read_bytes() == expected
    path = tmp_path / "samples.jsonl"
    assert sampler.export_observations(str(path)) == 6
    header, *rows = map(json.loads, path.read_text().splitlines())
    assert header["version"] == 1 and header["counts"]["evicted"] == 2
    assert all(row["begin_ns"] <= row["end_ns"] and row["seq"] in (2, 3, 4) for row in rows)
    sampler.dispose()
    assert sampler.events.state == "closed"


def test_failed_round_is_rejected_without_partial_legacy_samples():
    memory = Memory(3, failure=True)
    sampler = live.Sampler(lambda: memory, rate_hz=1e9)
    sampler.add(live.Signal("a", 1))
    sampler.add(live.Signal("b", 2))
    sampler.start()
    assert sampler.wait_closed(5)
    facts = sampler.accounting()
    assert facts["accepted"] == 1 and facts["rejected"] == 1 and facts["in_flight"] == 0
    assert sampler.snapshot("a")[1] == [1] and sampler.snapshot("b")[1] == [2]
    sampler.dispose()


def test_nonfinite_float_export_is_explicit_and_legacy_csv_is_unchanged(tmp_path):
    class FloatMemory(live.LiveMemory):
        def read(self, address, size):
            return struct.pack("<f", float("nan") if address == 1 else float("inf"))

    sampler = live.Sampler(FloatMemory, rate_hz=1e9)
    sampler.add(live.Signal("nan", 1, kind="float"))
    sampler.add(live.Signal("inf", 2, kind="float"))
    attempts = []

    def stop_second_round(memory, stamp):
        attempts.append(stamp)
        if len(attempts) == 2:
            sampler.request_stop()

    sampler.extra_reads.append(stop_second_round)
    subscriber = sampler.events.subscribe()
    sampler.start()
    assert sampler.wait_closed(3)
    samples = items(subscriber)[0].payload["samples"]
    assert samples[0][1]["nonfinite_float"] == "nan" and samples[1][1]["nonfinite_float"] == "inf"
    json_path = tmp_path / "samples.jsonl"
    sampler.export_observations(str(json_path))
    _, *rows = map(json.loads, json_path.read_text().splitlines())
    assert [row["value"]["nonfinite_float"] for row in rows] == ["nan", "inf"]
    csv_path = tmp_path / "samples.csv"
    sampler.export_csv(str(csv_path))
    assert b",nan,nan\r\n" in csv_path.read_bytes() and b",inf,inf\r\n" in csv_path.read_bytes()
    sampler.dispose()


def test_rtos_retained_window_counts_and_provenance():
    sampler = live.Sampler(lambda: None)
    rtos = live.RtosSampler(0x100, 0x104, retention=3)
    rtos.bind_events(sampler.events, sampler.clock)
    subscriber = sampler.events.subscribe()
    for seq, task in enumerate([1, 1, 2, 3, 3]):
        rtos.commit((task, seq, str(task)), float(seq), (seq * 10, seq * 10 + 5))
    assert rtos.accounting()["retained"] == 3 and rtos.accounting()["evicted"] == 2
    assert rtos.accounting()["observation_window_s"] == (0., 4.)
    assert rtos.accounting()["retained_window_s"] == (2., 4.)
    assert rtos.cpu_share() == {"3": 2 / 3, "2": 1 / 3}
    assert rtos.data()[-1] == 1
    events = items(subscriber)
    assert any(event.type == "rtos.current-task.change-observed" for event in events)
    assert not any("task-switch" in event.type or "utilization" in event.type for event in events)
    sampler.dispose()


def test_sampler_clear_reset_restart_and_repeated_disposal():
    for _ in range(5):
        memory = Memory(2)
        sampler = live.Sampler(lambda: memory, rate_hz=1e9, retention_rounds=2)
        memory.sampler = sampler
        sampler.add(live.Signal("a", 1))
        subscriber = sampler.events.subscribe()
        sampler.start()
        assert sampler.wait_closed(3)
        assert [item.epoch for item in items(subscriber)] == [0, 0]
        sampler.clear()
        sampler.discontinuity("target reset")
        memory.calls = 0
        sampler.start()
        assert sampler.wait_closed(3)
        observed = items(subscriber)
        assert len(observed) == 2 and all(item.epoch == 3 for item in observed)
        assert observed[0].seq == 3
        assert sampler.accounting()["accepted"] == 2
        sampler.dispose()
        sampler.dispose()
        assert sampler.wait_closed(0.1)
        assert sampler.events.state == "closed"


def test_aggregate_retention_budget_covers_rounds_channels_and_rtos():
    class MixedMemory(live.LiveMemory):
        def read(self, address, size):
            return address.to_bytes(size, "little")

    sampler = live.Sampler(MixedMemory, rate_hz=1e9, retention_bytes=512 << 10)
    rtos = live.RtosSampler(1, 2)
    sampler.extra_reads.append(rtos)
    for channel in range(8):
        sampler.add(live.Signal(f"s{channel}", channel))
    rounds = 0

    def finish(memory, stamp):
        nonlocal rounds
        rounds += 1
        if rounds == 3000:
            sampler.request_stop()

    sampler.extra_reads.append(finish)
    subscriber = sampler.events.subscribe(capacity=Budget(8, 256 << 10))
    sampler.start()
    assert sampler.wait_closed(10) and not sampler.error
    facts = sampler.accounting()
    task = rtos.accounting()
    assert facts["retention_bytes"] <= facts["retention_limit_bytes"]
    assert facts["retention_bytes"] == task["retention_bytes"]
    assert facts["observed"] == facts["accepted"] + facts["rejected"] + facts["aborted"]
    assert facts["accepted"] == facts["retained"] + facts["evicted"]
    assert facts["budget_evicted_rounds"] > 0
    assert facts["retained"] > 0
    assert task["observed"] == task["retained"] + task["evicted"] + task["missing"]
    assert task["budget_evicted_tasks"] > 0
    assert task["retained"] > 0
    assert sum(rtos.sampled_data()[1].values()) == task["retained"]
    assert sum(facts["delivery_dropped"].values()) > 0
    for trace in sampler.traces:
        assert len(trace.times) == len(trace.values) == len(trace.windows) == facts["retained"]
    sampler.clear()
    rtos.reset()
    for trace in list(sampler.traces):
        sampler.remove(trace.signal.label)
    assert sampler.accounting()["retention_bytes"] == 0
    sampler.dispose()
    subscriber.close()


def test_sampler_pacing_uses_elapsed_duration_not_coarse_timestamp(monkeypatch, tmp_path):
    durations = iter(range(0, 10_000_000, 1_000_000))
    clock = SimpleNamespace(monotonic=lambda: 1.0, monotonic_ns=lambda: 1_000_000_000,
                            perf_counter_ns=lambda: next(durations),
                            get_clock_info=lambda name: SimpleNamespace(resolution=0.015625))
    monkeypatch.setattr(live, "time", clock)
    sampler = live.Sampler(lambda: Memory(10), rate_hz=2000)
    sampler.add(live.Signal("a", 1))
    observed = []

    def checkpoint(memory, stamp):
        observed.append(stamp)
        if len(observed) == 1:
            def unexpected_wait(timeout):
                raise AssertionError(f"elapsed round asked for an additional wait of {timeout}")

            monkeypatch.setattr(sampler._stop, "wait", unexpected_wait)
        if len(observed) == 3:
            sampler.request_stop()

    sampler.extra_reads.append(checkpoint)
    try:
        sampler.start()
        assert sampler.wait_closed(3) and not sampler.error, sampler.error
        assert len(observed) == 3
        assert sampler.accounting()["accepted"] == 2
        assert sampler.clock.resolution == 15_625_000
        target = tmp_path / "observations.jsonl"
        sampler.export_observations(str(target))
        header = json.loads(target.read_text().splitlines()[0])
        assert header["clock"]["resolution"] == 15_625_000
    finally:
        sampler.dispose()
        sampler.wait_closed(3)


def test_oversized_round_and_channel_admission_do_not_bypass_budget():
    sampler = live.Sampler(lambda: Memory(1), rate_hz=1e9, retention_bytes=34 << 10)
    sampler.add(live.Signal("one", 1))
    with pytest.raises(live.LiveError, match="budget"):
        sampler.add(live.Signal("two", 2))
    sampler.remove("one")
    assert sampler.accounting()["retention_bytes"] == 0
    sampler.dispose()

    rtos = live.RtosSampler(1, 2, retention_bytes=live.ROUND_BYTES)
    rtos.commit((1, 1, "task"), 1)
    facts = rtos.accounting()
    assert facts["observed"] == facts["evicted"] == 1
    assert facts["retained"] == 0 and facts["budget_evicted_tasks"] == 1
    assert facts["retention_bytes"] <= facts["retention_limit_bytes"]
    rtos.reset()
    assert rtos.accounting()["retention_bytes"] == 0


@posix
def test_artifact_replacement_and_grant_change_are_not_complete(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(64 << 10, 1 << 20, 8 << 20), 1, {"target": "Debug"})
        active.add_stream("one", "uart", "test:uart").append(b"original", 0)
        info = active.finalize("ran-to-limit")
        with pytest.raises(records.RecordError, match="changed"):
            with store.open_verified_artifact(info.record_id, "uart-one", 65536) as (_, handles):
                with store.sessions.child(info.record_id) as folder:
                    folder.write_atomic("uart-one.bin", b"modified")
                assert handles["uart-one.bin"].read() == b"original"
        with store.sessions.child(info.record_id) as folder:
            folder.write_atomic("uart-one.bin", b"original")
        with EventSession(info.record_id) as session:
            importer = ArtifactImporter(store, info.record_id, "uart-one", session)
            with store.sessions.child(info.record_id) as folder:
                manifest = json.loads(folder.read("manifest.json", records.MANIFEST_LIMIT))
                manifest["effective"] = {"gdb-values": True}
                folder.write_atomic("manifest.json", json.dumps(manifest).encode())
            report = importer.run()
            assert not report.complete and ImportIssue.INTEGRITY in report.issues


def test_concurrent_start_and_dispose_cannot_leave_a_new_sampler_running():
    for _ in range(10):
        sampler = live.Sampler(lambda: Memory(10**6), rate_hz=1000)
        sampler.add(live.Signal("a", 1))
        barrier = threading.Barrier(3)

        def call(action):
            barrier.wait()
            action()

        starter = threading.Thread(target=call, args=(sampler.start,))
        disposer = threading.Thread(target=call, args=(sampler.dispose,))
        starter.start()
        disposer.start()
        barrier.wait()
        starter.join(3)
        disposer.join(3)
        assert not starter.is_alive() and not disposer.is_alive()
        assert sampler.wait_closed(3) and not sampler.running
        assert sampler.events.state == "closed"
        sampler.start()
        assert not sampler.running


def test_rtos_stale_observation_is_not_committed_after_reset():
    sampler = live.Sampler(lambda: None)
    rtos = live.RtosSampler(1, 2)
    rtos.bind_events(sampler.events, sampler.clock)
    subscriber = sampler.events.subscribe()
    generation = rtos.generation
    rtos.discontinuity("target reset")
    rtos.commit((1, 1, "stale"), 0, (0, 1), generation)
    assert rtos.accounting()["observed"] == 0
    rtos.commit((2, 1, "current"), 1, (2, 3), rtos.generation)
    assert all(event.epoch == 1 for event in items(subscriber))
    assert rtos.accounting()["retained"] == 1
    sampler.dispose()


def test_rtos_tick_decrease_preserves_raw_counter_and_starts_new_segment():
    sampler = live.Sampler(lambda: None)
    rtos = live.RtosSampler(1, 2)
    rtos.bind_events(sampler.events, sampler.clock)
    subscriber = sampler.events.subscribe()
    for seq, tick in enumerate([2**32 - 2, 2**32 - 1, 0, 1]):
        rtos.commit((1, tick, "task"), float(seq), (seq * 10, seq * 10 + 1))
    ticks = [event for event in items(subscriber) if event.type == "rtos.tick.sample"]
    assert [event.payload["tick"] for event in ticks] == [2**32 - 2, 2**32 - 1, 0, 1]
    assert [event.epoch for event in ticks] == [0, 0, 1, 1]
    assert rtos.tick_rate(window=10) == 1
    assert rtos.accounting()["tick_discarded_at_discontinuity"] == 2
    assert rtos.accounting()["tick_discontinuities"] == 1
    sampler.dispose()
