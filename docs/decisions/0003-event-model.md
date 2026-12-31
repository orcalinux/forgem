# 0003 One event model for traces and instruments

**Status:** Proposed (task EVT-01; revised at M4.0, 29 December 2026; approved in principle on
30 December 2026, decision D2; R1–R10 owner-approved and R11 deferred to M4.3 on 30 December
2026; M4.1 in-memory core accepted in hosted run 52757385220 on c9b9971;
M4.2 producers and importers accepted in hosted run 52993793697 on ef37536) ·
**Checked by:** `tests/test_events_model.py`, `tests/test_events_clocks.py`,
`tests/test_events_streams.py`, `tests/test_events_resources.py` and
`tests/test_events_architecture.py` (in-memory core only)

The detailed design and the proposed acceptance criteria (EVT-AC1 to EVT-AC33) are in the
[Phase 04 specification](../development/phase-04-specification.md). This record keeps the
decisions only.

## Context

At the M4.0 design baseline, two parts of ForgeM already produced time-related data
and handled it differently:

- **The Logic Analyzer and RTOS graphs** share one sampler (`LiveHub`). They keep bounded in-memory series of sampled values: host-monotonic float seconds, rings that evict silently, and no loss counter.
- **Session records** (ADR 0011, Accepted) store lossless UART and semihosting bytes with a binary index, raw Renode traces (`instruction-order`), Renode peripheral logs (`renode-virtual`) and GDB observations. Each artifact names one clock.

Future sources include executed RTOS traces, QEMU events, waveforms, serial, protocol and network
captures, and physical collectors. Each has its own clock, and some are samples rather than events.

Without one model, every view would invent its own timestamps and merge rules, and sampled data
could be shown as if it were a complete trace.

The original directive section for this task (§27) is unavailable. The requirements come from
[PRODUCT_VISION.md](../development/PRODUCT_VISION.md) and from a recovered requirements
supplement that is not verbatim directive text.

M4.2 locally integrates the existing samplers and finalized schema-1 artifacts.
Round events carry variable-duration read windows instead of inventing fixed-period
sample positions. Imported trace blocks reference the original bytes. Sampler
retention has a separate conservative
session-wide reservation shared by signals and RTOS history (384 MiB by default);
event-core queue bounds still apply separately. Retention eviction is not source
capture loss or subscriber delivery loss. See the M4.2 acceptance review for
the accounting model and limitations. There are no
production clock alignments, persistent event storage or new record schemas; the
backend decision and R11 remain deferred to M4.3.

## Decision (proposed)

1. **One Qt-free package, `forgem.core.events`**, separate from `forgem.core.records`. It persists nothing except through the record service.
2. **Stream descriptors carry the shared metadata:**
   - schema version and session
   - source and producer
   - shape and category
   - payload schema
   - clock
   - provenance
   - ordering guarantees
   - privacy category
   - counters and state

   **Items carry** a source-local sequence number, an optional integer timestamp, a type and a payload.
3. **Five shapes:** `event`, `span`, `sampled-series`, `transition-series` and `bulk-block`. High-volume data stays columnar or in byte ranges of raw artifacts.
4. **Clocks are identified by domain, scope and epoch, with a unit and a resolution.**
   - Values from different clocks or epochs are never compared.
   - Alignment needs an explicit mapping object with its uncertainty, and original timestamps are kept.
   - Phase 04 derives no production mapping.
5. **Ordering.**
   - Sequence numbers are strictly ordered within a stream, and gaps are loss.
   - Across streams there is no order unless the streams share one time-ordered clock.
   - Arrival order is never presented as execution order.
6. **Provenance is a closed vocabulary:** executed, observed, sampled, derived, imported, fixture (test-authored data), annotation.
   - Sampled series stay "sampled observations".
   - Sampled RTOS data is never typed as scheduler events.
   - Sample share is never called CPU utilization.
7. **Bounded queues** apply per stream, per consumer and per session, with explicit policies and counters: captured, accepted, rejected, persisted, dropped, evicted, truncated, late, sequence gaps.
   - A source whose loss cannot be measured says so.
   - The raw capture path from ADR 0011 stays authoritative and independent of event consumers.
8. **Storage extends ADR 0011.**
   - Raw artifacts stay the source of truth.
   - Derived indexes are rebuildable caches, checked against source hashes.
   - A new persisted event kind requires session manifest schema 2, which older ForgeM opens read-only.
   - The backend (SQLite, chunked binary or a hybrid) is chosen by the M4.3 benchmark, not in advance.
9. **Replaying recorded observations is not re-execution and not deterministic simulator replay.** Views and docs say which one they offer.

## Consequences

* Views can correlate sources only when the clocks allow it, and they say when they do not.
* The live sampler must count evictions and record round windows (M4.2). Its existing CSV stays compatible.
* Windows recording stays refused until SEC-03, and event persistence inherits that refusal.
* M4.1 implements decisions about shapes, descriptors, clocks, ordering, provenance, bounded
  queues, loss counters and cancellation in `forgem/core/events/`, in memory only. Its review
  clarifications R1–R11 are listed in the specification (§12); R1–R10 are owner-approved and
  R11 is deferred to M4.3.
  Producers, persistence, indexes, queries and GUI consumers do not exist yet.
* The record becomes Accepted only when EVT-01's criteria pass with current evidence, including the
  storage measurements.
