# CORE-02 hosted acceptance (workspace state and session artifacts)

GitHub Actions run `48896889658` tested commit
`b89b7b27589b07434f9f33a0657c44ad842e73b7`, tree
`729a6cff7d314a5e660baf28a1431d11482813f3`
(`feat(core): shared versioned workspace state and session artifacts (CORE-02)`).
That commit holds the CORE-02 implementation and its local evidence in
`core-02/`.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48896889658

| Runner | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,367 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,360 | 0 | 58 |
| Windows | 3.10 and 3.12, each | 1,314 | 0 | 104 |
| Strict docs and WebEngine | 3.13 | 12 | 0 | 0 |

All seven jobs passed. Every test job also ran `forgem --help` without a
display and the UI architecture contracts. `jobs.json` is the run metadata; the
job logs are excerpts from the skip summary to the result line, with runner
paths replaced by `<work>`, `<home>` and `<tmp>`.

## Skips

Each job's skip list equals the list in run `48873547777` (the CMD-01
acceptance run) when line numbers are ignored. No `tests/test_workspace.py` or
`tests/test_workspace_ui.py` case skipped on any job. Each OS/Python job passed
exactly 34 more tests than run `48873547777`: the 33 new workspace cases and
`tests/test_tool_manager.py::test_opening_tool_manager_looks_up_the_package_manager_off_the_gui_thread`.

## CORE-02 acceptance review

| # | Criterion | Hosted evidence | Holds |
|---|---|---|---|
| 1 | Qt-free workspace/project/artifact ownership contracts reuse existing project/import/SVD services | `forgem/core/workspace.py` is covered by `tests/test_architecture.py::test_only_the_ui_package_uses_qt` and the layer tests on all six jobs; artifact ownership reuses the FND-07 record (`owned_artifacts`) and `find_project` is shared by the CLI and GUI (`tests/test_workspace.py`, `tests/test_build.py`) | Yes |
| 2 | Versioned persistence with round-trip/session reopen, missing-artifact diagnostics and migration tests | Schema-1 round-trip, schema-0 migration, corrupt/newer-schema refusal, confinement, atomic writes, missing-file and missing-artifact diagnostics and `forgem session` in `tests/test_workspace.py`; GUI save/restore through the core service in `tests/test_workspace_ui.py` (offscreen), all six jobs, no skips | Yes |

CORE-02 is VERIFIED on this run.

## Limits

- Hosted runners have no real simulation engines, GNU Arm tools or probes. The
  `forgem session` runs on built projects and the full suite with docs built are
  local Linux evidence (`core-02/`).
- Reading `session.json`, checking saved files and the optional SVD parse still
  happen on the GUI thread when a project opens (known issues).
- No physical hardware was used. Debug logs, captures and RTOS observations
  are not persisted today; CORE-02 does not add them.
- The acceptance was derived without the original directive, which is
  unavailable.
