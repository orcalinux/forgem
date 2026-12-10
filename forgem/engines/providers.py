"""Existing server operations, independent of process ownership or Qt."""

from __future__ import annotations

from dataclasses import replace
import os
import shutil

from forgem.engines.capabilities import (
    Availability, CapabilityBinding, CapabilityCatalog, CapabilityContext, CapabilityDescriptor, CapabilityUnavailable,
    Fact, SUPPORTED, UNKNOWN,
)
from forgem.engines.health_facts import environment_fact
from forgem.engines.contracts import (
    CAPABILITY_LABELS, Capability, DebugEndpoint, FirmwarePlanner, LiveMemoryProvider, ResetCommand, TargetDiscovery,
)


def installed_health(tool_id: str, executable: str, context: CapabilityContext | None = None):
    """Health supplied in ``context``, else the shared service's cached answer; never runs a probe."""
    if not executable:
        return None
    supplied = context.health_for(tool_id, executable) if context is not None else None
    if supplied is not None:
        return supplied
    from forgem.core.health import default_service
    return default_service().lookup(tool_id, executable)


def installed_version(tool_id: str, path: str, timeout: float = 30.0) -> str:
    """The parsed version through the shared health service (cached; blocks the calling thread)."""
    if not path:
        return ""
    from forgem.core.health import FEATURE_TIMEOUT, ToolRequest, default_service
    ticket = default_service().request(ToolRequest(tool_id, path, timeout=timeout))
    found = ticket.wait(timeout + FEATURE_TIMEOUT + 5)
    return found.version_text if found is not None else ""


class ServerCapabilities:
    """Shared catalog construction; concrete providers implement only their own operations."""

    def capability_catalog(self, context: CapabilityContext = CapabilityContext()) -> CapabilityCatalog:
        executable = self.executable(context.toolchain) if context.toolchain else ""
        found = bool(executable and (shutil.which(executable) or
                                    (os.path.isfile(executable) and os.access(executable, os.X_OK))))
        health = installed_health(self.id, executable, context) if found else None
        environment = environment_fact(health, self.display_name, found)
        if context.environment.state is not Availability.UNKNOWN:
            environment = context.environment
        target = context.target_availability
        if context.target is not None and context.plan is None:
            target = self.target_availability(context)
        if context.plan is not None and context.plan.backend != self.id:
            target = Fact(Availability.UNAVAILABLE, "The active plan belongs to another engine.")
        context = replace(context, environment=environment, target_availability=target)
        bindings = []
        operations = {
            Capability.GDB_SERVER: (DebugEndpoint, frozenset({"STARTING", "PAUSED", "RUNNING"})),
            Capability.RESET: (ResetCommand, frozenset({"PAUSED", "RUNNING"})),
            Capability.LIVE_MEMORY: (LiveMemoryProvider, frozenset({"STARTING", "PAUSED", "RUNNING"})),
            Capability.FIRMWARE_LOAD: (FirmwarePlanner, frozenset()),
            Capability.TARGET_DISCOVERY: (TargetDiscovery, frozenset()),
            Capability.SERIAL_CAPTURE: (None, frozenset({"STARTING", "PAUSED", "RUNNING"})),
        }
        for capability in sorted(self.capabilities(), key=lambda item: item.value):
            protocol, states = operations.get(capability, (None, frozenset()))
            installation = capability in (Capability.MANAGED_INSTALL, Capability.CHECKSUM_VERIFIED_INSTALL)
            descriptor = CapabilityDescriptor(
                capability.value, CAPABILITY_LABELS[capability], needs_environment=not installation,
                needs_target=not installation and capability is not Capability.TARGET_DISCOVERY, states=states)
            prerequisite = SUPPORTED
            if context.plan is not None:
                try:
                    if capability is Capability.LIVE_MEMORY:
                        self.live_channel(context.plan)
                    elif capability is Capability.GDB_SERVER:
                        self.debug_endpoint(context.plan)
                except (CapabilityUnavailable, ValueError) as exc:
                    prerequisite = Fact(Availability.UNAVAILABLE, str(exc))
            install_environment = None
            if installation:
                from forgem.core import tools
                spec = next(spec for spec in tools.TOOLS if spec.id == self.id)
                platform, machine = tools.platform_info()
                method, why = tools.choose_method(spec, platform, machine, prefer="managed")
                install_environment = (SUPPORTED if method is not None and method.kind == "managed" else Fact(
                    Availability.UNAVAILABLE, why or "No ForgeM-managed download for this platform."))
            bindings.append(CapabilityBinding(descriptor, protocol, self if protocol else None,
                                             prerequisite, install_environment))
        return CapabilityCatalog(tuple(bindings), context)

    def debug_endpoint(self, plan) -> tuple[str, int]:
        if plan.backend != self.id or not 0 < plan.gdb_port <= 65535:
            raise ValueError("No GDB endpoint was configured; start the session first.")
        return "127.0.0.1", plan.gdb_port

    def live_channel(self, plan) -> tuple[str, int]:
        if (plan is None or plan.backend != self.id or plan.live is None or plan.live[0] != self.id
                or not 0 < plan.live[1] <= 65535):
            raise CapabilityUnavailable("The plan has no live-memory transport.")
        return plan.live

    def open_live(self, plan):
        from forgem.debug.live import connect
        return connect(*self.live_channel(plan))


def simulator_target(engine, context: CapabilityContext, automatic_target: Fact = UNKNOWN) -> Fact:
    """Inspect mapped target metadata only; never plan, probe ports or read firmware."""
    target = context.target
    choice = target.debug.sim_machine
    targets = engine.targets(context.toolchain)
    if choice:
        if choice not in {item.id for item in targets}:
            return Fact(Availability.UNAVAILABLE, f"{engine.display_name} has no mapped target '{choice}'.")
        return Fact(Availability.SUPPORTED, "Mapped platform; firmware layout is validated when planning.")
    return automatic_target


class ProbeServer(ServerCapabilities):
    """OpenOCD/pyOCD capability facade over the existing flasher command builder."""

    def __init__(self, probe: str) -> None:
        if probe not in ("openocd", "pyocd"):
            raise ValueError(f"Unknown physical debug provider '{probe}'.")
        self.id = probe
        self.display_name = {"openocd": "OpenOCD", "pyocd": "pyOCD"}[probe]

    def executable(self, tc) -> str:
        return getattr(tc, self.id, "") or ""

    def capabilities(self) -> frozenset[Capability]:
        capabilities = {Capability.GDB_SERVER, Capability.RESET}
        if self.id == "openocd":
            capabilities.add(Capability.LIVE_MEMORY)
        return frozenset(capabilities)

    def capability_catalog(self, context: CapabilityContext = CapabilityContext()) -> CapabilityCatalog:
        catalog = super().capability_catalog(context)
        if self.id == "pyocd":
            descriptor = CapabilityDescriptor(
                Capability.LIVE_MEMORY, CAPABILITY_LABELS[Capability.LIVE_MEMORY], engine=UNKNOWN,
                adapter=Fact(Availability.UNSUPPORTED,
                             "ForgeM has no pyOCD live-memory side channel; values update at each halt."))
            return CapabilityCatalog((*catalog.bindings, CapabilityBinding(descriptor)), catalog.context)
        return catalog

    def target_availability(self, context: CapabilityContext) -> Fact:
        return Fact(Availability.UNKNOWN, "Connect a supported probe/target; executable discovery is not hardware support.")

    def reset_command(self) -> str:
        return "reset halt"

    def plan(self, project, target, tc, settings):
        from forgem.core.flasher import gdbserver_command
        from forgem.core.simulator import SimPlan
        argv = gdbserver_command(project, tc, target, settings)
        channel = None
        if self.id == "openocd":
            for argument in argv:
                if argument.startswith("tcl_port ") and argument.split()[1].isdigit():
                    channel = ("openocd", int(argument.split()[1]))
        return SimPlan(argv, self.id, self.id, "debug probe GDB server", {},
                       r"(?i)listening on port \d+|GDB server (?:started|listening)",
                       live=channel, gdb_port=target.debug.gdb_port)


def server_provider(engine_id: str):
    if engine_id in ("openocd", "pyocd"):
        return ProbeServer(engine_id)
    from forgem.engines.registry import default_registry
    return default_registry().get(engine_id)
