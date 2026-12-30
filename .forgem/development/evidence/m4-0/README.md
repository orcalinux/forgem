# Phase 04 M4.0 local verification (EVT-01 design and repository record)

## Status

- **Scope.** M4.0 is a design and specification milestone for EVT-01. No production event code was written. No dependency was added, and no engine was installed.
- **Base.** The base is `3d5b742`, which equals `origin/main`. Nothing was staged, committed or pushed.
- **Evidence type.** This is local verification only. There is no hosted run and no `verification_runs` entry, because nothing here is a VERIFIED claim.
- **One source line changed.** `forgem/docs_site.py` gained two `PAGE_ICONS` entries for the two new published pages. `tests/test_gutter_graphs.py` requires them; M3.0 hosted run `49163270940` failed without them.
  - That change made the CURRENT verifications of USER-08, DEV-01 and CMD-01 stale (their sources include `forgem/docs_site.py`).
  - They are marked `STALE` with a dated note, following the M3.x precedent.

## Checks

| Check | Result |
|---|---|
| `python3 scripts/task_queue.py check` after `render` | 82 tasks valid; roadmap current (`task_queue.txt`) |
| `python3 scripts/check_ui_contracts.py` | No unreviewed patterns; module inventory complete (`ui-contracts.txt`) |
| `mkdocs build --strict` (`.venv-docs`, temporary output directory) | Built with no warnings (`mkdocs-strict.txt`) |
| `tests/test_task_queue.py`, `test_docs_site.py`, `test_docs_controls.py`, `test_gutter_graphs.py`, `test_architecture.py`, `test_commands.py` | 73 passed (`pytest-docs.txt`) |
| `git diff --check`, plus a trailing-whitespace and tab scan of the new files | Clean |
| Search for the old nav label "0011 Session records (proposed)" in tests, scripts and docs | No dependency found |

- **Not run:** the full regression suite, real-engine tests and hosted CI. Only documentation, the registry and two icon-map lines changed.
- **Logs:** temporary paths are shown as `$TMP` and the checkout as `$APP`.

## Base checkpoint: hosted run `52614001023`

Read through the GitHub API. The sanitized list is `hosted-52614001023-jobs.json`.

- The run is `CI` on push, head `3d5b742b1ec659f95d5c221c2301e882f69742a3`. Its final conclusion is success on attempt 2, with all eight jobs succeeding.
- **Attempt 1:** the `macos-latest · Python 3.12` job was **cancelled**. Its annotation reads: "The job was not acquired by Runner of type hosted even after multiple attempts". This was a capacity failure, and no step ran.
- **Attempt 2:** only that job re-ran, and it passed. The other seven jobs keep their attempt-1 start and finish times, so they were carried over.
- **Annotations:** the Node.js 20 deprecation warnings name `actions/checkout@v4` and `actions/setup-python@v5`. On the real-engine job they also name `actions/cache@v4`. REL-01 in the maintenance proposal addresses this.
- **Evidence commit:** by owner decision there is no evidence-only commit for this run. It is recorded in `docs/development/CURRENT_HANDOFF.md` and in this M4.0 evidence only.

## QA-01 planning check

- `ARM.CMSIS-FreeRTOS.11.3.3.pack` was downloaded from the GitHub release and from keil.com, each into its own fresh temporary directory.
- Both copies are 6,308,618 bytes with SHA-256 `edba5e0d13aa3bd2550a739d90fa9ddfe15128c05a98b45545f95466c6a58d7b`, matching GitHub's release metadata (`cmsis-freertos-hash.txt`).
- Nothing was extracted or installed.

## What M4.0 recorded

- `docs/development/phase-04-specification.md` (new): the audit, architecture, schema, clocks, streaming, storage and benchmark plan, query and replay, security, EVT-AC1 to EVT-AC33, milestones, risks and owner decisions D1 to D5.
- `docs/development/phase-04-maintenance.md` (new): REL-01 and QA-01 proposals, planning only.
- `docs/decisions/0003-event-model.md`: revised, still **Proposed**.
- `.forgem/development/tasks.json`: EVT-01 moved from DISCOVERED to **DESIGNED**, with 33 proposed criteria marked "NOT yet owner-approved" and empty evidence. USER-08, DEV-01 and CMD-01 verifications are marked `STALE`.
- Regenerated `docs/development/MASTER_ROADMAP.md`.
- Updated `docs/development/CURRENT_HANDOFF.md`, `docs/development/index.md`, `docs/decisions/index.md`, `docs/security/THREAT_MODEL.md` ("Not covered yet") and `forgem/docs_site.py` (two icons).
- `mkdocs.yml`: two navigation entries, and the label "0011 Session records (proposed)" corrected to "0011 Session records" (ADR 0011 is Accepted). The owner's `/audit/` line is unchanged.
- `SOURCES.md` (this folder): the official-source research record.

## Limits of this evidence

- **Proposals only.** The acceptance criteria and performance targets are proposed. They come from `PRODUCT_VISION.md` and the owner's recovered requirements supplement, which is a recovered summary and not original directive text.
- **No benchmark ran.** Every number in specification §6 is a target, not a measurement.
- **Ecosystem facts are from search results.** No integration is claimed; access results are listed in `SOURCES.md`.
- **Not claimed:** no hardware result, no native Windows or macOS engine result, and no Windows recording.
