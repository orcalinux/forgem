"""Simulator planning (board choice, QEMU/Renode command lines, installers) - no simulator needed."""

import hashlib
import io
import os
import platform
import re
import sys
import tarfile

import pytest
from elfmaker import SHF_ALLOC, SHF_EXEC, SHF_WRITE, Sec, make_elf, vectors

from forgem.core import flasher, simulator
from forgem.core.elfinfo import parse_elf
from forgem.core.project import DebugSettings, Project, Target
from forgem.core.toolchain import Toolchain

linux_x64_only = pytest.mark.skipif(
    not (sys.platform.startswith("linux") and platform.machine().lower() in ("x86_64", "amd64")),
    reason="the one-click simulator downloads are Linux x86-64 builds")


def elf_at(flash: int, ram: int, sp_offset: int = 0x5000, hard_float=False, ram_size=0x100):
    return parse_elf(make_elf([
        Sec(".isr_vector", flash, vectors(ram + sp_offset, flash + 0x41)),
        Sec(".text", flash + 0x40, b"\x70\x47" * 16, flags=SHF_ALLOC | SHF_EXEC),
        Sec(".bss", ram, nobits_size=ram_size, flags=SHF_ALLOC | SHF_WRITE),
    ], {"main": flash + 0x41}, hard_float=hard_float))


@pytest.mark.parametrize("flash,cpu,hard,expected", [
    (0x08000000, "cortex-m3", False, "netduino2"),
    (0x08000000, "cortex-m0plus", False, "netduino2"),
    (0x08000000, "cortex-m4", True, "netduinoplus2"),
    (0x00000000, "cortex-m3", False, "mps2-an385"),
    (0x00000000, "cortex-m4", True, "mps2-an386"),
    (0x00000000, "cortex-m7", True, "mps2-an500"),
])
def test_choose_machine(flash, cpu, hard, expected):
    m, why = simulator.choose_machine(elf_at(flash, 0x20000000), cpu, hard)
    assert m is not None and m.name == expected, why


def test_choose_machine_refusals():
    m, why = simulator.choose_machine(elf_at(0x10000000, 0x20000000), "cortex-m0plus", False)  # RP2040 layout
    assert m is None and "0x10000000" in why
    m, why = simulator.choose_machine(elf_at(0x08000000, 0x20000000, sp_offset=0x40000), "cortex-m3", False)
    assert m is None and "stack top" in why  # 256 KiB of RAM wanted, the boards have 128 KiB
    m, why = simulator.choose_machine(elf_at(0x08000000, 0x20000000), "cortex-m55", False)
    assert m is None and "cortex-m55" in why


def test_qemu_command(tmp_path):
    elf = tmp_path / "fw.elf"
    elf.write_bytes(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    argv, m = simulator.qemu_command("/bin/qemu", str(elf), "cortex-m3", False, 4321, prio_bits=4)
    assert m.name == "netduino2"
    assert argv[:3] == ["/bin/qemu", "-global", "armv7m_nvic.num-prio-bits=4"]
    assert argv[argv.index("-gdb") + 1] == "tcp:127.0.0.1:4321" and "-S" in argv
    assert argv[-2:] == ["-kernel", str(elf)]
    argv, _ = simulator.qemu_command("/bin/qemu", str(elf), "cortex-m0plus", False, 1, prio_bits=2)
    assert "-global" not in argv  # Armv6-M: fixed priority bits
    with pytest.raises(simulator.SimulatorError, match="not found"):
        simulator.qemu_command("", str(elf), "cortex-m3", False)
    with pytest.raises(simulator.SimulatorError, match="build the project first"):
        simulator.qemu_command("/bin/qemu", str(tmp_path / "none.elf"), "cortex-m3", False)
    with pytest.raises(simulator.SimulatorError, match="unknown simulated board"):
        simulator.qemu_command("/bin/qemu", str(elf), "cortex-m3", False, machine="nope")


@pytest.fixture
def fake_renode(tmp_path):
    root = tmp_path / "renode"
    (root / "platforms" / "cpus").mkdir(parents=True)
    for f in ("stm32f103.repl", "stm32f4.repl", "nrf52840.repl"):
        (root / "platforms" / "cpus" / f).write_text("// stock platform\n")
    exe = root / "renode"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    return str(exe)


def test_renode_platform_for(fake_renode):
    assert simulator.renode_platform_for("STM32F103C8", fake_renode).name == "renode:stm32f103"
    assert simulator.renode_platform_for("STM32F407VG", fake_renode).name == "renode:stm32f4"
    assert simulator.renode_platform_for("nRF52832", fake_renode).name == "renode:nrf52840"
    assert simulator.renode_platform_for("LPC1768", fake_renode) is None


def test_renode_plan_files(fake_renode, tmp_path):
    elf = tmp_path / "with space" / "fw.elf"
    elf.parent.mkdir()
    elf.write_bytes(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    plan = simulator.renode_plan(fake_renode, str(elf), simulator.RENODE_PLATFORMS[0], 3399, prio_bits=4,
                                 isolate=False)
    assert plan.backend == "renode" and plan.argv[0] == fake_renode and plan.argv[-1].endswith("forgem.resc")
    assert " " not in plan.workdir and os.path.isfile(os.path.join(plan.workdir, "firmware.elf"))
    script = open(plan.argv[-1]).read()
    assert "cpu VectorTableOffset 0x8000000" in script and "machine StartGdbServer 3399 true" in script
    assert "sysbus.usart1 CreateFileBackend" in script
    board = open(os.path.join(plan.workdir, "forgem_board.repl")).read()
    assert 'using "' in board and "stm32f103.repl" in board
    assert "priorityMask: 0xf0" in board          # 4 priority bits
    assert "rcc: Python.PythonPeripheral @ sysbus 0x40021000" in board
    assert set(plan.serial_logs) == {"usart1", "usart2", "usart3"}
    # Renode opens its GDB and monitor ports on every interface: without isolation the plan says so
    assert plan.exposed_ports == (3399, plan.live[1])
    note = plan.exposure_note()
    assert "3399" in note and "all network interfaces" in note and "firewall" in note


def test_isolated_renode_plan_relays_its_ports_on_loopback(fake_renode, tmp_path):
    elf = tmp_path / "fw.elf"
    elf.write_bytes(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    plan = simulator.renode_plan(fake_renode, str(elf), simulator.RENODE_PLATFORMS[0], 3399, isolate=True)
    try:
        argv = plan.argv
        assert argv[:2] == [sys.executable, "-I"] and argv[2].endswith(os.path.join("engines", "isolate.py"))
        cut = argv.index("--")
        assert argv[3:cut] == ["--port", "3399", "--port", str(plan.live[1])]
        assert argv[cut + 1] == fake_renode and argv[-1].endswith("forgem.resc")
        assert plan.exposed_ports == () and plan.exposure_note() == ""
        assert plan.private_ports == (3399, plan.live[1])
        assert f"ports 3399, {plan.live[1]} are reachable only from this computer" in plan.network_note()
    finally:
        simulator.discard_workdir(plan)


def test_renode_plan_without_a_private_network_says_why(fake_renode, tmp_path, monkeypatch):
    elf = tmp_path / "fw.elf"
    elf.write_bytes(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    monkeypatch.setattr(simulator, "_ISOLATION", ["this system does not allow unprivileged network namespaces"])
    plan = simulator.renode_plan(fake_renode, str(elf), simulator.RENODE_PLATFORMS[0], 3399)
    try:
        assert plan.argv[0] == fake_renode and plan.exposed_ports == (3399, plan.live[1])
        assert "could not give it a private network: this system does not allow" in plan.exposure_note()
    finally:
        simulator.discard_workdir(plan)


def test_isolation_check_runs_once_and_needs_linux(monkeypatch):
    monkeypatch.setattr(simulator, "_ISOLATION", [])
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "need Linux" in simulator.network_isolation_problem()
    monkeypatch.setattr(sys, "platform", "linux")
    assert "need Linux" in simulator.network_isolation_problem()      # cached for the process


def test_plans_without_exposed_ports_have_no_note():
    plan = simulator.SimPlan(["qemu-system-arm"], "qemu", "netduino2", "", {}, "", gdb_port=3333)
    assert plan.exposed_ports == () and plan.exposure_note() == ""


def _project(tmp_path, device, probe="simulator", machine=""):
    t = Target(name="Debug", device=device, cpu="cortex-m3",
               debug=DebugSettings(probe=probe, sim_machine=machine))
    p = Project(name="fw", targets=[t])
    p.path = str(tmp_path / "fw.forgem")
    os.makedirs(p.output_dir(t), exist_ok=True)
    with open(p.elf_path(t), "wb") as fh:
        fh.write(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    return p, t


def test_plan_simulation_prefers_renode_for_modelled_chips(tmp_path, fake_renode):
    p, t = _project(tmp_path, "STM32F103C8")
    tc = Toolchain(qemu="/bin/qemu", renode=fake_renode)
    assert simulator.plan_simulation(p, t, tc).board == "renode:stm32f103"
    os.makedirs(tmp_path / "b")
    p2, t2 = _project(tmp_path / "b", "LPC1768")
    plan = simulator.plan_simulation(p2, t2, Toolchain(qemu="/bin/qemu", renode=fake_renode))
    assert plan.backend == "qemu"                   # no Renode model: QEMU core simulation
    t.debug.sim_machine = "netduino2"
    assert simulator.plan_simulation(p, t, tc).board == "netduino2"
    assert simulator.plan_simulation(p, t, Toolchain(qemu="/bin/qemu")).backend == "qemu"
    t.debug.sim_machine = "renode:stm32f4"
    with pytest.raises(simulator.SimulatorError, match="Renode was not found"):
        simulator.plan_simulation(p, t, Toolchain(qemu="/bin/qemu"))


def test_flasher_and_simulator_probe(tmp_path, fake_renode):
    p, t = _project(tmp_path, "STM32F103C8")
    tc = Toolchain(openocd="/bin/openocd", qemu="/bin/qemu", renode=fake_renode)
    for fn in (flasher.flash_command, flasher.erase_command, flasher.reset_command):
        with pytest.raises(flasher.FlashError, match="simulator"):
            fn(p, tc, t)
    assert fake_renode in flasher.gdbserver_command(p, tc, t)
    t.debug.probe = "qemu"  # older name still works
    assert flasher.gdbserver_command(p, Toolchain(qemu="/bin/qemu"), t)[0] == "/bin/qemu"


def _fake_qemu_tarball() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b"#!/bin/sh\necho QEMU emulator version 9.2.4\n"
        info = tarfile.TarInfo("xpack-qemu-arm-9.9.9-1/bin/qemu-system-arm")
        info.size, info.mode = len(data), 0o755
        tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@linux_x64_only
def test_install_qemu_checks_sha(monkeypatch):
    """The archive must match the SHA-256 pinned in the repository (ADR 0011, Q1); a checksum
    published beside the release is never fetched, and an unpinned version is not downloaded."""
    from forgem.packs import cmsis_pack
    blob = _fake_qemu_tarball()
    good = hashlib.sha256(blob).hexdigest()
    fetched = []

    def fake_download(url, dest, progress=None, timeout=60):
        fetched.append(url)
        assert not url.endswith(".sha"), "the pinned checksum must not be replaced by a downloaded one"
        with open(dest, "wb") as fh:
            fh.write(blob)
        return dest

    monkeypatch.setattr(cmsis_pack, "download", fake_download)
    monkeypatch.setattr(simulator, "XPACK_QEMU_SHA256", {"9.9.9-1": good, "9.9.8-1": "0" * 64})
    exe = simulator.install_qemu("9.9.9-1")
    assert os.path.isfile(exe) and os.access(exe, os.X_OK)
    assert simulator.managed_qemu_dirs()[0] == os.path.dirname(exe)
    assert len(fetched) == 1
    assert simulator.install_qemu("9.9.9-1") == exe          # already there: no download
    assert len(fetched) == 1
    with pytest.raises(simulator.SimulatorError, match="SHA-256"):
        simulator.install_qemu("9.9.8-1")
    assert not os.path.exists(os.path.join(simulator.tools_dir(), "qemu-arm", "9.9.8-1"))
    assert not os.path.exists(os.path.join(simulator.tools_dir(), "xpack-qemu-arm-9.9.8-1.tar.gz"))
    fetched.clear()
    with pytest.raises(simulator.SimulatorError, match="no pinned SHA-256"):
        simulator.install_qemu("9.9.7-1")
    assert fetched == []


def test_the_pinned_qemu_release_is_the_offered_one():
    assert re.fullmatch(r"[0-9a-f]{64}", simulator.XPACK_QEMU_SHA256[simulator.XPACK_QEMU_VERSION])


@linux_x64_only
def test_incomplete_renode_is_not_used_and_is_replaced(monkeypatch):
    """An interrupted install (program but no platform files) is ignored and reinstalled."""
    broken = os.path.join(simulator.tools_dir(), "renode", "1.17.1")
    os.makedirs(broken)
    with open(os.path.join(broken, "renode"), "w") as fh:
        fh.write("#!/bin/sh\n")
    assert simulator.managed_renode_dirs() == []

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (("renode_1.17.1-portable/renode", b"#!/bin/sh\n"),
                           ("renode_1.17.1-portable/platforms/cpus/stm32f103.repl", b"// cpu\n")):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            tf.addfile(info, io.BytesIO(data))
    from forgem.packs import cmsis_pack

    def fake_download(url, dest, progress=None, timeout=60):
        with open(dest, "wb") as fh:
            fh.write(buf.getvalue())
        if progress:
            progress(len(buf.getvalue()), len(buf.getvalue()))
        return dest

    monkeypatch.setattr(cmsis_pack, "download", fake_download)
    monkeypatch.setitem(simulator.RENODE_SHA256, "1.17.1", hashlib.sha256(buf.getvalue()).hexdigest())
    stages = []
    exe = simulator.install_renode("1.17.1", status=stages.append)
    assert "Removing an incomplete earlier install" in stages and "Checking SHA-256" in stages
    assert "Unpacking" in stages
    assert simulator.renode_complete(os.path.dirname(exe))
    assert simulator.managed_renode_dirs() == [os.path.dirname(exe)]


@linux_x64_only
def test_renode_download_must_match_its_pinned_checksum(monkeypatch):
    """Renode publishes no checksum file, so ForgeM pins one per release: a changed archive is
    refused and leaves nothing installed, and a version without a pin is never downloaded."""
    from forgem.packs import cmsis_pack
    downloads = []

    def fake_download(url, dest, progress=None, timeout=60):
        downloads.append(url)
        with open(dest, "wb") as fh:
            fh.write(b"not the release archive")
        return dest

    monkeypatch.setattr(cmsis_pack, "download", fake_download)
    with pytest.raises(simulator.SimulatorError, match="pinned SHA-256"):
        simulator.install_renode("1.17.1")
    assert not os.path.exists(os.path.join(simulator.tools_dir(), "renode", "1.17.1"))
    assert not [n for n in os.listdir(simulator.tools_dir()) if n.startswith("renode-")]
    with pytest.raises(simulator.SimulatorError, match="no pinned SHA-256"):
        simulator.install_renode("0.0.1")
    assert len(downloads) == 1
    assert simulator.RENODE_VERSION in simulator.RENODE_SHA256


def test_check_survives_a_simulator_that_never_stops_logging(monkeypatch, tmp_path):
    """A simulator that logs non-stop (Renode reporting unmodelled peripheral reads) once
    kept ``forgem check --simulate`` waiting forever: the output loop only looked at its
    deadline when no line was queued."""
    import threading
    from types import SimpleNamespace

    from forgem.core import checker
    from forgem.debug import gdb_controller

    flood = ("import sys\nwhile True:\n"
             "    sys.stdout.write('[WARNING] sysbus: Read from non existing peripheral at 0x40012400\\n')\n")
    plan = simulator.SimPlan(argv=[sys.executable, "-c", flood], backend="renode", board="test",
                             description="flooding stand-in", serial_logs={}, ready_pattern="")
    # simulate_target asks the engine registry for a session; give it one engine whose plan is
    # the flooding process, so the production SimulationSession runs it.
    from forgem.engines import registry as engine_registry

    class FloodingEngine:
        id = "renode"
        display_name = "flooding stand-in"

        def plan(self, *a, **k):
            return plan

    class OneEngine:
        def session(self, project, target, tc, gdb_port=None, engine_id="", on_line=None):
            from forgem.engines.session import SimulationSession
            session = SimulationSession("renode", project.directory, on_line=on_line)
            session.configure(lambda: FloodingEngine().plan())
            return session

    monkeypatch.setattr(engine_registry, "default_registry", lambda: OneEngine())

    class RefusingGdb:
        def __init__(self, *a, **k):
            self.ctl = SimpleNamespace(setup=lambda: None)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def call(self, *a, **k):
            return SimpleNamespace(is_error=True, error_message="connection refused")

    monkeypatch.setattr(gdb_controller, "GdbProcess", RefusingGdb)
    tc = Toolchain(gdb="gdb")
    tc.renode = "renode"
    proj = Project(name="p", targets=[Target(name="t")])
    proj.path = str(tmp_path / "p.forgem")
    report = checker.TargetReport("t")
    worker = threading.Thread(target=checker.simulate_target,
                              args=(proj, proj.targets[0], tc, report, lambda *a: None),
                              kwargs={"run_ms": 100, "timeout": 2.0}, daemon=True)
    worker.start()
    worker.join(20)
    assert not worker.is_alive(), "simulate_target hung on continuous simulator output"
    assert [(c.name, c.status) for c in report.checks] == [("Simulator", checker.FAIL)]
    assert "connection refused" in report.checks[0].detail
