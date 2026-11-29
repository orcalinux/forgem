"""Write small but valid 32-bit Arm ELF files for tests (no compiler needed).

``make_elf(sections, symbols)`` lays out each section's bytes in the file,
adds one PT_LOAD program header per allocated section (with its own load
address), a ``.symtab``/``.strtab`` and a section-name table - the same
structure ``arm-none-eabi-ld`` produces, just smaller.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

SHT_PROGBITS, SHT_SYMTAB, SHT_STRTAB, SHT_NOBITS = 1, 2, 3, 8
SHF_WRITE, SHF_ALLOC, SHF_EXEC = 1, 2, 4


@dataclass
class Sec:
    name: str
    addr: int
    data: bytes = b""
    nobits_size: int = 0          # > 0 makes a NOBITS (.bss-like) section
    flags: int = SHF_ALLOC
    lma: int | None = None        # load address when different from addr (.data)


def vectors(sp: int, reset: int, count: int = 16) -> bytes:
    return struct.pack("<II", sp, reset) + struct.pack("<I", reset) * (count - 2)


def make_elf(sections: list[Sec], symbols: dict[str, int] | None = None, entry: int = 0,
             hard_float: bool = False, machine: int = 40) -> bytes:
    symbols = symbols or {}
    shstr = b"\0"
    name_off = {}
    for s in [x.name for x in sections] + [".symtab", ".strtab", ".shstrtab"]:
        name_off[s] = len(shstr)
        shstr += s.encode() + b"\0"
    strtab = b"\0"
    sym_entries = [struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0)]
    for n, v in symbols.items():
        if isinstance(v, tuple):          # (address, size): a variable (STT_OBJECT)
            sym_entries.append(struct.pack("<IIIBBH", len(strtab), v[0], v[1], 0x11, 0, 1))
        else:                             # an address: a function (STT_FUNC)
            sym_entries.append(struct.pack("<IIIBBH", len(strtab), v, 0, 0x12, 0, 1))
        strtab += n.encode() + b"\0"
    symtab = b"".join(sym_entries)

    alloc = [s for s in sections if s.flags & SHF_ALLOC]
    phoff = 52
    off = phoff + 32 * len(alloc)
    body = bytearray()
    offsets = []
    for s in sections:
        offsets.append(off + len(body))
        body += s.data
        while len(body) % 4:
            body += b"\0"
    sym_off = off + len(body)
    body += symtab
    str_off = off + len(body)
    body += strtab
    shstr_off = off + len(body)
    body += shstr
    while len(body) % 4:
        body += b"\0"
    shoff = off + len(body)

    ph = b""
    for s, o in zip(sections, offsets):
        if not s.flags & SHF_ALLOC:
            continue
        filesz = 0 if s.nobits_size else len(s.data)
        memsz = s.nobits_size or len(s.data)
        pflags = 4 | (2 if s.flags & SHF_WRITE else 0) | (1 if s.flags & SHF_EXEC else 0)
        ph += struct.pack("<8I", 1, o, s.addr, s.lma if s.lma is not None else s.addr, filesz, memsz, pflags, 4)

    sh = struct.pack("<10I", *([0] * 10))
    for s, o in zip(sections, offsets):
        typ = SHT_NOBITS if s.nobits_size else SHT_PROGBITS
        size = s.nobits_size or len(s.data)
        sh += struct.pack("<10I", name_off[s.name], typ, s.flags, s.addr, o, size, 0, 0, 4, 0)
    n = len(sections)
    sh += struct.pack("<10I", name_off[".symtab"], SHT_SYMTAB, 0, 0, sym_off, len(symtab), n + 2, 1, 4, 16)
    sh += struct.pack("<10I", name_off[".strtab"], SHT_STRTAB, 0, 0, str_off, len(strtab), 0, 0, 1, 0)
    sh += struct.pack("<10I", name_off[".shstrtab"], SHT_STRTAB, 0, 0, shstr_off, len(shstr), 0, 0, 1, 0)

    ident = b"\x7fELF" + bytes([1, 1, 1]) + bytes(9)
    header = ident + struct.pack("<HHIIIIIHHHHHH", 2, machine, 1, entry, phoff, shoff,
                                 0x05000000 | (0x400 if hard_float else 0), 52, 32, len(alloc), 40, n + 4, n + 3)
    return header + ph + bytes(body) + sh


def ihex(image: dict[int, bytes]) -> str:
    """Intel HEX text for {address: bytes} (16-byte records, type-04 base records)."""
    lines = []
    base = None
    for start in sorted(image):
        data = image[start]
        for i in range(0, len(data), 16):
            addr = start + i
            if addr >> 16 != base:
                base = addr >> 16
                rec = bytes([2, 0, 0, 4]) + base.to_bytes(2, "big")
                lines.append(":" + (rec + bytes([(-sum(rec)) & 0xFF])).hex().upper())
            chunk = data[i:i + 16]
            rec = bytes([len(chunk), (addr >> 8) & 0xFF, addr & 0xFF, 0]) + chunk
            lines.append(":" + (rec + bytes([(-sum(rec)) & 0xFF])).hex().upper())
    lines.append(":00000001FF")
    return "\n".join(lines) + "\n"
