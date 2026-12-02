# 0003 One event model for traces and instruments

**Status:** Proposed (task EVT-01) · **Checked by:** nothing yet

## Context

The Logic Analyzer and RTOS Live Graphs share one sampler (`LiveHub`) and keep
bounded in-memory series of sampled values. Future sources include event-based
RTOS traces, Renode execution traces, VCD waveforms, serial and network captures.
Each has its own clock, and some are samples rather than events. Without one
model, every view would invent its own timestamps and merge rules, and sampled
data could be shown as if it were a complete trace.

## Decision (proposed)

* Each record carries: schema version, session id, source id, sequence number,
  kind (sample, event, span), category, timestamp with an explicit **clock domain**
  (target cycles, simulator virtual time, host monotonic) and resolution, payload with
  units, and **provenance** (sampled, traced, simulated, recorded from hardware).
* Clock domains are never mixed silently. A view that aligns two domains shows the
  alignment it used.
* Producers write to bounded queues. Storage and indexing (SQLite or a columnar
  file) are chosen with measurements on real captures, not in advance.
* Existing sampled series become one producer of this model. Their wording stays
  "sampled observations".

## Consequences

* Views can correlate sources (for example an RTOS task switch with a GPIO edge)
  only when the clock domains allow it, and they say when they do not.
* Nothing in this record exists in code yet. It becomes Accepted once EVT-01 ships
  with tests.
