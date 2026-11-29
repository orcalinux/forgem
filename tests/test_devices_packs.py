"""Device database, project templates and CMSIS-Pack reading/installing."""

import os
import zipfile

import pytest

from forgem.core.devices import BUILTIN_DEVICES, all_devices, core_to_gcc_cpu, fpu_for_core, get_device
from forgem.core.project import Project
from forgem.core.templates import create_project, linker_script, startup_c
from forgem.packs import cmsis_pack

PDSC = """<?xml version="1.0" encoding="UTF-8"?>
<package schemaVersion="1.7" xmlns:xs="http://www.w3.org/2001/XMLSchema-instance">
  <vendor>Acme</vendor>
  <name>AC1_DFP</name>
  <description>Acme   AC1 series   device support</description>
  <releases><release version="1.2.3">first</release><release version="1.0.0">old</release></releases>
  <devices>
    <family Dfamily="AC1 Series" Dvendor="Acme:99">
      <processor Dcore="Cortex-M4" Dfpu="SP_FPU" Dclock="80000000"/>
      <debug svd="SVD\\AC1.svd"/>
      <memory id="IRAM1" start="0x20000000" size="0x8000" default="1"/>
      <subFamily DsubFamily="AC1x">
        <device Dname="AC1100">
          <memory id="IROM1" start="0x08000000" size="0x20000" startup="1" default="1"/>
        </device>
        <device Dname="AC1200">
          <memory id="IROM1" start="0x08000000" size="0x40000" startup="1" default="1"/>
          <memory id="IRAM2" start="0x10000000" size="0x4000"/>
          <variant Dvariant="AC1200-Q"/>
          <variant Dvariant="AC1200-B"><processor Dcore="Cortex-M4" Dfpu="NO_FPU"/></variant>
        </device>
      </subFamily>
    </family>
  </devices>
</package>
"""


def make_pack(tmp_path, extra=None):
    path = tmp_path / "Acme.AC1_DFP.1.2.3.pack"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("Acme.AC1_DFP.pdsc", PDSC)
        zf.writestr("SVD/AC1.svd", "<device><name>AC1</name></device>")
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return path


# ------------------------------------------------------------------ devices
def test_seed_devices_present_with_sizes():
    expected = {
        "STM32F103C8": ("Cortex-M3", 64, 20), "STM32F401RE": ("Cortex-M4", 512, 96),
        "STM32F407VG": ("Cortex-M4", 1024, 128), "nRF52832": ("Cortex-M4", 512, 64),
        "RP2040": ("Cortex-M0+", 2048, 264), "LPC1768": ("Cortex-M3", 512, 32),
    }
    for name, (core, flash_k, ram_k) in expected.items():
        d = BUILTIN_DEVICES[name]
        assert (d.core, d.flash.size // 1024, d.ram.size // 1024) == (core, flash_k, ram_k)
        assert d.openocd_target and d.pyocd_target


def test_device_lookup():
    assert get_device("stm32f103c8").name == "STM32F103C8"
    assert get_device("STM32F103C8T6").name == "STM32F103C8"  # package suffix
    assert get_device("NOPE") is None and get_device("") is None


@pytest.mark.parametrize("core,cpu", [("Cortex-M0+", "cortex-m0plus"), ("CM4", "cortex-m4"),
                                      ("Cortex-M4F", "cortex-m4"), ("Cortex-M33", "cortex-m33"), ("", "cortex-m3")])
def test_core_to_gcc_cpu(core, cpu):
    assert core_to_gcc_cpu(core) == cpu


def test_fpu_for_core():
    assert fpu_for_core("Cortex-M4", "sp") == "fpv4-sp-d16"
    assert fpu_for_core("Cortex-M7", "dp") == "fpv5-d16"
    assert fpu_for_core("Cortex-M3", "sp") == "" and fpu_for_core("Cortex-M4", "none") == ""


# ---------------------------------------------------------------- templates
@pytest.mark.parametrize("name", sorted(BUILTIN_DEVICES))
def test_create_project_for_every_seed_device(tmp_path, name):
    p = create_project(str(tmp_path / name), name, name)
    assert os.path.isfile(p.path) and Project.load(p.path).name == name
    assert [t.name for t in p.targets] == ["Debug", "Release"]
    for f in p.all_files() + [p.target().linker_script]:
        assert os.path.isfile(p.abspath(f)), f
    dev = BUILTIN_DEVICES[name]
    assert p.target().cpu == dev.gcc_cpu
    assert p.target("Release").optimization == "-Os" and p.target("Release").defines == ["NDEBUG"]


def test_startup_and_linker_script_contents():
    m0 = BUILTIN_DEVICES["RP2040"]
    s = startup_c(m0)
    assert "Reset_Handler" in s and "HardFault_Handler" in s
    assert ".boot2" in linker_script(m0)
    m4 = BUILTIN_DEVICES["STM32F407VG"]
    ld = linker_script(m4)
    assert "CCMRAM" in ld and "LENGTH = 1024K" in ld and "_estack" in ld
    assert ".boot2" not in ld


def test_create_project_never_overwrites(tmp_path):
    folder = tmp_path / "p"
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "main.c").write_text("/* keep me */")
    create_project(str(folder), "p", "STM32F103C8")
    assert (folder / "src" / "main.c").read_text() == "/* keep me */"
    with pytest.raises(ValueError):
        create_project(str(tmp_path / "q"), "q", "NotADevice")


# -------------------------------------------------------------------- packs
def test_parse_pdsc_inheritance_and_variants():
    info = cmsis_pack.parse_pdsc(PDSC, "/packs/acme")
    assert (info.vendor, info.name, info.version) == ("Acme", "AC1_DFP", "1.2.3")
    assert info.description == "Acme AC1 series device support"
    devs = {d.name: d for d in info.devices}
    assert sorted(devs) == ["AC1100", "AC1200-B", "AC1200-Q"]
    small = devs["AC1100"]
    assert (small.core, small.fpu, small.clock_hz, small.vendor) == ("Cortex-M4", "sp", 80000000, "Acme")
    assert (small.flash.start, small.flash.size, small.ram.size) == (0x08000000, 0x20000, 0x8000)
    assert small.svd_path == os.path.normpath("/packs/acme/SVD/AC1.svd")
    assert small.pack == "Acme.AC1_DFP.1.2.3"
    assert devs["AC1200-Q"].flash.size == 0x40000 and devs["AC1200-Q"].extra_ram[0].start == 0x10000000
    assert devs["AC1200-B"].fpu == "none"


def test_read_and_install_pack_registers_devices(tmp_path, isolated_config):
    pack = make_pack(tmp_path)
    assert [d.name for d in cmsis_pack.read_pack(str(pack)).devices][0] == "AC1100"
    info = cmsis_pack.install_pack(str(pack))
    dest = os.path.join(str(isolated_config), "packs", "Acme", "AC1_DFP", "1.2.3")
    assert os.path.isfile(os.path.join(dest, "SVD", "AC1.svd"))
    dev = get_device("AC1100")
    assert dev is not None and dev.svd_path == os.path.join(dest, "SVD", "AC1.svd")
    assert "AC1200-Q" in all_devices()
    assert cmsis_pack.installed_packs() == [("Acme", "AC1_DFP", "1.2.3", dest)]
    assert cmsis_pack.find_svd_files(dest) == [os.path.join(dest, "SVD", "AC1.svd")]
    assert info.full_name == "Acme.AC1_DFP.1.2.3"
    # a project for a pack device picks up its SVD
    p = create_project(str(tmp_path / "acme"), "acme", "AC1100")
    assert p.target().debug.svd_file == dev.svd_path and p.target().float_abi == "hard"


def test_unsafe_pack_is_refused(tmp_path):
    pack = make_pack(tmp_path, {"../../evil.txt": "x"})
    with pytest.raises(ValueError, match="unsafe"):
        cmsis_pack.install_pack(str(pack))
    assert not (tmp_path / "evil.txt").exists()


def test_pack_without_pdsc(tmp_path):
    bad = tmp_path / "bad.pack"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("readme.txt", "hi")
    with pytest.raises(ValueError, match="no .pdsc"):
        cmsis_pack.read_pack(str(bad))


def test_parse_pidx_and_urls():
    pidx = """<index xmlns:xs="x"><vendor>Keil</vendor><pindex>
      <pdsc url="https://example.org/packs/" vendor="Acme" name="AC1_DFP" version="1.2.3"/>
      <pdsc url="https://example.org/other" name="Foo.Bar_DFP.pdsc" version="2.0.0"/>
    </pindex></index>"""
    entries = cmsis_pack.parse_pidx(pidx)
    assert entries[0].pack_url == "https://example.org/packs/Acme.AC1_DFP.1.2.3.pack"
    assert (entries[1].vendor, entries[1].name) == ("Foo", "Bar_DFP")
    assert entries[1].pack_url == "https://example.org/other/Foo.Bar_DFP.2.0.0.pack"


def test_download_refuses_non_http(tmp_path):
    with pytest.raises(ValueError):
        cmsis_pack.download("file:///etc/passwd", str(tmp_path / "x"))


def test_guess_openocd_target():
    assert cmsis_pack.guess_openocd_target("STM32L476RG") == "target/stm32l4x.cfg"
    assert cmsis_pack.guess_openocd_target("nRF52840_xxAA") == "target/nrf52.cfg"
    assert cmsis_pack.guess_openocd_target("XYZ") == ""
