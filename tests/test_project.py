"""The .forgem project format: load/save round trip, paths, groups, targets."""

import json
import os

import pytest

from forgem.core.project import (FORMAT_VERSION, DebugSettings, Group, Project, ProjectError, Target,
                                 file_kind)


def make_project(tmp_path) -> Project:
    p = Project(
        name="demo",
        groups=[Group("Startup", ["startup/startup.c", "startup/old.s"]), Group("Source", ["src/main.c", "inc/board.h"])],
        targets=[Target(name="Debug", device="STM32F103C8", defines=["DEBUG=1"], include_paths=["inc"],
                        linker_script="ld/f103.ld",
                        debug=DebugSettings(probe="pyocd", pyocd_target="stm32f103c8", gdb_port=3334))],
    )
    p.save(tmp_path / "demo.forgem")
    return p


def test_round_trip_keeps_everything(tmp_path):
    p = make_project(tmp_path)
    loaded = Project.load(p.path)
    assert loaded.to_dict() == p.to_dict()
    t = loaded.target()
    assert t.debug.probe == "pyocd" and t.debug.gdb_port == 3334
    assert t.defines == ["DEBUG=1"]
    assert [g.name for g in loaded.groups] == ["Startup", "Source"]


def test_file_is_plain_json_with_version(tmp_path):
    p = make_project(tmp_path)
    with open(p.path, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["forgem_format"] == FORMAT_VERSION
    assert data["targets"][0]["linker_script"] == "ld/f103.ld"
    assert "path" not in data  # the location is never stored inside the file


def test_missing_keys_get_defaults_and_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "min.forgem"
    path.write_text(json.dumps({"name": "x", "targets": [{"name": "A", "future_option": 1,
                                                           "debug": {"probe": "openocd", "new": 2}}]}))
    p = Project.load(path)
    assert p.target().name == "A"
    assert p.target().optimization == "-Og"
    assert p.target().debug.gdb_port == 3333
    assert p.active_target == "A"


def test_newer_format_and_bad_json_are_rejected(tmp_path):
    newer = tmp_path / "newer.forgem"
    newer.write_text(json.dumps({"forgem_format": FORMAT_VERSION + 1}))
    with pytest.raises(ProjectError, match="newer"):
        Project.load(newer)
    bad = tmp_path / "bad.forgem"
    bad.write_text("{not json")
    with pytest.raises(ProjectError, match="not valid JSON"):
        Project.load(bad)
    with pytest.raises(ProjectError, match="not found"):
        Project.load(tmp_path / "missing.forgem")


def test_paths_are_relative_to_project_folder(tmp_path):
    p = make_project(tmp_path)
    assert p.abspath("src/main.c") == os.path.join(str(tmp_path), "src", "main.c")
    assert p.relpath(str(tmp_path / "a" / "b.c")) == "a/b.c"
    assert p.relpath(str(tmp_path.parent / "shared" / "x.c")) == "../shared/x.c"
    assert p.output_dir() == os.path.join(str(tmp_path), "build", "Debug")
    assert p.elf_path().endswith(os.path.join("build", "Debug", "demo.elf"))


def test_add_and_remove_files_and_groups(tmp_path):
    p = make_project(tmp_path)
    rel = p.add_file("Drivers", str(tmp_path / "drv" / "uart.c"))
    assert rel == "drv/uart.c"
    assert p.group("Drivers").files == ["drv/uart.c"]
    p.add_file("Drivers", "drv\\uart.c")  # windows separators and duplicates
    assert p.group("Drivers").files == ["drv/uart.c"]
    assert p.remove_file("drv/uart.c") is True
    assert p.remove_file("drv/uart.c") is False
    p.remove_group("Drivers")
    assert p.group("Drivers") is None


def test_source_files_skip_headers_and_excluded(tmp_path):
    p = make_project(tmp_path)
    assert p.source_files() == ["startup/startup.c", "startup/old.s", "src/main.c"]
    p.target().excluded_files = ["startup/old.s"]
    assert p.source_files() == ["startup/startup.c", "src/main.c"]


def test_targets(tmp_path):
    p = make_project(tmp_path)
    rel = p.add_target("Release", copy_from="Debug")
    rel.optimization = "-Os"
    assert p.target("Debug").optimization == "-Og"  # deep copy, not shared
    assert p.target("Release").defines == ["DEBUG=1"]
    with pytest.raises(ProjectError):
        p.add_target("Release")
    with pytest.raises(ProjectError):
        p.target("Nope")
    p.active_target = "stale"
    assert p.target().name == "Debug"  # falls back to the first target


@pytest.mark.parametrize("name,kind", [
    ("a.c", "c"), ("a.cpp", "cxx"), ("a.CC", "cxx"), ("a.s", "asm"), ("a.S", "asm"),
    ("a.h", "header"), ("lib.a", "library"), ("x.o", "object"), ("readme.txt", "other"),
])
def test_file_kind(name, kind):
    assert file_kind(name) == kind
