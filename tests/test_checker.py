"""The project checker: ELF/HEX reading, firmware verification, end-to-end runs.

Firmware files are generated with ``elfmaker`` so every rule can be tested
precisely (good image, bad stack pointer, overflow, wrong float ABI...).
"""

import os
import shutil
import struct

import pytest
from conftest import FIXTURES
from elfmaker import SHF_ALLOC, SHF_EXEC, SHF_WRITE, Sec, ihex, make_elf, vectors

from forgem.cli import main
from forgem.core import checker
from forgem.core.checker import FAIL, PASS, SKIP, WARN, TargetReport
from forgem.core.elfinfo import ElfError, HexError, parse_elf, parse_ihex
from forgem.core.project import Group, Project, Target
from forgem.core.templates import create_project

LD = """/* test script */
MEMORY
{
    FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 64K
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 20K
}
"""


def good_sections(sp=0x20005000, reset=0x08000041, data_lma=0x08000100, bss=0x100):
    text = vectors(sp, reset) + b"\x70\x47" * 32  # 'bx lr' padding as code
    return [
        Sec(".isr_vector", 0x08000000, vectors(sp, reset)[:64], flags=SHF_ALLOC),
        Sec(".text", 0x08000040, text[64:128], flags=SHF_ALLOC | SHF_EXEC),
        Sec(".data", 0x20000000, b"\x11\x22\x33\x44", flags=SHF_ALLOC | SHF_WRITE, lma=data_lma),
        Sec(".bss", 0x20000004, nobits_size=bss, flags=SHF_ALLOC | SHF_WRITE),
    ]


SYMS = {"Reset_Handler": 0x08000041, "main": 0x08000061}


def project_with(tmp_path, elf_bytes, *, hex_text=None, bin_bytes=None, target=None):
    t = target or Target(name="Debug", device="STM32F103C8", linker_script="ld/test.ld")
    p = Project(name="fw", groups=[Group("Src", ["main.c"])], targets=[t])
    p.path = str(tmp_path / "fw.forgem")
    (tmp_path / "ld").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ld" / "test.ld").write_text(LD)
    os.makedirs(p.output_dir(t), exist_ok=True)
    with open(p.elf_path(t), "wb") as fh:
        fh.write(elf_bytes)
    elf = parse_elf(elf_bytes)
    if hex_text is None:
        hex_text = ihex(elf.section_image())
    if bin_bytes is None:
        bin_bytes = elf.flat_image(by_section=True)[1]
    if hex_text is not False:
        with open(p.output_base(t) + ".hex", "w") as fh:
            fh.write(hex_text)
    if bin_bytes is not False:
        with open(p.output_base(t) + ".bin", "wb") as fh:
            fh.write(bin_bytes)
    return p, t


def verify(tmp_path, elf_bytes, **kw):
    p, t = project_with(tmp_path, elf_bytes, **kw)
    rep = TargetReport(t.name)
    checker.verify_firmware(p, t, rep)
    return {c.name: c for c in rep.checks}, rep


# ------------------------------------------------------------------ elfinfo
def test_parse_generated_elf():
    elf = parse_elf(make_elf(good_sections(), SYMS, entry=0x08000041))
    assert elf.is_arm and elf.entry == 0x08000041 and not elf.hard_float
    assert [s.name for s in elf.sections][1:5] == [".isr_vector", ".text", ".data", ".bss"]
    assert elf.symbols["main"].value == 0x08000061
    assert elf.lma_of(0x20000000) == 0x08000100
    img = elf.section_image()
    assert img[0x08000100] == b"\x11\x22\x33\x44" and 0x20000004 not in img
    start, flat = elf.flat_image(by_section=True)
    assert start == 0x08000000 and len(flat) == 0x104
    assert elf.read(0x08000000, 8) == struct.pack("<II", 0x20005000, 0x08000041)
    assert elf.read(0x09000000, 4) is None


@pytest.mark.parametrize("data,msg", [(b"", "not an ELF"), (b"MZ" + bytes(60), "not an ELF"),
                                      (b"\x7fELF\x02\x01" + bytes(60), "32-bit"),
                                      (b"\x7fELF\x01\x02" + bytes(60), "little-endian")])
def test_parse_elf_rejects(data, msg):
    with pytest.raises(ElfError, match=msg):
        parse_elf(data)


def test_parse_ihex_and_errors():
    text = ihex({0x08000000: bytes(range(20)), 0x08010000: b"\xAA"})
    mem = parse_ihex(text)
    assert mem[0x08000013] == 19 and mem[0x08010000] == 0xAA and len(mem) == 21
    bad_sum = text.replace(":10000000", ":10000001", 1)
    with pytest.raises(HexError, match="checksum"):
        parse_ihex(bad_sum)
    with pytest.raises(HexError, match="end-of-file"):
        parse_ihex(text.replace(":00000001FF", ""))
    with pytest.raises(HexError, match="does not start"):
        parse_ihex("hello\n")
    assert parse_ihex(":020000021000EC\n:0100000055AA\n:00000001FF\n") == {0x10000: 0x55}


# ----------------------------------------------------------- linker scripts
def test_memory_regions_forms():
    text = """/* MEMORY { FAKE (rx) : ORIGIN = 0, LENGTH = 1 } in a comment */
    MEMORY {
      FLASH (rx)   : ORIGIN = 0x08000000, LENGTH = 512K
      RAM (xrw)    : ORIGIN = 0x20000000, LENGTH = 128 * 1024
      CCM (rw)     : ORIGIN = 0x10000000, LENGTH = 0x10000
      BOOT         : ORIGIN = 0x1FFF0000, LENGTH = 1M - 16K
    }"""
    r = {x.name: x for x in checker.memory_regions(text)}
    assert sorted(r) == ["BOOT", "CCM", "FLASH", "RAM"]
    assert r["FLASH"].size == 512 * 1024 and r["RAM"].size == 131072 and r["CCM"].size == 0x10000
    assert r["BOOT"].size == 1024 * 1024 - 16 * 1024
    flash, ram = checker._classify(list(r.values()))
    assert [x.name for x in flash] == ["FLASH"] and {"RAM", "CCM", "BOOT"} == {x.name for x in ram}
    assert checker.memory_regions("SECTIONS { }") == []
    assert checker._eval_ld_number("__import__('os')") is None


# ------------------------------------------------------------ verification
def test_good_firmware_passes_everything(tmp_path):
    checks, rep = verify(tmp_path, make_elf(good_sections(), SYMS, entry=0x08000041))
    assert rep.status == PASS, [(c.name, c.status, c.detail) for c in rep.checks]
    for name in ("ELF file", "Float ABI", "Fits in flash", "Fits in RAM", "Vector table", "main()", ".hex file",
                 ".bin file"):
        assert checks[name].status == PASS
    assert rep.flash_used == 64 + 64 + 4 and rep.ram_used == 4 + 0x100


def test_stack_pointer_outside_ram(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(sp=0x30000000), SYMS))
    assert checks["Vector table"].status == FAIL and "stack pointer" in checks["Vector table"].detail


def test_reset_vector_without_thumb_bit(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(reset=0x08000040), {"main": 0x08000061}))
    assert checks["Vector table"].status == FAIL and "Thumb" in checks["Vector table"].detail


def test_reset_vector_not_reset_handler(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(), {"Reset_Handler": 0x08000081, "main": 0x08000061}))
    assert "does not point at Reset_Handler" in checks["Vector table"].detail


def test_unaligned_stack_pointer(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(sp=0x20004FFC), SYMS))
    assert "8-byte aligned" in checks["Vector table"].detail


def test_data_programmed_outside_flash(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(data_lma=0x08100000), SYMS))
    assert checks["Fits in flash"].status == FAIL


def test_bss_too_big_for_ram(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(bss=64 * 1024), SYMS))
    assert checks["Fits in RAM"].status == FAIL


def test_float_abi_mismatch(tmp_path):
    checks, _ = verify(tmp_path, make_elf(good_sections(), SYMS, hard_float=True))
    assert checks["Float ABI"].status == FAIL


def test_not_arm(tmp_path):
    checks, rep = verify(tmp_path, make_elf(good_sections(), SYMS, machine=62))
    assert checks["ELF file"].status == FAIL and rep.status == FAIL


def test_missing_main_is_a_warning(tmp_path):
    checks, rep = verify(tmp_path, make_elf(good_sections(), {"Reset_Handler": 0x08000041}))
    assert checks["main()"].status == WARN and rep.status == WARN


def test_hex_and_bin_must_match(tmp_path):
    elf = make_elf(good_sections(), SYMS)
    img = parse_elf(elf).section_image()
    wrong = dict(img)
    wrong[0x08000100] = b"\x00\x22\x33\x44"
    checks, _ = verify(tmp_path / "a", elf, hex_text=ihex(wrong), bin_bytes=b"\0" * 10)
    assert checks[".hex file"].status == FAIL and "0x08000100" in checks[".hex file"].detail
    assert checks[".bin file"].status == FAIL
    checks, _ = verify(tmp_path / "b", elf, hex_text=ihex(img).replace("1122", "1123"))
    assert checks[".hex file"].status == FAIL and "checksum" in checks[".hex file"].detail
    checks, _ = verify(tmp_path / "c", elf, hex_text=False, bin_bytes=False)
    assert checks[".hex file"].detail == "was not created" and checks[".bin file"].status == FAIL


def test_linker_script_bigger_than_chip(tmp_path):
    (tmp_path / "ld").mkdir()
    p, t = project_with(tmp_path, make_elf(good_sections(), SYMS))
    (tmp_path / "ld" / "test.ld").write_text(LD.replace("64K", "128K"))
    rep = TargetReport("Debug")
    checker.verify_firmware(p, t, rep)
    assert any(c.name == "Linker script vs chip" and c.status == WARN for c in rep.checks)


def test_unknown_device_without_script_skips_layout(tmp_path):
    t = Target(name="Debug", device="MYSTERY", linker_script="")
    checks, _ = verify(tmp_path, make_elf(good_sections(), SYMS), target=t)
    assert checks["Memory layout"].status == SKIP


def test_rp2040_without_boot2_warns(tmp_path):
    t = Target(name="Debug", device="RP2040", cpu="cortex-m0plus", linker_script="")
    secs = [Sec(".boot2", 0x10000000, nobits_size=256), Sec(".isr_vector", 0x10000100, vectors(0x20042000, 0x10000141)),
            Sec(".text", 0x10000140, b"\x70\x47" * 8, flags=SHF_ALLOC | SHF_EXEC)]
    checks, _ = verify(tmp_path, make_elf(secs, {"main": 0x10000141, "Reset_Handler": 0x10000141}), target=t)
    assert checks["RP2040 boot stage 2"].status == WARN
    assert checks["Vector table"].status == PASS


# --------------------------------------------------------------- discovery
def test_find_projects_skips_build_and_hidden(tmp_path):
    for rel in ("a/a.forgem", "a/build/x.forgem", "b/.git/y.forgem", "c/d/e.uvprojx", "c/readme.txt",
                "forgem-check-123/z.forgem"):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{}")
    found = [os.path.relpath(p, tmp_path) for p in checker.find_projects([str(tmp_path)])]
    assert found == [os.path.join("a", "a.forgem"), os.path.join("c", "d", "e.uvprojx")]
    assert checker.find_projects([str(tmp_path / "a" / "a.forgem"), str(tmp_path / "a")]) == \
        [str(tmp_path / "a" / "a.forgem")]


# -------------------------------------------- end to end with fake toolchain
@pytest.fixture
def fake_firmware(tmp_path, monkeypatch):
    """Make the fake linker/objcopy produce a valid STM32F103 image."""
    elf = make_elf(good_sections(), SYMS, entry=0x08000041)
    parsed = parse_elf(elf)
    d = tmp_path / "prepared"
    d.mkdir()
    (d / "fw.elf").write_bytes(elf)
    (d / "fw.hex").write_text(ihex(parsed.section_image()))
    (d / "fw.bin").write_bytes(parsed.flat_image(by_section=True)[1])
    monkeypatch.setenv("FAKE_ELF", str(d / "fw.elf"))
    monkeypatch.setenv("FAKE_HEX", str(d / "fw.hex"))
    monkeypatch.setenv("FAKE_BIN", str(d / "fw.bin"))


def snapshot(folder):
    return sorted(os.path.relpath(os.path.join(dp, f), folder) for dp, _, fs in os.walk(folder) for f in fs)


def test_check_project_end_to_end_leaves_folder_untouched(tmp_path, fake_toolchain, fake_firmware):
    p = create_project(str(tmp_path / "proj"), "proj", "STM32F103C8")
    before = snapshot(tmp_path / "proj")
    lines = []
    rep = checker.check_project(p.path, fake_toolchain, str(tmp_path / "work"), lambda k, t: lines.append(t))
    assert [t.target for t in rep.targets] == ["Debug", "Release"]
    assert rep.status == PASS, checker.render_text([rep])
    assert snapshot(tmp_path / "proj") == before  # nothing written into the person's folder
    assert os.path.isfile(tmp_path / "work" / "build" / "Debug" / "proj.elf")
    assert any("proj / Debug" in t for t in lines)


def test_check_on_board_with_mock_openocd_and_gdb(tmp_path, fake_toolchain, fake_firmware):
    p = create_project(str(tmp_path / "proj"), "proj", "STM32F103C8", with_release=False)
    rep = checker.check_project(p.path, fake_toolchain, str(tmp_path / "work"), on_board=True)
    checks = {c.name: c for c in rep.targets[0].checks}
    assert checks["Program board"].status == PASS
    assert checks["Run to main"].status == PASS and "main" in checks["Run to main"].detail
    assert checks["Read registers"].status == PASS


def test_check_build_failure_and_strict_warnings(tmp_path, fake_toolchain, fake_firmware):
    p = create_project(str(tmp_path / "proj"), "proj", "STM32F103C8", with_release=False)
    (tmp_path / "proj" / "src" / "extra.c").write_text("int warn_me;\n")
    p.add_file("Source", "src/extra.c")
    p.save()
    rep = checker.check_project(p.path, fake_toolchain, str(tmp_path / "w1"))
    assert {c.name: c.status for c in rep.targets[0].checks}["Compiler warnings"] == WARN
    rep = checker.check_project(p.path, fake_toolchain, str(tmp_path / "w2"), strict=True)
    assert rep.status == FAIL
    (tmp_path / "proj" / "src" / "extra.c").write_text("#error not supported\n")
    rep = checker.check_project(p.path, fake_toolchain, str(tmp_path / "w3"))
    build = {c.name: c for c in rep.targets[0].checks}["Build"]
    assert build.status == FAIL and "extra.c:1" in build.detail


def test_check_missing_toolchain_and_bad_file(tmp_path):
    from forgem.core.toolchain import Toolchain
    p = create_project(str(tmp_path / "proj"), "proj", "LPC1768", with_release=False)
    rep = checker.check_project(p.path, Toolchain(), str(tmp_path / "w"))
    assert rep.status == FAIL and "toolchain" in rep.targets[0].checks[0].detail
    bad = tmp_path / "bad.forgem"
    bad.write_text("{oops")
    rep = checker.check_project(str(bad), Toolchain(), str(tmp_path / "w2"))
    assert rep.status == FAIL and rep.problems


def test_check_many_with_uvprojx_and_reports(tmp_path, fake_toolchain, fake_firmware):
    shutil.copytree(os.path.join(FIXTURES, "keil_demo"), tmp_path / "in" / "keil")
    create_project(str(tmp_path / "in" / "mine"), "mine", "STM32F103C8", with_release=False)
    before = snapshot(tmp_path / "in")
    reports = checker.check_many([str(tmp_path / "in")], fake_toolchain, str(tmp_path / "work"))
    assert [r.kind for r in reports] == ["uvprojx", "forgem"]
    assert snapshot(tmp_path / "in") == before  # the import went to the work folder
    assert reports[0].import_warnings and len(reports[0].targets) == 2
    text = checker.render_text(reports)
    assert "2 project(s)" in text
    md = checker.render_markdown(reports)
    assert md.startswith("# ForgeM project check") and "| Vector table |" in md
    import json
    data = json.loads(checker.render_json(reports))
    assert data[1]["status"] in (PASS, WARN) and data[1]["targets"][0]["checks"]


def test_cli_check(tmp_path, fake_bin, fake_firmware, capsys):
    from forgem.core.settings import Settings
    Settings(toolchain_dir=str(fake_bin), openocd_path=str(fake_bin / "openocd"),
             gdb_path=str(fake_bin / "arm-none-eabi-gdb")).save()
    create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False)
    report = tmp_path / "r.md"
    assert main(["check", str(tmp_path / "p"), "-q", "--report", str(report), "--work", str(tmp_path / "w")]) == 0
    out = capsys.readouterr().out
    assert "1 project(s): 1 passed" in out and report.read_text().startswith("# ForgeM")
    (tmp_path / "p" / "src" / "main.c").write_text("#error x\n")
    assert main(["check", str(tmp_path / "p"), "-q", "--work", str(tmp_path / "w2")]) == 1
    assert main(["check", str(tmp_path / "empty-nothing-here")]) == 2
