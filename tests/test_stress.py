"""Stress and robustness tests.

* Fuzzing: thousands of random or damaged inputs for every parser (GDB/MI,
  SVD, ELF, Intel HEX, project files, .uvprojx). A parser may refuse input
  with its own error type, but must never crash with anything else.
* Scale: big projects (hundreds of files, many groups/targets) plan, build,
  rebuild incrementally and import in reasonable time.

Every random test uses a fixed seed, so a failure is reproducible.
"""

import json
import os
import random
import string
import time
import xml.etree.ElementTree as ET

import pytest
from elfmaker import SHF_ALLOC, SHF_EXEC, SHF_WRITE, Sec, ihex, make_elf, vectors

from forgem.core import builder
from forgem.core.diagnostics import parse_output
from forgem.core.elfinfo import ElfError, HexError, parse_elf, parse_ihex
from forgem.core.project import Group, Project, ProjectError, Target
from forgem.debug.gdb_controller import GdbController
from forgem.debug.mi_parser import parse_record
from forgem.importers.uvprojx import import_uvprojx
from forgem.svd.parser import SvdError, parse_svd

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_SVD = os.path.join(os.path.dirname(HERE), "forgem", "data", "demo_device.svd")

MI_SAMPLES = [
    '1^done,bkpt={number="1",type="breakpoint",addr="0x08000150",file="main.c",line="42",thread-groups=["i1"]}',
    '*stopped,reason="breakpoint-hit",frame={addr="0x1",func="main",args=[{name="a",value="1"}]},thread-id="1"',
    '~"Remote debugging using localhost:3333\\n"',
    '5^done,register-values=[{number="0",value="0x0"},{number="15",value="0x8000150"}]',
    '+download,{section=".text",section-size="100",total-size="9880"}',
    '=breakpoint-modified,bkpt={number="2",locations=[{number="2.1"},{number="2.2"}]}',
    '7^error,msg="Cannot access memory at address 0x0"',
]


# ------------------------------------------------------------------ fuzzing
def test_mi_parser_random_garbage_never_crashes():
    rng = random.Random(1234)
    alphabet = '^*+=~@&,{}[]"\\=0123456789abcxyz-_ \t()gdb'
    for _ in range(5000):
        line = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
        parse_record(line)  # must not raise


def test_mi_parser_every_truncation_and_mutation():
    rng = random.Random(99)
    for sample in MI_SAMPLES:
        assert parse_record(sample).kind != "unknown"
        for i in range(len(sample)):
            parse_record(sample[:i])
        for _ in range(300):
            chars = list(sample)
            for _ in range(rng.randint(1, 4)):
                chars[rng.randrange(len(chars))] = rng.choice('{}[]",=\\x')
            parse_record("".join(chars))


def test_controller_survives_interleaved_noise():
    sent = []
    ctl = GdbController(sent.append)
    answers = []
    toks = [ctl.evaluate(f"v{i}", answers.append) for i in range(200)]
    rng = random.Random(5)
    for t in reversed(toks):  # answers arrive out of order, mixed with noise
        ctl.feed(rng.choice(['~"noise\\n"', "(gdb)", "random program output", '=thread-created,id="1"', ""]))
        ctl.feed(f'{t}^done,value="{t}"')
    assert sorted(int(a.results["value"]) for a in answers) == toks


def test_svd_parser_on_every_truncation():
    with open(DEMO_SVD, encoding="utf-8") as fh:
        text = fh.read()
    ok = 0
    for cut in range(0, len(text), 37):
        try:
            parse_svd(text[:cut])
            ok += 1
        except SvdError:
            pass
    assert ok == 0  # a cut file is never valid XML...
    parse_svd(text)  # ...and the full one is


def test_svd_parser_with_random_bad_values():
    rng = random.Random(7)
    for _ in range(300):
        root = ET.parse(DEMO_SVD).getroot()  # fresh copy each round, then damage 5 values
        leaves = [el for el in root.iter() if el.text and el.text.strip() and len(el) == 0]
        for el in rng.sample(leaves, 5):
            el.text = rng.choice(["", "-1", "0xZZ", "#2", "99999999999999999999", "%s%s", "[a:b]", "x" * 50])
        dev = parse_svd(ET.tostring(root))  # bad numbers fall back to defaults, never crash
        assert dev.peripherals


def good_elf():
    return make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041)),
                     Sec(".text", 0x08000040, b"\x70\x47" * 64, flags=SHF_ALLOC | SHF_EXEC),
                     Sec(".data", 0x20000000, b"\x01\x02\x03\x04", flags=SHF_ALLOC | SHF_WRITE, lma=0x080000C0)],
                    {"main": 0x08000041, "Reset_Handler": 0x08000041})


def test_elf_reader_on_damaged_files():
    data = good_elf()
    rng = random.Random(42)
    for cut in range(0, len(data), 7):
        try:
            parse_elf(data[:cut])
        except ElfError:
            pass
    for _ in range(2000):
        buf = bytearray(data)
        for _ in range(rng.randint(1, 8)):
            buf[rng.randrange(len(buf))] = rng.randrange(256)
        try:
            img = parse_elf(bytes(buf))
            img.section_image()
            img.flat_image(by_section=True)
        except ElfError:
            pass


def test_ihex_detects_every_single_byte_change():
    text = ihex({0x08000000: bytes(range(64))})
    lines = text.splitlines()
    rng = random.Random(3)
    for _ in range(500):
        n = rng.randrange(len(lines) - 1)
        line = lines[n]
        pos = rng.randrange(1, len(line))
        new = rng.choice([c for c in "0123456789ABCDEF" if c != line[pos]])
        damaged = lines[:n] + [line[:pos] + new + line[pos + 1:]] + lines[n + 1:]
        with pytest.raises(HexError):
            parse_ihex("\n".join(damaged))


def test_project_loader_refuses_bad_shapes_cleanly(tmp_path):
    bad_values = [None, 1, "x", [], {}, [1, 2], {"a": 1}, True]
    rng = random.Random(11)
    keys = ["name", "groups", "targets", "active_target", "notes", "forgem_format"]
    for i in range(400):
        data = {k: rng.choice(bad_values) for k in rng.sample(keys, rng.randint(1, len(keys)))}
        if rng.random() < 0.5:
            data["targets"] = [{"name": "T", rng.choice(["defines", "debug", "c_flags", "libraries"]):
                                rng.choice(bad_values)}]
        path = tmp_path / f"p{i}.forgem"
        path.write_text(json.dumps(data))
        try:
            p = Project.load(path)
            p.to_dict()
            p.source_files()
        except ProjectError:
            pass


def test_string_where_list_expected_is_accepted(tmp_path):
    path = tmp_path / "x.forgem"
    path.write_text(json.dumps({"targets": [{"name": "A", "defines": "DEBUG"}]}))
    assert Project.load(path).target().defines == ["DEBUG"]


def test_uvprojx_importer_on_damaged_xml(tmp_path):
    src = os.path.join(HERE, "fixtures", "keil_demo", "Demo.uvprojx")
    with open(src, encoding="utf-8") as fh:
        text = fh.read()
    rng = random.Random(8)
    for i in range(60):
        cut = rng.randrange(len(text))
        f = tmp_path / f"d{i}.uvprojx"
        f.write_text(text[:cut])
        try:
            import_uvprojx(str(f), generate_files=False)
        except ValueError:
            pass


# -------------------------------------------------------------------- scale
def big_project(tmp_path, n_files=400, n_groups=20):
    root = tmp_path / "big"
    p = Project(name="big", targets=[Target(name="Debug", device="STM32F407VG", include_paths=["inc"])])
    p.path = str(root / "big.forgem")
    for i in range(n_files):
        rel = f"src/g{i % n_groups}/file_{i}.c"
        full = root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(f"int f{i}(void) {{ return {i}; }}\n")
        p.add_file(f"Group {i % n_groups}", rel)
    p.save()
    return p


def test_big_project_plan_is_fast(tmp_path):
    from forgem.core.toolchain import Toolchain
    p = big_project(tmp_path, 2000, 50)
    t0 = time.monotonic()
    plan = builder.plan_build(p, Toolchain(gcc="gcc", objcopy="objcopy"))
    assert time.monotonic() - t0 < 5
    assert len([s for s in plan.steps if s.kind == "compile"]) == 2000
    objs = {s.output for s in plan.steps if s.kind == "compile"}
    assert len(objs) == 2000  # no two files share an object path
    assert Project.load(p.path).to_dict() == p.to_dict()


def test_big_project_parallel_build_and_noop_rebuild(tmp_path, fake_toolchain):
    p = big_project(tmp_path, 300, 12)
    out = []
    r = builder.build(p, fake_toolchain, lambda k, t: out.append(t), jobs=8)
    assert r.success and r.steps_run == 300 + 3  # compiles + link + hex + bin
    plan = builder.plan_build(p, fake_toolchain)
    assert plan.nothing_to_do and len(plan.up_to_date) == 300
    mk = builder.generate_makefile(p, fake_toolchain)
    assert mk.count(".c.o: src/") == 300


def test_cancel_stops_a_big_build(tmp_path, fake_toolchain):
    p = big_project(tmp_path, 200, 4)
    token = builder.CancelToken()
    seen = []

    def emit(kind, text):
        seen.append(text)
        if len(seen) == 10:
            token.cancel()

    r = builder.build(p, fake_toolchain, emit, jobs=2, token=token)
    assert r.cancelled and not r.success
    assert not os.path.exists(p.elf_path())


def test_parse_100k_lines_of_build_output_quickly():
    lines = []
    for i in range(100_000):
        lines.append(f"src/f{i}.c:{i}:3: warning: something [-Wx]" if i % 3 == 0 else
                     f"src/f{i}.c: In function 'f{i}':" if i % 3 == 1 else "  CC   noise line")
    t0 = time.monotonic()
    diags = parse_output("\n".join(lines), "/w")
    assert time.monotonic() - t0 < 10
    assert len(diags) == 33_334


def test_import_huge_uvprojx(tmp_path):
    groups = []
    for g in range(60):
        files = "".join(f"<File><FileName>f{g}_{i}.c</FileName><FileType>1</FileType>"
                        f"<FilePath>.\\src\\g{g}\\f{g}_{i}.c</FilePath></File>" for i in range(50))
        groups.append(f"<Group><GroupName>G{g}</GroupName><Files>{files}</Files></Group>")
    targets = "".join(
        f"<Target><TargetName>T{t}</TargetName><TargetOption><TargetCommonOption><Device>STM32F401RE</Device>"
        f"</TargetCommonOption><TargetArmAds><Cads><Optim>{t % 8}</Optim><VariousControls>"
        f"<Define>A{t},B{t}</Define></VariousControls></Cads></TargetArmAds></TargetOption>"
        f"<Groups>{''.join(groups)}</Groups></Target>" for t in range(8))
    f = tmp_path / "huge.uvprojx"
    f.write_text(f"<Project><Targets>{targets}</Targets></Project>")
    t0 = time.monotonic()
    res = import_uvprojx(str(f))
    assert time.monotonic() - t0 < 10
    p = res.project
    assert len(p.targets) == 8 and len(p.groups) == 60 and len(p.all_files()) == 3000
    assert p.target("T3").defines == ["A3", "B3"]


def test_many_targets_round_trip(tmp_path):
    p = Project(name="multi", groups=[Group("S", ["a.c"])], targets=[Target(name="T0")])
    for i in range(1, 100):
        t = p.add_target(f"T{i}", copy_from="T0")
        t.defines = [f"V={i}"] + [rnd for rnd in ("".join(random.Random(i).choices(string.ascii_uppercase, k=5)),)]
    p.save(tmp_path / "m.forgem")
    q = Project.load(tmp_path / "m.forgem")
    assert len(q.targets) == 100 and q.target("T42").defines[0] == "V=42"
