"""Build-command generation, incremental builds, diagnostics and the Makefile.

The end-to-end tests run the real build runner against fake GCC/objcopy/size
programs (``fixtures/fake_tool.py``), so no Arm toolchain is needed.
"""

import os
import time

from conftest import read_log

from forgem.core import builder
from forgem.core.diagnostics import parse_line, parse_output, parse_size
from forgem.core.project import Target
from forgem.core.templates import create_project
from forgem.core.toolchain import Toolchain

TC = Toolchain(gcc="/tc/arm-none-eabi-gcc", gxx="/tc/arm-none-eabi-g++", objcopy="/tc/arm-none-eabi-objcopy",
               size="/tc/arm-none-eabi-size")


def new_project(tmp_path, device="STM32F407VG"):
    return create_project(str(tmp_path / "proj"), "blinky", device)


def collect():
    lines = []
    return lines, lambda kind, text: lines.append((kind, text))


# ------------------------------------------------------------ command lines
def test_cpu_flags_soft_and_hard_float():
    assert builder.cpu_flags(Target(cpu="cortex-m3")) == ["-mcpu=cortex-m3", "-mthumb", "-mfloat-abi=soft"]
    hard = Target(cpu="cortex-m4", float_abi="hard", fpu="fpv4-sp-d16")
    assert builder.cpu_flags(hard) == ["-mcpu=cortex-m4", "-mthumb", "-mfpu=fpv4-sp-d16", "-mfloat-abi=hard"]


def test_compile_command_for_c_file(tmp_path):
    p = new_project(tmp_path)
    t = p.target()
    t.defines = ["FOO=1", " ", "BAR"]
    argv = builder.compile_command(p, t, TC, "src/main.c")
    assert argv[0] == TC.gcc and argv[1] == "-c"
    assert "-mcpu=cortex-m4" in argv and "-mfloat-abi=hard" in argv and "-mfpu=fpv4-sp-d16" in argv
    assert "-DFOO=1" in argv and "-DBAR" in argv and "-D" not in argv
    assert f"-I{p.abspath('inc')}" in argv
    assert "-std=gnu11" in argv and "-Og" in argv and "-g3" in argv and "-MMD" in argv
    obj = builder.object_path(p, t, "src/main.c")
    assert obj == os.path.join(p.output_dir(t), "obj", "src", "main.c.o")
    assert argv[argv.index("-o") + 1] == obj
    assert argv[argv.index("-MF") + 1] == obj[:-2] + ".d"
    assert argv[-1] == p.abspath("src/main.c")


def test_compile_command_cxx_and_asm(tmp_path):
    p = new_project(tmp_path)
    t = p.target()
    cxx = builder.compile_command(p, t, TC, "src/util.cpp")
    assert cxx[0] == TC.gxx and "-std=gnu++17" in cxx and "-fno-rtti" in cxx
    pre = builder.compile_command(p, t, TC, "startup/boot.S")
    assert pre[pre.index("-x") + 1] == "assembler-with-cpp"
    plain = builder.compile_command(p, t, TC, "startup/boot.s")
    assert "-x" not in plain and "-std=gnu11" not in plain


def test_object_paths_never_escape_build_folder(tmp_path):
    p = new_project(tmp_path)
    obj = builder.object_path(p, p.target(), "../shared/lib.c")
    assert obj.startswith(p.output_dir() + os.sep)
    assert os.path.join("obj", "__", "shared", "lib.c.o") in obj
    assert builder.object_path(p, p.target(), "a/main.c") != builder.object_path(p, p.target(), "a/main.s")


def test_link_command(tmp_path):
    p = new_project(tmp_path)
    t = p.target()
    t.libraries = ["m", "libfoo", "lib/vendor.a"]
    argv = builder.link_command(p, t, TC, ["/o/a.o", "/o/b.o"])
    assert argv[0] == TC.gcc
    assert f"-T{p.abspath(t.linker_script)}" in argv
    assert "--specs=nano.specs" in argv and "--specs=nosys.specs" in argv and "-Wl,--gc-sections" in argv
    assert "/o/a.o" in argv and "-lm" in argv and "-lfoo" in argv and p.abspath("lib/vendor.a") in argv
    assert argv[-2:] == ["-o", p.elf_path(t)]
    assert any(a.startswith("-Wl,-Map=") and a.endswith(".map") for a in argv)
    p.add_file("Source", "src/util.cpp")
    assert builder.link_command(p, t, TC, [])[0] == TC.gxx  # C++ links with g++


def test_plan_reports_missing_inputs(tmp_path):
    p = new_project(tmp_path)
    p.add_file("Source", "src/missing.c")
    p.target().linker_script = "ld/nope.ld"
    plan = builder.plan_build(p, TC)
    assert any("missing.c" in e for e in plan.errors)
    assert any("nope.ld" in e for e in plan.errors)


def test_plan_steps_for_fresh_build(tmp_path):
    p = new_project(tmp_path)
    plan = builder.plan_build(p, TC)
    kinds = [s.kind for s in plan.steps]
    assert kinds == ["compile", "compile", "link", "hex", "bin", "size"]
    hex_step = plan.steps[3]
    assert hex_step.argv == [TC.objcopy, "-O", "ihex", p.elf_path(), p.output_base() + ".hex"]
    assert plan.steps[-1].argv == [TC.size, "--format=berkeley", p.elf_path()]


# --------------------------------------------------------------- end to end
def test_full_build_with_fake_toolchain(tmp_path, fake_toolchain, tool_log):
    p = new_project(tmp_path)
    lines, emit = collect()
    result = builder.build(p, fake_toolchain, emit, jobs=2)
    assert result.success, lines
    assert result.errors == 0
    for ext in (".elf", ".hex", ".bin"):
        assert os.path.isfile(p.output_base() + ext)
    assert result.size is not None and result.size.text == 1024 and result.size.flash_used == 1040
    assert any("Flash:" in t for _, t in lines)
    ran = [os.path.basename(c[0]) for c in read_log(tool_log)]
    assert ran.count("arm-none-eabi-gcc") == 3  # 2 compiles + link
    assert "arm-none-eabi-objcopy" in ran and "arm-none-eabi-size" in ran


def test_incremental_build_only_redoes_what_changed(tmp_path, fake_toolchain, tool_log):
    p = new_project(tmp_path)
    _, emit = collect()
    assert builder.build(p, fake_toolchain, emit).success
    plan = builder.plan_build(p, fake_toolchain)
    assert plan.nothing_to_do and len(plan.up_to_date) == 2

    # touching one source recompiles only that file (and relinks)
    time.sleep(0.02)
    main_c = p.abspath("src/main.c")
    later = time.time() + 5
    os.utime(main_c, (later, later))
    plan = builder.plan_build(p, fake_toolchain)
    compiles = [s.source for s in plan.steps if s.kind == "compile"]
    assert compiles == [main_c]
    assert any(s.kind == "link" for s in plan.steps)

    # changing a define changes the command line -> everything recompiles
    builder.run_plan(plan, emit)
    p.target().defines.append("NEW_DEFINE")
    plan = builder.plan_build(p, fake_toolchain)
    assert len([s for s in plan.steps if s.kind == "compile"]) == 2


def test_header_change_from_depfile_triggers_recompile(tmp_path, fake_toolchain):
    p = new_project(tmp_path)
    _, emit = collect()
    assert builder.build(p, fake_toolchain, emit).success
    header = tmp_path / "proj" / "inc" / "board.h"
    header.write_text("#define LED 5\n")
    obj = builder.object_path(p, p.target(), "src/main.c")
    with open(obj[:-2] + ".d", "w", encoding="utf-8") as fh:
        fh.write(f"{obj}: {p.abspath('src/main.c')} \\\n {header}\n{header}:\n")
    later = time.time() + 5
    os.utime(header, (later, later))
    plan = builder.plan_build(p, fake_toolchain)
    assert [s.source for s in plan.steps if s.kind == "compile"] == [p.abspath("src/main.c")]


def test_rebuild_and_clean(tmp_path, fake_toolchain):
    p = new_project(tmp_path)
    _, emit = collect()
    builder.build(p, fake_toolchain, emit)
    plan = builder.plan_build(p, fake_toolchain, rebuild=True)
    assert len([s for s in plan.steps if s.kind == "compile"]) == 2
    removed = builder.clean(p)
    assert removed == [p.output_dir()]
    assert not os.path.exists(p.output_dir())
    assert builder.clean(p) == []


def test_compile_errors_and_warnings_are_parsed(tmp_path, fake_toolchain):
    p = new_project(tmp_path)
    src = tmp_path / "proj" / "src" / "bad.c"
    src.write_text("int warn_me;\n#error this board is not supported\n")
    p.add_file("Source", "src/bad.c")
    lines, emit = collect()
    result = builder.build(p, fake_toolchain, emit)
    assert not result.success
    errs = [d for d in result.diagnostics if d.severity == "error"]
    warns = [d for d in result.diagnostics if d.severity == "warning"]
    assert errs and errs[0].file == str(src) and errs[0].line == 2
    assert warns and warns[0].line == 1 and "warn_me" in warns[0].message
    assert not os.path.exists(p.elf_path())  # link never ran
    assert lines[-1][0] == "error" and "FAILED" in lines[-1][1]


def test_read_depfile(tmp_path):
    d = tmp_path / "x.d"
    d.write_text("build/x.o: src/x.c inc/a.h \\\n  inc/with\\ space.h\ninc/a.h:\n")
    assert builder.read_depfile(str(d)) == ["src/x.c", "inc/a.h", "inc/with space.h"]
    assert builder.read_depfile(str(tmp_path / "none.d")) == []


def test_generated_makefile(tmp_path):
    p = new_project(tmp_path)
    text = builder.generate_makefile(p, TC)
    assert "PREFIX   ?= arm-none-eabi-" in text
    assert "-Iinc" in text  # include paths written relative to the project
    assert "build/Debug/obj/src/main.c.o: src/main.c" in text
    assert "-Tld/stm32f407vg.ld" in text
    assert "$(OBJCOPY) -O ihex $< $@" in text
    assert "\t$(CC) $(LDFLAGS) -o $@" in text
    assert str(tmp_path) not in text  # nothing absolute leaks in


# -------------------------------------------------------------- diagnostics
def test_parse_gcc_and_ld_messages(tmp_path):
    d = parse_line("src/main.c:12:5: error: 'x' undeclared (first use in this function)", str(tmp_path))
    assert (d.severity, d.line, d.column) == ("error", 12, 5)
    assert d.file == os.path.join(str(tmp_path), "src", "main.c")
    assert parse_line("/a/b.h:3:1: fatal error: c.h: No such file or directory").severity == "error"
    assert parse_line("main.c:7:9: warning: unused variable 'q' [-Wunused-variable]").severity == "warning"
    ld = parse_line("/w/main.c:20: undefined reference to `missing_fn'")
    assert ld.severity == "error" and ld.line == 20 and "missing_fn" in ld.message
    new_ld = parse_line("/w/main.c:2:(.text.main+0x2): undefined reference to `missing_fn'")
    assert (new_ld.severity, new_ld.file, new_ld.line) == ("error", os.path.normpath("/w/main.c"), 2)
    generic = parse_line("arm-none-eabi-ld: region `FLASH' overflowed by 120 bytes")
    assert generic is not None and generic.severity == "error"
    rwx = parse_line("/tmp/arm-none-eabi/bin/ld: warning: /work/build/fw.elf has a LOAD segment with RWX permissions")
    assert rwx is None
    assert parse_line("main.c:7:9: warning: unused variable 'q' [-Wunused-variable]").severity == "warning"
    assert parse_line("Compiling main.c") is None
    assert parse_line("/w/main.c: In function 'main':") is None
    assert len(parse_output("a.c:1:1: error: x\nfoo\nb.c:2:2: warning: y\n")) == 2


def test_parse_size_output():
    out = "   text\t   data\t    bss\t    dec\t    hex\tfilename\n   2000\t    100\t   300\t   2400\t    960\tfw.elf\n"
    s = parse_size(out)
    assert (s.text, s.data, s.bss) == (2000, 100, 300)
    assert s.flash_used == 2100 and s.ram_used == 400
    assert "% of 64 KiB" in s.describe(64 * 1024, 20 * 1024)
    assert parse_size("nothing here") is None
