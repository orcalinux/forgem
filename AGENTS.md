# ForgeM agent recovery

The Git/application root is this directory. Follow `CLAUDE.md`; it holds the
authoritative engineering and Cobalt UI contracts. Do not duplicate those rules.

Before work:

1. Read `CLAUDE.md`, `docs/development/CURRENT_HANDOFF.md`, and the relevant ADRs.
2. Inspect `git status --short`, `git rev-parse HEAD`, and `git diff --stat`.
   Preserve all unrelated edits and untracked audit evidence.
3. Read `.forgem/development/tasks.json` and `scripts/task_queue.py`.
   Run `python3 scripts/task_queue.py check` and `python3 scripts/task_queue.py next`.
4. Inspect the selected task's acceptance evidence and its verification freshness.
   Read `docs/audit/CHECKPOINT.md` for the historical recovery audit when it is present;
   that folder is a local, uncommitted working copy and is absent from a fresh clone. The
   registry's audit evidence is committed under `.forgem/development/evidence/audit-20261202/`.
5. Resume the highest-priority unblocked task within the user's authorized phase.

Use `.venv/bin/python` for tests and `.venv-docs/bin/python` for documentation.
Use private temporary resources/configuration for cleanup, process and GUI checks.
Before ending, update the same queue, evidence, capability/known-issue records
and current handoff; regenerate the roadmap and validate it.

The queue is authoritative. The dated audit and older production-readiness log are
historical evidence. Conversation summaries never establish implementation or acceptance.
Do not commit/push, install optional engines, or perform hardware operations without
authorization for that action. Phase 01 ends at its tested checkpoint; Phase 02
requires a new directive.
