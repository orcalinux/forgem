# Phase 02B hosted acceptance

Recorded 3 December 2026 (America/New_York; workflow timestamps are UTC on
4 December). Implementation commit:
`5e0e7be1adc550f83757c01a0c1350fb7aaf69da`, pushed fast-forward to origin/main.

Workflow: https://github.com/orcalinux/forgem/actions/runs/47234565722

All seven configured jobs succeeded on that exact implementation commit.
`jobs.json` records the commit, run, job IDs and actual summaries. The logs retain
the complete `-rs` skip lists and each job's commands. Runner home/work paths
are sanitized; no local account paths are included.

| Job | Passed | Failed | Skipped | Collected |
|---|---:|---:|---:|---:|
| Ubuntu / Python 3.10 | 1098 | 0 | 46 | 1144 |
| Ubuntu / Python 3.12 | 1098 | 0 | 46 | 1144 |
| macOS / Python 3.10 | 1092 | 0 | 52 | 1144 |
| macOS / Python 3.12 | 1092 | 0 | 52 | 1144 |
| Windows / Python 3.10 | 1019 | 0 | 125 | 1144 |
| Windows / Python 3.12 | 1019 | 0 | 125 | 1144 |
| Offline docs / Python 3.13 | 12 | 0 | 0 | 12 |

## Coverage and limitations

The six matrix jobs run the complete collected suite, CLI display-independent
startup and UI architecture checks. The docs job builds MkDocs strictly and runs
offline resource/WebEngine tests. No separate security-scanner job is configured;
green CI does not establish a vulnerability or dependency audit.

All **42 contract tests, six capability GUI/CLI tests and nine GDB controller
tests** ran and passed in each matrix job. This follows from full collection,
zero failures and no skip/xfail at these paths; the new test modules have no
platform skip markers. These are mocked providers, widget tests and Python fake
GDB processes, not execution of Renode, QEMU or physical probes on hosted runners.

All 29 DebugSession lifecycle cases ran on native Ubuntu and macOS. All 29
**still skip on native Windows** because their fixtures use POSIX shell wrappers.
Native Windows lifecycle acceptance remains outstanding under ENG-01. Other
POSIX-only process tests remain skipped on Windows; the native Windows Job
Object helper test is not skipped and passed. No broader Windows debugger
cleanup claim is made.

Skip reasons and counts were compared by source file and reason against
`ci-47068830505`. There are **no new skips** on any platform. Both Windows jobs
have two fewer skips: `test_gdb_controller.py` no longer depends on POSIX wrappers.
Unavailable real engines, Arm GCC and CMSIS packs account for hosted integration
skips; read the logs for the full list.

Local real-engine evidence remains `../phase02b/`: 1144 collected, 1143 passed,
zero failed, one native-Windows-only skip; final focused run 122 passed.
Fifteen real-simulation, fourteen real-toolchain, one real-breakpoint and five
network-exposure cases passed locally; the exposure cases include fake servers
and refusal checks. Renode/QEMU repeated sessions, typed variables, memory and
live reads passed. UART output was checked on Renode; no new QEMU vendor-UART or
physical hardware claim is made. Local versions were re-queried and retained in
`local-tool-versions.txt`.

## Identity and evidence

`manifest.json` binds 316 committed source/test/resource blobs, with CRLF read
as LF, to the tested implementation SHA. Logs and summaries have raw artifact
hashes. The original Phase 02B working-tree manifest remains intact: 45 source/
test hashes and 35 artifact hashes. Earlier failed local runs remain in that
bundle; the reset-refusal regression failed before its fix.

The acceptance-record commit is subsequent documentation/registry evidence.
It does not claim that it was tested by this earlier run. Any CI on that
subsequent commit has a separate run ID; source or acceptance changes require
new matching-revision verification. No test, assertion, matrix entry or safety
guarantee was disabled for acceptance.

USER-08 verification is CURRENT on this run. **ENG-01 stays IMPLEMENTING**.
Remaining scope: async health, installed-version negotiation, external GDB
attach, non-blocking sampler stop, abrupt-owner-death supervision and portable
Windows lifecycle fixtures. Session artifacts belong to CORE-02. The original
master directive remains missing; PRODUCT_VISION.md is the requirements authority.
No Phase 02C work is authorized by this acceptance.

After updating the acceptance records: queue validation, UI contracts, strict
documentation build and diff checks pass. The queue and offline Help suites
passed together: **36 passed, zero failed, zero skipped** in 44.47 s.
Command: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider tests/test_task_queue.py tests/test_docs_site.py tests/test_docs_controls.py`.
See `record-checks.txt`. No implementation source or test changed after `5e0e7be`.
