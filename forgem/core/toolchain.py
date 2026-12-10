"""Find the external tools ForgeM drives: GCC, binutils, GDB, OpenOCD, pyOCD.

Search order for each tool:

1. an explicit path from :class:`~forgem.core.settings.Settings`
   (``toolchain_dir``, ``gdb_path``, ``openocd_path``, ``pyocd_path``);
2. the absolute entries of ``PATH`` (relative and empty entries are never searched);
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


SOURCE_TEXT = {"configured": "configured in Settings", "toolchain-dir": "toolchain folder from Settings",
               "path": "PATH", "known-folder": "well-known install folder", "managed": "installed by ForgeM"}


@dataclass(frozen=True)
class Resolution:
    """Where a tool was found, or why it was not.

    ``source`` is one of ``configured``, ``toolchain-dir``, ``path``, ``known-folder`` and
    ``managed``.  ``problem`` explains an invalid explicit setting or a fallback that was used;
    ``alternatives`` lists other installations found (never silently chosen)."""

    path: str = ""
    source: str = ""
    problem: str = ""
    alternatives: tuple[str, ...] = ()


def _path_entries(env: dict | None = None) -> list[str]:
    """Absolute ``PATH`` folders only: a relative or empty entry means "the current folder",
    where a workspace could plant a program that ForgeM would then run."""
    raw = (os.environ if env is None else env).get("PATH", "")
    return [entry for entry in raw.split(os.pathsep) if entry and os.path.isabs(entry)]


def _in_path(name: str, env: dict | None = None) -> list[str]:
    names = [name]
    if os.name == "nt" and not os.path.splitext(name)[1]:
        extensions = (os.environ.get("PATHEXT") or ".EXE;.BAT;.CMD").split(";")
        names = [name + ext.lower() for ext in extensions if ext] + [name]
    found = []
    for folder in _path_entries(env):
        for candidate in names:
            path = os.path.join(folder, candidate)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                found.append(path)
                break
    return found


def _same_file(left: str, right: str) -> bool:
    try:
        return os.path.samefile(left, right)
    except OSError:
        return os.path.realpath(left) == os.path.realpath(right)


def _unique(paths: list[str], exclude: str = "") -> tuple[str, ...]:
    result: list[str] = []
    for path in paths:
        if exclude and _same_file(path, exclude):
            continue
        if not any(_same_file(path, kept) for kept in result):
            result.append(path)
    return tuple(result[:5])


def _check_explicit(explicit: str) -> tuple[str, str]:
    """(path, problem) for a path or program name the person chose in Settings."""
    expanded = os.path.expanduser(explicit)
    if os.sep in expanded or (os.altsep and os.altsep in expanded) or os.path.isabs(expanded):
        if os.path.isdir(expanded):
            return "", f"The configured path '{explicit}' is a folder, not a program."
        if not os.path.exists(expanded):
            return "", f"The configured path '{explicit}' does not exist."
        if not os.path.isfile(expanded) or not os.access(expanded, os.X_OK):
            return "", f"The configured path '{explicit}' is not an executable file."
        return os.path.abspath(expanded), ""
    found = _in_path(expanded)
    if found:
        return found[0], ""
    return "", f"The configured program '{explicit}' was not found on PATH."


def resolve_tool(names: list[str], explicit: str = "", extra_dirs: list[str] | None = None,
                 extra_source: str = "toolchain-dir") -> Resolution:
    """Find a tool and say how.

    Order: the executable chosen in Settings; ``extra_dirs`` (the toolchain folder, or ForgeM's
    own tools folder); the absolute ``PATH`` entries; well-known install folders.  A configured
    executable that is invalid is a *problem*, not a reason to run some other installation:
    the result has no path, and the other installations found are listed as ``alternatives``."""
    candidates: list[tuple[str, str]] = []
    for folder in extra_dirs or []:
        for name in names:
            path = _executable_in(folder, name)
            if path:
                candidates.append((path, extra_source))
    for name in names:
        candidates.extend((path, "path") for path in _in_path(name))
    for folder in _candidate_dirs():
        for name in names:
            path = _executable_in(folder, name)
            if path:
                candidates.append((path, "known-folder"))
    if explicit:
        path, problem = _check_explicit(explicit)
        others = _unique([c[0] for c in candidates], path)
        if path:
            return Resolution(path, "configured", "", others)
        return Resolution("", "", problem, others)
    if not candidates:
        return Resolution()
    first, source = candidates[0]
    return Resolution(first, source, "", _unique([c[0] for c in candidates], first))


def find_tool(names: list[str], explicit: str = "", extra_dirs: list[str] | None = None) -> str:
    """Return the absolute path of the first tool found, or ``""`` (see :func:`resolve_tool`)."""
    return resolve_tool(names, explicit, extra_dirs).path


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
    #: How each tool attribute was resolved (see :class:`Resolution`).
    resolutions: dict[str, Resolution] = field(default_factory=dict)

    @property
    def can_build(self) -> bool:
        return bool(self.gcc and self.objcopy)

    def summary(self) -> list[tuple[str, str]]:
        """(tool, path-or-'not found') pairs for display."""
        return [(k, getattr(self, k) or "not found")
                for k in ("gcc", "gxx", "objcopy", "size", "objdump", "gdb", "openocd", "pyocd", "qemu", "renode", "make")]


def detect(settings: Settings | None = None) -> Toolchain:
    """Locate every tool using the user's settings and the system PATH.

    Filesystem only (no program is run), so it is cheap; versions and features are read by
    :mod:`forgem.core.health`.  An invalid executable chosen in Settings is reported in
    :attr:`Toolchain.problems` and the tool stays "not found"; it is never replaced silently."""
    s = settings or Settings.load()
    pre = s.toolchain_prefix or "arm-none-eabi-"
    toolchain_dir = os.path.expanduser(s.toolchain_dir) if s.toolchain_dir else ""
    dirs = [toolchain_dir] if toolchain_dir else []
    tc = Toolchain(prefix=pre)
    notes: list[str] = []
    if toolchain_dir and not os.path.isdir(toolchain_dir):
        notes.append(f"The toolchain folder '{s.toolchain_dir}' set in Settings does not exist; "
                     "other locations are used instead.")

    def resolve(attr: str, names: list[str], explicit: str = "", folders: list[str] | None = None,
                source: str = "toolchain-dir") -> None:
        found = resolve_tool(names, explicit, folders, source)
        setattr(tc, attr, found.path)
        tc.resolutions[attr] = found
        if found.problem:
            notes.append(found.problem)
        if folders is dirs and dirs and found.path and found.source != "toolchain-dir":
            notes.append(f"{names[0]} is not in the toolchain folder '{s.toolchain_dir}'; "
                         f"using the one from {SOURCE_TEXT.get(found.source, found.source)}.")

    resolve("gcc", [pre + "gcc"], folders=dirs)
    resolve("gxx", [pre + "g++"], folders=dirs)
    resolve("objcopy", [pre + "objcopy"], folders=dirs)
    resolve("size", [pre + "size"], folders=dirs)
    resolve("objdump", [pre + "objdump"], folders=dirs)
    resolve("gdb", [pre + "gdb", "gdb-multiarch", pre + "gdb-py"], s.gdb_path, dirs)
    resolve("openocd", ["openocd"], s.openocd_path)
    resolve("pyocd", ["pyocd"], s.pyocd_path)
    from forgem.core.simulator import managed_qemu_dirs, managed_renode_dirs
    resolve("qemu", ["qemu-system-arm"], s.qemu_path, managed_qemu_dirs(), "managed")
    resolve("renode", ["renode"], s.renode_path, managed_renode_dirs(), "managed")
    resolve("make", ["make", "gmake"])
    tc.problems.extend(notes)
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
    """First line of ``<tool> --version`` (or an error text), read through the bounded probe."""
    if not path:
        return "not found"
    from forgem.core.probe import ProbeOutcome, run_probe
    result = run_probe([path, "--version"], timeout)
    if result.outcome is ProbeOutcome.NOT_STARTED:
        return f"error: {result.error}"
    if result.outcome in (ProbeOutcome.TIMEOUT, ProbeOutcome.CANCELLED):
        return f"error: no answer within {timeout:g} s"
    return result.first_line or "(no version output)"
