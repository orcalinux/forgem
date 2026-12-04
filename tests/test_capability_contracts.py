"""Portable contract fixtures only; these are not simulation engine integrations."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Protocol, runtime_checkable
import sys

import pytest

from forgem.core.project import DebugSettings, Target
from forgem.core.simulator import SimPlan, SimulatorError
from forgem.core.toolchain import Toolchain
from forgem.debug.gdb_controller import GdbController
from forgem.engines.capabilities import (
    Availability as A, CapabilityBinding, CapabilityCatalog, CapabilityContext, CapabilityDescriptor,
    CapabilityUnavailable, Fact, SUPPORTED, UNKNOWN,
)
from forgem.engines.contracts import (
    Capability as C, DebugEndpoint, FirmwarePlanner, LiveMemoryProvider, ResetCommand, SimulationEngine, Suitability,
)
from forgem.engines.debugger import (
    BreakpointControl, Disassembly, ExecutionControl, MemoryAccess, RegisterAccess, VariableInspection, debugger_catalog,
)
from forgem.engines.providers import ProbeServer
from forgem.engines.qemu import QemuEngine
from forgem.engines.registry import EngineRegistry, default_registry
from forgem.engines.renode import RenodeEngine


READY = CapabilityContext(state="PAUSED", environment=SUPPORTED, target_availability=SUPPORTED)


@runtime_checkable
class AnalogAnalysis(Protocol):
    def analyze(self, netlist: str) -> str: ...


@runtime_checkable
class RtlSimulation(Protocol):
    def simulate_rtl(self, source: str) -> str: ...


@runtime_checkable
class WaveformOutput(Protocol):
    def waveform(self) -> bytes: ...


class AnalogFixture:
    """Test-only provider with a deterministic fixture response, not an analog solver."""

    id = "test_analog"
    display_name = "Test-only analog fixture"

    def analyze(self, netlist: str) -> str:
        if netlist != "fixture":
            raise ValueError("Only a test fixture is accepted")
        return "fixture analysis"

    def capability_catalog(self, context=READY):
        return CapabilityCatalog((CapabilityBinding(
            CapabilityDescriptor("test.analog", "Test-only analog analysis", needs_target=False),
            AnalogAnalysis, self),), context)


class RtlFixture:
    """Test-only RTL and waveform fixture; no CPU, firmware or debugger."""

    id = "test_rtl"
    display_name = "Test-only RTL fixture"

    def simulate_rtl(self, source: str) -> str:
        return f"test fixture: {source}"

    def waveform(self) -> bytes:
        return b"$comment test-only waveform fixture $end"

    def capability_catalog(self, context=READY):
        return CapabilityCatalog((
            CapabilityBinding(CapabilityDescriptor("test.rtl", "Test-only RTL"), RtlSimulation, self),
            CapabilityBinding(CapabilityDescriptor("test.waveform", "Test-only waveform"), WaveformOutput, self),
        ), context)


class WaveformFixture(RtlFixture):
    """Independent test-only waveform provider, with no simulation requirement."""

    id = "test_waveform"

    def capability_catalog(self, context=READY):
        return CapabilityCatalog((CapabilityBinding(
            CapabilityDescriptor("test.waveform", "Test-only waveform"), WaveformOutput, self),), context)


class FirmwareFixture:
    """Test-only firmware planner; no GDB or target-list protocol is required."""

    id = "test_firmware"
    display_name = "Test-only firmware fixture"

    def suitability(self, project, target, tc):
        return Suitability(True)

    def plan(self, project, target, tc, gdb_port):
        return SimPlan([sys.executable, "-c", "import time; time.sleep(30)"], self.id,
                       "fixture", "Test-only process", {}, "")

    def capability_catalog(self, context=READY):
        return CapabilityCatalog((CapabilityBinding(
            CapabilityDescriptor(C.FIRMWARE_LOAD, "Test-only firmware loading"), FirmwarePlanner, self),), context)


class PhysicalFixture:
    """Test-only remote endpoint, not a physical target integration."""

    id = "test_physical"
    display_name = "Test-only physical adapter fixture"

    def debug_endpoint(self, plan):
        return "127.0.0.1", plan.gdb_port

    def capability_catalog(self, context=READY):
        return CapabilityCatalog((CapabilityBinding(
            CapabilityDescriptor(C.GDB_SERVER, "Test-only GDB endpoint"), DebugEndpoint, self),), context)


def test_firmware_and_physical_fixtures_do_not_require_unrelated_protocols(tmp_path):
    firmware, physical = FirmwareFixture(), PhysicalFixture()
    registry = EngineRegistry([firmware, physical])
    project = SimpleNamespace(directory=str(tmp_path))
    target = Target()
    session = registry.session(project, target, None, gdb_port=4567, engine_id=firmware.id)
    try:
        assert registry.select(project, target, None, firmware.id) is firmware
        assert session.start(ready_timeout=3)
    finally:
        session.dispose()
    assert session.exit_code is not None
    assert not isinstance(firmware, SimulationEngine)
    assert not isinstance(physical, FirmwarePlanner)
    assert physical.capability_catalog().require(C.GDB_SERVER, DebugEndpoint) is physical


def test_non_cpu_categories_share_the_registry_without_becoming_firmware_engines():
    fixtures = [AnalogFixture(), RtlFixture(), WaveformFixture(), ProbeServer("pyocd"), QemuEngine()]
    registry = EngineRegistry(fixtures)
    assert registry.engines() == fixtures
    assert registry.capability_catalog("test_analog", READY).require("test.analog", AnalogAnalysis).analyze("fixture")
    for fixture in fixtures[:3]:
        assert not isinstance(fixture, SimulationEngine)
        assert not isinstance(fixture, FirmwarePlanner)
        with pytest.raises(SimulatorError, match="does not provide firmware"):
            registry.select(None, None, None, fixture.id)
        with pytest.raises(CapabilityUnavailable):
            fixture.capability_catalog().require(C.GDB_SERVER, DebugEndpoint)
    assert registry.installed(Toolchain()) == []
    assert registry.capability_catalog("test_rtl", READY).require("test.waveform", WaveformOutput).waveform()
    assert "test.analog" not in [item.descriptor.id for item in RtlFixture().capability_catalog().statuses()]


def test_partial_and_wrong_service_bindings_fail_before_registration():
    with pytest.raises(TypeError, match="does not implement"):
        CapabilityBinding(CapabilityDescriptor("test.analog", "Analog"), AnalogAnalysis, object())
    with pytest.raises(TypeError, match="must be callable"):
        CapabilityBinding(CapabilityDescriptor("test.analog", "Analog"), AnalogAnalysis,
                          SimpleNamespace(analyze=10))
    with pytest.raises(ValueError, match="requires an operational"):
        CapabilityBinding(CapabilityDescriptor("test.analog", "Analog"), service=object())
    with pytest.raises(TypeError, match="runtime-checkable"):
        CapabilityBinding(CapabilityDescriptor("test.analog", "Analog"), object, object())


@pytest.mark.parametrize("identifier", ["", "invalid capability", "../escape", "Bad"])
def test_identifiers_are_stable_namespaced_keys(identifier):
    with pytest.raises(ValueError):
        CapabilityDescriptor(identifier, "Invalid")


def test_invalid_and_inconsistent_declarations_are_rejected():
    descriptor = CapabilityDescriptor("test.analog", "Analog")
    with pytest.raises(ValueError, match="duplicate"):
        CapabilityCatalog((CapabilityBinding(descriptor), CapabilityBinding(descriptor)))
    with pytest.raises(ValueError, match="cannot support"):
        replace(descriptor, engine=Fact(A.UNSUPPORTED, "Engine has no analog solver"))
    with pytest.raises(ValueError, match="cannot bind"):
        CapabilityBinding(replace(descriptor, adapter=Fact(A.UNSUPPORTED, "Not implemented")),
                          AnalogAnalysis, AnalogFixture())
    with pytest.raises(ValueError, match="explanation"):
        Fact(A.UNKNOWN, "")
    with pytest.raises(ValueError, match="immutable"):
        replace(descriptor, states={"PAUSED"})
    with pytest.raises(TypeError, match="immutable"):
        CapabilityCatalog([])
    with pytest.raises(TypeError, match="MemoryAccess operation contract"):
        CapabilityBinding(CapabilityDescriptor(C.MEMORY, "Cannot advertise memory without a service"))


def test_registration_validates_the_catalog_and_duplicate_ids():
    class Invalid(AnalogFixture):
        def capability_catalog(self, context=READY):
            return []
    with pytest.raises(TypeError, match="validated"):
        EngineRegistry([Invalid()])
    with pytest.raises(ValueError, match="already registered"):
        EngineRegistry([AnalogFixture(), AnalogFixture()])


def test_unregistered_capability_is_explicitly_unsupported_and_upstream_unknown():
    status = AnalogFixture().capability_catalog().status(C.REGISTERS)
    assert status.descriptor.engine.state is A.UNKNOWN
    assert status.descriptor.adapter.state is A.UNSUPPORTED
    assert not status.available
    with pytest.raises(CapabilityUnavailable, match="No ForgeM"):
        status.require()


@pytest.mark.parametrize("fact", [
    Fact(A.UNKNOWN, "Feature negotiation has not run"),
    Fact(A.UNAVAILABLE, "Install the dependency"),
    Fact(A.TEMPORARY, "Server is reconnecting"),
    Fact(A.UNSUPPORTED, "Installed version lacks this operation"),
])
def test_unknown_unavailable_and_temporary_facts_fail_closed(fact):
    catalog = AnalogFixture().capability_catalog(replace(READY, environment=fact))
    status = catalog.status("test.analog")
    assert not status.available and fact.reason in status.reason
    with pytest.raises(CapabilityUnavailable, match=fact.reason):
        catalog.require("test.analog", AnalogAnalysis)


def test_specialized_errors_propagate_without_fake_success():
    catalog = AnalogFixture().capability_catalog()
    with pytest.raises(ValueError, match="Only a test"):
        catalog.require("test.analog", AnalogAnalysis).analyze("invalid")
    with pytest.raises(CapabilityUnavailable, match="no service"):
        catalog.require("test.analog", WaveformOutput)


def test_gdb_protocols_use_the_real_controller_and_preserve_error_replies():
    sent, replies = [], []
    controller = GdbController(sent.append)
    catalog = debugger_catalog(controller, READY)
    for key, protocol in (
        (C.EXECUTION, ExecutionControl), (C.BREAKPOINTS, BreakpointControl), (C.MEMORY, MemoryAccess),
        (C.REGISTERS, RegisterAccess), (C.VARIABLES, VariableInspection), (C.DISASSEMBLY, Disassembly),
    ):
        assert catalog.require(key, protocol) is controller
    token = catalog.require(C.MEMORY, MemoryAccess).read_memory(0x20000000, 4, replies.append)
    controller.feed(f'{token}^error,msg="Cannot access memory"')
    assert replies[0].is_error and "Cannot access" in replies[0].error_message
    assert "-data-read-memory-bytes" in sent[0]


@pytest.mark.parametrize("state,execution,memory", [
    ("CREATED", False, False), ("CONFIGURING", False, False), ("STARTING", False, False),
    ("PAUSED", True, True), ("RUNNING", True, False), ("STOPPING", False, False),
    ("STOPPED", False, False), ("FAILED", False, False), ("DISPOSED", False, False),
])
def test_session_restrictions_do_not_send_requests(state, execution, memory):
    sent = []
    catalog = debugger_catalog(GdbController(sent.append), replace(READY, state=state))
    assert catalog.status(C.EXECUTION).available is execution
    assert catalog.status(C.MEMORY).available is memory
    if not memory:
        with pytest.raises(CapabilityUnavailable, match=state):
            catalog.require(C.MEMORY, MemoryAccess)
    assert sent == []


@pytest.mark.parametrize("engine,command", [(RenodeEngine(), "machine Reset"), (QemuEngine(), "system_reset"),
                                         (ProbeServer("openocd"), "reset halt"), (ProbeServer("pyocd"), "reset halt")])
def test_existing_servers_expose_their_own_reset_and_endpoint(engine, command):
    plan = SimPlan([], engine.id, "test", "fixture", {}, "", gdb_port=3333)
    catalog = engine.capability_catalog(replace(READY, plan=plan))
    assert catalog.require(C.RESET, ResetCommand).reset_command() == command
    assert catalog.require(C.GDB_SERVER, DebugEndpoint).debug_endpoint(plan) == ("127.0.0.1", 3333)
    with pytest.raises(ValueError, match="No GDB"):
        engine.debug_endpoint(replace(plan, gdb_port=0))
    assert not catalog.status(C.LIVE_MEMORY).available


def test_pyocd_has_no_fake_live_memory_operation():
    catalog = ProbeServer("pyocd").capability_catalog(READY)
    status = catalog.status(C.LIVE_MEMORY)
    assert status.descriptor.adapter.state is A.UNSUPPORTED
    assert "pyOCD" in status.reason and "halt" in status.reason
    with pytest.raises(CapabilityUnavailable, match="pyOCD"):
        catalog.require(C.LIVE_MEMORY, LiveMemoryProvider)


def test_probe_plan_reports_only_the_configured_tcl_port(monkeypatch):
    from forgem.core import flasher
    target = Target(debug=DebugSettings(probe="openocd"))
    monkeypatch.setattr(flasher, "gdbserver_command", lambda *_args: [sys.executable])
    plan = ProbeServer("openocd").plan(None, target, Toolchain(), None)
    assert plan.live is None
    monkeypatch.setattr(flasher, "gdbserver_command", lambda *_args: [sys.executable, "-c", "tcl_port 4567"])
    plan = ProbeServer("openocd").plan(None, target, Toolchain(), None)
    assert plan.live == ("openocd", 4567)


def test_missing_dependencies_do_not_mask_static_installation_support(monkeypatch):
    from forgem.core import tools
    monkeypatch.setattr(tools, "platform_info", lambda: ("linux", "x86_64"))
    engine = QemuEngine()
    context = replace(READY, environment=UNKNOWN, toolchain=Toolchain(qemu="/nonexistent/forgem-qemu"))
    catalog = engine.capability_catalog(context)
    assert catalog.status(C.RESET).environment.state is A.UNAVAILABLE
    assert catalog.status(C.RESET).descriptor.adapter.available
    assert catalog.status(C.MANAGED_INSTALL).available
    with pytest.raises(CapabilityUnavailable, match="Configure QEMU"):
        catalog.require(C.RESET, ResetCommand)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_managed_install_is_unavailable_on_unsupported_platforms(monkeypatch, platform):
    from forgem.core import tools
    monkeypatch.setattr(tools, "platform_info", lambda: (platform, "x86_64"))
    for engine in (QemuEngine(), RenodeEngine()):
        status = engine.capability_catalog().status(C.MANAGED_INSTALL)
        assert not status.available and "not available" in status.reason
        assert status.descriptor.adapter.available


def test_live_transport_opens_the_real_reader_and_propagates_errors(monkeypatch):
    from forgem.debug import live
    engine = QemuEngine()
    plan = SimPlan([], "qemu", "test", "fixture", {}, "", live=("qemu", 4567), gdb_port=4566)
    catalog = engine.capability_catalog(replace(READY, plan=plan))
    provider = catalog.require(C.LIVE_MEMORY, LiveMemoryProvider)
    seen = []
    def fail(kind, port):
        seen.append((kind, port))
        raise live.LiveError("test-owned connection refusal")
    monkeypatch.setattr(live, "connect", fail)
    with pytest.raises(live.LiveError, match="connection refusal"):
        provider.open_live(plan)
    assert seen == [("qemu", 4567)]
    with pytest.raises(CapabilityUnavailable):
        provider.open_live(replace(plan, live=("renode", 4567)))
    assert seen == [("qemu", 4567)]


def test_selection_target_changes_and_installed_build_limits_are_honest():
    target = Target(debug=DebugSettings(sim_machine="netduino2"))
    context = CapabilityContext(toolchain=Toolchain(qemu=sys.executable), target=target)
    registry = default_registry()
    qemu = registry.capability_catalog("qemu", context)
    assert qemu.status(C.FIRMWARE_LOAD).target.available
    assert not qemu.status(C.RESET).available
    assert qemu.status(C.RESET).session.state is A.UNKNOWN
    assert "not negotiated" in qemu.status(C.RESET).environment.reason
    renode = registry.capability_catalog("renode", context)
    assert not renode.status(C.FIRMWARE_LOAD).target.available
    target.debug.sim_machine = "nonexistent"
    assert not registry.capability_catalog("qemu", context).status(C.FIRMWARE_LOAD).target.available
    assert qemu.status(C.FIRMWARE_LOAD).target.available


def test_active_plan_for_another_engine_is_rejected():
    plan = SimPlan([], "renode", "test", "fixture", {}, "", gdb_port=3333)
    catalog = QemuEngine().capability_catalog(replace(READY, plan=plan))
    with pytest.raises(CapabilityUnavailable, match="another engine"):
        catalog.require(C.RESET, ResetCommand)


@pytest.mark.parametrize("channel", [None, ("renode", 4567), ("qemu", 0), ("qemu", 65536)])
def test_invalid_plan_transports_are_unavailable_before_requests(channel):
    plan = SimPlan([], "qemu", "test", "fixture", {}, "", live=channel, gdb_port=0)
    catalog = QemuEngine().capability_catalog(replace(READY, plan=plan))
    assert not catalog.status(C.LIVE_MEMORY).available
    assert not catalog.status(C.GDB_SERVER).available
    with pytest.raises(CapabilityUnavailable, match="No GDB endpoint"):
        catalog.require(C.GDB_SERVER, DebugEndpoint)


def test_legacy_firmware_contract_and_flags_remain_available():
    for engine in default_registry().engines():
        assert isinstance(engine, SimulationEngine)
        ids = {status.descriptor.id for status in engine.capability_catalog().statuses()}
        assert {cap.value for cap in engine.capabilities()} <= ids
        assert not engine.capability_catalog().status("test.analog").available
