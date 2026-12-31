# Phase 04 specification: unified event and trace infrastructure (EVT-01)

**Status:** M4.0 design recorded on 29 December 2026. The owner approved the architecture and
criteria coverage in principle on 30 December 2026 (decision D2). The final criterion-by-criterion
review found no material gap. The owner approved R1–R10 on 30 December 2026; R11 is deferred to
M4.3. M4.1 (the in-memory core) passed hosted acceptance on `c9b9971` in run `52757385220`
(all eight jobs). M4.2 entry passed on `bdc12e7` in run `52778968564` (attempt 2, both
macOS capacity cancellations retried). M4.2 passed hosted acceptance on `ef37536`
in run `52993793697` (attempt 3, all eight jobs); see `.forgem/development/evidence/m4-2/README.md`.
M4.3 is not authorized.
**Decision record:** [ADR 0003](../decisions/0003-event-model.md) (revised, still Proposed).
**Task:** EVT-01 in `.forgem/development/tasks.json`. This page adds no task ID.
**Base:** `main` at `3d5b742`, which passed all eight jobs in hosted run `52614001023` (attempt 2,
after a macOS runner-capacity cancellation).
**Maintenance track:** proposed separately in the [Phase 04 maintenance proposal](phase-04-maintenance.md).

## Provenance

The original master directive is unavailable and is not reconstructed. EVT-01 still cites
"directive §27", which is not in the repository.

The owner's M4.0 directive includes a **recovered requirements supplement** for event
infrastructure. It restates the original engineering direction but is **not verbatim
directive text**. Its items are:

- unified schemas and explicit provenance
- multiple clock domains, timestamp resolution and units
- sequence numbers and ordering
- streaming ingestion, bounded queues, loss accounting and truncation reporting
- indexing, querying and cancellation
- resource management, versioned formats and offline replay
- cross-source correlation
- extensible producers and consumers
- future high-volume trace and waveform workloads

[Product vision](PRODUCT_VISION.md) remains authoritative. Its relevant rows are VISION-CORE
("sessions/events"), the RTOS trace row (Perfetto, CTF and Babeltrace, Trace Compass, Orbuculum,
SWO, ITM and RTT) and the waveform and logic rows.

Every EVT-01 criterion below is **proposed, derived from the supplement and the product vision,
and not yet owner-approved**.

In this page:

- **Verified** means checked against the repository at `3d5b742`.
- **Proposed** means design only.
- **Research** means an external source, recorded with its access result.
- Performance numbers are **targets**. They stay provisional until the M4.3 benchmark. The
  preliminary M4.1 in-memory measurements (§12) do not replace that benchmark.

## Owner decisions in force

| Decision | Effect on this design |
|---|---|
| Phase 04 is EVT-01, milestones M4.0 to M4.5 | One task. Downstream tasks keep their phases and are not started |
| M4.0 is design only | No production code. Documentation, ADR revision and proposed criteria only |
| Windows recording stays disabled until SEC-03 | Event persistence inherits the refusal. Portable in-memory and read-only paths may run on Windows |
| Hardware availability is unconfirmed | No hardware criterion. Physical producers are a future extension point only |
| Retry only affected hosted jobs on runner-capacity failures | Applies to every M4.x hosted run. Failed attempts are kept |
| No evidence-only commit for run `52614001023` | Run `52614001023` is recorded in the handoff text and the M4.0 evidence notes only |
| ID-01 and QA-01 stay outstanding | Unchanged |
| Maintenance track: planning only | See the separate proposal |

## 1. Current architecture audit (verified at `3d5b742`)

### Existing time-stamped data

| Data | Code | Stored form | Clock | Bounded | Loss accounting | Provenance |
|---|---|---|---|---|---|---|
| UART | `forgem/core/uartstore.py` (`MAGIC = b"FGMUIDX1"`, `ENTRY = struct.Struct("<QQIQ")`) | `.bin` holds the exact bytes. `.idx` holds 28-byte entries: `seq` u64, `offset` u64, `len` u32, `t_ns` u64 | `host-monotonic`, the observation time in ForgeM | Artifact cap | `dropped`, `staged` and `stored` byte counts. `complete` only when nothing was dropped | Manifest artifact entry |
| Semihosting | Same writer (`INDEXED_KINDS` in `forgem/core/records.py:65`) | `.bin` and `.idx` | `host-monotonic` | Artifact cap | As UART | As UART |
| Execution trace | `forgem/core/renode_capture.py` (`TRACE_HEADER b"ReTrace\x05"`). Parser: `assertions.scan_trace` (`forgem/core/assertions.py:194`) | Raw Renode file `execution-trace.trace` (PCAndOpcode, binary, uncompressed) | `instruction-order` (an ordinal, not a time) | Polled staging ceiling | `partial_bytes`, `flush_confirmed`, `complete` | `recorder.py`: format, `format_version 5` |
| Peripheral log | `renode_capture.py` line filter | Raw `peripheral-log.log` | `renode-virtual`, plus a host wall-clock time of day on each line (`host_date_available False`) | Polled ceiling | `complete` | Format `renode-log-both`, undocumented and pinned to Renode 1.17.1 |
| GDB observations | `recorder.py`, `assertions.OBSERVATIONS_KIND` | `gdb-observations.json`, format 1 | `host-monotonic` | Stop list | `stops_dropped` | Values only for allowlisted expressions |
| Assertion results | `assertions.py` (`FORMAT = 1`) | Manifest `assertions` block | Not applicable | Not applicable | Missing evidence is `skip`. A truncated artifact gives lower bounds | Offline re-evaluation (`recorder.offline_evaluation`) |
| Engine log tail | `records.validate_manifest` | Manifest `engine_log_tail` | None | Line count | Not applicable | Engine diagnostics |
| Logic Analyzer samples | `forgem/debug/live.py:321` `Trace` | In memory only: `deque(maxlen=200_000)` for times and values | Host-monotonic float seconds since sampler start (`stamp = t0 - self.started`, `live.py:496`) | 200,000 per signal | **None.** The oldest samples are evicted silently | None |
| RTOS samples | `live.py:561` `RtosSampler` | `timeline` `deque(maxlen=100_000)`, `ticks` `deque(maxlen=20_000)`, unbounded `counts` dict | Same host float seconds | Partly | **None** | `switches` counts *observed* changes |
| Logic Analyzer CSV | `Sampler.export_csv` (`live.py:544`) | `time_s,signal,value` | Unlabelled | Not applicable | **None** | **None** |

### Findings

1. **The session record system (ADR 0011) is the persistence base and stays the only one.**
   - `RecordStore` and `ActiveRecord` provide the pieces EVT-01 needs: confinement (`fsafe`), caps, cross-process budget reservation, integrity hashing, interrupted-record detection, pinning, retention, consent categories (`CATEGORIES`) and the Windows refusal.
   - The UART `.idx` is already a fixed-size binary chunk index with sequence numbers and a labelled clock. It is the closest existing prototype of an event chunk index.
2. **Manifest compatibility constraint (verified).** `validate_manifest` (`records.py:162`) rejects any artifact `kind` outside `ARTIFACT_KINDS` and any clock outside `CLOCKS`. If a new kind or clock were added to schema-1 records, current ForgeM would list those records as **invalid**.
   - A schema newer than the reader opens as state `newer`, read-only and never deleted (`records.py:498`, `tests/test_records.py::test_invalid_and_newer_manifests_are_kept_and_never_deleted`).
   - So a persisted event artifact kind needs **schema 2**. A rebuildable derived index must stay outside the manifest's evidence list (§6).
3. **Clock vocabulary exists but is per artifact.** `CLOCKS` has four values, and each kind is fixed to its clock. There is no unit, resolution, scope, epoch or alignment, and no per-item timestamp model beyond the UART index.
4. **Live sampling breaks the supplement's loss and provenance rules today.**
   - Eviction is silent. At the 200 Hz default the 200,000-sample window is about 1,000 s per signal; at the 2,000 Hz maximum (`analyzer.py:527`) it is about 100 s.
   - The user guide says only that "bounded ring buffers limit history".
   - One timestamp is taken per round, before sequential reads, so skew within a round is not represented.
   - CSV carries no clock, provenance or loss.
   - `RtosSampler.counts` is cumulative while `timeline` is a ring, so `cpu_share()` and the visible timeline can cover different windows.
   - The wording rules are already correct and must be kept: "sampled share", not CPU utilization; "observed changes", not every switch (`docs/user-guide/freertos.md`, CLAUDE.md).
5. **No shared streaming abstraction exists.**
   - Workers are separate `QThread` subclasses (build, search and others) plus `LatestLoad` (`forgem/ui/health_model.py:23`).
   - `LatestLoad` runs one worker per loader, lets the newest result win and drops stale results. It is the pattern to reuse for GUI queries.
   - There is no queue, backpressure or cancellation token outside individual classes.
6. **Reusable as is.**
   - `RenodeMonitor` (`forgem/debug/renode_monitor.py`).
   - The `Sampler` thread and memory back ends (QMP, Renode monitor, OpenOCD TCL).
   - `scan_trace` (ReTrace v5 parsing, multi-model blocks, partial bytes).
   - `read_uart` and `render_text`.
   - The Checker's offline evaluation and `comparable()`.
   - `LatestLoad`.
7. **Formats that must stay supported unchanged:**
   - session manifest schema 1
   - UART and semihosting `.bin`/`.idx`
   - ReTrace v5 raw traces
   - Renode 1.17.1 peripheral log
   - `gdb-observations.json` format 1
   - assertion definitions and results format 1
   - `session.json` (ADR 0009)
   - Logic Analyzer profiles and the `time_s,signal,value` CSV, which users may already parse

## 2. Architecture overview (proposed)

A new Qt-free package, `forgem.core.events`, sits beside `forgem.core.records`. It does not replace it.

```
 producers (adapters)            forgem.core.events                     consumers
 ─────────────────────           ─────────────────────────────          ──────────────────────
 saved-record importers  ──►  StreamWriter ─► bounded StreamQueue ─►  Hub ─► per-consumer bounded
 live sampler / RTOS     ──►    validation, counters, cancel           queues ─► GUI (LatestLoad),
 fixtures (tests)        ──►                                           indexer, CLI, assertions
                                         │
 raw capture path (unchanged, authoritative): engine ─► UartWriter / RawWriter ─► record artifact
                                         │
                       EventStore (read): raw artifacts + rebuildable derived index ─► Query / Replay
```

Rules:

1. **The raw capture path stays authoritative and independent.** UART, trace and peripheral bytes keep going straight from the engine to the record's writers (ADR 0011). A slow or failed event consumer can never cause loss in a saved artifact.
2. The event layer reads saved artifacts through **importers**. It receives live data through **producer adapters**.
3. **Derived indexes are caches.** Deleting one and rebuilding it must give identical query results (EVT-AC20).
4. The package imports no Qt (enforced by `tests/test_events_architecture.py`, which reuses the `tests/test_architecture.py` scanner), starts no engine and owns no record folder. It works through `RecordStore` for anything persisted.

## 3. Event schema (proposed)

### Shapes

One **stream descriptor** carries the common metadata, so the cost of a single item stays small.
Items take one of five typed shapes.

| Shape | Meaning | Example |
|---|---|---|
| `event` | Something at one point (or with no time) | A UART chunk, a GDB stop, a peripheral access line |
| `span` | An interval with a begin and an end, each may be open | An ISR interval from a future trace, or a sampled interval with bounds |
| `sampled-series` | Columnar block of observations at sample instants. No value is implied between samples | Logic Analyzer memory samples |
| `transition-series` | Columnar block of value changes. A value holds until the next change | GPIO edges, VCD-like signals |
| `bulk-block` | A reference to a byte range in a raw artifact (file, offset, length), with an item count when known | ReTrace v5 segments, UART byte ranges |

Series and bulk blocks keep high-volume data columnar or by reference. Per-sample objects are
never created for storage or queries, only for display of a bounded page.

### Stream descriptor

| Field | Required | Notes |
|---|---|---|
| `evt_schema` | yes | Integer, starts at 1 |
| `stream_id` | yes | Unique within the session, portable component |
| `session_id` | yes | Record ID, or a live session ID that is never persisted |
| `source` | yes | `{kind, instance}`, for example `{renode, machine-0/cpu}`, `{sampler, logic-analyzer}`, `{import, <file name>}` |
| `producer` | yes | `{name, version}` of the ForgeM adapter |
| `shape` | yes | One of the five shapes |
| `category` | yes | Vocabulary such as `uart`, `semihosting`, `trace.execution`, `peripheral`, `gdb`, `rtos`, `signal` |
| `payload_schema` | yes | `{name, version}`. Items are validated against it |
| `clock` | yes | See §4. May be `unknown` |
| `provenance` | yes | `{class, method, inputs[], assumptions[]}`. `class` is one of `executed`, `observed`, `sampled`, `derived`, `imported`, `fixture` (test-authored data) or `annotation`. `inputs` and `assumptions` are required for `derived` |
| `ordering` | yes | `seq-strict` always; `time-nondecreasing` only if the producer guarantees it |
| `privacy_category` | when sensitive | Reuses ADR 0011 `CATEGORIES` (`gdb-values`, `trace`, `peripheral-logs`, `semihosting`). UART stays under recording consent |
| `artifact_refs` | for importers | Record artifact kind and file, with the SHA-256 from the manifest |
| `counters` | yes (closing) | See §5 |
| `state` | yes (closing) | `open`, `closing`, then `closed` with a reason: `completed`, `cancelled`, `failed`, `truncated` or `session-ended` |

### Item fields

| Field | Required | Notes |
|---|---|---|
| `seq` | yes | Source-local u64, strictly increasing in a stream. A gap means loss |
| `t` | no | Integer in the stream clock's unit. Absent means "no timestamp", never zero |
| `t_window` | no | `[t_begin, t_end]` when the observation spans an interval, for example a sampler round |
| `observed_times` | no | `{clock: t}` co-recorded in other domains, for example the host time of day on a Renode log line. These are observations, not a mapping |
| `type` | yes | Within the category vocabulary, for example `uart.chunk`, `rtos.current-task.sample` |
| `payload` | per schema | Typed. Bytes stay bytes |
| `ingest_seq` | no | Order of arrival in ForgeM. Never presented as execution order |
| `correlation` | no | IDs that link items across streams, for example a GDB stop ID |
| `quality` | no | `exact`, `lower-bound`, `estimated` (with the assumption given), `partial` |

### Examples

All examples are test-authored and deterministic.

```json
{"evt_schema": 1, "stream_id": "uart-0", "session_id": "20261229T120000Z-0a1b2c",
 "source": {"kind": "renode", "instance": "machine-0/sysbus.usart2"},
 "producer": {"name": "forgem.import.uart", "version": 1}, "shape": "event",
 "category": "uart", "payload_schema": {"name": "uart.chunk", "version": 1},
 "clock": {"domain": "host-monotonic", "scope": "forgem-process", "epoch": 0,
           "unit": "ns", "resolution": 1},
 "provenance": {"class": "observed", "method": "bytes read from the engine UART pipe by ForgeM"},
 "ordering": ["seq-strict", "time-nondecreasing"],
 "artifact_refs": [{"kind": "uart", "files": ["uart.bin", "uart.idx"]}]}
{"seq": 7, "t": 18233000, "type": "uart.chunk",
 "payload": {"block": {"file": "uart.bin", "offset": 112, "length": 16}}}
```

```json
{"stream_id": "rtos-current", "shape": "event", "category": "rtos",
 "clock": {"domain": "host-monotonic", "scope": "sampler", "epoch": 0, "unit": "ns", "resolution": 1},
 "provenance": {"class": "sampled", "method": "pxCurrentTCB read through the live memory channel",
                "assumptions": ["switches between samples are not observed"]}}
{"seq": 41, "t_window": [512000000, 512310000], "type": "rtos.current-task.sample",
 "payload": {"tcb": 536871424, "name": "sensor"}}
```

A derived stream over that input has `class: derived`, `inputs: ["rtos-current"]`, type
`rtos.current-task.change-observed` and the assumption "a change is reported only when consecutive
samples differ". It is never typed `rtos.task-switch`. That type is reserved for executed
scheduler events from instrumentation (TRACE-02).

### Validation

- A descriptor that is invalid, names an unknown shape, clock or provenance class, or lacks the derived-stream inputs is **refused** (fail closed). The producer gets a defined error.
- An invalid item is **rejected**. It is counted under `rejected` with a reason class (`schema`, `seq-order`, `time-order`, `payload`, `size`) and never forwarded.
- Size limits apply per item, per block and per payload string.
- A newer `evt_schema` opens read-only with an explanation, matching ADR 0011 behaviour. Older versions are read through adapters and never rewritten.

## 4. Clock domains, ordering and alignment (proposed)

A clock is identified by `domain`, `scope` (which instance: process, machine, CPU, device, sampler)
and `epoch` (incremented on any reset or restart). Each clock declares a `unit` and a
`resolution`. Persisted timestamps are integers; floats are display-only.

| Domain | Unit | Scope | Notes |
|---|---|---|---|
| `host-monotonic` | ns | ForgeM process or sampler. ForgeM's offset origin per session | Existing. Comparable within one host boot; never across hosts |
| `host-wallclock` | ns UTC | Host | Existing. It can jump (NTP, DST) and is never used for ordering. Renode lines with time of day only stay `observed_times` with partial precision |
| `renode-virtual` | Unit and resolution as reported for 1.17.1, confirmed by measurement | Machine | Existing. Per machine; no shared multi-machine claim without evidence |
| `qemu-virtual` | ns | Machine | Reserved. ForgeM captures no QEMU virtual time today (QEMU-02) |
| `instruction-order` | ordinal | CPU | Existing. Ordering only, with no duration and no mapping to time |
| `instruction-count` | instructions | CPU | Reserved (for example icount) |
| `target-cycle` | cycles | Device (for example DWT CYCCNT) | Declares `wraps_at` (2^32) |
| `rtos-tick` | ticks | RTOS instance | Declares `wraps_at` (tick type width). Tick rate is a parameter, never assumed |
| `device-local` | Declared | Device | Physical collectors, future |
| `hdl-sim` | Declared timescale (fs to s) | Simulation | Waveform imports, future |
| `sample-index` | samples | Capture | Logic-analyzer files without absolute time |
| `unknown` | none | none | Items carry no `t` |

**Wraparound.** A producer unwraps a counter only when it can show that at most one wrap
happened between consecutive observations (sample period shorter than the wrap period, both
known). Otherwise it emits a `clock.discontinuity` item and increments the epoch.

**Resets.** A reset, restart or reload always increments the epoch. Values from different
epochs are never compared.

**Ordering guarantees:**

1. Within one stream, `seq` is strictly increasing, and gaps are reported as loss.
2. Time order within a stream holds only if the stream declares `time-nondecreasing`.
3. Across streams there is **no order** unless both streams use the same clock (domain, scope and epoch) and both declare time order. They are then merged by `(t, stream_id, seq)`. Equal timestamps are reported as **unordered**, never as causal.
4. `ingest_seq` is arrival order only.
5. Execution order is claimed only for `executed` streams with `instruction-order`, and only within one CPU.

**Alignment mappings.** A mapping is an explicit object with these fields:

- `from` and `to` clocks
- `model`: `offset`, `linear` (offset and rate) or `piecewise`
- `anchors`: pairs, each with its own bracket, for example a host time before and after a Renode Monitor query
- `uncertainty`: a bound in target units, or `unbounded`
- `method`
- `validity`: the range of source time it covers
- `provenance`: `derived` and its inputs

Rules for mappings:

- Aligned timestamps are added as derived values. Original timestamps are kept and shown.
- Without a valid mapping, a time-range query over streams in different domains is refused with a reason, and views show separate lanes.
- **Phase 04 implements the mapping object and the refusal, but derives no production mapping.**
- The mapping model is compatible with Perfetto's snapshot-based conversion (research R4), which may later serve as an import or export target.
- Producing real mappings (for example Renode virtual time against host time) needs measured uncertainty. It belongs to REN-04, QEMU-02 or TRACE-02.

## 5. Streaming and resource management (proposed)

- **Registration.** `EventSession.open_stream(descriptor, policy)` returns a `StreamWriter`. Consumers call `subscribe(filter, capacity, policy)` and get a bounded queue. Registration is in process only; Phase 04 loads no plugins (EXT tasks).
- **Queues.** There is one bounded queue per stream (items and bytes) and one per consumer. A session-wide in-flight budget caps the total.
  - Proposed default: 64 MiB per session, equal to the existing artifact cap. Configurable.
- **Producer policies:**
  - `pausable` (importers, replay, file readers) blocks on a full queue and wakes on cancel.
  - `live` (samplers, engine-fed adapters) never blocks the engine or the raw writer. The event-layer copy of an item that does not fit is dropped and counted.
- **Consumer policies:**
  - `lossless`: the indexer and the CLI export. These read from saved artifacts (pausable), so they never lose data.
  - `latest`: GUI views. They drop the oldest pending items and count the drops.
  - `decimate`: display only. Keeps a min/max envelope per pixel bucket, labelled as display decimation.
- **Counters per stream, plus per consumer for `dropped`:**

  | Counter | Meaning |
  |---|---|
  | `reported_by_source` | Only when the source reports it |
  | `captured` | Received by ForgeM |
  | `accepted` | Valid |
  | `rejected` | Invalid, by reason |
  | `persisted` | Written to a record artifact or index |
  | `dropped` | By queue, per consumer |
  | `evicted` | Ring buffers |
  | `truncated` | Cap reached; bytes and items |
  | `late` | Arrived after close |
  | `seq_gaps` | Count and total |

  - Invariant: `captured = accepted + rejected`.
  - When the source's own loss cannot be measured (a sampler cannot see missed task switches), the stream sets `loss_measurable: false` with the reason. It never reports zero loss.
- **Cancellation.**
  - A `CancelToken` is shared by producers, queries and replay. Writers, queues and query loops check it between chunks.
  - Proposed bounds: a cancelled query or producer stops within 0.5 s. Session shutdown drains for at most 2 s, then cancels, finalizes counters and joins threads with a timeout.
  - Shutdown never interferes with ENG-01 process ownership or owner-death supervision.
- **Late events and partial failure.**
  - Items written after `closed` are counted as `late` and dropped.
  - A failing producer closes its own stream as `failed` with the error. Other streams continue.
- **GUI thread.** The GUI never blocks on a queue.
  - Views drain at most a bounded batch per timer tick (proposed: a 4 ms budget per 16 ms frame).
  - Queries run through `LatestLoad`.
- **Live sampler (fixed in M4.2).**
  - Ring capacity stays bounded.
  - Evictions are counted and shown.
  - Each round stores its read window `[t0, t_end]`.
  - Timestamps become integer nanoseconds.
  - `RtosSampler.counts` gets a window that matches the timeline, or the difference is shown.
  - The existing `time_s,signal,value` CSV stays byte-compatible. Clock, provenance and loss go into a new versioned export or a sidecar file.

## 6. Storage and session-record integration (proposed)

**Unchanged ADR 0011 behaviour:**

- Consent: Off by default, with local permissions.
- Capture categories.
- Caps: 64 MiB per artifact, 256 MiB per record, 1 GiB per project, 20 unpinned records.
- Budget reservation, pinning and retention.
- Interrupted detection and offline reopening.
- Integrity hashes.
- The Windows refusal.

**What EVT-01 adds:**

1. **Derived indexes (M4.3)** live in a ForgeM-owned, rebuildable cache, `.forgem/sessions/.derived/<record_id>/`.
   - The name cannot match the record ID pattern, and the existing ForgeM `.gitignore` (`*`) covers it.
   - They are written with the same confinement primitives.
   - They count against the project budget and are removed with their record.
   - They are **not** listed as evidence artifacts, so schema-1 manifests and `forgem records check` are unchanged.
   - Each index stores the source artifact's SHA-256 and its own format version. A mismatch means "stale", and the index is rebuilt or refused, never trusted.
2. **New persisted event streams** need a new artifact kind and therefore **schema 2**. An example is recording sampled series into a record.
   - Older ForgeM opens schema-2 records read-only as `newer`, which is the existing tested behaviour.
   - Schema-1 records are never rewritten.
   - Schema 2 is introduced only if M4.2 or M4.4 needs a persisted kind (owner decision D3).
3. Raw artifacts remain the source of truth wherever a raw format exists.

**Storage alternatives.** M4.3 decides by measurement.

| Option | For | Against |
|---|---|---|
| A. SQLite, one row per item (Python standard library `sqlite3`; library 3.46.1 locally) | No new dependency; mature crash safety; easy filtering; public domain | Per-row overhead at 10^7 items; WAL needs shared memory and is unsuitable on network filesystems; a single writer |
| B. Versioned chunked binary streams with a sparse time/seq index (extends the UART `.idx` pattern) | No dependency; compact; sequential writes; random access by chunk | Own format to maintain; filtering by type needs extra indexes |
| C. Columnar files (Arrow, Parquet) | Efficient series scans | New large dependency. **Not installed**; considered only if A and B fail the targets |
| D. Raw artifacts with derived indexes only | Raw evidence stays primary | Some sources have no raw format (live samples) |
| E. Hybrid: raw artifacts + B for series and blocks + an SQLite catalog of streams, chunks and time ranges | Combines the strengths | Two mechanisms to test |

Proposed direction: **E or B, decided by the M4.3 benchmark**, with A as the measured baseline.
C needs a separate owner decision because it adds a dependency.

### M4.3 benchmark plan

Workloads are test-authored and deterministic. Sizes come from existing limits.

| ID | Workload | Size and justification |
|---|---|---|
| W1 | UART, many small chunks | 64 MiB (artifact cap), with a 1-byte-chunk worst case limited by the index cap |
| W2 | ReTrace v5 PCAndOpcode | 64 MiB raw trace (artifact cap) |
| W3 | Sampled series | 16 signals at 2,000 Hz (UI maximum) for 1 h, about 115 M samples, plus 200 Hz (default) |
| W4 | Transitions | 10 M GPIO edges |
| W5 | RTOS samples | 100,000 current-task samples and 20,000 ticks (the current ring sizes) |
| W6 | Peripheral log | 64 MiB of Renode 1.17.1 `Both` lines |
| W7 | Mixed | W1, W2 and W3 at once |
| R1–R3 | Real records from the pinned hosted engine job | Renode UART, trace and peripheral; QEMU UART and GDB |

**Metrics:**

- ingest rate (items/s and MB/s)
- index build time for a 64 MiB artifact
- first-page latency (p50 and p99) at the start, middle and end
- type-filter and sequence random-access latency
- peak extra RSS
- index size as a share of raw size
- recovery after `kill -9` during ingest and indexing
- schema-evolution read
- the 0.25 s GUI event-loop gap bound under load

**Platforms.** Local Linux and hosted Ubuntu, macOS and Windows on test temporary folders. This
proves library portability, not Windows recording.

**Proposed targets (not measured):**

- Ingest at least **10 times** the highest live producer rate measured in M4.2.
- Index a 64 MiB artifact in ≤ 10 s on a hosted Ubuntu runner.
- First page of ≤ 10,000 items in ≤ 200 ms.
- Peak extra RSS ≤ 256 MiB.
- Index ≤ 25% of raw size for W1 and W2.
- No GUI gap above 0.25 s.

If a target turns out to be unrealistic, M4.3 reports the measured value and asks the owner. It
does not quietly lower the target.

## 7. Query and replay (proposed)

```python
store = EventStore.open(project, record_id)                 # read-only, through RecordStore
store.streams() -> list[StreamDescriptor]                    # with counters, completeness, provenance
page = store.query(Query(streams=["uart-0"], types=["uart.chunk"],
                         clock=Clock("host-monotonic", "forgem-process", 0),
                         t_range=(a, b), seq_range=None, limit=10_000, cursor=None),
                   cancel=token)
page.items | page.blocks, page.next_cursor, page.completeness, page.loss, page.provenance
for item in store.replay(query, cancel=token): ...           # recorded observations in stored order
```

- `limit` has a hard maximum (proposed 100,000 items or 16 MiB per page). Cursors are opaque and stable across reopen.
- **Time-range rules:**
  - A time-range filter needs every selected stream on the same clock, or an explicit `alignment=` mapping.
  - Otherwise the query raises `QueryRefused` with the domains named.
  - Aligned results carry both the original and the derived time, plus the uncertainty.
- Every page reports completeness: `complete`, `partial` (interrupted, cancelled) or `truncated`, with reasons and the counters in force. Truncated data never yields an exact count. This matches the Checker's lower-bound rule.
- **Four distinct things, named as such everywhere:**
  1. *Observation replay*: re-emit recorded items in stored order. Implemented in M4.3.
  2. *Timeline reconstruction*: views redraw from queries. M4.4.
  3. *Re-execution*: run the firmware again, which makes a new record.
  4. *Deterministic simulator replay*: QEMU record/replay, Renode determinism. Not Phase 04 (QEMU-02, REN-04).

  The UI and docs never say that replaying records reproduces execution.

## 8. Producers and consumers

### M4.2 producers

Each producer keeps its existing semantics.

| Producer | Input | Output |
|---|---|---|
| UART and semihosting importer | `.bin`/`.idx` | `event` `uart.chunk` with `bulk-block` refs; `host-monotonic` ns; byte-exact |
| Renode trace importer | ReTrace v5 | `bulk-block` stream on `instruction-order`. Item counts agree with `scan_trace`. The PC index is derived. The parser is shared with `assertions.scan_trace` without changing the Checker's API |
| Peripheral log importer | Renode 1.17.1 log | `event` on `renode-virtual`. The time of day goes in `observed_times`. Unparseable lines are rejected and counted |
| GDB observations importer | Format 1 | Stop events (`host-monotonic`). Values only under the `gdb-values` category, which is already consented |
| Live sampler adapter | `Sampler` rounds | Sampled `event` with a round read window and an `evicted` counter (M4.2 implementation clarification below) |
| RTOS sampler adapter | `RtosSampler` | `rtos.current-task.sample`, `rtos.tick.sample`, and a derived `change-observed` stream |
| Fixture producer | Tests | `fixture` provenance (test-authored data); never shown as real |

M4.2 implementation clarification for review: the core's `SampledSeries` requires a
fixed-period sample position, which the existing sequential, variable-latency reads
cannot honestly supply. A sampled event per round carries its `t_window`, request time,
sequence and epoch; individual channel values share that acquisition window without
claiming simultaneity. This does not replace the columnar shapes for future periodic
acquisition. A round interrupted by a stop, reset or read failure is counted and not
committed as if all reads completed. The legacy CSV serialization is unchanged for
equivalent committed inputs. RTOS tick counters that decrease start another sampled tick
epoch rather than assuming a wrap or computing a rate across an unknown discontinuity.

Not in Phase 04:

- QEMU trace events
- FreeRTOS trace hooks, Zephyr CTF, SWO, ITM and RTT (TRACE-02)
- VCD and FST import (WAVE tasks)
- sigrok (LA tasks)
- pcapng (NET tasks)
- physical collectors (HW tasks)

The descriptor fields above are chosen so these can be added as producers without a schema change
(research table §10).

### Consumers

| Consumer | Milestone | Behaviour |
|---|---|---|
| Session Records view (`forgem/ui/records_view.py`) | M4.4 | A stream list per record, showing clock, provenance, completeness and loss |
| Logic Analyzer offline timeline (`forgem/ui/analyzer.py` `ScopeView`) | M4.4 | Draws recorded series and transitions from queries |
| Live views | M4.2 or M4.4 | Read through `latest` consumers |
| Checker | M4.3 | May read through queries, but its results must stay identical (EVT-AC17) |
| CLI | M4.3 | `forgem records streams` and `forgem records query`, proposed as additions to the approved `records` group (owner decision D4) |

Future studios (RTOS Trace, Waveform, Logic Analyzer decoders, Firmware Verification, Network)
consume the same `EventStore` API.

## 9. First GUI consumers (M4.4, proposed)

Apply the Cobalt design system (`DESIGN.md`) and the premium-ui skill when this is implemented.
The application shell is not redesigned. The plan:

- **Session Records**
  - Adds a **Streams** section to the record detail: name, shape, clock (domain, scope, epoch), provenance class, completeness, and loss counters with plain wording.
  - States: loading, no streams, stream truncated, loss not measurable, newer schema (read-only), invalid record.
  - Built from existing production components and semantic tokens only.
- **Timeline (offline mode of the Logic Analyzer scope)**
  - One lane group per clock; lanes in different clocks are never drawn on one axis without a mapping.
  - The axis label names the clock and its unit.
  - Zoom and pan request bounded pages through `LatestLoad`, and stale results are dropped.
  - The cursor shows the original timestamp, its clock and provenance.
  - Gaps, truncation and eviction are drawn as markers.
  - Decimated rendering keeps min/max per pixel and says so in the tooltip.
  - Cancel stops an expensive query.
  - Alignment status is visible ("No alignment between these clocks").
- No mock timeline ships. Until M4.4 passes, no view claims the capability.
- Responsiveness uses the existing 0.25 s bound and timer-gap method (`tests/test_tool_discovery_async.py`).
- UI contracts (`scripts/check_ui_contracts.py`) and dark and light screenshots must pass.

## 10. Ecosystem compatibility (research)

Access results: **"search"** means read from search-result text, page not opened. **"API"**
means read through the GitHub API. Nothing below was installed, and no integration is claimed.

| Ecosystem | Source and version | Access | Implication for the model |
|---|---|---|---|
| Renode execution tracing | renode.readthedocs.io execution-tracing (latest docs, not 1.17.1-specific); the regression test `tests/unit-tests/execution-tracing.robot`; the reader `tools/execution_tracer/execution_tracer_reader.py` | search | Binary PCAndOpcode is documented. The byte layout comes from the reader source and the existing `scan_trace` tests on 1.17.1; it is not documentation. Keep the raw file authoritative |
| QEMU tracing | `docs/devel/tracing.rst` (QEMU 10.0 in Debian sources; earlier versions vary) | search | Backends are chosen at build time (log, simple, ftrace, dtrace, UST). The simple backend writes binary files read by `simpletrace.py` and records string arguments as pointers. ForgeM's pinned xPack QEMU 9.2.4 backends are **unverified**. A future producer must probe them, not assume them (QEMU-02) |
| Perfetto | perfetto.dev/docs/concepts/clock-sync | search | Each packet has a clock ID, plus ClockSnapshot packets, and conversion happens at import using the nearest snapshot. Non-monotonic domains are excluded as sources. The mapping object in §4 is compatible |
| CTF 2 / CTF 1.8 | diamon.org/ctf (CTF2-SPEC-2.0, March 2024; v1.8.3) | search | Self-described binary streams with metadata. Babeltrace 2 reads CTF 1.8 and 2 (CTF 2 support from 2.1). Stream, clock-class and packet concepts map to stream descriptors and clocks |
| Babeltrace 2 | man7.org babeltrace2-intro(7) | search | A possible offline converter; not a dependency |
| Zephyr tracing | docs.zephyrproject.org/latest/services/tracing | search | The CTF backend over UART, USB, POSIX and RAM needs the TSDL `metadata` file. Future importer through CTF |
| FreeRTOS | freertos.org/rtos-trace-macros.html | search | Trace hook macros (for example `traceTASK_SWITCHED_IN`) give *executed* scheduler events. This is why sampled data must never use the scheduler-event type |
| VCD | IEEE 1364-2005 §18 (standard not opened) | not opened | `transition-series` with `hdl-sim` timescale |
| FST, GTKWave | gtkwave.github.io/gtkwave/intro/formats.html | search | Block-based with fast random access. No standalone specification was found; the reference is the GTKWave source `fstapi.c`. Future import through a library, decided by license review |
| Surfer | CAV 2025 paper and project README | search | Reads VCD, FST and GHW. A possible external viewer for exports |
| sigrok | sigrok.org wiki, libsigrokdecode 0.5.x API | search | srzip is ZIP-based. The decoder C API changed incompatibly at 0.5.0. Decoders are Python (GPL). Keep any binding optional (LA tasks, license review) |
| pcapng | draft-ietf-opsawg-pcapng-06 (Sept 2026, Internet-Draft, not an RFC) | search | Block structure with per-interface timestamp resolution. `bulk-block` and descriptor clock resolution fit. No RFC number is claimed |
| Verilator | cocotb simulator docs; Verilator FAQ | search | VCD, FST and (5.042+) SAIF output, one format per build. Waveform import goes through VCD and FST |
| SystemC | Accellera SystemC 3.0.0 Doxygen (`sc_create_vcd_trace_file`) | search | Proof-of-concept library docs, not the IEEE 1666 text. VCD output again |
| SQLite | sqlite.org/wal.html | search | WAL since 3.7.0; network-filesystem caveat. The source header disclaims copyright (public-domain dedication) |

The full list with URLs is in `.forgem/development/evidence/m4-0/SOURCES.md`.

## 11. Security and privacy (proposed)

| Threat | Control |
|---|---|
| Malformed or hostile imported files (traces, logs, future CTF, VCD, pcapng) | Parsers are pure Python on bytes. They enforce per-item, per-block and total size caps and nesting and count limits, and run with a cancel token. They never `eval` and never execute decoders. A parse error rejects the item or refuses the stream; it never claims completeness. Seeded fuzz tests |
| Resource exhaustion | Bounded queues, an in-flight budget, a page cap, and an index budget counted in the project budget. Index building is cancellable and resumable |
| Oversized or forged indexes | Version, source SHA-256 and size checks before use. A mismatch means "stale", then rebuild or refuse |
| Path traversal, symlinks, junctions | Only `RecordStore` and `fsafe` write. Index files are portable components inside `.forgem/sessions/.derived/`. **Windows writes stay refused** |
| Interrupted writes | Index files are written to a temporary name and renamed. A crash leaves a stale or absent index, never a wrong one. Interrupted records stay interrupted |
| Invalid manifests or schemas | Kept and listed. Newer schemas are read-only. Nothing is deleted |
| Sensitive UART and GDB values | Recording consent and categories gate persistence. Live consumers keep data in memory only. Exports carry the privacy category, and CI uploads only test-authored, deterministic evidence |
| Recording without consent | No event stream persists unless the ADR 0011 effective settings allow its category for that run |
| Untrusted extension producers | Not loaded in Phase 04. When EXT tasks add them, producers are validated as untrusted input and run with the same caps |

A threat-model row is added only when the controls exist (the M4.3 and M4.5 precedent from ADR
0011). Until then, `docs/security/THREAT_MODEL.md` lists the work under "Not covered yet".

## 12. Proposed EVT-01 acceptance criteria

Stable IDs. **Approved in principle (D2, 30 December 2026); review clarifications R1–R10 are
owner-approved, R11 is deferred to M4.3, and performance targets are provisional until M4.3.**
Verification methods use the registry's evidence types.

| ID | Criterion | Milestone | Verification |
|---|---|---|---|
| EVT-AC1 | Typed shapes (event, span, sampled-series, transition-series, bulk-block) and stream descriptors exist in a Qt-free package | M4.1 | unit_tests; source_inspection (architecture import test) |
| EVT-AC2 | Every descriptor and persisted item carries `evt_schema`. Newer versions open read-only with an explanation; older ones are read by adapters and never rewritten | M4.1, M4.3 | unit_tests |
| EVT-AC3 | Invalid descriptors are refused, and invalid items are rejected and counted by reason. Seeded fuzz tests raise no undefined exception | M4.1 | unit_tests |
| EVT-AC4 | Each stream names one clock (domain, scope, epoch, unit, resolution) or `unknown`. Timestamps are integers and optional. Comparing or merging across clocks without a mapping is refused | M4.1 | unit_tests |
| EVT-AC5 | Wraparound is unwrapped only when provably unambiguous. Otherwise a discontinuity is recorded and the epoch increments. Values from different epochs are never compared | M4.1 | unit_tests |
| EVT-AC6 | An alignment mapping records model, anchors, uncertainty, method and validity. Original timestamps are kept. No production mapping is fabricated | M4.1 | unit_tests; documentation |
| EVT-AC7 | `seq` is strictly increasing per stream, and gaps are reported. Cross-stream merge happens only on one shared, time-ordered clock, with ties reported as unordered. `ingest_seq` is labelled arrival order | M4.1 | unit_tests |
| EVT-AC8 | Provenance uses a closed vocabulary. Derived streams list inputs and assumptions. Sampled RTOS data is never typed as scheduler events. Sample share is never called CPU utilization in code, UI or docs | M4.1, M4.2, M4.4 | unit_tests; gui_widget; documentation |
| EVT-AC9 | Per-stream, per-consumer and per-session memory bounds are configurable. A flood test shows queued items and bytes never exceed them | M4.1 | unit_tests; performance |
| EVT-AC10 | Pausable producers block, and live producers never block the engine or the raw writer. A slow consumer never causes loss in a saved artifact or in another consumer | M4.1, M4.2 | unit_tests; real_engine |
| EVT-AC11 | The counters in §5 exist, with the invariants tested. `loss_measurable: false` carries a reason; loss is never reported as zero when unknown | M4.1, M4.2 | unit_tests |
| EVT-AC12 | Cancellation stops producers and queries within the proposed 0.5 s, and shutdown drains for at most 2 s. Thread and file-descriptor counts return to baseline. ENG-01 ownership tests stay green | M4.1, M4.5 | unit_tests; real_process |
| EVT-AC13 | A documented in-process producer and consumer registration API exists. Third-party producers are treated as untrusted input. No plugin loading | M4.1 | unit_tests; documentation |
| EVT-AC14 | Importers for UART, semihosting, ReTrace v5, the Renode 1.17.1 peripheral log and GDB observations format 1 round-trip test-authored fixtures exactly (bytes, item counts equal to `scan_trace`) | M4.2 | unit_tests; real_engine |
| EVT-AC15 | Live samplers publish through the model. Eviction is counted and shown, and round read windows are recorded. The existing CSV stays byte-compatible, and metadata goes in a versioned export | M4.2 | unit_tests; gui_widget |
| EVT-AC16 | RTOS sample, tick and derived change-observed streams keep their semantics. The window mismatch between `counts` and `timeline` is fixed or disclosed | M4.2 | unit_tests; documentation |
| EVT-AC17 | Schema-1 records are byte-identical after import and indexing (hash test). Checker results are identical (`comparable()`). `forgem records check` is unchanged | M4.2, M4.3 | unit_tests; real_engine |
| EVT-AC18 | The M4.3 benchmark runs on the planned workloads and platforms. Results and the storage decision are recorded in ADR 0003 | M4.3 | performance; hosted_ci; documentation |
| EVT-AC19 | Persistence follows ADR 0011: consent and categories, caps and budget (indexes included), pinning, retention, removal with the record. Windows writes are refused | M4.3 | unit_tests; hosted_ci |
| EVT-AC20 | Derived indexes are rebuildable and never authoritative. Deleting and rebuilding gives identical query results. Stale or corrupted indexes are detected and never trusted | M4.3 | unit_tests |
| EVT-AC21 | `kill -9` during ingest or indexing leaves a consistent reopenable state. Partial data is labelled partial, and nothing claims completeness falsely | M4.3 | real_process |
| EVT-AC22 | The query API offers stream enumeration, type, source, clock-valid time and seq filters, bounded pages, cursors and cancellation. Each page carries completeness, loss and provenance. The §6 targets are met or the measured values are owner-reviewed | M4.3 | unit_tests; performance |
| EVT-AC23 | Observation replay reproduces the stored item sequence exactly (hash). Docs and UI distinguish replay from re-execution and simulator replay | M4.3, M4.4 | unit_tests; documentation |
| EVT-AC24 | Session Records shows streams with clock, provenance, completeness and loss, loaded off the GUI thread | M4.4 | gui_widget; screenshot_capture |
| EVT-AC25 | The offline timeline shows lanes per clock, zoom, pan and cursor with the original timestamp, loss and truncation markers, and an alignment-status message. Navigation cancels stale queries | M4.4 | gui_widget; screenshot_capture |
| EVT-AC26 | The GUI event-loop gap stays ≤ 0.25 s while querying W1 to W3. Decimation is labelled and keeps extremes | M4.4 | gui_widget; performance |
| EVT-AC27 | Cobalt components and tokens are used, UI contracts pass, and dark and light screenshots exist | M4.4 | gui_widget; screenshot_capture |
| EVT-AC28 | Importers enforce caps and confinement, execute no code, and fail closed. Fuzz corpora are kept | M4.2, M4.3 | unit_tests |
| EVT-AC29 | Event persistence respects consent and categories. In-memory consumers persist nothing without consent. CI uploads only test-authored, deterministic evidence | M4.3, M4.5 | unit_tests; hosted_ci |
| EVT-AC30 | The pinned hosted Ubuntu engine job records Renode (UART, trace, peripheral) and QEMU (UART, GDB) runs and reads them through the event layer. Linux only is claimed | M4.5 | real_engine; hosted_ci |
| EVT-AC31 | The portable suite passes on Ubuntu, macOS and Windows with Python 3.10 and 3.12. A test shows Windows recording still refused | M4.5 | hosted_ci |
| EVT-AC32 | User guide, developer schema reference, known issues, capability matrix and threat-model row are updated. ADR 0003 is Accepted with measurements | M4.5 | documentation |
| EVT-AC33 | Limitations are stated: no hardware, no native Windows or macOS engines, no recording on Windows, no production clock mapping | M4.5 | documentation |

EVT-01 becomes VERIFIED, and ADR 0003 Accepted, only when every criterion has current evidence
on the tested commit.

### Traceability to the recovered requirements

| Recovered requirement | Criteria |
|---|---|
| Unified schemas, versioned formats | AC1, AC2, AC3 |
| Provenance | AC8, AC14, AC16 |
| Multiple clock domains; timestamp units and resolution | AC4, AC5, AC6 |
| Sequence numbers and ordering | AC7 |
| Streaming ingestion, bounded queues | AC9, AC10 |
| Loss accounting, truncation reporting | AC11, AC15, AC22 |
| Indexing and querying | AC18, AC20, AC22 |
| Cancellation, resource management | AC12, AC9, AC26 |
| Offline replay | AC23 |
| Cross-source correlation | AC6, AC7, AC25 (only with valid shared clocks or mappings) |
| Extensible producers and consumers | AC13, §8, §10 |
| Future high-volume trace and waveform workloads | AC18, AC22, AC26; the series and bulk shapes |

### M4.0 final review (M4.1 gate, 30 December 2026)

Each criterion was checked against the recovered requirements supplement, the product vision and
ADR 0011. **Outcome:** no criterion weakens an existing requirement or excludes a future
engineering domain, so M4.1 proceeded under the conditional authorization. The clarifications
below tighten or make explicit what the criteria already implied. **R1–R10 were approved by the
owner on 30 December 2026. R11 is deferred until M4.3.** None relaxes a criterion.

| ID | Clarification | Affects |
|---|---|---|
| R1 | `Provenance.represents` is required for `imported` and `fixture` streams, so an imported execution trace keeps its executed semantics and fixtures are never mistaken for real data | AC8 |
| R2 | Thread safety is stated explicitly: every public session, writer, subscription and token operation is safe from any thread, and the flood and cancellation tests run concurrent producers and consumers | AC9, AC12 |
| R3 | Converting a time outside a mapping's validity range is refused (`OutsideValidity`). There is no extrapolation | AC6 |
| R4 | Lossless subscriptions are allowed only on pausable streams. Wildcard subscriptions are `latest` only. Otherwise a live producer could be blocked, or a lossless consumer could lose data | AC10 |
| R5 | Transition columns may be wider than 64 bits and can carry a mask column, for VCD and FST 4-state values and wide vectors (EL-02, HDL) | AC1 |
| R6 | Items carry an `epoch`. `discontinuity()` increments it, and items with a stale or future epoch are rejected as `clock` | AC5 |
| R7 | Decimation belongs to the GUI consumer (AC26, M4.4). The core never decimates, so no data is silently reduced | AC9, AC26 |
| R8 | Test-authored, deterministic fixtures live in `tests/event_fixtures.py`, not in a production `fixtures.py` module | §13 M4.1 scope |
| R9 | The core starts no queue threads. Bounds come from admission control: the subscription budgets must fit each stream's queue and the session budget. Bytes are counted per queued copy | AC9, AC12 |
| R10 | Counters `aborted` (timeout or cancellation), `unrouted` (accepted with no subscriber) and `abandoned` (still queued at close) are added. `persisted` is `None` until M4.3. Writes after close are counted as `late`, not as `captured` | AC11 |
| R11 | **For owner decision at M4.3:** the W1 "index ≤ 25 %" target has an ambiguous denominator. The existing UART `.idx` is 28 times the `.bin` with 1-byte chunks, so the target must name the raw-byte or the item-count basis before it can be measured | AC18, AC22 |

**Exact approved R2 wording:** "Thread safety is stated explicitly: every public session, writer,
subscription and token operation is safe from any thread, and the flood and cancellation tests run
concurrent producers and consumers."

Further decisions recorded during M4.1:

- **Wrapping clocks:** a wrapping clock carries raw readings below `wraps_at`. Unwrapped values are
  written on the same clock with `wraps_at=None`.
- **Item types:** an item type must equal its stream's category or start with `category + "."`.
- **Derived inputs:** derived streams may use only session streams or declared artifact files as
  inputs. An artifact input makes the semantic basis unknown, and a reserved RTOS or utilization
  category then fails closed.
- **Write results:** `write` returns a result (`accepted`, `rejected`, `aborted` or `late`) and
  never raises for flow conditions. This replaces the earlier `WriteTimeout` exception plan.
- **AC12 timings:** 0.5 s for cancellation and 2 s for the drain stay provisional. They are
  justified by the existing `FAST_S` (0.25 s) and `GRACE_S` (3.0 s) lifecycle bounds.

#### Engineering acceptance checks

`tests/test_events_resources.py` adds 12 focused checks for buffer ownership, memory accounting
and shutdown, in addition to the model, clock, stream and architecture suites:

- **Buffer ownership:** bytes-like inputs are measured through `memoryview.nbytes`, never through
  a potentially misleading `len()`. Oversized buffers are refused before a copy is allocated;
  accepted buffers become immutable `bytes`. Nested payloads are tuples, scalars, `bytes` and
  read-only mappings, so producer mutation cannot change a queued item and consumers share one
  immutable item.
- **Memory accounting:** `nbytes` includes the item object, frozen payload graph (including
  mapping keys and proxy), columns, metadata and per-delivery overhead. `tracemalloc` checks
  metadata-heavy events, nested events, spans and columnar items, and verifies that taking,
  evicting and closing release retained payloads.
- **Shutdown:** eight concurrent `close()` callers receive the same report; a blocked writer wakes
  as `aborted` with `session-ended`, and a blocked reader receives `StreamEnd`. Cancellation
  callbacks may re-enter the session without deadlock, and zero-drain close does not wait for an
  idle consumer.

#### Per-criterion traceability

| ID | Recovered requirement | Milestone | Verification | Checkpoint status |
|---|---|---|---|---|
| EVT-AC1 | Unified schemas; future high-volume trace and waveform workloads | M4.1 | unit_tests; source_inspection | Local evidence |
| EVT-AC2 | Versioned formats | M4.1, M4.3 | unit_tests | In-memory part done; persisted part in M4.3 |
| EVT-AC3 | Unified schemas (validation) | M4.1 | unit_tests (seeded fuzz) | Local evidence |
| EVT-AC4 | Multiple clock domains; timestamp units and resolution | M4.1 | unit_tests | Local evidence |
| EVT-AC5 | Multiple clock domains (wraparound, resets, discontinuities) | M4.1 | unit_tests | Local evidence |
| EVT-AC6 | Cross-source correlation (explicit alignment and uncertainty) | M4.1 | unit_tests; documentation | Local evidence |
| EVT-AC7 | Sequence numbers and ordering | M4.1 | unit_tests | Local evidence |
| EVT-AC8 | Provenance | M4.1, M4.2, M4.4 | unit_tests; gui_widget; documentation | Model accepted; M4.2 producer provenance hosted-verified; final UI in M4.4 |
| EVT-AC9 | Bounded queues; resource management | M4.1 | unit_tests; performance | Local evidence |
| EVT-AC10 | Streaming ingestion (backpressure, overflow policy) | M4.1, M4.2 | unit_tests; real_engine | Core and M4.2 producers hosted-verified; real engines on Linux only |
| EVT-AC11 | Loss accounting; truncation reporting | M4.1, M4.2 | unit_tests | Core and M4.2 producer accounting hosted-verified; source-side loss stays unknown |
| EVT-AC12 | Cancellation; resource management | M4.1, M4.5 | unit_tests; real_process | Core done; process evidence in M4.5 |
| EVT-AC13 | Extensible producers and consumers | M4.1 | unit_tests; documentation | Local evidence |
| EVT-AC14 | Provenance; streaming ingestion (importers) | M4.2 | unit_tests; real_engine | Five read-only importers hosted-verified; record import unavailable on Windows |
| EVT-AC15 | Loss accounting (sampler eviction, windows) | M4.2 | unit_tests; gui_widget | Publication, read windows, export and widget tests hosted-verified |
| EVT-AC16 | Provenance (RTOS semantics) | M4.2 | unit_tests; documentation | Retained-window tests hosted-verified; FreeRTOS engine evidence is local Linux only |
| EVT-AC17 | Versioned formats (backward compatibility) | M4.2, M4.3 | unit_tests; real_engine | Raw-artifact and Checker parity verified; index parity in M4.3 |
| EVT-AC18 | Indexing; high-volume workloads | M4.3 | performance; hosted_ci; documentation | Not started |
| EVT-AC19 | Resource management (persistence under ADR 0011) | M4.3 | unit_tests; hosted_ci | Not started |
| EVT-AC20 | Indexing (derived, rebuildable) | M4.3 | unit_tests | Not started |
| EVT-AC21 | Resource management (crash consistency) | M4.3 | real_process | Not started |
| EVT-AC22 | Indexing and querying; truncation reporting | M4.3 | unit_tests; performance | Not started |
| EVT-AC23 | Offline replay | M4.3, M4.4 | unit_tests; documentation | Not started |
| EVT-AC24 | Extensible consumers (Session Records) | M4.4 | gui_widget; screenshot_capture | Not started |
| EVT-AC25 | Cross-source correlation (timeline per clock) | M4.4 | gui_widget; screenshot_capture | Not started |
| EVT-AC26 | Cancellation; high-volume workloads (decimation) | M4.4 | gui_widget; performance | Not started |
| EVT-AC27 | Extensible consumers (design system) | M4.4 | gui_widget; screenshot_capture | Not started |
| EVT-AC28 | Unified schemas (untrusted input) | M4.2, M4.3 | unit_tests | Confined-reader and malformed-input tests verified on POSIX; index security in M4.3 |
| EVT-AC29 | Resource management (consent, privacy) | M4.3, M4.5 | unit_tests; hosted_ci | Not started |
| EVT-AC30 | Streaming ingestion (real engines) | M4.5 | real_engine; hosted_ci | Not started |
| EVT-AC31 | Versioned formats (portability) | M4.5 | hosted_ci | Not started |
| EVT-AC32 | All (documentation) | M4.5 | documentation | Developer reference started |
| EVT-AC33 | All (stated limitations) | M4.5 | documentation | Not started |

The M4.1 tests passed on this Linux host and then on all six portable hosted jobs on `c9b9971`
(run `52757385220`). Multi-milestone criteria still require their later persistence, producer,
GUI and real-process evidence; this hosted result does not complete them or make EVT-01 VERIFIED.

**Future domains:** the closed clock domains (`rtos-tick`, `hdl-sim`, `sample-index`,
`device-local` and `target-cycle`), the series and bulk shapes, and R5 keep RTOS traces, digital
and analog signals, HDL simulation, physical instruments, network captures and debugger
observations representable. None of them is implemented.

#### Preliminary M4.1 measurements

These are measured, but in memory only. They do not replace the M4.3 storage benchmark. The
recorded file is `.forgem/development/evidence/m4-1/bench-event-core.json`, from Python 3.13.5 on
Linux 6.12 with 20 logical CPUs.

| Workload | Result |
|---|---|
| 200,000 discrete events, one producer and one lossless consumer | about 199,000 items/s |
| 200 bulk blocks of 10,000 samples × 4 channels | construction 0.111 s; routing 0.0020 s. Blocks are routed by reference, so this is routing cost, not copying |
| Four concurrent producers, 200,000 items, one lossless and one `latest` consumer | about 112,000 items/s; the lossless consumer received all 200,000 items |
| Sustained overflow: 200,000 items from a live producer into a 1,000-item `latest` consumer that never reads | 199,000 drops counted; peak 1,000 items and 564,000 accounted bytes; tracemalloc peak about 198 KB; worst write 0.29 ms |
| Cancellation under load | median 0.286 ms, maximum 0.539 ms (provisional bound 500 ms) |
| Shutdown | 1.187 ms with an active consumer; 2000.258 ms with an idle consumer, which is the 2 s drain bound plus 0.258 ms of timer overshoot |
| Threads | 1 before and 1 after |

### Downstream dependencies

These are preserved and unchanged in the registry.

| Task | What it needs from EVT-01 |
|---|---|
| VS-02 (phase 07) | Executed-event streams, spans, the query API |
| TRACE-02 | Producers for FreeRTOS and Zephyr, CTF and Perfetto round trips, and clock and loss documentation |
| QEMU-02 | Producer registration and the clock reservation for QEMU virtual time |
| SERIAL-01 | UART stream type and the export and reopen path |
| EL-02 | The `hdl-sim` and analog series shapes and the synchronization model |
| NET-02 | `bulk-block` and the pcapng clock resolution |

TRACE-02 is registered in phase 04 but is not in the owner's M4.0–M4.5 structure (decision D1).

## 13. Milestones and dependencies

```
M4.0 design (this page) ──► M4.1 model + streaming core ──► M4.2 producers/importers ──► M4.3 storage, index, query ──► M4.4 GUI consumers ──► M4.5 final acceptance
                                         └──────────── M4.3 benchmark harness on test-authored, deterministic workloads may start after M4.1 (separate files) ──┘
```

| Milestone | Delivers | Exit criteria |
|---|---|---|
| M4.1 | `forgem/core/events/` model, validation, clocks, ordering, queues, counters, cancellation, mapping object; fixtures; developer reference | AC1–AC13 pass locally and on all six portable hosted jobs. No behaviour change elsewhere (full suite) |
| M4.2 | Importers and live adapters; sampler eviction and window fix; versioned metadata export | AC14–AC17 and AC28 (importers) pass. Real records from the pinned engine job import exactly |
| M4.3 | Benchmark, storage decision (ADR 0003 update), derived indexes, query and replay, CLI additions | AC18–AC23 and AC29 pass. Benchmark results committed |
| M4.4 | Session Records streams and the offline timeline | AC24–AC27 pass with screenshots and timer-gap evidence |
| M4.5 | Real-engine and cross-platform acceptance, docs, map | AC30–AC33, and every criterion mapped to current evidence |

### Exact recommended M4.1 scope

**In scope:**

- New modules `forgem/core/events/__init__.py`, `model.py` (shapes, descriptors, validation), `clocks.py` (domains, epochs, wraparound, mappings, comparison refusal), and `streams.py` (session, writer, queues, policies, counters, cancel token, consumer subscription). Test-authored, deterministic fixtures live in `tests/event_fixtures.py` (R8).
- New tests `tests/test_events_model.py`, `tests/test_events_clocks.py` and `tests/test_events_streams.py`, with seeded fuzz and flood tests and thread and descriptor leak checks.
- Architecture checks in `tests/test_events_architecture.py`: no Qt, no filesystem and no pickle in `forgem.core.events`. They reuse the `tests/test_architecture.py` scanner in a separate file, so CORE-02's CURRENT verification, which pins `tests/test_architecture.py`, is unchanged.
- A developer reference section on the schema.
- Registry and handoff updates.

**Out of scope:** importers, sampler changes, storage, GUI, CLI, schema 2, any dependency, and Windows recording.

## 14. Risks

| Risk | Mitigation |
|---|---|
| Over-general model slows Phase 04 | Five shapes only. Producers outside Phase 04 are checked against the descriptor on paper (§10), not implemented |
| Per-item overhead in Python for 10^7–10^8 samples | Columnar blocks and byte references; M4.3 measurement before choosing storage |
| Renode peripheral log format is undocumented | Pinned to 1.17.1, unparseable lines counted, raw file kept |
| Schema 2 forces older ForgeM to read-only | Introduced only if needed (D3); existing `newer` behaviour is tested |
| Derived index treated as truth | Source hash and version checks, rebuild-equivalence test (AC20) |
| Clock mappings requested before they can be measured | Mapping object only; production mappings deferred to tasks that can measure uncertainty |
| Windows event-loop stall makes GUI timing flaky | Tracked separately (QA-01 maintenance proposal); bounds unchanged |
| GPL decoders or large columnar libraries | Not added. Separate license and owner decision |

## 15. Owner decisions requested

| ID | Question | Recommendation |
|---|---|---|
| D1 | TRACE-02 is registered in phase 04. Keep it outside M4.0–M4.5 as follow-on work after EVT-01 is verified, or add it to Phase 04? | Keep outside; start after M4.5 |
| D2 | Approve the EVT-AC1–AC33 criteria (and the proposed performance targets) as the EVT-01 acceptance definition? | Approve, with targets confirmed at M4.3 |
| D3 | Allow session manifest schema 2 if M4.2 or M4.4 needs a persisted event artifact kind (older ForgeM opens such records read-only)? | Allow, only when needed |
| D4 | Add `forgem records streams` and `forgem records query` to the approved `records` command group in M4.3? | Approve |
| D5 | Rule out new storage dependencies (Arrow, Parquet) for Phase 04 unless the benchmark shows SQLite or chunked binary fail the targets? | Rule out by default |

## Sources

See `.forgem/development/evidence/m4-0/SOURCES.md` for every URL with its access result. Primary:
[Renode execution tracing](https://renode.readthedocs.io/en/latest/advanced/execution-tracing.html),
[QEMU tracing](https://sources.debian.org/src/qemu/1%3A10.0.3%2Bds-2/docs/devel/tracing.rst),
[Perfetto clock sync](https://perfetto.dev/docs/concepts/clock-sync),
[CTF](https://diamon.org/ctf/),
[Zephyr tracing](https://docs.zephyrproject.org/latest/services/tracing/index.html),
[FreeRTOS trace macros](https://FreeRTOS.org/rtos-trace-macros.html),
[GTKWave formats](https://gtkwave.github.io/gtkwave/intro/formats.html),
[pcapng draft 06](https://www.ietf.org/archive/id/draft-ietf-opsawg-pcapng-06.html),
[SQLite WAL](https://www.sqlite.org/wal.html).
