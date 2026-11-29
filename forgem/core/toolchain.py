"""Find the external tools ForgeM drives: GCC, binutils, GDB, OpenOCD, pyOCD.

Search order for each tool:

1. an explicit path from :class:`~forgem.core.settings.Settings`
   (``toolchain_dir``, ``gdb_path``, ``openocd_path``, ``pyocd_path``);
2. the ``PATH``;
3. well-known install folders for the platform: ``/opt/*arm*/bin`` and xPack
   folders on Linux, ``/Applications/ArmGNUToolchain`` and Homebrew on macOS,
   ``Program Files\\Arm GNU Toolchain`` and xPack folders on Windows.

On Windows a tool name is also tried with ``.exe``.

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


def candidate_patterns(platform: str | None = None, env: dict | None = None) -> list[str]:
    """Glob patterns of the folders where Arm toolchains, OpenOCD and friends usually land."""
    import sys
    plat = platform or sys.platform
    env = os.environ if env is None else env
    home = os.path.expanduser("~")
    common = [
        os.path.join(home, ".platformio", "packages", "toolchain-gccarmnoneeabi", "bin"),
        os.path.join(home, ".platformio", "packages", "tool-openocd", "bin"),
    ]
    if plat.startswith("win"):
        roots = [env.get("ProgramFiles", r"C:\Program Files"), env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
        appdata = env.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        local = env.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        pats = []
        for r in roots:
            pats += [os.path.join(r, "Arm GNU Toolchain arm-none-eabi", "*", "bin"),
                     os.path.join(r, "Arm", "GNU Toolchain mingw-w64-*-arm-none-eabi", "bin"),
                     os.path.join(r, "GNU Arm Embedded Toolchain", "*", "bin"),
                     os.path.join(r, "xPacks", "*", "*", "bin"),
                     os.path.join(r, "OpenOCD*", "bin")]
        pats += [os.path.join(appdata, "xPacks", "@xpack-dev-tools", "*", "*", ".content", "bin"),
                 os.path.join(local, "xPacks", "@xpack-dev-tools", "*", "*", ".content", "bin"),
                 r"C:\msys64\mingw64\bin", r"C:\msys64\usr\bin"]
        return pats + common
    if plat == "darwin":
        return ["/Applications/ArmGNUToolchain/*/arm-none-eabi/bin", "/opt/homebrew/bin", "/usr/local/bin",
                "/opt/homebrew/opt/*arm*/bin", "/usr/local/opt/*arm*/bin",
                f"{home}/Library/xPacks/@xpack-dev-tools/*/*/.content/bin",
                f"{home}/.local/xPacks/@xpack-dev-tools/*/*/.content/bin"] + common
    return ["/opt/*arm*/bin", "/opt/*/arm-none-eabi/bin", "/opt/gcc-arm*/bin",
            "/usr/local/*arm*/bin", f"{home}/.local/bin",
            f"{home}/.local/xPacks/@xpack-dev-tools/*/*/.content/bin",
            f"{home}/opt/*arm*/bin"] + common


def _candidate_dirs() -> list[str]:
    """Existing folders from :func:`candidate_patterns`, newest version first."""
    dirs: list[str] = []
    for pat in candidate_patterns():
        dirs.extend(sorted(glob.glob(pat), reverse=True))
    return [d for d in dirs if os.path.isdir(d)]


def _executable_in(folder: str, name: str) -> str:
    """``folder/name`` (or ``name.exe`` on Windows) when it is a runnable file, else ``""``."""
    names = [name]
    if os.name == "nt" and not name.lower().endswith(".exe"):
        names.insert(0, name + ".exe")
    for n in names:
        p = os.path.join(folder, n)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return ""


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
            p = _executable_in(d, n)
            if p:
                return p
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    for d in _candidate_dirs():
        for n in names:
            p = _executable_in(d, n)
            if p:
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
            "(Linux: 'sudo apt install gcc-arm-none-eabi'; macOS: 'brew install --cask gcc-arm-embedded'; "
            "Windows: the installer from developer.arm.com) or set its folder in Settings.")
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
