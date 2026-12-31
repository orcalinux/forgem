"""Session records made by real simulators (ADR 0011, Phase 03 M3.1).

Real GCC builds firmware that writes a known byte sequence to a serial port; the real Renode
(STM32F103, USART1) and the real QEMU (netduino2, USART1) run it with recording on, and the
record must hold exactly those bytes: every value 0x00-0xFF, invalid UTF-8, NUL runs and a
repeated pattern.  A firmware that never stops writing must end in a truncated record whose
dropped bytes are counted, never in a record that claims to be complete.

The firmware here is test-authored, deterministic evidence, not a shipped template.  Skipped
unless Renode/QEMU, Arm GCC and GDB are installed (as :mod:`test_real_simulation`).
"""

from __future__ import annotations

import glob
import os
import sys
import tempfile

import pytest
from test_real_simulation import QEMU, RENODE, needs_qemu, needs_renode, toolchain, write_main

from forgem.core import checker, records
from forgem.core.templates import create_project
from forgem.core.uartstore import read_uart
from forgem.core.workspace import RecordOverrides, RecordingPermissions, save_recording_permissions

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux") and sys.platform != "darwin",
                                reason="session recording is disabled on Windows (ADR 0011, fails closed)")

#: the bytes every firmware below sends, in order
EXPECTED = (bytes(range(256)) + b"\xc3\x28\xa0\xa1\xe2\x28\xa1\xf0\x90\x28\xbc\xff\xfe"
            + b"\x00" * 16 + b"ForgeM\x00" * 37 + b"\r\nEND\n")

_BODY = r"""
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))

static void put(uint8_t c) { while (!(USART_SR & (1u << 7))) { } USART_DR = (uint32_t)c; }

static const uint8_t tail[] = {0xc3, 0x28, 0xa0, 0xa1, 0xe2, 0x28, 0xa1, 0xf0, 0x90, 0x28, 0xbc, 0xff, 0xfe};
volatile uint32_t g_sent;

int main(void)
{
    SETUP();
    do {
        for (uint32_t i = 0; i < 256; i++) { put((uint8_t)i); g_sent++; }
        for (uint32_t i = 0; i < sizeof tail; i++) { put(tail[i]); g_sent++; }
        for (uint32_t i = 0; i < 16; i++) { put(0); g_sent++; }
        for (uint32_t r = 0; r < 37; r++)
            for (const char *s = "ForgeM"; ; s++) { put((uint8_t)*s); g_sent++; if (!*s) break; }
        for (const char *s = "\r\nEND\n"; *s; s++) { put((uint8_t)*s); g_sent++; }
    } while (FOREVER);
    for (;;) { }
}
"""

RENODE_F103 = r"""
#define RCC_APB2ENR REG(0x40021018u)
#define USART_SR    REG(0x40013800u)
#define USART_DR    REG(0x40013804u)
#define USART_BRR   REG(0x40013808u)
#define USART_CR1   REG(0x4001380Cu)
#define SETUP() do { RCC_APB2ENR |= (1u << 14) | (1u << 2); USART_BRR = 0x341; \
                     USART_CR1 = (1u << 13) | (1u << 3); } while (0)
"""

QEMU_NETDUINO2 = r"""
#define USART_SR    REG(0x40011000u)
#define USART_DR    REG(0x40011004u)
#define USART_CR1   REG(0x4001100Cu)
#define SETUP() do { USART_CR1 = (1u << 13) | (1u << 3); } while (0)
"""


def firmware(registers: str, forever: bool) -> str:
    return f"#define FOREVER {1 if forever else 0}\n" + registers + _BODY


def recorded_run(tmp_path, registers, engine, forever=False, run_ms=1200, caps=None):
    project = create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)
    write_main(project, firmware(registers, forever))
    if caps:
        save_recording_permissions(project, RecordingPermissions(recording=True, caps=caps))
    tc = toolchain(renode=engine == "renode", qemu=engine == "qemu")
    report = checker.check_project(project.path, tc, str(tmp_path / "work"), simulate=True, run_ms=run_ms,
                                   engine=engine, record=None if caps else RecordOverrides(record=True))
    target = report.targets[0]
    checks = {c.name: c for c in target.checks}
    assert getattr(target, "record_id", ""), checker.render_text([report])
    return project, target.record_id, checks, report


def stored(project, record_id):
    with records.RecordStore(project.directory) as store:
        info = store.info(record_id)
        integrity = store.check(record_id)
        assert store.sessions is not None
        with store.sessions.child(record_id) as folder:
            data = folder.read("uart-usart1.bin" if "uart-usart1" in folder.names() else
                               next(n for n in folder.names() if n.startswith("uart-") and n.endswith(".bin")), 1 << 30)
            idx_name = next(n for n in folder.names() if n.startswith("uart-") and n.endswith(".idx"))
            index = folder.read(idx_name, 1 << 30)
    return info, integrity, data, read_uart(data, index)


def _assert_exact(project, record_id, checks, report, expected_backend):
    info, integrity, data, uart = stored(project, record_id)
    assert integrity.ok, integrity.to_dict()
    assert info.state == "finalized" and info.manifest["complete"] is True
    assert info.manifest["engine"]["kind"] == expected_backend if isinstance(info.manifest.get("engine"), dict) \
        else True
    assert data == EXPECTED, (len(data), data[:64])
    assert uart.unindexed_tail_bytes == 0
    assert b"".join(data[c.offset:c.offset + c.length] for c in uart.chunks) == EXPECTED
    offsets = [c.offset for c in uart.chunks]
    assert offsets[0] == 0 and all(a.offset + a.length == b.offset for a, b in zip(uart.chunks, uart.chunks[1:]))
    artifact = next(a for a in info.manifest["artifacts"] if a["kind"] == "uart")
    assert artifact["clock"] == "host-monotonic" and artifact["complete"] is True
    assert artifact["dropped_bytes"] == 0
    assert info.verdict == "not-evaluated"
    assert checks["Session record"].status == checker.PASS, checker.render_text([report])
    from event_import_checks import verify_binary_import
    with records.RecordStore(project.directory) as store:
        verify_binary_import(store, info, artifact, EXPECTED)


@needs_renode
def test_renode_record_keeps_every_uart_byte(tmp_path):
    project, record_id, checks, report = recorded_run(tmp_path, RENODE_F103, "renode")
    _assert_exact(project, record_id, checks, report, "renode")


@needs_qemu
def test_qemu_record_keeps_every_uart_byte(tmp_path):
    project, record_id, checks, report = recorded_run(tmp_path, QEMU_NETDUINO2, "qemu")
    _assert_exact(project, record_id, checks, report, "qemu")


@pytest.mark.parametrize("engine", [pytest.param("renode", marks=needs_renode), pytest.param("qemu", marks=needs_qemu)])
def test_output_beyond_the_cap_is_truncated_and_counted(tmp_path, engine):
    """A firmware that never stops writing: the run stops at the staging ceiling, the record
    keeps a prefix of the exact stream, says it is truncated and counts what it dropped."""
    registers = RENODE_F103 if engine == "renode" else QEMU_NETDUINO2
    caps = {"artifact": 64 * 1024, "record": 256 * 1024, "project": 1024 * 1024}
    project, record_id, checks, report = recorded_run(tmp_path, registers, engine, forever=True, run_ms=4000,
                                                      caps=caps)
    info, integrity, data, uart = stored(project, record_id)
    assert integrity.ok, integrity.to_dict()
    artifact = next(a for a in info.manifest["artifacts"] if a["kind"] == "uart")
    assert artifact["complete"] is False and info.truncated
    assert info.run_outcome == "capture-limit"
    assert artifact["staged_bytes"] >= records.Caps.from_dict(caps)[0].staging_ceiling
    assert artifact["dropped_bytes"] and artifact["dropped_bytes"] > 0
    assert 0 < len(data) <= caps["artifact"]
    stream = EXPECTED * (len(data) // len(EXPECTED) + 2)
    assert data == stream[:len(data)], "the kept bytes are not an exact prefix of the stream"
    assert checks["Session record"].status == checker.WARN, checker.render_text([report])


@needs_renode
def test_a_recorded_run_leaves_no_engine_work_folder(tmp_path):
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "forgem-renode-*")))
    recorded_run(tmp_path, RENODE_F103, "renode")
    assert set(glob.glob(os.path.join(tempfile.gettempdir(), "forgem-renode-*"))) == before


SEMIHOSTING = "#include <stdint.h>\n#define REG(a) (*(volatile uint32_t *)(a))\n" + QEMU_NETDUINO2 + r"""
static void semihost(uint32_t op, const void *arg)
{
    register uint32_t r0 __asm__("r0") = op;
    register const void *r1 __asm__("r1") = arg;
    __asm__ volatile("bkpt 0xAB" : "+r"(r0) : "r"(r1) : "memory");
}

static void uart(const char *s) { while (*s) { while (!(USART_SR & (1u << 7))) { } USART_DR = (uint8_t)*s++; } }
static const uint8_t raw[] = {0x00, 0x80, 0xff, 0xc3, 0x28, 0x0a};

int main(void)
{
    SETUP();
    uart("uart only\n");
    semihost(0x04, "semihosting only\n");                /* SYS_WRITE0 */
    for (uint32_t i = 0; i < sizeof raw; i++) semihost(0x03, &raw[i]);   /* SYS_WRITEC */
    uart("uart again\n");
    for (;;) { }
}
"""


@needs_qemu
@pytest.mark.parametrize("granted", [True, False])
def test_qemu_semihosting_is_kept_apart_from_uart_and_diagnostics(tmp_path, granted):
    """Semihosting goes to its own chardev: the semihosting artifact holds exactly what the
    program wrote through SYS_WRITE0/SYS_WRITEC (NUL and invalid UTF-8 included), the UART
    artifact exactly what it wrote to USART1, and neither holds anything of the other or of
    QEMU's own messages.  Without the grant there is no semihosting artifact at all."""
    project = create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)
    with open(project.abspath("src/main.c"), "w", encoding="utf-8") as fh:
        fh.write(SEMIHOSTING)
    project.targets[0].record.semihosting = True
    project.save()
    tc = toolchain(renode=False, qemu=True)
    capture = frozenset({"semihosting"}) if granted else frozenset()
    report = checker.check_project(project.path, tc, str(tmp_path / "work"), simulate=True, run_ms=1200,
                                   engine="qemu", record=RecordOverrides(record=True, capture=capture))
    target = report.targets[0]
    assert target.record_id, checker.render_text([report])
    with records.RecordStore(project.directory) as store:
        info = store.info(target.record_id)
        assert store.check(target.record_id).ok
        assert store.sessions is not None
        with store.sessions.child(target.record_id) as folder:
            files = {name: folder.read(name, 1 << 20) for name in folder.names() if name.endswith(".bin")}
    uart = [data for name, data in files.items() if name.startswith("uart-")]
    semi = [data for name, data in files.items() if name.startswith("semihosting-")]
    assert uart == [b"uart only\nuart again\n"]
    capture_state = info.manifest
    if granted:
        assert semi == [b"semihosting only\n\x00\x80\xff\xc3\x28\x0a"]
        assert capture_state["effective"]["semihosting"] is True
        kinds = {a["kind"]: a for a in info.manifest["artifacts"]}
        assert kinds["semihosting-bytes"]["clock"] == "host-monotonic" and kinds["semihosting-bytes"]["complete"]
        from event_import_checks import verify_binary_import
        with records.RecordStore(project.directory) as store:
            verify_binary_import(store, info, kinds["semihosting-bytes"], semi[0])
            verify_binary_import(store, info, kinds["uart"], uart[0])
    else:
        assert semi == []
        assert capture_state["effective"]["semihosting"] is False
        assert capture_state["capture_reasons"]["semihosting"] == "not-granted"
