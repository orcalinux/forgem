# Architecture

## Layers

| Package | Responsibility |
|---|---|
| `forgem.core` | Projects/settings, builder, tools, ELF analysis, simulation and search |
| `forgem.core.events` | Qt-free, filesystem-free event model, clocks and bounded in-memory streaming (EVT-01, M4.1) |
| `forgem.debug` | GDB/MI, FreeRTOS adapters and live-memory acquisition |
| `forgem.svd` | CMSIS-SVD parsing and register semantics |
| `forgem.packs` | Pack metadata, installation and resolution |
| `forgem.importers` | uVision conversion |
| `forgem.engines` | Simulation engine adapters (Renode, QEMU), registry, session lifecycle and ports |
| `forgem.ui` | Qt Widgets presentation and UI workers |
| `forgem.docs_site` | Qt-free stable Help routes and resource discovery |

Core operations remain usable from the CLI without importing GUI modules.
The dependency direction is recorded in [ADR 0001](../decisions/0001-modular-monolith.md) and
checked by `tests/test_architecture.py`; simulators follow [ADR 0002](../decisions/0002-engine-adapters.md).

## UI and commands

`design.py` defines tokens; `themes.py` builds QPalette/QSS/proxy styles.
`widgets.py`, `tabs.py` and `message.py` own shared components.
`MainWindow._make_actions` defines production QActions. `actions.py` registers
those same objects with stable IDs, descriptions, categories and Help routes.
Menus, toolbars and Command Palette reuse them.

Shortcut overrides are checked and persisted in Settings. Context-specific
operations can use distinct actions; reuse only identical semantics.

## Visualization

```mermaid
flowchart TB
    A[GDB stopped reads / memory side channels] --> B[Interpretation: ELF symbols, SVD, typed signals]
    B --> C[Models: bounded traces / snapshots]
    C --> D[Qt waveform and technical views]
    D --> E[Interaction and configuration]
    C --> F[Measurement export]
```

`LiveHub` shares a sampler among analyzer and RTOS graphs. Do not add independent
polling loops inside widgets. Acquisition uses background connections; GDB halted
reads and live side channels have different prerequisites.
Preserve MMIO safety metadata, re-resolve named signals after target/build changes
and distinguish host timestamps from target clocks.

Configuration profiles and recorded samples are separate persistence formats.
See [documentation architecture](documentation.md) for the isolated Help renderer.

## Event model

`forgem.core.events` is the shared event core from EVT-01 ([ADR 0003](../decisions/0003-event-model.md),
still Proposed). M4.1 delivers the in-memory core; M4.2 adds producer adapters and
read-only artifact importers. Persistence, indexes, queries and unified
GUI consumers belong to M4.3–M4.4 ([Phase 04 specification](phase-04-specification.md)).

The package imports only itself and `forgem.core.records`. It uses no Qt, no filesystem and no
pickle. `tests/test_events_architecture.py` checks all three, reusing the import scanner of
`tests/test_architecture.py`.

### Producer adapters (M4.2 local review)

`debug.live.Sampler` owns an `EventSession` for each acquisition context, without
opening a second transport. A round is a sampled `Event` with a request time and a
read window in integer host-monotonic nanoseconds, with the host clock's
reported resolution rounded up to whole nanoseconds. Pacing measures elapsed
round duration with the high-resolution performance counter, independently of
the stored observation clock. Variable acquisition intervals
make a fixed-period `SampledSeries` inappropriate. Sequential reads are not
simultaneous. Retention eviction and subscriber delivery loss have separate counters,
neither measures source loss. The session shares a conservative 384 MiB retained-data
reservation between signal and RTOS histories, in addition to the event-core
queue budget and the original per-ring limits. Packed immutable read windows
are shared by all participating traces. The bound is not a process RSS limit;
consumer/view/export snapshots have independent lifetimes. The RTOS adapter publishes task identity samples, tick
samples and derived observed changes, never scheduler events. `request_stop()` stays
non-blocking; `dispose()` closes the event session without waiting for a transport.

`core.event_import.ArtifactImporter` registers one pausable producer on a caller's
session. Subscribe before running it on a caller-owned worker; it creates no thread.
For finalized schema-1 records `RecordStore.open_verified_artifact()` opens confined
regular files, verifies lengths and hashes in bounded chunks, and checks for modification
during the read. Import emits immutable items with raw artifact references and distinct
clock scopes. Check the import report before treating delivered data as complete;
already delivered items may precede an integrity failure or cancellation.
See the M4.2 evidence record for supported format variants and limitations. There is no
event index or new record format.

### Shapes

| Shape | Class | Use |
|---|---|---|
| `event` | `Event` | One discrete occurrence with an optional time and a frozen payload |
| `span` | `Span` | An interval `[start, end)` on one clock |
| `sampled-series` | `SampledSeries` | Samples at a fixed period, stored as typed `Column`s (one array per channel, not one object per sample) |
| `transition-series` | `TransitionSeries` | Value changes at explicit times. Columns can be wider than 64 bits, and an optional mask column carries VCD-style unknown and high-impedance bits |
| `bulk-block` | `BulkBlock` | Opaque bytes, such as a raw trace chunk or a packet, with a declared encoding |

Stream-level metadata lives in `StreamDescriptor`, not in each item. This covers the source, the
producer, the clock, the payload schema, provenance, limits and artifact references. Each item
carries `seq` (strictly increasing per stream), `epoch`, its time (`t`, absent when unknown) or sample position, and a
quality flag.

Constructors fail closed. A malformed value raises `ItemInvalid(reason)` or `DescriptorRefused`,
never an undefined exception. A writer turns those errors into a counted `REJECTED` result.

### Clocks

A `Clock` names its domain, scope, unit, exact `Fraction` resolution, epoch and optional
`wraps_at`.

- **Timestamps:** unsigned 64-bit integers. Floats and bools are refused.
- **Unknown time:** `Clock.unknown()` declares a stream without usable time. Its items carry no
  timestamp.
- **Comparison:** `compare` and `merge` refuse clocks that are not the same orderable identity,
  and they refuse values from different epochs.
- **Wraparound:** `Unwrapper` unwraps a counter only when a wrap is provably unambiguous.
  Otherwise it reports a discontinuity.
- **Discontinuities:** `StreamWriter.discontinuity()` starts a new epoch. Items with a stale or
  future epoch are rejected as `clock`.
- **Alignment:** `ClockMapping` (offset, linear or piecewise) records its anchors, uncertainty,
  method and validity range. `map()` returns an `AlignedTime` that keeps the original timestamp,
  and it raises `OutsideValidity` instead of extrapolating. No production mapping exists yet.

### Provenance

`Provenance.kind` records how the data was obtained: `executed`, `observed`, `sampled`,
`derived`, `imported`, `fixture` or `annotation`. `represents` records what imported or fixture
data stands for, and it is required for both. `semantic` returns `represents` when it is set and
`kind` otherwise. An imported execution trace is therefore `imported` and still represents
`executed` instructions. Items also carry a `Quality`: `exact`, `lower-bound`, `estimated` or
`partial`.

Derived streams must name their input streams and assumptions. `semantic_violation` refuses
`rtos.task-switch*` and `rtos.scheduler.*` streams unless their basis is executed. It also refuses
any category mentioning utilization whose basis is sampled or unknown.

### Streaming

`EventSession` owns streams and subscriptions. It starts no threads, and one lock with two
conditions guards all state.

- **Writers:** `open_stream` returns a `StreamWriter`, and its `write` returns a `WriteResult`
  (`accepted`, `rejected`, `aborted` or `late`). Flow conditions never raise.
- **Producer policy:** a pausable producer waits for space until its timeout or cancellation. A
  live producer never waits: a full subscription drops the item, and the drop is counted against
  that consumer.
- **Subscriptions:** a `Subscription` receives items written after it subscribed, then one
  `StreamEnd` per stream. A lossless subscription on a live stream is refused, and wildcard
  subscriptions are latest only.
- **Admission:** the subscription budgets must fit the stream queue and the session `Budget`
  (items and accounted bytes). A queue therefore never exceeds its bound, and a valid item always
  fits.
- **Callbacks:** none run under the session lock. Consumers pull items. `CancelToken` callbacks run
  outside the lock, and their errors are counted.
- **Ownership:** accepted byte buffers are copied to immutable `bytes`; nested payloads are
  deep-frozen. Consumers can share an item without sharing mutable producer state.
- **Memory accounting:** the charged `nbytes` covers the item, frozen payload graph, columns,
  metadata and delivery overhead. Focused `tracemalloc` tests check queued retention and release
  after take, eviction and close.

### Accounting

Per stream, `captured = accepted + rejected + aborted`. Per subscription,
`enqueued = taken + dropped + abandoned + pending`. Writes after close are counted as `late`, not
as `captured`. Accepted items with no subscriber are `unrouted`.

`persisted` is `None` until M4.3. `source_loss` is `None` (state `unknown` or `not-reported`)
unless the producer reports it, so unknown loss is never shown as zero.

### Thread safety

Every public method of `EventSession`, `StreamWriter`, `Subscription` and `CancelToken` can be
called from any thread. Items, descriptors and payloads are immutable. `close()` is idempotent, and
it waits at most `drain_timeout` seconds for consumers to drain before abandoning the remaining
items. Concurrent close callers receive one report; blocked writers and readers wake, and
cancellation callbacks may re-enter the session without deadlock.

A producer and consumer using test-authored, deterministic data (a stream must be open before it
can be subscribed to):

```python
from forgem.core.events import EventSession, ConsumerPolicy

with EventSession("s1") as session:
    writer = session.open_stream(descriptor)               # a StreamDescriptor for "uart0"
    sub = session.subscribe(["uart0"], policy=ConsumerPolicy.LOSSLESS, name="checker")
    with writer:                                           # closes the stream on exit
        writer.write_fields(seq=0, type="uart.rx", t=1_000, payload={"text": "boot"})
    for delivery in sub:                                   # Delivery items, then one StreamEnd
        ...
```
