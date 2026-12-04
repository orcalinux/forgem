"""Renode adapter: whole-chip models with the vendor's peripherals."""

from __future__ import annotations

import os

from forgem.core import simulator as sim
from forgem.engines.contracts import Capability, EngineTarget, Suitability
from forgem.engines.providers import ServerCapabilities, simulator_target


NOT_FOUND = "Renode was not found ('forgem tools install renode' or set its path in Settings)."


class RenodeEngine(ServerCapabilities):
    id = "renode"
    display_name = "Renode"

    def capabilities(self) -> frozenset[Capability]:
        return frozenset({Capability.GDB_SERVER, Capability.LIVE_MEMORY, Capability.SERIAL_CAPTURE,
                          Capability.RESET, Capability.FIRMWARE_LOAD, Capability.TARGET_DISCOVERY,
                          Capability.CORE_PERIPHERALS, Capability.VENDOR_PERIPHERALS,
                          Capability.NVIC_PRIORITY_BITS, Capability.MANAGED_INSTALL,
                          Capability.CHECKSUM_VERIFIED_INSTALL})

    def reset_command(self) -> str:
        return "machine Reset"

    def target_availability(self, context):
        from forgem.engines.capabilities import Availability, Fact
        installed = sim.renode_platform_for(context.target.device, self.executable(context.toolchain))
        automatic = (Fact(Availability.SUPPORTED, "Installed mapped platform; firmware is validated when planning.")
                     if installed else Fact(Availability.UNAVAILABLE,
                                            f"Renode has no installed model for {context.target.device}."))
        return simulator_target(self, context, automatic)

    def executable(self, tc) -> str:
        return getattr(tc, "renode", "") or ""

    def version(self, path: str) -> str:
        if not path:
            return ""
        from forgem.core import tools
        spec = next(s for s in tools.TOOLS if s.id == "renode")
        try:
            _code, output = tools._default_runner([path, *spec.version_args], 30)
        except (OSError, tools.subprocess.SubprocessError):
            return ""
        return tools.read_version(spec, output)

    def targets(self, tc) -> list[EngineTarget]:
        renode = self.executable(tc)
        if not renode:
            return []
        root = sim.renode_root(renode)
        return [EngineTarget(self.id, p.name, p.description) for p in sim.RENODE_PLATFORMS
                if os.path.isfile(os.path.join(root, p.repl))]

    def claims(self, choice: str) -> bool:
        return choice.startswith("renode:")

    def suitability(self, project, target, tc) -> Suitability:
        renode = self.executable(tc)
        if not renode:
            return Suitability(False, NOT_FOUND)
        choice = target.debug.sim_machine
        if choice and not self.claims(choice):
            return Suitability(False, f"the project asks for {choice}")
        if choice:
            if not any(p.name == choice for p in sim.RENODE_PLATFORMS):
                return Suitability(False, f"unknown Renode board '{choice}'")
        elif sim.renode_platform_for(target.device, renode) is None:
            return Suitability(False, f"Renode has no model for {target.device}")
        elf = project.elf_path(target)
        if not os.path.isfile(elf):
            return Suitability(False, f"{elf} does not exist - build the project first")
        return Suitability(True)

    def plan(self, project, target, tc, gdb_port: int):
        return sim._renode_plan_for_target(project, target, tc, gdb_port)
