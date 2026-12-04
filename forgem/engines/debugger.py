"""Independent MI capabilities bound to the existing GDB controller."""

from __future__ import annotations

from forgem.debug.gdb_controller import GdbController
from forgem.engines.capabilities import CapabilityBinding, CapabilityCatalog, CapabilityContext, CapabilityDescriptor
from forgem.engines.contracts import (
    CAPABILITY_LABELS, BreakpointControl, Capability, Disassembly, ExecutionControl, MemoryAccess,
    RegisterAccess, VariableInspection,
)


def debugger_catalog(controller: GdbController, context: CapabilityContext) -> CapabilityCatalog:
    """MI support is distinct from target resources (watchpoint counts are not assumed)."""
    operations = (
        (Capability.EXECUTION, ExecutionControl, frozenset({"PAUSED", "RUNNING"})),
        (Capability.BREAKPOINTS, BreakpointControl, frozenset({"PAUSED"})),
        (Capability.MEMORY, MemoryAccess, frozenset({"PAUSED"})),
        (Capability.REGISTERS, RegisterAccess, frozenset({"PAUSED"})),
        (Capability.VARIABLES, VariableInspection, frozenset({"PAUSED"})),
        (Capability.DISASSEMBLY, Disassembly, frozenset({"PAUSED"})),
    )
    return CapabilityCatalog(tuple(
        CapabilityBinding(CapabilityDescriptor(key.value, CAPABILITY_LABELS[key], states=states), protocol, controller)
        for key, protocol, states in operations
    ), context)
