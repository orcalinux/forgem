"""QEMU adapter: generic Cortex-M boards, the CPU core, NVIC and SysTick."""

from __future__ import annotations

import os

from forgem.core import simulator as sim
from forgem.engines.contracts import Capability, EngineTarget, Suitability
from forgem.engines.providers import ServerCapabilities, simulator_target


NOT_FOUND = ("QEMU for Arm was not found. Install it ('sudo apt install qemu-system-arm' or "
             "'forgem tools install qemu') or set its path in Settings.")


class QemuEngine(ServerCapabilities):
    id = "qemu"
    display_name = "QEMU"

    def capabilities(self) -> frozenset[Capability]:
        return frozenset({Capability.GDB_SERVER, Capability.LIVE_MEMORY, Capability.SERIAL_CAPTURE,
                          Capability.RESET, Capability.FIRMWARE_LOAD, Capability.TARGET_DISCOVERY,
                          Capability.CORE_PERIPHERALS, Capability.SEMIHOSTING, Capability.NVIC_PRIORITY_BITS,
                          Capability.MANAGED_INSTALL, Capability.CHECKSUM_VERIFIED_INSTALL})

    def reset_command(self) -> str:
        return "system_reset"

    def target_availability(self, context):
        from forgem.engines.capabilities import Availability, Fact
        return simulator_target(self, context, Fact(
            Availability.UNKNOWN, "Build the firmware and select a compatible board; ELF layout needs validation."))

    def executable(self, tc) -> str:
        return getattr(tc, "qemu", "") or ""

    def version(self, path: str) -> str:
        from forgem.engines.providers import installed_version
        return installed_version(self.id, path)

    def targets(self, tc) -> list[EngineTarget]:
        """The mapped boards; once ``-machine help`` was negotiated, only those this build offers."""
        executable = self.executable(tc)
        if not executable:
            return []
        from forgem.engines.providers import installed_health
        health = installed_health(self.id, executable)
        offered = set(health.features) if health is not None and health.negotiated else None
        return [EngineTarget(self.id, m.name, m.description) for m in sim.MACHINES
                if offered is None or f"board:{m.name}" in offered]

    def claims(self, choice: str) -> bool:
        """Saved board choices without an engine prefix are QEMU machine names."""
        return bool(choice) and ":" not in choice

    def suitability(self, project, target, tc) -> Suitability:
        if not self.executable(tc):
            return Suitability(False, NOT_FOUND)
        choice = target.debug.sim_machine
        if choice and not self.claims(choice):
            return Suitability(False, f"the project asks for {choice}")
        if choice and not any(m.name == choice for m in sim.MACHINES):
            return Suitability(False, f"unknown simulated board '{choice}'")
        elf = project.elf_path(target)
        if not os.path.isfile(elf):
            return Suitability(False, f"{elf} does not exist - build the project first")
        if choice:
            return Suitability(True)
        machine, why = sim.choose_machine(sim.read_elf(elf), target.cpu, target.float_abi == "hard")
        return Suitability(machine is not None, why)

    def plan(self, project, target, tc, gdb_port: int):
        return sim._qemu_plan_for_target(project, target, tc, gdb_port)
