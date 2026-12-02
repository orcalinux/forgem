"""Workspace trust: which parts of a project make ForgeM's tools run code from the project.

Building a project compiles its sources; it does not run them on this computer.  A few
settings and files change that: they make a program that ForgeM starts (GCC, the linker,
OpenOCD, pyOCD) load or execute something the project supplies.  A downloaded project
could use them to run anything as you.  :func:`findings` lists them with the reason, and a
project is *trusted* when every finding is one you have accepted before (:func:`fingerprint`):
removing a setting or copying a target keeps the trust, adding a new one asks again.

Deliberately not findings (see ``docs/security/THREAT_MODEL.md``):

* ``.gdbinit`` in the project: ForgeM starts GDB with ``-nx``, so it is never read, and
  GDB's default auto-load safe-path refuses ``*-gdb.py`` scripts next to the ELF.
* Renode platforms: ForgeM generates the script and uses only Renode's own platform files.
* Include paths, defines, libraries and the linker script: they shape the firmware but do
  not make a host program run project code.

The trust store lives in the user's settings, never in the project, so a project cannot
mark itself trusted.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

FLAG_LISTS = ("c_flags", "cxx_flags", "asm_flags", "ld_flags")
PYOCD_FILES = ("pyocd_user.py", ".pyocd_user.py", "pyocd.yaml", "pyocd.yml", ".pyocd.yaml", ".pyocd.yml")
LABELS = {"optimization": "Optimization", "c_flags": "C flags", "cxx_flags": "C++ flags",
          "asm_flags": "Assembler flags",
          "ld_flags": "Linker flags", "debug.extra_args": "Probe arguments",
          "debug.interface_cfg": "OpenOCD interface script", "debug.target_cfg": "OpenOCD target script"}


@dataclass(frozen=True)
class Finding:
    target: str           # build target name, or "" for a file in the project folder
    setting: str          # e.g. "c_flags", "debug.extra_args", "pyocd_user.py"
    value: str
    reason: str

    @property
    def key(self) -> str:
        """Identity for trust: the setting and its value, whichever target holds it."""
        return "\x1f".join((self.setting.split(".")[-1], self.value))

    @property
    def where(self) -> str:
        """Where the user finds it: "Debug · C flags", or "File in the project folder"."""
        label = LABELS.get(self.setting)
        if label is None:
            return "File in the project folder"
        return f"{self.target} · {label}" if self.target else label

    def describe(self) -> str:
        return f"{self.value} ({self.where}) — {self.reason}"


def _inside(directory: str, path: str) -> bool:
    if not directory:
        return False
    root = os.path.realpath(directory)
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(root, path))
    return full == root or full.startswith(root + os.sep)


def _project_file(directory: str, name: str) -> bool:
    """The tool would find ``name`` in the project folder (its working directory)."""
    if not directory or not name:
        return False
    path = name if os.path.isabs(name) else os.path.join(directory, name)
    return _inside(directory, path) and os.path.isfile(path)


def flag_findings(flags: list[str], directory: str = "") -> list[tuple[str, str]]:
    """(flag, reason) for compiler and linker options that run or load other programs."""
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(flags):
        flag = str(flags[i])
        nxt = str(flags[i + 1]) if i + 1 < len(flags) else ""
        if flag == "-wrapper":
            out.append((f"{flag} {nxt}".strip(), "GCC runs this program in place of each compiler step"))
            i += 1
        elif flag.startswith("-fplugin") or flag.startswith("-iplugindir"):
            out.append((flag, "loads a plugin library into the compiler"))
        elif flag.startswith("-B"):
            value = flag[2:] or nxt
            out.append((f"-B{value}" if flag == "-B" else flag,
                        "GCC looks for its own programs (cc1, as, ld) in this folder first"))
            if flag == "-B":
                i += 1
        elif flag.lstrip("-") in ("specs",) or flag.lstrip("-").startswith("specs="):
            value = flag.split("=", 1)[1] if "=" in flag else nxt
            if "/" in value or os.sep in value or _project_file(directory, value):
                out.append((f"{flag} {value}".strip() if "=" not in flag else flag,
                            "a spec file can replace the programs GCC runs"))
            if "=" not in flag:
                i += 1
        elif flag.startswith("@"):
            out.append((flag, "reads more options from a file, which may contain any of these"))
        elif flag.startswith("--ld-path") or flag.startswith("-fuse-ld=/"):
            value = f"{flag} {nxt}".strip() if flag == "--ld-path" else flag
            out.append((value, "runs this program as the linker"))
            if flag == "--ld-path":
                i += 1
        elif ("-plugin" in flag and flag.startswith("-Wl,")) or (flag == "-Xlinker" and "plugin" in nxt):
            out.append((flag if flag.startswith("-Wl,") else f"{flag} {nxt}", "loads a plugin library into the linker"))
        i += 1
    return out


def findings(project) -> list[Finding]:
    """Everything in ``project`` that makes a tool ForgeM starts run code the project supplies."""
    directory = getattr(project, "directory", "") or ""
    found: list[Finding] = []
    probes: set[str] = set()
    for target in getattr(project, "targets", []) or []:
        for flag, reason in flag_findings([target.optimization], directory):
            found.append(Finding(target.name, "optimization", flag, reason))
        for name in FLAG_LISTS:
            for flag, reason in flag_findings(list(getattr(target, name, []) or []), directory):
                found.append(Finding(target.name, name, flag, reason))
        dbg = target.debug
        probes.add(dbg.probe)
        if dbg.extra_args and dbg.probe in ("openocd", "pyocd"):
            reason = ("passed to OpenOCD as they are; -c and -f run OpenOCD commands and scripts"
                      if dbg.probe == "openocd" else "passed to pyOCD as they are; --script runs a Python file")
            found.append(Finding(target.name, "debug.extra_args", " ".join(map(str, dbg.extra_args)), reason))
        if dbg.probe == "openocd":
            for name in ("interface_cfg", "target_cfg"):
                cfg = getattr(dbg, name)
                if _project_file(directory, cfg):
                    found.append(Finding(target.name, f"debug.{name}", cfg,
                                         "an OpenOCD script (a Tcl program) from the project folder"))
            if not dbg.interface_cfg and not dbg.target_cfg and _project_file(directory, "openocd.cfg"):
                found.append(Finding(target.name, "openocd.cfg", "openocd.cfg",
                                     "OpenOCD runs this script from the project folder when no "
                                     "interface or target script is set"))
    if "pyocd" in probes:
        for name in PYOCD_FILES:
            if _project_file(directory, name):
                reason = ("pyOCD runs this Python script automatically" if name.endswith(".py")
                          else "pyOCD reads this configuration, which can name a user script")
                found.append(Finding("", name, name, reason))
    return sorted(set(found), key=lambda f: (f.target, f.setting, f.value))


def _digest(finding: Finding) -> str:
    return hashlib.sha256(finding.key.encode("utf-8")).hexdigest()[:24]


def fingerprint(found: list[Finding]) -> str:
    """The accepted findings, one short digest each (comma-separated, sorted)."""
    return ",".join(sorted({_digest(f) for f in found}))


def project_key(project) -> str:
    path = getattr(project, "path", "") or ""
    return os.path.realpath(path) if path else ""


def is_trusted(project, store: dict, found: list[Finding] | None = None) -> bool:
    """True when nothing needs trust, or the user accepted exactly these findings."""
    found = findings(project) if found is None else found
    if not found:
        return True
    key = project_key(project)
    accepted = set(filter(None, str(store.get(key, "")).split(","))) if key else set()
    return all(_digest(f) in accepted for f in found)


def trust(project, store: dict, found: list[Finding] | None = None) -> None:
    """Accept the current findings (they replace what was accepted before)."""
    found = findings(project) if found is None else found
    key = project_key(project)
    if not key:
        return
    if found:
        store[key] = fingerprint(found)
    else:
        store.pop(key, None)


def summary(found: list[Finding], limit: int = 8) -> str:
    lines = ["• " + f.describe() for f in found[:limit]]
    if len(found) > limit:
        lines.append(f"• and {len(found) - limit} more")
    return "\n".join(lines)
