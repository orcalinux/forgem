# Release readiness

Run every row before tagging a release, from `app/`, and record the date and result here. A row is only
green when its command passed on the commit being released.

M4.1 was accepted on `c9b9971`, run `52757385220` (8/8). The evidence revision
`07d7a33` failed the external QEMU attach test in run `52761580185` (7/8 after
a runner-capacity retry). The regression investigation reproduced a premature
attach pause and corrected the synchronization. The correction `38f7e94`
passed all eight hosted jobs in run `52772176040` after a macOS runner-capacity
retry. The pinned Ubuntu job passed 97 tests with six FreeRTOS skips. The original
failure and local before/after MI evidence are retained under
`.forgem/development/evidence/m4-1/attach-regression/`; the hosted acceptance is
recorded under `.forgem/development/evidence/ci-52772176040/`. This does not
establish native Windows/macOS engines, physical hardware or a package release.

M4.2's entry run `52778968564` on `bdc12e7` passed all eight jobs after only the
two cancelled macOS jobs were retried. Its local changes are uncommitted and
not yet hosted-accepted. The original pinned Linux regression passed 1,855 tests
with three environmental skips on the 13-file source/test hash inventory.
The 20 producer tests, including exact binary import and malformed-input
coverage, passed. See `.forgem/development/evidence/m4-2/README.md` for the
local review and limitations; affected source bindings remain STALE. No release or
M4.3 authorization follows from this local checkpoint.

The next owner-authorized M4.2 hardening snapshot passed 1,872 tests with
three environmental skips on pinned local Linux. Its 19 changed source/test
hashes, budget model and separate review evidence are recorded under
`.forgem/development/evidence/m4-2/acceptance/`. Hosted acceptance and
task-specific freshness restoration are still pending. A paired real simulator
benchmark then revealed a pre-existing Monitor reconnect failure, reproduced
on both sampler implementations and corrected in the shared client. The
final 21-file snapshot passed 1,874 tests with three environmental skips,
with nine separate official-reader/golden/capture tests passing using
already installed system pyelftools. All 21 source/test digests match;
the original 1,872-pass result remains separate evidence. The 3,149-case
Checker parity, budget stress, direct reset, export-worker, UI contracts,
strict docs and 404-check Help rendering gates passed. Local acceptance
does not establish hosted, native non-Linux engine, or hardware verification.

The implementation revision `9c06359` passed six of eight hosted jobs
in run `52988880686`. Both Windows interpreters failed the identical new
retention stress test's ten-second join assertion. The original evidence is
in `.forgem/development/evidence/ci-52988880686/`. A deterministic regression
reproduced an unnecessary wait when the observation clock did not advance
during a completed round; the correction uses high-resolution elapsed
duration for pacing and reports the actual observation-clock resolution.
The unchanged 3,000-round workload and timeout pass locally; the corrected
full suite passed 1,875 with three environmental skips. Hosted re-verification
of the correction is still required.

Phase 02C correction `5441643` passed all seven hosted jobs in run
`48669715436`. The portable fixture revision `349fb47` passed all seven jobs in
run `48675407640`, including all 29 lifecycle cases on Linux, macOS and both
Windows interpreters. External attach, with the guardian test and registry
corrections, passed all seven jobs on `3f4d406` in run `48695776940` after
a same-revision docs rerun. Direct MI checks passed all seven jobs on `9241c54`
in run `48701688000`. USER-08 is CURRENT for that implementation scope.
Probe coverage includes native Windows process-tree cleanup. Guardian-owned
POSIX probes and asynchronous tool discovery passed all seven jobs on `7945fe5`
in run `48764656408` (the first run of `e81ec63`, `48760386346`, failed on test
timing proxies and is retained). ENG-01 is VERIFIED on that run.
The CMD-01 command catalog passed all seven jobs on `80557e3` in run
`48873547777` (its implementation `2c1792f` failed both macOS jobs in run
`48867476560` on platform-native shortcut text; retained). CMD-01 is VERIFIED,
and ENG-01, FND-07 and USER-08 are CURRENT on that run.
CORE-02 workspace state and session artifacts passed all seven jobs on
`b89b7b2` in run `48896889658`. CORE-02 is VERIFIED, and ENG-01, CMD-01, FND-07
and USER-08 are CURRENT on that run.
The CORE-02 evidence commit `e750437` passed all seven jobs on attempt 2 of
run `48900019756`. Its first attempt failed a Windows 3.12 timing assertion.
The regression now measures the same intervals with `perf_counter()` and
retains its thresholds. DEV-01 passed all seven jobs on `60b3d1f` in run
`48904745194`. DEV-01, CORE-02, ENG-01, CMD-01, FND-07 and USER-08 are CURRENT
on that run.
The DEV-01 evidence commit `60babf7` failed the macOS Python 3.10 job of run
`48907182112`. A health-model test observed 20 timer ticks while the delayed
probe was pending, one fewer than required. The revised fixture controls the
probe's release and retains the responsiveness limits. The failed log is
preserved under `.forgem/development/evidence/ci-48907182112/`.
The correction `2ccdf34` passed all seven jobs in run `48909220472`, with
totals and skip inventories equal to run `48904745194`. DEV-01, CORE-02,
ENG-01, CMD-01, FND-07 and USER-08 are CURRENT on that run.
No package or physical-hardware release acceptance was performed in this phase.

## Automated

| Check | Command | Last result |
|---|---|---|
| 2026-12-14 | M3.6 final-acceptance record `40b213a` (hosted, evidence only) | Run `49254674570` attempt 1 failed: GitHub acquired no hosted runner for macOS Python 3.10, so the job was cancelled before any step ran. Attempt 2 re-ran only that job, and it passed 1,637 with 82 skipped. All eight jobs passed with the same counts as `49251023736`. The acceptance run stays `49251023736`. Recorded 29 December 2026 in `.forgem/development/evidence/ci-49254674570/`. |
| 2026-12-14 | M3.6 Phase 03 final acceptance on `e193931` (hosted) | Run `49251023736` passed all eight jobs; it includes the CLI pinned-budget refusal test. The record commit `7a81332` passed all eight in run `49247372562`. VS-01 is VERIFIED for Linux engines and POSIX recording; ADR 0011 is Accepted. Windows recording fails closed; native Windows and macOS engines and physical hardware are not verified. See `.forgem/development/evidence/m3-6/README.md` and `ci-49251023736/`. |
| 2026-12-14 | M3.5 on `d20f260` (hosted) | Run `49243788588` passed all eight jobs. Ubuntu 1,648/70, macOS 1,636/82 and Windows 1,510/208 passed/skipped per interpreter. Offline docs passed 12. Pinned Ubuntu engines passed 95, including the four golden tests, with six FreeRTOS skips. DEV-01, CORE-02, USER-08, FND-07, ENG-01, CMD-01 and REN-01 are CURRENT on `d20f260`. See `.forgem/development/evidence/ci-49243788588/README.md` and `POST_RECORD.md`. |
| 2026-12-14 | M3.5 assertions, golden workflows and Session Records (local) | Exported tree `4c3a914` with pinned real engines on Linux: 1,716 passed, 1 skipped (native Windows Job Objects); strict docs, UI contracts and the 82-task registry passed. The first full run on `d4f397e` failed three tests (a stale command count, an M3.4 test that predated always-kept GDB stop locations, the registry before STALE marks); its log is kept. The Q2 GUI test was added afterwards and `test_records_view.py` passed 12 of 12. Hosted acceptance is pending. See `.forgem/development/evidence/m3-5/README.md`. |
| 2026-12-14 | M3.4 Renode trace and peripheral capture on `91617c9` | Run `49235000396` passed all eight jobs. Ubuntu 1,573/66, macOS 1,561/78 and Windows 1,467/172 passed/skipped per interpreter. Offline docs passed 12. Pinned Ubuntu engines passed 91 with six FreeRTOS skips. The first M3.4 run `49228423132` on `d204a15` failed four Windows tests and is kept in `ci-49228423132/`. REN-01 and USER-08 are CURRENT on `91617c9`. See `.forgem/development/evidence/ci-49235000396/README.md` and `POST_RECORD.md`. |
| 2026-12-14 | M3.3c Renode lifecycle on `03fbf82` | Run `49220944541` passed all eight jobs. Ubuntu 1,563/62, macOS 1,551/74 and Windows 1,458/167 passed/skipped per interpreter. Offline docs passed 12. Pinned Ubuntu engines passed 87 with six FreeRTOS skips. The local staged run passed 1,624 with one native Windows Job Object skip. REN-01 is VERIFIED on Linux. See `.forgem/development/evidence/ci-49220944541/README.md` and `POST_RECORD.md`. |
| 2026-12-13 | M3.1 cross-platform correction on `1b4c411` | Run `49175412566` passed seven jobs. Ubuntu 1,503/58, macOS 1,495/66 and Windows 1,413/148 passed/skipped per interpreter. Offline docs passed 12. Local Linux passed 1,560 with one native Windows skip. The hard staging ceiling remains an M3.1 acceptance gate. |
| 2026-12-12 | Health responsiveness fixture correction on `2ccdf34` | Run `48909220472` passed all seven jobs. Ubuntu 1,430/51, macOS 1,423/58 and Windows 1,377/104 passed/skipped per interpreter. Offline docs/WebEngine passed 12. Evidence: `.forgem/development/evidence/ci-48909220472/README.md`. |
| 2026-12-11 | DEV-01 MCU support levels and board packages on `60b3d1f` | Run `48904745194` passed all seven jobs. Ubuntu 1,430/51, macOS 1,423/58 and Windows 1,377/104 passed/skipped per interpreter. Offline docs/WebEngine passed 12. All 63 DEV-01 cases ran on all six OS/Python jobs. Review: `.forgem/development/evidence/ci-48904745194/README.md`. |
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
| 2026-12-14 | M3.1 QEMU staging ceiling and M3.3b Monitor close fix on `526cbe3` | Hosted run `49214437288` passed all eight jobs. The pinned Ubuntu engine lane passed 84 tests with six FreeRTOS skips. Both Windows jobs passed the unchanged event-loop timing bound, and the earlier intermittent failure remains open. See `.forgem/development/evidence/ci-49214437288/`. |
| 2026-12-11 | CORE-02 workspace state and session artifacts on `b89b7b2` | Run `48896889658` passed all seven jobs. Ubuntu 1,367/51, macOS 1,360/58 and Windows 1,314/104 passed/skipped per interpreter; offline docs/WebEngine passed 12. Skip inventories match run `48873547777`; all 33 workspace cases and the Tool Manager off-thread case ran on every OS/Python job. Review: `.forgem/development/evidence/ci-48896889658/README.md`. |
| 2026-12-11 | CMD-01 command catalog on `80557e3` (implementation `2c1792f`) | Run `48873547777` passed all seven jobs. Ubuntu 1,333/51, macOS 1,326/58 and Windows 1,280/104 passed/skipped per interpreter; offline docs/WebEngine passed 12. Skip inventories match run `48764656408`; all 26 new CMD-01 cases ran on every OS/Python job. Run `48867476560` on `2c1792f` failed both macOS jobs on the generated reference's native shortcut text; retained. Run `48768691936` on `289a5e8` had both macOS jobs cancelled for lack of a hosted runner; not counted. Review: `.forgem/development/evidence/ci-48873547777/README.md`. |
| 2026-12-11 | Discovery ownership on `7945fe5` (production change `e81ec63`) | Run `48764656408` passed all seven jobs. Ubuntu 1,307/51, macOS 1,300/58 and Windows 1,254/104 passed/skipped per interpreter; offline docs/WebEngine passed 12. Skip inventories match run `48701688000`. Run `48760386346` on `e81ec63` failed 4 of 7 jobs on one test's timing proxies; retained. ENG-01 VERIFIED: `.forgem/development/evidence/ci-48764656408/eng-01-review.md`. |
| 2026-12-10 | Direct MI capability checks on `9241c54` | Run `48701688000` passed all seven jobs. Ubuntu 1,294/51, macOS 1,287/58 and Windows 1,241/104 passed/skipped per interpreter. Offline docs/WebEngine passed 12. All 15 new cases and all 29 portable lifecycle cases ran on each OS/Python combination. Local Linux: 1,344 passed and one native-Windows-only skip. Exact logs and ENG-01 review under `.forgem/development/evidence/ci-48701688000/`. |
| 2026-12-10 | External GDB attach working tree on `74cd69f` | Local Linux: focused 229 passed; a real external QEMU was attached twice and kept running; real Renode/QEMU/GDB 16 passed. Full suite: 1,329 collected, 1,321 passed, 0 failed, 8 skipped. Seven need the built offline site and passed after building it; one requires native Windows Job Objects. Strict docs, UI contracts, 404 Help checks and the registry check passed. Evidence under `.forgem/development/evidence/external-attach/`. |
| 2026-12-10 | External GDB attach hosted acceptance `3f4d406` | Run `48695776940`: all six native Python jobs passed on attempt 1. Strict docs built, and one WebEngine navigation assertion failed. The same-revision rerun of that job passed all 12 cases. Ubuntu 1,279/51, macOS 1,272/58, Windows 1,226/104 passed/skipped per Python interpreter. Earlier failure logs are retained under `ci-48691269090/`, `ci-48693603944/` and `ci-48695776940/`. |
| 2026-12-10 | Evidence-only commit `74cd69f` | Hosted run `48688275196` on `74cd69f`: 7/7 successful. Documentation and records only. The implementation acceptance remains run `48685056768` on `5fb9320`. |
| 2026-12-10 | Sampler stop `ef77adc` and owner-death supervision `5fb9320` | Hosted run `48685056768` on `5fb9320`: 7/7 successful. Ubuntu 1,251 passed/50 skipped, macOS 1,244/57, Windows 1,199/102 per interpreter, and 12 passing offline docs/WebEngine cases. `test_owner_death.py` and `test_live_stop.py` ran on every native job. Logs and hashes under `.forgem/development/evidence/ci-48685056768/`. Local combined tree: 1,300 passed, 1 native-Windows-only skip. |
| 2026-12-10 | Debugger lifecycle fixtures `349fb47` | Hosted run `48675407640`: Ubuntu 1,232 passed/50 skipped, macOS 1,226/56, Windows 1,181/101 per interpreter, and 12 passing offline docs/WebEngine cases. All 29 lifecycle cases ran with zero lifecycle skips on each test runner. Logs and hashes under `.forgem/development/evidence/ci-48675407640/`. |
| 2026-12-10 | Debugger lifecycle fixture working tree on `0c9ea3b` | All 29 formerly Windows-skipped cases pass on Linux using Python subprocess fixtures, real Qt processes and actual server/helper cleanup. Final focused run: 233 collected, 232 passed, zero failed, one native-Windows-only skip. Real Renode, QEMU and GDB cases ran. Pending native Windows/macOS verification for the fixture changes. Logs, per-case audit and hashes under `.forgem/development/evidence/debug-lifecycle-portability/`. |
| 2026-12-10 | Phase 02C evidence `0c9ea3b` | Hosted run `48672499403` independently passed all seven jobs, with the same pass/skip counts as the correction. Both Windows jobs used the original lifecycle fixtures with 29 skips. |
| 2026-12-10 | Phase 02C `5441643` | Hosted run `48669715436`: 7/7 successful. Ubuntu 1,232 passed/50 skipped, macOS 1,226/56, Windows 1,152/130 per Python 3.10 and 3.12, plus 12 passing offline docs tests. Full local run of the staged tree: 1,281 passed/1 native-Windows-only skip. Earlier run `48666912231` exposed two platform-specific assumptions in test fixtures, both corrected. Exact-revision logs under `.forgem/development/evidence/ci-48669715436/`. |
| 2026-12-09 | Phase 02C uncommitted working tree on `139ef9d` | Full local run: 1277 collected, **1276 passed, 0 failed, 1 skipped** (native Windows Job Object test), 590.22 s; an earlier run with 3 failures was fixed and its log retained. Real-engine suites: 69 passed, 0 skipped. Help DOM: 404 checks, 0 failures. Strict docs, UI contracts, queue check and `git diff --check` pass. Local Linux only. No hosted CI (commit/push not authorized); USER-08 hosted verification STALE; ENG-01 IMPLEMENTING. Evidence: `phase02c/` under `.forgem/development/evidence/`. |
| 2026-12-03 | Phase 02B acceptance on `5e0e7be` | Run `47234565722`: all 7 jobs pass. Ubuntu Python 3.10/3.12: 1098 passed/46 skipped each; macOS: 1092/52 each; Windows: 1019/125 each; docs: 12 passed. Zero failures, no new skips. All 48 capability and nine GDB tests passed natively per matrix job; Windows still skips all 29 lifecycle tests. Local reviewed tree: 1144 collected, 1143 passed, one Windows-only skip; final focused run: 122 passed. Reset-refusal regression failed before the fix. Logs/hashes: `phase02b/` and `ci-47234565722/` under `.forgem/development/evidence/`. USER-08 CURRENT; ENG-01 IMPLEMENTING. Evidence recorded in a subsequent commit. |
| 2026-12-03 | Phase 02B working tree on `168e4c6` (historical implementation checkpoint) | 1143 collected: **1142 passed, 0 failed, 1 skipped**, 634.89 s. Only skip: native Windows Job Object test on Linux. Focused final review: 57 passed (47 new capability tests, 9 portable GDB controller cases, semantic icon check). Existing real Renode/QEMU, GCC/GDB, breakpoint and exposure suites passed; physical probes unverified. Help DOM: 404 checks, zero failures; frame stability: dark 1215/light 1218 frames, zero failures. Strict docs, UI contracts and queue checks pass; source manifest and failed attempts retained under `.forgem/development/evidence/phase02b/`. ENG-01 remains IMPLEMENTING; no commit/push or hosted Phase 02B acceptance at that checkpoint |
| 2026-12-03 | `cf37235` hosted CI | GitHub run `47068830505`: **all 7 jobs passed** on the Phase 02A implementation commit. Ubuntu 3.10 and 3.12: 1047 passed, 46 skipped; macOS 3.10 and 3.12: 1041 passed, 52 skipped; Windows 3.10 and 3.12: 966 passed, 127 skipped; offline docs: 12 passed. Skips are the real-engine and real-toolchain tests and platform-specific tests, listed under `-rs` in `.forgem/development/evidence/ci-47068830505/`. Natively: all 29 DebugSession lifecycle tests on Ubuntu and macOS (skipped on Windows: POSIX fake tools); Job Object test on Windows. Real-engine evidence: local run `phase02a` (1085 passed, 8 skipped) on byte-identical sources. Phase 02A accepted as a milestone; ENG-01 stays IMPLEMENTING |
| 2026-12-02 | `f9c95f1` hosted CI | GitHub run `46933971980`: **all 7 jobs passed** on one commit. Ubuntu 3.10 and 3.12: 1011 passed, 44 skipped; macOS 3.10 and 3.12: 1005 passed, 50 skipped; Windows 3.10 and 3.12: 964 passed, 91 skipped; offline docs: 12 passed. Skips are the real-engine and real-toolchain tests (no Renode, QEMU, Arm GCC or CMSIS packs on hosted runners) and platform-specific tests, listed under `-rs` in `.forgem/development/evidence/ci-46933971980/`. Natively: the Windows Job Object helper test, isolation import/refusal and loopback-plan tests and CMSIS-Pack tests on Windows; the kqueue leader watch, `killpg` EPERM handling and every POSIX orphan-cleanup test on macOS; the new Breakpoints panel regression test on all six test jobs. Phase 01 accepted (FND-02, USER-08 VERIFIED) |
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
