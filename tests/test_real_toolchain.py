"""Integration tests with the *real* Arm GNU toolchain and GDB.

They run automatically when ``arm-none-eabi-gcc`` (and, for the GDB tests,
``arm-none-eabi-gdb`` or ``gdb-multiarch``) are installed, and are skipped
otherwise. No board is needed.
"""

import os
import shutil

import pytest
from conftest import FIXTURES

from forgem.core import builder, checker
from forgem.core.checker import FAIL, PASS, WARN
from forgem.core.devices import BUILTIN_DEVICES
from forgem.core.settings import Settings
from forgem.core.templates import create_project
from forgem.core.toolchain import detect

TC = detect(Settings())
needs_gcc = pytest.mark.skipif(not TC.can_build, reason="arm-none-eabi-gcc not installed")
needs_gdb = pytest.mark.skipif(not (TC.can_build and TC.gdb), reason="Arm GCC and GDB not installed")


def statuses(rep):
    return {(t.target, c.name): c.status for t in rep.targets for c in t.checks}


@needs_gcc
@pytest.mark.parametrize("device", sorted(BUILTIN_DEVICES))
def test_every_seed_device_builds_and_verifies(tmp_path, device):
    p = create_project(str(tmp_path / "p"), "fw", device)
    rep = checker.check_project(p.path, TC, str(tmp_path / "work"))
    st = statuses(rep)
    failures = {k: v for k, v in st.items() if v == FAIL}
    assert not failures, checker.render_text([rep])
    for target in ("Debug", "Release"):
        for name in ("Build", "Compiler warnings", "ELF file", "Float ABI", "Fits in flash", "Fits in RAM",
                     "Vector table", "main()", ".hex file", ".bin file"):
            assert st[(target, name)] == PASS, (target, name, checker.render_text([rep]))
    if device == "RP2040":
        assert st[("Debug", "RP2040 boot stage 2")] == WARN


@needs_gcc
def test_imported_keil_project_builds_with_gcc(tmp_path):
    shutil.copytree(os.path.join(FIXTURES, "keil_demo"), tmp_path / "keil")
    rep = checker.check_project(str(tmp_path / "keil" / "Demo.uvprojx"), TC, str(tmp_path / "work"))
    assert rep.status == PASS, checker.render_text([rep])
    assert [t.target for t in rep.targets] == ["Demo Debug", "Demo Release"]


@needs_gcc
def test_flash_overflow_is_reported(tmp_path):
    p = create_project(str(tmp_path / "p"), "fw", "STM32F103C8", with_release=False)
    (tmp_path / "p" / "src" / "big.c").write_text("const unsigned char big_table[100000] = {1};\n")
    # main must use the table, or --gc-sections rightly throws it away
    (tmp_path / "p" / "src" / "main.c").write_text(
        "extern const unsigned char big_table[];\nint main(void) { return big_table[1234]; }\n")
    p.add_file("Source", "src/big.c")
    p.save()
    rep = checker.check_project(p.path, TC, str(tmp_path / "work"))
    build = next(c for c in rep.targets[0].checks if c.name == "Build")
    assert build.status == FAIL and "overflow" in build.detail.lower()


@needs_gcc
def test_compile_error_points_at_file_and_line(tmp_path):
    p = create_project(str(tmp_path / "p"), "fw", "STM32F401RE", with_release=False)
    (tmp_path / "p" / "src" / "main.c").write_text("int main(void)\n{\n    return undefined_thing;\n}\n")
    out = []
    r = builder.build(p, TC, lambda k, t: out.append(t))
    errs = [d for d in r.diagnostics if d.severity == "error"]
    assert not r.success and errs
    assert errs[0].file.endswith(os.path.join("src", "main.c")) and errs[0].line == 3


@needs_gcc
def test_undefined_reference_from_linker(tmp_path):
    p = create_project(str(tmp_path / "p"), "fw", "STM32F407VG", with_release=False)
    (tmp_path / "p" / "src" / "main.c").write_text("void missing_fn(void);\nint main(void){ missing_fn(); }\n")
    r = builder.build(p, TC, lambda k, t: None)
    assert not r.success
    ref = [d for d in r.diagnostics if d.severity == "error" and "missing_fn" in d.message]
    assert ref and ref[0].file.endswith(os.path.join("src", "main.c")) and ref[0].line == 2  # clickable


@needs_gcc
def test_strict_mode_fails_on_real_warning(tmp_path):
    p = create_project(str(tmp_path / "p"), "fw", "nRF52832", with_release=False)
    (tmp_path / "p" / "src" / "extra.c").write_text("static int unused_helper(void) { return 1; }\n")
    p.add_file("Source", "src/extra.c")
    p.save()
    assert checker.check_project(p.path, TC, str(tmp_path / "w1")).status == WARN
    assert checker.check_project(p.path, TC, str(tmp_path / "w2"), strict=True).status == FAIL


@needs_gcc
def test_cpp_and_assembler_sources(tmp_path):
    p = create_project(str(tmp_path / "p"), "fw", "STM32F407VG", with_release=False)
    src = tmp_path / "p" / "src"
    (src / "calc.cpp").write_text('extern "C" int calc(int x) { struct A { int v; }; A a{x}; return a.v * 2; }\n')
    (src / "util.S").write_text("    .syntax unified\n    .thumb\n    .global asm_add\n    .type asm_add, %function\n"
                                "asm_add:\n#define REG r0\n    adds REG, r0, r1\n    bx lr\n")
    (src / "main.c").write_text("int calc(int); int asm_add(int, int);\n"
                                "int main(void) { volatile int r = calc(asm_add(1, 2)); (void)r; for (;;) {} }\n")
    p.add_file("Source", "src/calc.cpp")
    p.add_file("Source", "src/util.S")
    p.save()
    rep = checker.check_project(p.path, TC, str(tmp_path / "w"))
    assert rep.status == PASS, checker.render_text([rep])


@needs_gcc
def test_generated_makefile_builds_the_same_firmware(tmp_path):
    make = shutil.which("make")
    if not make:
        pytest.skip("make not installed")
    import subprocess
    p = create_project(str(tmp_path / "p"), "fw", "STM32F103C8", with_release=False)
    (tmp_path / "p" / "Makefile").write_text(builder.generate_makefile(p, TC))
    env = dict(os.environ, PATH=os.path.dirname(TC.gcc) + os.pathsep + os.environ.get("PATH", ""))
    r = subprocess.run([make, "-C", str(tmp_path / "p"), "-j4"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    from forgem.core.checker import TargetReport, verify_firmware
    rep = TargetReport("Debug")
    verify_firmware(p, p.target(), rep)
    assert rep.status == PASS, [(c.name, c.detail) for c in rep.checks]


# ------------------------------------------------------------- real GDB
@needs_gdb
def test_real_gdb_mi_output_parses(tmp_path):
    """Load a real ELF into real GDB (no target) and parse its genuine MI answers."""
    from forgem.debug.gdb_controller import GdbProcess, breakpoint_from
    p = create_project(str(tmp_path / "p"), "fw", "STM32F407VG", with_release=False)
    assert builder.build(p, TC, lambda k, t: None).success
    with GdbProcess([TC.gdb, "--interpreter=mi2", "-nx", "-q", p.elf_path()]) as g:
        g.ctl.setup()
        bp = breakpoint_from(g.call('-break-insert "main"'))
        assert bp.number == "1" and bp.file.endswith("main.c") and bp.line > 0
        assert g.call('-data-evaluate-expression "sizeof(uint32_t)"').results["value"] == "4"
        rec = g.call('-data-evaluate-expression "&g_ticks"')
        assert rec.results["value"].startswith("0x2") and "g_ticks" in rec.results["value"]  # lives in RAM
        names = g.call("-data-list-register-names").results["register-names"]
        assert names[:4] == ["r0", "r1", "r2", "r3"] and "pc" in names
        err = g.call('-data-evaluate-expression "no_such_symbol_xyz"')
        assert err.is_error and "no_such_symbol_xyz" in err.error_message
        info = g.call('-interpreter-exec console "info line main"')
        assert info.cls == "done"
