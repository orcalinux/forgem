"""The persistent task queue stays valid and its rendered roadmap stays current."""

import importlib.util
import copy
import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("task_queue", ROOT / "scripts" / "task_queue.py")
task_queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(task_queue)


def test_registry_is_valid_and_roadmap_is_current():
    data = task_queue.load()
    assert task_queue.problems(data) == []
    assert task_queue.ROADMAP.read_text(encoding="utf-8") == task_queue.render(data)


def test_verified_needs_evidence_and_blocked_needs_reason():
    data = {"statuses": ["VERIFIED", "BLOCKED"], "tasks": [
        {field: "" for field in task_queue.FIELDS} | {"id": "A", "status": "VERIFIED", "priority": "P0",
                                                      "acceptance": ["x"], "evidence": []},
        {field: "" for field in task_queue.FIELDS} | {"id": "B", "status": "BLOCKED", "priority": "P0",
                                                      "acceptance": ["x"], "evidence": []}]}
    assert task_queue.problems(data) == ["A: VERIFIED without evidence", "A: VERIFIED without verification metadata",
                                       "B: BLOCKED without a reason in notes"]


def registry():
    return {"statuses": sorted(task_queue.STATUSES), "updated": "2026-12-02", "tasks": [
        {"id": "A", "title": "One", "section": "test", "status": "DISCOVERED", "priority": "P0",
         "subsystem": "test", "acceptance": ["A concrete assertion"], "evidence": [], "notes": "",
         "dependencies": []},
        {"id": "B", "title": "Two", "section": "test", "status": "DISCOVERED", "priority": "P1",
         "subsystem": "test", "acceptance": ["Another assertion"], "evidence": [], "notes": "",
         "dependencies": ["A"]}]}


@pytest.mark.parametrize("change,expected", [
    (lambda data: data["tasks"].append(copy.deepcopy(data["tasks"][0])), "duplicate id"),
    (lambda data: data["tasks"][0].update(status="MADE_UP"), "unknown status"),
    (lambda data: data["tasks"][0].update(dependencies=["absent"]), "invalid dependency"),
    (lambda data: data["tasks"][0].update(dependencies=["A"]), "invalid dependency"),
    (lambda data: data["tasks"][0].update(dependencies="B"), "invalid dependencies"),
    (lambda data: data["tasks"][0].update(dependencies=["B"]), "dependency cycle"),
    (lambda data: data["tasks"][0].update(acceptance=[]), "no acceptance criteria"),
    (lambda data: data["tasks"][0].update(acceptance=[""]), "invalid acceptance criteria"),
    (lambda data: data["tasks"][0].update(evidence_files=["docs/missing.md"]), "broken evidence"),
    (lambda data: data.update(requirements=[{"id": "REQ", "tasks": ["absent"]}]), "requirement task"),
])
def test_queue_rejects_invalid_records(change, expected, tmp_path):
    data = registry()
    change(data)
    assert any(expected in error for error in task_queue.problems(data, tmp_path))


def verified_registry(tmp_path):
    source = tmp_path / "source.py"
    source.write_text("original\n")
    manifest = {"revision": "a" * 40,
                "files": {"source.py": hashlib.sha256(source.read_bytes()).hexdigest()}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "evidence.txt").write_text("1 passed")
    data = registry()
    data["verification_runs"] = {"test-run": {
        "date": "2026-12-02", "revision": "a" * 40, "identity_kind": "working_tree",
        "manifest": "manifest.json", "platform": "test", "environment": {"python": "test"},
        "commands": ["pytest"], "results": {"passed": 1}, "limitations": ["fixture only"],
        "evidence_types": ["unit_tests"], "evidence_files": ["evidence.txt"]}}
    data["tasks"][0].update(status="VERIFIED", evidence=["evidence.txt"], verification={
        "run": "test-run", "state": "CURRENT", "scope": "one function", "limitations": ["unit only"],
        "sources": ["source.py"], "tests": ["source.py"]})
    return data


def test_verification_is_bound_to_source_contents_and_can_be_stale(tmp_path):
    data = verified_registry(tmp_path)
    assert task_queue.problems(data, tmp_path) == []
    (tmp_path / "source.py").write_text("changed\n")
    assert any("stale verification" in error for error in task_queue.problems(data, tmp_path))
    data["tasks"][0]["verification"]["state"] = "STALE"
    assert task_queue.problems(data, tmp_path) == []
    assert "Verification STALE" in task_queue.render(data)


def test_windows_line_endings_do_not_make_a_verification_stale(tmp_path):
    data = verified_registry(tmp_path)
    (tmp_path / "source.py").write_bytes(b"original\r\n")
    assert task_queue.problems(data, tmp_path) == []
    (tmp_path / "source.py").write_bytes(b"original \r\n")
    assert any("stale verification" in error for error in task_queue.problems(data, tmp_path))


def test_commit_bound_run_needs_a_manifest_to_be_current(tmp_path):
    data = verified_registry(tmp_path)
    run = data["verification_runs"]["test-run"]
    run["identity_kind"] = "commit"
    assert task_queue.problems(data, tmp_path) == []
    (tmp_path / "source.py").write_text("changed after the tested commit\n")
    assert any("stale verification" in error for error in task_queue.problems(data, tmp_path))
    del run["manifest"]
    assert any("CURRENT needs a source manifest" in error for error in task_queue.problems(data, tmp_path))
    data["tasks"][0]["verification"]["state"] = "STALE"
    assert task_queue.problems(data, tmp_path) == []


@pytest.mark.parametrize("field,value", [
    ("date", "not-a-date"), ("revision", "HEAD"), ("evidence_types", ["magic"]),
    ("evidence_files", ["missing.txt"]), ("manifest", "../outside.json"),
    ("identity_kind", "guessed"), ("commands", []), ("results", {}),
])
def test_verification_metadata_is_validated(tmp_path, field, value):
    data = verified_registry(tmp_path)
    data["verification_runs"]["test-run"][field] = value
    assert any("invalid verification metadata" in error for error in task_queue.problems(data, tmp_path))


def test_capability_mapping_must_match_the_table_and_real_task_ids(tmp_path):
    data = registry()
    data["tasks"][0]["id"] = "REN-03"
    data["tasks"][1]["dependencies"] = ["REN-03"]
    (tmp_path / "matrix.md").write_text("| Machines | partial | REN-03 |\n")
    mapping = {"file": "matrix.md", "capability": "Machines", "tasks": ["REN-03"]}
    data["capability_map"] = [mapping]
    assert task_queue.problems(data, tmp_path) == []
    (tmp_path / "matrix.md").write_text("| Machines | partial | REN-06 |\n")
    assert any("capability-to-task" in error for error in task_queue.problems(data, tmp_path))
