"""Check projects end to end: "does it build, and is the firmware sane?".

``forgem check <folder or file> ...`` (and *Tools › Check Project* in the IDE)
runs this module on one or many projects:

1. **Find** every ``.forgem`` and ``.uvprojx`` file under the given paths.
2. **Prepare** each one *without touching the person's folder*: a ``.uvprojx``
   is imported into a separate work folder; a ``.forgem`` is loaded and its
   build output is redirected into the work folder.
3. **Build** every target from scratch with the real toolchain.
4. **Verify** the firmware with the pure-Python ELF reader
   (:mod:`forgem.core.elfinfo`):

   * it is an Arm ELF with a Thumb entry point and the float ABI asked for;
   * everything that gets programmed lies inside flash, and everything that
     lives in RAM lies inside RAM (regions from the linker script, cross-checked
     against the device database);
   * the vector table's first word (initial stack pointer) points into RAM and
     its second word (reset handler) is a Thumb address inside flash, matching
     ``Reset_Handler`` when that symbol exists;
   * ``main`` exists;
   * the ``.hex`` and ``.bin`` files contain exactly the bytes the ELF will
     program (every Intel HEX checksum is verified too).

5. **On the board** (only with ``on_board=True``): program it with the
   project's probe, then start the GDB server and GDB, load, run to ``main``
   and read the registers - a real "does it run" test.

Every step produces :class:`Check` rows (pass / warn / fail / skip); reports
render as text, Markdown or JSON.
"""

from __future__ import annotations

import ast
import json
import operator
import os
import re
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from forgem.core import assertions, builder, flasher
from forgem.core.devices import Device, get_device
from forgem.core.elfinfo import ElfError, HexError, parse_ihex, read_elf
from forgem.core.project import Project, ProjectError
from forgem.core.settings import Settings
from forgem.core.toolchain import Toolchain

PASS, WARN, FAIL, SKIP = "pass", "warn", "fail", "skip"
_RANK = {PASS: 0, SKIP: 0, WARN: 1, FAIL: 2}
Emit = Callable[[str, str], None]


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""


@dataclass
class TargetReport:
    target: str
    checks: list[Check] = field(default_factory=list)
    flash_used: int = 0
    ram_used: int = 0
    elapsed: float = 0.0
    #: the session record this run made ("" when it was not recorded)
    record_id: str = ""
    #: recording was asked for but refused before anything ran (the CLI exits 2)
    record_refused: bool = False

    @property
    def status(self) -> str:
        return max((c.status for c in self.checks), key=lambda s: _RANK[s], default=SKIP)

    def add(self, name: str, status: str, detail: str = "") -> Check:
        c = Check(name, status, detail)
        self.checks.append(c)
        return c


@dataclass
class ProjectReport:
    source: str
    kind: str
    project_path: str = ""
    work_dir: str = ""
    targets: list[TargetReport] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    import_warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.problems:
            return FAIL
        return max((t.status for t in self.targets), key=lambda s: _RANK[s], default=FAIL)


# --------------------------------------------------------------- discovery
def find_projects(paths: list[str], max_depth: int = 6) -> list[str]:
    """Every ``.forgem`` / ``.uvprojx`` under the given files or folders.

    Build and work folders, hidden folders and the ``.forgem`` files that a
    previous check wrote are skipped.
    """
    found: list[str] = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isfile(p):
            if p.endswith((".forgem", ".uvprojx")):
                found.append(p)
            continue
        base_depth = p.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, files in os.walk(p):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in
                                 ("build", "node_modules", "forgem-check") and not d.startswith("forgem-check-"))
            if dirpath.count(os.sep) - base_depth >= max_depth:
                dirnames[:] = []
            for f in sorted(files):
                if f.endswith((".forgem", ".uvprojx")):
                    found.append(os.path.join(dirpath, f))
    return list(dict.fromkeys(found))


# ------------------------------------------------------ linker script MEMORY
_MEM_RE = re.compile(r"^\s*(\w+)\s*(?:\(([^)]*)\))?\s*:\s*ORIGIN\s*=\s*([^,]+?)\s*,\s*LENGTH\s*=\s*([^\n;]+?)\s*;?\s*$",
                     re.MULTILINE | re.IGNORECASE)
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.FloorDiv: operator.floordiv,
        ast.Div: operator.floordiv, ast.LShift: operator.lshift, ast.RShift: operator.rshift}


def _eval_ld_number(expr: str) -> int | None:
    """Evaluate ``64K``, ``0x08000000``, ``512 * 1024``, ``1M - 16K`` safely."""
    text = re.sub(r"(0[xX][0-9a-fA-F]+|\d+)\s*([KkMm])\b",
                  lambda m: f"({m.group(1)}*{1024 if m.group(2) in 'Kk' else 1048576})", expr.strip())
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        raise ValueError("unsupported")

    try:
        return int(ev(tree))
    except (ValueError, ZeroDivisionError, TypeError):
        return None


@dataclass
class Region:
    name: str
    start: int
    size: int
    attrs: str = ""

    @property
    def end(self) -> int:
        return self.start + self.size

    def contains(self, addr: int, length: int = 0) -> bool:
        return self.start <= addr and addr + length <= self.end


def memory_regions(linker_script_text: str) -> list[Region]:
    """The ``MEMORY { ... }`` block of a GNU ld script as regions."""
    m = re.search(r"\bMEMORY\s*\{(.*?)\}", re.sub(r"/\*.*?\*/", "", linker_script_text, flags=re.S), re.S)
    if not m:
        return []
    out = []
    for name, attrs, origin, length in _MEM_RE.findall(m.group(1)):
        start, size = _eval_ld_number(origin), _eval_ld_number(length)
        if start is not None and size is not None:
            out.append(Region(name, start, size, (attrs or "").lower()))
    return out


def _classify(regions: list[Region]) -> tuple[list[Region], list[Region]]:
    """Split regions into (flash-like, ram-like)."""
    flash = [r for r in regions if "x" in r.attrs and "w" not in r.attrs or
             (not r.attrs and re.search(r"flash|rom|text", r.name, re.I))]
    ram = [r for r in regions if r not in flash]
    return flash, ram


def _device_regions(dev: Device) -> tuple[list[Region], list[Region]]:
    flash = [Region("FLASH", dev.flash.start, dev.flash.size, "rx")]
    ram = [Region("RAM", dev.ram.start, dev.ram.size, "rwx")] + \
        [Region(r.name, r.start, r.size, "rw") for r in dev.extra_ram]
    return flash, ram


# ------------------------------------------------------------ preparation
def prepare(path: str, work_dir: str) -> tuple[Project, str, list[str]]:
    """Load or import ``path`` so that everything written goes to ``work_dir``.

    Returns (project, kind, import warnings).
    """
    os.makedirs(work_dir, exist_ok=True)
    if path.endswith(".uvprojx"):
        from forgem.importers.uvprojx import import_uvprojx
        stem = os.path.splitext(os.path.basename(path))[0]
        res = import_uvprojx(path, os.path.join(work_dir, stem + ".forgem"))
        project, kind, warnings = res.project, "uvprojx", list(res.warnings)
    else:
        project, kind, warnings = Project.load(path), "forgem", []
    for t in project.targets:
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", t.name)
        t.output_dir = os.path.join(work_dir, "build", safe)  # absolute: never inside their folder
    return project, kind, warnings


# ------------------------------------------------------------ verification
def verify_firmware(project: Project, target, report: TargetReport) -> None:
    """Inspect the built ELF/HEX/BIN and add checks to ``report``."""
    elf_path = project.elf_path(target)
    try:
        elf = read_elf(elf_path)
    except (OSError, ElfError) as exc:
        report.add("ELF file", FAIL, f"cannot read {os.path.basename(elf_path)}: {exc}")
        return
    if not elf.is_arm:
        report.add("ELF file", FAIL, f"machine type {elf.machine}, expected Arm (40)")
        return
    if elf.entry and not elf.entry & 1:
        report.add("ELF file", WARN, f"entry point 0x{elf.entry:08X} is not a Thumb address")
    else:
        report.add("ELF file", PASS, f"Arm ELF, entry 0x{elf.entry:08X}, {len(elf.symbols)} symbols")

    want_hard = target.float_abi == "hard"
    if elf.hard_float != want_hard:
        report.add("Float ABI", FAIL, f"ELF is {'hard' if elf.hard_float else 'soft'}-float but the target "
                                      f"asks for '{target.float_abi}'")
    else:
        report.add("Float ABI", PASS, "hard-float" if want_hard else "soft-float")

    # ---- memory layout: linker script first, device database as cross-check
    dev = get_device(target.device)
    script = project.abspath(target.linker_script) if target.linker_script else ""
    regions: list[Region] = []
    if script and os.path.isfile(script):
        with open(script, encoding="utf-8", errors="replace") as fh:
            regions = memory_regions(fh.read())
    flash, ram = _classify(regions) if regions else ([], [])
    if dev:
        dflash, dram = _device_regions(dev)
        for r in flash:
            if not any(d.contains(r.start, r.size) for d in dflash):
                report.add("Linker script vs chip", WARN,
                           f"region {r.name} 0x{r.start:08X}+{r.size // 1024}K is outside {dev.name}'s flash "
                           f"(0x{dev.flash.start:08X}+{dev.flash.size // 1024}K)")
        for r in ram:
            if not any(d.contains(r.start, r.size) for d in dram + dflash):
                report.add("Linker script vs chip", WARN,
                           f"region {r.name} 0x{r.start:08X}+{r.size // 1024}K is outside {dev.name}'s RAM")
        if not flash:
            flash = dflash
        if not ram:
            ram = dram
    if not flash or not ram:
        report.add("Memory layout", SKIP, "unknown device and no MEMORY block in the linker script")
    else:
        def in_flash(s) -> bool:
            return any(r.contains(s.vaddr, s.memsz) for r in flash)

        # What is programmed (load addresses) must be in flash.  Segments that
        # *run* from flash are fine even if ld marked them writable (GCC often
        # makes one RWX segment); everything else must live in RAM.
        bad_prog = [s for s in elf.segments if s.filesz and not any(r.contains(s.paddr, s.filesz) for r in flash)]
        ram_segs = [s for s in elf.segments if s.memsz and not in_flash(s)]
        bad_ram = [s for s in ram_segs if not any(r.contains(s.vaddr, s.memsz) for r in ram)]
        report.flash_used = sum(s.filesz for s in elf.segments)
        report.ram_used = sum(s.memsz for s in ram_segs)
        total_flash = sum(r.size for r in flash)
        total_ram = sum(r.size for r in ram)
        if bad_prog:
            s = bad_prog[0]
            report.add("Fits in flash", FAIL, f"{s.filesz} bytes would be programmed at 0x{s.paddr:08X}, "
                                              "outside flash")
        else:
            report.add("Fits in flash", PASS, f"{report.flash_used} of {total_flash} bytes "
                                              f"({100.0 * report.flash_used / max(1, total_flash):.1f}%)")
        if bad_ram:
            s = bad_ram[0]
            report.add("Fits in RAM", FAIL, f"{s.memsz} bytes at 0x{s.vaddr:08X} are outside RAM")
        else:
            report.add("Fits in RAM", PASS, f"{report.ram_used} of {total_ram} bytes "
                                            f"({100.0 * report.ram_used / max(1, total_ram):.1f}%)")
        _check_vectors(elf, flash, ram, dev, report)

    if dev and dev.name.upper().startswith("RP2040"):
        boot2 = elf.section(".boot2")
        if boot2 is None or not elf.section_data(".boot2").strip(b"\0"):
            report.add("RP2040 boot stage 2", WARN,
                       "the first 256 bytes of flash hold no boot2 code, so the chip will not start from "
                       "flash - add a boot2 from the Pico SDK (section .boot2)")
        else:
            report.add("RP2040 boot stage 2", PASS, f"{boot2.size} bytes present")

    if "main" in elf.symbols:
        report.add("main()", PASS, f"at 0x{elf.symbols['main'].value & ~1:08X}")
    else:
        report.add("main()", WARN, "no 'main' symbol (fine for a bootloader or library)")

    _check_outputs(project, target, elf, report)


def _check_vectors(elf, flash: list[Region], ram: list[Region], dev: Device | None, report: TargetReport) -> None:
    vec = elf.section(".isr_vector") or elf.section(".vectors") or elf.section(".intvecs")
    if vec is not None and vec.size >= 8:
        addr = vec.addr
        # the section's load address is what the CPU reads at reset
        for seg in elf.segments:
            if seg.vaddr <= vec.addr < seg.vaddr + max(seg.memsz, 1):
                addr = seg.paddr + (vec.addr - seg.vaddr)
                break
    else:
        start = min(elf.load_image() or {0: b""})
        addr = start + (256 if dev and dev.name.upper().startswith("RP2040") else 0)
    words = elf.read(addr, 8)
    if words is None:
        report.add("Vector table", FAIL, f"no vector table found at 0x{addr:08X}")
        return
    sp = int.from_bytes(words[:4], "little")
    reset = int.from_bytes(words[4:], "little")
    problems = []
    if not any(r.start < sp <= r.end for r in ram):
        problems.append(f"initial stack pointer 0x{sp:08X} is not inside RAM")
    elif sp % 8:
        problems.append(f"initial stack pointer 0x{sp:08X} is not 8-byte aligned (AAPCS)")
    if not reset & 1:
        problems.append(f"reset vector 0x{reset:08X} has no Thumb bit - the core would fault at reset")
    elif not any(r.contains(reset & ~1, 2) for r in flash):
        problems.append(f"reset vector 0x{reset:08X} points outside flash")
    rh = elf.symbols.get("Reset_Handler")
    if rh and (rh.value & ~1) != (reset & ~1):
        problems.append(f"reset vector 0x{reset:08X} does not point at Reset_Handler (0x{rh.value:08X})")
    if problems:
        report.add("Vector table", FAIL, "; ".join(problems))
    else:
        report.add("Vector table", PASS, f"at 0x{addr:08X}: SP=0x{sp:08X}, reset=0x{reset:08X}")


def _check_outputs(project: Project, target, elf, report: TargetReport) -> None:
    image = elf.section_image()
    base = project.output_base(target)
    if target.make_hex:
        try:
            with open(base + ".hex", encoding="ascii", errors="replace") as fh:
                mem = parse_ihex(fh.read())
            expected = {a + i: b for a, d in image.items() for i, b in enumerate(d)}
            if mem == expected:
                report.add(".hex file", PASS, f"{len(mem)} bytes, all checksums valid, matches the ELF")
            else:
                diff = sorted(set(mem) ^ set(expected)) or [a for a in expected if mem.get(a) != expected[a]]
                report.add(".hex file", FAIL, f"differs from the ELF (first at 0x{diff[0]:08X})")
        except OSError:
            report.add(".hex file", FAIL, "was not created")
        except HexError as exc:
            report.add(".hex file", FAIL, f"invalid Intel HEX: {exc}")
    if target.make_bin:
        try:
            start, flat = elf.flat_image(by_section=True)
        except ElfError as exc:
            report.add(".bin file", FAIL, str(exc))
            return
        try:
            with open(base + ".bin", "rb") as fh:
                data = fh.read()
            if data == flat:
                report.add(".bin file", PASS, f"{len(data)} bytes from 0x{start:08X}, matches the ELF")
            else:
                report.add(".bin file", FAIL, f"{len(data)} bytes, expected {len(flat)} matching the ELF")
        except OSError:
            report.add(".bin file", FAIL, "was not created")


# ------------------------------------------------------------- on the board
def board_test(project: Project, target, tc: Toolchain, settings: Settings, report: TargetReport,
               emit: Emit, timeout: float = 20.0) -> None:
    """Program the board, then debug-run to ``main`` and read registers."""
    from forgem.debug.gdb_controller import GdbProcess, frame_from, register_values_from

    try:
        argv = flasher.flash_command(project, tc, target, settings)
    except flasher.FlashError as exc:
        report.add("Program board", FAIL, str(exc))
        return
    code = flasher.run_command(argv, lambda s: emit("out", s), cwd=project.directory, timeout=120)
    if code != 0:
        report.add("Program board", FAIL, f"{os.path.basename(argv[0])} exited with code {code}")
        return
    report.add("Program board", PASS, f"programmed with {target.debug.probe}")
    if not tc.gdb:
        report.add("Run to main", SKIP, "no GDB found")
        return

    server = subprocess.Popen(flasher.gdbserver_command(project, tc, target, settings), cwd=project.directory,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    try:
        # A thread drains the server's output so it can never block, and so a
        # line already sitting in Python's buffer is seen at once.
        import queue
        import threading
        lines: "queue.Queue[str]" = queue.Queue()

        def drain() -> None:
            assert server.stdout is not None
            for ln in server.stdout:
                lines.put(ln)

        threading.Thread(target=drain, daemon=True).start()
        deadline = time.monotonic() + 10
        ready = False
        while time.monotonic() < deadline and not ready and server.poll() is None:
            try:
                line = lines.get(timeout=0.1)
            except queue.Empty:
                continue
            emit("out", line.rstrip())
            ready = bool(re.search(r"listening on port|GDB server (?:started|listening)", line, re.I))
        if server.poll() is not None:
            report.add("Run to main", FAIL, f"GDB server exited (code {server.returncode})")
            return
        with GdbProcess([tc.gdb, "--interpreter=mi2", "-nx", "-q", project.elf_path(target)],
                        cwd=project.directory) as g:
            g.ctl.setup()
            rec = g.call(f"-target-select extended-remote localhost:{target.debug.gdb_port}", timeout)
            if rec.is_error:
                report.add("Run to main", FAIL, f"could not connect: {rec.error_message}")
                return
            g.call('-interpreter-exec console "monitor reset halt"', timeout)
            rec = g.call("-target-download", 120)
            if rec.is_error:
                report.add("Run to main", FAIL, f"load failed: {rec.error_message}")
                return
            g.call('-break-insert -t "main"', timeout)
            g.ctl.exec_continue()
            stop = g.wait_for_stop(timeout)
            frame = frame_from(stop.get("frame", {}) or {})
            if frame.function != "main":
                report.add("Run to main", FAIL, f"stopped in {frame.function} ({stop.get('reason', '?')}), not main")
                return
            report.add("Run to main", PASS, f"halted at main ({frame.location})")
            regs = register_values_from(g.call("-data-list-register-values --skip-unavailable x", timeout))
            report.add("Read registers", PASS if regs else FAIL, f"{len(regs)} registers read")
    except (TimeoutError, EOFError, OSError) as exc:
        report.add("Run to main", FAIL, f"{type(exc).__name__}: {exc}")
    finally:
        server.terminate()
        try:
            server.wait(3)
        except subprocess.TimeoutExpired:
            server.kill()


# ---------------------------------------------------------- in the simulator
#: Functions a healthy program should never be sitting in.
FAULT_FUNCTIONS = assertions.FAULT_FUNCTIONS


#: A call of an assert-like check: ``configASSERT(x)``, ``assert(x)``, ``my_assert(x)``...
_ASSERT_CALL = re.compile(r"\b\w*assert\w*\s*\(", re.IGNORECASE)

#: Renode logs accesses to addresses where its model has nothing (a real chip would fault).
_UNMAPPED = re.compile(r"(?:Read|Write)\w*\s+(?:from|to)\s+non existing peripheral at (0x[0-9A-Fa-f]+)",
                       re.IGNORECASE)

#: ``while(1);``, ``for (;;) {}``... - a program parking itself on purpose.
_EMPTY_LOOP = re.compile(r"^\s*(?:while\s*\(\s*(?:1|true)\s*\)|for\s*\(\s*;\s*;\s*\))\s*(?:;|\{\s*\}?)?\s*(?://.*|/\*.*)?$")


def _source_line(path: str, line: int) -> str:
    """One line of a source file ("" when unavailable)."""
    if not path or line <= 0:
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, text in enumerate(fh, 1):
                if i == line:
                    return text
    except OSError:
        pass
    return ""


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def simulate_target(project: Project, target, tc: Toolchain, report: TargetReport, emit: Emit,
                    run_ms: int = 1500, timeout: float = 30.0, engine: str = "", recording=None) -> None:
    """Run the built firmware in the simulator (Renode or QEMU; ``engine`` forces one).

    Checks that it reaches ``main``, that after ``run_ms`` it is neither in a
    fault handler nor stopped at a failed assert nor spinning on one line,
    shows its serial output, and reads the FreeRTOS state when present.

    With ``recording`` (a :class:`forgem.core.recorder.RunRecording` that is wanted) the run is
    kept as a session record in the project (ADR 0011): created before the engine starts,
    finalized with the run outcome after it stops.
    """
    from forgem.core.recorder import RecordRefused, run_outcome
    from forgem.core.renode_capture import RenodeCaptureError
    from forgem.core.simulator import SimulatorError
    from forgem.debug.freertos import sync_with_gdb_process
    from forgem.debug.gdb_controller import GdbProcess, frame_from
    from forgem.debug.mi_parser import mi_quote
    from forgem.engines.registry import default_registry

    if not (tc.qemu or getattr(tc, "renode", "")):
        report.add("Simulator", SKIP, "no simulator installed ('forgem tools install renode' or 'qemu')")
        return
    if not tc.gdb:
        report.add("Simulator", SKIP, "no GDB found")
        return
    unmapped_seen: set[str] = set()

    def watch(line: str) -> None:
        hit = _UNMAPPED.search(line)
        if hit:
            unmapped_seen.add(hit.group(1))

    recorded = recording is not None and recording.wanted
    if recorded and target.record.run_limit_s:
        run_ms = int(target.record.run_limit_s * 1000)
    try:
        extra = {"prepare": lambda plan: recording.prepare_plan(plan, tc)} if recorded else {}
        session = default_registry().session(project, target, tc, _free_port(), engine_id=engine, on_line=watch,
                                             **extra)
    except RecordRefused as exc:
        report.record_refused = True
        report.add("Session record", FAIL, f"not recorded and not run: {exc}")
        return
    except SimulatorError as exc:
        report.add("Simulator", SKIP, str(exc))
        if recorded:
            report.add("Session record", SKIP, "not recorded: the simulator did not start")
        return
    plan = session.plan
    port = plan.gdb_port
    if recorded and recording.launch_notice:
        emit("notice", recording.launch_notice)
    emit("cmd", " ".join(plan.argv))
    if plan.network_note():
        emit("info", plan.network_note())
    if plan.exposure_note():
        emit("warning", plan.exposure_note())
    budget = 60.0 + 4 * timeout + run_ms / 1000.0 + 30.0
    if recorded:
        try:
            report.record_id = recording.begin(tc, on_limit=session.kill)
        except RecordRefused as exc:
            report.record_refused = True
            report.add("Session record", FAIL, f"not recorded and not run: {exc}")
            session.dispose()
            return
        captured = ", ".join(["UART output", *[c for c, on in recording.capture.effective.items() if on]])
        emit("notice", f"privacy: recording {captured} of this run as {report.record_id} in "
                       f"{project.directory}/.forgem/sessions; it stays on this computer, may hold anything the "
                       "firmware prints, and Git ignores it unless you add it")
        if recording.value_expressions:
            emit("notice", "privacy: the values of " + ", ".join(recording.value_expressions)
                 + " are kept in this record at each GDB stop and can hold application data; "
                 "values browsed in Variables or Watch and the GDB console are never kept")
    started = user_stopped = False

    try:
        started = session.start(ready_timeout=60, wall_clock_limit=budget)
        if not started:
            report.add("Simulator", FAIL, session.failure)
            return
        if recorded:
            try:
                recording.start_capture()
            except RenodeCaptureError as exc:
                started = False
                report.add("Session record", FAIL, str(exc))
                return
        with GdbProcess([tc.gdb, "--interpreter=mi2", "-nx", "-q", project.elf_path(target)],
                        cwd=project.directory) as g:
            g.ctl.setup()
            rec = g.call(f"-target-select remote 127.0.0.1:{port}", timeout)
            if rec.is_error:
                report.add("Simulator", FAIL, f"could not connect: {rec.error_message}")
                return
            g.call('-break-insert -t "main"', timeout)
            g.ctl.exec_continue()
            session.mark_running()

            def observe(st: dict, frame) -> None:
                if not recorded:
                    return
                values = {}
                for expr in recording.value_expressions:
                    got = g.call(f"-data-evaluate-expression {mi_quote(expr)}", timeout)
                    values[expr] = None if got.is_error else got.results.get("value")
                recording.observe_stop(st, frame, values)

            try:
                stop = g.wait_for_stop(timeout)
                session.mark_halted()
            except TimeoutError:
                g.ctl.exec_interrupt()
                stop = g.wait_for_stop(10)
                fr = frame_from(stop.get("frame", {}) or {})
                observe(stop, fr)
                report.add("Reaches main()", FAIL, f"still in {fr.function} ({fr.location}) after {timeout:.0f} s")
                return
            fr = frame_from(stop.get("frame", {}) or {})
            observe(stop, fr)
            if fr.function != "main":
                report.add("Reaches main()", FAIL, f"stopped in {fr.function} ({stop.get('reason', '?')})")
                return
            report.add("Reaches main()", PASS, f"on {plan.board}: {plan.description}")

            def run_and_halt(ms: int):
                g.ctl.exec_continue()
                session.mark_running()
                time.sleep(ms / 1000.0)
                g.ctl.exec_interrupt()
                st = g.wait_for_stop(timeout)
                session.mark_halted()
                frame = frame_from(st.get("frame", {}) or {})
                observe(st, frame)
                return st, frame

            stop, fr = run_and_halt(run_ms)
            line_text = _source_line(fr.fullname, fr.line)
            if fr.function in FAULT_FUNCTIONS or stop.get("reason", "").startswith("exited"):
                report.add("Runs without faults", FAIL, f"after {run_ms} ms it is in {fr.function} ({fr.location})")
            else:
                stop2, fr2 = run_and_halt(300)
                same = (fr2.function, fr2.line) == (fr.function, fr.line) and fr.line
                where = f"after {run_ms} ms: in {fr.function} ({fr.location})"
                if fr2.function in FAULT_FUNCTIONS:
                    report.add("Runs without faults", FAIL, f"ended up in {fr2.function} ({fr2.location})")
                elif same and _ASSERT_CALL.search(line_text):
                    report.add("Runs without faults", FAIL, f"stopped at a failed check in {fr.function} "
                                                            f"({fr.location}): {line_text.strip()}")
                else:
                    if fr.function == "prvIdleTask" or fr2.function == "prvIdleTask":
                        where += " - the RTOS idle task: every task is waiting"
                    elif same and _EMPTY_LOOP.match(line_text):
                        where += " - idling in an endless loop"
                    elif same:
                        where += (f" - a look 300 ms later found it on the same line, a wait loop "
                                  f"({line_text.strip()[:70]}); normal for delays, but check it if the "
                                  "program waits for input or a peripheral")
                    report.add("Runs without faults", PASS, where)
            snap = sync_with_gdb_process(g)
            if snap.present:
                tasks = ", ".join(f"{t.name}:{t.state}" for t in snap.tasks)
                ok = snap.running and snap.tick > 0 and snap.tasks
                hint = "" if snap.running else " - was vTaskStartScheduler() reached?"
                report.add("FreeRTOS", PASS if ok else FAIL,
                           f"scheduler {'running' if snap.running else 'NOT running'}, tick {snap.tick}, "
                           f"{len(snap.tasks)} task(s): {tasks}{hint}")
                low = [t for t in snap.tasks if 0 <= t.stack_free_min < 64]
                if low:
                    report.add("FreeRTOS stacks", WARN, "little or no stack left (overflow?): " +
                               ", ".join(f"{t.name} ({t.stack_free_min} B free)" for t in low))
        time.sleep(0.2)
        if recorded:
            serial = recording.serial_summary()
        else:
            serial = {name: (len(data), data) for name, data in session.serial().items()}
        unmapped = sorted(unmapped_seen)
        if unmapped:
            report.add("Memory accesses", WARN,
                       f"touched {len(unmapped)} address(es) where the simulated chip has nothing "
                       f"({', '.join(unmapped[:4])}{'…' if len(unmapped) > 4 else ''}) - a real chip may fault "
                       "there, or the peripheral is not modelled")
        for name, (count, head) in serial.items():
            shown = head[:120].decode("latin-1").replace("\r", "\\r").replace("\n", "\\n")
            report.add(f"Serial output ({name})", PASS, f"{count} bytes: {shown}")
    except (TimeoutError, EOFError, OSError) as exc:
        if recorded and recording.limit_hit:
            report.add("Simulator", FAIL, f"stopped: {session.kill_reason or 'the capture limit was reached'}")
        elif session.watchdog_fired:
            report.add("Simulator", FAIL, f"stopped after the {budget:.0f} s wall-clock limit "
                                          f"({type(exc).__name__}: {exc})")
        else:
            report.add("Simulator", FAIL, f"{type(exc).__name__}: {exc}")
    except KeyboardInterrupt:
        user_stopped = True
        raise
    finally:
        if recorded:
            _finish_record(session, recording, report, started, user_stopped, run_outcome)
        session.dispose()


def _finish_record(session, recording, report: TargetReport, started: bool, user_stopped: bool, outcome_of) -> None:
    """Stop the engine, then drain and finalize its record before the work folder is deleted."""
    from forgem.core import records
    ended_alone = started and not session.alive() and not session.kill_reason and not session.watchdog_fired
    if started and session.alive() and not session.kill_reason and not session.watchdog_fired:
        recording.flush_capture()
    session.stop()
    outcome, facts = outcome_of(session, started, ended_alone, user_stopped)
    try:
        info = recording.finish(outcome, facts)
    except (OSError, records.RecordError) as exc:
        report.add("Session record", FAIL, f"{report.record_id} could not be finalized ({exc}); it stays "
                                           "interrupted and 'forgem records finalize' can close it")
        return
    if info is None:
        return
    artifacts = (info.manifest or {}).get("artifacts", [])
    stored = sum(a.get("stored_bytes", 0) for a in artifacts)
    dropped = sum(a.get("dropped_bytes") or 0 for a in artifacts)
    detail = (f"{info.record_id} finalized: run {info.run_outcome}, {stored} byte(s) of output kept"
              + (f", {dropped} dropped at the size limit (truncated)" if dropped else "")
              + f"; verdict {info.verdict} (finalizing a record does not mean the run passed)")
    for note in recording.notes:
        detail += f"; {note}"
    report.add("Session record", WARN if info.truncated or info.run_outcome == "capture-limit" else PASS, detail)
    block = (info.manifest or {}).get("assertions")
    if isinstance(block, dict):
        status_of = {"pass": PASS, "fail": FAIL, "skip": SKIP}
        for result in block.get("results", []):
            report.add(f"Assertion: {result.get('label', '?')}", status_of.get(result.get("status"), SKIP),
                       f"{result.get('detail', '')} (from {info.record_id}'s saved evidence)")


# ------------------------------------------------------------------- main
def check_project(path: str, tc: Toolchain, work_dir: str, emit: Emit | None = None,
                  targets: list[str] | None = None, strict: bool = False, on_board: bool = False,
                  settings: Settings | None = None, jobs: int = 0, simulate: bool = False,
                  run_ms: int = 1500, engine: str = "", record=None) -> ProjectReport:
    """Prepare, build and verify one project.  Never writes into its folder.

    ``simulate`` also runs each target in QEMU (see :func:`simulate_target`).
    The one exception to "never writes": a simulated run that is recorded (``record``, a
    :class:`forgem.core.workspace.RecordOverrides`, or this computer's recording switch) keeps
    its session record in the project's ``.forgem/sessions/`` (ADR 0011).
    """
    emit = emit or (lambda _k, _t: None)
    settings = settings or Settings()
    rep = ProjectReport(source=os.path.abspath(path), kind="uvprojx" if path.endswith(".uvprojx") else "forgem",
                        work_dir=work_dir)
    try:
        project, rep.kind, rep.import_warnings = prepare(path, work_dir)
    except (ProjectError, ValueError, OSError) as exc:
        rep.problems.append(f"cannot open: {exc}")
        emit("error", rep.problems[-1])
        return rep
    rep.project_path = project.path
    for w in rep.import_warnings:
        emit("info", "import warning: " + w)
    from forgem.core import trust
    found = trust.findings(project)
    if found and not trust.is_trusted(project, settings.trusted_projects, found):
        emit("warning", f"{project.name} makes a tool run code from the project:\n{trust.summary(found)}")
    wanted = targets or [t.name for t in project.targets]
    for name in wanted:
        tr = TargetReport(name)
        rep.targets.append(tr)
        try:
            target = project.target(name)
        except ProjectError as exc:
            tr.add("Target", FAIL, str(exc))
            continue
        started = time.monotonic()
        emit("info", f"== {project.name} / {name} ==")
        recording = None
        if simulate:
            from forgem.core.recorder import RecordRefused, RunRecording
            from forgem.core.workspace import RecordOverrides
            recording = RunRecording.for_target(project, target, record or RecordOverrides())
            if rep.kind != "forgem" and recording.wanted:
                tr.record_refused = True
                tr.add("Session record", FAIL, "not run: only ForgeM projects (.forgem) keep session records; "
                                               "save the imported project first, or use --no-record")
                continue
            try:
                recording.preflight()
            except RecordRefused as exc:
                tr.record_refused = True
                tr.add("Session record", FAIL, f"not run: {exc}")
                continue
            if not recording.wanted:
                recording = None
        if not tc.can_build:
            tr.add("Build", FAIL, "the Arm GCC toolchain was not found")
            continue
        plan = builder.plan_build(project, tc, name, rebuild=True)
        if plan.errors:
            tr.add("Project setup", FAIL, "; ".join(plan.errors))
            continue
        tr.add("Project setup", PASS, f"{len(project.source_files(target))} file(s) to build")
        result = builder.run_plan(plan, emit, jobs=jobs)
        errors = [d for d in result.diagnostics if d.severity == "error"]
        warnings = [d for d in result.diagnostics if d.severity == "warning"]
        if not result.success:
            first = errors[0] if errors else None
            where = f" ({os.path.basename(first.file)}:{first.line})" if first and first.file else ""
            tr.add("Build", FAIL, f"{len(errors)} error(s){where}: {first.message if first else 'failed'}")
            tr.elapsed = time.monotonic() - started
            continue
        tr.add("Build", PASS, f"{result.steps_run} step(s), {result.elapsed:.1f} s")
        if warnings:
            w = warnings[0]
            where = f"{os.path.basename(w.file)}:{w.line}: " if w.file else ""
            tr.add("Compiler warnings", FAIL if strict else WARN,
                   f"{len(warnings)} warning(s), first: {where}{w.message}")
        else:
            tr.add("Compiler warnings", PASS, "none")
        verify_firmware(project, target, tr)
        if simulate:
            simulate_target(project, target, tc, tr, emit, run_ms, engine=engine, recording=recording)
        if on_board:
            board_test(project, target, tc, settings, tr, emit)
        tr.elapsed = time.monotonic() - started
    return rep


def check_many(paths: list[str], tc: Toolchain, work_root: str | None = None, emit: Emit | None = None,
               **kwargs) -> list[ProjectReport]:
    """Check every project found under ``paths``; each gets its own work folder."""
    emit = emit or (lambda _k, _t: None)
    work_root = work_root or tempfile.mkdtemp(prefix="forgem-check-")
    reports = []
    projects = find_projects(paths)
    if not projects:
        emit("error", "no .forgem or .uvprojx files found")
    for i, p in enumerate(projects, 1):
        stem = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.splitext(os.path.basename(p))[0])
        emit("info", f"[{i}/{len(projects)}] {p}")
        reports.append(check_project(p, tc, os.path.join(work_root, f"{i:02d}-{stem}"), emit, **kwargs))
    return reports


# ---------------------------------------------------------------- reports
_ICON = {PASS: "PASS", WARN: "WARN", FAIL: "FAIL", SKIP: "skip"}


def render_text(reports: list[ProjectReport]) -> str:
    lines = []
    for r in reports:
        lines.append(f"{_ICON[r.status]}  {r.source}  [{r.kind}]")
        for p in r.problems:
            lines.append(f"      FAIL  {p}")
        for t in r.targets:
            lines.append(f"    {_ICON[t.status]}  target '{t.target}'")
            for c in t.checks:
                lines.append(f"        {_ICON[c.status]:<4}  {c.name:<22} {c.detail}")
        if r.import_warnings:
            lines.append(f"      {len(r.import_warnings)} import warning(s) - see the project notes")
    total = len(reports)
    failed = sum(1 for r in reports if r.status == FAIL)
    warned = sum(1 for r in reports if r.status == WARN)
    lines.append(f"\n{total} project(s): {total - failed - warned} passed, {warned} with warnings, {failed} failed")
    return "\n".join(lines)


def render_markdown(reports: list[ProjectReport]) -> str:
    out = ["# ForgeM project check", ""]
    out.append("| Project | Kind | Result |")
    out.append("|---|---|---|")
    for r in reports:
        out.append(f"| `{os.path.basename(r.source)}` | {r.kind} | **{_ICON[r.status]}** |")
    for r in reports:
        out += ["", f"## {os.path.basename(r.source)} — {_ICON[r.status]}", "", f"Source: `{r.source}`  ",
                f"Work folder: `{r.work_dir}`", ""]
        for p in r.problems:
            out.append(f"- **FAIL** {p}")
        for t in r.targets:
            out += [f"### Target `{t.target}` — {_ICON[t.status]}", "", "| Check | Result | Detail |",
                    "|---|---|---|"]
            out += [f"| {c.name} | {_ICON[c.status]} | {c.detail.replace('|', '/')} |" for c in t.checks]
            out.append("")
        if r.import_warnings:
            out += ["Import warnings:", ""] + [f"- {w}" for w in r.import_warnings]
    return "\n".join(out) + "\n"


def render_json(reports: list[ProjectReport]) -> str:
    data = []
    for r in reports:
        d = asdict(r)
        d["status"] = r.status
        for t, td in zip(r.targets, d["targets"]):
            td["status"] = t.status
        data.append(d)
    return json.dumps(data, indent=2)
