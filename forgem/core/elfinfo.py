"""Read the parts of an ELF file that matter for checking Cortex-M firmware.

Pure Python, no external tools: it follows the public ELF specification
(32-bit, little-endian, as produced by ``arm-none-eabi-gcc``).  Used by
:mod:`forgem.core.checker` to answer questions such as "does the program fit
the chip?" and "does the vector table point at sensible addresses?".

Also contains small readers for Intel HEX and raw ``.bin`` images so the
checker can confirm they hold exactly the bytes the ELF says will be
programmed.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

EM_ARM = 40
PT_LOAD = 1
SHT_SYMTAB = 2
SHT_NOBITS = 8
SHF_WRITE = 0x1
SHF_ALLOC = 0x2
SHF_EXECINSTR = 0x4
STT_FUNC = 2
STT_FILE = 4
STT_OBJECT = 1
STB_LOCAL = 0
STB_GLOBAL = 1


class ElfError(ValueError):
    pass


#: Largest flat image built in memory (a real MCU's flash is far smaller).
MAX_FLAT_IMAGE = 64 * 1024 * 1024


@dataclass
class Segment:
    vaddr: int      # where it lives while running (VMA)
    paddr: int      # where it is stored / programmed (LMA)
    filesz: int     # bytes stored in the file (programmed into flash)
    memsz: int      # bytes occupied at run time (filesz + zero fill)
    flags: int
    data: bytes = b""

    @property
    def writable(self) -> bool:
        return bool(self.flags & 0x2)


@dataclass
class Section:
    name: str
    type: int
    flags: int
    addr: int
    offset: int
    size: int

    @property
    def alloc(self) -> bool:
        return bool(self.flags & SHF_ALLOC)


@dataclass
class Symbol:
    name: str
    value: int
    size: int
    type: int
    binding: int = STB_GLOBAL
    file: str = ""


@dataclass
class ElfImage:
    machine: int
    entry: int
    flags: int
    segments: list[Segment] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    symbols: dict[str, Symbol] = field(default_factory=dict)
    objects: list[Symbol] = field(default_factory=list)   # every STT_OBJECT symbol, with binding + file
    raw: bytes = b""

    def section(self, name: str) -> Section | None:
        return next((s for s in self.sections if s.name == name), None)

    def section_data(self, name: str) -> bytes:
        s = self.section(name)
        if s is None or s.type == SHT_NOBITS:
            return b""
        return self.raw[s.offset:s.offset + s.size]

    @property
    def is_arm(self) -> bool:
        return self.machine == EM_ARM

    @property
    def hard_float(self) -> bool:
        """EF_ARM_ABI_FLOAT_HARD (0x400) is set by -mfloat-abi=hard."""
        return bool(self.flags & 0x400)

    def load_image(self) -> dict[int, bytes]:
        """What a programmer writes: {load address: bytes} for every non-empty PT_LOAD."""
        return {s.paddr: s.data for s in self.segments if s.filesz}

    def lma_of(self, vaddr: int) -> int:
        """Load address for a run-time address (they differ for ``.data``)."""
        for seg in self.segments:
            if seg.vaddr <= vaddr < seg.vaddr + max(seg.memsz, 1):
                return seg.paddr + (vaddr - seg.vaddr)
        return vaddr

    def section_image(self) -> dict[int, bytes]:
        """Programmed bytes as ``objcopy`` sees them: every allocated section
        that has contents, at its load address.  (Segments can also cover
        reserved gaps, which objcopy leaves out.)"""
        out = {}
        for s in self.sections:
            if s.alloc and s.type != SHT_NOBITS and s.size:
                out[self.lma_of(s.addr)] = self.raw[s.offset:s.offset + s.size]
        return out

    def flat_image(self, by_section: bool = False) -> tuple[int, bytes]:
        """The programmed bytes as one block (gaps filled with 0x00, like ``objcopy -O binary``)."""
        img = self.section_image() if by_section else self.load_image()
        if not img:
            return 0, b""
        start = min(img)
        end = max(a + len(d) for a, d in img.items())
        if end - start > MAX_FLAT_IMAGE:
            raise ElfError(f"programmed areas span {end - start:#x} bytes (0x{start:08X}-0x{end:08X}); "
                           "a flat binary would be impractically large")
        buf = bytearray(end - start)
        for a, d in img.items():
            buf[a - start:a - start + len(d)] = d
        return start, bytes(buf)

    def read(self, address: int, length: int) -> bytes | None:
        """Bytes stored at a *load* address, or None if not in the file."""
        for a, d in self.load_image().items():
            if a <= address and address + length <= a + len(d):
                return d[address - a:address - a + length]
        return None


def parse_elf(data: bytes) -> ElfImage:
    """Parse a 32-bit little-endian ELF (the only kind Cortex-M toolchains make)."""
    if len(data) < 52 or data[:4] != b"\x7fELF":
        raise ElfError("not an ELF file")
    if data[4] != 1:
        raise ElfError("not a 32-bit ELF (Cortex-M firmware is always 32-bit)")
    if data[5] != 1:
        raise ElfError("not a little-endian ELF")
    (e_type, e_machine, _ver, e_entry, e_phoff, e_shoff, e_flags, _ehsize, e_phentsize, e_phnum,
     e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
    img = ElfImage(machine=e_machine, entry=e_entry, flags=e_flags, raw=data)

    def need(off: int, size: int) -> None:
        if off < 0 or off + size > len(data):
            raise ElfError("ELF file is truncated or corrupt")

    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        need(off, 32)
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, _al = struct.unpack_from("<8I", data, off)
        if p_type != PT_LOAD:
            continue
        need(p_offset, p_filesz)
        img.segments.append(Segment(p_vaddr, p_paddr, p_filesz, p_memsz, p_flags,
                                    data[p_offset:p_offset + p_filesz]))

    raw_sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        need(off, 40)
        raw_sections.append(struct.unpack_from("<10I", data, off))
    names = b""
    if raw_sections and e_shstrndx < len(raw_sections):
        s = raw_sections[e_shstrndx]
        need(s[4], s[5])
        names = data[s[4]:s[4] + s[5]]

    def cstr(table: bytes, idx: int) -> str:
        end = table.find(b"\0", idx)
        return table[idx:end if end >= 0 else len(table)].decode("utf-8", "replace")

    for sh in raw_sections:
        sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size = sh[:6]
        img.sections.append(Section(cstr(names, sh_name), sh_type, sh_flags, sh_addr, sh_offset, sh_size))

    for sh in raw_sections:
        if sh[1] != SHT_SYMTAB:
            continue
        current_file = ""
        sym_off, sym_size, link, entsize = sh[4], sh[5], sh[6], sh[9] or 16
        need(sym_off, sym_size)
        strtab = b""
        if link < len(raw_sections):
            st = raw_sections[link]
            need(st[4], st[5])
            strtab = data[st[4]:st[4] + st[5]]
        for j in range(sym_size // entsize):
            st_name, st_value, st_size, st_info, _other, _shndx = struct.unpack_from("<IIIBBH", data, sym_off + j * entsize)
            name = cstr(strtab, st_name)
            kind, binding = st_info & 0xF, st_info >> 4
            if kind == STT_FILE:
                current_file = name
            if name and name not in img.symbols:
                img.symbols[name] = Symbol(name, st_value, st_size, kind, binding, current_file)
            if name and kind == STT_OBJECT and st_value:
                img.objects.append(Symbol(name, st_value, st_size, kind, binding, current_file))
    return img


def read_elf(path: str) -> ElfImage:
    with open(path, "rb") as fh:
        return parse_elf(fh.read())


# --------------------------------------------------------------- Intel HEX
class HexError(ValueError):
    pass


def parse_ihex(text: str) -> dict[int, int]:
    """Parse Intel HEX into {address: byte}; every record checksum is verified."""
    mem: dict[int, int] = {}
    base = 0
    seen_eof = False
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise HexError(f"line {n}: does not start with ':'")
        try:
            raw = bytes.fromhex(line[1:])
        except ValueError:
            raise HexError(f"line {n}: not hexadecimal") from None
        if len(raw) < 5 or len(raw) != raw[0] + 5:
            raise HexError(f"line {n}: wrong length")
        if sum(raw) & 0xFF:
            raise HexError(f"line {n}: checksum mismatch")
        count, addr, rtype, payload = raw[0], (raw[1] << 8) | raw[2], raw[3], raw[4:4 + raw[0]]
        if rtype == 0x00:
            for i, b in enumerate(payload):
                mem[base + addr + i] = b
        elif rtype == 0x01:
            seen_eof = True
            break
        elif rtype == 0x02:
            base = int.from_bytes(payload, "big") << 4
        elif rtype == 0x04:
            base = int.from_bytes(payload, "big") << 16
        elif rtype in (0x03, 0x05):
            pass  # start address records
        else:
            raise HexError(f"line {n}: unknown record type {rtype:#x}")
        del count
    if not seen_eof:
        raise HexError("missing end-of-file record")
    return mem
