# M3.6 final-acceptance commit: hosted run with one re-run job

GitHub Actions run `49254674570` on commit `40b213a22b05e11e2e2ed7ad97e61d90a87b6543`, tree `5c218f98e3cf7c86b8d50c10cfaf74c3464da934`, the M3.6
final-acceptance record. This is an evidence-only record; it changes no source and
does not replace the acceptance run `49251023736` cited by the VS-01 verification and
ADR 0011.

**Attempt 1 failed.** Seven jobs passed. `macos-latest · Python 3.10` (job `151533205801`)
was cancelled after about 15 minutes in the queue because GitHub did not acquire a hosted
macOS runner ("The job was not acquired by Runner of type hosted even after multiple
attempts"). No step ran and no log exists. That attempt counts as a failure, not a pass;
its job list is `attempt1-jobs.json` and the API answers are in
`macos-py3.10-attempt1-not-started.txt`.

**Attempt 2 passed.** `gh run rerun --failed` re-ran only that job on the same commit and
it passed. GitHub carries the other seven results into attempt 2 under new job IDs with
their original times; `jobs.json` lists attempt 2.

| Job | Attempt | Result |
|---|---|---|
| macos-latest · Python 3.10 | 2 (re-run) | 1637 passed, 82 skipped in 714.48s (0:11:54) |
| ubuntu-latest · Python 3.12 | 1 (carried over) | 1649 passed, 70 skipped in 530.32s (0:08:50) |
| Ubuntu real engines (pinned) | 1 (carried over) | 95 passed, 6 skipped in 318.25s (0:05:18) |
| macos-latest · Python 3.12 | 1 (carried over) | 1637 passed, 82 skipped in 690.88s (0:11:30) |
| windows-latest · Python 3.12 | 1 (carried over) | 1510 passed, 209 skipped in 654.08s (0:10:54) |
| Offline documentation and rendering | 1 (carried over) | 12 passed in 55.10s |
| windows-latest · Python 3.10 | 1 (carried over) | 1510 passed, 209 skipped in 1092.59s (0:18:12) |
| ubuntu-latest · Python 3.10 | 1 (carried over) | 1649 passed, 70 skipped in 828.16s (0:13:48) |

The counts match run `49251023736` on `e193931`, whose sources are identical for every
bound file (`40b213a` changed only documentation, the registry and evidence).

Native macOS and Windows engine runs and physical hardware have no coverage here.
Recording fails closed on Windows. The FreeRTOS cases skip in the engine job.

The retained job transcripts contain only the pytest totals and skip reasons, with runner
paths masked. Actor, commit-author and runner details from the API were not kept. All run
data came from test-authored fixtures. The workflow uploaded no session records.
