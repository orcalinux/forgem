"""Checker assertions over saved session-record evidence (ADR 0011, Phase 03 M3.5).

Records are written to real folders with :class:`forgem.core.records.RecordStore`; the recorder's
evaluation at finalization and ``RecordStore.evaluate`` (what ``forgem records check`` runs) must
agree.  The truncation matrix and the missing-evidence rule come from the Phase 03 specification:
incomplete data proves only what it contains, and missing evidence is ``skip``, never ``pass``.
"""

from __future__ import annotations

import json
import os

import pytest

from forgem.core import assertions, records, uartstore
from forgem.core.assertions import AssertionDefinitionError, evaluate, resolve, scan_trace, validate, verdict_of
from forgem.core.elfinfo import STT_FILE, STT_FUNC, STT_OBJECT, ElfImage, Symbol
from forgem.core.records import Caps, RecordStore

posix_only = pytest.mark.skipif(os.name == "nt", reason="recording is disabled on Windows (ADR 0011, fails closed)")
KiB = 1024


# ---------------------------------------------------------------- helpers
def trace_bytes(pcs, pc_length=4, opcodes=True, models=("cortex-m3",), extra=b"\x00"):
    """A Renode ``PCAndOpcode`` trace, format version 5, single CPU model."""
    head = b"ReTrace" + bytes([5, pc_length, 1 if opcodes else 0])
    if opcodes:
        head += bytes([len(models)]) + b"".join(bytes([len(m)]) + m.encode() for m in models)
    body = b""
    for pc in pcs:
        body += pc.to_bytes(pc_length, "little") + (b"\x02\x00\xbf" if opcodes else b"") + extra
    return head + body


def multi_model_trace(blocks, models=("cortex-m3", "cortex-m4")):
    head = b"ReTrace" + bytes([5, 4, 1, len(models)]) + b"".join(bytes([len(m)]) + m.encode() for m in models)
    body = b""
    for model, pcs in blocks:
        body += bytes([model]) + len(pcs).to_bytes(8, "little")
        body += b"".join(pc.to_bytes(4, "little") + b"\x02\x00\xbf\x00" for pc in pcs)
    return head + body


def make(tmp_path, uart=b"", artifact=64 * KiB, checks=None, trace=None, flushed=True, stops=None,
         outcome="ran-to-limit", requested=None, reasons=None, second_uart=None):
    """Write one record; returns (RecordInfo, record id)."""
    os.makedirs(str(tmp_path), exist_ok=True)
    caps = Caps(artifact=artifact, record=1024 * KiB, project=8192 * KiB)
    header = {"target": "Debug", "requested": requested or {"uart": True},
              "capture_reasons": reasons or {}}
    with RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(caps, 3, header, document_bytes=assertions.OBSERVATIONS_LIMIT)
        if uart is not None:
            active.add_stream("usart1", "uart", "renode:stm32f103:usart1").append(uart, 1000)
        if second_uart is not None:
            active.add_stream("usart2", "uart", "renode:stm32f103:usart2").append(second_uart, 1001)
        if trace is not None:
            writer = active.add_raw("execution-trace", "renode:stm32f103:cpu", "instruction-order",
                                    {"format": "PCAndOpcode", "format_version": 5})
            writer.append(trace)
            writer.flushed = flushed
        if stops is not None:
            document = {"format": 1, "clock": "host-monotonic", "source": "gdb", "values_recorded": False,
                        "expressions": [], "stops": stops, "stops_dropped": 0}
            active.add_document(assertions.OBSERVATIONS_KIND, json.dumps(document).encode(),
                                assertions.OBSERVATIONS_LIMIT)
        info = active.finalize(outcome, checks=checks)
    return info, info.record_id


def statuses(info):
    return [r["status"] for r in info.manifest["assertions"]["results"]]


def offline(tmp_path, record_id, definitions=None):
    with RecordStore(str(tmp_path)) as store:
        return store.evaluate(record_id, definitions)


# ------------------------------------------------------------ definitions
def test_validate_normalizes_and_keeps_unknown_kinds():
    out = validate([{"kind": "uart.contains", "hex": "DEADbeef"},
                    {"kind": "trace.reaches", "address": 0x08000100},
                    {"kind": "trace.absent", "address": "0X8000200"},
                    {"kind": "uart.count", "text": "tick", "op": ">=", "count": 3, "name": "ticks"},
                    {"kind": "rtos.task", "task": "idle"}])
    assert out[0] == {"kind": "uart.contains", "hex": "deadbeef"}
    assert out[1]["address"] == "0x08000100" and out[2]["address"] == "0x08000200"
    assert out[3] == {"kind": "uart.count", "name": "ticks", "text": "tick", "op": ">=", "count": 3}
    assert out[4] == {"kind": "rtos.task", "task": "idle"}


@pytest.mark.parametrize("bad", [
    {}, {"kind": ""}, {"kind": "uart.contains", "text": ""}, {"kind": "uart.contains", "text": "a", "hex": "00"},
    {"kind": "uart.contains", "text": "a", "uart": "../x"}, {"kind": "uart.count", "text": "a", "op": "==",
                                                             "count": -1},
    {"kind": "uart.count", "text": "a", "op": "==", "count": True}, {"kind": "trace.reaches"},
    {"kind": "trace.reaches", "symbol": "a b"}, {"kind": "trace.absent", "address": "0x"},
    {"kind": "uart.contains", "text": "a", "name": "x\ny"}, {"kind": "uart.contains", "text": "x" * 4097},
])
def test_validate_rejects_malformed_known_kinds(bad):
    with pytest.raises(AssertionDefinitionError):
        validate([bad])


def test_validate_bounds_the_number_of_assertions():
    with pytest.raises(AssertionDefinitionError, match="at most"):
        validate([{"kind": "fault.none"}] * (assertions.ASSERTION_LIMIT + 1))


def test_resolve_snapshots_symbol_addresses_and_marks_unresolved_ones():
    checks = validate([{"kind": "trace.reaches", "symbol": "main"}, {"kind": "trace.reaches", "symbol": "gone"},
                       {"kind": "trace.absent", "address": 16}])
    snapshot = resolve(checks, {"main": 0x080001a0})
    assert snapshot[0]["address"] == "0x080001a0" and "unresolved" not in snapshot[0]
    assert "not in the ELF" in snapshot[1]["unresolved"]
    assert snapshot[2] == checks[2]
    assert "could not be read" in resolve(checks, None)[0]["unresolved"]
    assert checks[0] == {"kind": "trace.reaches", "symbol": "main"}


def test_elf_symbols_clear_the_thumb_bit_of_functions_only():
    image = ElfImage(machine=40, entry=0, flags=0, symbols={
        "main": Symbol("main", 0x08000101, 8, STT_FUNC), "g_count": Symbol("g_count", 0x20000001, 4, STT_OBJECT),
        "file": Symbol("file", 5, 0, STT_FILE), "undefined": Symbol("undefined", 0, 0, STT_FUNC)})
    assert assertions.elf_symbols(image) == {"main": 0x08000100, "g_count": 0x20000001}


def test_verdicts_rank_fail_over_skip_over_pass():
    assert verdict_of([]) == "not-evaluated"
    assert verdict_of([{"status": "pass"}, {"status": "pass"}]) == "pass"
    assert verdict_of([{"status": "pass"}, {"status": "skip"}]) == "skip"
    assert verdict_of([{"status": "skip"}, {"status": "fail"}]) == "fail"


# ------------------------------------------------------------------ trace
def test_the_trace_reader_finds_executed_addresses():
    scan = scan_trace(trace_bytes([0x100, 0x104, 0x200]), {0x104, 0x300})
    assert scan.found == {0x104} and scan.instructions == 3 and not scan.partial_bytes and not scan.problem
    plain = scan_trace(trace_bytes([0x100, 0x200], opcodes=False), {0x200})
    assert plain.found == {0x200} and plain.instructions == 2
    wide = scan_trace(trace_bytes([1 << 40], pc_length=8), {1 << 40})
    assert wide.found == {1 << 40}


def test_a_trace_cut_inside_an_entry_counts_the_partial_bytes():
    data = trace_bytes([0x100, 0x104])
    scan = scan_trace(data[:-3], {0x104})
    assert scan.instructions == 1 and scan.partial_bytes == 5 and not scan.found and not scan.problem


def test_multi_model_blocks_are_read():
    scan = scan_trace(multi_model_trace([(0, [0x100, 0x104]), (1, []), (1, [0x200])]), {0x200, 0x104})
    assert scan.found == {0x104, 0x200} and scan.instructions == 3 and not scan.problem
    bad = scan_trace(multi_model_trace([(2, [0x100])]), {0x100})
    assert "model 2" in bad.problem


@pytest.mark.parametrize("data, words", [
    (b"NotATrace\x05\x04\x00", "not a Renode execution trace"),
    (b"ReTrace\x04\x04\x00", "version 4"),
    (b"ReTrace\x05\x03\x00", "program counters"),
    (b"ReTrace\x05\x04\x01\x02\x09cortex", "cut short"),
    (trace_bytes([0x100], extra=b"\x01"), "per-instruction data"),
])
def test_traces_that_cannot_be_read_are_problems_not_guesses(data, words):
    assert words in scan_trace(data, {0x100}).problem


# -------------------------------------------------- the truncation matrix
UART = b"boot\nready\ntick\ntick\ntick\n"


@posix_only
@pytest.mark.parametrize("item, complete_status, truncated_status", [
    ({"kind": "uart.contains", "text": "ready"}, "pass", "pass"),
    ({"kind": "uart.contains", "text": "never"}, "fail", "skip"),
    ({"kind": "uart.absent", "text": "boot"}, "fail", "fail"),
    ({"kind": "uart.absent", "text": "panic"}, "pass", "skip"),
    ({"kind": "uart.count", "text": "tick", "op": ">=", "count": 2}, "pass", "pass"),
    ({"kind": "uart.count", "text": "tick", "op": ">=", "count": 9}, "fail", "skip"),
    ({"kind": "uart.count", "text": "tick", "op": "<=", "count": 1}, "fail", "fail"),
    ({"kind": "uart.count", "text": "tick", "op": "<=", "count": 9}, "pass", "skip"),
    ({"kind": "uart.count", "text": "tick", "op": "==", "count": 3}, "pass", "skip"),
    ({"kind": "uart.count", "text": "tick", "op": "==", "count": 1}, "fail", "fail"),
])
def test_truncated_uart_follows_the_specification_matrix(tmp_path, item, complete_status, truncated_status):
    checks = validate([item])
    complete, _ = make(tmp_path / "complete", uart=UART, checks=checks)
    assert statuses(complete) == [complete_status]
    padded = UART + b"x" * 64
    cap = len(UART) + len(uartstore.MAGIC) + uartstore.ENTRY.size
    truncated, record_id = make(tmp_path / "truncated", uart=padded, artifact=cap, checks=checks)
    artifact = next(a for a in truncated.manifest["artifacts"] if a["kind"] == "uart")
    assert artifact["complete"] is False and artifact["dropped_bytes"] == 64
    assert statuses(truncated) == [truncated_status]
    result = truncated.manifest["assertions"]["results"][0]
    if item["kind"] == "uart.count":
        assert result["observed"] == {"count": 3, "bound": "lower"}
        assert complete.manifest["assertions"]["results"][0]["observed"]["bound"] == "exact"
    assert offline(tmp_path / "truncated", record_id).reproduced is True


@posix_only
def test_binary_patterns_match_bytes_exactly(tmp_path):
    data = bytes(range(256)) + b"\xc3\x28\x00\xff"
    checks = validate([{"kind": "uart.contains", "hex": "c32800ff"}, {"kind": "uart.count", "hex": "00",
                                                                      "op": "==", "count": 2}])
    info, _ = make(tmp_path, uart=data, checks=checks)
    assert statuses(info) == ["pass", "pass"]


@posix_only
def test_missing_evidence_is_skip_never_pass(tmp_path):
    checks = validate([{"kind": "uart.absent", "text": "panic"}, {"kind": "trace.absent", "address": 16},
                       {"kind": "fault.none"}, {"kind": "rtos.task", "task": "x"}])
    info, _ = make(tmp_path, uart=None, checks=checks, requested={"uart": True, "trace": True},
                   reasons={"trace": "not-granted"})
    results = info.manifest["assertions"]["results"]
    assert [r["status"] for r in results] == ["skip"] * 4
    assert "no UART output" in results[0]["detail"]
    assert "not granted on this computer" in results[1]["detail"]
    assert "no GDB stop" in results[2]["detail"]
    assert "unknown assertion kind" in results[3]["detail"]
    assert info.verdict == "skip"


@posix_only
def test_several_uarts_need_a_name(tmp_path):
    checks = validate([{"kind": "uart.contains", "text": "ok"}, {"kind": "uart.contains", "uart": "usart2",
                                                                 "text": "ok"}])
    info, _ = make(tmp_path, uart=b"no", second_uart=b"ok", checks=checks)
    results = info.manifest["assertions"]["results"]
    assert results[0]["status"] == "skip" and "name one" in results[0]["detail"]
    assert results[1]["status"] == "pass"


@posix_only
def test_trace_assertions_on_complete_and_unflushed_traces(tmp_path):
    checks = validate([{"kind": "trace.reaches", "address": 0x104}, {"kind": "trace.reaches", "address": 0x300},
                       {"kind": "trace.absent", "address": 0x300}, {"kind": "trace.absent", "address": 0x200}])
    full, _ = make(tmp_path / "full", checks=checks, trace=trace_bytes([0x100, 0x104, 0x200]))
    assert statuses(full) == ["pass", "fail", "pass", "fail"]
    unflushed, record_id = make(tmp_path / "unflushed", checks=checks, trace=trace_bytes([0x100, 0x104, 0x200]),
                                flushed=False)
    assert statuses(unflushed) == ["pass", "skip", "skip", "fail"]
    assert unflushed.manifest["assertions"]["results"][1]["observed"]["bound"] == "lower"
    assert offline(tmp_path / "unflushed", record_id).reproduced is True
    cut, _ = make(tmp_path / "cut", checks=checks, trace=trace_bytes([0x100, 0x104, 0x200])[:-2])
    assert statuses(cut) == ["pass", "skip", "skip", "skip"]


@posix_only
def test_an_unresolved_symbol_is_skip(tmp_path):
    checks = resolve(validate([{"kind": "trace.reaches", "symbol": "main"}]), None)
    info, _ = make(tmp_path, checks=checks, trace=trace_bytes([0x100]))
    assert statuses(info) == ["skip"] and "could not be read" in info.manifest["assertions"]["results"][0]["detail"]


@posix_only
def test_fault_none_reads_the_gdb_stops(tmp_path):
    checks = validate([{"kind": "fault.none"}])
    healthy = [{"seq": 0, "reason": "breakpoint-hit", "function": "main"},
               {"seq": 1, "reason": "signal-received", "function": "delay"}]
    info, _ = make(tmp_path / "ok", checks=checks, stops=healthy)
    assert statuses(info) == ["pass"]
    faulted = [*healthy, {"seq": 2, "reason": "signal-received", "function": "HardFault_Handler"}]
    info, _ = make(tmp_path / "fault", checks=checks, stops=faulted)
    assert statuses(info) == ["fail"] and "HardFault_Handler" in info.manifest["assertions"]["results"][0]["detail"]
    info, _ = make(tmp_path / "none", checks=checks, stops=[])
    assert statuses(info) == ["skip"]


@posix_only
def test_an_observation_document_too_large_is_listed_incomplete_and_empty(tmp_path):
    with RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(Caps(artifact=64 * KiB, record=1024 * KiB, project=8192 * KiB), 1, {"target": "t"})
        assert active.add_document(assertions.OBSERVATIONS_KIND, b"x" * 100, 10) is False
        info = active.finalize("ran-to-limit", checks=validate([{"kind": "fault.none"}]))
        assert store.check(info.record_id).ok
    document = next(a for a in info.manifest["artifacts"] if a["kind"] == assertions.OBSERVATIONS_KIND)
    assert document["complete"] is False and document["stored_bytes"] == 0 and document["dropped_bytes"] == 100
    assert "chunks" not in document and "flush_confirmed" not in document
    assert statuses(info) == ["skip"]


# ----------------------------------------------- verdicts and the manifest
@posix_only
@pytest.mark.parametrize("outcome, verdict", [("ran-to-limit", "pass"), ("engine-crashed", "fail"),
                                              ("timed-out", "warn"), ("capture-limit", "warn")])
def test_the_run_outcome_limits_the_assertion_verdict(tmp_path, outcome, verdict):
    info, _ = make(tmp_path, uart=b"ready", checks=validate([{"kind": "uart.contains", "text": "ready"}]),
                   outcome=outcome)
    assert info.verdict == verdict and info.manifest["complete"] is True


@posix_only
def test_a_record_without_assertions_stays_not_evaluated(tmp_path):
    info, record_id = make(tmp_path, uart=b"ready")
    assert info.verdict == "not-evaluated" and "assertions" not in info.manifest
    evaluation = offline(tmp_path, record_id)
    assert evaluation.results == [] and evaluation.reproduced is None


@posix_only
def test_offline_results_reproduce_and_project_definitions_can_be_evaluated(tmp_path):
    checks = validate([{"kind": "uart.contains", "text": "ready"}, {"kind": "trace.reaches", "address": 0x104}])
    info, record_id = make(tmp_path, uart=UART, checks=checks, trace=trace_bytes([0x100, 0x104]))
    evaluation = offline(tmp_path, record_id)
    assert evaluation.source == "record" and evaluation.reproduced is True and evaluation.verdict == "pass"
    assert evaluation.results == info.manifest["assertions"]["results"]
    other = offline(tmp_path, record_id, validate([{"kind": "uart.absent", "text": "ready"}]))
    assert other.source == "project" and other.verdict == "fail" and other.reproduced is None


@posix_only
def test_a_changed_stored_result_is_a_reproduction_mismatch(tmp_path):
    info, record_id = make(tmp_path, uart=UART, checks=validate([{"kind": "uart.contains", "text": "ready"}]))
    path = os.path.join(str(tmp_path), ".forgem", "sessions", record_id, records.MANIFEST)
    with open(path, encoding="utf-8") as stream:
        manifest = json.load(stream)
    manifest["assertions"]["results"][0]["status"] = "fail"
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(manifest, stream)
    assert offline(tmp_path, record_id).reproduced is False


@pytest.mark.parametrize("block, words", [
    ([], "format-1"), ({"format": 2}, "format-1"),
    ({"format": 1, "definitions": "x", "results": []}, "list of objects"),
    ({"format": 1, "definitions": [{}], "results": []}, "one result per definition"),
    ({"format": 1, "definitions": [{}], "results": [{"index": 0, "status": "maybe"}]}, "not a valid result"),
    ({"format": 1, "definitions": [{}], "results": [{"index": 3, "status": "pass"}]}, "not a valid result"),
])
def test_a_malformed_assertions_block_is_a_manifest_problem(block, words):
    problems = assertions.validate_block(block)
    assert problems and words in problems[0]


def test_evaluation_uses_only_the_given_reader():
    manifest = {"artifacts": [{"id": "uart-usart1", "kind": "uart", "complete": True,
                               "files": [{"path": "uart-usart1.bin"}, {"path": "uart-usart1.idx"}]}]}
    seen = []

    def read(path, limit):
        seen.append(path)
        raise OSError("refused")

    results = evaluate(validate([{"kind": "uart.contains", "text": "a"}, {"kind": "uart.absent", "text": "b"}]),
                       manifest, read)
    assert [r["status"] for r in results] == ["skip", "skip"] and seen == ["uart-usart1.bin"]
    assert "could not be read" in results[0]["detail"]
