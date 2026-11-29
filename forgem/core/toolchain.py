"""Find the external tools ForgeM drives: GCC, binutils, GDB, OpenOCD, pyOCD.

Search order for each tool:

1. an explicit path from :class:`~forgem.core.settings.Settings`
   (``toolchain_dir``, ``gdb_path``, ``openocd_path``, ``pyocd_path``);
2. the ``PATH``;
3. well-known install folders (``/opt/*arm*/bin``, xPack folders,
   ``~/.local/bin``...).

:func:`detect` returns a :class:`Toolchain` whose attributes are absolute
paths (or ``""`` when a tool was not found), so the rest of the code never
calls :func:`shutil.which` itself.
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
from dataclasses import dataclass, field

from forgem.core.settings import Settings


def _candidate_dirs() -> list[str]:
    """Common places where Arm GNU toolchains end up on Linux."""
    home = os.path.expanduser("~")
    patterns = [
        "/opt/*arm*/bin", "/opt/*/arm-none-eabi/bin", "/opt/gcc-arm*/bin",
        "/usr/local/*arm*/bin", f"{home}/.local/bin",
        f"{home}/.local/xPacks/@xpack-dev-tools/*/*/.content/bin",
        f"{home}/opt/*arm*/bin", f"{home}/.platformio/packages/toolchain-gccarmnoneeabi/bin",
        f"{home}/.platformio/packages/tool-openocd/bin",
    ]
    dirs: list[str] = []
    for pat in patterns:
        dirs.extend(sorted(glob.glob(pat), reverse=True))  # newest version first
    return [d for d in dirs if os.path.isdir(d)]


def find_tool(names: list[str], explicit: str = "", extra_dirs: list[str] | None = None) -> str:
    """Return the absolute path of the first tool found, or ``""``."""
    if explicit:
        explicit = os.path.expanduser(explicit)
        if os.path.isfile(explicit) and os.access(explicit, os.X_OK):
            return os.path.abspath(explicit)
        found = shutil.which(explicit)
        if found:
            return found
    for d in extra_dirs or []:
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    for d in _candidate_dirs():
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
    return ""


@dataclass
class Toolchain:
    """Absolute paths of the tools (``""`` = not found)."""

    gcc: str = ""
    gxx: str = ""
    objcopy: str = ""
    size: str = ""
    objdump: str = ""
    gdb: str = ""
    openocd: str = ""
    pyocd: str = ""
    #: QEMU for Arm, used as the simulator.
    qemu: str = ""
    #: Renode, the whole-chip simulator (preferred when it models the device).
    renode: str = ""
    make: str = ""
    prefix: str = "arm-none-eabi-"
    problems: list[str] = field(default_factory=list)

    @property
    def can_build(self) -> bool:
        return bool(self.gcc and self.objcopy)

    def summary(self) -> list[tuple[str, str]]:
        """(tool, path-or-'not found') pairs for display."""
        return [(k, getattr(self, k) or "not found")
                for k in ("gcc", "gxx", "objcopy", "size", "objdump", "gdb", "openocd", "pyocd", "qemu", "renode", "make")]


def detect(settings: Settings | None = None) -> Toolchain:
    """Locate every tool using the user's settings and the system PATH."""
    s = settings or Settings.load()
    pre = s.toolchain_prefix or "arm-none-eabi-"
    dirs = [os.path.expanduser(s.toolchain_dir)] if s.toolchain_dir else []
    tc = Toolchain(prefix=pre)
    tc.gcc = find_tool([pre + "gcc"], extra_dirs=dirs)
    tc.gxx = find_tool([pre + "g++"], extra_dirs=dirs)
    tc.objcopy = find_tool([pre + "objcopy"], extra_dirs=dirs)
    tc.size = find_tool([pre + "size"], extra_dirs=dirs)
    tc.objdump = find_tool([pre + "objdump"], extra_dirs=dirs)
    tc.gdb = find_tool([pre + "gdb", "gdb-multiarch", pre + "gdb-py"], explicit=s.gdb_path, extra_dirs=dirs)
    tc.openocd = find_tool(["openocd"], explicit=s.openocd_path)
    tc.pyocd = find_tool(["pyocd"], explicit=s.pyocd_path)
    from forgem.core.simulator import managed_qemu_dirs
    tc.qemu = find_tool(["qemu-system-arm"], explicit=s.qemu_path, extra_dirs=managed_qemu_dirs())
    from forgem.core.simulator import managed_renode_dirs
    tc.renode = find_tool(["renode"], explicit=s.renode_path, extra_dirs=managed_renode_dirs())
    tc.make = find_tool(["make", "gmake"])
    if not tc.gcc:
        tc.problems.append(
            f"{pre}gcc was not found. Install the Arm GNU Toolchain "
            "(e.g. 'sudo apt install gcc-arm-none-eabi') or set its folder in Settings.")
    if not tc.gdb:
        tc.problems.append("No GDB for Arm found (arm-none-eabi-gdb or gdb-multiarch).")
    if not tc.openocd and not tc.pyocd:
        tc.problems.append("Neither OpenOCD nor pyOCD was found - flashing/debugging is unavailable.")
    return tc


def tool_version(path: str, timeout: float = 5.0) -> str:
    """First line of ``<tool> --version`` (or an error text)."""
    if not path:
        return "not found"
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=timeout)
        text = (out.stdout or out.stderr).strip().splitlines()
        return text[0] if text else "(no version output)"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"error: {exc}"
