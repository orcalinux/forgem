"""CORE-02: shared workspace state and session artifacts on a real filesystem."""

import json
import os
from pathlib import Path

import pytest

from forgem import cli
from forgem.core import builder, workspace
from forgem.core.project import ProjectError
from forgem.core.templates import create_project

SVD = """<?xml version="1.0"?>
<device><name>TestChip</name><peripherals><peripheral><name>GPIOA</name><baseAddress>0x40020000</baseAddress>
<registers><register><name>ODR</name><addressOffset>0x14</addressOffset><size>32</size></register></registers>
</peripheral></peripherals></device>"""


@pytest.fixture
def project(tmp_path):
    return create_project(str(tmp_path / "demo project ü"), "demo", "STM32F407VG")


def session_file(project) -> Path:
    return Path(project.directory) / ".forgem" / "session.json"


def write_session(project, data) -> Path:
    path = session_file(project)
    path.parent.mkdir(exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def symlink(link, target, directory=False):
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")


def test_round_trip_keeps_every_value_and_unknown_keys(project):
    state = workspace.WorkspaceState(
        open_files=["src/main.c"], current="src/main.c", breakpoints=[["src/main.c", 12]],
        breakpoint_config={"version": 1, "items": [{"id": "a", "kind": "line", "file": "src/main.c", "line": 12}]},
        watches=["counter", "state->mode"], memory_address="0x20000000",
        visualization={"version": 1, "signals": []}, extra={"future_key": {"kept": True}})
    path = workspace.save_session(project, state)
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    assert data["schema"] == workspace.SESSION_SCHEMA and data["future_key"] == {"kept": True}
    loaded = workspace.load_session(project)
    assert loaded.status == "loaded" and loaded.writable and not loaded.diagnostics
    assert loaded.state == state
    workspace.save_session(project, loaded.state)
    assert json.loads(Path(path).read_text(encoding="utf-8")) == data


def test_absent_file_is_a_writable_empty_state(project):
    loaded = workspace.load_session(project)
    assert loaded.status == "absent" and loaded.writable and loaded.state == workspace.WorkspaceState()


def test_unversioned_file_migrates_without_loss(project):
    legacy = {"open_files": ["src/main.c"], "current": "src/main.c", "breakpoints": [["src/main.c", 7]],
              "watches": ["counter"], "memory_address": "0x20000010", "visualization": None}
    write_session(project, legacy)
    loaded = workspace.load_session(project)
    assert loaded.status == "migrated" and loaded.writable
    assert loaded.diagnostics[0].level == "info"
    assert loaded.state.breakpoints == [["src/main.c", 7]] and loaded.state.memory_address == "0x20000010"
    workspace.save_session(project, loaded.state)
    written = json.loads(session_file(project).read_text(encoding="utf-8"))
    assert written["schema"] == 1
    assert {key: written[key] for key in legacy} == legacy


@pytest.mark.parametrize("content, why", [("{broken", "not valid JSON"), ("[1, 2]", "not a JSON object"),
                                          ('{"schema": "1"}', "invalid schema"),
                                          ('{"schema": true}', "invalid schema")])
def test_unreadable_content_is_preserved_and_reported(project, content, why):
    write_session(project, content)
    loaded = workspace.load_session(project)
    assert loaded.status == "recovered" and loaded.writable
    assert why in loaded.diagnostics[0].message and loaded.diagnostics[0].level == "warning"
    assert Path(loaded.preserved).read_text(encoding="utf-8") == content
    assert Path(loaded.preserved).name.startswith("session.json.corrupt-")
    assert not session_file(project).exists()


def test_non_utf8_content_is_preserved(project):
    path = session_file(project)
    path.parent.mkdir()
    path.write_bytes(b"\xff\xfe{}")
    loaded = workspace.load_session(project)
    assert loaded.status == "recovered" and Path(loaded.preserved).read_bytes() == b"\xff\xfe{}"


def test_read_only_inspection_leaves_a_corrupt_file_in_place(project):
    path = write_session(project, "{broken")
    loaded = workspace.load_session(project, recover=False)
    assert loaded.status == "corrupt" and not loaded.writable
    assert path.read_text(encoding="utf-8") == "{broken"
    assert sorted(p.name for p in path.parent.iterdir()) == ["session.json"]


def test_newer_schema_is_never_overwritten(project):
    path = write_session(project, {"schema": 99, "open_files": ["src/main.c"]})
    loaded = workspace.load_session(project)
    assert loaded.status == "newer" and not loaded.writable
    assert "newer" in loaded.diagnostics[0].message
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == 99


def test_malformed_values_are_dropped_with_a_reason(project):
    write_session(project, {"schema": 1, "open_files": ["src/main.c", 3], "current": 5,
                            "breakpoints": [["src/main.c", 2], ["x", "y"], ["z", True]],
                            "watches": "counter", "breakpoint_config": [], "visualization": "x"})
    loaded = workspace.load_session(project)
    assert loaded.status == "loaded"
    state = loaded.state
    assert state.open_files == ["src/main.c"] and state.current == "" and state.watches == []
    assert state.breakpoints == [["src/main.c", 2]]
    assert state.breakpoint_config is None and state.visualization is None
    text = " ".join(note.message for note in loaded.diagnostics)
    for key in ("open_files", "current", "breakpoints", "watches", "breakpoint_config", "visualization"):
        assert key in text


def test_save_failure_is_raised_not_swallowed(project):
    (Path(project.directory) / ".forgem").write_text("a file where the folder should be", encoding="utf-8")
    with pytest.raises(workspace.WorkspaceError, match="not saved"):
        workspace.save_session(project, workspace.WorkspaceState())


def test_interrupted_write_keeps_the_previous_file(project, monkeypatch):
    workspace.save_session(project, workspace.WorkspaceState(watches=["before"]))
    before = session_file(project).read_bytes()

    def interrupted(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(workspace.os, "replace", interrupted)
    with pytest.raises(workspace.WorkspaceError, match="disk full"):
        workspace.save_session(project, workspace.WorkspaceState(watches=["after"]))
    monkeypatch.undo()
    assert session_file(project).read_bytes() == before
    assert sorted(p.name for p in session_file(project).parent.iterdir()) == ["session.json"]


def test_unserializable_state_leaves_the_previous_file(project):
    workspace.save_session(project, workspace.WorkspaceState(watches=["before"]))
    with pytest.raises(workspace.WorkspaceError):
        workspace.save_session(project, workspace.WorkspaceState(extra={"bad": object()}))
    assert workspace.load_session(project).state.watches == ["before"]
    assert sorted(p.name for p in session_file(project).parent.iterdir()) == ["session.json"]


def test_linked_session_file_is_neither_read_nor_written(project, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text('{"schema": 1, "watches": ["planted"]}', encoding="utf-8")
    session_file(project).parent.mkdir()
    symlink(session_file(project), outside)
    loaded = workspace.load_session(project)
    assert loaded.status == "unreadable" and not loaded.writable and loaded.state.watches == []
    with pytest.raises(workspace.WorkspaceError, match="linked"):
        workspace.save_session(project, workspace.WorkspaceState(watches=["x"]))
    assert outside.read_text(encoding="utf-8") == '{"schema": 1, "watches": ["planted"]}'


def test_linked_state_folder_is_refused(project, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    symlink(Path(project.directory) / ".forgem", elsewhere, directory=True)
    assert workspace.load_session(project).status == "unreadable"
    with pytest.raises(workspace.WorkspaceError):
        workspace.save_session(project, workspace.WorkspaceState())
    assert list(elsewhere.iterdir()) == []


def test_missing_saved_files_are_reported(project):
    state = workspace.WorkspaceState(
        open_files=["src/main.c", "src/gone.c"], current="src/also gone.c", breakpoints=[["src/old.c", 3]],
        breakpoint_config={"version": 1, "items": [{"id": "b", "kind": "line", "file": "src/moved.c", "line": 9}]})
    notes = {note.subject: note.message for note in workspace.missing_files(project, state)}
    assert set(notes) == {"src/gone.c", "src/also gone.c", "src/old.c", "src/moved.c"}
    assert "breakpoints" in notes["src/moved.c"] and "was open" in notes["src/gone.c"]


def test_find_project_ignores_the_state_folder(project):
    Path(project.directory, ".forgem").mkdir()
    assert workspace.find_project(project.directory) == project.path
    Path(project.directory, "second.forgem").write_text("{}", encoding="utf-8")
    with pytest.raises(ProjectError, match="2 .forgem files"):
        workspace.find_project(project.directory)


def record_build(project, files):
    output = Path(project.output_dir())
    output.mkdir(parents=True, exist_ok=True)
    for name in files:
        (output / name).write_bytes(b"artifact")
    (output / builder.ARTIFACT_FILE).write_text(json.dumps({
        "schema": 1, "project": str(Path(project.path).resolve()), "target": project.target().name,
        "files": sorted([builder.STATE_FILE, *files])}), encoding="utf-8")
    return output


def test_artifacts_reuse_the_builder_ownership_record(project):
    artifacts, notes = workspace.session_artifacts(project)
    assert [a.kind for a in artifacts] == ["firmware", "map", "hex", "bin"]
    assert not any(a.exists or a.owned for a in artifacts)
    assert [n.level for n in notes] == ["info"] and "not built" in notes[0].message
    record_build(project, ["demo.elf", "demo.map", "demo.hex"])
    artifacts, notes = workspace.session_artifacts(project)
    by_kind = {a.kind: a for a in artifacts}
    assert by_kind["firmware"].exists and by_kind["firmware"].owned and by_kind["hex"].owned
    assert not by_kind["bin"].exists and not notes
    assert builder.owned_artifacts(project) >= {"demo.elf", "demo.map", "demo.hex"}


def test_foreign_ownership_record_is_reported_not_trusted(project):
    output = record_build(project, ["demo.elf"])
    record = json.loads((output / builder.ARTIFACT_FILE).read_text(encoding="utf-8"))
    record["project"] = "/elsewhere/other.forgem"
    (output / builder.ARTIFACT_FILE).write_text(json.dumps(record), encoding="utf-8")
    artifacts, notes = workspace.session_artifacts(project)
    assert not artifacts[0].owned and artifacts[0].exists
    assert any(n.level == "warning" and n.subject == "build output" for n in notes)
    with pytest.raises(builder.CleanupError):
        builder.owned_artifacts(project)


def test_svd_artifact_is_checked_and_optionally_parsed(project):
    target = project.target()
    target.debug.svd_file = "chip.svd"
    _, notes = workspace.session_artifacts(project)
    assert any(n.subject == "svd" and "does not exist" in n.message for n in notes)
    Path(project.abspath("chip.svd")).write_text(SVD, encoding="utf-8")
    artifacts, notes = workspace.session_artifacts(project, validate_svd=True)
    assert artifacts[-1].kind == "svd" and artifacts[-1].exists and "TestChip" in artifacts[-1].note
    assert not [n for n in notes if n.subject == "svd"]
    Path(project.abspath("chip.svd")).write_text("<device>", encoding="utf-8")
    _, notes = workspace.session_artifacts(project, validate_svd=True)
    assert any(n.subject == "svd" and "cannot be read" in n.message for n in notes)


def test_clean_rewrites_a_partial_record_atomically(project):
    output = record_build(project, ["demo.elf"])
    (output / "notes.txt").write_text("user file", encoding="utf-8")
    assert builder.clean(project) == [str(output)]
    record = json.loads((output / builder.ARTIFACT_FILE).read_text(encoding="utf-8"))
    assert record["files"] == [] and (output / "notes.txt").read_text(encoding="utf-8") == "user file"
    assert sorted(p.name for p in output.iterdir()) == [builder.ARTIFACT_FILE, "notes.txt"]


# ------------------------------------------------------------------ command line
def test_cli_session_reports_state_artifacts_and_exit_codes(project, capsys):
    assert cli.main(["session", project.directory]) == 0
    text = capsys.readouterr().out
    assert "(absent)" in text
    assert "result: no saved file is missing; the target is not built yet" in text
    write_session(project, {"open_files": ["src/main.c", "src/gone.c"], "watches": ["counter"],
                            "breakpoints": [["src/main.c", 4]]})
    assert cli.main(["session", project.path, "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["session"]["status"] == "migrated" and report["session"]["breakpoints"] == 1
    assert report["exit_code"] == 1
    assert any(d["subject"] == "src/gone.c" for d in report["diagnostics"])
    assert [a["kind"] for a in report["artifacts"]] == ["firmware", "map", "hex", "bin"]
    assert "schema" not in json.loads(session_file(project).read_text(encoding="utf-8"))   # read-only


def test_cli_session_summary_when_the_firmware_exists(project, capsys):
    target = project.target(None)
    base = Path(project.output_base(target))
    base.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".elf", ".map", ".hex", ".bin"):
        base.with_name(base.name + suffix).write_bytes(b"\0")
    assert cli.main(["session", project.path]) == 0
    text = capsys.readouterr().out
    assert "not recorded as built by ForgeM" in text
    assert "result: nothing is missing" in text


def test_cli_session_leaves_a_corrupt_file_and_reports_project_errors(project, tmp_path, capsys):
    path = write_session(project, "{broken")
    assert cli.main(["session", project.path]) == 1
    assert "cannot be read" in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == "{broken"
    assert cli.main(["session", str(tmp_path / "missing.forgem")]) == 2
    assert cli.main(["session", project.path, "-t", "NoSuchTarget"]) == 2


def test_cli_build_finds_a_project_folder_that_has_state(project, capsys):
    workspace.save_session(project, workspace.WorkspaceState())
    assert cli._find_project(project.directory) == project.path
    assert cli.main(["build", project.directory, "--makefile", os.path.join(project.directory, "Makefile")]) == 0


def test_workspace_module_stays_qt_free():
    import subprocess
    import sys
    code = ("import sys, forgem.core.workspace, forgem.cli; "
            "sys.exit(any(m.split('.')[0] in ('PySide6', 'shiboken6') for m in sys.modules))")
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
