# Phase 02B acceptance review

Review date: 3 December 2026. Base: `168e4c656ab537088160341a76f65cb281e44648`.
The implementation commit and hosted result are recorded separately after push.
ENG-01 remains IMPLEMENTING.

## Findings

- **Corrected:** reset could let `CapabilityUnavailable` escape a Qt action slot.
  `test_refused_capabilities_report_an_error_instead_of_raising_from_slots`
  reproduced the exception before the fix. Reset now emits the unavailable reason,
  with no MI command; execution refusals also emit a diagnostic. The capability,
  lifecycle and GDB tests passed together (86 tests).
- **Declarations and evidence:** catalogs contain implementation and prerequisite
  facts, not verification results. The GUI/CLI wording discloses that executable
  discovery is not installed-version negotiation or end-to-end evidence.
- **Freshness:** snapshots are informational, not durable permissions.
  DebugSession recomputes catalogs from its current plan and lifecycle before
  run/halt/step/reset and transport selection. Target selection is disabled while
  debugging. Stopped/disposed session states refuse these commands. Existing
  direct MI panel operations are documented in known-issues; complete panel
  migration is not claimed.
- **GUI work:** the information dialog reads static target mappings and filesystem
  prerequisites. It does not plan, launch subprocesses, allocate session ports or
  probe isolation. The existing responsiveness and forbidden-probe tests remain
  enabled. Saved dark/light expanded captures were inspected; elided explanations
  retain full tooltips.
- **Extensibility:** production registration is Renode then QEMU. Analog/RTL/
  waveform/firmware/physical contract fixtures exist only in tests. Existing
  Renode Monitor and QEMU QMP live channels and reset commands remain distinct.
  Instruction stepping requires execution support independently of disassembly.
- **Ownership:** session, Windows Job Object, isolation, pack installation and
  builder cleanup implementations are unchanged. Lifecycle regressions and real
  engine workflows are rerun; no additional process manager was introduced.
- **Commit hygiene:** explicit staging is required. Preserve the user's `/audit/`
  MkDocs exclusion and exclude untracked `docs/audit/`. The only Phase 02B
  MkDocs change is ADR 0006 navigation. Evidence includes sanitized text logs and
  six small PNGs, not engine binaries, downloaded packages or generated sites.
  The reviewed file scan found no home-directory paths, GitHub/AWS token patterns
  or private-key headers. This is a focused scan, not a proof that all secret
  formats are detectable.

## Boundaries

Physical probes have fixture coverage only. Native Windows lifecycle fixtures
remain outstanding: their 29 skips are not verification. Hosted runners cannot
replace local real Renode/QEMU/GCC/GDB evidence. Asynchronous health, installed-
version negotiation, external attach, sampler stop and abrupt-owner supervision
remain ENG-01; session artifacts remain CORE-02. The original complete master
directive remains unavailable; PRODUCT_VISION.md is the authoritative
requirements reconciliation.
