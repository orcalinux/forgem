# Current engineering handoff

Last updated: 2 December 2026, end of **Phase 01 — Foundation recovery, safety, CI and persistent
progress**, which is **accepted**: hosted run `46933971980` passed all 7 jobs on `f9c95f1`.
This record and the queue are the source of truth, not conversation memory. Phase 02 needs a new
directive.

## Repository state

- Git and application root: `app/`. Base revision: `0ba6ad286e9943fd97281c20b5774db482c89e44`.
- Phase 01 is on `main` as the implementation `6d618fd` and hosted-CI fixes: `bb2e726`
  (macOS leader watch, CRLF-safe evidence hashes), `f46a3b5` (Windows test fixture) and the
  macOS `killpg` EPERM fix `0cac988` and the Breakpoints panel use-after-free fix `f9c95f1`
  (push authorized on 2 December 2026). The evidence commit after `f9c95f1` changes only
  records and evidence; it is not itself covered by run `46933971980`. Hosted CI evidence for
  a commit is recorded in a separate, later evidence commit, never in the commit it tests.
- Hosted run `46910279417` on `6d618fd` failed: both macOS jobs (CPython on macOS has no
  `os.waitid`, so every simulator session failed) and both Windows jobs (one registry check:
  the CRLF checkout changed raw-byte evidence hashes). Ubuntu 3.10/3.12 and docs passed, and
  the native Windows Job Object test ran without failure. The fix commit adds a kqueue
  `NOTE_EXIT` leader watch (`LeaderWatch` in `forgem/engines/session.py`), hashes evidence with
  CRLF read as LF, and runs the orphan-helper tests on every POSIX system. Logs:
  `.forgem/development/evidence/ci-46910279417/`.
- Hosted run `46918874169` on `bb2e726`: Ubuntu and docs passed; the real registry check now
  passed on Windows, but three task-queue fixture tests failed there (the fixture hashed raw
  CRLF bytes). Both macOS jobs were cancelled before any step ran because no hosted macOS runner
  was acquired (GitHub capacity). The next commit fixes the fixture; TRK-01 is rebound to run
  `phase01-fix2` (targeted, `evidence/phase01-fix2/`). Logs: `evidence/ci-46918874169/`.
- Hosted run `46922313478` on `f46a3b5`: Windows 3.10 and 3.12 passed (963 passed, 89 skipped,
  including the native Job Object helper test), Ubuntu and docs passed. macOS failed 5 tests:
  xnu answers `killpg` with EPERM when every group member is a zombie. The kqueue watch and the
  early-exit/crash helper kills passed natively. The next commit treats EPERM like ESRCH
  (`signal_group` in `session.py`); FND-01/02/03/07 are rebound to run `phase01-fix3`.
  Logs: `evidence/ci-46922313478/`.
- Hosted run `46926713678` on `0cac988`: both macOS jobs passed (1004 passed, 50 skipped; every
  native POSIX orphan-cleanup test ran), as did Ubuntu, Windows 3.10 (Job Object test ran) and
  docs. Windows 3.12 died with an access violation in `tests/test_breakpoints.py`: the Breakpoints
  panel's `itemChanged` handler rebuilt the tree and freed the row still inside `setData`
  (pre-existing since `bd1a857`, reproduced on Linux as SIGSEGV). The next commit defers the row
  rebuild to the next event-loop turn (`forgem/ui/breakpoint_panel.py`) with a child-process
  regression test; local run `phase01-fix4`. Logs: `evidence/ci-46926713678/`.
- **Hosted run `46933971980` on `f9c95f1`: all 7 jobs passed.** Ubuntu 1011 passed/44 skipped,
  macOS 1005/50, Windows 964/91 (both Pythons each), docs 12 passed. Skips are real-engine and
  real-toolchain tests (no Renode, QEMU, Arm GCC or packs on hosted runners) and platform-specific
  tests, listed under `-rs`. FND-02 and USER-08 are VERIFIED, bound to run `ci-46933971980`
  (manifest of the committed blobs). Logs: `evidence/ci-46933971980/`.
- The tested fix tree is bound to its results by the SHA-256 manifest
  `.forgem/development/evidence/phase01-fix1/manifest.json` (33 files, hashed from the staged
  blobs with CRLF read as LF). The first run's manifest (`phase01/manifest.json`) is history.
  A `CURRENT` verification goes stale as soon as one of its listed files changes;
  `scripts/task_queue.py check` reports it.
- Left uncommitted on purpose: the user's `/audit/` exclusion line in `mkdocs.yml` and the
  untracked `docs/audit/` (the dated recovery audit; do not rerun its `finalize_inventory.py`).
  The three audit files the registry cites are committed as verbatim copies under
  `.forgem/development/evidence/audit-20261202/`.

## Phase 01 outcome

| Task | Status | What changed |
|---|---|---|
| FND-01 CMSIS-Pack destinations | VERIFIED (local) | `forgem/packs/cmsis_pack.py`, new `forgem/core/paths.py`, atomic `save_user_devices` in `forgem/core/devices.py` |
| FND-07 Clean and Rebuild | VERIFIED (local) | `forgem/core/builder.py` artifact record, `forgem/cli.py`, GUI Clean on a worker in `forgem/ui/main_window.py` |
| FND-02 Windows import of isolation | VERIFIED (local + hosted) | `forgem/engines/isolate.py` lazy `fcntl`, explicit non-Linux refusal; native Windows 3.10/3.12 in run `46933971980` |
| FND-03 Orphan helper cleanup | VERIFIED (Linux; native macOS/Windows in run `46933971980`) | `forgem/engines/session.py` held leader identity and group cleanup (kqueue on macOS since the fix commit), new `forgem/engines/windows_job.py` |
| TRK-01 Task registry | VERIFIED (re-verified) | `scripts/task_queue.py` validation of dependencies, evidence, verification freshness, requirement, phase and capability maps |
| USER-08 Hosted CI matrix | VERIFIED | Run `46933971980` on `f9c95f1` passed every job; earlier runs `46910279417`, `46918874169`, `46922313478`, `46926713678` failed and each cause was fixed with a regression test |

Registry: 82 tasks, 22 execution phases, `VISION-*` requirement traceability and 25 pinned
Renode capability-to-task mappings. New tasks: FND-01/02/03/07, CORE-02, IDE-02, QEMU-02, SIM-01,
SERIAL-01, TRACE-02, VER-02, HDL-02, EL-02, NET-02, PHY-02, EXT-02, UX-04, SEC-03.

Corrected stale claims (history kept, dated): CI "Verified" in `product-capabilities.md`, USER-08,
the Renode matrix Task column (shifted numbering), the Renode checksum note in
`architecture/REPOSITORY_AUDIT.md`, ADR 0002 (process ownership amendment), threat-model
boundaries 8, 13 and 14 and the "Not covered yet" list, and known issues.

New records: `AGENTS.md`, `docs/development/PRODUCT_VISION.md`, this file, and
`.forgem/development/evidence/phase01/`.

## Test evidence (Debian 13, Python 3.13.5)

| Check | Result | Log |
|---|---|---|
| Hosted run `46933971980` on `f9c95f1` | **All 7 jobs pass** (Ubuntu, macOS, Windows x 3.10/3.12, docs) | `evidence/ci-46933971980/` |
| Breakpoints panel fix: full suite on the exported staged tree | 1055 collected: 1047 passed, 8 skipped, 0 failed, 474.22 s; docs re-run 20 passed; new subprocess test SIGSEGV before the fix, 35 breakpoint tests pass after | `evidence/phase01-fix4/` |
| Hosted run `46926713678` on `0cac988` | macOS, Ubuntu, Windows 3.10 and docs pass; Windows 3.12 access violation (Breakpoints panel) | `evidence/ci-46926713678/` |
| macOS EPERM fix: full suite on the exported staged tree | 1054 collected: 1046 passed, 8 skipped, 0 failed, 459.63 s; docs re-run 20 passed; EPERM emulation 2 failed before the fix, 2 passed after | `evidence/phase01-fix3/` |
| `bb2e726`: full suite on the exported staged tree | 1052 collected: 1044 passed, 8 skipped, 0 failed, 497.70 s | `evidence/phase01-fix1/pytest-commit-tree.txt` |
| `bb2e726`: the 7 docs-site skips re-run with the site built | 20 passed | `evidence/phase01-fix1/pytest-commit-tree-docs.txt` |
| `bb2e726`: strict docs, UI contracts, task queue, `git diff --cached --check` | Pass | `evidence/phase01-fix1/checks-commit-tree.txt` |
| Windows fixture fix: `test_task_queue` + `test_foundation_safety` on the exported staged tree; CRLF emulation before/after | 99 passed, 1 skipped; emulation 3 failed before, 4 passed after | `evidence/phase01-fix2/pytest-task-queue.txt` |
| Hosted run `46922313478` on `f46a3b5` | Windows and Ubuntu (both Pythons) and docs pass; macOS 5 failed (EPERM from `killpg`) | `evidence/ci-46922313478/` |
| Hosted run `46918874169` on `bb2e726` | Ubuntu and docs pass; Windows 3 fixture failures; macOS no runner acquired | `evidence/ci-46918874169/` |
| Hosted run `46910279417` on `6d618fd` | Ubuntu and docs pass; macOS 9 failed (no `waitid`); Windows 1 failed (CRLF hashes) | `evidence/ci-46910279417/` |
| `6d618fd`: full suite on the exported commit tree (`git checkout-index`, no `docs/audit/`) | 1047 collected: 1039 passed, 8 skipped, 0 failed, 485.21 s | `evidence/phase01/pytest-commit-tree.txt` |
| `6d618fd`: the 7 docs-site skips re-run with the offline site built in that tree | 20 passed | `evidence/phase01/pytest-commit-tree-docs.txt` |
| Full suite in the working tree before the final validator edit | 1046 collected: 1045 passed, 1 skipped, 0 failed | `evidence/phase01/pytest-full-worktree-run2.txt` |
| First full run of this phase | 7 failed: six real FreeRTOS Renode/QEMU runs refused a user-linked pack store; one Help icon missing. Both fixed, then re-run above | `evidence/phase01/pytest-full-run1-failed.txt` |
| Real engines (`test_real_simulation`, `test_breakpoints_real`, `test_network_exposure`, `test_real_toolchain`) | 33 passed with Renode 1.17.1, QEMU 9.2.4, Arm GCC 14.2.1, GDB 16.3 | included in the full suite |
| Before the fixes | Foundation regressions failed 53 of 54; corrected orphan reproduction failed 2 (early exit, crash) | `evidence/phase01/before-fix-*.txt` |
| `verify_help.py` under Xvfb | 404 checks, 0 failures | `evidence/phase01/verify-help.txt` |
| Strict docs, UI contracts, `git diff --check`, command reference | Pass (command reference differed only by its generated date); repeated on the exported commit tree | `evidence/phase01/checks.txt`, `evidence/phase01/checks-commit-tree.txt` |
| `python3 scripts/task_queue.py check` | 82 tasks valid; roadmap current | — |

Evidence paths are relative to `.forgem/development/`. **Hosted CI results are recorded only after the run on the pushed commit finishes.** The audit's
952-test result is historical and belongs to `0ba6ad2`.

## Hosted verification

Done. Run `46933971980` on `f9c95f1` passed every job; FND-02 and USER-08 are VERIFIED. A later
commit that touches a verified task's sources or tests makes that verification STALE
(`scripts/task_queue.py check`), and the CI matrix must be green again on the new commit.

## Known limitations

- Hostile same-user filesystem races during pack install or Clean are not defended (SEC-03).
- Output folders outside the project build but are never cleaned automatically; older outputs
  without an artifact record are reported, not deleted.
- Hosted runners have no Renode, QEMU or Arm GCC: real-engine evidence is local (Debian 13).
- Native Windows ran the pack path validation, isolation and Job Object tests in run
  `46933971980`; POSIX-only tests skip there.
- The macOS kqueue leader watch, `killpg` EPERM handling and every POSIX orphan-cleanup test
  passed natively in runs `46926713678` and `46933971980`.
- The original master engineering directive is not in the repository; `PRODUCT_VISION.md` is a
  reconciliation of it, not a verbatim recovery (requirements-traceability limitation).
- The IDE debug session keeps its own `QProcess` lifecycle and waits with a blocking
  `waitForFinished` on the GUI thread (`forgem/ui/debug_session.py:362`).

## Next task

Highest-priority unblocked work: **ENG-01**, engine adapter framework and unified
session lifecycle (Phase 02), starting with moving `ui/debug_session.py` onto `SimulationSession` and
removing the GUI-thread wait. Run `python3 scripts/task_queue.py next 02` to see Phase 02 in order.
ENG-01's dependencies (FND-01/02/03/07) are all VERIFIED. No user decision is pending; Phase 02
starts only with a new directive.
