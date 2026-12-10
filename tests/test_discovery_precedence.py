"""Discovery precedence: an invalid explicit executable is a problem, never a silent substitute."""

import os
import stat

import pytest

from forgem.core import toolchain
from forgem.core.settings import Settings
from forgem.core.toolchain import detect, resolve_tool

EXE = ".exe" if os.name == "nt" else ""


def make_exe(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + EXE)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path)


@pytest.fixture
def clean_world(monkeypatch, tmp_path):
    monkeypatch.setattr(toolchain, "_candidate_dirs", lambda: [])
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    (tmp_path / "empty").mkdir()
    return tmp_path


def test_a_tool_on_path_is_found_with_its_source(clean_world, monkeypatch):
    path = make_exe(clean_world / "bin", "mytool")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    found = resolve_tool(["mytool"])
    assert found.path == path and found.source == "path" and not found.problem


def test_a_missing_tool_has_no_path_and_no_problem(clean_world):
    found = resolve_tool(["nothing-here"])
    assert (found.path, found.source, found.problem, found.alternatives) == ("", "", "", ())


def test_the_configured_executable_wins_over_path(clean_world, monkeypatch):
    chosen = make_exe(clean_world / "chosen", "mytool")
    on_path = make_exe(clean_world / "bin", "mytool")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    found = resolve_tool(["mytool"], explicit=chosen)
    assert found.path == chosen and found.source == "configured"
    assert found.alternatives == (on_path,)


@pytest.mark.parametrize("kind", ["missing", "directory", "not-executable"])
def test_an_invalid_configured_executable_is_not_replaced_silently(clean_world, monkeypatch, kind):
    on_path = make_exe(clean_world / "bin", "mytool")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    bad = clean_world / "bad"
    if kind == "directory":
        bad.mkdir()
    elif kind == "not-executable":
        bad.write_text("data")
        bad.chmod(0o644)
        if os.name == "nt":
            pytest.skip("Windows has no executable permission bit; every file passes os.access(X_OK)")
    found = resolve_tool(["mytool"], explicit=str(bad))
    assert found.path == "" and found.source == "" and str(bad) in found.problem
    assert found.alternatives == (on_path,), "the other installation is offered, never chosen"


def test_a_configured_program_name_is_looked_up_on_path(clean_world, monkeypatch):
    path = make_exe(clean_world / "bin", "special-gdb")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    assert resolve_tool(["gdb"], explicit="special-gdb").path == path
    missing = resolve_tool(["gdb"], explicit="no-such-gdb")
    assert missing.path == "" and "no-such-gdb" in missing.problem


def test_relative_and_empty_path_entries_are_never_searched(clean_world, monkeypatch):
    workspace = clean_world / "workspace"
    make_exe(workspace, "mytool")
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "relative/bin", str(clean_world / "empty")]))
    assert resolve_tool(["mytool"]).path == ""


def test_extra_directories_precede_path_and_carry_their_label(clean_world, monkeypatch):
    managed = make_exe(clean_world / "managed", "mytool")
    make_exe(clean_world / "bin", "mytool")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    found = resolve_tool(["mytool"], extra_dirs=[str(clean_world / "managed")], extra_source="managed")
    assert found.path == managed and found.source == "managed" and len(found.alternatives) == 1


def test_known_folders_are_the_last_resort(clean_world, monkeypatch):
    known = make_exe(clean_world / "opt" / "bin", "mytool")
    monkeypatch.setattr(toolchain, "_candidate_dirs", lambda: [str(clean_world / "opt" / "bin")])
    found = resolve_tool(["mytool"])
    assert found.path == known and found.source == "known-folder"


def test_duplicate_installations_are_listed_once(clean_world, monkeypatch):
    first = make_exe(clean_world / "a", "mytool")
    make_exe(clean_world / "b", "mytool")
    monkeypatch.setenv("PATH", os.pathsep.join([str(clean_world / "a"), str(clean_world / "b"), str(clean_world / "a")]))
    found = resolve_tool(["mytool"])
    assert found.path == first and len(found.alternatives) == 1


def test_paths_with_spaces_and_unicode_are_found(clean_world, monkeypatch):
    folder = clean_world / "Program Files" / "Ärm Tööls ✓"
    path = make_exe(folder, "mytool")
    monkeypatch.setenv("PATH", str(folder))
    assert resolve_tool(["mytool"]).path == path
    assert resolve_tool(["mytool"], explicit=path).source == "configured"


def test_windows_executable_names_gain_exe(monkeypatch, tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "tool.exe").write_text("x")
    (folder / "tool.exe").chmod(0o755)
    monkeypatch.setattr(toolchain.os, "name", "nt")
    try:
        found = toolchain._executable_in(str(folder), "tool")
    finally:
        monkeypatch.undo()
    assert found.endswith("tool.exe")


def test_detect_reports_an_invalid_setting_and_leaves_the_tool_not_found(clean_world, monkeypatch):
    gdb = make_exe(clean_world / "bin", "gdb-multiarch")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    settings = Settings()
    settings.gdb_path = str(clean_world / "typo" / "gdb")
    tc = detect(settings)
    assert tc.gdb == "" and tc.resolutions["gdb"].alternatives == (gdb,)
    assert any("typo" in note for note in tc.problems)


def test_detect_says_when_the_toolchain_folder_is_not_used(clean_world, monkeypatch):
    make_exe(clean_world / "bin", "arm-none-eabi-gcc")
    monkeypatch.setenv("PATH", str(clean_world / "bin"))
    settings = Settings()
    settings.toolchain_dir = str(clean_world / "missing-folder")
    tc = detect(settings)
    assert tc.gcc and tc.resolutions["gcc"].source == "path"
    assert any("missing-folder" in note and "does not exist" in note for note in tc.problems)
    other = clean_world / "toolchain"
    other.mkdir()
    settings.toolchain_dir = str(other)
    tc = detect(settings)
    assert any("not in the toolchain folder" in note for note in tc.problems), \
        "falling back from the configured toolchain folder must be visible"
