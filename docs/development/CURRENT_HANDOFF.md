# Current engineering handoff

Last updated: 31 December 2026. **Phase 04 / M4.2 local engineering acceptance review.** M4.1
is accepted, including the external attach regression correction. Final evidence revision
`bdc12e7` passed all eight jobs in run `52778968564`, attempt 2 (both macOS jobs initially
cancelled before execution because hosted runner capacity was unavailable).
M4.2 was authorized by that entry gate. Its uncommitted work and verification record are in
`.forgem/development/evidence/m4-2/README.md`. M4.3 is not authorized.

- M4.2 adds sampled event publication, explicit retention and delivery accounting, versioned
  observation export, retained-window RTOS statistics and marks, and bounded read-only imports of
  schema-1 UART, semihosting, ReTrace v5, peripheral and GDB artifacts. No persistent event store
  or new CLI or GUI timeline exists. Import and recording remain unavailable on unsupported
  Windows confinement configurations.
- EVT-01 remains IMPLEMENTING, ADR 0003 Proposed, and R11 deferred. USER-08, ENG-01, ENG-02,
  REN-01, REN-07 and VS-01 have STALE source bindings because M4.2 changes their bound files.
  Earlier acceptance evidence remains historical; do not restore CURRENT without new evidence.
- The original local M4.2 pinned Linux regression passed **1,855 with three environmental skips**
  (native Windows Job Objects and two optional trace-reader dependency checks).
  All 13 modified/new source and test hashes match the completed run. The original
  initial run, focused failure and final transcript are preserved separately. The pinned
  run demonstrates real Renode Monitor GPIO, QMP and FreeRTOS sampling, plus every
  scoped artifact importer. See the M4.2 evidence record for exact results.
- Owner-authorized hardening adds a shared 384 MiB conservative session retention
  budget, compact windows, faster validated scalar payload handling, direct reset
  and export-worker coverage, Qt teardown fixes and artifact modification/grant
  checks. The new focused run passed 162; the full pinned run passed **1,872**
  with three environmental skips. All 19 changed source/test hashes match its
  snapshot. See `.forgem/development/evidence/m4-2/acceptance/README.md`.
  DEV-01, CORE-02 and FND-07 also have STALE source bindings after the MainWindow
  correction, and TRK-01 after the capability-matrix update. Real transport
  benchmarks also uncovered a prompt-less Renode reconnect on both the accepted
  and hardened samplers. The narrowly scoped shared Monitor correction passed
  72 focused tests and eight repeated real sampler acquisitions. The final
  21-file source/test snapshot passed 1,874 pinned local tests with three
  environmental skips; all source/test hashes match. Nine separate real
  golden/capture tests passed with the existing system pyelftools, including
  both official-reader skips. The final transcript no longer contains the
  previous teardown diagnostics. Budget stress, retained-window and GUI export
  tests passed, as did strict docs, UI contracts, 404 Help rendering checks
  and the registry. The repeated real-transport comparisons show no sustained
  sampler-caused slowdown, but Renode acquisition remains transport-limited
  and variable, and deterministic processing costs remain higher. The local
  gates passed on `9c063596a4fafaf17ff3f70c7f542e7ad6d2af77`; hosted CI
  `52988880686` passed six jobs and exposed the same Windows Python 3.10
  and 3.12 timeout in the new 3,000-round
  aggregate-budget stress test. The coarse-clock pacing reproduction and
  narrow correction are documented in the M4.2 acceptance evidence. The
  unchanged stress workload and timeout, and the new pacing regression,
  passed locally (184 focused tests). Full corrected-source pinned Linux
  regression: 1,875 passed, three environmental skips. The previous
  revision's failed hosted evidence is in `ci-52988880686/`. The correction
  awaits hosted acceptance; M4.3 is not authorized.

- **M4.1 regression follow-up:** evidence revision `07d7a33`, run `52761580185`,
  finished 7/8 after the macOS runner-capacity retry. The real-engine external
  QEMU attach test's `signal-received` was reproduced twice in 20 local runs:
  a GDB stop before connection acknowledgement exposed PAUSED too early,
  permitting Continue before breakpoint installation and frame retrieval.
  The no-load attach startup now waits for those acknowledgements and reports
  frame-query errors without manufacturing a stop. The same local batch passed
  20/20 after the fix. The complete verified Arm archive was then extracted
  privately; exact bundled GCC/GDB batches passed 20/20 before and after, and
  the deterministic regression failed both cases on the old implementation.
  Full corrected suite: 1834 passed, three environmental skips. Original
  failure, MI transcripts and investigation:
  `.forgem/development/evidence/m4-1/attach-regression/`. The corrected
  revision `38f7e94` passed all eight jobs in run `52772176040` after a
  macOS Python 3.12 runner-capacity retry. Ubuntu 1767/70, macOS 1755/82,
  Windows 1628/209 per interpreter (passed/skipped), docs 12 passed,
  pinned Ubuntu engines 97/6. Evidence: `.forgem/development/evidence/ci-52772176040/`.
  ENG-01, ENG-02, REN-07 and USER-08 source bindings were CURRENT at that checkpoint.
  The event core is unchanged; the M4.1 owner acceptance stands.
- **M4.0 gate:** the owner approved the architecture and criteria coverage in principle (D2,
  30 December 2026). The criterion-by-criterion review of EVT-AC1 to EVT-AC33 found no material
  gap. Its clarifications R1–R11 and the per-criterion traceability table are in
  [specification §12](phase-04-specification.md#m40-final-review-m41-gate-30-december-2026).
  R1–R10 are owner-approved (30 December 2026), including the exact R2 thread-safety wording;
  R11 (the W1 index-ratio denominator) is deferred to M4.3. Performance targets stay provisional
  until the M4.3 benchmark.
- **M4.1 code:** `forgem/core/events/` (`model.py`, `clocks.py`, `streams.py`) is Qt-free and
  filesystem-free. It provides five shapes, descriptors, provenance with `represents`, clocks,
  epochs, wraparound, mappings without extrapolation, the ordered merge, session-scoped bounded
  streams, the producer and consumer policies, loss counters and cancellation. The developer
  reference is the "Event model" section of [architecture](architecture.md#event-model).
- **Tests:** `tests/test_events_model.py`, `test_events_clocks.py`, `test_events_streams.py`,
  `test_events_resources.py` and `test_events_architecture.py`, with fixtures in
  `tests/event_fixtures.py`. The resource tests cover buffer ownership, conservative memory
  accounting, memory release, concurrent close, blocked-thread wake-up and re-entrant cancellation.
  The architecture
  checks are in their own file, so CORE-02's CURRENT verification, which pins
  `tests/test_architecture.py`, is untouched.
- **Evidence:** test logs and preliminary in-memory measurements are in
  `.forgem/development/evidence/m4-1/`. These measurements are not the M4.3 storage benchmark.
- **Local validation:** 1,832 passed and three environment skips in 16 min 43 s; the three skips
  are native Windows Job Objects and two absent Renode trace-reader test dependencies. All 116
  event tests passed in 20 consecutive repetitions, the Python 3.10 smoke passed, and UI
  contracts, strict MkDocs, registry validation and `git diff --check` are clean. The full suite
  includes the existing real GCC/GDB, Renode and QEMU regressions on Linux.
- **Registry:** EVT-01 is **IMPLEMENTING**. No task was added (82 tasks), and EVT-01 is not
  VERIFIED. ADR 0003 stays **Proposed**. USER-08, DEV-01 and CMD-01 were restored to CURRENT on
  `ci-52757385220`; the run's source manifest covers their bound files and tests.
- **M4.1 boundaries:** samplers, session records, the CLI, the GUI, CI and dependencies
  were unchanged at that checkpoint. See the M4.2 section above and
  [known issues](known-issues.md) for the current state.
- **Base:** `3d5b742` passed all eight jobs in hosted run `52614001023`. Attempt 2 re-ran only
  the macOS Python 3.12 job after a runner-capacity cancellation. By owner decision there is no
  evidence-only commit for that run.
- **M4.1 hosted acceptance:** run `52757385220` on `c9b9971` passed all eight jobs on attempt 1.
  Ubuntu passed 1,765/70 per interpreter, macOS 1,753/82 and Windows 1,626/209 (passed/skipped);
  docs passed 12 and the pinned Ubuntu engine job passed 95 with six FreeRTOS skips. Evidence is
  `.forgem/development/evidence/ci-52757385220/`. The six portable jobs each added the 116 event
  tests with unchanged skip totals. This is M4.1 acceptance only, not EVT-01 completion.

**M4.2 requirement checklist (see the local evidence record for results):**

1. **Live sampler (`forgem/debug/live.py`):**
   - Count eviction from the 200,000-sample `Trace` ring per signal.
   - Record each round's read window: host-monotonic start and end as integer nanoseconds,
     replacing the single float stamp taken before the sequential reads.
   - Publish through `EventSession` as `sampled` streams with descriptors.
   - Show the eviction count and the retained window in the Logic Analyzer.
2. **RTOS (`RtosSampler`):** give `counts` and `cpu_share()` the same window as the 100,000-entry
   `timeline` ring, or disclose the difference in the UI and docs. Keep the "sampled share" and
   "observed changes" wording, and never use the `rtos.task-switch*` or `rtos.scheduler.*` types
   for sampled data.
3. **Export:** keep the existing CSV byte-compatible, and add a versioned export that carries the
   clock, provenance, observation and retained windows, sample counts and loss.
4. **Importers (read-only, schema-1 records unchanged):**
   - UART bytes and index.
   - Semihosting.
   - ReTrace v5. Item counts must equal `scan_trace`.
   - The Renode 1.17.1 peripheral log, with unparseable lines counted.
   - GDB observations format 1.
   Each importer has caps, confinement, fail-closed handling and kept fuzz corpora (EVT-AC14,
   AC17 and AC28).
5. **Live adapters:** live producers must never block the engine or the raw writer. Their
   source-loss state is `unknown` unless measurable (EVT-AC10 and AC11).
6. **Out of scope for M4.2:** persistence, indexes, queries, CLI commands, the GUI timeline and
   schema 2.

**Phase 03 is complete (M3.6 final acceptance).
VS-01 is VERIFIED** for Linux engines and POSIX recording: `e193931` passed all eight hosted
jobs in run `49251023736` (evidence `.forgem/development/evidence/ci-49251023736/`), and every
VS-01, QEMU and REN-01 criterion is mapped to its evidence in
`.forgem/development/evidence/m3-6/README.md`. **ADR 0011 is Accepted**; ADR 0003 stays
Proposed. Windows recording fails closed; native Windows and macOS engines and physical
hardware are not verified. The GUI known issue "GUI runs do not record yet" is closed (M3.5
added recording with consent). **Next: Phase 04 needs separate owner authorization; nothing in
Phase 03 remains open.**

**Phase 03 closure (29 December 2026).** The M3.6 record commit `40b213a` ran as hosted run
`49254674570`. Attempt 1 failed: GitHub acquired no hosted runner for macOS Python 3.10, so the
job was cancelled before any step ran, and no log exists. Attempt 2 re-ran only that job, and it
passed. The evidence-only record is `.forgem/development/evidence/ci-49254674570/` (registry
run `ci-49254674570`, with its own `POST_RECORD.md`). VS-01 and the other verifications stay
CURRENT on the acceptance run `49251023736`. Open limitations remain in
`docs/development/known-issues.md`.

**M3.5 (assertions, golden workflows and the Session
Records view) passed all eight hosted jobs on `d20f260` in run `49243788588`.** Ubuntu
1,648/70, macOS 1,636/82 and Windows 1,510/208 passed/skipped per interpreter, docs 12 passed,
and the pinned Ubuntu engine job passed 95 (the four `tests/test_real_golden.py` cases included)
with six FreeRTOS skips. Evidence: `.forgem/development/evidence/ci-49243788588/` and the local
record `.forgem/development/evidence/m3-5/`, which keeps the first failed full run on tree
`d4f397e` (a stale command count, an M3.4 test that predated always-kept GDB stop locations,
and the registry before STALE marks). DEV-01, CORE-02, USER-08, FND-07, ENG-01, CMD-01 and
REN-01 are CURRENT on `d20f260`. The golden tests now also assert the recorded ELF SHA-256 and
the allowlisted launch provenance (AC1, QAC2, QAC3). That record commit `7a81332` passed all eight hosted jobs in run `49247372562` (evidence `.forgem/development/evidence/ci-49247372562/`). M3.6 final acceptance followed: the acceptance map is `.forgem/development/evidence/m3-6/README.md`, and the CLI test for the pinned-budget refusal (exit 2 with `--record`, no record with `--no-record`) passed in hosted run `49251023736`.
M3.4 passed all eight hosted jobs on `91617c9` in run `49235000396` after the failed run
`49228423132` on `d204a15` (evidence kept); its record commit `a0ba224` passed run `49238401515`.
M3.3c passed all eight hosted jobs on `03fbf82`. REN-01 is VERIFIED for its Linux
simulator scope.
**Hosted run `49214437288` passed all eight jobs on `526cbe3`**, which holds the M3.1 QEMU
staging ceiling (`ce34941`) and the M3.3b Monitor close fix. The evidence commit `131930d`
also passed all eight jobs in run `49216655058`. M3.3c changes source bindings for
ENG-01, ENG-02, FND-03, FND-07, USER-08, CMD-01,
CORE-02, DEV-01 and REN-07. Their evidence is CURRENT on `03fbf82`.
Earlier, the M3.3b evidence commit `bd6c2ef` **failed 6/8** in hosted run `49208667047` with
two intermittent failures. The Monitor close fix passed both macOS jobs in `49214437288`.
The Windows event-loop stall remains open.
**M3.3b (shared Renode Monitor client) passed all eight
hosted jobs on `cdbce23` in run `49206151076` (section below).** Two earlier runs failed and
are kept as evidence: `49198134722` on `239833e` (one macOS test) and `49204251224` on
`32962e3` (one Windows path-separator guard).
**M3.3a (hosted real-engine CI) passed all eight jobs
on `0aafbc2` in run `49195959181`, including the new pinned Ubuntu real-engine job.
M3.2 is implemented and hosted-verified on `4bfd6dc` in run `49182398308` (7/7 jobs). M3.1
passed the hosted portable regression gate and the QEMU staging ceiling is now hosted-verified
above. Renode retains its documented polled guard.**
M3.0
(design) was accepted by the owner and committed as a design checkpoint; Phase 03
implementation (M3.1 to M3.6) is authorized.
**DEV-01 is VERIFIED** on `60b3d1f`
(tree `9dac3b4`) in hosted run `48904745194`. The test-only correction
`2ccdf34` (tree `1ecec32`) passed all seven jobs in run `48909220472`.
DEV-01, CORE-02, ENG-01, CMD-01, FND-07 and USER-08 are CURRENT on that run.
**CORE-02 is VERIFIED** on `b89b7b2` (tree `729a6cf`) in run `48896889658`.
**CMD-01 is VERIFIED** on `80557e3` (tree `05c29a1`): hosted run `48873547777`
passed all seven jobs, and the evidence commit `031e0c9` passed all seven jobs
in run `48877216567`. **ENG-01 is VERIFIED** (reviewed on `7945fe5`, run
`48764656408`). Phase 02C was accepted on `5441643` (run `48669715436`).
DEV-01 is the last Phase 02 implementation task. Phase 03 is designed (M3.0, below) and its
implementation is authorized milestone by milestone.

## Phase 03 M3.3c Renode lifecycle completion

- **Hosted acceptance.** Run `49220944541` passed all eight jobs on
  `03fbf82645c0339467b0bac4d120b9936ffb7b98`. Per Python version, Ubuntu passed
  1,563 with 62 skipped, macOS passed 1,551 with 74 skipped, and Windows passed
  1,458 with 167 skipped. Offline docs passed 12. The pinned Ubuntu engine job
  passed 87 with six skips for the absent FreeRTOS pack. The job identities, skip
  inventories and independent review are in `.forgem/development/evidence/ci-49220944541/`.
- **R1 and R5.** Real Renode 1.17.1 on Linux ran two concurrent recorded checks with separate
  GDB and Monitor ports, work directories and UART output. The child-only `TMPDIR` contains the
  engine and .NET temporary files and is removed with the owned work directory. Long paths
  use the existing system temp fallback. macOS and Windows containment remain unverified.
- **R2.** Killing the live engine finalized a record with `engine-crashed`, signal 9,
  verdict `fail` and a redacted tail. The recorder keeps fixed event and severity labels.
  `forgem records show` includes these diagnostics.
- **R3.** A fresh private-profile install downloaded the official Renode 1.17.1 archive,
  verified its pinned digest, interrupted before extraction, then reverified and
  unpacked the retained archive on retry. The installed binary reported version 1.17.1.
- **R4 and R6.** The [Renode guide](../user-guide/renode.md) documents managed installs,
  concurrent sessions, crash records, networking limits and the shared Monitor client.
  The client retains its independent M3.3b hosted evidence.
- **R7.** The real-engine regression suite covers REN-07. Its historical verification stays
  in the registry. M3.3c adds the real lifecycle tests to the pinned Ubuntu job.
- **Local validation.** The final staged source passed 1,624 tests with one native Windows Job
  Object skip. All three lifecycle cases passed a separate run with the pinned GCC/GDB bundle.
  Strict docs, UI contracts, the registry and 404 rendered Help checks passed.
- Evidence, including earlier test failures, is under `.forgem/development/evidence/m3-3c/`.
  Simulator evidence is Linux-only. Native Windows/macOS engines and physical boards are
  outside this checkpoint's verification coverage.

## Hosted run 49214437288: M3.1 ceiling and Monitor close fix verified

- **Result.** All eight jobs passed on `526cbe3`:
  - docs: 12 passed;
  - real engines: 84 passed, 6 skipped (FreeRTOS pack);
  - Ubuntu: 1,541 passed, 59 skipped;
  - macOS: 1,533 passed, 67 skipped;
  - Windows: 1,442 passed, 158 skipped.
- **Skips.** The skip inventories match `ci-49206151076`, except that each Windows job has eight
  more skips from the `ce34941` tests: seven because recording fails closed on Windows, and one
  POSIX named-pipe case.
- **Intermittent failures from `49208667047`.** Neither recurred, on either macOS or Windows
  job. For the Windows stall that shows only that it did not recur here; it stays open.
- **Registry.** ENG-01, FND-03, ENG-02, USER-08 and DEV-01 are CURRENT on `ci-49214437288`.
- **Evidence.** `.forgem/development/evidence/ci-49214437288/` (logs, `jobs.json`, manifest and
  `POST_RECORD.md`).

## Hosted run 49208667047: Monitor close fix and an open Windows stall

- **macOS 3.12, `test_closing_from_another_thread_ends_a_waiting_command`.** A Monitor command
  kept waiting after `close()` from another thread, because the blocked `recv()` was not woken
  (inferred, not observed). `RenodeMonitor.execute()` now waits in slices of at most
  `CLOSE_CHECK_S` (0.1 s) and checks for a close between slices (`forgem/debug/renode_monitor.py`).
  The new test, with a socket that never wakes its reader, failed before the fix and passed
  20 repeats after it.
- **Windows 3.12, `test_starting_a_build_waits_for_the_tools_without_blocking`.** A 0.439 s
  event-loop gap against a 0.25 s bound. No product cause was found: locally, `_tools_found`
  took 8-11 ms and the longest garbage collection 35 ms. The bound is unchanged. The module's
  stall assertions now report where the gap fell and which garbage collections overlapped it.
  It stays an open intermittent stall.
- **Evidence.** All eight job logs and a README are in
  `.forgem/development/evidence/m3-3b/failed-49208667047/`; the before and after logs are in
  `.forgem/development/evidence/m3-3b/monitor-close/`.

## Phase 03 M3.1: hard staging ceiling (closes the M3.1 open item)

- **QEMU: hard.** Recorded QEMU runs point `-chardev file` at named pipes (`mkfifo`, mode `0600`)
  in the ForgeM-owned work folder (`forgem/core/recorder.py`, `PIPE_BACKENDS`). The read end is
  opened before the engine starts with `O_NONBLOCK|O_NOFOLLOW` and must be a FIFO owned by this
  user. Nothing is staged on disk. Bytes past the artifact cap are counted as dropped, and at the
  staging ceiling the engine is stopped (`capture-limit`).
- **Renode 1.17.1: polled (documented limitation).** Renode cannot write into a pipe:
  `UartFileBackend` uses `FileMode.CreateNew` on a `SequencedFilePath`, which moves an existing
  file aside (renode-infrastructure `137582ff`, the `v1.17.1` submodule commit). A first attempt
  with a FIFO for Renode failed (0 bytes stored) and is kept. Renode keeps the polled-file guard,
  and its overshoot of at most one 20 ms poll is counted as dropped and never stored.
- **Admission and failures.** `RecordStore.begin` checks the project disk against this
  reservation plus every active record's `project_disk_bytes`; the temp-folder check is gone.
  A poll-thread exception stops the engine and leaves the record interrupted. Recorded runs report
  serial output through `RunRecording.serial_summary()`, and `SimulationSession.serial()` skips
  non-regular files.
- **Local results.** Full suite 1,598 passed, 1 skipped (native Windows Job Objects); real engines
  95 passed, 0 skipped; strict docs build and UI contracts pass. Evidence:
  `.forgem/development/evidence/m3-1/ceiling/`.
- **Registry.** ENG-01, FND-03 and ENG-02 are STALE (bound `forgem/engines/session.py` changed)
  until the hosted run on the implementation commit passes. VS-01 stays IMPLEMENTING.
- **Next.** Hosted verification and evidence commit, then M3.3c (REN-01 R1 to R5 and R7), then
  M3.4.

## Phase 03 M3.3b: shared Renode Monitor client

- **Scope (REN-01 R6).** `forgem/debug/renode_monitor.py` (`RenodeMonitor`, `MonitorError`) is the
  only handler of Renode's Monitor text protocol. It serializes commands behind a lock and
  refuses multi-line, control-character and non-ASCII commands. Every wait is bounded. Start-up
  is ready only once the output ends with a prompt and goes quiet, and `close()` wakes a reader
  blocked on another thread. `forgem/debug/live.py` `RenodeMemory` now uses it, and its own
  parser is gone. It lives in `forgem/debug` because `debug → engines` imports are forbidden.
  Exit criterion: existing Renode and Logic Analyzer tests pass, and there is no second
  text-protocol handler (`tests/test_renode_monitor.py::test_the_monitor_protocol_has_one_handler`).
- **Pinned real-engine Python dependencies (closes the M3.3a open item).** The real-engine job
  installs `requirements-real-engine.txt` with `pip install --require-hashes --only-binary=:all:`,
  then installs ForgeM with `--no-deps`, then runs `pip check`. PySide6 6.12.1 and pytest 9.2.0
  are pinned with all their wheels, and the unpinned `pip --upgrade` is gone. A tampered hash
  fails the install. This was checked locally in a fresh Python 3.13 venv.
- **Two defects found and fixed.** Both have regression tests that fail on the old code
  (`.forgem/development/evidence/m3-3b/README.md`):
  1. Monitor echo matching missed a command when the previous prompt's trailing space arrived in
     a later packet. This was seen with real GDB-attached Renode: the GPIO and RTOS-view tests
     failed, 86 passed and 2 failed. After the fix: 89 passed, 0 skipped, and the two tests passed
     5/5 on repeat.
  2. Hosted run `49198134722` (`239833e`, macOS Python 3.10) failed
     `test_server_that_cannot_be_executed`. The failure showed only "openocd exited with code 127"
     because the engine's last output had not been read when the failure was reported. A failed
     start in `forgem/engines/session.py` now waits up to `EXIT_OUTPUT_GRACE_S` (2 s, previously
     1 s) for that output. The exit watcher still reports at once. A first attempt that also
     delayed the exit watcher broke two disposal tests; it was reverted and its log kept. The
     hosted cause is inferred, not observed. The same run's real-engine job passed on the first
     archive cache hit: no downloads, and SHA-256 checked again before extraction.
- **Hosted verification.** Run `49206151076` on `cdbce23` passed 8/8: real engines 83 passed,
  6 skipped (FreeRTOS pack not installed); Ubuntu 1,532/59, macOS 1,524/67 and Windows 1,441/150
  passed/skipped per job; docs 12. The hash-pinned install ran with `pip check` clean, and the
  archive cache was restored and re-verified. Run `49204251224` on `32962e3` failed both
  Windows jobs on one test, `test_the_monitor_protocol_has_one_handler`: the guard compared
  `/` paths with Windows `\` paths. `cdbce23` compares POSIX forms. Evidence:
  `.forgem/development/evidence/ci-49206151076/`.
- **Registry.** ENG-01, USER-08, FND-03 and ENG-02 are CURRENT again on `ci-49206151076`. ENG-01
  now also binds the Monitor client and its tests. REN-01 stays IMPLEMENTED: R6 is delivered
  and hosted-verified, and R1 to R5 and R7 remain for M3.3c.
- **Next.** The M3.1 hard staging ceiling (done, section above), then M3.3c (REN-01 R1 to R5
  and R7), then M3.4.

## Phase 03 M3.3a: hosted real-engine CI

- **Scope (VS-01 AC12 infrastructure, REN-01 R3 on CI).** `.github/workflows/ci.yml` gains the
  independent job *Ubuntu real engines (pinned)*. It downloads Arm GNU Toolchain 14.2.Rel1
  (bundled GDB 15.2.90.20241130-git), Renode 1.17.1 and xPack QEMU 9.2.4-1. Each archive's
  SHA-256 is pinned in the workflow and checked on every run before a fresh extraction. Only
  archives are cached (`real-engine-archives-v2`). There is no unpinned fallback. The existing
  seven jobs are unchanged.
- **Result.** Run `49195959181` on `0aafbc2` passed 8/8. Real engines: 59 passed and 6
  skipped (`ARM.CMSIS-FreeRTOS` pack not on the runner). Matrix counts and skip inventories
  match M3.2. Evidence: `.forgem/development/evidence/ci-49195959181/`.
- **Failures kept.** Run `49187598821` (`1de4a51`) failed: a stale USER-08 binding on all six
  matrix jobs, and 8 real-engine failures from the Arm ld 2.43.1 RWX LOAD-segment warning.
  Run `49191436261` (`18c134b`) failed one GPIO Logic Analyzer test (a fixed 1.5 s sampling
  wait). Run `49193861236` (`ec8e8cb`) passed but was superseded, because its cache held
  extracted binaries that a cache hit would have run without checking.
- **Fixes.** `forgem/core/diagnostics.py` ignores only the generic ld RWX warning. The GPIO
  test waits adaptively, and its assertions are unchanged. The cache holds archives only.
- **Registry.** USER-08, CORE-02, FND-07 and ENG-01 are CURRENT on `ci-49195959181`. ENG-02
  and REN-07 are CURRENT there through the hosted real-engine job.
- **Open.** The real-engine job installs PySide6 and pytest unpinned. That is fixed in the next
  workflow change (M3.3b). The cache-hit path first runs on the evidence commit's push. One
  local intermittent: `test_external_attach` QEMU, `signal-received` instead of
  `breakpoint-hit`, which passed 5/5 on rerun and in every hosted run. This is hosted simulator
  evidence only: no physical hardware and no native Windows or macOS engines.
- **Next.** M3.3b (shared Renode Monitor client), M3.3c (REN-01 R1 to R7), then the M3.1 hard
  staging ceiling before M3.4.

## Phase 03 M3.1: session record and artifact persistence

- **Hosted result of the M3.0 fix.** Run `49165545745` on `653e3cd` passed all seven jobs.
  M3.1 changes some of the same bound files. The registry still requires current evidence for
  those files.
- **Scope (VS-01, milestone M3.1).** New core modules `forgem/core/fsafe.py` (descriptor-relative,
  `O_NOFOLLOW` filesystem operations), `forgem/core/records.py` (record store, manifests,
  budget lock and reservations, retention, pin, delete, finalize, integrity),
  `forgem/core/uartstore.py` (lossless bytes plus a binary index), `forgem/core/redact.py`
  (launch-metadata allowlist and path masks) and `forgem/core/recorder.py` (turns a simulation
  plan into a recorded run). Changed: `forgem/core/workspace.py` (local recording permissions in
  `.forgem/sessions/local.json`), `forgem/core/project.py` (the target's shared `record`
  requests), `forgem/core/checker.py` and `forgem/engines/registry.py` (a `prepare` hook used only
  for recorded runs), `forgem/engines/session.py` (`kill(reason)`), `forgem/core/simulator.py`
  (QEMU UART and semihosting to files; the xPack QEMU SHA-256 pinned in the repository),
  `forgem/cli.py` (`--record`, `--no-record`, `--capture`, `forgem records ...`),
  `forgem/core/health.py` (`installed_version` moved here so core does not import engine
  adapters; `forgem/engines/providers.py` delegates to it).
- **Verified locally on Linux.** 42 store tests (including a concurrent link-swap adversary
  process), 30 configuration tests and 7 real-engine tests: Renode 1.17.1 and QEMU 9.2.4-1 keep
  0x00 to 0xFF, invalid UTF-8, NUL bytes and repeated patterns byte-exact; output beyond the cap
  is truncated and the dropped bytes counted; no Renode work folder is left; QEMU semihosting is
  a separate artifact and never enters UART or diagnostics.
- **Bugs found and fixed during M3.1.** `platform_problem` looked for `os.replace` in
  `os.supports_dir_fd` (never listed), so Linux refused to record; the fixed 1 MiB manifest
  allowance left negative room under small record caps (an empty truncated UART artifact); ids
  from the same second did not sort by age, so retention could remove a newer record first; a
  `SafeDir` descriptor leaked on delete; `finalize` reopened the record by path after releasing
  it; `core/recorder.py` imported an engine adapter module, which the architecture contract
  (`tests/test_architecture.py`) rejected in the first full-suite run. Original failing logs are
  kept in `.forgem/development/evidence/m3-1/`.
- **Not in M3.1.** The GUI does not record (`CheckWorker` passes `record=False`) until the M3.5
  Sessions view asks for consent. Windows recording is disabled and fails closed. GDB values,
  trace and peripheral logs are reported `unsupported`. No VS-01 criterion is claimed complete.
- **Registry.** VS-01 is IMPLEMENTING. FND-02, FND-03, FND-07, ENG-01, CORE-02, DEV-01,
  CMD-01 and USER-08 have current hosted evidence at `1b4c411`. ENG-02 and REN-07 retain
  real-engine scope using the local full suite at the same revision.
- **Hosted run of the M3.1 commit.** Run `49170669012` on `05dfc6f` **failed**: docs, both
  Ubuntu jobs and macOS 3.10 passed; both Windows jobs failed two UART store tests (the test
  helper opened files without `O_BINARY`, so Windows translated `\n` to `\r\n`); macOS 3.12
  failed the link-swap race precondition (49 of 50 swaps). The correction makes every byte-level
  record open binary (`fsafe.O_BINARY`, also in `SafeDir.create`, `SafeDir.open_regular` and the
  recorder's staging reader) and rebuilds the race adversary so it cannot stall and holds the link
  long enough that dropping `O_NOFOLLOW` is caught. The failed run is kept in
  `.forgem/development/evidence/ci-49170669012/` and is not counted as verification.
- **Correction checkpoint.** Hosted run `49175412566` passed all seven jobs on
  `1b4c4113afb9be8666678c1d7626f6f814acbb01`.
  Local regression: 1,560 passed, one native Windows Job Object test skipped on Linux. The
  focused suite passed 132 tests, including seven real simulator cases.
  See `.forgem/development/evidence/ci-49175412566/` for job outcomes, skip inventories and hashes.
- **Open acceptance item.** Engine-owned staging files can grow between polls. The guard stops
  the engine when it observes the limit, and the recorder enforces the persisted artifact cap.
  The approved hard staging ceiling remains outstanding. M3.2 and M3.3a are independent
  under the specification; M3.4 and later milestones require M3.1 acceptance.
  *Update:* implemented later (QEMU hard, Renode polled with a documented limitation); see
  *Phase 03 M3.1: hard staging ceiling* above.

## Phase 03 M3.2: asynchronous project and session loading

- **Scope (VS-01 AC11, milestone M3.2).** `forgem/ui/health_model.py` gains a Qt-agnostic
  `LatestLoad` worker on the same pattern as Phase 02 discovery (one worker per loader, newest
  request wins, stale replies dropped, safe cancellation). `ToolchainDiscovery` is now a thin
  wrapper over it. The main window loads `.forgem/session.json`, missing-file checks and restored
  editor text through it; the Peripheral view parses SVD files through it; the New Project dialog
  loads the device/board catalog through it and reuses the selected snapshot when creating the
  project. The Tool Manager install-method discovery was already on a worker from CORE-02.
- **Corrections while loading.** Restored editor text and the active tab are preserved even when
  the user types while files load. The saved breakpoints, watch values, memory address and
  visualization are applied only if the user did not change them, and current editor breakpoints
  are merged with the restored set instead of being dropped. Starting a debug session while the
  session is still loading defers the launch until saved breakpoints are applied.
- **Measured responsiveness.** Under a deliberately slow loader the Qt event-loop gap stayed
  below 250 ms: 22.5 ms (workspace restore), 12.0 ms (SVD parsing) and 14.4 ms (New Project
  catalog). Render stability captured 1,226 dark and 1,225 light frames with no failures.
- **Local verification.** Full suite 1,566 passed and one native Windows Job Object test skipped
  in 12:51. The focused async/UI set passed 202 tests. Real Renode 1.17.1 and QEMU 9.2.4-1 GUI
  debug sessions each started, hit the breakpoint, read variables, restarted and cleaned up.
  Strict docs build, UI contracts and the docs/task-registry tests passed. Logs:
  `.forgem/development/evidence/m3-2/`.
- **Hosted acceptance.** Run `49182398308` passed all seven jobs on `4bfd6dc`
  (tree `16e01df`): docs 12, Ubuntu 1,508 passed/58 skipped, macOS 1,500/66,
  Windows 1,418/148 per interpreter. Skip inventories are unchanged in kind from
  `49175412566`. Evidence: `.forgem/development/evidence/ci-49182398308/`.
- **Evidence checkpoint.** Commit `1c55e0a` records the M3.2 hosted/local evidence;
  hosted run `49185162922` passed all seven jobs on that exact revision.
- **Open item.** Project-definition loading and project-tree tooltips still access files on the
  GUI thread, and Qt populates the restored editors, SVD tree and catalog controls on its own
  thread. Both are documented in `known-issues.md`; large-tree population is not yet measured.
- **Registry.** DEV-01, CORE-02, USER-08, FND-07 and ENG-01 are CURRENT again on
  hosted run `49182398308`. VS-01 remains IMPLEMENTING; M3.2 satisfies AC11 only.

## Phase 03 M3.0: design and repository record (design checkpoint)

- **Hosted result of the M3.0 commit.** Run `49163270940` on `37676d3` **failed**: documentation
  passed, and all six test jobs failed one test,
  `test_every_published_help_page_has_a_semantic_locally_bundled_icon`, because the two new
  navigation pages had no `PAGE_ICONS` entry. The M3.0 local gate had run only the documentation
  tests. The failure is kept in `.forgem/development/evidence/m3-0/`. The fix adds the two icon
  entries in `forgem/docs_site.py` (no test change); DEV-01, CMD-01 and USER-08 are STALE until the
  hosted run on the fix is recorded.
- **Scope.** Documentation and registry only. No application source, test, workflow or script
  changed. The base is `a92ed61`. M3.0 proves no Phase 03 functionality; it records the design.
- **Specification.** [Phase 03 specification](phase-03-specification.md) holds the owner
  decisions, the VS-01, QEMU and REN-01 criteria, the M3.0 to M3.6 dependency graph and exit
  criteria, the manifest schema, the lossless UART format, the privacy, filesystem-safety and
  hosted-CI designs and the test matrix. [ADR 0011](../decisions/0011-session-records.md) is
  **Proposed**: no code exists. ADR 0003 is not amended; ADR 0009 is extended, not replaced.
- **Registry.** `VS-01` is DESIGNED (was DISCOVERED), has 24 proposed, owner-approved
  criteria (AC1 to AC14, QAC1 to QAC9, plus a provenance line) and now also depends on
  `REN-01`. `REN-01` stays IMPLEMENTED and gained criteria R1 to R7, none met. No task ID was
  added: M3.0 to M3.6 order the work inside VS-01 and live only in the specification.
- **Provenance.** The VS-01 criteria are derived from `PRODUCT_VISION.md` (workflow 1). They are
  not original directive text; the directive is unavailable and was not reconstructed.
- **Owner decisions applied in M3.0.** Recording is opt-in per project and Off by default, with
  `--record` and `--no-record` overriding it. `forgem records list|show|pin|unpin|delete|finalize|check`
  with confirmation for `delete`. Staging stops at `min(artifact_cap + 16 MiB, 2 × artifact_cap)`.
  QEMU semihosting is a separate, opt-in `semihosting-bytes` artifact. Every recorded Renode run
  uses a ForgeM-owned configuration with the overridden and dropped keys disclosed.
- **Owner decision on configuration (hybrid).** Shared capture *requests* (trace, peripheral logs,
  semihosting, suggested GDB expressions, run limit, assertions) live in the target's `record`
  object in the project file and grant nothing. Local *permissions* (recording switch,
  per-category grants, caps, retention, acknowledged disclosures) live in
  `.forgem/sessions/local.json`, inside the ForgeM-ignored folder and bound to the checkout path
  and a per-user id. `--record`, `--no-record` and `--capture` act for one invocation only.
- **Finalization, one definition.** The record folder is created in place and never renamed;
  engines stage raw output in their ForgeM-owned temp work folder; the recorder copies it into
  the record under the caps; the commit point is the atomic replacement of `manifest.json`.
  Concurrent runs reserve their worst case under `budget.lock`.
- **Terminology.** The owner's wording is "synthetic, deterministic test firmware and evidence".
- **Correction to Revision 3.** Revision 3 said unrecorded runs stage output without a bound.
  The code keeps a bounded 4,000-line in-memory buffer (`SimulationSession`, `max_lines`), decoded
  as text with replacement and merged with stderr. The specification states that.
- **Known issue recorded.** `known-issues.md` lists that `install_qemu` takes its checksum from the
  same release page as the archive. M3.1 pins the value in the repository.
- **Unverified in M3.0.** The Windows handle-relative confinement design (including the claim that
  a junction cannot be set on a non-empty directory), `TMPDIR` behaviour on macOS and Windows,
  QEMU UART byte-exactness through a guest, and the Renode and QEMU source line references
  (read from local checkouts, links not opened).
- **Working-tree notes.** `mkdocs.yml` contains the user's own `/audit/` exclusion and, separately,
  the two navigation entries M3.0 added. A commit of M3.0 must stage only the latter (`git add -p`).
  The untracked `docs/audit/` is untouched.
- **Next.** M3.1 (session records and persistence), then M3.2, M3.3a to M3.3c, M3.4, M3.5 and
  M3.6 in dependency order, one commit and one hosted run each.
- **Evidence.** `.forgem/development/evidence/m3-0/README.md`.

## DEV-01 evidence checkpoint regression

- Evidence commit `60babf7` failed the macOS Python 3.10 job of run `48907182112`.
  The health-model test observed 20 GUI timer ticks during the delayed version
  probe, one fewer than required. The existing request-time and event-loop
  gap checks passed. The original excerpt is at
  `.forgem/development/evidence/ci-48907182112/`.
- The fixture now releases the version probe after the GUI has processed more
  than 20 ticks over at least 0.8 seconds. It still checks the same request
  time and event-loop gap limits and verifies the published health result.
- Correction `2ccdf34` passed all seven jobs in run `48909220472`. That
  includes macOS Python 3.10. Totals match run `48904745194`, and so do skip
  inventories with line numbers ignored. ENG-01, CMD-01 and USER-08 were STALE
  between the two runs and are CURRENT again on run `48909220472`. So are
  DEV-01, CORE-02 and FND-07. Evidence:
  `.forgem/development/evidence/ci-48909220472/`.
- Local verification of the same bound files gave 1,480 passed and one native
  Windows Job Object skip. A 45 ms Qt timer reproduced the old failure (18 ticks),
  and the corrected fixture passed under the same conditions.

## DEV-01 device support and board packages checkpoint

- **Scope.** Directive §11 is unavailable. The two acceptance criteria are kept
  as written and interpreted in ADR 0010 from the existing code.
- **Support levels.** `forgem/engines/device_support.py` computes four aspects
  for any device, each a level and a capability `Fact`: known (`built-in`,
  `cmsis-pack`, `board-package`), build (`generated`, `unsupported`), debug
  (`configured`, `unknown`) and simulation (`peripherals`, `core-only`, `none`).
  It reads no file and starts no tool. Debug `configured` means a target script
  is recorded, never that a probe works.
- **Board packages.** `forgem/core/boards.py` (Qt-free, engine-free) reads
  schema-1 JSON packages from `<config>/boards/`.
  - Data only: OpenOCD scripts from OpenOCD's search path; absolute paths, `..`
    and extra tool arguments are refused.
  - Custom devices never replace a built-in or CMSIS-pack device; duplicates
    keep the first file; every dropped entry is a diagnostic.
  - `install_package` reads the file once (at most 1 MiB) and atomically writes
    the content it checked, confined to the configuration folder.
  - ForgeM ships no board package.
- **Interfaces.** `forgem devices` prints a support summary and `--json` adds
  `source` and `support`. `forgem boards [--json] [--install FILE]` exits
  0/1/2. `forgem new --board NAME` makes `--device` optional. New Project shows a
  Board row when packages are installed and a Support row for the selected part,
  on the shared `WrapLabel`.
- **Known issue.** New Project reads device and board files on the GUI thread
  when it opens, as it read device files before.
- **Discovery timing regression.** The CORE-02 evidence commit `e750437` failed
  one Windows 3.12 test on the first attempt of run `48900019756`. The test
  measured a 0.800-second fixture wait as 0.797 seconds. DEV-01 uses
  `perf_counter()` for interval measurements with the same assertions and
  thresholds. The first attempt's log excerpt and job metadata are preserved.
- **Hosted acceptance.** Run `48904745194` passed all seven jobs. Ubuntu
  passed 1,430 with 51 skipped, macOS 1,423 with 58 skipped, and Windows
  1,377 with 104 skipped, per interpreter. Docs passed 12 tests. All 63
  DEV-01 cases ran on each OS and interpreter. Skip inventories match the
  CORE-02 implementation run.
- **Local verification.** 1,480 passed and one native Windows Job Object test
  skipped. The 58-test real-tool suite passed on Linux. A project created
  from a custom board package built with Arm GCC and ran under QEMU.
- **Evidence.** `.forgem/development/evidence/dev-01/`.
  Hosted evidence is under `.forgem/development/evidence/ci-48904745194/`.

## CORE-02 hosted acceptance

- Run `48896889658` tested `b89b7b27589b07434f9f33a0657c44ad842e73b7` (tree
  `729a6cff7d314a5e660baf28a1431d11482813f3`), the CORE-02 implementation
  commit. Ubuntu 1,367 passed/51 skipped, macOS 1,360/58 and Windows 1,314/104
  per Python 3.10/3.12; docs 12 passed.
- Skip inventories match run `48873547777` when line numbers are ignored. Each
  job passed 34 more tests: the 33 workspace cases and the Tool Manager
  off-thread case. No workspace case skipped on any job.
- The two-criterion review holds: `.forgem/development/evidence/ci-48896889658/README.md`.
- Evidence commit `e750437` passed all seven jobs on attempt 2 of run
  `48900019756`. Attempt 1's Windows timing failure is retained under
  `.forgem/development/evidence/dev-01/`.
- Disclosed limits: session state reads on project open remain on the GUI
  thread; real engines and the documentation-site-built full suite are local
  Linux evidence; no physical hardware.

## CORE-02 workspace state and session artifacts checkpoint

- **Scope.** This consolidates shared services. It is not a project-format
  rewrite: the `.forgem` project format (version 1) is unchanged. ADR 0009
  records the design.
- **Service.** `forgem/core/workspace.py` (Qt-free) owns
  `<project>/.forgem/session.json`:
  - Files are schema 1. Schema-0 files (written before CORE-02) are read without
    loss, and a newer schema is never overwritten.
  - Writes are confined below the project folder, refuse symbolic links and are
    atomic (temporary file, fsync, `os.replace`).
  - Unreadable content is kept as `session.json.corrupt-<time>` and reported.
  - Missing saved files and breakpoint files are reported.
  - `session_artifacts()` lists the target's firmware/map/hex/bin with ownership
    taken from the FND-07 builder record, plus the SVD. It never deletes a file.
- **Interfaces.**
  - The GUI's save and restore now delegate to the workspace service and write
    diagnostics to Output.
  - New read-only command: `forgem session PROJECT [-t] [--json] [--validate-svd]`,
    exit codes 0/1/2. Both the GUI and the CLI use the shared `find_project`.
  - Fixed: a project folder that contained its own `.forgem/` state folder made
    `forgem build <folder>` fail with "contains 2 .forgem files".
  - Builder ownership-record rewrites, including Clean's partial rewrite, are
    now atomic.
- **Tool Manager known issue resolved.** Install-method PATH lookups
  (`package_commands()`) now run on the detection worker, and each row's offer
  updates when the worker answers.
- **Residual known issue.** Reading `session.json`, checking saved files and the
  optional SVD parse still run on the GUI thread when a project opens.
- **Not persisted.** Debug logs, Logic Analyzer captures and RTOS observations
  are not stored on disk today, and CORE-02 does not invent that storage.
- **Evidence.** `.forgem/development/evidence/core-02/`.

## ENG-01 hosted acceptance

- Run `48764656408` tested `7945fe53d833ba21b9c177a8304096864a1eb87d`. Its parent
  `e81ec63` holds the production change. Ubuntu 1,307 passed/51 skipped, macOS
  1,300/58 and Windows 1,254/104 per Python 3.10/3.12; docs 12 passed. The skip
  inventories match run `48701688000`.
- Every OS/Python job ran the 11 asynchronous discovery cases, the owner-death
  cases (including the version-probe kill), all 29 debugger lifecycle cases and
  the MI catalog cases.
- ENG-01, FND-03, FND-07 and USER-08 were CURRENT on this run. FND-03 still is;
  the others are now CURRENT on run `48896889658` (CORE-02).
- Disclosed limits:
  - Real engines were run on local Linux only.
  - There was no physical OpenOCD, pyOCD or J-Link attach and no flashing.
  - Tool Manager did its install-method PATH lookups on the GUI thread; CORE-02
    moved them to the detection worker.
- CMD-01 hosted acceptance is complete (below). `python3 scripts/task_queue.py next 02`
  now lists CORE-02 (P1), then DEV-01.

## CMD-01 command catalog checkpoint

- **Scope.** Directive §29 is unavailable. The acceptance in `tasks.json` was
  derived from the task title, the `PRODUCT_VISION.md` packages/automation row and
  the existing code. ADR 0008 records the design.
- **Catalog.** `forgem/core/commands.py` (Qt-free) names all 13 subcommands
  (`cli.<name>`, summary, Help topic) and maps 13 GUI command IDs to the command
  line that does the same work.
  - `forgem --help` summaries come from the catalog.
  - The palette matches and shows the command line. The detail label reserves
    two lines, so the list does not move.
  - `docs/reference/commands.md` lists both directions, and a test fails when
    it is stale.
- **`forgem doctor`** reports tools, engines, devices and CMSIS packs.
  - Options: `--json`, `--check`, `--refresh` and `--redact`.
  - It shares `toolchain`'s checks, required-tool policy and exit codes 0/3/4,
    and starts nothing.
  - `forgem devices --json` exposes the device database.
- **Bindings.** CMD-01 changed `forgem/cli.py` and `tests/test_health_integration.py`
  after run `48764656408`, so the ENG-01, FND-07 and USER-08 bindings went STALE.
  All three are now CURRENT on run `48873547777`, together with CMD-01.
- **Out of scope.** Running commands by ID from scripts and extension-contributed
  commands belong to EXT-01 and EXT-02.
- **Evidence.** `.forgem/development/evidence/cmd-01/`.
- **First hosted run.** Run `48867476560` on `2c1792f` failed both macOS jobs
  (1,325 passed, 1 failed, 58 skipped each). The other five jobs passed.
  - The failure: `scripts/gen_commands_doc.py` wrote platform-native shortcut
    text (`⇧⌘N` on macOS), so the committed Linux-generated reference did not
    match on macOS.
  - The fix: the generator now writes Qt's portable text, and the page says
    that on macOS Ctrl is ⌘ and Alt is ⌥. The freshness test is unchanged.
  - The failure is retained in `.forgem/development/evidence/ci-48867476560/`.
- **Hosted acceptance.** Run `48873547777` on `80557e3` passed all seven jobs:
  Ubuntu 1,333/51, macOS 1,326/58 and Windows 1,280/104 passed/skipped per
  interpreter, and docs 12 passed.
  - The skip inventories match run `48764656408`.
  - All 22 catalog cases and the 4 new doctor cases ran on every OS/Python job.
  - CMD-01 is VERIFIED. The real `forgem doctor` comparison with installed
    tools is local Linux only.
- **Evidence-commit run.** Run `48768691936` on `289a5e8` passed five jobs.
  GitHub never assigned runners to its two macOS jobs ("not acquired by Runner
  of type hosted"), so they were cancelled without running a step. The run is
  not counted as macOS evidence.

## ENG-01 discovery ownership checkpoint

- **POSIX version probes are now owned by the guardian.** `forgem/core/probe.py`
  runs them through `engines/guardian.guarded_command`, so a tool that hangs
  during `--version` no longer outlives an abruptly killed ForgeM.
  - The new owner-death case failed on the parent and passes now.
  - Overhead is 1.6–19 ms per uncached probe, plus 29 ms for pyOCD, all on
    worker threads.
- **Tool discovery is asynchronous.** `ui/health_model.ToolchainDiscovery` serves
  the main window, start page, Diagnostics and the standalone About window.
  - Until the first answer, the window shows a neutral "Finding tools…" state.
  - Actions that need resolved paths find the tools again off the GUI thread
    and are dropped if the project changes or the window closes.
  - On the parent, construction stalled for 1.13 s and About for 0.82 s with
    slow discovery. Both now keep the event loop ticking.
- **Torn live samples are fixed.** Full run 3 found that, since `ef77adc`, a
  live-sampler stop arriving mid-tick recorded the tick for only some traces.
  `forgem/debug/live.py` now commits each tick as a whole. A deterministic
  regression test reproduces the defect on the old code.
- **Local results.** On the reviewed export, the full suite collected 1,358
  tests: 1,357 passed and 1 skipped (native Windows Job Objects).
  - Real-tool and debugger group: 130 passed.
  - Focused group: 182 passed.
  - Strict docs, 404 Help checks, UI contracts and `git diff --check` passed.
  - Evidence: `.forgem/development/evidence/eng01-discovery-ownership/`.
- **Residual.** The Tool Manager's install offer still looks up `apt-get`,
  `dpkg` and `pkexec` on `PATH` from the GUI thread (known issues).
- **Registry.** FND-03, FND-07 and USER-08 are STALE until a hosted run on the
  implementation commit. ENG-02 is CURRENT for the local scope.
- **Hosted run `48760386346` on `e81ec63` failed 4 of 7 jobs.** Docs, Windows 3.10
  and Ubuntu 3.12 passed. Ubuntu 3.10, Windows 3.12 and both macOS jobs failed
  only the main-window responsiveness test, on a wall-clock proxy (0.45 s and
  0.52 s against 0.4 s) or a tick count (macOS coalesces the 10 ms timer to about
  55 ms). The correction gates every search and asserts that nothing waited for
  it, then bounds event-loop gaps over the whole interval. It still fails on
  parent `29acd21` and passed under full CPU load locally. Production code is
  unchanged. ENG-01 is STALE until a hosted run on the correction.
  Evidence: `.forgem/development/evidence/ci-48760386346/`.

## Direct MI catalog checkpoint

- Debug panels, editor hover, RTOS inspection and the breakpoint manager check
  the current session catalog before submitting MI. Refused requests deliver an
  error on the Qt event loop without reaching GDB. Peripheral writes retain the
  same session and request generation across confirmation and completion.
- `tests/test_mi_catalog.py` covers individual capability restrictions, startup
  breakpoint installation, Run to Cursor, stale replies and peripheral writes
  during a session change. ADRs 0005 and 0006 describe ownership and policy.
- Implementation `9241c54` passed all seven jobs in hosted run `48701688000`.
  Each of Ubuntu, macOS and Windows ran all 15 MI cases and all 29 portable
  debugger lifecycle cases under both Python 3.10 and 3.12. USER-08 and FND-07
  have CURRENT evidence for this scope. No new hosted skips were introduced.
- The local reviewed source tree collected 1,345 tests, with 1,344 passed, zero
  failed and one native-Windows-only skip. The debugger group passed 130 tests,
  including real Renode/QEMU/GDB workflows. Strict docs, UI contracts, 404 Help
  checks and the separate 44-test post-record validation passed.
- `.forgem/development/evidence/mi-catalog/` retains local test evidence and
  dark/light captures. `.forgem/development/evidence/ci-48701688000/` holds
  matching-revision hosted logs, source hashes and the eleven-criterion review.

## External GDB attach checkpoint

- Attach mode (`debug.attach`, `debug.gdb_host`, `debug.attach_load`; Project
  Options › Debug / Flash › GDB server) connects GDB to a server that someone
  else started. ForgeM creates no `SimulationSession` for it. It never starts,
  stops or signals the server and reserves no port. Stop sends
  `-target-disconnect`, then `-gdb-exit`.
- Attach accepts only loopback hosts, because of GDB's File-I/O protocol and
  because the address comes from the project file (threat model boundary 16).
  Reset is offered only for the OpenOCD and pyOCD dialects. Live memory is
  unsupported while attached.
- Fixed in scope: "Debug in simulator" now clears `attach`. A regression test
  fails at `74cd69f` and passes now.
- Test-isolation fix: `tests/conftest.py` resets the process-wide
  `HealthService` around every test. At `74cd69f`, a capability test failed
  when `test_capability_ui_cli.py` ran first. Alphabetical order hid this in
  the full suite. No assertion changed.
- Local evidence: `.forgem/development/evidence/external-attach/`.
  - Focused suites: 229 passed.
  - A real QEMU started outside ForgeM was attached twice. It hit the
    breakpoint and read `g_count` 1 and 2, and it was still running afterwards.
  - Real Renode, QEMU and GDB workflows: 16 passed.
  - Full suite on the commit tree: 1,329 collected, 1,321 passed, 0 failed,
    8 skipped. Seven skips need the built offline site and passed 44/44 once it
    was built; one is the native-Windows Job Object case.
  - Screenshots of both modes in dark and light.
- Hosted run `48695776940` accepted attach plus its corrections on `3f4d406`.
  Both versions of Python passed on each of Ubuntu, macOS and Windows. The docs
  build passed and its WebEngine test passed on the same-SHA retry. The initial
  macOS guardian readiness race and the follow-up stale-registry failure are
  retained under `ci-48691269090/` and `ci-48693603944/`.
- Not verified: no OpenOCD, pyOCD or J-Link server and no physical probe.

## Debugger lifecycle fixture checkpoint

- Fixture implementation `349fb47`. All 29 formerly Windows-skipped lifecycle cases
  use Python subprocess fixtures and native Qt events. The tests retain
  server/helper cleanup, real MI pipes, port identity and Qt responsiveness
  assertions. Only test code and records changed.
- Final focused Linux run: **233 collected, 232 passed, zero failed, one
  skipped** (native Windows Job Objects), including all 29 lifecycle cases and
  real Renode/QEMU/GDB workflows. The per-case audit, logs and hashes are
  under `.forgem/development/evidence/debug-lifecycle-portability/`. The
  separate post-record receipt includes 24 queue tests, the strict docs build,
  404 Help checks and both manifest verification results.
- Hosted run `48675407640` passed all seven jobs on `349fb47`. All 29 cases ran
  on both Windows interpreters, macOS and Linux. Counts and platform skips are
  in `.forgem/development/evidence/ci-48675407640/`. USER-08 is VERIFIED with
  CURRENT evidence for that scoped matrix. ENG-02 retains its local real-engine
  evidence.
- Next: direct MI panel catalog checks, then the ENG-01 acceptance review.
  External GDB attach is described above. Non-blocking sampler stop and abrupt owner-death
  supervision are hosted-accepted in run `48685056768` (see the checkpoint below).
  Session artifacts belong to CORE-02.
- `PRODUCT_VISION.md` remains authoritative while the original master directive
  is unavailable. The user's local `/audit/` navigation exclusion and audit
  directory remain untouched.

## ENG-01 lifecycle reliability checkpoint

- Non-blocking live sampler stop (`fix(analyzer)`): `Sampler.request_stop()` ends
  the run at once and the worker closes the side channel in the background;
  `stop(wait)` keeps the blocking contract only for non-GUI callers. The analyzer
  and RTOS graph expose a `closing` fact while Start stays available, and
  "Debug session ended" wins over the transitional text. Focused 86 passed; full
  local suite **1290 passed, 8 skipped, 0 failed**; real live-memory workflows
  77 passed. Renode 1.17.1 stop click measured 4.1–4.5 ms. Evidence under
  `.forgem/development/evidence/live-sampler-stop/`.
- Abrupt owner-death supervision (`fix(engines)`): a POSIX guardian
  (`forgem/engines/guardian.py`) leads the engine's process group and kills it
  after a bounded grace when ForgeM's pipe closes; a status pipe preserves the
  real engine exit code. The new owner-death tests fail against HEAD and pass
  now (2 passed). Focused suites 210 passed, one native Windows skip; real
  Renode/QEMU/GDB workflows 16 passed. Evidence under
  `.forgem/development/evidence/owner-death/`. Windows keeps the Job Object
  kill-on-close path. The POSIX health probe is not guardian-wrapped.
- Combined tree (both changes on `a12e538`): full local suite 1301 collected,
  **1300 passed, 0 failed, 1 skipped** (native Windows Job Object case), with
  strict docs, UI contracts, Help verification and the registry check passing
  (`owner-death/final-full-run.txt`).
- Both changes (`ef77adc`, `5fb9320`) arrived in one push. Hosted run
  `48685056768` passed all seven jobs on `5fb9320`: Ubuntu 1,251 passed/50
  skipped, macOS 1,244/57, Windows 1,199/102 per interpreter, docs 12 passed.
  `test_owner_death.py` and `test_live_stop.py` ran on every native job; Windows
  exercises the Job Object path. The one new macOS/Windows skip is the Linux
  `/proc` emulation of macOS EPERM. FND-01/02/03/07, USER-08 and ENG-01
  verifications are CURRENT on that run
  (`.forgem/development/evidence/ci-48685056768/`); ENG-02 keeps its local
  real-engine evidence.

## Current Phase 02C checkpoint

- Design: ADR `docs/decisions/0007-engine-health.md`. One shared discovery path
  (`core/toolchain.py`, `core/tools.py`) with this precedence: a path set in Settings (an
  invalid one is reported, never replaced), then ForgeM-managed installs, then absolute
  `PATH` folders (relative or empty entries are skipped). New modules:
  - `core/probe.py`: bounded, cancellable argv-only probes; whole tree killed on timeout or
    cancel; output capped at 64 KiB and control characters stripped.
  - `core/versions.py`: tool-specific parsers; an ambiguous answer means unknown, never a guess.
  - `core/health.py`: `HealthService` with bounded workers and deduplication. The cache is
    keyed by tool, path, negotiation, missing companions and an environment hash. An entry
    is reused only while the executable's identity (real path, mtime, size) is unchanged.
    Soft TTL 300 s, maximum 3600 s, failures 15 s, 64 entries.
  - `engines/health_facts.py`: environment facts in the Phase 02B capability snapshots.
  - `ui/health_model.py`: queued Qt delivery and no emission after close.
- Compatibility policy: "tested" only for releases ForgeM's real tests ran on Linux x86-64
  (Arm GCC 14.2.1, binutils 2.44, GDB 16.3, QEMU 9.2.4, Renode 1.17.1). No minimum or
  maximum version is claimed; other versions are "untested". Runtime negotiation:
  - GDB: `-list-features` and the architectures it knows (ARM missing makes it incompatible).
  - QEMU: `-machine help` filters boards.
  - Unknown or stale health fails closed for engine selection.
- Consumers:
  - Tool Manager, Diagnostics and debug start: no GUI-thread probes. `DebugSession.start`
    refuses an incompatible GDB.
  - CLI: `forgem toolchain --check/--json/--redact` (exits 3 for missing and 4 for
    incompatible or unresponsive required tools); `forgem engines`.
- Defect fixed in scope: the Tool Manager showed GDB `16.3` as `14.2` (Arm toolchain release
  number in the banner); regression test in `tests/test_health_integration.py`.
- Layering: `core/probe.py` may import the ctypes-only `engines/windows_job.py`
  (allowlisted in `tests/test_architecture.py`, explained in ADR 0007).
- Measurements (`.forgem/development/evidence/phase02c/performance.json`, three runs):
  - Tool Manager open: GUI-thread block 0.49–0.51 s before, constructor 0.072–0.075 s after;
    all rows answer after about 0.63 s.
  - First check: 9 tools in about 0.29–0.31 s with 9 probes; a cached repeat about
    0.0003–0.0005 s with 0 probes.
  - Probe delayed by 1 s: worst event-loop gap 0.011 s.
  - 0.5 s timeout: UNRESPONSIVE at 0.507 s, process gone. Cancel: 2–3 ms, result
    discarded, process gone.
- December 9 full local run: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider`:
  **1277 collected, 1276 passed, 0 failed, 1 skipped**, 590.22 s. The only skip is the native
  Windows Job Object test (`tests/test_foundation_safety.py:523`). Log: `phase02c/pytest-full.txt`.
- An earlier full run failed (1273 passed, 3 failed, 1 skipped: Help icon, module inventory and a
  stale-hash gap). All three were fixed; the failed log is kept as
  `phase02c/pytest-full-intermediate-failed.txt`.
- Real-engine suites (Renode, QEMU, GCC/GDB): 69 passed, 0 skipped (`phase02c/pytest-real.txt`).
  Local Linux only; no physical hardware and no native Windows/macOS execution.
- Help DOM verifier: 404 checks, 0 failures. Strict docs build, UI contracts, queue check,
  `next 02` and `git diff --check` all pass (`phase02c/checks.txt`, `docs-build.txt`).
- December 10 acceptance review moved Tool Manager's initial filesystem discovery
  into its worker, corrected its checking labels, and made queued health replies
  generation-safe. Probe cleanup now handles helpers after POSIX leader exit and
  assigns the Windows launcher to its Job Object before allowing it to start a tool.
  The reviewed implementation collected **400 focused tests** on Linux.
  **399 passed, zero failed, one skipped** (native Windows Job Objects).
  The focused run includes real Arm GCC, GDB, Renode and QEMU workflows.
  The original failed post-record log and the completed review runs are under
  `.forgem/development/evidence/phase02c/`.
- Registry (`.forgem/development/tasks.json`):
  - New local run `phase02c` (working tree, manifest-bound).
  - FND-07, TRK-01, ENG-02, REN-07 and the ENG-01 milestone verification are rebound to it
    (CURRENT).
  - USER-08 is VERIFIED with CURRENT evidence from `ci-48669715436`.
  - PKG-01 and REN-01 notes point at the shared health service; no new task IDs.
  - 82 tasks (22 VERIFIED, 2 IMPLEMENTED, 12 IMPLEMENTING, 46 DISCOVERED).
- GitHub reports Phase 02B run `47234565722` on `5e0e7be` and evidence run
  `47237531331` on `eb72529`. Git verifies that `1114373` and `139ef9d` have the
  corresponding identical trees and different commit identities. Full hashes
  and attribution are recorded in `.forgem/development/evidence/phase02c/README.md`.
- Remaining ENG-01 work:
  - external GDB server attach (ForgeM never stops or signals it);
  - catalog checks for direct MI panel operations (`known-issues.md`).

  Session artifacts belong to CORE-02. The original master directive is still absent;
  `PRODUCT_VISION.md` remains authoritative.
- Limitations: real-engine verification is local Linux only. The probe's Job Object
  path passed both native Windows jobs, which still skip 29 debugger lifecycle cases.
  OpenOCD and pyOCD answered version queries only; no probe or board was used. `detect()`
  stays synchronous filesystem work (under 6 ms). The managed simulators'
  `installed_version` still reads synchronously (`known-issues.md`).
- Files changed:
  - Source: `forgem/cli.py`, `forgem/core/{health,probe,versions}.py` (new),
    `forgem/core/{simulator,toolchain,tools}.py`,
    `forgem/engines/{capabilities,debugger,providers,qemu,renode}.py`,
    `forgem/engines/health_facts.py` (new), `forgem/docs_site.py`,
    `forgem/ui/{app,debug_session,diagnostics,main_window,tool_manager}.py`,
    `forgem/ui/health_model.py` (new).
  - Tests: `tests/test_{health,health_integration,probe,versions,discovery_precedence}.py`
    (new, 133 tests), `tests/test_architecture.py`, `tests/test_product_foundation.py`.
  - Docs: ADR 0007 and decision index; `mkdocs.yml` (ADR 0007 nav hunk only); CLI, tools and
    toolchains reference; both capability matrices; known issues; product capabilities;
    release readiness; UI module registry; threat model (boundary 15); `docs/GUIDE.md`.
  - Records: registry and generated roadmap, this handoff, `evidence/phase02c/`.
- Unrelated changes preserved: the user's `/audit/` exclusion in `mkdocs.yml` and the
  untracked `docs/audit/`.
- Hosted run `48666912231` tested `ef0f002` (tree `3f74d3f`). Ubuntu and offline
  docs passed. macOS and Windows each exposed two fixture assertions that assumed
  Linux compatibility labels. The correction tests both labels on every platform
  and injects the home directory using each platform's convention. The original
  failed excerpts are under `.forgem/development/evidence/ci-48666912231/`.
  The exact original implementation tree passed 1,279 of 1,280 local tests with
  one native-Windows-only skip. The local correction suite passed 94 tests.
- Correction run `48669715436`: Ubuntu 1,232 passed/50 skipped, macOS
  1,226/56 and Windows 1,152/130 per Python 3.10 and 3.12, plus 12 passing
  offline docs tests. Corrected staged tree locally: 1,281 passed, one Windows-only
  skip. Logs and source hashes are under `.forgem/development/evidence/ci-48669715436/`.
- Evidence-only commit `0c9ea3b101dbe3307353b277c6c56af3a8daa4fd` (tree
  `5cdc4c3`) passed all seven jobs independently in run `48672499403`,
  with identical per-platform counts. Both Windows jobs still used the older
  lifecycle module, which skipped 29 cases. The local fixture revision requires
  separate hosted evidence.
- At Phase 02C close, the next milestone was the portable DebugSession
  lifecycle fixtures. The fixture checkpoint above records the current status.

## Historical Phase 02B acceptance (granular capability protocols)

- Hosted workflow: https://github.com/orcalinux/forgem/actions/runs/47234565722 .
  Ubuntu 3.10/3.12: **1098 passed, 46 skipped** each; macOS 3.10/3.12:
  **1092 passed, 52 skipped** each; Windows 3.10/3.12: **1019 passed, 125 skipped**
  each; offline docs: **12 passed**. Zero failures. Every matrix job collected 1144.
  All 48 capability and nine GDB tests passed on all six native jobs. All 29
  lifecycle tests passed on Ubuntu/macOS but still skip on Windows.
  No new skips; Windows has two fewer because the GDB fixtures are portable.
  Logs, job IDs and the tested-commit manifest:
  `.forgem/development/evidence/ci-47234565722/` (316 committed blob hashes).
  USER-08 is VERIFIED with CURRENT evidence on this run. Local real-engine
  evidence stays separate; hosted runners lack Renode/QEMU/Arm GCC/CMSIS packs.
  Evidence-only update checks: **36 passed, zero failed, zero skipped** in 44.47 s
  (queue plus offline Help suites); strict docs, UI contracts, queue validation,
  evidence hashes and diff checks pass. See `ci-47234565722/record-checks.txt`.
- Acceptance review fixed reset capability refusal escaping from a Qt action slot.
  The safe regression failed before the fix; the focused capability/lifecycle/GDB
  suite then passed all 86 tests. Execution refusals now explain the reason.
  Reviewed full suite: **1144 collected, 1143 passed, zero failed, one skipped**
  in 604.44 s (`phase02b/pytest-acceptance-full.txt`). The skip requires native
  Windows Job Objects. Earlier counts below are historical.
  Final capability/lifecycle/GDB/queue/offline-Help run: **122 passed, zero failed,
  zero skipped** in 63.22 s (`phase02b/pytest-acceptance-final.txt`).
- ADR 0006: independent identity/discovery/planning, GDB endpoint/reset/live-memory,
  and MI execution/breakpoints/memory/registers/variables/disassembly protocols.
  Immutable catalogs keep engine, adapter, environment, target and session facts
  separate. Unknown facts fail closed; declarations carry no verification claim.
- The existing registry accepts specialized providers; legacy firmware workflows
  retain their order and interface. No competing registry or session owner.
  SimulationSession and Windows Job Object cleanup code is unchanged.
- Renode/QEMU and OpenOCD/pyOCD facades expose existing operations only; pyOCD live
  memory is explicitly unsupported. GDB services use the existing controller.
  Real physical targets remain unverified; no flashing occurred.
- Target Capabilities no longer calls a planner or isolation probe. Unavailable
  reasons are first, with expandable five-fact details and full tooltips.
  Debug actions and CLI consume the same model. Actual dark/light dialog renders
  are under `.forgem/development/evidence/phase02b/ui/`.
- Original implementation full suite: **1143 collected, 1142 passed, 0 failed, 1 skipped**, 634.89 s.
  The only skip is the native Windows Job Object test on Linux.
  Final focused review: **57 passed** (47 capability tests, 9 GDB controller tests,
  1 semantic Help icon test). All 29 lifecycle and 35 tests in the simulation,
  toolchain, real-breakpoint and network-exposure suites passed in the full run;
  network-exposure also contains test-owned server/refusal cases.
  Real engines: Renode 1.17.1, QEMU 9.2.4, GCC 14.2.1, GDB 16.3.
  Host: Debian 13 x86_64, Python 3.13.5, PySide6/Qt 6.12.0.
  UART output is verified on Renode; no new QEMU vendor-UART claim.
- Rendered checks in that full suite: Help DOM 404 checks, zero failures;
  intermediate-frame stability 1215 dark / 1218 light frames, zero failures.
  The first full run failed the new ADR's missing semantic icon (1137 passed,
  1 failed, 1 skipped); fixed, retained as intermediate evidence, then rerun in full.
- Evidence and reproducible capture/manifest scripts:
  `.forgem/development/evidence/phase02b/`. The SHA-256 manifest binds 45 files
  with CRLF read as LF; `changed_files` lists exact modifications/additions and
  `mixed_ownership` identifies the user's MkDocs hunk. FND-07, TRK-01, ENG-02,
  REN-07 and the narrow ENG-01 milestone are CURRENT on local run `phase02b`.
  USER-08 is CURRENT on hosted run `ci-47234565722` with explicitly scoped native
  coverage and Windows lifecycle skips. Existing Phase 01 process ownership code
  is unchanged.
- Unrelated changes preserved: the user's `/audit/` exclusion in `mkdocs.yml` and
  untracked `docs/audit/`. The only new MkDocs edit is ADR 0006 navigation.
- Queue: 82 tasks, no competing registry or new IDs (22 VERIFIED, 2 IMPLEMENTED,
  12 IMPLEMENTING, 46 DISCOVERED). Historical verification freshness stays separate
  from these statuses. Final metadata/docs checks are recorded in the same evidence
  bundle: **44 passed, 0 failed, 0 skipped** after metadata/docs updates
  (24 task-queue tests plus 20 docs/rendering tests, 97.22 s); strict documentation
  rebuilt successfully. No known new regression remains.
- Exact full command: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider`.
  Strict docs: `scripts/build-docs.sh`; contracts: `.venv/bin/python scripts/check_ui_contracts.py`;
  queue: `.venv/bin/python scripts/task_queue.py render`, `check`, `next 02`;
  diff: `git diff --check`. Detailed focused commands and outcomes are in run
  `phase02b` in tasks.json. Metadata/handoff are finalized after execution and
  excluded from the tested-source manifest; queue/docs tests are rerun afterward.
- Stop after Phase 02B acceptance. No Phase 02C work or optional-engine installation.
- Remaining ENG-01: async health/version negotiation, external debugger attach,
  non-blocking live sampler shutdown, abrupt owner-death supervision and portable
  fixtures for the 29 Windows-skipped lifecycle tests. Artifacts remain CORE-02.
  The full original directive is still absent; PRODUCT_VISION.md retains authority.
- Files in the evidence-only update: task registry/generated roadmap, this handoff,
  product capabilities, release readiness, production-readiness notes, known issues,
  and the new hosted evidence bundle. Implementation paths are listed by
  `git show --stat 5e0e7be`; the local manifest records exact source/test contents.
  After the evidence-only push, only the user's MkDocs exclusion and untracked
  audit directory should remain. No other approval is needed for this acceptance;
  a new directive is required before starting Phase 02C.

## Historical Phase 02A acceptance (ENG-01 debug-session lifecycle)

- Base: `8183801`. Implementation commit: `cf372354c97f41752b74f33fa1fec5ca5e9eea5b`
  ("refactor(debug): unify session lifecycle and eliminate GUI-thread waits", 31 files; only the
  ADR 0005 nav hunk of `mkdocs.yml`), pushed `8183801..cf37235` fast-forward to `origin/main`.
  Hosted CI evidence for a commit is recorded in a separate, later evidence commit, never in the
  commit it tests; the evidence commit after `cf37235` is not covered by run `47068830505`.
- Hosted run `47068830505` on `cf37235`
  (<https://github.com/orcalinux/forgem/actions/runs/47068830505>): **all 7 jobs passed**.
  Ubuntu 3.10/3.12: 1047 passed, 46 skipped; macOS 3.10/3.12: 1041 passed, 52 skipped;
  Windows 3.10/3.12: 966 passed, 127 skipped; offline docs: 12 passed. Logs and a committed-blob
  manifest: `.forgem/development/evidence/ci-47068830505/`. Ubuntu and macOS ran all 29
  DebugSession lifecycle tests natively; Windows skips them (POSIX shell-wrapped fake tools) and
  ran only the portable `test_engines.py`/`test_ui.py` cases and the Job Object test. Hosted
  runners have no Renode, QEMU or Arm GCC: real-engine evidence is the local run `phase02a`,
  whose sources are byte-identical to `cf37235`.
- Design: ADR `docs/decisions/0005-debug-session-lifecycle.md` (ADR 0002's GUI-lifecycle note is
  marked superseded). `DebugSession` (`forgem/ui/debug_session.py`) is the single owner: a
  `SessionStateMachine` for the session, a `SimulationSession` for the simulator or probe GDB
  server (Phase 01 process-group/Job Object cleanup applies), and GDB as a `QProcess`.
  Planning and server start run on a worker thread; GDB exit is asynchronous with a 1.5 s kill
  timer; server disposal and thread joins run on a non-daemon worker; results return through
  queued signals. `stop()` returns at once and is idempotent; late events from a finished
  session are ignored. The window close waits asynchronously (up to 20 s) and then abandons.
- `forgem/engines/session.py`: `cancel()`/`cancelled`, `start(require_ready=...)`,
  `dispose(grace=...)`, `CONFIGURING -> STOPPING` (stop while planning is a cancellation).
- Acceptance review (3 December 2026), six concerns:
  - 20 s close timeout: `abandon()` kills GDB and starts the non-daemon cleanup; a child-process
    test exits right after a forced close and the SIGTERM-ignoring server group is still killed.
    Cleanup failure after abandonment now goes to stderr (no window is left to show it).
  - Late worker signals: **defect fixed**. Worker threads emitted through a check-then-emit, and
    the server's output reader (joined for 2 s only) could post after `ended` and `deleteLater`.
    Workers now emit under a lock and stop once the session is *detached* (in `_on_disposed`
    and `abandon()`); the window drops an abandoned session at once. 4 new tests failed before
    the fix (`evidence/phase02a/acceptance-review-before-fix.txt`).
  - GDB and server ordering, repeated stop/cancel/abandon: reviewed, covered by tests
    (abandon twice, then stop: one cleanup thread, no `ended`, group and ports released).
  - FreeRTOS assertion: Consumer (priority 3) preempts Producer (priority 2), so an arbitrary halt
    can see it Ready (woken, PendSV pending) or Running; the CLI check of the same firmware
    already accepted these states. Sleeper stays strictly Suspended. Comment added in the test.
  - Phase 01 guarantees: Phase 01 safety tests pass. Found: the process-liveness helpers in
    `test_debug_lifecycle.py` and `test_engines.py` read only `/proc`, so on macOS they always
    said "gone"; they now use the portable `tests/conftest.py::process_gone` (`ps` off Linux).
    The real-engine debug tests also check system-wide for orphaned engines.
  - Found while checking: a QEMU left on 2 December by an interrupted test run (owner killed).
    Normal paths leak nothing (30 real sessions); an engine outliving a killed ForgeM on
    Linux/macOS is recorded in `known-issues.md`, the threat model and as an ENG-01 acceptance
    line. The leftover test process was terminated.
- Local results on the final tree (manifest `evidence/phase02a/manifest.json`, 28 files): full
  suite 1093 collected, **1085 passed, 0 failed, 8 skipped**, 502.73 s; docs re-run 20 passed
  after `mkdocs build --strict`; UI contracts, registry check and `git diff --check` pass. Earlier
  failing runs are kept: `pytest-full-run1-failed.txt`, `pytest-full-run2-intermediate-failed.txt`.
- GUI responsiveness (`evidence/phase02a/gui-stall-before-after.txt`): longest GUI-thread stall
  2.51 s at `8183801` vs 0.021 s on the final tree; `start()` and `stop()` return at once.
- Registry: ENG-01 stays **IMPLEMENTING**: only its ADR 0005 acceptance line is met
  (verification `phase02a`, GUI-lifecycle scope, hosted coverage noted). ENG-02, REN-07 and
  FND-07 are CURRENT on `phase02a`; FND-03 and USER-08 are rebound to `ci-47068830505`.
- Still open in ENG-01 (acceptance lines): granular optional capability protocols, async health
  checks and version negotiation, attach to an external GDB server, non-blocking live sampler
  stop, engine supervision when ForgeM is killed. Session artifacts belong to CORE-02.
  No physical probe was used.

## Phase 01 record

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

## Historical hosted verification (Phase 01 and Phase 02A)

Done. Run `46933971980` on `f9c95f1` passed every job (Phase 01); run `47068830505` on
`cf37235` passed every job (Phase 02A); FND-02 and USER-08 are VERIFIED. A later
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
- The IDE debug session now runs on the shared lifecycle without GUI-thread waits (Phase 02A:
  real engines on local Linux; lifecycle tests natively on hosted Ubuntu and macOS; not natively
  on Windows). Live sampler stop is non-blocking and an owner-death guardian supervises POSIX
  engine groups (hosted run `48685056768` on all three platforms; real engines local Linux
  only). Attach to an external GDB server is verified locally with a portable
  server and a real QEMU; no physical probe has been used.

## Next task

ENG-01 is VERIFIED (`.forgem/development/evidence/ci-48764656408/eng-01-review.md`),
CMD-01 is VERIFIED (`.forgem/development/evidence/ci-48873547777/README.md`) and
CORE-02 is VERIFIED (`.forgem/development/evidence/ci-48896889658/README.md`).
**DEV-01** is VERIFIED (`.forgem/development/evidence/ci-48904745194/README.md`).
The latest hosted checkpoint is `2ccdf34` in run `48909220472`
(`.forgem/development/evidence/ci-48909220472/README.md`).
`python3 scripts/task_queue.py next 02` has no open task. ARCH-01 retains its
historical STALE evidence binding and the event-model ADR remains proposed.
CORE-02 owns session artifacts.
The earlier ENG-01 review under `ci-48701688000/` is kept as history.
