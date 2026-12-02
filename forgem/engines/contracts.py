"""What a simulation engine adapter is.

An adapter turns a project target into a :class:`~forgem.core.simulator.SimPlan`
(argv, work folder, ready pattern, serial outputs, debugger and side-channel
ports).  Starting, pausing, stepping and resetting the simulated CPU go through
the GDB server every engine exposes, so the adapter does not repeat them; the
process itself is run by :class:`forgem.engines.session.SimulationSession`.

Capabilities are declared per adapter and only for what ForgeM really drives
today.  A capability absent from the set means "not available through ForgeM",
not "the engine cannot do it".
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class Capability(str, enum.Enum):
    GDB_SERVER = "gdb-server"                  # source and instruction debugging through GDB
    LIVE_MEMORY = "live-memory"                # read memory while the target runs (Logic Analyzer, RTOS graphs)
    SERIAL_CAPTURE = "serial-capture"          # UART output shown in ForgeM
    CORE_PERIPHERALS = "core-peripherals"      # NVIC, SysTick, SCB behave like the hardware
    VENDOR_PERIPHERALS = "vendor-peripherals"  # the chip's own GPIO, USART, timers... are modelled
    SEMIHOSTING = "semihosting"                # Arm semihosting calls reach the host
    NVIC_PRIORITY_BITS = "nvic-priority-bits"  # the NVIC implements the real chip's priority bits
    MANAGED_INSTALL = "managed-install"        # ForgeM can download and install the engine
    CHECKSUM_VERIFIED_INSTALL = "checksum-verified-install"


#: Short user-facing wording for each capability (Tool Manager, docs, CLI).
CAPABILITY_LABELS = {
    Capability.GDB_SERVER: "Debugging through GDB",
    Capability.LIVE_MEMORY: "Live memory while running",
    Capability.SERIAL_CAPTURE: "Serial output",
    Capability.CORE_PERIPHERALS: "Cortex-M core peripherals",
    Capability.VENDOR_PERIPHERALS: "Chip peripherals (GPIO, UART, timers)",
    Capability.SEMIHOSTING: "Semihosting",
    Capability.NVIC_PRIORITY_BITS: "Real NVIC priority bits",
    Capability.MANAGED_INSTALL: "One-click install",
    Capability.CHECKSUM_VERIFIED_INSTALL: "Download checked against a published checksum",
}


@dataclass(frozen=True)
class EngineTarget:
    """A machine or platform an engine can run firmware on."""

    engine: str
    id: str              # value stored in Target.debug.sim_machine ("netduino2", "renode:stm32f103")
    description: str


@dataclass(frozen=True)
class Suitability:
    """Whether an engine can run a target's firmware, and why not."""

    ok: bool
    reason: str = ""

    def __bool__(self) -> bool:
        return self.ok


@runtime_checkable
class SimulationEngine(Protocol):
    id: str
    display_name: str

    def capabilities(self) -> frozenset[Capability]: ...

    def executable(self, tc) -> str:
        """Path of the engine program configured or found for this toolchain ("" when absent)."""

    def version(self, path: str) -> str:
        """The version the program reports ("" when it does not start)."""

    def targets(self, tc) -> list[EngineTarget]:
        """Machines this engine offers with the installed program."""

    def suitability(self, project, target, tc) -> Suitability:
        """Whether :meth:`plan` would succeed for this target, without starting anything."""

    def plan(self, project, target, tc, gdb_port: int):
        """A :class:`~forgem.core.simulator.SimPlan`; raises ``SimulatorError`` when impossible."""
