"""Projects that use pack components (a "Run-Time Environment").

Built from a small hand-written project and pack (no files from any vendor):

* the startup is ARM-syntax assembler in ``RTE/Device/...`` and only listed in
  the ``<RTE>`` section - its vector table (with real handler names) must be
  carried over into the generated GCC startup;
* ``system_demo.c`` needs a device header from a pack: left out (with a
  warning) while the pack is missing, built once it is installed;
* a component's sources come from the pack, chosen by GCC conditions, and
  template files are never built;
* the device's ``<compile define=...>`` and ``_RTE_`` become defines.
"""

import os
import shutil
import xml.etree.ElementTree as ET
import zipfile

import pytest

from forgem.cli import main
from forgem.core import checker
from forgem.core.settings import Settings
from forgem.core.toolchain import detect
from forgem.importers.uvprojx import import_uvprojx, parse_armasm_startup, required_packs
from forgem.packs import cmsis_pack
from forgem.packs.components import (ComponentRef, Conditions, PackRef, component_files, device_compile_info,
                                     find_installed_pack, gcc_context, parse_pack_spec)

STARTUP_S = """; armasm-syntax startup written for this test
Stack_Size      EQU     0x00000600
Heap_Size       EQU     0x00000100
                AREA    RESET, DATA, READONLY
                EXPORT  __Vectors
__Vectors       DCD     __initial_sp               ; Top of Stack
                DCD     Reset_Handler              ; Reset Handler
                DCD     NMI_Handler
                DCD     HardFault_Handler
                DCD     MemManage_Handler
                DCD     BusFault_Handler
                DCD     UsageFault_Handler
                DCD     0, 0, 0, 0                 ; Reserved (several per line)
                DCD     SVC_Handler
                DCD     DebugMon_Handler
                DCD     0
                DCD     PendSV_Handler
                DCD     SysTick_Handler
                ; External Interrupts
                DCD     WWDG_IRQHandler
                DCD     0
                DCD     UART1_IRQHandler
__Vectors_End
                THUMB
                END
"""

UVPROJX = """<?xml version="1.0" encoding="UTF-8"?>
<Project>
  <Targets><Target>
    <TargetName>Target 1</TargetName>
    <uAC6>1</uAC6>
    <TargetOption>
      <TargetCommonOption>
        <Device>STM32F103C8</Device><Vendor>STMicroelectronics</Vendor>
        <Cpu>IRAM(0x20000000,0x00005000) IROM(0x08000000,0x00010000) CPUTYPE("Cortex-M3")</Cpu>
      </TargetCommonOption>
      <TargetArmAds><Cads><Optim>1</Optim><v6Lang>1</v6Lang><VariousControls><Define></Define></VariousControls></Cads>
      <LDads><umfTarg>1</umfTarg></LDads></TargetArmAds>
    </TargetOption>
    <Groups><Group><GroupName>App</GroupName><Files>
      <File><FileName>main.c</FileName><FileType>1</FileType><FilePath>.\\main.c</FilePath></File>
    </Files></Group></Groups>
  </Target></Targets>
  <RTE>
    <components>
      <component Cclass="CMSIS" Cgroup="CORE" Cvendor="Demo"><package name="Core_Pack" vendor="Demo" version="1.0.0"
        url="https://example.invalid/packs/"/><targetInfos><targetInfo name="Target 1"/></targetInfos></component>
      <component Cclass="Device" Cgroup="Startup" Cvendor="Demo"><package name="Chip_DFP" vendor="Demo"
        version="2.0.0"/><targetInfos><targetInfo name="Target 1"/></targetInfos></component>
      <component Cbundle="Tiny" Cclass="RTOS" Cgroup="Kernel" Cvariant="Cortex-M"><package name="TinyOS"
        vendor="Demo" version="0.1.0"/><targetInfos><targetInfo name="Target 1"/></targetInfos></component>
    </components>
    <files>
      <file attr="config" category="source" name="Device\\Source\\ARM\\startup_demo.s">
        <instance index="0">RTE\\Device\\STM32F103C8\\startup_demo.s</instance>
        <targetInfos><targetInfo name="Target 1"/></targetInfos></file>
      <file attr="config" category="source" name="Device\\Source\\system_demo.c">
        <instance index="0">RTE\\Device\\STM32F103C8\\system_demo.c</instance>
        <targetInfos><targetInfo name="Target 1"/></targetInfos></file>
      <file attr="config" category="header" name="Config\\tiny_config.h">
        <instance index="0">RTE\\RTOS\\tiny_config.h</instance></file>
    </files>
  </RTE>
</Project>
"""

MAIN_C = """#include "tiny_os.h"
#include "RTE_Components.h"
volatile int uart_hits;
void UART1_IRQHandler(void) { uart_hits++; }
int main(void) { for (int i = 0; i < 3; i++) { tiny_tick(); } // C99 + // comment in "c90" mode
    for (;;) {} }
"""

SYSTEM_C = '#include "demo_chip.h"\nvoid SystemInit(void) { DEMO_CLOCK_SETUP(); }\n'

CORE_PDSC = """<package><vendor>Demo</vendor><name>Core_Pack</name>
<releases><release version="1.0.0"/></releases>
<components><component Cclass="CMSIS" Cgroup="CORE"><files>
  <file category="include" name="Core/Include/"/>
  <file category="sourceC" attr="template" name="Templates/main_template.c"/>
</files></component></components></package>"""

DFP_PDSC = """<package><vendor>Demo</vendor><name>Chip_DFP</name>
<releases><release version="2.0.0"/></releases>
<devices><family Dfamily="Demo F1" Dvendor="STMicroelectronics:13">
  <processor Dcore="Cortex-M3" Dfpu="NO_FPU"/>
  <subFamily DsubFamily="F103"><compile header="Device\\Include\\demo_chip.h" define="DEMO_CHIP_MD"/>
    <device Dname="STM32F103C8"><memory id="IROM1" start="0x08000000" size="0x10000" startup="1" default="1"/>
      <memory id="IRAM1" start="0x20000000" size="0x5000" default="1"/></device>
  </subFamily></family></devices></package>"""

OS_PDSC = """<package><vendor>Demo</vendor><name>TinyOS</name>
<releases><release version="0.1.0"/></releases>
<conditions>
  <condition id="GCC CM3"><require Tcompiler="GCC"/><require condition="CM3 core"/></condition>
  <condition id="ARMCC CM3"><require Tcompiler="ARMCC"/><require condition="CM3 core"/></condition>
  <condition id="CM3 core"><accept Dcore="Cortex-M3"/><accept Dcore="SC300"/></condition>
  <condition id="Has FPU"><require Dfpu="FPU"/></condition>
  <condition id="Not M0"><deny Dcore="Cortex-M0*"/></condition>
</conditions>
<components><bundle Cbundle="Tiny" Cclass="RTOS">
  <component Cgroup="Kernel" Cvariant="Cortex-M" condition="Not M0"><files>
    <file category="include" name="Source/include/"/>
    <file category="source" name="Source/kernel.c"/>
    <file category="source" name="Source/port_gcc.c" condition="GCC CM3"/>
    <file category="source" name="Source/port_armcc.c" condition="ARMCC CM3"/>
    <file category="source" name="Source/fpu_support.c" condition="Has FPU"/>
    <file category="header" attr="config" name="Config/tiny_config.h"/>
  </files></component>
</bundle></components></package>"""


def make_pack(folder, name, pdsc, files):
    path = folder / f"{name}.pack"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(f"{name.rsplit('.', 1)[0] if name.count('.') > 2 else name}.pdsc", pdsc)
        for n, data in files.items():
            zf.writestr(n, data)
    return path


def packs(tmp_path):
    d = tmp_path / "packfiles"
    d.mkdir(exist_ok=True)
    return [
        make_pack(d, "Demo.Core_Pack.1.0.0", CORE_PDSC, {
            "Core/Include/core_demo.h": "#define CORE_DEMO 1\n",
            "Templates/main_template.c": "#error templates must never be built\n"}),
        make_pack(d, "Demo.Chip_DFP.2.0.0", DFP_PDSC, {
            "Device/Include/demo_chip.h": "#ifndef DEMO_CHIP_MD\n#error device define missing\n#endif\n"
                                          "#define DEMO_CLOCK_SETUP() do { } while (0)\n"}),
        make_pack(d, "Demo.TinyOS.0.1.0", OS_PDSC, {
            "Source/include/tiny_os.h": '#include "tiny_config.h"\nvoid tiny_tick(void);\n',
            "Source/kernel.c": '#include "tiny_os.h"\nstatic int ticks;\nvoid tiny_tick(void) { ticks += TINY_STEP; }\n',
            "Source/port_gcc.c": "int tiny_port_gcc;\n",
            "Source/port_armcc.c": "#error the ARMCC port must not be picked for GCC\n",
            "Source/fpu_support.c": "#error this core has no FPU\n"}),
    ]


@pytest.fixture
def rte_project(tmp_path):
    root = tmp_path / "proj"
    (root / "RTE" / "Device" / "STM32F103C8").mkdir(parents=True)
    (root / "RTE" / "RTOS").mkdir()
    (root / "RTE" / "_Target_1").mkdir()
    (root / "Demo.uvprojx").write_text(UVPROJX)
    (root / "main.c").write_text(MAIN_C)
    (root / "RTE" / "Device" / "STM32F103C8" / "startup_demo.s").write_text(STARTUP_S)
    (root / "RTE" / "Device" / "STM32F103C8" / "system_demo.c").write_text(SYSTEM_C)
    (root / "RTE" / "RTOS" / "tiny_config.h").write_text("#define TINY_STEP 1\n")
    (root / "RTE" / "_Target_1" / "RTE_Components.h").write_text("#define RTE_TINY_OS\n")
    return root


def install_all(tmp_path):
    for p in packs(tmp_path):
        cmsis_pack.install_pack(str(p))


# --------------------------------------------------------------- parsing
def test_parse_armasm_startup(tmp_path):
    f = tmp_path / "s.s"
    f.write_text(STARTUP_S)
    s = parse_armasm_startup(str(f))
    assert s.vectors[0] == "Reset_Handler" and s.vectors[6:10] == [None] * 4
    assert s.vectors[10] == "SVC_Handler" and s.vectors[14] == "SysTick_Handler"
    assert s.vectors[15:] == ["WWDG_IRQHandler", None, "UART1_IRQHandler"]
    assert (s.stack_size, s.heap_size) == (0x600, 0x100)
    f.write_text("  .syntax unified\n")
    assert parse_armasm_startup(str(f)) is None


def test_required_packs(rte_project):
    names = [p.full_name for p in required_packs(str(rte_project / "Demo.uvprojx"))]
    assert names == ["Demo.Core_Pack.1.0.0", "Demo.Chip_DFP.2.0.0", "Demo.TinyOS.0.1.0"]
    ref = required_packs(str(rte_project / "Demo.uvprojx"))[0]
    assert ref.download_url == "https://example.invalid/packs/Demo.Core_Pack.1.0.0.pack"


def test_pack_spec_and_lookup(tmp_path):
    assert parse_pack_spec("ARM.CMSIS.5.9.0") == PackRef("ARM", "CMSIS", "5.9.0")
    assert parse_pack_spec("Keil.STM32F1xx_DFP.pack") == PackRef("Keil", "STM32F1xx_DFP", "")
    with pytest.raises(ValueError):
        parse_pack_spec("nodots")
    assert PackRef("Keil", "X", "1.0", "http://www.keil.com/pack/").download_url.startswith("https://")
    assert find_installed_pack(PackRef("Demo", "Chip_DFP", "2.0.0")) == ""
    install_all(tmp_path)
    found = find_installed_pack(PackRef("Demo", "Chip_DFP", "9.9.9"))  # other version: newest installed
    assert found.endswith(os.path.join("Demo", "Chip_DFP", "2.0.0"))


def test_conditions_for_gcc(tmp_path):
    root = ET.fromstring(OS_PDSC)
    m3 = Conditions(root, {"Tcompiler": "GCC", "Dcore": "Cortex-M3", "Dfpu": "NO_FPU"})
    assert m3.holds("GCC CM3") and not m3.holds("ARMCC CM3") and not m3.holds("Has FPU") and m3.holds("Not M0")
    m0 = Conditions(root, {"Tcompiler": "GCC", "Dcore": "Cortex-M0+", "Dfpu": "NO_FPU"})
    assert not m0.holds("GCC CM3") and not m0.holds("Not M0")
    m4f = Conditions(root, {"Tcompiler": "GCC", "Dcore": "Cortex-M4", "Dfpu": "SP_FPU"})
    assert m4f.holds("Has FPU") and m4f.holds("unknown-id")


def test_component_files_pick_gcc_sources_and_skip_templates(tmp_path):
    install_all(tmp_path)
    ctx = {"Tcompiler": "GCC", "Dcore": "Cortex-M3", "Dfpu": "NO_FPU"}
    os_dir = find_installed_pack(PackRef("Demo", "TinyOS"))
    files = component_files(os_dir, ComponentRef("RTOS", "Kernel", cvariant="Cortex-M", cbundle="Tiny"), ctx)
    assert files.found
    assert [os.path.basename(s) for s in files.sources] == ["kernel.c", "port_gcc.c"]
    assert files.include_dirs == [os.path.join(os_dir, "Source", "include")]
    core = component_files(find_installed_pack(PackRef("Demo", "Core_Pack")), ComponentRef("CMSIS", "CORE"), ctx)
    assert core.sources == [] and core.include_dirs[0].endswith(os.path.join("Core", "Include"))
    dirs, defines = device_compile_info(find_installed_pack(PackRef("Demo", "Chip_DFP")), "STM32F103C8")
    assert dirs[0].endswith(os.path.join("Device", "Include")) and defines == ["DEMO_CHIP_MD"]
    assert component_files(os_dir, ComponentRef("RTOS", "Nope"), ctx).found is False
    assert gcc_context(None, core="Cortex-M7", fpu="dp")["Dfpu"] == "DP_FPU"


# ---------------------------------------------------------------- import
def test_import_without_packs(rte_project):
    res = import_uvprojx(str(rte_project / "Demo.uvprojx"))
    p, t = res.project, res.project.target()
    rte_files = p.group("RTE").files
    assert "RTE/Device/STM32F103C8/startup_demo.s" in rte_files and "RTE/RTOS/tiny_config.h" in rte_files
    assert "RTE/Device/STM32F103C8/startup_demo.s" in t.excluded_files
    assert "RTE/Device/STM32F103C8/system_demo.c" in t.excluded_files  # its header's pack is missing
    assert "RTE/RTOS" in t.include_paths and "RTE/_Target_1" in t.include_paths
    assert t.c_standard == "gnu99" and "_RTE_" in t.defines
    text = "\n".join(res.warnings)
    assert "demo_chip.h" in text and "SystemInit" in text
    assert "pack Demo.TinyOS.0.1.0 is not installed" in text and "forgem packs install" in text
    assert "became 'gnu99'" in text
    startup = (rte_project / "startup" / "startup_stm32f103c8_gcc.c").read_text()
    table =startup.split("g_vector_table[])(void) = {")[1].split("};")[0]
    entries = [ln.strip().split(",")[0] for ln in table.strip().splitlines()]
    assert entries[16:19] == ["WWDG_IRQHandler", "0", "UART1_IRQHandler"]
    assert "IRQ0_Handler" not in startup
    ld = (rte_project / "ld" / "stm32f103c8.ld").read_text()
    assert "_Min_Stack_Size = 0x600" in ld


def test_import_with_packs_installed(rte_project, tmp_path):
    install_all(tmp_path)
    res = import_uvprojx(str(rte_project / "Demo.uvprojx"))
    t = res.project.target()
    assert "RTE/Device/STM32F103C8/system_demo.c" not in t.excluded_files
    assert "DEMO_CHIP_MD" in t.defines
    srcs = [os.path.basename(s) for s in res.project.group("RTE (from packs)").files]
    assert srcs == ["kernel.c", "port_gcc.c"]
    assert any(i.endswith(os.path.join("Device", "Include")) for i in t.include_paths)
    assert not any("is not installed" in w for w in res.warnings)


def test_cli_packs_install_and_list(tmp_path, capsys):
    pack_files = packs(tmp_path)
    assert main(["packs", "list"]) == 0 and "no packs installed" in capsys.readouterr().out
    assert main(["packs", "install", *map(str, pack_files)]) == 0
    assert main(["packs", "list"]) == 0
    out = capsys.readouterr().out
    assert "Demo.TinyOS.0.1.0" in out and "Demo.Chip_DFP.2.0.0" in out
    assert main(["packs", "install"]) == 2
    assert main(["packs", "install", "not-a-spec"]) == 1


# ------------------------------------------------------- real toolchain
TC = detect(Settings())


@pytest.mark.skipif(not TC.can_build, reason="arm-none-eabi-gcc not installed")
def test_rte_project_builds_for_real(rte_project, tmp_path):
    install_all(tmp_path)
    work = tmp_path / "work"
    rep = checker.check_project(str(rte_project / "Demo.uvprojx"), TC, str(work))
    assert rep.status == checker.PASS, checker.render_text([rep])
    from forgem.core.elfinfo import read_elf
    elf = read_elf(str(work / "build" / "Target_1" / "Demo.elf"))
    assert {"tiny_tick", "SystemInit", "UART1_IRQHandler"} <= set(elf.symbols)
    vec = elf.read(elf.section(".isr_vector").addr, 4 * 19)
    uart_slot = int.from_bytes(vec[18 * 4:19 * 4], "little")
    assert uart_slot & ~1 == elf.symbols["UART1_IRQHandler"].value & ~1  # the handler is wired in
    assert not os.path.exists(rte_project / "build")


# ------------------------------------------- Keil PACK paths and MDK 5.1x layout
def test_map_keil_pack_path_exact_version(tmp_path):
    from forgem.importers.uvprojx import map_keil_pack_path
    install_all(tmp_path)
    notes: list[str] = []
    got = map_keil_pack_path(r"C:\Keil_v5\ARM\PACK\Demo\TinyOS\0.1.0\Source\kernel.c", notes)
    assert got == os.path.join(cmsis_pack.packs_dir(), "Demo", "TinyOS", "0.1.0", "Source", "kernel.c")
    assert os.path.isfile(got) and notes == []


def test_map_keil_pack_path_falls_back_to_newest_installed(tmp_path):
    from forgem.importers.uvprojx import map_keil_pack_path
    install_all(tmp_path)
    notes: list[str] = []
    got = map_keil_pack_path("D:/Keil/ARM/Pack/Demo/TinyOS/0.0.9/Source/kernel.c", notes)
    assert got == os.path.join(cmsis_pack.packs_dir(), "Demo", "TinyOS", "0.1.0", "Source", "kernel.c")
    assert len(notes) == 1 and "0.0.9 is not installed" in notes[0] and "0.1.0" in notes[0]
    map_keil_pack_path("D:/Keil/ARM/Pack/Demo/TinyOS/0.0.9/Source/port_gcc.c", notes)
    assert len(notes) == 1                       # the same note is not repeated


def test_map_keil_pack_path_uninstalled_and_non_pack_paths():
    from forgem.importers.uvprojx import map_keil_pack_path
    got = map_keil_pack_path(r"C:\Keil_v5\ARM\PACK\Acme\Nope\1.2.3\src\a.c")
    assert got == os.path.join(cmsis_pack.packs_dir(), "Acme", "Nope", "1.2.3", "src", "a.c")
    assert map_keil_pack_path(r".\main.c") is None
    assert map_keil_pack_path("C:/work/project/src/main.c") is None


def _uvprojx_with_group_files(extra_files: str) -> str:
    marker = "<File><FileName>main.c</FileName>"
    return UVPROJX.replace(marker, extra_files + marker)


def test_pack_source_listed_in_a_group_is_compiled_once(rte_project, tmp_path):
    install_all(tmp_path)
    (rte_project / "Demo.uvprojx").write_text(_uvprojx_with_group_files(
        "<File><FileName>kernel.c</FileName><FileType>1</FileType>"
        "<FilePath>C:\\Keil_v5\\ARM\\PACK\\Demo\\TinyOS\\0.1.0\\Source\\kernel.c</FilePath></File>"))
    res = import_uvprojx(str(rte_project / "Demo.uvprojx"))
    every = [os.path.normcase(res.project.abspath(f)) for g in res.project.groups for f in g.files]
    kernels = [f for f in every if os.path.basename(f) == "kernel.c"]
    assert len(kernels) == 1
    assert kernels[0] == os.path.normcase(os.path.join(cmsis_pack.packs_dir(), "Demo", "TinyOS", "0.1.0",
                                                       "Source", "kernel.c"))
    rte_group = res.project.group("RTE (from packs)")
    assert rte_group is not None
    assert [os.path.basename(s) for s in rte_group.files] == ["port_gcc.c"]


def test_empty_rte_group_is_removed(rte_project, tmp_path):
    install_all(tmp_path)
    root = os.path.join("C:\\Keil_v5\\ARM\\PACK\\Demo\\TinyOS\\0.1.0\\Source")
    (rte_project / "Demo.uvprojx").write_text(_uvprojx_with_group_files("".join(
        f"<File><FileName>{n}</FileName><FileType>1</FileType><FilePath>{root}\\{n}</FilePath></File>"
        for n in ("kernel.c", "port_gcc.c"))))
    res = import_uvprojx(str(rte_project / "Demo.uvprojx"))
    assert all(g.name != "RTE (from packs)" for g in res.project.groups)


def test_rte_components_header_in_rte_root_mdk51(rte_project):
    shutil.rmtree(rte_project / "RTE" / "_Target_1")
    (rte_project / "RTE" / "RTE_Components.h").write_text("#define RTE_TINY_OS\n")
    res = import_uvprojx(str(rte_project / "Demo.uvprojx"))
    incs = [os.path.normpath(res.project.abspath(i)) for i in res.project.target().include_paths]
    assert os.path.normpath(str(rte_project / "RTE")) in incs


def test_armcc_freertos_port_is_reported(rte_project):
    port = rte_project / "FreeRTOS" / "portable" / "RVDS" / "ARM_CM3"
    port.mkdir(parents=True)
    (port / "port.c").write_text("__asm void vPortSVCHandler(void) { }\n")
    (rte_project / "Demo.uvprojx").write_text(_uvprojx_with_group_files(
        "<File><FileName>port.c</FileName><FileType>1</FileType>"
        "<FilePath>.\\FreeRTOS\\portable\\RVDS\\ARM_CM3\\port.c</FilePath></File>"))
    res = import_uvprojx(str(rte_project / "Demo.uvprojx"))
    hits = [w for w in res.warnings if "FreeRTOS port for Arm Compiler (RVDS)" in w]
    assert len(hits) == 1 and "portable/GCC/ARM_CM3/port.c" in hits[0]
