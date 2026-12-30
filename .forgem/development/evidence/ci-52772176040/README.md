# External attach regression correction: hosted acceptance

Run `52772176040` on exact revision `38f7e94796581d67f66178bcc4a9e179175c82bf`
completed successfully on 30 December 2026, attempt 2. This is the narrow
M4.1 follow-up correction, not a new EVT-01 milestone.

| Job | Passed | Skipped |
|---|---:|---:|
| Ubuntu Python 3.10 | 1767 | 70 |
| Ubuntu Python 3.12 | 1767 | 70 |
| macOS Python 3.10 | 1755 | 82 |
| macOS Python 3.12 (attempt 2) | 1755 | 82 |
| Windows Python 3.10 | 1628 | 209 |
| Windows Python 3.12 | 1628 | 209 |
| Offline documentation and rendering | 12 | 0 |
| Ubuntu real engines (pinned) | 97 | 6 |

Attempt 1 completed seven jobs successfully. The macOS Python 3.12 job
(`163339490960`) was cancelled before any step ran. GitHub's check annotation
explicitly confirms the hosted runner could not be acquired. Only that job
was retried (`163352416926`), and it passed. Both attempt inventories and
the cancellation annotation are retained. There were no failed test
assertions in this run. The original real-engine assertion failure on run
`52761580185` is preserved in `../m4-1/attach-regression/`, together with the
local reproduced ordering and deterministic before/after evidence.

The eight summaries retain the actual pytest totals and all skip reasons.
Every test job incremented by two passing cases from the M4.1 implementation
acceptance run `52757385220`, except the unchanged docs job; the skip totals
are unchanged. The real-engine job used the pinned Arm GNU Toolchain
14.2.Rel1 and bundled GDB 15.2.90.20241130-git, Renode 1.17.1 and xPack
QEMU 9.2.4-1. Its six skips are the absent CMSIS-FreeRTOS pack. No user data
was collected; raw runner logs are kept locally, and only sanitized summaries
and metadata are committed.

The source manifest is derived from the exact tested Git blobs, with CRLF
normalized in the same way as the task registry. It covers all affected
ENG-01, ENG-02, REN-07 and USER-08 source/test bindings. Its 421 file digests
were independently checked. This restores those four bindings to CURRENT;
the other task states and historical evidence are unchanged.

The owner-approved M4.1 acceptance on `c9b9971` remains the event-core
checkpoint. EVT-01 stays IMPLEMENTING, ADR 0003 stays Proposed, and R11 is
deferred to M4.3. Native Windows and macOS real-engine verification, physical
hardware and Windows recording remain outside verified scope.
