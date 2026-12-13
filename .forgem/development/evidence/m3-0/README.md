# Phase 03 M3.0 local verification (design and repository record)

M3.0 is a documentation and registry milestone. No application source, test, workflow or
script changed, and nothing was committed or pushed. The base is `a92ed61` (equal to
`origin/main`). This is local verification only: there is no hosted run and no
`verification_runs` entry, because nothing here is a VERIFIED claim.

| Check | Result |
|---|---|
| `python3 scripts/task_queue.py check` | 82 tasks valid; roadmap current (`task_queue.txt`) |
| `mkdocs build --strict` into a temporary directory | Built without warnings (`mkdocs-strict.txt`) |
| `tests/test_docs_site.py`, `tests/test_docs_controls.py`, `tests/test_architecture.py`, `tests/test_commands.py` | 38 passed (`pytest-docs.txt`) |
| `git diff --check` | Clean; the two new files were also checked for trailing whitespace and tabs |

Not run: the full regression suite, UI contracts, real-engine tests and hosted CI, because no
code changed. Temporary paths in the logs are replaced by `$TMP`.

## What M3.0 recorded

- `docs/development/phase-03-specification.md` and `docs/decisions/0011-session-records.md`
  (Proposed). Their exact content is the committed blob. The hashes from the first local run
  (specification `a1c87568…e92147`, ADR `1a879c4a…5b9927`) were superseded when the owner's
  acceptance edits (hybrid configuration, single finalization definition, terminology) were
  applied before the commit; the checks below were re-run on the edited files.
- `.forgem/development/tasks.json`: VS-01 DISCOVERED to DESIGNED with 24 proposed, owner-approved
  criteria and a new dependency on REN-01; REN-01 stays IMPLEMENTED and gains R1 to R7.
- `docs/development/MASTER_ROADMAP.md` (regenerated), `docs/development/CURRENT_HANDOFF.md`,
  `docs/development/known-issues.md`, `docs/decisions/index.md`, `docs/development/index.md`,
  `mkdocs.yml` (two navigation entries).

## Limits of this evidence

- The criteria are proposed and owner-approved, derived from `PRODUCT_VISION.md`; they are not
  original directive text.
- Unverified design claims: Windows handle-relative confinement (including that a junction
  cannot be set on a non-empty directory), `TMPDIR` behaviour on macOS and Windows, QEMU UART
  byte-exactness through a guest, and the Renode and QEMU source line references (read from local
  checkouts, links not opened).
- No hardware, and no native Windows or macOS real-engine result, is claimed.

## Hosted result for the committed checkpoint (added after the run finished)

The M3.0 commit `37676d38506c0aa1f15d5c204021b62901227459` was pushed and hosted run
`49163270940` ran on that exact SHA. Conclusion: **failure**. Offline documentation and rendering
passed; all six test jobs (ubuntu, macOS and Windows on Python 3.10 and 3.12) failed on one test,
`tests/test_gutter_graphs.py::test_every_published_help_page_has_a_semantic_locally_bundled_icon`,
because the two new navigation pages (`development/phase-03-specification`,
`decisions/0011-session-records`) had no `PAGE_ICONS` entry in `forgem/docs_site.py`. The local
M3.0 gate above ran only the documentation tests and did not include that test. The original
assertion and per-job totals are kept in `hosted-49163270940-failure.txt`.

The correction (two icon entries, no test change) is a separate commit; its hosted run is
recorded in `docs/development/CURRENT_HANDOFF.md`. Run `49163270940` stays a failed run and is
not counted as verification.
