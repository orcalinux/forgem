# Phase 02B — ENG-01 capability protocols

Date: 3 December 2026. Working tree based on
`168e4c656ab537088160341a76f65cb281e44648`; not committed or pushed.
ENG-01 remains IMPLEMENTING. This is a focused local milestone, not full ENG-01
or hosted acceptance.

## Final acceptance review

The user authorized review, commit and push on 3 December 2026. Earlier statements
that this working tree was not authorized describe the implementation checkpoint.
Hosted acceptance must be recorded separately against the actual implementation
commit, after its workflow finishes.

Source review found that an unavailable reset could raise `CapabilityUnavailable`
out of a Qt action slot. The new regression reproduced this failure before the
fix (`reset-refusal-before-fix.txt`). Reset now reports an actionable error and
sends no MI request. Execution commands also report capability refusal instead of
silently ignoring it. The focused capability/lifecycle/GDB run passed 86 tests.

Reviewed full suite: **1144 collected, 1143 passed, zero failed, one skipped** in
604.44 s. The only skip requires native Windows Job Objects. Command:
`QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -rs -p no:cacheprovider --basetemp=<scratch>/pytest`.
See `pytest-acceptance-full.txt`; the earlier implementation logs below are
historical observations. The failed reset reproduction is retained.
After final metadata updates, capability/lifecycle/GDB/queue/offline-Help tests
passed together: **122 passed, zero failed, zero skipped**, 63.22 s
(`pytest-acceptance-final.txt`). Strict docs, UI contracts, source hashes and queue
references are checked again before committing.

Production registration contains only Renode and QEMU. Category fixtures remain
test-only. The Target Capabilities dialog reads mapped metadata and catalogs
without planning, isolation probes or process startup. DebugSession recomputes
catalogs at execution time; old UI snapshots do not gate commands. Snapshots are
informational prerequisite views, not durable authority or feature verification.
Instruction stepping requires execution support, independently of disassembly.
Process ownership, cancellation, Windows Job Objects and session cleanup code
are unchanged. Direct GDB panel operations still rely on session checks and MI
errors; this boundary is explicitly recorded in `known-issues.md`, not claimed
as complete migration of every panel.

## Implementation and ownership

ADR 0006 replaces the registry's universal firmware/GDB requirement with
independent runtime-checkable protocols and immutable contextual catalogs.
The legacy firmware interface and enum remain. Renode/QEMU keep their planners,
mapped targets, UART capture and live Monitor/QMP transports. ProbeServer reuses
the existing OpenOCD/pyOCD command builder; no physical device was accessed.
GDB services bind directly to GdbController. SimulationSession, process groups,
Windows Job Objects, port ownership and asynchronous DebugSession teardown
remain the Phase 02A implementation.

| Provider | Concrete typed services | Limits |
|---|---|---|
| Renode | FirmwarePlanner, TargetDiscovery, DebugEndpoint, ResetCommand, LiveMemoryProvider | Existing mapped platforms only; no new advanced Renode operations |
| QEMU | Same independent services | Static mapped boards; automatic compatibility needs ELF planning |
| GDB | ExecutionControl, BreakpointControl, MemoryAccess, RegisterAccess, VariableInspection, Disassembly | Bound to existing MI controller; target resource counts remain unknown |
| OpenOCD | DebugEndpoint, ResetCommand, LiveMemoryProvider | Test-owned fake probe server only; live TCL port must actually be configured |
| pyOCD | DebugEndpoint, ResetCommand | Live memory explicitly adapter-unsupported; no hardware verification |

Each status retains separate engine, adapter, environment, target and session
facts. Unknown facts fail closed. Installed executable detection expressly does
not establish installed-build features; full negotiation and async health remain
open. Structural runtime checks validate members/callability, not signatures or
real engine behavior. Real tests are required separately.

Test-only firmware, physical endpoint, RTL, analog and waveform providers prove
category independence. They are not installed, discoverable user integrations.
No new runtime dependency, simulator or framework was installed.

## Verification provenance

`manifest.json` binds the final tested source/test contents using SHA-256 with
CRLF read as LF, following the existing validator. Logs are sanitized to remove
local account names and private absolute paths. The recorded parent revision
identifies the base, not a tested commit: the manifest identifies the working tree.
Tasks, generated roadmap and final handoff are finalized after execution and
excluded from source binding; registry tests are rerun after metadata changes.

Exact commands and final counts are recorded in the registry run `phase02b` and
the accompanying logs. Real engine results must be read separately from mocked
contract/GUI tests. Native Windows and macOS were not run for this working tree.
USER-08's historical hosted result remains STALE for the new changes.

Original implementation full suite: **1143 collected, 1142 passed, zero failed, one skipped** in
634.89 s. Skip: native Windows Job Object test on this Linux host. Final focused
review: **57 passed**, including 47 capability tests, 9 GDB cases and the existing
Help icon regression. Full run includes all 29 lifecycle tests; none skipped on
Linux. Fifteen real-simulation, fourteen real-toolchain, one real-breakpoint and
five network-exposure cases passed; the exposure suite includes test-owned servers
and refusal cases, so these 35 are not all engine tests. UART output was verified
on Renode; QEMU vendor-UART output remains outside this evidence.

The full suite executed the real Help verifier under Xvfb (404 checks, zero
failures) and intermediate-frame checks (1215 dark / 1218 light frames, zero
failures). See `help-report.txt` and `rendering-observations.txt`. Actual capability
captures are in `ui/`. Source manifest: 45 files. Environment: Debian 13 x86_64,
Python 3.13.5, PySide6/Qt 6.12.0; Renode 1.17.1, QEMU 9.2.4, GCC 14.2.1, GDB 16.3.
After the metadata/docs updates: **44 passed, zero failed, zero skipped**, 97.22 s
(24 task-queue tests plus 20 docs/rendering tests). Strict docs, UI contracts, queue
validation and diff checks pass. See `pytest-post-record.txt`,
`docs-post-record.txt` and `checks.txt`.

## Failed and intermediate attempts

- Initial targeted run: 15 failed, 58 passed. A fake probe server omitted its TCL
  port while asserting that a live channel existed. The fixture now declares the
  actual port; no guessed OpenOCD fallback remains.
- Next targeted run: 3 failed, 114 passed (test expectation mistakes and missing
  CLI negotiation disclosure), then 1 failed, 117 passed (firmware fixture exited
  before the session's ready grace). Corrected without weakening production checks.
- Intermediate run: 20 failed, 107 passed. The fake GDB recognized only
  `localhost:3333`; the real typed endpoint uses `127.0.0.1:3333`. The fixture now
  recognizes exactly those two spellings; refused ports and non-loopback hosts
  remain rejected and have parametrized regression coverage.
- Targeted rerun after that correction: 130 passed, 0 failed, 0 skipped.
- Initial strict docs build failed because ADR 0006 was not in navigation. Added
  only that navigation entry; preserved the user's existing `/audit/` exclusion.
- The first full run caught the corresponding missing semantic Help icon for
  ADR 0006. Added it to PAGE_ICONS, using the existing architecture-decision icon;
  the icon regression is kept enabled. That intermediate run collected 1,139:
  1,137 passed, 1 failed, 1 skipped, 655.05 seconds. Follow-up source changes were
  finalized while it ran, so it is not final acceptance evidence.

Rendered inspection of the initial Phase 02B dialog found that long per-fact
strings obscured the unavailable reason. Resolved by placing that reason first
and exposing the five facts as expandable rows. Final dark/light captures include
both collapsed and expanded states; long explanations still have complete tooltips.
The fixture profile intentionally has no tools configured, so it shows
missing-prerequisite states rather than pretending to display a live engine.
Instruction stepping now depends on execution, independently of disassembly.
Invalid GDB/live transport plans are unavailable before a request is sent.
The new loopback tests launch fake GDB with Python directly, avoiding new
POSIX-wrapper skips; this does not port the separate 29 lifecycle fixtures.
The CLI smoke uses `.venv/bin/python -m forgem engines` because this virtual
environment has no installed `forgem` console wrapper.

Before the full verification a pre-existing pytest-44 Renode isolation process
and its child were found orphaned from an earlier run. Both commands named the
same test-owned RESC path. The group's exact two members were verified before
SIGTERM; the leader exited. This is evidence of the already tracked abrupt-owner
death gap, not a new supervision fix. No unrelated process was signalled.

## Remaining acceptance and traceability

ENG-01: async health/version negotiation, external attach, non-blocking sampler
shutdown, abrupt owner-death supervision and portable fixtures for the existing
29 Windows-skipped debugger lifecycle tests. Session artifacts belong to CORE-02.
No physical flashing or instrumentation was performed.
The original complete master directive is still absent from the repository;
PRODUCT_VISION.md remains the authoritative reconciled vision.
