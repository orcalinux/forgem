"""Conservative portable path checks for ForgeM-owned filesystem operations."""

from __future__ import annotations

import ntpath
import re
import stat
from pathlib import Path


def portable_component(value: str) -> str:
    if (not value or value in (".", "..") or value.endswith((".", " "))
            or re.search(r'[/\\:\x00-\x1f<>"|?*]', value)
            or ntpath.splitdrive(value)[0]
            or value.split(".", 1)[0].upper() in
            {"CON", "PRN", "AUX", "NUL", *(f"COM{number}" for number in range(1, 10)),
             *(f"LPT{number}" for number in range(1, 10))}):
        raise ValueError(f"unsafe path component: {value!r}")
    return value


def is_link(path: Path) -> bool:
    metadata = path.lstat()
    return (stat.S_ISLNK(metadata.st_mode)
            or bool(getattr(metadata, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)))


def confined_path(root: Path, candidate: Path) -> Path:
    """Require a descendant with no symlink/reparse components below a trusted root."""
    root = root.resolve(strict=True)
    candidate = candidate.absolute()
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"unsafe output path outside managed root {root}: {candidate}") from exc
    if not relative.parts or any(part in (".", "..") for part in relative.parts):
        raise ValueError(f"unsafe output path: {candidate}")
    current = root
    for part in relative.parts:
        current /= portable_component(part)
        try:
            if is_link(current):
                raise ValueError(f"unsafe linked path: {current}")
        except FileNotFoundError:
            continue
    if not candidate.resolve().is_relative_to(root):
        raise ValueError(f"unsafe resolved output path: {candidate}")
    return candidate
