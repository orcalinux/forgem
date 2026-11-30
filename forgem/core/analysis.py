"""Static firmware memory accounting from allocated ELF sections and symbol sizes."""

from __future__ import annotations

from forgem.core.elfinfo import ElfImage, SHT_NOBITS, STT_FUNC, read_elf


def occupied_bytes(intervals: list[tuple[int, int]]) -> int:
    total, boundary = 0, -1
    for start, end in sorted(intervals):
        if end > max(start, boundary):
            total += end - max(start, boundary)
        boundary = max(boundary, end)
    return total


def analyze_image(image: ElfImage, regions=()) -> dict:
    if not image.is_arm:
        raise ValueError("This analysis requires an Arm ELF.")
    sections = []
    for section in image.sections:
        if not section.alloc or not section.size:
            continue
        sections.append({
            "name": section.name, "address": section.addr, "load_address": image.lma_of(section.addr),
            "size": section.size, "stored": section.type != SHT_NOBITS,
            "writable": bool(section.flags & 1),
        })
    usage = []
    for region in regions:
        ranges = []
        for section in sections:
            addresses = [section["address"]]
            if section["stored"]:
                addresses.append(section["load_address"])
            if "w" not in region.access and not section["stored"]:
                continue
            for address in addresses:
                start, end = max(address, region.start), min(address + section["size"], region.start + region.size)
                if end > start:
                    ranges.append((start, end))
        used = occupied_bytes(ranges)
        usage.append({"name": region.name, "start": region.start, "capacity": region.size,
                      "used": used, "access": region.access})
    symbols = [{"name": symbol.name, "address": symbol.value, "size": symbol.size,
                "kind": "Function" if symbol.type == STT_FUNC else "Object"}
               for symbol in image.symbols.values() if symbol.size > 0 and symbol.type in (1, STT_FUNC)]
    symbols.sort(key=lambda symbol: (-symbol["size"], symbol["name"]))
    return {"forgem_analysis": 1, "measurement": "static ELF allocation", "entry": image.entry,
            "regions": usage, "sections": sections, "symbols": symbols}


def analyze_file(path: str, device=None) -> dict:
    regions = [device.flash, device.ram, *device.extra_ram] if device else []
    result = analyze_image(read_elf(path), regions)
    result["artifact"] = path
    return result
