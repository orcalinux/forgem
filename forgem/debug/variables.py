"""Understand debugger variable values, without any Qt dependency.

GDB reports several different "no usable value" states that must never be
shown as if they were values.  This module classifies the raw text, formats
numbers for display (natural / decimal / hex / binary) using the declared
type where possible, and builds a catalogue of globals and file-scope statics
from the ELF symbol table so the UI does not have to guess.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from forgem.core.elfinfo import STB_LOCAL

OPTIMIZED = "optimized"
OUT_OF_SCOPE = "out_of_scope"
UNAVAILABLE = "unavailable"
UNINITIALIZED = "uninitialized"
ERROR = "error"
OK = "ok"

#: Text GDB prints instead of a value, and what it actually means.
_MARKERS = (
    ("<optimized out>", OPTIMIZED),
    ("<uninitialized>", UNINITIALIZED),
    ("<unavailable>", UNAVAILABLE),
    ('<value optimized out>', OPTIMIZED),
    ('no symbol "', OUT_OF_SCOPE),
    ("no symbol \"", OUT_OF_SCOPE),
    ("in current context", OUT_OF_SCOPE),
    ("not in scope", OUT_OF_SCOPE),
    ("has no member", ERROR),
    ("there is no member", ERROR),
    ("cannot access memory", UNAVAILABLE),
    ("cannot access", UNAVAILABLE),
    ("invalid cast", ERROR),
    ("cannot convert", ERROR),
    ("no such variable", OUT_OF_SCOPE),
)

#: Short label shown in the value column for each state.
LABELS = {
    OPTIMIZED: "optimized out",
    OUT_OF_SCOPE: "not in scope",
    UNAVAILABLE: "unavailable",
    UNINITIALIZED: "not initialized",
}


def classify(value: str, error: bool = False) -> str:
    """Map the text GDB sent to ok / optimized / out_of_scope / unavailable / error."""
    text = (value or "").strip()
    if error:
        return ERROR
    if not text:
        return UNAVAILABLE
    low = text.lower()
    for marker, kind in _MARKERS:
        if marker in low:
            return kind
    return OK


def display(value: str, kind: str | None = None) -> str:
    """What the value column shows: the raw value, or a short, honest marker."""
    kind = kind or classify(value)
    if kind == OK:
        return value
    return LABELS.get(kind, "unavailable")


_PLAIN_INT = re.compile(r"(?<!u)(?<!un)(?<!unsigned )\b(char|short|int|long)\b|\b(signed)\b")


def int_type(type_name: str) -> tuple[int, bool, int] | None:
    """(bits, signed, default base) for an integer type name, or None.

    Uses the declared type so display formats know the width (and therefore how
    many hex digits to print) and whether a raw value is two's complement.
    """
    name = " ".join(re.sub(r"\b(const|volatile|restrict|__restrict)\b", "", type_name or "").split())
    if not name or "[" in name or "*" in name:
        return None
    if re.fullmatch(r"_Bool|bool", name):
        return 1, False, 10
    std = re.fullmatch(r"(u?)int(8|16|32|64)_t", name)
    if std:
        return int(std.group(2)), not std.group(1), 10
    unsigned = name.startswith("unsigned") or std is not None
    if re.search(r"\bchar\b", name):
        plain = name.startswith("signed char") or not unsigned
        return 8, plain, 10
    if re.search(r"\bshort\b", name):
        return 16, not unsigned, 10
    if re.search(r"\blong long\b", name):
        return 64, not unsigned, 10
    if re.fullmatch(r"(unsigned |signed )?(int|long|long int|short int)", name):
        return 32, not unsigned, 10
    return None


def _integer(value: str) -> int | None:
    text = value.strip()
    # GDB prints integer-like chars as ``3 '\003'`` - keep the number only.
    text = re.sub(r"\s+'.*'$", "", text).replace(" ", "")
    if re.fullmatch(r"[+-]?0[bB][01]+", text):
        sign = -1 if text.startswith("-") else 1
        return sign * int(text.lstrip("+-")[2:], 2)
    try:
        return int(text, 0)
    except ValueError:
        return None


def format_value(value: str, type_name: str = "", mode: str = "natural", kind: str | None = None) -> str:
    """Render a value in *mode* (natural, decimal, hex, binary), type-aware.

    Pointer types default to hex in natural mode; integers keep GDB's decimal
    in natural mode.  Non-numeric values (structs, strings, floats) are left
    exactly as GDB printed them.
    """
    kind = kind or classify(value)
    if kind != OK:
        return display(value, kind)
    if mode == "natural":
        return value
    is_pointer = "*" in (type_name or "")
    numeric = value
    if is_pointer:
        address = re.match(r"\s*(0[xX][0-9a-fA-F]+)\b", value)
        if address:
            numeric = address.group(1)
    number = _integer(numeric)
    info = int_type(type_name)
    if number is None:
        return value
    bits = info[0] if info else (32 if is_pointer or number < 0 else max(1, number.bit_length()))
    # A narrow signed type is often printed as a raw unsigned value; show the
    # negative number it represents when the declared type says it is signed.
    if mode == "decimal" and info and info[1] and (1 << (bits - 1)) <= number < (1 << bits):
        number -= 1 << bits
    if mode == "hex":
        width = max(1, bits // 4)
        return f"0x{number & ((1 << bits) - 1):0{width}X}"
    if mode == "binary":
        if bits > 64:
            return value
        return f"0b{number & ((1 << bits) - 1):0{bits}b}"
    return str(number)


@dataclass(frozen=True)
class SymbolEntry:
    name: str
    expression: str      # how GDB must address it (statics need a 'file.c':: prefix)
    type_name: str
    address: int
    size: int
    file: str
    binding: int

    @property
    def scope(self) -> str:
        if re.search(r"\.\d+$", self.name):
            return "function static"
        return "static" if self.binding == STB_LOCAL else "global"


def catalogue(elf, limit: int = 4000) -> list[SymbolEntry]:
    """Globals and file-scope statics from the ELF symbol table, sorted by name.

    Function-scope statics appear as linker names ``name.N``. They are listed for
    discovery without an evaluable expression; inspect the original local name
    in its function frame instead of guessing a scope from the symbol table.
    """
    if elf is None:
        return []
    out: list[SymbolEntry] = []
    seen: set[tuple[str, str, int]] = set()
    objects = getattr(elf, "objects", None)
    if objects is None:                    # older ElF image objects: fall back to the name index
        objects = [s for s in elf.symbols.values() if s.type == 1]
    for sym in objects:
        key = (sym.name, sym.file, sym.binding)
        if not sym.name or key in seen or sym.name.startswith("."):
            continue
        seen.add(key)
        file = os.path.basename(sym.file) if sym.file else ""
        function_static = bool(re.search(r"\.\d+$", sym.name))
        expression = "" if function_static else sym.name
        if file and sym.binding == STB_LOCAL and not function_static:
            expression = f"'{file}'::{sym.name}"
        out.append(SymbolEntry(sym.name, expression, "", sym.value, sym.size, file, sym.binding))
        if len(out) >= limit:
            break
    out.sort(key=lambda e: e.name.lower())
    return out


def filter_entries(entries: list[SymbolEntry], query: str) -> list[SymbolEntry]:
    query = (query or "").strip().lower()
    if not query:
        return entries
    return [e for e in entries if query in e.name.lower() or query in e.file.lower()]


def expression_issue(expression: str) -> str:
    """Reject explicit writes and function calls in automatically refreshed C watches."""
    text = re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", "", expression)
    if re.search(r"\+\+|--|(?<![=!<>])=(?!=)|;|\b(new|delete|throw)\b", text):
        return "Watch expressions are read-only. Assignments and increment/decrement are not evaluated."
    functions = re.findall(r"\b([A-Za-z_$]\w*)\s*\(", text)
    if any(name not in ("sizeof", "alignof", "_Alignof", "typeof", "__typeof__") for name in functions):
        return "Function calls are not evaluated automatically. Use the Debug Console for an intentional call."
    if re.search(r"\)\s*\(", text):
        return "Indirect function calls are not evaluated automatically."
    return ""


def frame_line(frame: dict) -> str:
    """A one-line description of an MI frame ('#2 main() at main.c:31')."""
    if not frame:
        return ""
    func = frame.get("func") or "??"
    file = os.path.basename(str(frame.get("fullname") or frame.get("file") or ""))
    line = frame.get("line")
    level = frame.get("level", 0)
    where = f" at {file}:{line}" if file and line else ""
    return f"#{level} {func}(){where}"


def locals_reason(frame: dict | None, variable_count: int, halted: bool, has_session: bool) -> str:
    """An honest explanation for an empty Locals group ('' when there are variables)."""
    if variable_count:
        return ""
    if not has_session:
        return "not debugging"
    if not halted:
        return "read when halted"
    if not frame:
        return "no stack frame selected"
    if not frame.get("file") and not frame.get("fullname"):
        return "no debug information for this frame"
    return "none in this function"


@dataclass
class VarObject:
    """The parts of a GDB variable object the inspector displays."""

    name: str
    expression: str
    type: str = ""
    value: str = ""
    address: str = ""
    children: int = 0
    kind: str = OK

    @property
    def expandable(self) -> bool:
        return self.children > 0

    @property
    def shown(self) -> str:
        if self.kind != OK:
            return display(self.value, self.kind)
        return self.value
