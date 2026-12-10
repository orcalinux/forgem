"""Independent MI capabilities bound to the existing GDB controller."""

from __future__ import annotations

from forgem.debug.gdb_controller import GdbController
from forgem.engines.capabilities import CapabilityBinding, CapabilityCatalog, CapabilityContext, CapabilityDescriptor
from forgem.engines.health_facts import debugger_override, restriction_fact
from forgem.engines.contracts import (
    CAPABILITY_LABELS, BreakpointControl, Capability, Disassembly, ExecutionControl, MemoryAccess,
    RegisterAccess, VariableInspection,
)


def debugger_catalog(controller: GdbController, context: CapabilityContext, gdb_health=None) -> CapabilityCatalog:
    """MI support is distinct from target resources (watchpoint counts are not assumed).

    ``gdb_health`` (the installed GDB's :class:`~forgem.core.health.ToolHealth`) can only take
    capabilities away: a non-Arm build removes all of them, a missing MI feature removes its own."""
    operations = (
        (Capability.EXECUTION, ExecutionControl, frozenset({"PAUSED", "RUNNING"})),
        (Capability.BREAKPOINTS, BreakpointControl, frozenset({"PAUSED"})),
        (Capability.MEMORY, MemoryAccess, frozenset({"PAUSED"})),
        (Capability.REGISTERS, RegisterAccess, frozenset({"PAUSED"})),
        (Capability.VARIABLES, VariableInspection, frozenset({"PAUSED"})),
        (Capability.DISASSEMBLY, Disassembly, frozenset({"PAUSED"})),
    )
    health = gdb_health if gdb_health is not None else context.health_for("gdb")
    overall = debugger_override(health)
    return CapabilityCatalog(tuple(
        CapabilityBinding(CapabilityDescriptor(key.value, CAPABILITY_LABELS[key], states=states), protocol, controller,
                          environment=overall or restriction_fact(health, key.value))
        for key, protocol, states in operations
    ), context)
