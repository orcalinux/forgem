# M3.6 Phase 03 final acceptance run

GitHub Actions run `49251023736` passed all eight jobs on commit `e193931914e6d28119ac4434ab5dfc7930181812`,
tree `e1836d626abf74df1d2b6d20a0fcd5e9dc7bb1d6`. The run and job identities are in `run.json` and `jobs.json`.

| Job | Result |
|---|---|
| Ubuntu real engines (pinned) | 95 passed, 6 skipped in 289.96s (0:04:49) |
| windows-latest · Python 3.10 | 1510 passed, 209 skipped in 1037.17s (0:17:17) |
| ubuntu-latest · Python 3.10 | 1649 passed, 70 skipped in 898.49s (0:14:58) |
| macos-latest · Python 3.10 | 1637 passed, 82 skipped in 602.45s (0:10:02) |
| ubuntu-latest · Python 3.12 | 1649 passed, 70 skipped in 730.51s (0:12:10) |
| windows-latest · Python 3.12 | 1510 passed, 209 skipped in 1001.13s (0:16:41) |
| macos-latest · Python 3.12 | 1637 passed, 82 skipped in 749.31s (0:12:29) |
| Offline documentation and rendering | 12 passed in 52.71s |

This commit recorded run `49247372562` and added
`test_pinned_records_over_the_budget_make_record_exit_2_and_no_record_runs`: with pinned
records over the project budget, `forgem check --simulate --record` exits 2 before anything
runs and `--no-record` runs without creating a record (owner decision Q2, VS-01 AC9). The
Ubuntu real-engine job ran the golden, records and capture tests against the pinned Renode
1.17.1, xPack QEMU 9.2.4-1 and Arm GNU Toolchain 14.2.Rel1 with its bundled GDB, after
verifying every pinned archive. The six native OS/Python jobs ran the portable regressions.
Their logs retain each skip and its reason, including the Windows fail-closed recording
cases. The docs job built MkDocs strictly and ran the real WebEngine checks.

This is the hosted run cited by the VS-01 verification and by ADR 0011's Accepted status.
The criterion-by-criterion map is in `../m3-6/README.md`.

Native macOS and Windows engine runs and physical hardware have no coverage here.
Recording fails closed on Windows. The FreeRTOS cases skip in the engine job.

The retained job transcripts contain only the pytest totals and skip reasons, with
runner paths masked. All run data came from test-authored fixtures. The workflow
uploaded no session records.
