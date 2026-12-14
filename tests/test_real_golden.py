"""Golden end-to-end runs with assertions (ADR 0011, Phase 03 M3.5; VS-01 AC7/AC8, QAC6/QAC8/QAC9).

Real Arm GCC builds test-authored, deterministic firmware.  Real Renode 1.17.1 (STM32F103) and
real QEMU (netduino2) run it with recording on.  The recorder evaluates the target's assertions
from the finalized files.  ``forgem records check`` must then give the same results offline.

The Renode trace is also read with Renode's own test-only reader, to cross-check ForgeM's trace
reader.  The firmware is test-only evidence, not a shipped template.  These tests skip unless
the pinned engines, Arm GCC and GDB are installed (see :mod:`test_real_simulation`).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest
from test_real_records import QEMU_NETDUINO2, RENODE_F103
from test_real_simulation import RENODE, needs_qemu, needs_renode, toolchain, write_main

from forgem import cli
from forgem.core import assertions, checker, records, redact
from forgem.core.templates import create_project
from forgem.core.workspace import RecordOverrides

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="the golden real-engine runs are pinned to the hosted Linux job")

GOLDEN_BODY = r"""
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))

static void put(char c) { while (!(USART_SR & (1u << 7))) { } USART_DR = (uint32_t)c; }
static void say(const char *s) { while (*s) put(*s++); }

volatile uint32_t g_ticks;

__attribute__((noinline)) void forgem_marker(void) { g_ticks += 100; }
__attribute__((noinline)) void forgem_never_called(void) { g_ticks = 0xdead; }
volatile uint32_t g_never;   /* always 0: forgem_never_called stays linked but never runs */

int main(void)
{
    SETUP();
    say("boot\nready\n");
    for (int i = 0; i < 3; i++) { say("tick\n"); g_ticks++; }
    forgem_marker();
    if (g_never) forgem_never_called();
    say("done\n");
    for (;;) { __asm__ volatile("wfi"); }
}
"""

FAULTING_BODY = r"""
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
static void put(char c) { while (!(USART_SR & (1u << 7))) { } USART_DR = (uint32_t)c; }
int main(void)
{
    SETUP();
    for (const char *s = "ready\n"; *s; s++) put(*s);
    __asm volatile ("udf #0");   /* UsageFault -> HardFault on every Cortex-M */
    for (;;) { }
}
"""

UART_ASSERTIONS = [
    {"kind": "uart.contains", "uart": "usart1", "text": "ready"},
    {"kind": "uart.count", "uart": "usart1", "text": "tick\n", "op": "==", "count": 3},
    {"kind": "uart.absent", "uart": "usart1", "text": "panic"},
    {"kind": "fault.none"},
]
TRACE_ASSERTIONS = [
    {"kind": "trace.reaches", "symbol": "forgem_marker"},
    {"kind": "trace.absent", "symbol": "forgem_never_called"},
]


def golden_run(tmp_path, engine, body, definitions, grants=(), trace=False, expressions=()):
    project = create_project(str(tmp_path / "golden"), "golden", "STM32F103C8", with_release=False)
    registers = RENODE_F103 if engine == "renode" else QEMU_NETDUINO2
    write_main(project, registers + body)
    target = project.target()
    target.record.assertions = definitions
    target.record.trace = trace
    target.record.gdb_expressions = list(expressions)
    project.save()
    messages = []
    report = checker.check_project(project.path, toolchain(renode=engine == "renode", qemu=engine == "qemu"),
                                   str(tmp_path / "work"), emit=lambda kind, text: messages.append((kind, text)),
                                   simulate=True, run_ms=400, engine=engine,
                                   record=RecordOverrides(record=True, capture=frozenset(grants)))
    result = report.targets[0]
    assert result.record_id, checker.render_text([report])
    with records.RecordStore(project.directory) as store:
        info = store.info(result.record_id)
        assert store.check(result.record_id).ok
    folder = Path(project.directory) / ".forgem" / "sessions" / result.record_id
    built = sorted((tmp_path / "work").rglob("*.elf"))
    assert built, "the check built no ELF"
    ran = info.manifest["build"]["elf_sha256"]
    assert ran in {hashlib.sha256(path.read_bytes()).hexdigest() for path in built}, "AC1/QAC2: ELF SHA-256 recorded"
    launch = info.manifest["engine"]["launch"]
    assert set(launch) <= set(redact.LAUNCH_KEYS), launch
    assert launch["engine"] == engine
    if engine == "qemu":
        assert launch["board"] == "netduino2", launch
    assert str(tmp_path) not in json.dumps(info.manifest), "no host path is stored"
    return project, result, info, folder, messages, report


def by_kind(info):
    return {(r["kind"], r["index"]): r for r in info.manifest["assertions"]["results"]}


def offline_check(project, record_id, capsys):
    capsys.readouterr()
    code = cli.main(["records", "check", project.path, record_id, "--json"])
    body = json.loads(capsys.readouterr().out)
    return code, body


@needs_renode
def test_golden_renode_run_passes_uart_trace_and_fault_assertions(tmp_path, capsys):
    project, result, info, folder, messages, report = golden_run(
        tmp_path, "renode", GOLDEN_BODY, UART_ASSERTIONS + TRACE_ASSERTIONS, grants=("trace", "gdb-values"),
        trace=True, expressions=("g_ticks",))
    results = info.manifest["assertions"]["results"]
    assert [r["status"] for r in results] == ["pass"] * 6, json.dumps(results, indent=1)
    assert results[1]["observed"] == {"count": 3, "bound": "exact"}
    definitions = info.manifest["assertions"]["definitions"]
    assert definitions[4]["symbol"] == "forgem_marker" and definitions[4]["address"].startswith("0x08")
    assert info.verdict == "pass" and info.run_outcome == "ran-to-limit", info.manifest
    checks = {c.name: c for c in result.checks}
    assert checks["Assertion: execution reaches forgem_marker"].status == checker.PASS, checker.render_text([report])
    assert any(kind == "notice" and "values of g_ticks" in text for kind, text in messages)

    observations = json.loads((folder / assertions.OBSERVATIONS_FILE).read_text())
    assert observations["values_recorded"] is True and observations["expressions"] == ["g_ticks"]
    assert observations["stops"][0]["function"] == "main" and observations["stops"][0]["file"] == "main.c"
    assert observations["stops"][-1]["values"]["g_ticks"] == "103"
    assert all(set(stop) <= {"seq", "t_ns", "reason", "function", "file", "line", "values"}
               for stop in observations["stops"])

    reader = Path(os.path.realpath(RENODE)).parent / "tools" / "execution_tracer"
    pytest.importorskip("elftools", reason="the official Renode trace reader's test dependency is absent")
    sys.path.insert(0, str(reader))
    try:
        from execution_tracer.execution_tracer_reader import read_file
        data = (folder / "execution-trace.trace").read_bytes()
        with (folder / "execution-trace.trace").open("rb") as stream:
            official = [int.from_bytes(entry.pc, "little") for entry in
                        read_file(stream, disassemble=False, llvm_disas_path=None)]
    finally:
        sys.path.remove(str(reader))
    marker = int(definitions[4]["address"], 16)
    never = int(definitions[5]["address"], 16)
    scan = assertions.scan_trace(data, {marker, never, *official[:64]})
    assert scan.instructions == len(official) and not scan.partial_bytes and not scan.problem
    assert marker in official and never not in official
    assert scan.found == {marker, *official[:64]}

    code, body = offline_check(project, result.record_id, capsys)
    assert code == 0 and body["assertions"]["reproduced"] is True and body["assertions"]["verdict"] == "pass"
    assert body["assertions"]["results"] == results


@needs_renode
def test_golden_renode_fault_is_a_failed_assertion_and_reproduces_offline(tmp_path, capsys):
    project, result, info, _folder, _messages, _report = golden_run(
        tmp_path, "renode", FAULTING_BODY, [UART_ASSERTIONS[0], {"kind": "fault.none"}])
    statuses = [r["status"] for r in info.manifest["assertions"]["results"]]
    assert statuses == ["pass", "fail"], info.manifest["assertions"]
    assert info.verdict == "fail" and info.manifest["complete"] is True
    observations = json.loads((_folder / assertions.OBSERVATIONS_FILE).read_text())
    assert observations["values_recorded"] is False
    assert all("values" not in stop for stop in observations["stops"])
    code, body = offline_check(project, result.record_id, capsys)
    assert code == 1 and body["assertions"]["reproduced"] is True and body["assertions"]["verdict"] == "fail"


@needs_renode
def test_without_the_gdb_values_grant_no_value_is_kept(tmp_path):
    _project, _result, info, folder, messages, _report = golden_run(
        tmp_path, "renode", GOLDEN_BODY, [UART_ASSERTIONS[0]], expressions=("g_ticks",))
    assert info.manifest["capture_reasons"]["gdb-values"] == "not-granted"
    observations = json.loads((folder / assertions.OBSERVATIONS_FILE).read_text())
    assert observations["values_recorded"] is False and observations["expressions"] == []
    assert "g_ticks" not in (folder / assertions.OBSERVATIONS_FILE).read_text()
    assert not any("values of" in text for _kind, text in messages)


@needs_qemu
def test_golden_qemu_run_passes_uart_and_fault_and_marks_trace_unavailable(tmp_path, capsys):
    single = [{key: value for key, value in item.items() if key != "uart"} for item in UART_ASSERTIONS]
    project, result, info, folder, _messages, report = golden_run(
        tmp_path, "qemu", GOLDEN_BODY, single + TRACE_ASSERTIONS[:1], grants=("trace",), trace=True)
    assert [a["id"] for a in info.manifest["artifacts"] if a["kind"] == "uart"] == ["uart-serial0"]
    results = info.manifest["assertions"]["results"]
    assert [r["status"] for r in results] == ["pass", "pass", "pass", "pass", "skip"], json.dumps(results, indent=1)
    assert "this engine cannot capture it" in results[4]["detail"]
    assert info.manifest["capture_reasons"]["trace"] == "unsupported"
    assert info.manifest["engine"]["kind"] == "qemu"
    assert not any(a["kind"] == "execution-trace" for a in info.manifest["artifacts"])
    assert info.verdict == "skip", checker.render_text([report])
    code, body = offline_check(project, result.record_id, capsys)
    assert code == 0 and body["assertions"]["reproduced"] is True
    assert body["assertions"]["results"] == results
