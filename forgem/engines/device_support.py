"""What ForgeM supports for one microcontroller: known, build, debug and simulation (DEV-01).

Each aspect is a :class:`~forgem.engines.capabilities.Fact` (state and a reason) plus a short
``level``.  The answer is computed from the device database, ForgeM's templates and the
simulated boards it maps; it reads no file and starts no tool.  Like every capability
snapshot it is **evidence-free**: it says what ForgeM is set up to do for the part, not that
it was verified.  Whether the tools are installed is a separate question
(:mod:`forgem.core.health`), and physical debugging is never verified here.

Levels:

* ``known``: ``built-in`` (datasheet values), ``cmsis-pack`` or ``board-package``.
* ``build``: ``generated`` (ForgeM writes the startup file and linker script for the core)
  or ``unsupported``.
* ``debug``: ``configured`` (an OpenOCD target script or pyOCD target is recorded; needs a
  probe and board) or ``unknown``.
* ``simulation``: ``peripherals`` (a Renode platform models the chip's peripherals),
  ``core-only`` (a QEMU board runs the core, NVIC and SysTick) or ``none``.
"""

from __future__ import annotations

from dataclasses import dataclass

from forgem.core.devices import GCC_CPUS, Device
from forgem.engines.capabilities import Availability, Fact

ASPECTS = ("known", "build", "debug", "simulation")


@dataclass(frozen=True)
class Aspect:
    name: str
    level: str
    fact: Fact

    def to_dict(self) -> dict[str, str]:
        return {"level": self.level, "state": self.fact.state.value, "reason": self.fact.reason}


@dataclass(frozen=True)
class DeviceSupport:
    device: str
    aspects: tuple[Aspect, ...]
    #: Simulated boards that fit, best first (``renode:...`` before QEMU boards).
    simulation_boards: tuple[str, ...] = ()

    def aspect(self, name: str) -> Aspect:
        return next(item for item in self.aspects if item.name == name)

    def summary(self) -> str:
        """One line, e.g. ``build generated · debug configured · simulation peripherals``."""
        return " · ".join(f"{item.name} {item.level}" for item in self.aspects if item.name != "known")

    def to_dict(self) -> dict:
        return {"device": self.device, **{item.name: item.to_dict() for item in self.aspects},
                "simulation_boards": list(self.simulation_boards)}


def _known(device: Device) -> Aspect:
    if device.pack.startswith("board package "):
        return Aspect("known", "board-package", Fact(Availability.SUPPORTED, f"Defined by {device.pack}; "
                      "its memory map is the package author's."))
    if device.pack:
        return Aspect("known", "cmsis-pack", Fact(Availability.SUPPORTED, f"From the CMSIS pack {device.pack}."))
    return Aspect("known", "built-in", Fact(Availability.SUPPORTED,
                  "Built in, with memory map and core from the manufacturer's datasheet."))


def _build(device: Device) -> Aspect:
    cpu = device.gcc_cpu
    if cpu not in GCC_CPUS:
        return Aspect("build", "unsupported", Fact(Availability.UNSUPPORTED,
                      f"ForgeM has no startup and linker template for core {device.core!r}."))
    float_abi = device.default_float_abi()
    fpu = device.default_gcc_fpu()
    flags = f"-mcpu={cpu} -mfloat-abi={float_abi}" + (f" -mfpu={fpu}" if fpu else "")
    return Aspect("build", "generated", Fact(Availability.SUPPORTED,
                  f"ForgeM writes the startup file and linker script ({flags}); needs Arm GCC installed."))


def _debug(device: Device) -> Aspect:
    recorded = [text for text, value in (("OpenOCD " + device.openocd_target, device.openocd_target),
                                          ("pyOCD " + device.pyocd_target, device.pyocd_target)) if value]
    if recorded:
        return Aspect("debug", "configured", Fact(Availability.SUPPORTED,
                      f"{' and '.join(recorded)} recorded; needs a debug probe and the board. ForgeM has not "
                      "verified it on hardware."))
    return Aspect("debug", "unknown", Fact(Availability.UNKNOWN,
                  "No OpenOCD target script or pyOCD target is recorded for this part; set them in the "
                  "target's debug options (new projects otherwise start with target/stm32f1x.cfg)."))


def _qemu_boards(device: Device) -> list[tuple[str, str]]:
    from forgem.core.simulator import MACHINES

    cpu, needs_fpu = device.gcc_cpu, device.fpu != "none"
    found = []
    for machine in MACHINES:
        if cpu not in machine.cpus or (needs_fpu and not machine.fpu):
            continue
        ram_start, ram_size = machine.ram
        if not (ram_start <= device.ram.start and device.ram.start + device.ram.size <= ram_start + ram_size):
            continue
        flash_start, flash_size = machine.flash
        if not flash_start <= device.flash.start < flash_start + flash_size:
            continue
        limit = flash_start + flash_size - device.flash.start
        note = (f"; firmware larger than {limit // 1024} KiB does not fit" if device.flash.size > limit else "")
        found.append((machine.name, note))
    return found


def _simulation(device: Device) -> tuple[Aspect, tuple[str, ...]]:
    from forgem.core.simulator import RENODE_PLATFORMS

    name = device.name.upper()
    renode = [p for p in RENODE_PLATFORMS if any(name.startswith(prefix) for prefix in p.prefixes)]
    qemu = _qemu_boards(device)
    boards = tuple([p.name for p in renode] + [machine for machine, _ in qemu])
    if renode:
        platform = renode[0]
        return Aspect("simulation", "peripherals", Fact(Availability.SUPPORTED,
                      f"Renode {platform.name}: {platform.description.split(' (')[0]}; needs Renode installed. "
                      "Peripherals outside that model are not simulated.")), boards
    if qemu:
        machine, note = qemu[0]
        return Aspect("simulation", "core-only", Fact(Availability.SUPPORTED,
                      f"QEMU {machine} runs the core, NVIC and SysTick only (no {device.vendor or 'vendor'} "
                      f"peripherals){note}; needs QEMU installed. The firmware's sections are checked when "
                      "the session starts.")), boards
    return Aspect("simulation", "none", Fact(Availability.UNSUPPORTED,
                  f"No Renode platform models {device.name}, and no QEMU board ForgeM maps has a {device.core} "
                  f"with flash at 0x{device.flash.start:08X} and RAM at 0x{device.ram.start:08X}.")), ()


def device_support(device: Device) -> DeviceSupport:
    simulation, boards = _simulation(device)
    return DeviceSupport(device.name, (_known(device), _build(device), _debug(device), simulation), boards)
