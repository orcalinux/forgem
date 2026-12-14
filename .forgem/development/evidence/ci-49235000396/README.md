# M3.4 Renode trace and peripheral capture acceptance

GitHub Actions run `49235000396` passed all eight jobs on commit `91617c91665e4942310bb07e8cf164273e55c445`,
tree `a7f5819bc259e924e03289a0bc0de49513864e92`. The run and job identities are in `run.json` and `jobs.json`.

This is the correction run. The first M3.4 run, `49228423132` on `d204a15`, failed
four Windows tests: the configuration reader used `os.O_NONBLOCK` and opened
without `O_BINARY`, and one test fixture wrote without `O_BINARY`. Its evidence is
kept unchanged in `ci-49228423132/`. Commit `91617c9` corrected the reader and the
fixture without changing any assertion.

| Job | Result |
|---|---|
| Ubuntu real engines (pinned) | 91 passed, 6 skipped in 278.86s (0:04:38) |
| macos-latest · Python 3.10 | 1561 passed, 78 skipped in 508.59s (0:08:28) |
| ubuntu-latest · Python 3.10 | 1573 passed, 66 skipped in 499.18s (0:08:19) |
| Offline documentation and rendering | 12 passed in 54.27s |
| windows-latest · Python 3.12 | 1467 passed, 172 skipped in 1032.79s (0:17:12) |
| windows-latest · Python 3.10 | 1467 passed, 172 skipped in 1092.05s (0:18:12) |
| macos-latest · Python 3.12 | 1561 passed, 78 skipped in 696.72s (0:11:36) |
| ubuntu-latest · Python 3.12 | 1573 passed, 66 skipped in 534.18s (0:08:54) |

The Ubuntu real-engine job used Renode 1.17.1, xPack QEMU 9.2.4-1 and Arm GNU
Toolchain 14.2.Rel1 with its bundled GDB, after verifying every pinned archive. It
ran `tests/test_real_renode_capture.py` with the test-authored GPIO firmware.
The six native OS/Python jobs ran the portable regressions, including
`tests/test_renode_capture.py`. Their logs retain each skip and its reason, including
the Windows fail-closed recording cases. The docs job built MkDocs strictly and ran
the real WebEngine checks.

| Criterion | Evidence |
|---|---|
| AC6 trace capture | `test_raw_trace_and_named_peripheral_log_keep_their_clocks` stores the raw `PCAndOpcode` file, reads it with the release's test-only reader and checks its `instruction-order` clock and completeness. `test_native_trace_that_hits_the_staging_ceiling_is_incomplete` and `test_a_crash_finalizes_without_claiming_a_complete_trace` prove incomplete evidence is never marked complete. |
| AC3 configuration provenance | `tests/test_renode_capture.py` covers owned configuration, safe key preservation, SHA-256 provenance, sensitive-value exclusion and the prelaunch override notice. |
| Peripheral clocks | The real capture test checks the stored lines preserve `virt` and `host` wall-clock fields and labels the artifact `renode-virtual` with the second domain in provenance. |
| Lossless promotion | `test_a_native_line_is_kept_byte_for_byte_and_other_logs_are_filtered` proves matched lines are byte-exact and unrelated log lines are filtered, not stored. |

This verifies Renode capture on Linux. Native macOS and Windows engine runs and
physical hardware have no coverage here. Recording fails closed on Windows. Renode
keeps the polled staging ceiling and the trace reader is test-only.

The retained job transcripts contain only the pytest totals and skip reasons, with
runner paths masked. All run data came from test-authored fixtures. The workflow
uploaded no session records.
