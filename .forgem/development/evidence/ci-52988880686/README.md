# M4.2 initial hosted acceptance attempt

Run `52988880686`, attempt 1, on exact revision
`9c063596a4fafaf17ff3f70c7f542e7ad6d2af77` completed on 31 December 2026
with six successful jobs and two failed jobs.

| Job | Passed | Skipped | Failed |
|---|---:|---:|---:|
| Ubuntu Python 3.10 | 1,806 | 71 | 0 |
| Ubuntu Python 3.12 | 1,806 | 71 | 0 |
| macOS Python 3.10 | 1,794 | 83 | 0 |
| macOS Python 3.12 | 1,794 | 83 | 0 |
| Windows Python 3.10 | 1,658 | 218 | 1 |
| Windows Python 3.12 | 1,658 | 218 | 1 |
| Offline docs | 12 | 0 | 0 |
| Pinned Ubuntu real engines | 100 | 6 | 0 |

Both Windows jobs failed the ten-second join assertion in
`test_aggregate_retention_budget_covers_rounds_channels_and_rtos`.
The failing test sections and skip inventories are retained in the two
Windows transcripts; the successful jobs retain their exact summary lines
and skip lists. The API-derived metadata excludes transient runner identities
and the manifest binds the inspected source/test files to the tested commit.
No job was cancelled for runner capacity. No unsupported pass is claimed.
The six real-engine skips are missing FreeRTOS prerequisites; local pinned
Linux FreeRTOS evidence is separate.

See `../m4-2/acceptance/windows-pacing-investigation.md` for the timing
mechanism reproduced locally and narrowly scoped correction. The original
run remains failed, and the task verification bindings remain STALE.
