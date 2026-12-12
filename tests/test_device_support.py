"""Per-MCU support levels (DEV-01): known, build, debug and simulation, for every device."""

import ast
from pathlib import Path

import pytest

from forgem.core.devices import BUILTIN_DEVICES, Device, MemoryRegion, all_devices
from forgem.engines.capabilities import Availability
from forgem.engines.device_support import ASPECTS, device_support

LEVELS = {"known": {"built-in", "cmsis-pack", "board-package"}, "build": {"generated", "unsupported"},
          "debug": {"configured", "unknown"}, "simulation": {"peripherals", "core-only", "none"}}


def device(**changes):
    base = dict(name="X1", vendor="V", core="Cortex-M4", fpu="sp", clock_hz=1,
                flash=MemoryRegion("FLASH", 0x08000000, 0x10000), ram=MemoryRegion("RAM", 0x20000000, 0x4000))
    return Device(**{**base, **changes})


@pytest.mark.parametrize("name", sorted(BUILTIN_DEVICES))
def test_every_built_in_device_has_all_four_aspects_with_reasons(name):
    support = device_support(BUILTIN_DEVICES[name])
    assert tuple(item.name for item in support.aspects) == ASPECTS
    for item in support.aspects:
        assert item.level in LEVELS[item.name] and item.fact.reason.strip()
    assert support.aspect("known").level == "built-in"
    assert support.aspect("build").level == "generated"
    assert "not verified it on hardware" in support.aspect("debug").fact.reason or \
        support.aspect("debug").level == "unknown"
    assert (support.aspect("simulation").level == "none") == (not support.simulation_boards)


def test_the_seed_parts_get_the_expected_simulation_levels():
    levels = {name: device_support(BUILTIN_DEVICES[name]).aspect("simulation").level for name in BUILTIN_DEVICES}
    assert levels["STM32F103C8"] == "peripherals" and levels["STM32F407VG"] == "peripherals"
    assert levels["RP2040"] == "none" and levels["LPC1768"] == "none"
    peripherals = device_support(BUILTIN_DEVICES["STM32F103C8"])
    assert peripherals.simulation_boards[0] == "renode:stm32f103"
    assert "netduino2" in peripherals.simulation_boards


def test_every_device_in_the_database_is_classified():
    for found in all_devices().values():
        support = device_support(found)
        assert all(item.level in LEVELS[item.name] for item in support.aspects)


def test_core_only_simulation_needs_a_matching_qemu_core_fpu_and_memory_map():
    core_only = device_support(device(name="QQ1", core="Cortex-M3", fpu="none"))
    assert core_only.aspect("simulation").level == "core-only"
    assert "NVIC and SysTick only" in core_only.aspect("simulation").fact.reason
    moved = device_support(device(name="QQ2", core="Cortex-M3", fpu="none",
                                  ram=MemoryRegion("RAM", 0x30000000, 0x1000)))
    assert moved.aspect("simulation").level == "none"
    assert moved.aspect("simulation").fact.state is Availability.UNSUPPORTED


def test_a_part_with_an_fpu_is_only_offered_qemu_boards_that_have_one():
    with_fpu = device_support(device(name="QQ4", core="Cortex-M3", fpu="sp"))
    assert with_fpu.simulation_boards[0] == "netduinoplus2"
    assert "netduino2" not in with_fpu.simulation_boards and "mps2-an385" not in with_fpu.simulation_boards
    without = device_support(device(name="QQ5", core="Cortex-M3", fpu="none"))
    assert without.simulation_boards[0] == "netduino2"


def test_an_oversized_flash_is_reported_on_a_core_only_board():
    big = device_support(device(name="QQ3", core="Cortex-M3", fpu="none",
                                flash=MemoryRegion("FLASH", 0x08000000, 64 << 20)))
    reason = big.aspect("simulation").fact.reason
    assert big.aspect("simulation").level == "core-only" and "does not fit" in reason


def test_build_and_debug_levels():
    unsupported = device_support(device(name="QQ4", core="Cortex-A9"))
    assert unsupported.aspect("build").level == "unsupported"
    assert unsupported.aspect("build").fact.state is Availability.UNSUPPORTED
    unknown = device_support(device(name="QQ5", openocd_target="", pyocd_target=""))
    assert unknown.aspect("debug").level == "unknown"
    assert unknown.aspect("debug").fact.state is Availability.UNKNOWN
    configured = device_support(device(name="QQ6", openocd_target="target/x.cfg"))
    assert configured.aspect("debug").level == "configured"
    assert "has not verified it on hardware" in configured.aspect("debug").fact.reason


def test_known_level_follows_the_device_source():
    assert device_support(device(pack="Acme.DFP.1.0.0")).aspect("known").level == "cmsis-pack"
    assert device_support(device(pack="board package acme")).aspect("known").level == "board-package"


def test_summary_and_dict_are_stable():
    support = device_support(BUILTIN_DEVICES["STM32F103C8"])
    assert support.summary() == "build generated · debug configured · simulation peripherals"
    data = support.to_dict()
    assert data["device"] == "STM32F103C8" and data["simulation"]["state"] == "supported"
    assert set(data) == {"device", *ASPECTS, "simulation_boards"}


def test_support_is_computed_without_files_or_processes():
    source = Path(__file__).resolve().parents[1] / "forgem" / "engines" / "device_support.py"
    names = {node.id for node in ast.walk(ast.parse(source.read_text(encoding="utf-8")))
             if isinstance(node, ast.Name)}
    assert not names & {"open", "subprocess", "Popen", "os"}


def test_board_packages_stay_in_core_without_qt_or_engines():
    source = Path(__file__).resolve().parents[1] / "forgem" / "core" / "boards.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    modules |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert not any(m.startswith(("forgem.engines", "forgem.ui", "PySide6")) for m in modules)
