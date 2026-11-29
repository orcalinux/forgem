"""Importing a .uvprojx (the hand-written fixture under fixtures/keil_demo)."""

import os
import shutil

import pytest

from forgem.core.project import Project
from forgem.importers.uvprojx import import_uvprojx, is_arm_syntax_asm, parse_cpu_string, translate_misc

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "keil_demo")


@pytest.fixture
def imported(tmp_path):
    work = tmp_path / "keil_demo"
    shutil.copytree(FIXTURE, work)
    return import_uvprojx(str(work / "Demo.uvprojx")), work


def test_targets_groups_and_files(imported):
    result, work = imported
    p = result.project
    assert p.path == str(work / "Demo.forgem") and os.path.isfile(p.path)
    assert [t.name for t in p.targets] == ["Demo Debug", "Demo Release"]
    assert p.active_target == "Demo Debug"
    groups = {g.name: g.files for g in p.groups}
    assert groups["Application"] == ["Src/main.c", "Src/util.cpp"]
    assert groups["Startup"] == ["Startup/startup_demo.s"]
    assert groups["Libs"] == ["Libs/vendor.lib"]
    assert groups["Startup (GCC)"] == ["startup/startup_stm32f103c8_gcc.c"]
    # the saved file loads back identically
    assert Project.load(p.path).to_dict() == p.to_dict()


def test_compiler_options_translated(imported):
    p = imported[0].project
    dbg, rel = p.target("Demo Debug"), p.target("Demo Release")
    assert (dbg.device, dbg.cpu, dbg.float_abi) == ("STM32F103C8", "cortex-m3", "soft")
    assert dbg.optimization == "-O0" and rel.optimization == "-Os"
    assert dbg.c_standard == "gnu99"
    assert dbg.defines == ["USE_HAL_DRIVER", "STM32F103xB"]
    assert rel.defines == ["USE_HAL_DRIVER", "STM32F103xB", "NDEBUG"]
    assert dbg.include_paths == ["../Demo/Inc", "Inc", "../Drivers/CMSIS/Include"]
    assert "-ffunction-sections" in dbg.c_flags
    assert dbg.asm_flags == ["-DASM_DEF"]
    assert dbg.output_name == "demo_fw" and rel.output_name == "Demo"
    assert dbg.debug.target_cfg == "target/stm32f1x.cfg" and dbg.debug.pyocd_target == "stm32f103c8"


def test_arm_syntax_startup_replaced_and_linker_script_generated(imported):
    p, work = imported[0].project, imported[1]
    for t in p.targets:
        assert "Startup/startup_demo.s" in t.excluded_files
        assert t.linker_script == "ld/stm32f103c8.ld"
    startup = work / "startup" / "startup_stm32f103c8_gcc.c"
    ld = work / "ld" / "stm32f103c8.ld"
    assert startup.is_file() and "Reset_Handler" in startup.read_text()
    text = ld.read_text()
    assert "FLASH   (rx)  : ORIGIN = 0x08000000, LENGTH = 64K" in text
    assert "RAM     (rwx) : ORIGIN = 0x20000000, LENGTH = 20K" in text
    assert "Startup/startup_demo.s" not in p.source_files(p.target())


def test_warnings_for_armcc_only_things(imported):
    warnings = "\n".join(imported[0].warnings)
    assert "scatter file 'Objects/demo.sct'" in warnings
    assert "'--cpu_slack' has no GCC equivalent" in warnings
    assert "--keep=foo" in warnings
    assert "vendor.lib" in warnings and "GNU ld" in warnings
    assert "ARM-syntax assembler" in warnings
    notes = imported[0].project.notes
    assert notes[0] == "Imported from Demo.uvprojx" and all(n.startswith("WARNING:") for n in notes[1:])


def test_existing_files_are_not_overwritten(tmp_path):
    work = tmp_path / "k"
    shutil.copytree(FIXTURE, work)
    (work / "ld").mkdir()
    (work / "ld" / "stm32f103c8.ld").write_text("/* mine */")
    import_uvprojx(str(work / "Demo.uvprojx"))
    assert (work / "ld" / "stm32f103c8.ld").read_text() == "/* mine */"


def test_custom_output_path_and_no_files(tmp_path):
    work = tmp_path / "k"
    shutil.copytree(FIXTURE, work)
    out = tmp_path / "elsewhere" / "conv.forgem"
    res = import_uvprojx(str(work / "Demo.uvprojx"), str(out), generate_files=False)
    assert res.project.path == str(out)
    assert res.project.group("Application").files == ["../k/Src/main.c", "../k/Src/util.cpp"]
    assert not out.exists()  # generate_files=False writes nothing


def test_bad_input(tmp_path):
    bad = tmp_path / "bad.uvprojx"
    bad.write_text("<Project><Targets/></Project>")
    with pytest.raises(ValueError, match="no <Target>"):
        import_uvprojx(str(bad))
    bad.write_text("<NotAProject/>")
    with pytest.raises(ValueError, match="expected <Project>"):
        import_uvprojx(str(bad))
    bad.write_text("<<<")
    with pytest.raises(ValueError, match="not valid XML"):
        import_uvprojx(str(bad))


def test_unknown_device_uses_cpu_string_memory(tmp_path):
    xml = """<Project><Targets><Target><TargetName>T</TargetName><TargetOption><TargetCommonOption>
      <Device>MYCHIP123</Device><Cpu>IRAM(0x20000000,0x8000) IROM(0x00000000,0x40000) CPUTYPE("Cortex-M4") FPU2</Cpu>
      </TargetCommonOption><TargetArmAds><Cads><Optim>3</Optim></Cads></TargetArmAds></TargetOption>
      <Groups/></Target></Targets></Project>"""
    f = tmp_path / "x.uvprojx"
    f.write_text(xml)
    t = import_uvprojx(str(f)).project.target()
    assert (t.cpu, t.float_abi, t.fpu, t.optimization) == ("cortex-m4", "hard", "fpv4-sp-d16", "-O2")
    ld = (tmp_path / "ld" / "mychip123.ld").read_text()
    assert "ORIGIN = 0x00000000, LENGTH = 256K" in ld and "ORIGIN = 0x20000000, LENGTH = 32K" in ld


def test_parse_cpu_string():
    info = parse_cpu_string('IRAM(0x20000000,0x00020000) IRAM2(0x10000000,0x10000) IROM(0x08000000,0x100000) '
                            'CPUTYPE("Cortex-M4") FPU2 CLOCK(168000000)')
    assert info["core"] == "Cortex-M4" and info["fpu"] == "sp" and info["clock"] == 168000000
    assert info["irom"] == [(0x08000000, 0x100000)]
    assert info["iram"] == [(0x20000000, 0x20000), (0x10000000, 0x10000)]
    assert parse_cpu_string('CPUTYPE("Cortex-M7") FPU3(DFPU)')["fpu"] == "dp"
    assert parse_cpu_string('CPUTYPE("Cortex-M0+")')["fpu"] == "none"


def test_translate_misc():
    w = []
    flags = translate_misc("--c99 --split_sections -DFOO -Iinc -Wno-unused --wchar32 -fshort-enums", w, "C")
    assert flags == ["-std=gnu99", "-ffunction-sections", "-DFOO", "-Iinc", "-Wno-unused", "-fshort-enums"]
    assert len(w) == 1 and "--wchar32" in w[0]


def test_is_arm_syntax_asm(tmp_path):
    arm = tmp_path / "a.s"
    arm.write_text("    AREA RESET, DATA, READONLY\n    EXPORT __Vectors\n")
    gnu = tmp_path / "g.s"
    gnu.write_text("  .syntax unified\n  .section .isr_vector\n  .word _estack\n")
    assert is_arm_syntax_asm(str(arm)) and not is_arm_syntax_asm(str(gnu))
    assert not is_arm_syntax_asm(str(tmp_path / "missing.s"))
