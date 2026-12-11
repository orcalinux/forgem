"""Independent MI capabilities bound to the existing GDB controller.

:class:`CheckedDebugger` is how panels reach GDB: every request is checked against a fresh
catalog when it is made, and a refused request is never sent.
"""

from __future__ import annotations

from typing import Callable

from forgem.debug.gdb_controller import GdbController
from forgem.debug.mi_parser import MiRecord
from forgem.engines.capabilities import (
    CapabilityBinding, CapabilityCatalog, CapabilityContext, CapabilityDescriptor, CapabilityStatus,
)
from forgem.engines.health_facts import debugger_override, restriction_fact
from forgem.engines.contracts import (
    CAPABILITY_LABELS, BreakpointControl, Capability, Disassembly, ExecutionControl, MemoryAccess,
    RegisterAccess, VariableInspection,
)

#: (capability, operation contract, session states in which it may be used)
DEBUGGER_OPERATIONS = (
    (Capability.EXECUTION, ExecutionControl, frozenset({"PAUSED", "RUNNING"})),
    (Capability.BREAKPOINTS, BreakpointControl, frozenset({"PAUSED"})),
    (Capability.MEMORY, MemoryAccess, frozenset({"PAUSED"})),
    (Capability.REGISTERS, RegisterAccess, frozenset({"PAUSED"})),
    (Capability.VARIABLES, VariableInspection, frozenset({"PAUSED"})),
    (Capability.DISASSEMBLY, Disassembly, frozenset({"PAUSED"})),
)


def _operation_capabilities() -> dict[str, Capability]:
    index: dict[str, Capability] = {}
    for key, protocol, _states in DEBUGGER_OPERATIONS:
        for name, member in vars(protocol).items():
            if not name.startswith("_") and callable(member):
                if name in index:
                    raise TypeError(f"{name} is declared by two debugger contracts")
                index[name] = key
    return index


#: MI method name -> the capability whose contract declares it
OPERATION_CAPABILITIES = _operation_capabilities()
#: releasing GDB-side state touches no target, so a running target does not block it
RELEASE_OPERATIONS = frozenset({"var_delete"})


def debugger_catalog(controller: GdbController, context: CapabilityContext, gdb_health=None) -> CapabilityCatalog:
    """MI support is distinct from target resources (watchpoint counts are not assumed).

    ``gdb_health`` (the installed GDB's :class:`~forgem.core.health.ToolHealth`) can only take
    capabilities away: a non-Arm build removes all of them, a missing MI feature removes its own."""
    health = gdb_health if gdb_health is not None else context.health_for("gdb")
    overall = debugger_override(health)
    return CapabilityCatalog(tuple(
        CapabilityBinding(CapabilityDescriptor(key.value, CAPABILITY_LABELS[key], states=states), protocol, controller,
                          environment=overall or restriction_fact(health, key.value))
        for key, protocol, states in DEBUGGER_OPERATIONS
    ), context)


def refusal_record(reason: str) -> MiRecord:
    """The MI error a refused request delivers instead of a GDB answer."""
    return MiRecord(kind="result", cls="error", results={"msg": f"{reason}. The request was not sent to GDB."})


class CheckedDebugger:
    """Panel-facing MI requests, each checked against the debugger catalog when it is made.

    ``status`` returns the current :class:`CapabilityStatus` of a debugger capability (a session
    builds a fresh :func:`debugger_catalog` for it, binding ``controller``).  An available request
    goes to ``controller`` unchanged and returns its token.  A refused one sends nothing, returns
    ``0`` and hands its callback an MI error through ``defer``, never synchronously, so callers
    keep a single asynchronous delivery path.  :data:`RELEASE_OPERATIONS` free GDB-side objects:
    they are checked against every fact except the session state.
    """

    def __init__(self, controller, status: Callable[[Capability], CapabilityStatus],
                 defer: Callable[[Callable[[], None]], None]) -> None:
        self._controller, self._status, self._defer = controller, status, defer

    def check(self, method: str) -> CapabilityStatus:
        return self._status(OPERATION_CAPABILITIES[method])

    def _refusal(self, method: str) -> str:
        status = self.check(method)
        if method in RELEASE_OPERATIONS:
            facts = (status.descriptor.engine, status.descriptor.adapter, status.environment, status.target)
            blocking = [fact.reason for fact in facts if not fact.available]
            return f"{status.descriptor.label}: {'; '.join(dict.fromkeys(blocking))}" if blocking else ""
        return "" if status.available else f"{status.descriptor.label}: {status.reason}"

    def _call(self, method: str, cb, *arguments) -> int:
        reason = self._refusal(method)
        if not reason:
            return getattr(self._controller, method)(*arguments)
        if cb is not None:
            record = refusal_record(reason)
            self._defer(lambda: cb(record))
        return 0

    # MemoryAccess
    def read_memory(self, address: int | str, length: int, cb) -> int:
        return self._call("read_memory", cb, address, length, cb)

    def write_memory(self, address: int, data: bytes, cb=None) -> int:
        return self._call("write_memory", cb, address, data, cb)

    # RegisterAccess
    def register_names(self, cb) -> int:
        return self._call("register_names", cb, cb)

    def register_values(self, cb, fmt: str = "x") -> int:
        return self._call("register_values", cb, cb, fmt)

    # VariableInspection
    def list_frames(self, cb) -> int:
        return self._call("list_frames", cb, cb)

    def select_frame(self, level: int, cb=None) -> int:
        return self._call("select_frame", cb, level, cb)

    def list_variables(self, cb) -> int:
        return self._call("list_variables", cb, cb)

    def evaluate(self, expr: str, cb) -> int:
        return self._call("evaluate", cb, expr, cb)

    def var_create(self, expr: str, frame: str | None = None, name: str = "-", cb=None) -> int:
        return self._call("var_create", cb, expr, frame, name, cb)

    def var_list_children(self, name: str, cb, from_index: int = 0, to_index: int = -1) -> int:
        return self._call("var_list_children", cb, name, cb, from_index, to_index)

    def var_path_expression(self, name: str, cb) -> int:
        return self._call("var_path_expression", cb, name, cb)

    def var_delete(self, name: str) -> int:
        return self._call("var_delete", None, name)

    # Disassembly
    def disassemble_function(self, address: int | str, cb) -> int:
        return self._call("disassemble_function", cb, address, cb)

    def disassemble_range(self, start: int | str, length: int, cb) -> int:
        return self._call("disassemble_range", cb, start, length, cb)
