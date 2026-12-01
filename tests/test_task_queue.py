"""The persistent task queue stays valid and its rendered roadmap stays current."""

import importlib.util
from pathlib import Path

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
    assert task_queue.problems(data) == ["A: VERIFIED without evidence", "B: BLOCKED without a reason in notes"]
