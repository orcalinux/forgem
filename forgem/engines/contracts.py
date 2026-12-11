"""Independent engine services and the legacy firmware-adapter contract.

Existing Renode/QEMU adapters plan firmware sessions; GDB drives their CPUs and
SimulationSession owns their processes. Other engine categories implement only
the protocols they need, without requiring GDB, firmware or CPU access.

Capability catalogs bind operations to services and report contextual availability.
The legacy enum remains an adapter declaration, never verification evidence.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from forgem.core.project import Project, Target
    from forgem.core.simulator import SimPlan
    from forgem.core.toolchain import Toolchain
    from forgem.debug.gdb_controller import Callback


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
    FIRMWARE_LOAD = "firmware-load"
    RESET = "reset"
    EXECUTION = "execution"
    BREAKPOINTS = "breakpoints"
    MEMORY = "memory"
    REGISTERS = "registers"
    VARIABLES = "variables"
    DISASSEMBLY = "disassembly"
    TARGET_DISCOVERY = "target-discovery"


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
    Capability.FIRMWARE_LOAD: "Load firmware",
    Capability.RESET: "Reset target",
    Capability.EXECUTION: "Run and step through GDB",
    Capability.BREAKPOINTS: "Breakpoints through GDB",
    Capability.MEMORY: "Memory through GDB",
    Capability.REGISTERS: "CPU registers through GDB",
    Capability.VARIABLES: "Variables and call stack through GDB",
    Capability.DISASSEMBLY: "Disassembly through GDB",
    Capability.TARGET_DISCOVERY: "Mapped targets",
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
class EngineIdentity(Protocol):
    id: str
    display_name: str


@runtime_checkable
class EngineDiscovery(Protocol):
    def executable(self, tc) -> str:
        """Path of the engine program configured or found for this toolchain ("" when absent)."""

    def version(self, path: str) -> str:
        """The version the program reports ("" when it does not start)."""


@runtime_checkable
class TargetDiscovery(Protocol):
    def targets(self, tc) -> list[EngineTarget]:
        """Machines this engine offers with the installed program."""


@runtime_checkable
class FirmwarePlanner(Protocol):
    def suitability(self, project, target, tc) -> Suitability:
        """Whether :meth:`plan` would succeed for this target, without starting anything."""

    def plan(self, project: Project, target: Target, tc: Toolchain, gdb_port: int) -> SimPlan:
        """A :class:`~forgem.core.simulator.SimPlan`; raises ``SimulatorError`` when impossible."""


@runtime_checkable
class SimulationEngine(EngineIdentity, EngineDiscovery, TargetDiscovery, FirmwarePlanner, Protocol):
    """Compatibility contract for the existing firmware simulator adapters."""

    def capabilities(self) -> frozenset[Capability]: ...


@runtime_checkable
class DebugEndpoint(Protocol):
    def debug_endpoint(self, plan: SimPlan) -> tuple[str, int]: ...


@runtime_checkable
class ResetCommand(Protocol):
    def reset_command(self) -> str: ...


@runtime_checkable
class MemoryReader(Protocol):
    def read(self, addr: int, n: int) -> bytes: ...

    def close(self) -> None: ...


@runtime_checkable
class LiveMemoryProvider(Protocol):
    def live_channel(self, plan: SimPlan) -> tuple[str, int]: ...

    def open_live(self, plan: SimPlan) -> MemoryReader: ...


@runtime_checkable
class ExecutionControl(Protocol):
    def exec_continue(self) -> int: ...
    def exec_interrupt(self) -> int: ...
    def exec_next(self) -> int: ...
    def exec_step(self) -> int: ...
    def exec_finish(self) -> int: ...
    def exec_next_instruction(self) -> int: ...
    def exec_step_instruction(self) -> int: ...


@runtime_checkable
class BreakpointControl(Protocol):
    def break_insert(self, location: str, cb: Callback | None = None, temporary: bool = False) -> int: ...
    def break_delete(self, number: str, cb: Callback | None = None) -> int: ...


@runtime_checkable
class MemoryAccess(Protocol):
    def read_memory(self, address: int | str, length: int, cb: Callback) -> int: ...
    def write_memory(self, address: int, data: bytes, cb: Callback | None = None) -> int: ...


@runtime_checkable
class RegisterAccess(Protocol):
    def register_names(self, cb: Callback) -> int: ...
    def register_values(self, cb: Callback, fmt: str = "x") -> int: ...


@runtime_checkable
class VariableInspection(Protocol):
    """Frames, locals, expressions and GDB variable objects; ``var_delete`` releases GDB-side state only."""

    def list_frames(self, cb: Callback) -> int: ...
    def select_frame(self, level: int, cb: Callback | None = None) -> int: ...
    def list_variables(self, cb: Callback) -> int: ...
    def evaluate(self, expr: str, cb: Callback) -> int: ...
    def var_create(self, expr: str, frame: str | None = None, name: str = "-",
                   cb: Callback | None = None) -> int: ...
    def var_list_children(self, name: str, cb: Callback, from_index: int = 0, to_index: int = -1) -> int: ...
    def var_path_expression(self, name: str, cb: Callback) -> int: ...
    def var_delete(self, name: str) -> int: ...


@runtime_checkable
class Disassembly(Protocol):
    def disassemble_function(self, address: int | str, cb: Callback) -> int: ...
    def disassemble_range(self, start: int | str, length: int, cb: Callback) -> int: ...


OPERATION_PROTOCOLS = {
    Capability.FIRMWARE_LOAD: FirmwarePlanner,
    Capability.TARGET_DISCOVERY: TargetDiscovery,
    Capability.GDB_SERVER: DebugEndpoint,
    Capability.RESET: ResetCommand,
    Capability.LIVE_MEMORY: LiveMemoryProvider,
    Capability.EXECUTION: ExecutionControl,
    Capability.BREAKPOINTS: BreakpointControl,
    Capability.MEMORY: MemoryAccess,
    Capability.REGISTERS: RegisterAccess,
    Capability.VARIABLES: VariableInspection,
    Capability.DISASSEMBLY: Disassembly,
}
