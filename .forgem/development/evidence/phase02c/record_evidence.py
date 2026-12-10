"""Generate sanitized execution artifacts and the existing queue's source manifest."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[4]
OUTPUT = Path(__file__).resolve().parent


def git(*arguments):
    return subprocess.check_output(["git", *arguments], cwd=ROOT, text=True).strip()


def digest(path, normalize=False):
    data = path.read_bytes()
    return hashlib.sha256(data.replace(b"\r\n", b"\n") if normalize else data).hexdigest()


def evidence_artifacts():
    return {str(path.relative_to(OUTPUT)): digest(path)
            for path in sorted(OUTPUT.rglob("*"))
            if path.is_file() and path.name != "manifest.json" and "__pycache__" not in path.parts}


def check_manifest():
    manifest = json.loads((OUTPUT / "manifest.json").read_text(encoding="utf-8"))
    if not manifest["files"] or not manifest["artifact_sha256"]:
        raise SystemExit("Manifest must list source files and execution artifacts")
    if evidence_artifacts().keys() != manifest["artifact_sha256"].keys():
        raise SystemExit("Evidence files and the manifest's artifact inventory differ")
    checked = 0
    for key, base in (("files", ROOT), ("artifact_sha256", OUTPUT)):
        for name, expected in manifest[key].items():
            path = base / name
            if (not path.resolve().is_relative_to(base) or not path.is_file()
                    or digest(path, normalize=key == "files") != expected):
                raise SystemExit(f"Manifest mismatch: {name}")
            checked += 1
    print(f"Verified {checked} source and artifact hashes")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--check", action="store_true", help="Verify a finalized manifest without changing it")
    arguments = parser.parse_args()
    if arguments.check:
        if arguments.log:
            parser.error("--check cannot add execution logs")
        check_manifest()
        return
    for specification in arguments.log:
        name, source = specification.split("=", 1)
        if Path(name).name != name or not name.endswith(".txt"):
            raise ValueError("Evidence logs need a simple .txt filename")
        text = Path(source).read_text(errors="replace")
        text = text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "<home>")
        text = re.sub(r"/tmp/pytest-of-[^/\\s]+", "<scratch>/pytest", text)
        text = re.sub(r"/tmp/tmp[A-Za-z0-9_]+", "<scratch>/tmp", text)
        text = re.sub(r"/tmp/forgem-02c-review\.[A-Za-z0-9_]+", "<scratch>", text)
        with (OUTPUT / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)

    candidates = set(git("diff", "--name-only", "HEAD").splitlines())
    candidates.update(git("ls-files", "--others", "--exclude-standard").splitlines())
    paths = {name for name in candidates if name.startswith(
        ("forgem/", "tests/", "scripts/", "docs/decisions/", "docs/capabilities/"))}
    paths.update({
        "forgem/engines/session.py", "forgem/engines/windows_job.py", "forgem/engines/contracts.py",
        "forgem/engines/registry.py", "forgem/debug/gdb_controller.py",
        "scripts/task_queue.py", "tests/test_task_queue.py", "tests/test_engines.py",
        "tests/test_debug_lifecycle.py", "tests/test_capability_contracts.py",
        "tests/test_capability_ui_cli.py", "tests/test_tool_manager.py",
        "tests/test_real_simulation.py", "tests/test_real_toolchain.py", "tests/test_breakpoints_real.py",
        "tests/test_network_exposure.py", "tests/test_docs_site.py", "tests/test_docs_controls.py",
        "tests/test_render_stability.py",
    })
    registry = json.loads((ROOT / ".forgem/development/tasks.json").read_text(encoding="utf-8"))
    for verification in registry["verifications"].values():
        if verification.get("run") == "phase02c":
            paths.update(verification["sources"] + verification["tests"])
    files = {name: digest(ROOT / name, normalize=True)
             for name in sorted(paths) if (ROOT / name).is_file()}
    manifest = {
        "revision": git("rev-parse", "HEAD"),
        "identity": "Phase 02C uncommitted working tree on parent 139ef9d; parent revision is not the tested implementation",
        "changed_files": sorted(name for name in candidates if not name.startswith("docs/audit/")),
        "mixed_ownership": {"mkdocs.yml": "Only ADR 0007 navigation is Phase 02C; /audit/ exclusion is the user's pre-existing edit."},
        "excluded": ["docs/audit/", ".forgem/development/tasks.json",
                     "docs/development/CURRENT_HANDOFF.md", "docs/development/MASTER_ROADMAP.md",
                     "mkdocs.yml (contains an unrelated pre-existing user edit)",
                     "final narrative records and evidence logs (not executable source)"],
        "files": files,
        "artifact_sha256": evidence_artifacts(),
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"Recorded {len(files)} source/test files and {len(manifest['artifact_sha256'])} artifacts")


if __name__ == "__main__":
    main()
