"""The engine adapters ForgeM knows and the rule that picks one for a target.

Selection
    * ``Target.debug.sim_machine`` with an engine prefix (``renode:stm32f103``)
      or a bare QEMU machine name (``netduino2``) is an explicit choice: that
      engine is used, or the plan fails with its reason.
    * With no choice, the first installed engine in registration order that can
      run the firmware wins.  Renode is registered first because it models the
      chip's peripherals; QEMU (core only) is the fallback.
"""

from __future__ import annotations

from forgem.engines.capabilities import CapabilityCatalog, CapabilityContext, CapabilityProvider
from forgem.engines.contracts import EngineDiscovery, FirmwarePlanner, Suitability
from forgem.engines.session import SimulationSession


class EngineRegistry:
    def __init__(self, engines: list | tuple = ()) -> None:
        self._engines: dict[str, CapabilityProvider] = {}
        for engine in engines:
            self.register(engine)

    def register(self, engine) -> None:
        if not isinstance(engine, CapabilityProvider):
            raise TypeError(f"{engine!r} does not implement CapabilityProvider")
        if not isinstance(engine.id, str) or not engine.id.isidentifier() or not engine.display_name.strip():
            raise ValueError("engines need a stable identifier and display name")
        if not isinstance(engine.capability_catalog(), CapabilityCatalog):
            raise TypeError("capability_catalog must return a validated CapabilityCatalog")
        if engine.id in self._engines:
            raise ValueError(f"an engine with id '{engine.id}' is already registered")
        self._engines[engine.id] = engine

    def engines(self) -> list[CapabilityProvider]:
        return list(self._engines.values())

    def get(self, engine_id: str) -> CapabilityProvider:
        from forgem.core.simulator import SimulatorError
        try:
            return self._engines[engine_id]
        except KeyError:
            raise SimulatorError(f"unknown simulator '{engine_id}' (known: {', '.join(self._engines)})") from None

    def installed(self, tc) -> list[CapabilityProvider]:
        return [e for e in self._engines.values() if isinstance(e, FirmwarePlanner)
                and isinstance(e, EngineDiscovery) and e.executable(tc)]

    def capability_catalog(self, engine_id: str, context: CapabilityContext = CapabilityContext()):
        return self.get(engine_id).capability_catalog(context)

    def _claimant(self, choice: str):
        return next((e for e in self._engines.values() if isinstance(e, FirmwarePlanner)
                     and getattr(e, "claims", lambda _c: False)(choice)), None)

    def select(self, project, target, tc, engine_id: str = "") -> CapabilityProvider:
        """The engine that will run this target; raises ``SimulatorError`` with every reason otherwise."""
        import os

        from forgem.core.simulator import SimulatorError
        if engine_id:
            engine = self.get(engine_id)
            if not isinstance(engine, FirmwarePlanner):
                raise SimulatorError(f"{engine.display_name} does not provide firmware simulation planning.")
            verdict = engine.suitability(project, target, tc)
            if not verdict and (not isinstance(engine, EngineDiscovery) or not engine.executable(tc)):
                raise SimulatorError(verdict.reason)
            if not verdict:
                raise SimulatorError(f"{engine.display_name} can't run this target: {verdict.reason}")
            return engine
        choice = target.debug.sim_machine
        if choice:
            engine = self._claimant(choice)
            if engine is None:
                raise SimulatorError(f"unknown simulated board '{choice}'")
            verdict = engine.suitability(project, target, tc)
            if not verdict and (not isinstance(engine, EngineDiscovery) or not engine.executable(tc)):
                raise SimulatorError(verdict.reason)
            if not verdict:
                raise SimulatorError(f"this firmware can't run on {choice}: {verdict.reason}")
            return engine
        if not self.installed(tc):
            raise SimulatorError("No simulator is installed. Install QEMU for Arm ('sudo apt install "
                                 "qemu-system-arm' or 'forgem tools install qemu') or Renode "
                                 "('forgem tools install renode'), or set its path in Settings.")
        elf = project.elf_path(target)
        if not os.path.isfile(elf):
            raise SimulatorError(f"{elf} does not exist - build the project first")
        reasons: list[str] = []
        for engine in self.installed(tc):
            verdict: Suitability = engine.suitability(project, target, tc)
            if verdict:
                return engine
            reasons.append(f"{engine.display_name}: {verdict.reason}")
        raise SimulatorError("this firmware can't run in the simulator: " + "; ".join(reasons))

    def plan(self, project, target, tc, gdb_port: int | None = None, engine_id: str = ""):
        from forgem.core.simulator import free_port
        engine = self.select(project, target, tc, engine_id)
        return engine.plan(project, target, tc, gdb_port or free_port(target.debug.gdb_port))

    def session(self, project, target, tc, gdb_port: int | None = None, engine_id: str = "",
                on_line=None, prepare=None) -> SimulationSession:
        """A READY session for this target (ports reserved).  Raises ``SimulatorError`` when no plan is possible.

        ``prepare(plan)`` may adjust the plan before it is used (a recorded run sends serial output
        to files, :mod:`forgem.core.recorder`)."""
        engine = self.select(project, target, tc, engine_id)
        session = SimulationSession(engine.id, project.directory, on_line=on_line)
        from forgem.core.simulator import free_port
        port = gdb_port or free_port(target.debug.gdb_port)
        adjust = prepare or (lambda plan: plan)
        try:
            session.configure(lambda: adjust(engine.plan(project, target, tc, port)))
        except Exception:
            session.dispose()
            raise
        return session


_default: EngineRegistry | None = None


def default_registry() -> EngineRegistry:
    global _default
    if _default is None:
        from forgem.engines.qemu import QemuEngine
        from forgem.engines.renode import RenodeEngine
        _default = EngineRegistry([RenodeEngine(), QemuEngine()])
    return _default
