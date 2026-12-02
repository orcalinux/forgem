#!/usr/bin/env python3
"""Validate the ForgeM task registry and render the human-readable roadmap.

The registry (``.forgem/development/tasks.json``) is the queue every work session reads
first and updates in the same change as the work.  ``docs/development/MASTER_ROADMAP.md``
is generated from it so the two can never disagree.

    python3 scripts/task_queue.py check     # validate, and fail if the roadmap is stale
    python3 scripts/task_queue.py render    # rewrite the roadmap
    python3 scripts/task_queue.py next      # print the open tasks in priority order
"""

from __future__ import annotations

import json
import hashlib
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / ".forgem" / "development" / "tasks.json"
ROADMAP = ROOT / "docs" / "development" / "MASTER_ROADMAP.md"
OPEN = ("DISCOVERED", "RESEARCHING", "DESIGNED", "IMPLEMENTING", "IMPLEMENTED", "TESTED")
PRIORITIES = ("P0", "P1", "P2", "P3")
FIELDS = ("id", "title", "section", "status", "priority", "subsystem", "acceptance", "evidence", "notes")
STATUSES = {*OPEN, "VERIFIED", "BLOCKED", "DEFERRED", "UNSUPPORTED"}
EVIDENCE_TYPES = {"source_inspection", "unit_tests", "mocked_integration", "real_process",
                  "real_engine", "physical_hardware", "gui_widget", "screenshot_capture",
                  "manual_visual", "hosted_ci", "performance", "documentation"}


def load(path: Path = REGISTRY) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def phase_of(task: dict, data: dict) -> str:
    return task.get("phase") or data.get("task_phases", {}).get(task["id"], "99")


def content_digest(data: bytes) -> str:
    """SHA-256 of a file's content with CRLF line endings read as LF.

    A Windows checkout may convert text files to CRLF; the same committed content
    must still match the manifest recorded on another platform.
    """
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _local_file(value: str, root: Path) -> Path | None:
    if not isinstance(value, str):
        return None
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not value:
        return None
    path = root / path
    return path if path.is_file() and path.resolve().is_relative_to(root.resolve()) else None


def problems(data: dict, root: Path = ROOT) -> list[str]:
    found = []
    statuses = set(data.get("statuses", ()))
    seen = set()
    identifiers = {task.get("id") for task in data.get("tasks", ())}
    runs = data.get("verification_runs", {})
    phases = {phase["id"] for phase in data.get("phases", [])}
    for identifier, phase in data.get("task_phases", {}).items():
        if identifier not in identifiers or phase not in phases:
            found.append(f"{identifier}: invalid phase mapping {phase}")
    if statuses - STATUSES:
        found.append("registry: invalid status vocabulary")
    for run_id, run in runs.items():
        try:
            date.fromisoformat(run["date"])
            assert re.fullmatch(r"[0-9a-f]{40}", run["revision"])
            assert run["identity_kind"] in ("commit", "working_tree")
            assert run["platform"] and run["environment"] and run["commands"] and run["limitations"]
            assert set(run["evidence_types"]) <= EVIDENCE_TYPES and run["evidence_types"]
            assert isinstance(run["results"], dict) and run["results"]
            assert run["evidence_files"]
            for reference in run["evidence_files"]:
                assert _local_file(reference, root), f"broken evidence reference {reference}"
            if run["identity_kind"] == "working_tree" or "manifest" in run:
                manifest_path = _local_file(run["manifest"], root)
                assert manifest_path, "missing source manifest"
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                assert manifest["revision"] == run["revision"]
                assert manifest["files"]
                assert all(re.fullmatch(r"[0-9a-f]{64}", digest)
                           for digest in manifest["files"].values())
        except (KeyError, TypeError, ValueError, AssertionError) as exc:
            found.append(f"{run_id}: invalid verification metadata {exc}")
    for task in data.get("tasks", ()):
        name = task.get("id", "?")
        missing = [field for field in FIELDS if field not in task]
        if missing:
            found.append(f"{name}: missing {', '.join(missing)}")
            continue
        if name in seen:
            found.append(f"{name}: duplicate id")
        seen.add(name)
        if task["status"] not in statuses:
            found.append(f"{name}: unknown status {task['status']}")
        if task["priority"] not in PRIORITIES:
            found.append(f"{name}: unknown priority {task['priority']}")
        if phases and phase_of(task, data) not in phases:
            found.append(f"{name}: missing/invalid execution phase")
        if not task["acceptance"]:
            found.append(f"{name}: no acceptance criteria")
        elif (not isinstance(task["acceptance"], list)
              or any(not isinstance(item, str) or not item.strip() for item in task["acceptance"])):
            found.append(f"{name}: invalid acceptance criteria")
        if task["status"] in ("VERIFIED", "TESTED") and not task["evidence"]:
            found.append(f"{name}: {task['status']} without evidence")
        if task["status"] == "BLOCKED" and not task["notes"]:
            found.append(f"{name}: BLOCKED without a reason in notes")
        dependencies = task.get("dependencies", [])
        if not isinstance(dependencies, list) or any(not isinstance(item, str) for item in dependencies):
            found.append(f"{name}: invalid dependencies")
        else:
            for dependency in dependencies:
                if dependency == name or dependency not in identifiers:
                    found.append(f"{name}: invalid dependency {dependency}")
        for reference in task.get("evidence_files", []):
            if _local_file(reference, root) is None:
                found.append(f"{name}: broken evidence reference {reference}")
        verification = task.get("verification") or data.get("verifications", {}).get(name)
        if task["status"] == "VERIFIED" and not verification:
            found.append(f"{name}: VERIFIED without verification metadata")
        if verification:
            try:
                assert verification["run"] in runs
                assert verification["state"] in ("CURRENT", "STALE")
                assert verification["scope"] and verification["limitations"]
                assert verification["sources"] and verification["tests"]
                for reference in verification["sources"] + verification["tests"]:
                    assert _local_file(reference, root), f"broken source/test reference {reference}"
                run = runs[verification["run"]]
                if verification["state"] == "CURRENT":
                    assert run.get("manifest"), "CURRENT needs a source manifest"
                    manifest = json.loads((root / run["manifest"]).read_text(encoding="utf-8"))
                    for reference in verification["sources"] + verification["tests"]:
                        actual = content_digest((root / reference).read_bytes())
                        assert manifest["files"].get(reference) == actual, f"stale verification for {reference}"
            except (KeyError, TypeError, ValueError, OSError, AssertionError) as exc:
                found.append(f"{name}: invalid verification metadata {exc}")
    graph = {task["id"]: task.get("dependencies", []) for task in data.get("tasks", ())
             if isinstance(task.get("dependencies", []), list)}
    visiting, visited = set(), set()

    def visit(identifier):
        if identifier in visiting:
            found.append(f"{identifier}: dependency cycle")
            return
        if identifier in visited:
            return
        visiting.add(identifier)
        for dependency in graph.get(identifier, []):
            if isinstance(dependency, str) and dependency in graph:
                visit(dependency)
        visiting.remove(identifier)
        visited.add(identifier)

    for identifier in graph:
        visit(identifier)
    for requirement in data.get("requirements", []):
        references = requirement.get("tasks", [])
        if not references or any(reference not in identifiers for reference in references):
            found.append(f"{requirement.get('id', '?')}: missing/invalid requirement task mapping")
    for mapping in data.get("capability_map", []):
        path = _local_file(mapping.get("file", ""), root)
        rows = [] if path is None else [
            row for row in path.read_text(encoding="utf-8").splitlines()
            if row.startswith(f"| {mapping.get('capability')} |")]
        expected = set(mapping.get("tasks", []))
        if (len(rows) != 1 or not expected or expected - identifiers
                or set(re.findall(r"\b(?:REN|ENG|SEC|VS)-\d+\b", rows[0].split("|")[-2])) != expected):
            found.append(f"{mapping.get('capability')}: incorrect capability-to-task mapping")
    return found


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def render(data: dict) -> str:
    tasks = data["tasks"]
    counts = Counter(task["status"] for task in tasks)
    lines = [
        "# Master roadmap and task queue",
        "",
        "<!-- Generated by scripts/task_queue.py from .forgem/development/tasks.json; do not edit. -->",
        "",
        f"Registry updated: **{data['updated']}**. This is the queue each work session starts from. A task is",
        "VERIFIED only with recorded evidence; IMPLEMENTED means code exists but the workflow is not yet proven.",
        "",
        "| Status | Tasks |",
        "|---|---|",
    ]
    lines += [f"| {status} | {counts[status]} |" for status in data["statuses"] if counts[status]]
    lines += ["", "## Rules", ""] + [f"- {rule}" for rule in data.get("rules", ())]
    if data.get("phases"):
        lines += ["", "## Execution phases", "", "Quality, security, documentation and licensing apply in every phase.", ""]
        for phase in data["phases"]:
            lines.append(f"- **{phase['id']}** — {_cell(phase['title'])}")
    for title, wanted in (("Open work", OPEN), ("Closed", ("VERIFIED", "BLOCKED", "DEFERRED", "UNSUPPORTED"))):
        rows = sorted((task for task in tasks if task["status"] in wanted),
                      key=lambda task: (PRIORITIES.index(task["priority"]), OPEN.index(task["status"])
                                        if task["status"] in OPEN else 0, task["id"]))
        lines += ["", f"## {title}", "", "| ID | Priority | Status | Task | Directive | Evidence / notes |",
                  "|---|---|---|---|---|---|"]
        for task in rows:
            detail = "; ".join(task["evidence"]) or task["notes"] or "—"
            verification = task.get("verification") or data.get("verifications", {}).get(task["id"])
            if verification:
                detail = f"Verification {verification['state']} ({verification['run']}); {detail}"
            lines.append(f"| {task['id']} | {task['priority']} | {task['status']} | {_cell(task['title'])} "
                         f"| {_cell(task['section'])} | {_cell(detail)} |")
    lines += ["", "## Acceptance criteria", ""]
    for task in tasks:
        lines.append(f"### {task['id']} — {task['title']}")
        lines.append("")
        verification = task.get("verification") or data.get("verifications", {}).get(task["id"], {})
        lines += [f"- [{'x' if task['status'] == 'VERIFIED' and verification.get('state') == 'CURRENT' else ' '}] {item}"
                  for item in task["acceptance"]]
        if task.get("dependencies"):
            lines += ["", "Dependencies: " + ", ".join(task["dependencies"])]
        if data.get("phases"):
            lines += ["", f"Execution phase: {phase_of(task, data)}"]
        lines.append("")
    if data.get("requirements"):
        lines += ["## Product requirement traceability", "", "| Requirement | Scope | Tasks |", "|---|---|---|"]
        for requirement in data["requirements"]:
            lines.append(f"| {requirement['id']} | {_cell(requirement['scope'])} | {', '.join(requirement['tasks'])} |")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else "check"
    data = load()
    errors = problems(data)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    text = render(data)
    if command == "render":
        ROADMAP.write_text(text, encoding="utf-8")
        return 0
    if command == "next":
        by_id = {task["id"]: task for task in data["tasks"]}
        for task in sorted((task for task in data["tasks"] if task["status"] in OPEN),
                           key=lambda task: (phase_of(task, data), PRIORITIES.index(task["priority"]), task["id"])):
            if len(argv) > 2 and phase_of(task, data) != argv[2]:
                continue
            waiting = [dependency for dependency in task.get("dependencies", [])
                       if by_id[dependency]["status"] != "VERIFIED"
                       or (by_id[dependency].get("verification")
                           or data.get("verifications", {}).get(dependency, {})).get("state") == "STALE"]
            suffix = f" [waiting: {', '.join(waiting)}]" if waiting else ""
            print(f"{task['priority']} {task['status']:<12} {task['id']:<8} {task['title']}{suffix}")
        return 0
    if not ROADMAP.is_file() or ROADMAP.read_text(encoding="utf-8") != text:
        print("MASTER_ROADMAP.md is stale: run python3 scripts/task_queue.py render", file=sys.stderr)
        return 1
    print(f"{len(data['tasks'])} tasks valid; roadmap current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
