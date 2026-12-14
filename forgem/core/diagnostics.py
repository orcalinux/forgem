"""Parse compiler / linker / size output into structured diagnostics.

GCC prints messages as ``file:line:col: severity: text``; GNU ld prints
``file:line: undefined reference to ...`` or ``ld: ... error: ...``.  The
build panel shows the parsed list and the editor draws markers from it.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

_GCC_RE = re.compile(
    r"^(?P<file>(?:[A-Za-z]:)?[^:\n]+?):(?P<line>\d+):(?:(?P<col>\d+):)?\s*"
    r"(?P<sev>fatal error|error|warning|note):\s*(?P<msg>.*)$"
)
_LD_REF_RE = re.compile(
    # newer GNU ld adds the section and offset: ``main.c:2:(.text.main+0x2): undefined reference ...``
    r"^(?P<file>(?:[A-Za-z]:)?[^:\n]+?):(?P<line>\d+):(?:\([^)\n]*\):)?\s*"
    r"(?P<msg>(?:undefined reference|multiple definition)\b.*)$"
)
_GENERIC_ERR_RE = re.compile(r"^(?P<tool>[^:\n]*(?:ld|collect2|as|gcc|g\+\+)[^:\n]*):\s*(?:(?P<sev>error|warning|fatal error):\s*)?(?P<msg>.*)$")
#: Linker/driver lines without "error:" that still mean the build failed
#: (memory region overflow, missing library, missing input file...).
_LD_FAILURE_RE = re.compile(r"error|overflowed|will not fit|cannot find|No such file|undefined reference",
                            re.IGNORECASE)
_RWX_SEGMENT_RE = re.compile(r"\bLOAD segment with RWX permissions\b")
_SIZE_RE =re.compile(r"^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([0-9a-fA-F]+)\s+(.+)$")


@dataclass
class Diagnostic:
    severity: str  # "error" | "warning" | "note"
    message: str
    file: str = ""  # absolute path when it could be resolved
    line: int = 0
    column: int = 0

    @property
    def location(self) -> str:
        if not self.file:
            return ""
        return f"{self.file}:{self.line}" + (f":{self.column}" if self.column else "")


def parse_line(text: str, cwd: str = "") -> Diagnostic | None:
    """Parse one output line; returns None for lines that are not diagnostics."""
    text = text.rstrip("\r\n")
    m = _GCC_RE.match(text)
    if m:
        sev = m.group("sev")
        sev = "error" if sev == "fatal error" else sev
        return Diagnostic(sev, m.group("msg").strip(), _resolve(m.group("file"), cwd),
                          int(m.group("line")), int(m.group("col") or 0))
    m = _LD_REF_RE.match(text)
    if m:
        return Diagnostic("error", m.group("msg").strip(), _resolve(m.group("file"), cwd), int(m.group("line")))
    m = _GENERIC_ERR_RE.match(text)
    if m and (m.group("sev") or _LD_FAILURE_RE.search(text)) and "In function" not in text:
        sev = m.group("sev") or "error"
        sev = "error" if sev == "fatal error" else sev
        msg = m.group("msg").strip()
        # Newer GNU ld (for example Arm GNU Toolchain 14.2.Rel1) warns that a
        # deeply embedded flash segment is RWX.  This is the normal layout for
        # the generated Cortex-M linker scripts, not an actionable diagnostic.
        if sev == "warning" and _RWX_SEGMENT_RE.search(msg):
            return None
        return Diagnostic(sev, msg)
    return None


def parse_output(text: str, cwd: str = "") -> list[Diagnostic]:
    """Parse a whole block of tool output."""
    result = []
    for line in text.splitlines():
        d = parse_line(line, cwd)
        if d:
            result.append(d)
    return result


def _resolve(path: str, cwd: str) -> str:
    path = path.strip()
    if not os.path.isabs(path) and cwd:
        path = os.path.join(cwd, path)
    return os.path.normpath(path)


@dataclass
class SizeInfo:
    text: int
    data: int
    bss: int

    @property
    def flash_used(self) -> int:
        return self.text + self.data

    @property
    def ram_used(self) -> int:
        return self.data + self.bss

    def describe(self, flash_size: int = 0, ram_size: int = 0) -> str:
        def pct(used, total):
            return f" ({100.0 * used / total:.1f}% of {total // 1024} KiB)" if total else ""
        return (f"Flash: {self.flash_used} bytes{pct(self.flash_used, flash_size)}   "
                f"RAM: {self.ram_used} bytes{pct(self.ram_used, ram_size)}   "
                f"[text={self.text} data={self.data} bss={self.bss}]")


def parse_size(output: str) -> SizeInfo | None:
    """Parse Berkeley-format ``arm-none-eabi-size`` output."""
    for line in output.splitlines():
        m = _SIZE_RE.match(line)
        if m:
            return SizeInfo(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None
