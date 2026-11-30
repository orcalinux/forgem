"""Bounded C/C++ source-context discovery backed by debugger and ELF metadata.

This is deliberately not an expression evaluator or preprocessor. Only identifiers
confirmed as frame variables or load-image objects become candidates. Source text
never becomes a debugger command, and automatic reads never follow pointers.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os
import re

from forgem.debug.variables import SymbolEntry

MAX_AUTOS = 8
MAX_SOURCE_BYTES = 512 * 1024
TOKEN = re.compile(r"[A-Za-z_]\w*")
IGNORED = re.compile(
    r"/\*[\s\S]*?\*/|//[^\n]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|"
    r"^[ \t]*\#(?:[^\n\\]|\\[^\n]|\\\n)*", re.MULTILINE)


@dataclass(frozen=True)
class ContextVariable:
    name: str
    expression: str
    scope: str
    file: str = ""
    address: int | None = None


@lru_cache(maxsize=2)
def _source_lines(source: str):
    macros = frozenset(re.findall(r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)", source, re.MULTILINE))
    clean = IGNORED.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), source)
    return clean.splitlines(), macros


def source_identifiers(source: str, line: int, radius: int = 2) -> list[str]:
    """Nearest statement first; reuse lexical data while stepping through a file."""
    lines, macros = _source_lines(source)
    if line < 1 or line > len(lines):
        return []
    found = []
    offsets = [0] + [offset for step in range(1, radius + 1) for offset in (-step, step)]
    for offset in offsets:
        index = line - 1 + offset
        if not 0 <= index < len(lines):
            continue
        text = lines[index]
        for match in TOKEN.finditer(text):
            before = text[:match.start()].rstrip()
            after = text[match.end():].lstrip()
            if before.endswith((".", "->", "::")) or after.startswith(("(", "::")):
                continue
            if match.group() not in macros and match.group() not in found:
                found.append(match.group())
    return found


def image_backed(entry: SymbolEntry, elf) -> bool:
    """Read only an object inside a real ELF load segment, outside MMIO/system space."""
    if elf is None or not TOKEN.fullmatch(entry.name) or not entry.expression or entry.size <= 0:
        return False
    if entry.scope == "static" and not re.fullmatch(r"[\w .+-]+", entry.file):
        return False
    end = entry.address + entry.size
    if entry.address < 0 or end > 0x40000000:
        return False
    return any(segment.vaddr <= entry.address and end <= segment.vaddr + segment.memsz
               for segment in elf.segments)


def discover(source: str, frame: dict, frame_variables: list, entries: list[SymbolEntry], elf,
             limit: int = MAX_AUTOS) -> list[ContextVariable]:
    """Join source tokens with known variables. A local name shadows an ELF object."""
    try:
        line = int(frame.get("line", 0))
    except (ValueError, TypeError):
        return []
    filename = os.path.basename(str(frame.get("fullname") or frame.get("file") or ""))
    if not filename.lower().endswith((".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx")):
        return []
    local = {variable.name: variable for variable in frame_variables}
    symbols = {}
    for entry in entries:
        if not image_backed(entry, elf) or entry.scope == "function static":
            continue
        if entry.scope == "static" and entry.file != filename:
            continue
        previous = symbols.get(entry.name)
        if previous is None or entry.scope == "static":
            symbols[entry.name] = entry
    result = []
    for name in source_identifiers(source, line):
        if name in local:
            variable = local[name]
            result.append(ContextVariable(name, name, "argument" if variable.is_arg else "local", filename))
        elif name in symbols:
            entry = symbols[name]
            result.append(ContextVariable(name, entry.expression, entry.scope, entry.file, entry.address))
        if len(result) >= limit:
            break
    return result
