# M4.1 follow-up: external QEMU attach startup ordering

The owner accepted M4.1 on implementation `c9b99717b9fef6743083ff88c3068e1d01492a08`
(run `52757385220`, eight successful jobs). Evidence commit
`07d7a33a0302d1ac14a4d0211f11e86167c5ebb2` changed only evidence and documentation,
including the registry. `git diff --name-only c9b9971..07d7a33 -- forgem tests .github
pyproject.toml 'requirements*'` is empty. Its run `52761580185` failed the pinned
Ubuntu real-engine job (94 passed, 1 failed, 6 skipped). The macOS 3.12 job was
cancelled before running; its second attempt passed (1753 passed, 82 skipped).
The other six jobs passed. Both attempt inventories and the original test failure
excerpt are retained separately here; the original raw log is unchanged.

## Root cause

The original test assertion received `{'frame': {}, 'reason': 'signal-received'}`.
The hosted log contains neither the raw MI notification nor a signal name, so it
does not establish that the target received a signal. The exact payload was
reproduced locally in repetitions 05 and 16 of the initial 20-run batch.
The historic M3.3a record (`ci-49195959181/README.md`) reports the same assertion
failure and five subsequent successful isolated runs.

In the reproduced failure, GDB sends a real `*stopped` at `Reset_Handler`, with
no `reason` or `signal-name`, before the `-target-select` result (`^connected`).
ForgeM transitions from STARTING to PAUSED and publishes this initial stop.
The test (or the enabled Run action) then sends `-exec-continue` before
connection acknowledgement. Only after `^connected` does ForgeM send
`-break-insert` and `-stack-list-frames`. The continue succeeds; the latter
two commands fail because the target is running. `_emit_initial_stop` ignores
the frame query error and synthesizes a stop with an empty frame and
`reason="signal-received"`, transitioning back to PAUSED without a real stop.
No signal was reported by GDB in either reproduced failure. In successful
repetitions, the connection and breakpoint commands precede Continue, or all
stop and running notifications are consumed in one GUI event-loop iteration.
This is a ForgeM attach-startup synchronization defect, not a valid breakpoint
hit, a confirmed QEMU fault or simply a test timeout. The original hosted
failure has the identical symptom; the missing raw MI prevents reconstructing
its precise ordering with certainty.

## Bounded reproduction and correction

The first local batch ran the unchanged test 20 times in separate pytest
processes, with a monotonic-time MI, lifecycle and stop-publication observer
(`attach-probe.py.txt`). Results: 18 passed, 2 failed. It used the managed xPack
QEMU 9.2.4-1, bundled GDB 15.2.90.20241130-git and Debian GCC 14.2.1 20241119,
because the existing partial Arm toolchain extraction contained only GDB.
The exact resolved paths (masked), versions and archive digest are retained.
All data is test-authored and deterministic; no real user-project data was
collected. MI transcripts contain the original records with path masking only;
pytest summaries retain every repetition's outcome.

The narrowly scoped correction keeps no-load external attach in STARTING until
the connection, startup breakpoint configuration and frame query have finished.
The raw initial stop's available fields are preserved; absence of a reason is
labelled `attached`, not a fabricated signal. Frame-query failure ends the
session with a diagnostic rather than publishing a false pause. Genuine later
signals are still delivered unchanged. It does not change owned engine behavior,
the transport, the event core, or detach ownership. Two deterministic cases
exercise the early stop before connection acknowledgement and frame-query
success/failure. The real test retains its breakpoint, source-line, incrementing
counter and surviving external-process assertions and additionally requires
one initial stop, an acknowledged breakpoint and the actual breakpoint number.
Cleanup waits for GDB disposal even on an assertion failure.

On the corrected tree, the same instrumented batch passed 20/20, with both
external attach sessions surviving in every repetition. `focused-after.txt`
records 104 passing external attach, lifecycle, breakpoint and GDB-controller
tests. The raw MI logs are not an assertion substitute: the real test still
requires breakpoint hits at the expected source line and increasing counter
values on the same externally owned process.

To remove the local GCC discrepancy, the existing Arm 14.2.Rel1 archive was
reverified against the CI SHA-256 and extracted into an investigation-owned
temporary directory. A second bounded batch used the exact bundled GCC and
GDB, managed QEMU, and a private loopback network namespace so it could run
without sharing ports with the local regression suite. The baseline source
and test were extracted from `07d7a33` with `git archive`. The corrected batch
used the working tree, with the strengthened real test. Both passed 20/20;
the original race did not recur in this second baseline batch. This does not
invalidate the two observed failures in the first batch. The new deterministic
regression cases both failed on the archived uncorrected implementation at
the early PAUSED transition (`deterministic-before.txt`), and both passed on
the corrected tree. The exact bundled tool versions, resolved paths and
all 40 outcomes are recorded in `pinned-versions.txt`, `pinned-results.txt`
and the two pinned MI transcripts. PySide6 6.12.0 and Python 3.13.5 locally
differ from the hosted dependency set.

Protocol reference (current official documentation, not a version-specific
ordering promise): [GDB/MI asynchronous records](https://sourceware.org/gdb/current/onlinedocs/gdb.html/GDB_002fMI-Async-Records.html)
and [result records](https://sourceware.org/gdb/download/onlinedocs/gdb.html/GDB_002fMI-Result-Records.html).
The observed ordering and absent reason fields above come from the pinned GDB
traces, not an assumption that every stop includes a reason.

## Local regression gate

The full corrected Linux suite passed **1834 tests, 3 environmental skips**
in 994.23 seconds (`full-after.txt`), using the installed GCC 14.2.1 and the
bundled GDB 15.2.90.20241130-git. The skips were the native Windows Job Objects
case and two cases requiring the absent Renode trace-reader test dependency.
The exact bundled toolchain attach batch is recorded separately above. The
full suite includes the architecture and registry tests; UI contracts, strict
documentation build, registry render/check (82 tasks) and diff checks also
passed. No responsiveness thresholds or engine assertions were weakened.

The original acceptance of M4.1 is unchanged. This correction concerns ENG-01,
ENG-02, REN-07 and USER-08 source freshness. The corrected revision
`38f7e94796581d67f66178bcc4a9e179175c82bf` passed all eight hosted jobs in run
`52772176040`, attempt 2, after retrying only the macOS Python 3.12
runner-capacity cancellation. The real-engine job passed 97 tests with six
FreeRTOS skips. The full hosted record is `../../ci-52772176040/README.md`;
all four affected source bindings are CURRENT again. EVT-01 stays IMPLEMENTING,
ADR 0003 stays Proposed, R11 remains deferred to M4.3, and M4.2 is not started.
Native Windows/macOS engines and physical hardware remain unverified.
