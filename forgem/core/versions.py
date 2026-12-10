"""Tool version parsing and ordering.

Tools do not share one version scheme: GCC prints ``14.2.1 20241119``, OpenOCD
``0.12.0+dev-...``, Renode ``v1.17.1`` plus a ``build:`` line, Debian GDB ``16.3`` inside a
distribution banner.  :class:`Version` orders release numbers numerically (``9.2`` < ``10.0``)
and pre-releases before the final release; :func:`extract` reads a tool's own banner and returns
``version=None`` whenever the text is ambiguous, so nothing downstream guesses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_PRE_RANK = {"dev": -1, "a": 0, "alpha": 0, "b": 1, "beta": 1, "pre": 1, "c": 2, "rc": 2}
_NUMBER = re.compile(r"^v?(\d+(?:\.\d+)*)(.*)$", re.IGNORECASE | re.DOTALL)
_PRE = re.compile(r"^[-._]?(dev|alpha|beta|pre|rc|a|b|c)[-._]?(\d*)(.*)$", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True, order=False)
class Version:
    release: tuple[int, ...]
    pre_rank: int = 3
    pre_number: int = 0
    local: str = ""
    text: str = ""

    @property
    def key(self) -> tuple:
        release = list(self.release)
        while len(release) > 1 and release[-1] == 0:
            release.pop()
        return (tuple(release), self.pre_rank, self.pre_number)

    @property
    def prerelease(self) -> bool:
        return self.pre_rank < 3

    @property
    def development(self) -> bool:
        return self.pre_rank == -1 or "dev" in self.local.lower() or "git" in self.local.lower()

    def __lt__(self, other: "Version") -> bool:
        return self.key < other.key

    def __le__(self, other: "Version") -> bool:
        return self.key <= other.key

    def __gt__(self, other: "Version") -> bool:
        return self.key > other.key

    def __ge__(self, other: "Version") -> bool:
        return self.key >= other.key

    def same_release(self, other: "Version") -> bool:
        return self.key == other.key

    def __str__(self) -> str:
        return self.text or ".".join(map(str, self.release))


def parse_version(text: str) -> Version | None:
    """Parse one version token (``14.2.1``, ``v1.17.1``, ``0.12.0-rc1``, ``0.12.0+dev-1``).

    Returns ``None`` for anything that is not unambiguously a version."""
    token = (text or "").strip()
    match = _NUMBER.match(token)
    if not match or len(token) > 80:
        return None
    release = tuple(int(part) for part in match.group(1).split("."))
    rest = match.group(2)
    if rest and rest[0] not in "-+_~ " and not rest[0].isalpha() and not (rest[0] == "." and rest[1:2].isalpha()):
        return None
    rank, number, local = 3, 0, rest.strip()
    pre = _PRE.match(rest) if rest else None
    if pre:
        rank = _PRE_RANK[pre.group(1).lower()]
        number = int(pre.group(2) or 0)
        local = pre.group(3).strip(" -._+")
    else:
        local = rest.lstrip("-+._~ ").strip()
    return Version(release, rank, number, local, token.lstrip("vV"))


@dataclass(frozen=True)
class VersionInfo:
    version: Version | None = None
    vendor: str = ""
    build: str = ""
    notes: tuple[str, ...] = ()


_TOKEN = r"(\d+(?:\.\d+)+[^\s]*)"


def _search(pattern: str, text: str, flags: int = re.MULTILINE) -> re.Match | None:
    return re.search(pattern, text, flags)


def _gnu_banner(output: str, name: str) -> VersionInfo:
    match = _search(rf"GNU {name}[^\n]*\)\s*{_TOKEN}", output) or _search(rf"GNU {name}\s+{_TOKEN}", output)
    if not match:
        return VersionInfo()
    vendor = _search(rf"GNU {name}[^\n(]*\(([^\n]*?)\)\s*{re.escape(match.group(1))}", output)
    build = _search(rf"{re.escape(match.group(1))}\s+(\d{{8}})\b", output)
    return VersionInfo(parse_version(match.group(1)), (vendor.group(1).strip() if vendor else ""),
                       build.group(1) if build else "")


def _gcc(output: str) -> VersionInfo:
    match = _search(rf"\)\s*{_TOKEN}", output)
    if not match:
        return VersionInfo()
    vendor = _search(r"^[^\n(]*\((.*)\)\s*\d", output)
    build = _search(rf"{re.escape(match.group(1))}\s+(\d{{8}})\b", output)
    return VersionInfo(parse_version(match.group(1)), (vendor.group(1).strip() if vendor else ""),
                       build.group(1) if build else "")


def _binutils(output: str) -> VersionInfo:
    match = _search(rf"^GNU \w+[^\n]*\)\s*{_TOKEN}", output)
    return VersionInfo(parse_version(match.group(1))) if match else VersionInfo()


def _openocd(output: str) -> VersionInfo:
    match = _search(r"Open On-Chip Debugger\s+v?(\d+\.\d+\.\d+\S*)", output)
    return VersionInfo(parse_version(match.group(1))) if match else VersionInfo()


def _pyocd(output: str) -> VersionInfo:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if len(lines) != 1:
        return VersionInfo()
    match = re.fullmatch(r"(?:pyocd\s+)?(v?\d+\.\d+(?:\.\d+)*\S*)", lines[0], re.IGNORECASE)
    return VersionInfo(parse_version(match.group(1))) if match else VersionInfo()


def _renode(output: str) -> VersionInfo:
    match = _search(r"Renode\s+v?(\d+\.\d+\.\d+(?:\.\d+)?)\b", output)
    if not match:
        return VersionInfo()
    build = _search(r"^build:\s*(\S+)", output)
    runtime = _search(r"^runtime:\s*(.+)$", output)
    notes = (f"runtime {runtime.group(1).strip()}",) if runtime else ()
    return VersionInfo(parse_version(match.group(1)), "", build.group(1) if build else "", notes)


def _qemu(output: str) -> VersionInfo:
    match = _search(r"^(.*?)QEMU emulator version\s+(\d+(?:\.\d+)+)(?:\s*\((.*)\))?", output)
    if not match:
        return VersionInfo()
    vendor = (match.group(1).strip() or (match.group(3) or "").strip())
    return VersionInfo(parse_version(match.group(2)), vendor)


def _make(output: str) -> VersionInfo:
    match = _search(r"^GNU Make\s+(\d+\.\d+(?:\.\d+)?)\b", output)
    return VersionInfo(parse_version(match.group(1))) if match else VersionInfo()


EXTRACTORS = {
    "arm-gcc": _gcc, "arm-gxx": _gcc, "arm-binutils": _binutils,
    "gdb": lambda output: _gnu_banner(output, "gdb"), "openocd": _openocd, "pyocd": _pyocd,
    "renode": _renode, "qemu": _qemu, "make": _make,
}


def extract(tool_id: str, output: str) -> VersionInfo:
    """Read ``output`` the way ``tool_id`` prints it; unknown tools and odd text give no version."""
    reader = EXTRACTORS.get(tool_id)
    return reader(output or "") if reader else VersionInfo()
