# CORE-02: shared workspace state and session artifacts

Local Linux evidence (Debian 13, Python 3.13.5, Qt 6.12) for the CORE-02 working tree on
parent `031e0c9`. It was tested on a clean export that leaves out the user's `/audit/`
`mkdocs.yml` line and the untracked `docs/audit/`. ADR 0009 records the design. The
acceptance in `.forgem/development/tasks.json` is the authority. This is shared-service
consolidation, not a project-format rewrite: the `.forgem` project format (version 1)
is unchanged.

| File | What it shows |
|---|---|
| `full-suite.txt` | Final full run on the final source tree with the offline documentation built: **1,418 collected, 1,417 passed, 0 failed, 1 skipped** (native Windows Job Objects), 699 s. It includes the real Renode, QEMU, Arm GCC and GDB workflows (`test_real_simulation.py`, `test_breakpoints_real.py`) |
| `full-run1-no-docs-site.txt` | The previous full run on the same sources, before the export's documentation site was built: 1,410 passed, 8 skipped. The 7 extra skips are the documentation and render-stability cases that need the built site. It was built (`strict-docs.txt`) and the suite was run again |
| `full-run0-interrupted.txt` | An earlier attempt, stopped by the operator at about 10% (SIGTERM) to correct the `forgem session` summary wording, with no failure recorded |
| `focused.txt` | Workspace, workspace UI, Tool Manager, commands, build, architecture, CLI, foundation safety, Clean UI, production UI, breakpoints and task-queue tests on the final tree: 276 passed, 1 skipped |
| `focused-before-summary-fix.txt` | The focused run before the summary wording fix: 371 passed, 1 skipped |
| `mutation-checks.txt` | The new Tool Manager regression fails against the previous dialog (PATH lookups on the GUI thread offered an install before the worker answered). The new folder-lookup regression fails against the previous `forgem/cli.py` ("contains 2 .forgem files") |
| `cli-session.txt` | `forgem session` on a new project, after a real Arm GCC build (artifacts present and recorded as built by ForgeM), with a schema-0 `session.json` that names a deleted file (`--json`, exit 1), with a corrupt file (reported and left in place, exit 1) and with a missing project (exit 2). Temporary paths are replaced with `<tmp>` |
| `core02-restore-dark.png`, `core02-restore-light.png` | The real main window opening a project whose schema-0 `session.json` names a deleted file, a breakpoint in a deleted file and a malformed breakpoint row. Output shows each as a diagnostic in the existing information and warning colours, the remaining file and watch are restored, and there is no new widget |
| `strict-docs.txt`, `verify-help.txt` | Strict documentation build. 404 real Help checks, zero failures, lost replies or renderer terminations |
| `ui-contracts.txt` | UI contracts: no unreviewed patterns, module inventory complete |

`git diff --check` and `python3 scripts/task_queue.py check` passed. `manifest.json` lists
the CRLF-normalized SHA-256 of every bound source and test. They match both the tested
export and the working tree. It also lists every artifact in this folder except itself
and `POST_RECORD.md`, the validation receipt written afterwards.

## Acceptance

1. **Qt-free workspace/project/artifact ownership contracts reuse existing
   project/import/SVD services.** `forgem/core/workspace.py` imports no Qt
   (`test_workspace.py::test_workspace_module_stays_qt_free`). It reuses `Project`, `confined_path`, the breakpoint
   serializer, the SVD parser and the FND-07 builder ownership record
   (`builder.owned_artifacts`). The GUI and `forgem session` both go through it, and
   `find_project` is shared by the GUI and every CLI command.
2. **Versioned persistence with round-trip/session reopen, missing-artifact diagnostics
   and migration tests.** `test_workspace.py` covers these on real files:
   - schema 1 round trip and schema-0 migration without loss;
   - unknown keys carried through, and a newer schema neither read nor overwritten;
   - corrupt and non-UTF-8 files preserved, with `recover=False` leaving them in place;
   - symlinked state folder and file refused, an interrupted write leaves the old file;
   - missing open files, breakpoint files, firmware and SVD reported, and CLI exit codes.

   `test_workspace_ui.py` reopens the production main window and checks restore, the
   diagnostics, skipped saves for unwritable states and once-only save-error reporting.

## Limits

- Local Linux only. The hosted matrix runs on the commit separately.
- Reading `session.json`, checking saved files and the optional SVD parse still happen
  on the GUI thread when a project opens. They are small local reads, recorded in the
  known issues.
- Debug logs, Logic Analyzer captures and RTOS observations are not stored on disk today,
  and CORE-02 does not invent that storage. Workspace layout stays in the application
  settings (`test_ui_production.py`).
- No physical hardware was used.
