"""Device database: what ForgeM knows about each microcontroller.

The database has two layers:

1. **Built-in seed** (:data:`BUILTIN_DEVICES`) - a handful of popular parts,
   with memory map, core and the matching OpenOCD/pyOCD names.  The numbers
   come from the manufacturers' public datasheets.
2. **User devices** - JSON files in ``<config>/devices/`` written by the pack
   manager when a CMSIS-Pack is installed (see :mod:`forgem.packs.cmsis_pack`).
   A user device with the same name overrides the built-in one.
3. **Board-package devices** - custom microcontrollers from installed board packages
   (:mod:`forgem.core.boards`).  They never replace a device from the first two layers.

Everything else (templates, build flags, wizard) asks this module via
:func:`get_device` / :func:`all_devices`.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

from forgem.core.settings import config_dir

#: GCC ``-mcpu`` values of the Cortex-M cores ForgeM generates startup code and linker scripts for.
GCC_CPUS = ("cortex-m0", "cortex-m0plus", "cortex-m1", "cortex-m3", "cortex-m4", "cortex-m7", "cortex-m23",
            "cortex-m33", "cortex-m55")


@dataclass
class MemoryRegion:
    name: str
    start: int
    size: int
    #: ``"rx"`` for flash, ``"rwx"`` for RAM.
    access: str = "rwx"


@dataclass
class Device:
    name: str
    vendor: str
    #: CMSIS core name, e.g. ``Cortex-M4``.
    core: str
    flash: MemoryRegion
    ram: MemoryRegion
    #: Extra RAM blocks (not used by the default linker script).
    extra_ram: list[MemoryRegion] = field(default_factory=list)
    #: ``"none"``, ``"sp"`` (single precision) or ``"dp"``.
    fpu: str = "none"
    #: Number of external interrupt lines in the vector table.
    irq_count: int = 32
    #: Max core clock in Hz (informational).
    clock_hz: int = 0
    openocd_target: str = ""
    pyocd_target: str = ""
    #: Absolute path to an SVD file if one is installed (from a pack).
    svd_path: str = ""
    #: Pack the device came from ("" for built-in).
    pack: str = ""
    #: Free text shown in the wizard (quirks, hints).
    notes: str = ""

    # GCC flags ------------------------------------------------------------
    @property
    def gcc_cpu(self) -> str:
        """``-mcpu`` value for GCC (``Cortex-M0+`` -> ``cortex-m0plus``)."""
        return core_to_gcc_cpu(self.core)

    def default_float_abi(self) -> str:
        return "hard" if self.fpu != "none" else "soft"

    def default_gcc_fpu(self) -> str:
        return fpu_for_core(self.core, self.fpu)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Device":
        d = dict(d)
        flash = MemoryRegion(**d.pop("flash"))
        ram = MemoryRegion(**d.pop("ram"))
        extra = [MemoryRegion(**r) for r in d.pop("extra_ram", [])]
        names = {f.name for f in fields(cls)}
        return cls(flash=flash, ram=ram, extra_ram=extra, **{k: v for k, v in d.items() if k in names})


def core_to_gcc_cpu(core: str) -> str:
    """Translate a CMSIS core name to GCC's ``-mcpu`` spelling."""
    c = core.strip().lower().replace("_", "-")
    c = c.replace("cortex-m0+", "cortex-m0plus").replace("cm0plus", "cortex-m0plus")
    if c.startswith("cm") and c[2:3].isdigit():  # pdsc sometimes uses CM4 style
        c = "cortex-m" + c[2:]
    if c.endswith("f") and c.startswith("cortex-m"):  # Cortex-M4F
        c = c[:-1]
    return c or "cortex-m3"


def fpu_for_core(core: str, fpu: str) -> str:
    """Pick GCC's ``-mfpu`` for a core with a given FPU kind ("" if none)."""
    if fpu in ("", "none", "0", None):
        return ""
    cpu = core_to_gcc_cpu(core)
    if cpu == "cortex-m4":
        return "fpv4-sp-d16"
    if cpu == "cortex-m7":
        return "fpv5-d16" if fpu == "dp" else "fpv5-sp-d16"
    if cpu in ("cortex-m33", "cortex-m35p", "cortex-m55"):
        return "fpv5-sp-d16"
    return ""


def _dev(name, vendor, core, fstart, fsize_k, rstart, rsize_k, *, fpu="none", irq=32,
         clock=0, ocd="", pyocd="", extra=None, notes="") -> Device:
    return Device(
        name=name, vendor=vendor, core=core,
        flash=MemoryRegion("FLASH", fstart, fsize_k * 1024, "rx"),
        ram=MemoryRegion("RAM", rstart, rsize_k * 1024, "rwx"),
        extra_ram=extra or [], fpu=fpu, irq_count=irq, clock_hz=clock,
        openocd_target=ocd, pyocd_target=pyocd, notes=notes,
    )


#: Seed database of common parts (public datasheet values).
BUILTIN_DEVICES: dict[str, Device] = {d.name: d for d in [
    _dev("STM32F103C8", "STMicroelectronics", "Cortex-M3", 0x08000000, 64, 0x20000000, 20,
         irq=60, clock=72_000_000, ocd="target/stm32f1x.cfg", pyocd="stm32f103c8",
         notes="'Blue Pill' class part. 64 KiB flash, 20 KiB SRAM."),
    _dev("STM32F401RE", "STMicroelectronics", "Cortex-M4", 0x08000000, 512, 0x20000000, 96,
         fpu="sp", irq=85, clock=84_000_000, ocd="target/stm32f4x.cfg", pyocd="stm32f401retx",
         notes="Nucleo-F401RE. Single-precision FPU."),
    _dev("STM32F407VG", "STMicroelectronics", "Cortex-M4", 0x08000000, 1024, 0x20000000, 128,
         fpu="sp", irq=82, clock=168_000_000, ocd="target/stm32f4x.cfg", pyocd="stm32f407vgtx",
         extra=[MemoryRegion("CCMRAM", 0x10000000, 64 * 1024, "rw")],
         notes="Discovery board class part. 64 KiB CCM RAM is not DMA-capable."),
    _dev("nRF52832", "Nordic Semiconductor", "Cortex-M4", 0x00000000, 512, 0x20000000, 64,
         fpu="sp", irq=39, clock=64_000_000, ocd="target/nrf52.cfg", pyocd="nrf52832",
         notes="nRF52832-QFAA. If a SoftDevice is used, move FLASH/RAM origins in the linker script."),
    _dev("RP2040", "Raspberry Pi", "Cortex-M0+", 0x10000000, 2048, 0x20000000, 264,
         irq=26, clock=133_000_000, ocd="target/rp2040.cfg", pyocd="rp2040",
         notes="Flash is external QSPI (2 MiB on Pico). The first 256 bytes must hold a "
               "second-stage bootloader (boot2) - add one from the Pico SDK to the "
               ".boot2 section, otherwise the chip will not boot from flash."),
    _dev("LPC1768", "NXP", "Cortex-M3", 0x00000000, 512, 0x10000000, 32,
         irq=35, clock=100_000_000, ocd="target/lpc17xx.cfg", pyocd="lpc1768",
         extra=[MemoryRegion("AHBRAM", 0x2007C000, 32 * 1024, "rw")],
         notes="Vector-table checksum is filled in by OpenOCD's lpc2000 flash driver."),
]}


def user_devices_dir() -> str:
    d = os.path.join(config_dir(), "devices")
    os.makedirs(d, exist_ok=True)
    return d


def load_user_devices() -> dict[str, Device]:
    """Read every ``devices/*.json`` file (each a list of device dicts)."""
    result: dict[str, Device] = {}
    folder = user_devices_dir()
    for fname in sorted(os.listdir(folder)):
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, fname), "r", encoding="utf-8") as fh:
                for item in json.load(fh):
                    dev = Device.from_dict(item)
                    result[dev.name] = dev
        except (OSError, ValueError, TypeError, KeyError):
            continue  # a broken file must never stop the IDE from starting
    return result


def save_user_devices(file_stem: str, devices: list[Device]) -> str:
    import tempfile
    from pathlib import Path

    from forgem.core.paths import confined_path, portable_component

    root = Path(config_dir()).resolve(strict=True)
    directory = confined_path(root, root / "devices")
    directory.mkdir(exist_ok=True)
    path = confined_path(root, directory / f"{portable_component(file_stem)}.json")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                         delete=False) as output:
            temporary = output.name
            json.dump([device.to_dict() for device in devices], output, indent=1)
        confined_path(root, path)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
    return str(path)


def all_devices() -> dict[str, Device]:
    """Built-in devices merged with user devices (user wins) and board-package devices, sorted by name."""
    from forgem.core.boards import package_devices

    merged = dict(BUILTIN_DEVICES)
    merged.update(load_user_devices())
    for name, device in package_devices().items():
        merged.setdefault(name, device)
    return dict(sorted(merged.items(), key=lambda kv: kv[0].lower()))


def get_device(name: str) -> Device | None:
    """Look a device up by name; case-insensitive, also accepts prefixes like
    ``STM32F103C8T6`` matching ``STM32F103C8``."""
    if not name:
        return None
    devices = all_devices()
    if name in devices:
        return devices[name]
    low = name.lower()
    for key, dev in devices.items():
        if key.lower() == low:
            return dev
    # longest built-in name that is a prefix of the requested one
    candidates = [d for k, d in devices.items() if low.startswith(k.lower())]
    if candidates:
        return max(candidates, key=lambda d: len(d.name))
    return None
