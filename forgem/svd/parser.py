"""Parse CMSIS-SVD files into a simple peripheral/register/field tree.

SVD is a public XML format (CMSIS-SVD specification) that vendors publish
to describe a chip's memory-mapped peripherals.  ForgeM uses it for the
*Peripherals* panel: while the target is halted, the registers of each
expanded peripheral are read with GDB and decoded into fields.

Supported SVD features:

* ``derivedFrom`` on peripherals (copies registers of another peripheral);
* register *properties* inherited device -> peripheral -> register
  (``size``, ``access``, ``resetValue``);
* ``<cluster>`` elements (flattened, names prefixed ``CLUSTER_REG``);
* ``dim``/``dimIncrement``/``dimIndex`` arrays (``%s`` and ``[%s]`` names);
* field positions as ``bitOffset``/``bitWidth``, ``lsb``/``msb`` or
  ``bitRange`` ``[msb:lsb]``;
* ``enumeratedValues`` (for showing a field's symbolic value).
"""

from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


@dataclass
class Field:
    name: str
    bit_offset: int
    bit_width: int
    description: str = ""
    access: str = ""
    #: value -> enumerated name
    enums: dict[int, str] = field(default_factory=dict)
    read_action: str = ""
    modified_write_values: str = ""

    @property
    def mask(self) -> int:
        return ((1 << self.bit_width) - 1) << self.bit_offset

    def extract(self, reg_value: int) -> int:
        return (reg_value >> self.bit_offset) & ((1 << self.bit_width) - 1)

    @property
    def bit_range(self) -> str:
        msb = self.bit_offset + self.bit_width - 1
        return f"[{msb}]" if self.bit_width == 1 else f"[{msb}:{self.bit_offset}]"


@dataclass
class Register:
    name: str
    address_offset: int
    size: int = 32  # bits
    access: str = "read-write"
    reset_value: int = 0
    description: str = ""
    fields: list[Field] = field(default_factory=list)
    read_action: str = ""
    modified_write_values: str = ""

    @property
    def automatic_read_safe(self) -> bool:
        return (self.access != "write-only" and not self.read_action
                and not any(item.read_action or item.access == "write-only" for item in self.fields))

    @property
    def write_semantics(self) -> str:
        values = [self.modified_write_values, *(item.modified_write_values for item in self.fields)]
        return ", ".join(sorted({value for value in values if value})) or "ordinary whole-register write"

    @property
    def byte_size(self) -> int:
        return max(1, self.size // 8)


@dataclass
class Peripheral:
    name: str
    base_address: int
    description: str = ""
    group_name: str = ""
    registers: list[Register] = field(default_factory=list)
    derived_from: str = ""

    def register_address(self, reg: Register) -> int:
        return self.base_address + reg.address_offset

    @property
    def span(self) -> tuple[int, int]:
        """(lowest offset, bytes to read to cover every register)."""
        if not self.registers:
            return 0, 0
        lo = min(r.address_offset for r in self.registers)
        hi = max(r.address_offset + r.byte_size for r in self.registers)
        return lo, hi - lo


@dataclass
class Device:
    name: str
    description: str = ""
    cpu_name: str = ""
    width: int = 32
    peripherals: list[Peripheral] = field(default_factory=list)

    def peripheral(self, name: str) -> Peripheral | None:
        for p in self.peripherals:
            if p.name == name:
                return p
        return None


class SvdError(ValueError):
    pass


#: Largest ``dim`` array honoured (real SVDs stay far below this).
MAX_DIM = 1024


# ------------------------------------------------------------------ helpers
def parse_int(text: str | None, default: int = 0) -> int:
    """SVD integers: decimal, 0x hex, #binary, 0b binary; 'x' = don't care -> 0."""
    if text is None:
        return default
    t = text.strip().lower().replace("_", "")
    if not t:
        return default
    try:
        if t.startswith("#"):
            return int(t[1:].replace("x", "0"), 2)
        if t.startswith("0b"):
            return int(t[2:].replace("x", "0"), 2)
        if t.startswith("0x"):
            return int(t, 16)
        return int(t, 10)
    except ValueError:
        return default


def _text(el: ET.Element | None, tag: str, default: str = "") -> str:
    if el is None:
        return default
    child = el.find(tag)
    return (child.text or "").strip() if child is not None and child.text else default


def _clean(text: str) -> str:
    return " ".join(text.split())


def _dim_names(el: ET.Element, name: str) -> list[tuple[str, int]]:
    """Expand a dim array into (name, index) pairs; [(name, 0)] when not an array."""
    dim = _text(el, "dim")
    if not dim:
        return [(name, 0)]
    # Clamp: a damaged file must not make us build millions of registers.
    count = min(max(parse_int(dim, 1), 1), MAX_DIM)
    idx_text = _text(el, "dimIndex")
    if idx_text:
        if "-" in idx_text and "," not in idx_text:
            a, b = (s.strip() for s in idx_text.split("-", 1))
            if a.isdigit() and b.isdigit():
                indices = [str(i) for i in range(int(a), min(int(b), int(a) + count - 1) + 1)]
            elif len(a) == 1 and len(b) == 1:  # letter ranges such as A-D
                indices = [chr(c) for c in range(ord(a), min(ord(b), ord(a) + count - 1) + 1)]
            else:
                indices = [idx_text]
        else:
            indices = [s.strip() for s in idx_text.split(",")]
    else:
        indices = [str(i) for i in range(count)]
    out = []
    for i, idx in enumerate(indices[:count]):
        if "[%s]" in name:
            out.append((name.replace("[%s]", idx), i))
        else:
            out.append((name.replace("%s", idx), i))
    return out


def _parse_fields(reg_el: ET.Element) -> list[Field]:
    out: list[Field] = []
    fields_el = reg_el.find("fields")
    if fields_el is None:
        return out
    for f in fields_el.findall("field"):
        name = _text(f, "name")
        if _text(f, "bitOffset"):
            off = parse_int(_text(f, "bitOffset"))
            width = parse_int(_text(f, "bitWidth"), 1)
        elif _text(f, "lsb"):
            off = parse_int(_text(f, "lsb"))
            width = parse_int(_text(f, "msb")) - off + 1
        elif _text(f, "bitRange"):
            m = re.match(r"\[(\d+):(\d+)\]", _text(f, "bitRange"))
            if not m:
                continue
            msb, lsb = int(m.group(1)), int(m.group(2))
            off, width = lsb, msb - lsb + 1
        else:
            continue
        enums: dict[int, str] = {}
        for ev in f.iter("enumeratedValue"):
            val = _text(ev, "value")
            if val:
                enums[parse_int(val)] = _text(ev, "name")
        # Field arrays (``MODE%s`` with dim/dimIncrement): each element sits
        # ``dimIncrement`` bits above the previous one.
        inc = parse_int(_text(f, "dimIncrement"), width)
        desc = _clean(_text(f, "description"))
        plain = name.replace("[%s]", "%s")
        before, _, after = plain.partition("%s")
        for nm, i in _dim_names(f, name):
            idx = nm[len(before):len(nm) - len(after)] if "%s" in plain else ""
            out.append(Field(nm, off + i * inc, max(1, width), desc.replace("%s", idx) if idx else desc,
                             _text(f, "access"), enums, _text(f, "readAction"), _text(f, "modifiedWriteValues")))
    out.sort(key=lambda x: -x.bit_offset)
    return out


def _parse_registers(parent: ET.Element, defaults: dict, prefix: str = "", base: int = 0) -> list[Register]:
    regs: list[Register] = []
    regs_el = parent.find("registers") if parent.tag != "cluster" else parent
    if regs_el is None:
        return regs
    for el in regs_el:
        if el.tag == "register":
            size = parse_int(_text(el, "size"), defaults["size"])
            access = _text(el, "access") or defaults["access"]
            reset = parse_int(_text(el, "resetValue"), defaults["reset"])
            offset = parse_int(_text(el, "addressOffset"))
            inc = parse_int(_text(el, "dimIncrement"), size // 8)
            fields_ = _parse_fields(el)
            for nm, i in _dim_names(el, _text(el, "name")):
                regs.append(Register(prefix + nm, base + offset + i * inc, size, access, reset,
                                     _clean(_text(el, "description")), copy.deepcopy(fields_),
                                     _text(el, "readAction"), _text(el, "modifiedWriteValues")))
        elif el.tag == "cluster":
            offset = parse_int(_text(el, "addressOffset"))
            inc = parse_int(_text(el, "dimIncrement"), 0)
            sub_defaults = {
                "size": parse_int(_text(el, "size"), defaults["size"]),
                "access": _text(el, "access") or defaults["access"],
                "reset": parse_int(_text(el, "resetValue"), defaults["reset"]),
            }
            for nm, i in _dim_names(el, _text(el, "name")):
                regs.extend(_parse_registers(el, sub_defaults, f"{prefix}{nm}_", base + offset + i * inc))
    return regs


def parse_svd(xml_text: str | bytes) -> Device:
    """Parse SVD XML text into a :class:`Device`."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SvdError(f"not valid XML: {exc}") from None
    if root.tag != "device":
        raise SvdError(f"root element is <{root.tag}>, expected <device>")
    dev_defaults = {
        "size": parse_int(_text(root, "size"), 32),
        "access": _text(root, "access") or "read-write",
        "reset": parse_int(_text(root, "resetValue"), 0),
    }
    device = Device(
        name=_text(root, "name"),
        description=_clean(_text(root, "description")),
        cpu_name=_text(root.find("cpu"), "name"),
        width=parse_int(_text(root, "width"), 32),
    )
    peripherals_el = root.find("peripherals")
    if peripherals_el is None:
        return device
    by_name: dict[str, Peripheral] = {}
    pending_derived: list[tuple[Peripheral, ET.Element]] = []
    for p in peripherals_el.findall("peripheral"):
        p_defaults = {
            "size": parse_int(_text(p, "size"), dev_defaults["size"]),
            "access": _text(p, "access") or dev_defaults["access"],
            "reset": parse_int(_text(p, "resetValue"), dev_defaults["reset"]),
        }
        derived = p.get("derivedFrom", "")
        for nm, i in _dim_names(p, _text(p, "name")):
            per = Peripheral(
                name=nm,
                base_address=parse_int(_text(p, "baseAddress")) + i * parse_int(_text(p, "dimIncrement"), 0),
                description=_clean(_text(p, "description")),
                group_name=_text(p, "groupName"),
                registers=_parse_registers(p, p_defaults),
                derived_from=derived,
            )
            device.peripherals.append(per)
            by_name[nm] = per
            if derived:
                pending_derived.append((per, p))
    for per, el in pending_derived:
        src = by_name.get(per.derived_from)
        if src is None:
            continue
        if not per.registers:
            per.registers = copy.deepcopy(src.registers)
        if not per.description:
            per.description = src.description
        if not per.group_name:
            per.group_name = src.group_name
    return device


def parse_svd_file(path: str) -> Device:
    with open(path, "rb") as fh:
        return parse_svd(fh.read())


def decode_fields(reg: Register, value: int) -> list[tuple[Field, int, str]]:
    """Split a register value into (field, field value, display text)."""
    out = []
    for f in reg.fields:
        v = f.extract(value)
        text = f.enums.get(v, "")
        shown = f"{v}" if f.bit_width == 1 else f"0x{v:X}"
        out.append((f, v, f"{shown} ({text})" if text else shown))
    return out


def safe_register_read(peripheral: Peripheral, register: Register) -> bool:
    if not register.automatic_read_safe:
        return False
    address = peripheral.register_address(register)
    start, end = address & ~3, (address + register.byte_size + 3) & ~3
    return not any(not neighbor.automatic_read_safe
                   and peripheral.register_address(neighbor) < end
                   and peripheral.register_address(neighbor) + neighbor.byte_size > start
                   for neighbor in peripheral.registers)
