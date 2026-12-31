# M4.2 corrected revision: hosted acceptance

Run `52993793697` on exact revision `ef37536ff78997bbd352c8c004b17a461e8ea786`
completed successfully on 31 December 2026, attempt 3.

| Job | Passed | Skipped |
|---|---:|---:|
| Ubuntu Python 3.10 | 1807 | 71 |
| Ubuntu Python 3.12 | 1807 | 71 |
| macOS Python 3.10 (attempt 3) | 1795 | 83 |
| macOS Python 3.12 | 1795 | 83 |
| Windows Python 3.10 | 1660 | 218 |
| Windows Python 3.12 | 1660 | 218 |
| Offline documentation and rendering | 12 | 0 |
| Ubuntu real engines (pinned) | 100 | 6 |

## Attempts

| Attempt | macOS Python 3.10 job | Outcome |
|---|---|---|
| 1 | `164082726603` | Cancelled with no steps; runner not acquired |
| 2 | `164092067019` | Cancelled with no steps; runner not acquired |
| 3 | `164100932010` | Passed |

The other seven jobs passed on attempt 1 and were not executed again; later
attempts list them under new job IDs with their attempt-1 timestamps. Both
cancellations carry GitHub's annotation that no hosted runner acquired the job.
Only that job was retried. The run had no test failure.

The failed run on the previous revision, `52988880686`, is preserved in
`../ci-52988880686/`. The correction it led to is described in
`../m4-2/acceptance/windows-pacing-investigation.md`.

## Skips

Compared with run `52772176040`:

- Each of the six OS/Python jobs skips one more real Renode capture test for
  want of engines. The pinned real-engine job runs that file.
- Each Windows job skips eight more importer tests: confined record reads are
  unavailable on Windows (ADR 0011). Artifact import from session records is
  therefore not verified there.
- The six real-engine skips are unchanged: the CMSIS-FreeRTOS pack is absent.
  FreeRTOS evidence for M4.2 is local Linux only.

The transcripts keep the skip inventory and pytest summary of each job. Raw
runner logs are kept locally. The manifest holds SHA-256 digests of the tested
Git blobs, with CRLF read as LF.

EVT-01 stays IMPLEMENTING, ADR 0003 stays Proposed and R11 is deferred to M4.3.
Native Windows and macOS engines, physical hardware and Windows recording are
not verified.
