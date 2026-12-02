# Release readiness

Run every row before tagging a release, from `app/`, and record the date and result here. A row is only
green when its command passed on the commit being released.

## Automated

| Check | Command | Last result |
|---|---|---|
| Test suite, Python 3.13 | `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` | See the latest entry below |
| Test suite, Python 3.10 | same with a 3.10 virtual environment | See the latest entry below |
| UI contract check | `.venv/bin/python scripts/check_ui_contracts.py` | See the latest entry below |
| Strict documentation build | `scripts/build-docs.sh` | See the latest entry below |
| Help Center offline check | `.venv/bin/python scripts/verify_help.py` | See the latest entry below |
| Window presentation (no flash) | `.venv/bin/python scripts/verify_render_stability.py` | See the latest entry below |
| Command reference is current | `.venv/bin/python scripts/gen_commands_doc.py` produces no diff | See the latest entry below |
| Debian package builds | `scripts/build-deb.sh` | See the latest entry below |
| Package installs and runs in clean containers | `scripts/test-deb.sh` (Debian 13, Ubuntu 26.04) | See the latest entry below |
| CI on Ubuntu, macOS, Windows | GitHub Actions `ci.yml` | Checked on GitHub after push |

## Manual

- Launch the installed package from the desktop menu; the M logo shows in the launcher and title bar.
- Open every menu with the mouse and with the keyboard; hover and focus are visible.
- Open Preferences, change one setting per category, Cancel, reopen: nothing changed.
- Open the Tool Manager and the Simulator Manager; every row's action matches its state.
- Start the FreeRTOS example in the simulator; hit a breakpoint, step, read Locals, Watch and RTOS Tasks.
- Open Help (F1) with the network off; search finds "breakpoint".

## Needs hardware (not verifiable here)

- Flashing through OpenOCD and pyOCD on an ST-LINK and a CMSIS-DAP probe.
- Hardware breakpoint and watchpoint resource exhaustion on a real Cortex-M core.
- Live Logic Analyzer and RTOS graph rates over a real probe.

## Log

| Date | Commit | Result |
|---|---|---|
| 2026-12-02 | `0cac988` hosted CI | GitHub run `46926713678`: both macOS jobs passed (1004 passed, 50 skipped; every native POSIX orphan-cleanup test ran), as did Ubuntu 3.10 and 3.12 (1010 passed, 44 skipped), Windows 3.10 (963 passed, 91 skipped, including the native Job Object test) and offline docs (12 passed). Windows 3.12 died with an access violation in `tests/test_breakpoints.py::test_panel_checkbox_and_gutter_use_the_same_logical_owner`: the Breakpoints panel's `itemChanged` handler rebuilt the tree and freed the row whose `setData` was still on the stack. Pre-existing since `bd1a857`; reproduced on Linux as SIGSEGV with a second `itemChanged` listener. Fix: rebuild rows on the next event-loop turn while inside that signal; regression test runs the scenario in a child process. Local run `phase01-fix4` on the staged fix: 1055 collected, 1047 passed, 8 skipped, 0 failed; docs rerun 20 passed |
| 2026-12-02 | `f46a3b5` hosted CI | GitHub run `46922313478`: both Windows jobs passed (963 passed, 89 skipped each, including the native Windows Job Object helper test), as did Ubuntu 3.10 and 3.12 (1008 passed, 44 skipped) and offline docs (12 passed). Both macOS jobs failed 5 tests: macOS answers `killpg` with EPERM when every member of the group is a zombie (xnu `killpg1` returns EPERM when it signalled nobody), and the session only tolerated ESRCH. The kqueue leader watch and the helper kills for early exit and crash passed natively. Fix: EPERM from the group signal means nothing is left to signal; a Linux test that emulates the macOS rule from `/proc` fails before the fix and passes after. Logs: `.forgem/development/evidence/ci-46922313478/` |
| 2026-12-02 | `bb2e726` hosted CI | GitHub run `46918874169`: Ubuntu 3.10 and 3.12 (1008 passed, 44 skipped each) and offline docs (12 passed) succeeded. Both Windows jobs failed 3 task-queue fixture tests: the fixture hashed raw bytes while Windows writes CRLF (the real registry check passed). Both macOS jobs were cancelled before any step ran: "The job was not acquired by Runner of type hosted even after multiple attempts" (GitHub macOS capacity). The fixture now hashes with the validator's `content_digest`; a Linux CRLF emulation reproduces the 3 failures before the fix and passes after. Logs: `.forgem/development/evidence/ci-46918874169/` |
| 2026-12-02 | `6d618fd` hosted CI | GitHub run `46910279417`: Ubuntu 3.10 and 3.12 (1003 passed, 44 skipped each) and offline docs (12 passed) succeeded. Both macOS jobs failed 9 tests: CPython on macOS has no `os.waitid`, so `SimulationSession.alive()` raised. Both Windows jobs failed only `test_registry_is_valid_and_roadmap_is_current`: the CRLF checkout changed raw-byte evidence hashes. The native Windows Job Object test ran on both Windows jobs without failure. Fixes: a kqueue `NOTE_EXIT` leader watch for macOS (still fail-closed where neither mechanism exists) and line-ending-normalized evidence hashes. Logs: `.forgem/development/evidence/ci-46910279417/` |
| 2026-12-02 | Phase 01, uncommitted on `0ba6ad2` | Not a release candidate: hosted CI has not run on this working tree. Python 3.13 full suite: 1045 passed, 1 skipped (native Windows Job Object test), 0 failed in 567.77 s. An earlier run of the same phase failed 7 tests (six real FreeRTOS Renode/QEMU runs refused a linked pack store, one Help icon missing); both were fixed before the passing run. Real Renode 1.17.1 / QEMU 9.2.4 / Arm GCC 14.2.1 suites: 33 passed. Strict documentation build, UI contract check, `verify_help.py` (404 checks, 0 failures), task-queue check and `git diff --check` pass. Evidence: `.forgem/development/evidence/phase01/` |
| 2026-12-02 | `c0def53` and README refresh | Inspected repeated hosted failures: both Windows jobs failed the same tool-ownership assertion; Linux, macOS and documentation jobs passed when runners completed. Replaced the mixed-separator prefix comparison with normalized path containment. The new trailing-separator/boundary regression failed before the fix; all 31 Tool Manager tests now pass locally. Full hosted matrix is pending. Refreshed README screenshots with actual production renders, including real GDB/Renode observations. Per-ref CI concurrency cancels superseded runs; every test and matrix entry stays enabled. Run `46857067179` also showed a Windows-only test bug: the workspace-trust folder test hard-coded `/` while the prompt correctly lists native paths. Expected paths are now built with `os.path.join`; the 62 trust and Tool Manager tests pass locally |
| 2026-12-02 | `2db0b1e` hosted CI | GitHub run `46860065323`: all 7 jobs succeeded (Ubuntu, macOS, Windows × Python 3.10/3.12, offline docs). 873–904 tests passed per OS job; 41–72 skipped because the hosted runners have no Renode, QEMU or Arm GCC. Real-engine evidence still comes from local runs |
| 2026-12-02 | SEC-02 + Renode checksum (after `2db0b1e`) | Python 3.13 full suite: 952 passed, 0 skipped in 539.55 s. Real Renode 1.17.1 in a private network namespace: GDB and Monitor listen on 127.0.0.1 only and are refused from LAN/Docker addresses; GDB, live Monitor sampling (GUI debug-live, 199 samples) and `forgem check --simulate` work through the relay. The real 1.17.1 archive matched the pinned SHA-256, installed and ran. Strict docs build passed. Not run: a system that forbids unprivileged user namespaces |
| 2026-12-02 | workspace on `e42477d` | Python 3.13 full suite: 940 passed in 577.68 s. After four additional security regression cases and final trust/checker changes: 116 affected tests passed in 18.37 s. Strict docs, UI contracts and the 62-task registry pass. Help DOM/render verification: 404 checks, no failures, lost replies or renderer terminations. Tab lifecycle rendered at 1440×900 in dark/light; trust dialog rendered in both themes. Real Renode and QEMU listener tests pass, confirming the open Renode exposure issue (SEC-02). No package, Python 3.10, physical-hardware, Wayland or real high-DPI recheck in this batch |
| 2026-12-01 | uncommitted on `bd1a857` | Python 3.13: 810 passed, exit 0. Python 3.10: 810 passed, exit 0 (both suites run at the same time, which also proves they no longer share a QEMU port). UI contract check and strict documentation build pass. `verify_help.py` on this machine: 404 checks, 0 failures. `build-deb.sh` passes. `test-deb.sh debian:13`: install, Lintian, desktop file, CLI, GCC build, About, settings, context Help, upgrade and purge (user data kept) pass; its offline Help check failed. Cause, proven in a Debian 13 container: Qt WebEngine 6.8.2's renderer (Chromium) crashed intermittently under heavy CPU load (`CrashedTerminationStatus`, exit code 5), the load failed and the page's JavaScript never answered. Not shared memory: `/dev/shm` peaked at about 2 MB of 64 MB. Fixes: Help reveals the page from a Qt timer, and reloads the page by itself after a renderer crash (at most twice). With the rebuilt package, under load: 9 offline Help runs, 3 renderer crashes, all recovered; 8 runs passed 404/404, and 1 failed on a light-theme screenshot reported loaded with no width (see [known issues](known-issues.md)). A full `test-deb.sh debian:13` re-run with these fixes: not run. `test-deb.sh ubuntu:26.04`: not verified, because `archive.ubuntu.com` was unreachable from the test machine (a network failure, not a package defect). CI: not run |
