"""Real code in the real simulators (Renode / QEMU) with the real GCC and GDB.

Skipped unless the tools are there. They are looked for in, in order:
``$FORGEM_TEST_RENODE`` / ``$FORGEM_TEST_QEMU`` / ``$FORGEM_TEST_PACKS`` (a
folder holding ``ARM/CMSIS-FreeRTOS/<version>``), ForgeM's own tool and pack
folders under ``~/.config/forgem`` (``forgem tools install``, ``forgem packs
install``) and the PATH.

The programs are written for these tests:

* the FreeRTOS example on STM32F103 (Renode), STM32F407 (Renode) and nRF52832
  (QEMU and Renode): every task must be in its expected state;
* a UART "hello" and a GPIO blinker for the simulated STM32F103 - its USART1
  and GPIOC registers are modelled by Renode;
* a program that faults on purpose and one that fails an assert - the checker
  must say so;
* a GUI debug session in the simulator that halts and reads the RTOS view.
"""

from __future__ import annotations

import glob
import os
import shutil
import time

import pytest

from forgem.core import builder, checker
from forgem.core.settings import Settings
from forgem.core.templates import create_project
from forgem.core.toolchain import detect

_HOME_CFG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                         "forgem")


def _first(*candidates: str) -> str:
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return ""


def _complete_renode(exe: str) -> bool:
    from forgem.core.simulator import renode_complete
    return bool(exe) and renode_complete(os.path.dirname(os.path.realpath(exe)))


RENODE = _first(*[c for c in [os.environ.get("FORGEM_TEST_RENODE", ""),
                              *sorted(glob.glob(os.path.join(_HOME_CFG, "tools", "renode", "*", "renode")),
                                      reverse=True),
                              shutil.which("renode") or ""] if _complete_renode(c)])
QEMU = _first(os.environ.get("FORGEM_TEST_QEMU", ""),
              *sorted(glob.glob(os.path.join(_HOME_CFG, "tools", "qemu-arm", "*", "bin", "qemu-system-arm")),
                      reverse=True),
              shutil.which("qemu-system-arm") or "")
PACKS = os.environ.get("FORGEM_TEST_PACKS") or os.path.join(_HOME_CFG, "packs")
HAS_FREERTOS = bool(glob.glob(os.path.join(PACKS, "ARM", "CMSIS-FreeRTOS", "*", "Source", "tasks.c")))
BASE_TC = detect(Settings())
HAS_GCC_GDB = BASE_TC.can_build and bool(BASE_TC.gdb)

needs_renode = pytest.mark.skipif(not (RENODE and HAS_GCC_GDB), reason="Renode, Arm GCC or GDB not installed")
needs_qemu = pytest.mark.skipif(not (QEMU and HAS_GCC_GDB), reason="QEMU, Arm GCC or GDB not installed")
needs_rtos = pytest.mark.skipif(not HAS_FREERTOS, reason="ARM.CMSIS-FreeRTOS pack not installed")


@pytest.fixture
def packs(isolated_config):
    """Make the installed packs visible inside the test's private config folder."""
    if os.path.isdir(PACKS):
        os.symlink(PACKS, isolated_config / "packs")
    return isolated_config


def toolchain(renode=True, qemu=True):
    return detect(Settings(renode_path=RENODE if renode else "/nonexistent", qemu_path=QEMU if qemu else "/nonexistent"))


def statuses(rep):
    return {c.name: c for t in rep.targets for c in t.checks}


def run_check(project, tc, tmp_path, run_ms=1500):
    rep = checker.check_project(project.path, tc, str(tmp_path / "work"), simulate=True, run_ms=run_ms)
    return rep, statuses(rep)


def write_main(project, text):
    with open(project.abspath("src/main.c"), "w", encoding="utf-8") as fh:
        fh.write(text)


# ------------------------------------------------------------ FreeRTOS
EXPECTED = {"IDLE": "Running", "Tmr Svc": "Blocked", "Consumer": "Blocked", "Producer": "Blocked",
            "Blink": "Blocked", "Sleeper": "Suspended"}


def _check_rtos(c):
    assert c["Reaches main()"].status == "pass", c["Reaches main()"].detail
    assert c["Runs without faults"].status == "pass", c["Runs without faults"].detail
    rt = c["FreeRTOS"]
    assert rt.status == "pass", rt.detail
    for name, state in EXPECTED.items():
        assert f"{name}:{state}" in rt.detail or (name in ("IDLE", "Blink", "Producer", "Consumer")
                                                 and f"{name}:" in rt.detail), (name, rt.detail)
    assert "Sleeper:Suspended" in rt.detail and "Tmr Svc:Blocked" in rt.detail
    assert any(f"Consumer:{state}" in rt.detail for state in ("Blocked", "Ready", "Running")), rt.detail


@needs_renode
@needs_rtos
@pytest.mark.parametrize("device", ["STM32F103C8", "STM32F407VG", "nRF52832"])
def test_freertos_example_on_renode(tmp_path, packs, device):
    p = create_project(str(tmp_path / "p"), "rtos", device, example="freertos", with_release=False)
    rep, c = run_check(p, toolchain(qemu=False), tmp_path)
    assert c["Reaches main()"].detail.startswith("on renode:")
    _check_rtos(c)


@needs_qemu
@needs_rtos
@pytest.mark.parametrize("device", ["STM32F103C8", "nRF52832"])
def test_freertos_example_on_qemu(tmp_path, packs, device):
    p = create_project(str(tmp_path / "p"), "rtos", device, example="freertos", with_release=False)
    rep, c = run_check(p, toolchain(renode=False), tmp_path)
    assert "netduino2" in c["Reaches main()"].detail or "mps2-an386" in c["Reaches main()"].detail
    _check_rtos(c)


# -------------------------------------------------- STM32F103 peripherals
UART_HELLO = r"""
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_APB2ENR REG(0x40021018u)
#define USART1_SR   REG(0x40013800u)
#define USART1_DR   REG(0x40013804u)
#define USART1_BRR  REG(0x40013808u)
#define USART1_CR1  REG(0x4001380Cu)

static void put(char c) { while (!(USART1_SR & (1u << 7))) { } USART1_DR = (uint32_t)c; }

volatile uint32_t g_sent;

int main(void)
{
    RCC_APB2ENR |= (1u << 14) | (1u << 2);   /* USART1 + GPIOA clocks */
    USART1_BRR = 0x341;                       /* 9600 baud at 8 MHz */
    USART1_CR1 = (1u << 13) | (1u << 3);      /* UE | TE */
    for (const char *s = "hello from ForgeM\n"; *s; s++) { put(*s); g_sent++; }
    for (;;) { }
}
"""

GPIO_BLINK = r"""
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define RCC_APB2ENR REG(0x40021018u)
#define GPIOC_CRH   REG(0x40011004u)
#define GPIOC_ODR   REG(0x4001100Cu)

volatile uint32_t g_toggles;

int main(void)
{
    RCC_APB2ENR |= (1u << 4);                          /* GPIOC clock */
    GPIOC_CRH = (GPIOC_CRH & ~(0xFu << 20)) | (0x2u << 20); /* PC13 push-pull output */
    for (;;) {
        GPIOC_ODR ^= (1u << 13);
        g_toggles++;
        for (volatile int i = 0; i < 20000; i++) { }
    }
}
"""


@needs_renode
def test_uart_hello_on_simulated_stm32f103(tmp_path):
    p = create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)
    write_main(p, UART_HELLO)
    rep, c = run_check(p, toolchain(qemu=False), tmp_path, run_ms=800)
    assert c["Reaches main()"].status == "pass"
    out = c.get("Serial output (usart1)")
    assert out is not None and "hello from ForgeM" in out.detail, checker.render_text([rep])
    assert "idling in an endless loop" in c["Runs without faults"].detail


@needs_renode
def test_gpio_blink_on_simulated_stm32f103(tmp_path):
    """Read the simulated GPIOC output register twice: the program really toggles PC13."""
    from forgem.core.simulator import plan_simulation
    from forgem.debug.gdb_controller import GdbProcess
    import re
    import subprocess

    p = create_project(str(tmp_path / "p"), "blink", "STM32F103C8", with_release=False)
    write_main(p, GPIO_BLINK)
    tc = toolchain(qemu=False)
    assert builder.build(p, tc, lambda k, t: None).success
    port = checker._free_port()
    plan = plan_simulation(p, p.target(), tc, port)
    proc = subprocess.Popen(plan.argv, cwd=plan.workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 60
        for line in proc.stdout:
            if re.search(plan.ready_pattern, line) or time.monotonic() > deadline:
                break
        with GdbProcess([tc.gdb, "--interpreter=mi2", "-nx", "-q", p.elf_path()]) as g:
            g.ctl.setup()
            assert not g.call(f"-target-select remote 127.0.0.1:{port}", 30).is_error
            seen = set()
            toggles = []
            for _ in range(4):
                g.ctl.exec_continue()
                time.sleep(0.4)
                g.ctl.exec_interrupt()
                g.wait_for_stop(20)
                odr = int(g.call('-data-evaluate-expression "*(unsigned int *)0x4001100C"').results["value"])
                seen.add(odr & (1 << 13))
                toggles.append(int(g.call('-data-evaluate-expression "g_toggles"').results["value"]))
            assert toggles == sorted(toggles) and toggles[-1] > toggles[0] > 0
            crh = int(g.call('-data-evaluate-expression "*(unsigned int *)0x40011004"').results["value"])
            assert (crh >> 20) & 0xF == 0x2      # the pin mode really landed in the GPIO model

            # The Logic Analyzer path: sample the pin and the counter while the CPU keeps running.
            from forgem.core.elfinfo import read_elf
            from forgem.debug import live
            elf = read_elf(p.elf_path())
            g.ctl.exec_continue()
            smp = live.Sampler(lambda: live.connect(*plan.live), rate_hz=400)
            smp.add(live.resolve_signal("0x4001100C.13", elf))
            smp.add(live.resolve_signal("g_toggles", elf))
            from forgem.core.events import Budget, Delivery
            subscription = smp.events.subscribe(capacity=Budget(10000, 16 << 20))
            smp.start()
            sample_deadline = time.monotonic() + 20
            while time.monotonic() < sample_deadline:
                _t, pin = smp.snapshot("0x4001100C.13")
                _t, count = smp.snapshot("g_toggles")
                if len(pin) > 50 and count and count[-1] > count[0]:
                    break
                time.sleep(0.25)
            smp.stop()
            assert not smp.error, smp.error
            _t, pin = smp.snapshot("0x4001100C.13")
            _t, count = smp.snapshot("g_toggles")
            assert len(pin) > 50 and set(pin) == {0.0, 1.0}
            assert count[-1] > count[0]
            events = [entry.item for entry in subscription.get_batch(10000, timeout=0)
                      if isinstance(entry, Delivery)]
            assert [event.payload["samples"][0][1] for event in events] == pin
            assert [event.payload["samples"][1][1] for event in events] == count
            print("real Renode Monitor sampled observations:", len(events), smp.accounting())
            smp.dispose()
    finally:
        proc.terminate()
        proc.wait(10)


COUNTER = r"""
#include <stdint.h>
volatile uint32_t g_count;
int main(void)
{
    for (;;) { g_count++; for (volatile int i = 0; i < 2000; i++) { } }
}
"""


@needs_qemu
def test_live_memory_through_real_qemu_qmp(tmp_path):
    """The Logic Analyzer's QEMU path: QMP reads a counter while the CPU runs (no GDB halt).

    The sampler opens a second QMP connection after the first is closed, as restarting
    acquisition does; QEMU serves one QMP client at a time, so a leaked descriptor blocks it.
    """
    from forgem.core.elfinfo import read_elf
    from forgem.core.simulator import plan_simulation
    from forgem.debug import live
    from forgem.debug.gdb_controller import GdbProcess
    import subprocess

    p = create_project(str(tmp_path / "p"), "count", "STM32F103C8", with_release=False)
    write_main(p, COUNTER)
    tc = toolchain(renode=False)
    assert builder.build(p, tc, lambda k, t: None).success
    port = checker._free_port()
    plan = plan_simulation(p, p.target(), tc, port)
    assert plan.backend == "qemu" and plan.live and plan.live[0] == "qemu"
    proc = subprocess.Popen(plan.argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.6)
        elf = read_elf(p.elf_path())
        with GdbProcess([tc.gdb, "--interpreter=mi2", "-nx", "-q", p.elf_path()]) as g:
            g.ctl.setup()
            assert not g.call(f"-target-select remote 127.0.0.1:{port}", 30).is_error
            mem = live.connect(*plan.live)
            try:
                sp = int.from_bytes(elf.read(elf.lma_of(elf.section(".isr_vector").addr), 4), "little")
                assert mem.read_u32(0x08000000) == sp       # the halted image is the built ELF
            finally:
                mem.close()
            g.ctl.exec_continue()
            smp = live.Sampler(lambda: live.connect(*plan.live), rate_hz=200)
            smp.add(live.resolve_signal("g_count", elf))
            from forgem.core.events import Delivery
            subscription = smp.events.subscribe()
            smp.start()
            time.sleep(1.0)
            smp.stop()
            assert not smp.error, smp.error
            _t, count = smp.snapshot("g_count")
            assert len(count) > 20 and count[-1] > count[0] > 0
            events = [item.item for item in subscription.get_batch(10000, timeout=0) if isinstance(item, Delivery)]
            assert [event.payload["samples"][0][1] for event in events] == count
            assert all(event.t is None and event.t_window[0] <= event.t_window[1] for event in events)
            print("real QMP sampled observations:", len(events), smp.accounting())
            smp.dispose()
    finally:
        proc.terminate()
        proc.wait(10)


# ------------------------------------------------------ failures found
FAULT = r"""
int main(void)
{
    __asm volatile ("udf #0");   /* undefined instruction: UsageFault -> HardFault on every Cortex-M */
    for (;;) { }
}
"""

UNMAPPED = r"""
#include <stdint.h>
int main(void)
{
    *(volatile uint32_t *)0x5FFF0000u = 1;   /* nothing lives there on an STM32F103 */
    for (;;) { }
}
"""

ASSERT = r"""
#define my_assert(x) do { if (!(x)) { for (;;) { } } } while (0)
volatile int g_value = 41;
int main(void)
{
    my_assert(g_value == 42);   /* fails on purpose */
    for (;;) { }
}
"""


def _sim_tc():
    return toolchain() if RENODE else toolchain(renode=False)


@pytest.mark.skipif(not ((RENODE or QEMU) and HAS_GCC_GDB), reason="no simulator, Arm GCC or GDB")
def test_fault_is_reported(tmp_path):
    p = create_project(str(tmp_path / "p"), "fault", "STM32F103C8", with_release=False)
    write_main(p, FAULT)
    rep, c = run_check(p, _sim_tc(), tmp_path, run_ms=600)
    assert c["Reaches main()"].status == "pass"
    run = c["Runs without faults"]
    assert run.status == "fail" and ("HardFault" in run.detail or "Default_Handler" in run.detail
                                     or "Fault" in run.detail), run.detail


@needs_renode
def test_access_to_missing_memory_is_reported(tmp_path):
    """Renode does not fault on such writes (it logs them); the checker turns the log into a warning."""
    p = create_project(str(tmp_path / "p"), "unmapped", "STM32F103C8", with_release=False)
    write_main(p, UNMAPPED)
    rep, c = run_check(p, toolchain(qemu=False), tmp_path, run_ms=600)
    mem = c.get("Memory accesses")
    assert mem is not None and mem.status == "warn" and "0x5FFF0000" in mem.detail.upper().replace("0X", "0x"), \
        checker.render_text([rep])


@pytest.mark.skipif(not ((RENODE or QEMU) and HAS_GCC_GDB), reason="no simulator, Arm GCC or GDB")
def test_failed_assert_is_reported(tmp_path):
    p = create_project(str(tmp_path / "p"), "assert", "STM32F103C8", with_release=False)
    write_main(p, ASSERT)
    rep, c = run_check(p, _sim_tc(), tmp_path, run_ms=600)
    run = c["Runs without faults"]
    assert run.status == "fail" and "failed check" in run.detail and "my_assert" in run.detail, run.detail


# --------------------------------------------------------- GUI session
@needs_rtos
@pytest.mark.skipif(not ((RENODE or QEMU) and HAS_GCC_GDB), reason="no simulator, Arm GCC or GDB")
def test_gui_debug_session_in_simulator_with_rtos_view(tmp_path, packs):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from forgem.ui.debug_session import DebugSession
    from forgem.ui.debug_views import RtosView

    app = QApplication.instance() or QApplication([])
    p = create_project(str(tmp_path / "p"), "rtos", "STM32F103C8", example="freertos", with_release=False,
                       probe="simulator")
    tc = _sim_tc()
    assert builder.build(p, tc, lambda k, t: None).success
    s = DebugSession(p, p.target(), tc, Settings())
    view = RtosView()
    view.set_session(s)
    stops, msgs = [], []
    s.stopped.connect(stops.append)
    s.message.connect(lambda t, k: msgs.append(t))

    def spin(cond, secs):
        end = time.monotonic() + secs
        while not cond() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        return cond()

    try:
        def at_main():
            return any((st.get("frame") or {}).get("func") == "main" for st in stops)

        assert s.start([])
        # (simulators also report a stop at the reset handler when GDB connects)
        assert spin(at_main, 90), msgs
        assert spin(lambda: s.state == "stopped", 10)
        name_offsets = []
        s.ctl.evaluate("(int)&((TCB_t *)0)->pcTaskName", name_offsets.append)
        assert spin(lambda: bool(name_offsets), 10)
        assert not name_offsets[0].is_error, name_offsets[0].results
        name_offset = int(str(name_offsets[0].results["value"]).split()[0], 0)
        assert 0 <= name_offset <= 65536
        n = len(stops)
        s.run()
        assert spin(lambda: s.state == "running", 10)
        # Live graphs while it runs: values and the running task are read without stopping the CPU.
        from forgem.core.elfinfo import read_elf
        from forgem.debug import live
        elf = read_elf(p.elf_path())
        chan = s.live_channel()
        assert chan, "no live channel for the simulator"
        smp = live.Sampler(lambda: live.connect(*chan), rate_hz=300)
        smp.add(live.resolve_signal("g_consumed", elf))
        rt = live.RtosSampler(elf.symbols["pxCurrentTCB"].value, elf.symbols["xTickCount"].value,
                              name_offset=name_offset)
        smp.extra_reads.append(rt)
        from forgem.core.events import Budget, Delivery
        subscription = smp.events.subscribe(capacity=Budget(12000, 16 << 20))
        smp.start()
        # CPU share is statistical (tasks run for microseconds): sample until a task other than
        # IDLE has been caught running, rather than for a fixed time that a busy machine can miss.
        spin(lambda: len(rt.cpu_share()) >= 2 and len(smp.snapshot("g_consumed")[1]) > 50, 8)
        smp.stop()
        assert not smp.error, smp.error
        _t, consumed = smp.snapshot("g_consumed")
        assert len(consumed) > 50 and consumed[-1] > consumed[0]
        share = rt.cpu_share()
        assert "IDLE" in share and len(share) >= 2, share
        assert rt.switches > 0 and rt.tick_rate() > 0
        events = [entry.item for entry in subscription.get_batch(12000, timeout=0)
                  if isinstance(entry, Delivery)]
        task_events = [event for event in events if event.type == "rtos.current-task.sample"]
        tick_events = [event for event in events if event.type == "rtos.tick.sample"]
        task_values = [event.payload["tcb"] for event in task_events if event.payload["tcb"] is not None]
        assert task_values == [task for _, task in rt.sampled_data()[0]]
        assert len(tick_events) == len(task_events) == rt.accounting()["observed"]
        assert all(event.t is None and event.t_window is not None for event in task_events + tick_events)
        print("real RTOS task and tick observations:", len(task_events), len(tick_events), rt.accounting())
        smp.dispose()
        s.halt()
        assert spin(lambda: len(stops) > n and s.state == "stopped", 20)
        view.refresh()
        assert spin(lambda: view.snapshot is not None, 60)
        snap = view.snapshot
        assert snap.running and snap.tick > 0
        assert snap.task("Sleeper").state == "Suspended"
        # The halt lands at an arbitrary instruction. Consumer (priority 3) preempts Producer
        # (priority 2), so it is Blocked on the queue nearly always, but Ready between the
        # send that wakes it and the PendSV switch, or Running between two receives. The CLI
        # check of the same firmware (_check_rtos) accepts the same three states.
        assert snap.task("Consumer").state in ("Blocked", "Ready", "Running"), snap.task("Consumer").state
        assert view.tree.topLevelItemCount() == len(snap.tasks) >= 6
        assert view.tick_label.text().replace(",", "") == str(snap.tick)
    finally:
        s.stop()
    # stop() returns at once (ADR 0005); the session ends once GDB and the simulator are gone.
    assert spin(lambda: s.state == "ended", 30), msgs
    # Ending the session stops the simulator (and its process group) and deletes Renode's scripts.
    assert s.sim_plan is not None
    assert not (s.sim_plan.owns_workdir and os.path.exists(s.sim_plan.workdir))
    assert _engine_children() == []


STEPPED_COUNTER = r"""
#include <stdint.h>
volatile uint32_t g_count;
static void pause_a_little(void)
{
    for (volatile int i = 0; i < 2000; i++) { }
}
int main(void)
{
    for (;;) {
        g_count++;
        pause_a_little();
    }
}
"""


@pytest.mark.parametrize("engine", ["renode", "qemu"])
def test_gui_debug_session_restarts_and_stops_cleanly(tmp_path, engine):
    """ENG-01 with real engines: two debug sessions in a row, then a stop during startup.

    Each round sets a breakpoint, runs to it, reads a variable, runs once round
    the loop and reads it again. Then it stops and checks that the engine's
    process group, ports and work folder are gone.
    """
    if not HAS_GCC_GDB or not (RENODE if engine == "renode" else QEMU):
        pytest.skip(f"{engine}, Arm GCC or GDB not installed")
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from forgem.engines import ports
    from forgem.engines.contracts import Capability, LiveMemoryProvider
    from forgem.engines.debugger import MemoryAccess, VariableInspection
    from forgem.engines.session import SessionState
    from forgem.ui.debug_session import DebugSession

    app = QApplication.instance() or QApplication([])

    def spin(cond, secs):
        end = time.monotonic() + secs
        while not cond() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
        return cond()

    p = create_project(str(tmp_path / "p"), "restart", "STM32F103C8", with_release=False, probe="simulator")
    write_main(p, STEPPED_COUNTER)
    loop_line = next(i for i, text in enumerate(STEPPED_COUNTER.splitlines(), 1) if "pause_a_little();" in text)
    tc = toolchain(renode=engine == "renode", qemu=engine == "qemu")
    assert builder.build(p, tc, lambda k, t: None).success
    main_c = p.abspath("src/main.c")
    for round_no in range(2):
        s = DebugSession(p, p.target(), tc, Settings())
        stops, msgs = [], []
        s.stopped.connect(stops.append)
        s.message.connect(lambda t, k: msgs.append(t))
        try:
            assert s.start([(main_c, loop_line)])
            assert spin(lambda: s.state == "stopped" and any(
                (st.get("frame") or {}).get("func") == "main" for st in stops), 90), msgs
            assert s.sim_plan.backend == engine and s.server.state is SessionState.PAUSED
            assert _engine_processes_for(tmp_path, s.sim_plan.workdir)   # the leftover check can see the engine
            gdb_port = s.sim_plan.gdb_port
            assert ports.is_reserved(gdb_port) and s.bp_numbers
            n = len(stops)
            s.run()
            assert spin(lambda: len(stops) > n and s.state == "stopped", 30), msgs
            assert stops[-1].get("reason") == "breakpoint-hit", stops[-1]
            assert int(stops[-1]["frame"]["line"]) == loop_line
            got = []
            variables = s.debugger_capabilities().require(Capability.VARIABLES, VariableInspection)
            variables.evaluate("g_count", got.append)
            assert spin(lambda: bool(got), 10) and not got[0].is_error, got
            first = int(got[0].results["value"])
            address = []
            variables.evaluate("&g_count", address.append)
            assert spin(lambda: bool(address), 10) and not address[0].is_error, address
            location = int(address[0].results["value"].split()[0], 16)
            memory = []
            s.debugger_capabilities().require(Capability.MEMORY, MemoryAccess).read_memory(
                location, 4, memory.append)
            assert spin(lambda: bool(memory), 10) and not memory[0].is_error, memory
            raw = bytes.fromhex(memory[0].results["memory"][0]["contents"])
            assert int.from_bytes(raw, "little") == first
            provider = s.server_capabilities().require(Capability.LIVE_MEMORY, LiveMemoryProvider)
            reader = provider.open_live(s.server_plan)
            try:
                assert int.from_bytes(reader.read(location, 4), "little") == first
            finally:
                reader.close()
            n = len(stops)
            s.run()                                     # once round the loop, back to the breakpoint
            assert spin(lambda: len(stops) > n and s.state == "stopped", 30), msgs
            got.clear()
            variables.evaluate("g_count", got.append)
            assert spin(lambda: bool(got), 10) and int(got[0].results["value"]) == first + 1
        finally:
            s.stop()
        assert s.state in ("stopping", "ended")
        assert spin(lambda: s.state == "ended", 30), (s.lifecycle, msgs)
        assert s.lifecycle is SessionState.DISPOSED and s.server.state is SessionState.DISPOSED, round_no
        assert not ports.is_reserved(gdb_port)
        assert not (s.sim_plan.owns_workdir and os.path.exists(s.sim_plan.workdir))
        folders = (tmp_path, s.sim_plan.workdir)
        assert spin(lambda: _engine_children() == [] and _engine_processes_for(*folders) == [], 10), (
            _engine_children(), _engine_processes_for(*folders))
    # Stop while the engine is still starting: cancelled, not failed, and nothing left behind.
    s = DebugSession(p, p.target(), tc, Settings())
    assert s.start([])
    assert spin(lambda: s.lifecycle is SessionState.STARTING, 30)
    s.stop()
    assert spin(lambda: s.state == "ended", 30)
    assert SessionState.FAILED not in [state for state, _ in s.machine.history]
    folders = (tmp_path, s.sim_plan.workdir if s.sim_plan else "")
    assert spin(lambda: _engine_children() == [] and _engine_processes_for(*folders) == [], 10), (
        _engine_children(), _engine_processes_for(*folders))


def _engine_processes_for(*folders) -> list[str]:
    """Simulator processes anywhere on the system whose command line names one of ``folders``.

    QEMU's command line names the firmware under the test's folder; Renode's names
    its generated script in the plan's work folder. Unlike :func:`_engine_children`
    this also finds an engine that was orphaned and re-parented to init, which a
    check of this process's children would miss.
    """
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if any(str(f) in cmd for f in folders if str(f)) and ("renode" in cmd.lower() or "qemu-system" in cmd):
            found.append(cmd)
    return found


def _engine_children() -> list[str]:
    """Simulator processes still running as children of this test process."""
    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/stat") as fh:
                ppid = int(fh.read().rsplit(")", 1)[1].split()[1])
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode(errors="replace")
        except (OSError, ValueError, IndexError):
            continue
        if ppid == os.getpid() and ("renode" in cmd or "qemu-system" in cmd):
            found.append(cmd)
    return found


@needs_renode
@needs_qemu
def test_engine_choice_runs_through_sessions_and_leaves_nothing_behind(tmp_path):
    """The same STM32F103 firmware on Renode (the automatic choice) and on QEMU (--engine qemu),
    each run by a SimulationSession that removes its work folder and stops its process."""
    import tempfile

    p = create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)
    write_main(p, UART_HELLO)
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "forgem-renode-*")))
    tc = toolchain()
    rep = checker.check_project(p.path, tc, str(tmp_path / "w1"), simulate=True, run_ms=600)
    c = statuses(rep)
    assert c["Reaches main()"].detail.startswith("on renode:stm32f103"), checker.render_text([rep])
    assert "hello from ForgeM" in c["Serial output (usart1)"].detail
    rep = checker.check_project(p.path, tc, str(tmp_path / "w2"), simulate=True, run_ms=600, engine="qemu")
    c = statuses(rep)
    assert c["Reaches main()"].status == "pass", checker.render_text([rep])
    assert c["Reaches main()"].detail.startswith("on netduino2"), c["Reaches main()"].detail
    assert set(glob.glob(os.path.join(tempfile.gettempdir(), "forgem-renode-*"))) == before
    assert _engine_children() == []
