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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", action="append", default=[], metavar="NAME=PATH")
    arguments = parser.parse_args()
    for specification in arguments.log:
        name, source = specification.split("=", 1)
        if Path(name).name != name or not name.endswith(".txt"):
            raise ValueError("Evidence logs need a simple .txt filename")
        text = Path(source).read_text(errors="replace")
        text = text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "<home>")
        text = re.sub(r"/tmp/pytest-of-[^/\\s]+", "<scratch>/pytest", text)
        (OUTPUT / name).write_text(text, encoding="utf-8")

    candidates = set(git("diff", "--name-only", "HEAD").splitlines())
    candidates.update(git("ls-files", "--others", "--exclude-standard").splitlines())
    paths = {name for name in candidates if name.startswith(
        ("forgem/", "tests/", "scripts/", "docs/decisions/", "docs/capabilities/"))}
    paths.update({
        "forgem/core/builder.py", "forgem/core/simulator.py",
        "forgem/engines/session.py", "forgem/engines/windows_job.py",
        "scripts/task_queue.py", "tests/test_foundation_safety.py", "tests/test_build.py",
        "tests/test_clean_ui.py", "tests/test_engines.py", "tests/test_ui.py",
        "tests/test_task_queue.py",
        "forgem/debug/gdb_controller.py", "forgem/debug/live.py",
        "forgem/core/flasher.py", "forgem/core/tools.py",
        "tests/test_real_toolchain.py", "tests/test_breakpoints_real.py",
        "tests/test_network_exposure.py", "tests/test_gutter_graphs.py",
        "tests/test_docs_site.py", "tests/test_docs_controls.py", "tests/test_render_stability.py",
    })
    files = {name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
             for name in sorted(paths) if (ROOT / name).is_file()}
    artifacts = {str(path.relative_to(OUTPUT)): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(OUTPUT.rglob("*"))
                 if path.is_file() and path.name != "manifest.json"}
    manifest = {
        "revision": git("rev-parse", "HEAD"),
        "identity": "Phase 02B uncommitted working tree; parent revision is not the tested implementation",
        "changed_files": sorted(name for name in candidates if not name.startswith("docs/audit/")),
        "mixed_ownership": {"mkdocs.yml": "Only ADR 0006 navigation is Phase 02B; /audit/ exclusion is the user's pre-existing edit."},
        "excluded": ["docs/audit/", ".forgem/development/tasks.json",
                     "docs/development/CURRENT_HANDOFF.md", "docs/development/MASTER_ROADMAP.md",
                     "mkdocs.yml (contains an unrelated pre-existing user edit)",
                     "final narrative records and evidence logs (not executable source)"],
        "files": files,
        "artifact_sha256": artifacts,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"Recorded {len(files)} source/test files and {len(artifacts)} artifacts")


if __name__ == "__main__":
    main()
