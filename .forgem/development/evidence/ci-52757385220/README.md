# M4.0/M4.1 hosted acceptance run

GitHub Actions run `52757385220` passed all eight jobs on commit
`c9b99717b9fef6743083ff88c3068e1d01492a08`, tree
`d4d94858c0fcb168baadfabfdf67b62ab3dd619c`. The run and job identities are in `run.json`
and `jobs.json`. All jobs passed on attempt 1; no runner-capacity retry was needed.

| Job | Result |
|---|---|
| Ubuntu real engines (pinned) | 95 passed, 6 skipped in 292.96s (0:04:52) |
| ubuntu-latest · Python 3.10 | 1765 passed, 70 skipped in 939.19s (0:15:39) |
| ubuntu-latest · Python 3.12 | 1765 passed, 70 skipped in 537.94s (0:08:57) |
| macos-latest · Python 3.10 | 1753 passed, 82 skipped in 664.67s (0:11:04) |
| macos-latest · Python 3.12 | 1753 passed, 82 skipped in 666.45s (0:11:06) |
| windows-latest · Python 3.10 | 1626 passed, 209 skipped in 848.11s (0:14:08) |
| windows-latest · Python 3.12 | 1626 passed, 209 skipped in 886.52s (0:14:46) |
| Offline documentation and rendering | 12 passed in 54.91s |

The six portable jobs each ran the 116 new event-core tests, including the 12 focused buffer
ownership, memory-accounting and shutdown checks. The increase over Phase 03 run `49251023736`
is 116 passed tests per portable job, with unchanged skip totals. The docs job built MkDocs
strictly and ran the real WebEngine checks. The pinned Ubuntu engine job ran the existing Renode
1.17.1, xPack QEMU 9.2.4-1, Arm GCC and bundled GDB regressions after verifying the pinned
archives. These are regression results: no engine uses the event core yet.

`manifest.json` records 421 source, test and documentation blobs at the tested commit. It covers
every source and test bound to USER-08, DEV-01 and CMD-01, whose verification state can therefore
return to CURRENT. EVT-01 stays IMPLEMENTING and ADR 0003 stays Proposed: M4.2 through M4.5 are
not implemented.

Only sanitized pytest summaries and skip reasons are retained here. Raw runner logs stayed local.
All run data came from test-authored, deterministic fixtures; no user-project session records or
UART, GDB, trace or peripheral data were uploaded. The workflow generated no release artifact.

Native Windows and macOS engine runs and physical hardware have no coverage here. Windows
recording still fails closed. The six FreeRTOS engine skips remain. The Node.js 20 action-runtime
warnings remain under REL-01, and the intermittent Windows event-loop stall remains under QA-01.
