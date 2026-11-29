"""Command lines for programming a board with OpenOCD or pyOCD.

Only argument vectors are built here (pure functions, easy to test); running
them is done by :func:`run_command` (CLI) or by the GUI with ``QProcess``.

OpenOCD commands used (from the OpenOCD manual, "Flash Programming"):

* ``program <file> [verify] [reset] exit`` - erases the touched sectors,
  writes the image, optionally verifies and resets;
* ``flash erase_sector 0 0 last`` - erase all of bank 0 (whole chip);
* ``reset run`` / ``shutdown``.

pyOCD sub-commands: ``pyocd flash``, ``pyocd erase --chip``, ``pyocd reset``,
``pyocd gdbserver``.
"""

from __future__ import annotations

import subprocess
from typing import Callable

from forgem.core.project import DebugSettings, Project, Target
from forgem.core.settings import Settings
from forgem.core.toolchain import Toolchain


class FlashError(Exception):
    pass


#: Probe values meaning "no board: run in the simulator" ("qemu" is the older name).
SIMULATOR_PROBES = ("simulator", "qemu")


def _tcl_quote(path: str) -> str:
    """Quote a path for use inside an OpenOCD (Tcl) command."""
    return "{" + path + "}" if " " in path or "\\" in path else path


def _openocd_base(tc: Toolchain, dbg: DebugSettings, settings: Settings | None) -> list[str]:
    if not tc.openocd:
        raise FlashError("OpenOCD was not found. Install it ('sudo apt install openocd') or set its path in Settings.")
    argv = [tc.openocd]
    if settings and settings.openocd_scripts_dir:
        argv += ["-s", settings.openocd_scripts_dir]
    if dbg.interface_cfg:
        argv += ["-f", dbg.interface_cfg]
    if dbg.target_cfg:
        argv += ["-f", dbg.target_cfg]
    if dbg.adapter_speed_khz:
        argv += ["-c", f"adapter speed {dbg.adapter_speed_khz}"]
    argv += list(dbg.extra_args)
    return argv


def _pyocd_base(tc: Toolchain, dbg: DebugSettings, sub: str) -> list[str]:
    if not tc.pyocd:
        raise FlashError("pyOCD was not found. Install it with 'pip install pyocd' or set its path in Settings.")
    argv = [tc.pyocd, sub]
    if dbg.pyocd_target:
        argv += ["-t", dbg.pyocd_target]
    if dbg.adapter_speed_khz:
        argv += ["-f", f"{dbg.adapter_speed_khz}k"]
    argv += list(dbg.extra_args)
    return argv


def flash_command(project: Project, tc: Toolchain, target: Target | None = None,
                  settings: Settings | None = None, image: str | None = None,
                  erase_chip: bool | None = None, verify: bool | None = None,
                  reset: bool | None = None) -> list[str]:
    """argv that programs the target's image (ELF by default)."""
    target = target or project.target()
    dbg = target.debug
    image = image or project.elf_path(target)
    if dbg.probe in SIMULATOR_PROBES:
        raise FlashError("The simulator has no board to program: use Start Debug, which loads the program "
                         "into the simulated chip (or choose a real probe in Project Options).")
    erase_chip = dbg.erase_chip if erase_chip is None else erase_chip
    verify = dbg.verify if verify is None else verify
    reset = dbg.reset_after_flash if reset is None else reset
    if dbg.probe == "pyocd":
        argv = _pyocd_base(tc, dbg, "flash")
        argv += ["--erase", "chip" if erase_chip else "sector"]
        if not reset:
            argv.append("--no-reset")
        return argv + [image]
    argv = _openocd_base(tc, dbg, settings)
    if erase_chip:
        argv += ["-c", "init", "-c", "reset halt", "-c", "flash erase_sector 0 0 last"]
    prog = f"program {_tcl_quote(image)}"
    if verify:
        prog += " verify"
    if reset:
        prog += " reset"
    argv += ["-c", prog + " exit"]
    return argv


def erase_command(project: Project, tc: Toolchain, target: Target | None = None,
                  settings: Settings | None = None) -> list[str]:
    """argv that mass-erases the flash."""
    target = target or project.target()
    dbg = target.debug
    if dbg.probe in SIMULATOR_PROBES:
        raise FlashError("The simulator has no flash to erase.")
    if dbg.probe == "pyocd":
        return _pyocd_base(tc, dbg, "erase") + ["--chip"]
    return _openocd_base(tc, dbg, settings) + [
        "-c", "init", "-c", "reset halt", "-c", "flash erase_sector 0 0 last", "-c", "shutdown"]


def reset_command(project: Project, tc: Toolchain, target: Target | None = None,
                  settings: Settings | None = None) -> list[str]:
    """argv that resets the target and lets it run."""
    target = target or project.target()
    dbg = target.debug
    if dbg.probe in SIMULATOR_PROBES:
        raise FlashError("The simulator is reset from the debugger (Reset Target while debugging).")
    if dbg.probe == "pyocd":
        return _pyocd_base(tc, dbg, "reset")
    return _openocd_base(tc, dbg, settings) + ["-c", "init", "-c", "reset run", "-c", "shutdown"]


def gdbserver_command(project: Project, tc: Toolchain, target: Target | None = None,
                      settings: Settings | None = None) -> list[str]:
    """argv that starts a GDB server on ``debug.gdb_port`` and keeps running."""
    target = target or project.target()
    dbg = target.debug
    if dbg.probe in SIMULATOR_PROBES:
        from forgem.core.simulator import SimulatorError, plan_simulation
        try:
            return plan_simulation(project, target, tc).argv
        except SimulatorError as exc:
            raise FlashError(str(exc)) from None
    if dbg.probe == "pyocd":
        return _pyocd_base(tc, dbg, "gdbserver") + ["--port", str(dbg.gdb_port), "--persist"]
    return _openocd_base(tc, dbg, settings) + [
        "-c", f"gdb_port {dbg.gdb_port}",
        # the TCL port lets ForgeM read memory while the program runs (Logic Analyzer, live RTOS graphs)
        "-c", f"tcl_port {dbg.gdb_port + 3}", "-c", "telnet_port disabled"]


def run_command(argv: list[str], emit: Callable[[str], None], cwd: str | None = None,
                timeout: float | None = 300) -> int:
    """Run a flashing tool synchronously, streaming its output lines."""
    emit("$ " + " ".join(argv))
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace")
    except OSError as exc:
        emit(f"cannot start {argv[0]}: {exc}")
        return 127
    assert proc.stdout is not None
    for line in proc.stdout:
        emit(line.rstrip("\n"))
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        emit("timed out")
        return -1
