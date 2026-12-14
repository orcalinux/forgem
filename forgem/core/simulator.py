"""Run firmware without a board: the QEMU and Renode simulators.

Arm-based Cortex-M boards that upstream QEMU emulates (``qemu-system-arm
-machine help``) give a real CPU, NVIC, SysTick and memory, which is enough
to run and debug most code (including an RTOS) with the normal debugger:
QEMU's built-in GDB server takes the place of OpenOCD/pyOCD.

Choosing a machine
    The firmware's ELF decides: every loaded segment must fit the machine's
    flash/RAM, the initial stack pointer must be in its RAM, and hard-float
    code needs a machine with an FPU.  :data:`MACHINES` lists the boards we
    use, with memory maps from QEMU's board sources:

    * ``netduino2`` (STM32F205, Cortex-M3): flash 1 MiB @ 0x08000000, SRAM 128 KiB
    * ``netduinoplus2`` (STM32F405, Cortex-M4F): flash 1 MiB @ 0x08000000, SRAM 128 KiB
    * ``mps2-an385`` / ``an386`` / ``an500`` (Cortex-M3 / M4F / M7): 4 MiB @ 0, 4 MiB @ 0x20000000

    So STM32F1/F2/F4 firmware runs on a Netduino, and parts with flash at
    address 0 (nRF52, many others) run on an MPS2 board.

Limits (stated in the UI too): vendor peripherals are *not* those of your
chip - GPIO/UART/RCC registers of another STM32 family are absent or
different, so code that waits for a peripheral flag can wait forever.
Core peripherals (SysTick, NVIC, SCB, FPU) behave like the real thing.

Getting QEMU
    Any ``qemu-system-arm`` on the PATH works (``sudo apt install
    qemu-system-arm``).  :func:`install_qemu` downloads the xPack build
    (prebuilt, no root needed), checks its SHA-256 and unpacks it under
    ``<config>/tools/qemu-arm/``.
"""

from __future__ import annotations

import glob
import hashlib
import os
import re
import tarfile
from dataclasses import dataclass, field

from forgem.core.elfinfo import ElfImage, read_elf
from forgem.core.settings import config_dir
from forgem.engines import ports as _ports

KiB, MiB = 1024, 1024 * 1024

XPACK_QEMU_VERSION = "9.2.4-1"
XPACK_QEMU_URL = ("https://github.com/xpack-dev-tools/qemu-arm-xpack/releases/download/"
                  "v{v}/xpack-qemu-arm-{v}-linux-x64.tar.gz")
# SHA-256 of each xPack QEMU archive ForgeM installs, stored here and never fetched from the
# release page being verified (Phase 03 owner decision Q1). Confirmed by hashing the archive.
XPACK_QEMU_SHA256 = {
    "9.2.4-1": "203dc2c71e25fcf97b95181328e9b888cc8092ff404bffd4d267b9defabcb698",
}
#: name prefixes of ForgeM-owned simulator work folders in the system temp folder
WORKDIR_PREFIXES = ("forgem-renode-", "forgem-qemu-")


class SimulatorError(Exception):
    pass


def _require_linux_x64(what: str) -> None:
    """The one-click downloads are the Linux x86-64 builds; elsewhere the user installs the tool."""
    import platform
    import sys
    if not sys.platform.startswith("linux") or platform.machine().lower() not in ("x86_64", "amd64"):
        raise SimulatorError(
            f"The one-click {what} download is only available on Linux x86-64. Install {what} for your "
            f"system (macOS: Homebrew; Windows: the official installer), put it on PATH or set its path "
            f"in Tools > Settings, and ForgeM will find it.")


def port_free(port: int) -> bool:
    """True when nothing listens on ``port`` (checked the way the servers bind: all interfaces)."""
    import socket
    with socket.socket() as s:
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def free_port(preferred: int = 0) -> int:
    """``preferred`` when it is free, otherwise a free port chosen by the system.

    Ports reserved by a live simulator session in this process count as taken."""
    import socket
    if preferred and not _ports.is_reserved(preferred) and port_free(preferred):
        return preferred
    for _attempt in range(64):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if not _ports.is_reserved(port):
            return port
    raise SimulatorError("no free TCP port for the simulator")


def live_port(gdb_port: int, server: str) -> int:
    """Port of a debug server's memory side channel: next to its GDB port
    (QEMU QMP +1, Renode monitor +2, OpenOCD TCL +3), or any free port when
    that one is taken (e.g. by a simulator left running elsewhere)."""
    return free_port(gdb_port + {"qemu": 1, "renode": 2, "openocd": 3}[server])


@dataclass(frozen=True)
class Machine:
    name: str
    description: str
    cpus: tuple[str, ...]           # GCC -mcpu values whose code runs on it
    flash: tuple[int, int]          # (start, size)
    ram: tuple[int, int]
    fpu: bool = False

    def holds(self, start: int, size: int) -> bool:
        return any(s <= start and start + size <= s + z for s, z in (self.flash, self.ram))


_M0 = ("cortex-m0", "cortex-m0plus", "cortex-m1")
MACHINES: list[Machine] = [
    Machine("netduino2", "STM32F205 board (Cortex-M3)", ("cortex-m3",) + _M0,
            (0x08000000, 1 * MiB), (0x20000000, 128 * KiB)),
    Machine("netduinoplus2", "STM32F405 board (Cortex-M4F)", ("cortex-m4", "cortex-m3") + _M0,
            (0x08000000, 1 * MiB), (0x20000000, 128 * KiB), fpu=True),
    Machine("mps2-an385", "Arm MPS2 AN385 (Cortex-M3)", ("cortex-m3",) + _M0,
            (0x00000000, 4 * MiB), (0x20000000, 4 * MiB)),
    Machine("mps2-an386", "Arm MPS2 AN386 (Cortex-M4F)", ("cortex-m4", "cortex-m3") + _M0,
            (0x00000000, 4 * MiB), (0x20000000, 4 * MiB), fpu=True),
    Machine("mps2-an500", "Arm MPS2 AN500 (Cortex-M7)", ("cortex-m7", "cortex-m4", "cortex-m3") + _M0,
            (0x00000000, 4 * MiB), (0x20000000, 4 * MiB), fpu=True),
]


def choose_machine(elf: ElfImage, cpu: str, hard_float: bool) -> tuple[Machine | None, str]:
    """The first machine that can run this firmware, and the reason when none can."""
    reasons = []
    vec = elf.section(".isr_vector") or elf.section(".vectors")
    sp = 0
    if vec is not None:
        words = elf.read(elf.lma_of(vec.addr), 4)
        sp = int.from_bytes(words, "little") if words else 0
    for m in MACHINES:
        if cpu not in m.cpus:
            continue
        if hard_float and not m.fpu:
            continue
        bad = [s for s in elf.segments if s.memsz and not m.holds(s.vaddr, s.memsz)]
        bad += [s for s in elf.segments if s.filesz and not m.holds(s.paddr, s.filesz)]
        if bad:
            reasons.append(f"{m.name}: memory at 0x{bad[0].vaddr:08X} is outside it")
            continue
        if sp and not (m.ram[0] < sp <= m.ram[0] + m.ram[1]):
            reasons.append(f"{m.name}: stack top 0x{sp:08X} is outside its RAM")
            continue
        return m, ""
    if not reasons:
        reasons.append(f"no simulated board has a {cpu}{' with FPU' if hard_float else ''}")
    return None, "; ".join(reasons)


def qemu_command(qemu: str, elf_path: str, cpu: str, hard_float: bool, gdb_port: int = 3333,
                 machine: str = "", prio_bits: int = 0, qmp_port: int = 0) -> tuple[list[str], Machine]:
    """argv that starts QEMU halted, with its GDB server on ``gdb_port``."""
    if not qemu:
        raise SimulatorError("QEMU for Arm was not found. Install it ('sudo apt install qemu-system-arm' or "
                             "'forgem tools install qemu') or set its path in Settings.")
    if not os.path.isfile(elf_path):
        raise SimulatorError(f"{elf_path} does not exist - build the project first")
    elf = read_elf(elf_path)
    if machine:
        m = next((x for x in MACHINES if x.name == machine), None)
        if m is None:
            raise SimulatorError(f"unknown simulated board '{machine}'")
    else:
        m, why = choose_machine(elf, cpu, hard_float)
        if m is None:
            raise SimulatorError(f"this firmware can't run in the simulator: {why}")
    # QMP on the next port lets ForgeM read memory while the program runs (Logic Analyzer)
    argv = [qemu, "-machine", m.name, "-display", "none", "-monitor", "none",
            "-qmp", f"tcp:127.0.0.1:{qmp_port or live_port(gdb_port, 'qemu')},server,nowait", "-serial", "stdio",
            "-semihosting-config", "enable=on,target=native",
            "-S", "-gdb", f"tcp:127.0.0.1:{gdb_port}", "-kernel", elf_path]
    if prio_bits and not cpu.startswith(("cortex-m0", "cortex-m1")):
        # Make the simulated NVIC implement as many priority bits as the real chip,
        # so code (and RTOS checks such as FreeRTOS's) sees the same hardware.
        argv[1:1] = ["-global", f"armv7m_nvic.num-prio-bits={prio_bits}"]
    return argv, m


# ================================================================= Renode
#
# Renode (MIT licence, by Antmicro) models whole chips: for the STM32F103 it
# has GPIO ports, USARTs, timers, EXTI, AFIO and DMA, so peripheral code runs
# as on the board.  ForgeM adds small register models where the stock
# platform only has a placeholder (STM32F1 clock control: an oscillator or
# PLL reports "ready" as soon as it is switched on, and the clock-switch
# status follows the request - which is what the hardware does after its
# start-up time).

#: STM32F1 RCC + flash interface: remembers writes, reports readiness.
_F1_CLOCK_MODELS = """\
rcc: Python.PythonPeripheral @ sysbus 0x40021000
    size: 0x400
    initable: true
    script: '''
if request.IsInit:
    regs = {0x00: 0x83}
elif request.IsWrite:
    regs[request.Offset] = request.Value
elif request.IsRead:
    v = regs.get(request.Offset, 0)
    if request.Offset == 0x00:
        if v & (1 << 0): v |= 1 << 1
        if v & (1 << 16): v |= 1 << 17
        if v & (1 << 24): v |= 1 << 25
    elif request.Offset == 0x04:
        v = (v & ~0xC) | ((v & 0x3) << 2)
    request.Value = v
'''

flash_interface: Python.PythonPeripheral @ sysbus 0x40022000
    size: 0x400
    initable: true
    script: '''
if request.IsInit:
    regs = {}
elif request.IsWrite:
    regs[request.Offset] = request.Value
elif request.IsRead:
    request.Value = regs.get(request.Offset, 0)
'''
"""


@dataclass(frozen=True)
class RenodePlatform:
    name: str                      # "renode:stm32f103"
    description: str
    prefixes: tuple[str, ...]      # device names it stands for
    repl: str                      # platform file, relative to Renode's folder
    extra: str = ""                # ForgeM's additional models
    uarts: tuple[str, ...] = ()


RENODE_PLATFORMS: list[RenodePlatform] = [
    RenodePlatform("renode:stm32f103", "STM32F103 with GPIO, USART, timers, EXTI (Renode)", ("STM32F103",),
                   "platforms/cpus/stm32f103.repl", _F1_CLOCK_MODELS, ("usart1", "usart2", "usart3")),
    RenodePlatform("renode:stm32f4", "STM32F4 with RCC, GPIO, USART, timers (Renode)", ("STM32F4",),
                   "platforms/cpus/stm32f4.repl", "", ("usart1", "usart2", "usart3")),
    RenodePlatform("renode:nrf52840", "nRF52840 with GPIO, UART, timers (Renode)", ("NRF52",),
                   "platforms/cpus/nrf52840.repl", "", ("uart0",)),
]


@dataclass
class SimPlan:
    """How to start a simulation: argv, the board used and where serial output goes."""

    argv: list[str]
    backend: str                   # "qemu" or "renode"
    board: str
    description: str
    serial_logs: dict[str, str]    # uart name -> file (Renode); QEMU prints serial on stdout
    ready_pattern: str             # printed when the GDB server is up ("" = ready at once)
    workdir: str = ""
    #: side channel for reading memory while running: ("qemu" | "renode", port)
    live: tuple[str, int] | None = None
    #: the GDB port the simulator really listens on (a free one when the project's is taken)
    gdb_port: int = 0
    #: ``workdir`` was created for this plan and is deleted with its session
    owns_workdir: bool = False
    #: control ports the simulator opens on every network interface, not only this computer.
    #: Renode has no option to bind them to localhost; ForgeM normally runs it in a private
    #: network namespace instead (forgem.engines.isolate) and these stay empty
    #: (docs/security/THREAT_MODEL.md, SEC-02).
    exposed_ports: tuple[int, ...] = ()
    #: why the private network could not be used, when ``exposed_ports`` is not empty
    isolation_problem: str = ""
    #: control ports relayed to 127.0.0.1 from the simulator's private network namespace
    private_ports: tuple[int, ...] = ()
    #: file receiving the program's semihosting output (recorded QEMU runs that capture it)
    semihosting_log: str = ""
    #: environment variables set for the engine's process tree only (never for ForgeM itself)
    env: dict[str, str] = field(default_factory=dict)

    def network_note(self) -> str:
        if not self.private_ports:
            return ""
        ports = ", ".join(map(str, self.private_ports))
        return (f"Network: {self.backend.capitalize()} runs in a private network. Its TCP ports {ports} "
                "are reachable only from this computer.")

    def exposure_note(self) -> str:
        if not self.exposed_ports:
            return ""
        ports = ", ".join(map(str, self.exposed_ports))
        why = f" ForgeM could not give it a private network: {self.isolation_problem}." \
            if self.isolation_problem else ""
        return (f"Security: {self.backend.capitalize()} listens on TCP ports {ports} on all network interfaces "
                f"while this session runs.{why} A computer that can reach this one could control the simulator "
                "and run commands as you. Use it on a trusted network, or block these ports in your firewall.")


_ISOLATION: list[str] = []


def _isolate_argv(*args: str) -> list[str]:
    import sys
    from forgem.engines import isolate
    return [sys.executable, "-I", os.path.abspath(isolate.__file__), *args]


def network_isolation_problem() -> str:
    """Why a simulator cannot get a private network here ("" when it can). Checked once per process
    by starting the wrapper in probe mode, so ForgeM itself never changes namespace."""
    if not _ISOLATION:
        import subprocess
        import sys
        if not sys.platform.startswith("linux"):
            problem = "private networks for simulators need Linux"
        else:
            try:
                run = subprocess.run(_isolate_argv("--probe"), capture_output=True, text=True, timeout=15)
                problem = "" if run.returncode == 0 else (
                    run.stdout.strip() or run.stderr.strip() or f"the check failed with code {run.returncode}")
            except (OSError, subprocess.SubprocessError) as exc:
                problem = f"the check could not run ({exc})"
        _ISOLATION.append(problem)
    return _ISOLATION[0]


def isolated_argv(argv: list[str], ports) -> list[str]:
    """``argv`` run in a private network namespace, with ``ports`` relayed to 127.0.0.1."""
    return _isolate_argv(*(arg for port in ports for arg in ("--port", str(port))), "--", *argv)


def discard_workdir(plan: SimPlan) -> bool:
    """Delete a work folder the plan created.  Only a ``forgem-renode-*`` or ``forgem-qemu-*``
    folder directly inside the system temp folder is ever removed."""
    import shutil
    import tempfile
    folder = plan.workdir
    if not (plan.owns_workdir and folder):
        return False
    real = os.path.realpath(folder)
    if os.path.dirname(real) != os.path.realpath(tempfile.gettempdir()) or \
            not os.path.basename(real).startswith(WORKDIR_PREFIXES) or not os.path.isdir(real):
        return False
    shutil.rmtree(real, ignore_errors=True)
    return not os.path.exists(real)


def renode_root(renode: str) -> str:
    return os.path.dirname(os.path.realpath(renode))


#: longest ``TMPDIR`` that leaves room for the .NET runtime's Unix socket names
#: (``dotnet-diagnostic-<pid>-<key>-socket``, about 42 bytes) under the 104-byte macOS limit
RENODE_TMPDIR_MAX = 60


def renode_temp_env(work: str) -> dict[str, str]:
    """``TMPDIR`` for Renode inside its work folder, so its ``renode-<pid>`` folder, the .NET
    runtime's pipes and Renode's start-up sweep of dead ``renode-*`` folders stay in a folder
    ForgeM owns and deletes.  Empty (Renode keeps the system temp folder) when the path would
    leave no room for the runtime's socket names, as with macOS's long ``$TMPDIR``."""
    tmp = os.path.join(work, "tmp")
    if len(os.fsencode(tmp)) > RENODE_TMPDIR_MAX:
        return {}
    os.mkdir(tmp, 0o700)
    return {"TMPDIR": tmp}


def renode_platform_for(device_name: str, renode: str) -> RenodePlatform | None:
    name = (device_name or "").upper()
    for p in RENODE_PLATFORMS:
        if any(name.startswith(x) for x in p.prefixes) and os.path.isfile(os.path.join(renode_root(renode), p.repl)):
            return p
    return None


def renode_plan(renode: str, elf_path: str, platform: RenodePlatform, gdb_port: int,
                prio_bits: int = 0, isolate: bool | None = None) -> SimPlan:
    """Write a Renode script into a fresh temp folder and return how to run it.

    The platform is loaded through a small wrapper (``using`` the stock file)
    that sets the NVIC to the real chip's number of priority bits and adds
    ForgeM's extra register models.

    Renode binds its GDB server and Monitor to every interface. With ``isolate`` (the default
    wherever :func:`network_isolation_problem` finds no problem) it runs in a private network
    namespace and only this computer's loopback reaches those ports.
    """
    import shutil
    import tempfile
    if not os.path.isfile(elf_path):
        raise SimulatorError(f"{elf_path} does not exist - build the project first")
    elf = read_elf(elf_path)
    vec = elf.section(".isr_vector") or elf.section(".vectors")
    vtor = elf.lma_of(vec.addr) if vec is not None else min(elf.load_image() or {0: b""})
    work = tempfile.mkdtemp(prefix="forgem-renode-")
    fw = os.path.join(work, "firmware.elf")          # Renode paths must not contain spaces
    shutil.copyfile(elf_path, fw)
    wrapper = [f'using "{os.path.join(renode_root(renode), platform.repl)}"', ""]
    if prio_bits:
        mask = (0xFF << (8 - prio_bits)) & 0xFF
        wrapper += ["nvic:", f"    priorityMask: {mask:#04x}", ""]
    wrapper.append(platform.extra)
    board = os.path.join(work, "forgem_board.repl")
    with open(board, "w", encoding="utf-8") as fh:
        fh.write("\n".join(wrapper))
    lines = ['mach create "forgem"', f"machine LoadPlatformDescription @{board}"]
    logs = {}
    for u in platform.uarts:
        logs[u] = os.path.join(work, f"{u}.txt")
        lines.append(f"sysbus.{u} CreateFileBackend @{logs[u]} true")
    lines += [f"sysbus LoadELF @{fw}", f"cpu VectorTableOffset {vtor:#x}",
              f"machine StartGdbServer {gdb_port} true"]
    script = os.path.join(work, "forgem.resc")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    mon = live_port(gdb_port, "renode")
    argv = [renode, "--disable-gui", "--plain", "--port", str(mon), script]
    problem = "" if isolate else ("not requested" if isolate is False else network_isolation_problem())
    if not problem:
        argv = isolated_argv(argv, (gdb_port, mon))
    return SimPlan(argv, "renode", platform.name, platform.description, logs,
                   r"GDB server.*started on port", work, live=("renode", mon), gdb_port=gdb_port,
                   owns_workdir=True, exposed_ports=() if not problem else (gdb_port, mon),
                   private_ports=(gdb_port, mon) if not problem else (),
                   isolation_problem="" if isolate is False else problem, env=renode_temp_env(work))


def plan_simulation(project, target, tc, gdb_port: int | None = None) -> SimPlan:
    """Pick the simulator and board for a target and plan its start.

    The engine adapters in :mod:`forgem.engines` decide: Renode when it models
    the chip (peripherals included), otherwise QEMU (core only)."""
    from forgem.engines.registry import default_registry
    return default_registry().plan(project, target, tc, gdb_port)


def _renode_plan_for_target(project, target, tc, port: int) -> SimPlan:
    renode = getattr(tc, "renode", "")
    if not renode:
        raise SimulatorError("Renode was not found ('forgem tools install renode' or set its path in Settings).")
    choice = target.debug.sim_machine
    plat = (next((p for p in RENODE_PLATFORMS if p.name == choice), None) if choice.startswith("renode:")
            else renode_platform_for(target.device, renode))
    if plat is None:
        if choice.startswith("renode:"):
            raise SimulatorError(f"unknown Renode board '{choice}'")
        raise SimulatorError(f"Renode has no model for {target.device}")
    from forgem.core.devices import get_device
    from forgem.core.templates import nvic_prio_bits
    dev = get_device(target.device)
    return renode_plan(renode, project.elf_path(target), plat, port, nvic_prio_bits(dev) if dev else 0)


def _qemu_plan_for_target(project, target, tc, port: int) -> SimPlan:
    qmp = live_port(port, "qemu")
    argv, m = project_qemu_command(project, target, tc, port, qmp)
    return SimPlan(argv, "qemu", m.name, m.description + " - CPU core, NVIC and SysTick only", {}, "",
                   live=("qemu", qmp), gdb_port=port)


def _qemu_option(value: str) -> str:
    """A value inside a QEMU ``-chardev`` option list (a comma is written twice)."""
    return value.replace(",", ",,")


def qemu_recorded_plan(plan: SimPlan, semihosting: bool = False) -> SimPlan:
    """Send a QEMU plan's serial port (and, with ``semihosting``, its semihosting output) to files.

    For recorded runs (ADR 0011): ``-serial stdio`` becomes a ``-chardev file`` in a new
    ``forgem-qemu-*`` work folder, which QEMU writes byte for byte.  Standard output then
    holds only QEMU's own messages and, unless ``semihosting``, the program's semihosting
    output.  The work folder belongs to the plan and is deleted with its session."""
    import tempfile
    argv = list(plan.argv)
    try:
        at = next(i for i in range(len(argv) - 1) if argv[i] == "-serial" and argv[i + 1] == "stdio")
    except StopIteration:
        raise SimulatorError("this QEMU command line has no '-serial stdio' to record") from None
    work = tempfile.mkdtemp(prefix=WORKDIR_PREFIXES[1])
    uart = os.path.join(work, "serial0.bin")
    argv[at:at + 2] = ["-chardev", f"file,id=forgem-uart0,path={_qemu_option(uart)}",
                       "-serial", "chardev:forgem-uart0"]
    logs = {"serial0": uart}
    if semihosting:
        option = argv.index("-semihosting-config")
        semi = os.path.join(work, "semihosting.bin")
        argv[option + 1] += ",chardev=forgem-semi"
        argv[option:option] = ["-chardev", f"file,id=forgem-semi,path={_qemu_option(semi)}"]
        plan.semihosting_log = semi
    plan.argv, plan.serial_logs, plan.workdir, plan.owns_workdir = argv, logs, work, True
    return plan


def renode_complete(folder: str) -> bool:
    """A usable Renode folder has its program and its platform descriptions."""
    return os.path.isfile(os.path.join(folder, "renode")) and \
        os.path.isfile(os.path.join(folder, "platforms", "cpus", "stm32f103.repl"))


def managed_renode_dirs() -> list[str]:
    """Renode folders installed by :func:`install_renode` that are complete (an
    interrupted install is ignored, so it is offered again)."""
    dirs = sorted(glob.glob(os.path.join(config_dir(), "tools", "renode", "*")), reverse=True)
    return [d for d in dirs if not d.endswith(".part") and renode_complete(d)]


RENODE_VERSION = "1.17.1"
RENODE_URL = "https://github.com/renode/renode/releases/download/v{v}/renode-{v}.linux-portable.tar.gz"
# SHA-256 of each Renode release ForgeM installs. Renode publishes no checksum file; these are
# GitHub's recorded asset digests, confirmed by hashing the downloaded archive.
RENODE_SHA256 = {
    "1.17.1": "ac94177678f0ad8f76f0a95bb1b8ad666b448d9a71545b1a06c80b3a847f8d9c",
}


def _sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _unpack(archive: str, dest_root: str, tar_filter: str) -> None:
    """Unpack a release archive into ``dest_root``, dropping its top folder."""
    import shutil
    tmp = dest_root + ".part"
    if os.path.isdir(tmp):
        shutil.rmtree(tmp)                 # left over from an interrupted install
    with tarfile.open(archive) as tf:
        members = []
        for mem in tf.getmembers():
            parts = mem.name.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            mem.name = parts[1]
            if mem.name.startswith("/") or ".." in mem.name.split("/"):
                raise SimulatorError(f"unsafe path in archive: {mem.name}")
            members.append(mem)
        tf.extractall(tmp, members=members, filter=tar_filter)
    os.replace(tmp, dest_root)


def _discard(*paths: str) -> None:
    for p in paths:
        try:
            os.unlink(p)
        except OSError:
            pass


def _fetch_pinned(url: str, archive: str, expected: str, what: str, progress, status, timeout: float) -> None:
    """Leave at ``archive`` a release archive whose SHA-256 is ``expected``.

    An archive kept by an earlier install that did not finish unpacking is hashed again and
    reused only when it still matches; otherwise it is deleted and downloaded again.  A
    download that does not match is deleted and refused, so nothing unverified is unpacked."""
    from forgem.packs.cmsis_pack import download
    if os.path.isfile(archive):
        status("Checking the archive kept from an earlier attempt")
        if _sha256_of(archive) == expected:
            return
        status("The kept archive no longer matches its pinned SHA-256: downloading it again")
        _discard(archive)
    status("Downloading")
    try:
        download(url, archive, progress, timeout=timeout)
    finally:
        _discard(archive + ".part")
    status("Checking SHA-256")
    if _sha256_of(archive) != expected:
        _discard(archive)
        raise SimulatorError(f"downloaded {what} does not match its pinned SHA-256 - not installed")


def install_renode(version: str = RENODE_VERSION, progress=None, status=None) -> str:
    """Download the portable Renode build (Linux x64) from its GitHub release and unpack it.

    ``progress(done, total)`` follows the download (raise from it to cancel);
    ``status(text)`` names each stage.  The verified archive is deleted once it is unpacked;
    if unpacking does not finish it is kept and checked again before the next attempt uses it.
    """
    _require_linux_x64("Renode")

    status = status or (lambda _t: None)
    dest_root = os.path.join(tools_dir(), "renode", version)
    exe = os.path.join(dest_root, "renode")
    if renode_complete(dest_root):
        status("already installed")
        return exe
    expected = RENODE_SHA256.get(version, "")
    if not expected:
        raise SimulatorError(f"ForgeM has no pinned SHA-256 for Renode {version}, so it will not download it. "
                             f"Install Renode {RENODE_VERSION}, or install Renode yourself and set its path.")
    if os.path.isdir(dest_root):
        import shutil
        status("Removing an incomplete earlier install")
        shutil.rmtree(dest_root)          # only ForgeM's own tools folder
    archive = os.path.join(tools_dir(), f"renode-{version}.tar.gz")
    _fetch_pinned(RENODE_URL.format(v=version), archive, expected, "Renode", progress, status, 900)
    status("Unpacking")
    _unpack(archive, dest_root, "tar")
    _discard(archive)
    if not renode_complete(dest_root):
        raise SimulatorError("the Renode archive did not contain the 'renode' program and its platforms")
    return exe


def project_qemu_command(project, target, tc, gdb_port: int | None = None,
                         qmp_port: int = 0) -> tuple[list[str], Machine]:
    """:func:`qemu_command` for a project target (its ELF, CPU, float ABI and board choice)."""
    from forgem.core.devices import get_device
    from forgem.core.templates import nvic_prio_bits
    dev = get_device(target.device)
    return qemu_command(tc.qemu, project.elf_path(target), target.cpu, target.float_abi == "hard",
                        gdb_port or target.debug.gdb_port, target.debug.sim_machine,
                        nvic_prio_bits(dev) if dev else 0, qmp_port)


# ------------------------------------------------------------- installing
def tools_dir() -> str:
    d = os.path.join(config_dir(), "tools")
    os.makedirs(d, exist_ok=True)
    return d


def managed_qemu_dirs() -> list[str]:
    """``bin`` folders of QEMU builds installed by :func:`install_qemu`, newest first."""
    pattern = os.path.join(config_dir(), "tools", "qemu-arm", "*", "bin")
    return sorted(glob.glob(pattern), reverse=True)


def install_qemu(version: str = XPACK_QEMU_VERSION, progress=None, status=None) -> str:
    """Download the xPack QEMU for Arm (Linux x64), verify it against the SHA-256 pinned in
    :data:`XPACK_QEMU_SHA256` and unpack it.  A version without a pinned checksum is refused.

    Returns the path of ``qemu-system-arm``.  ``progress``/``status`` as for
    :func:`install_renode`, which also describes how the archive is kept and checked again.
    """
    _require_linux_x64("QEMU")

    status = status or (lambda _t: None)
    url = XPACK_QEMU_URL.format(v=version)
    dest_root = os.path.join(tools_dir(), "qemu-arm", version)
    exe = os.path.join(dest_root, "bin", "qemu-system-arm")
    if os.path.isfile(exe):
        status("already installed")
        return exe
    expected = XPACK_QEMU_SHA256.get(version, "")
    if not expected:
        raise SimulatorError(f"ForgeM has no pinned SHA-256 for xPack QEMU {version}, so it will not download it. "
                             f"Install QEMU {XPACK_QEMU_VERSION}, or install QEMU yourself and set its path.")
    archive = os.path.join(tools_dir(), f"xpack-qemu-arm-{version}.tar.gz")
    _fetch_pinned(url, archive, expected, "QEMU", progress, status, 600)
    status("Unpacking")
    _unpack(archive, dest_root, "data")
    _discard(archive)
    if not os.path.isfile(exe):
        raise SimulatorError("the QEMU archive did not contain bin/qemu-system-arm")
    return exe


def qemu_version(path: str) -> str:
    from forgem.core.probe import run_probe
    result = run_probe([path, "--version"], 10)
    if not result.ran:
        return ""
    out = result.output
    m = re.search(r"version\s+([\w.\-]+)", out)
    return m.group(1) if m else out.strip().splitlines()[0] if out.strip() else ""
