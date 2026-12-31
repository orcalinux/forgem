# M4.2 local engineering record

**Hosted outcome (31 December 2026):** `ef37536` passed all eight jobs in run
`52993793697`, attempt 3. See `../ci-52993793697/`. The initial run
`52988880686` failed both Windows jobs and is kept in `../ci-52988880686/`.

The subsequent owner-authorized hardening review is in
`acceptance/README.md`. The measurements, test counts and source inventory
below describe the preceding local implementation snapshot, not the hardened
source. The acceptance review has its own source inventory and verification.

## Entry gate (30 December 2026)

Run `52778968564` tested exact revision `bdc12e7571859717ec32f16511a3e4266034ce6d`.
Six jobs succeeded in attempt 1. Both macOS jobs were cancelled before any step
ran; their check annotations explicitly identify failure to acquire a hosted
runner and macOS arm64 capacity constraints. Only the unsuccessful jobs were
retried. Attempt 2 completed with all eight jobs successful. The original
annotations, both job inventories and final run status are in `entry-gate/`.
No additional evidence-only commit is needed. M4.2 entry is authorized.

## Producer audit before changes (base bdc12e7)

| Existing source and ownership | Clock, ordering and retention | Adapter mapping |
|---|---|---|
| `debug/live.py` Sampler, one worker and transport per active acquisition, shared by `ui/analyzer.py` LiveHub | Host monotonic float seconds at round request; sequential reads; 200,000 points per signal silently evicted; stop is generation-guarded and non-blocking | In-memory sampled observations with actual read windows, no inference of transitions. Separate retention and delivery counters. |
| `RtosSampler.observe/commit`, same worker | Current TCB and tick read sequentially; 100,000 retained observed changes, cumulative task counts, 20,000 tick observations; task names from verified offset only | Sampled task and tick events; observed-change derivation with input references. No scheduler history or utilization claim. |
| `core/uartstore.py` UartWriter, recorder-owned raw capture | FGMUIDX1 little-endian chunk index, host monotonic ns at observation, contiguous offsets and sequences; capped bytes, explicit truncation | Imported observed UART chunk events, original byte ranges and timestamp, separate source and loss metadata. |
| Same writer, QEMU semihosting pipe | Independent channel, same index; opt-in | Imported observed semihosting chunk events, not UART or diagnostics. |
| `core/renode_capture.py` and recorder native files | Renode 1.17.1 ReTrace v5 PCAndOpcode; instruction order, not time. Polled staging cap, flush status | Imported executed bulk blocks, record counts from shared trace parsing, no invented time. |
| Renode filtered `Both` access log | Per-source virtual clock text and partial host time of day; capped raw file. No guaranteed global ordering | Imported observed access events; preserve access direction, offset, explicit width/value, original time text. Reject unsupported lines. |
| `RunRecording.observe_stop`, existing debugger pipeline | Host monotonic ns at observation; format 1 bounded stop list with dropped stops, allowlisted values only | Imported observed stop/frame/value events; no invented execution, register or memory history. |
| `RecordStore`, `SafeDir`, `assertions` | Schema 1, confined paths, hashes, local consent, interrupted state and existing Checker | Read-only import of existing artifacts; no second writer, index or record system. |
| Legacy sampler CSV and current Logic Analyzer/RTOS views | CSV float display time, no provenance or loss; synchronous existing export; views consume snapshots | Preserve legacy CSV; explicit versioned export; minimal existing-view correctness adjustments. |

All readers and live adapters must preserve M4.1's bounded session ownership.
Raw recording remains independent of delivery. Importers run off GUI threads;
source loss is unknown unless documented by the source. No engine or debugger
ownership change, no persistent recording enabled by live publication.

The pre-change deterministic in-memory sampling baseline (16 integer signals,
20,000 rounds, three repetitions under tracemalloc) is in
`entry-gate/sampler-baseline.json`. It is not real-engine evidence.

Authoritative Renode references inspected: the installed pinned 1.17.1
`tools/execution_tracer/execution_tracer/execution_tracer_reader.py`,
https://renode.readthedocs.io/en/latest/execution-tracing/execution-tracing.html
and https://renode.readthedocs.io/en/latest/basic/logger.html (upstream
documentation search results, not version-specific guarantees).

## Implementation and supported formats

This is an uncommitted local engineering checkpoint, not a verified task or
hosted acceptance. The production files use the accepted `core.events` model
without changing its five shapes, storage contracts or queue policies.

- `debug/live.py` owns the existing transport plus one in-memory event session.
  A sampled event represents a full, variable-duration round (`request_ns`,
  `t_window`, epoch and sequence), rather than assuming fixed-period columnar
  samples or exact simultaneous timestamps. A round invalidated by a read failure,
  stop or reset is counted as rejected/aborted rather than committing torn data.
  The existing display-time stamps and CSV bytes for equivalent committed inputs
  are kept. Signal rings retain up to 200,000 samples each; the round ring retains
  up to 200,000 shared read windows (configurable downwards). No recording is enabled.
- RTOS task rings retain up to 100,000 actual valid observations, not just changes.
  Counts, sampled share and observed changes use that retained window; total,
  missing and evicted counts and windows are separately exposed. The tick ring
  has its own 20,000-point limit and valid-task window for legacy statistics.
  Tick counter decreases and known resets break that rate's segment, are counted,
  and preserve the original sampled counter values in the event stream. A decrease
  does not establish whether a wrap or a reset occurred.
- `core/event_import.py` is a caller-owned, single-use pausable producer. Register
  it on an event session, subscribe, then call `run` on a worker. No engine, GDB,
  parser or persistent writer thread is started by the adapter. A stream's
  `ImportReport.complete` concerns source parsing, not all consumer deliveries:
  inspect the stream/subscription counters and end reason for delivery completeness.
  `open_verified_artifact` reads finalized schema-1 artifacts via confined directory
  handles; it hashes in 64 KiB reads, enforces a 256 MiB combined artifact cap and
  rejects files whose size or modification signature changes. A result is not
  trusted complete before the context exits. Existing raw files are never written.

| Format | Output and clock | Bounds and unsupported data |
|---|---|---|
| UART and semihosting, FGMUIDX1 | Separate channel events, contiguous `(seq, offset, length, t_ns)`; exact raw file references, chunk-level host-monotonic ns; independent artifact scopes | 28-byte little-endian index entries; reject invalid offsets, sequences or backwards timestamps; an explicitly recorded unindexed tail is partial with no invented time. No per-byte timestamps or decoding. |
| Uncompressed ReTrace v5 `PC`, `PCAndOpcode` | Imported/executed bulk blocks of up to 4,096 instructions with raw offsets and instruction ordinals (not elapsed time). `TraceReader` exposes original little-endian 4/8-byte PCs, opcode bytes, and UTF-8 CPU model labels; handles multi-model blocks | Reject other versions, address widths, header flags, compression, unsupported per-instruction additional data, invalid models and truncated records. Model names are not used to execute or disassemble code. The shared Checker parser explicitly retains its original permissive treatment of legacy metadata and clean-boundary EOF; import is stricter. |
| Renode 1.17.1 `renode-log-both` | Imported/observed access events, virtual ns from the textual field, host time of day as a separate undated observation with 100 µs printed resolution; peripheral, CPU/context, direction, explicit width, offset, value when present | No inferred absolute address, access value, date, timezone or machine synchronization. 16,384-byte line cap; malformed/nonaccess lines counted and import marked incomplete. Backwards virtual time starts an epoch. |
| GDB observation document format 1 | Imported/observed stop/frame/value records with host-monotonic ns and original reason. No execution history is derived from them | 256 KiB, 32 stops, 16 expressions, bounded fields, exact JSON schema and duplicate key rejection. Values require the document grant and the manifest effective category. No new GDB attach or MI pipeline. |

All importers have a 50-million-record limit, check cancellation while reading
and publishing, retain source references and never persist imported events.
Untrusted metadata, malformed versions and invalid descriptors fail closed;
unsupported additional data and incomplete sources are labelled, not accepted
as complete. Windows confined record opening remains refused. There is no
production cross-clock mapping. The raw writer, recorder settings and schema-1
manifest are unchanged.

## Accounting and lifecycle invariants

- For rounds since Clear: `observed = accepted + rejected + aborted + in_flight`;
  `accepted = retained + evicted`. An accepted round may have removed signals;
  the event is partial when the round's selected channels no longer exist.
  Per-signal eviction differs from round eviction when channels are added or
  removed. Unknown source loss is never counted as zero.
- Queue loss (`delivery_dropped`, `unrouted`, and core abandonment/rejections)
  is independent of the sampler ring; do not add it to source loss or eviction.
  Persistence counters are unavailable. Core counters are stream-lifetime;
  sampler counters restart on Clear; the export names both scopes.
- RTOS task accounting: `observed = retained + evicted + missing`, after
  completed observations since reset. Tick retained/evicted/discarded and
  missing-task exclusion are separate because the tick sample stream can publish
  a value even when the legacy statistics do not retain that read.
- No event-core lock is held during memory reads or file I/O. Live writers
  use the non-blocking live policy; the caller owns importer cancellation and
  backpressure. Session disposal closes queues without waiting for a blocked
  memory transport, preserving the previous non-blocking stop contract.
  Transport interruption is governed by the existing protocol timeouts.
- The ring cap is per configured signal, not a new global sampler byte cap.
  Total retained memory scales with the number of configured traces; the
  event queues have independent hard byte/item admission limits. Large exports
  allocate bounded snapshots of that retained data. This is a local engineering
  review item, not a storage benchmark or a guarantee for arbitrary channels.

## Local real-engine comparisons

The first targeted engine run used existing managed Renode 1.17.1
(`1.17.1+20261123gite91f8232b`) and xPack QEMU 9.2.4-1 with Debian Arm GCC
14.2.1 and GDB 16.3. All workloads were authored by the tests. The raw fixture
records remained unchanged and passed the record-integrity checker. The
original optional-reader test skipped in the app environment because
`elftools` was absent; system Python already had pyelftools 0.32. No dependency
was installed. The official Renode reader from the managed installation was
run independently under system Python on the actual trace; every PC, opcode
and model matched (`retrace-oracle.txt`).

| Producer/workload | Result | Independent comparison |
|---|---|---|
| Renode UART, all-byte firmware | 550 bytes, 1 chunk, complete | Exact test firmware bytes and existing UART reader; SHA-256 `41f8536f8582cd52bd960036010f364c0f98a6fe056285906f93f951799df14d` |
| QEMU UART, same byte workload | 550 bytes, 1 chunk, complete | Same bytes and SHA-256 |
| QEMU semihosting with grant | 23 bytes, 1 chunk, complete; UART separate (21 bytes) | Explicit firmware bytes including NUL and invalid UTF-8, existing index reader; no diagnostics mixed |
| Renode bounded GPIO blink trace | 1,782 instructions; one bulk block; complete | Checker count and official reader all PC/opcode/model fields; original raw SHA-256 `40030bc7a64dbed32ac898812a32d241ad78d8d482acd438f59e8e9b7ba7cec8` |
| Renode GPIO access log | 18 access events; complete | Raw line count, expected write value, virtual and host time fields |
| GDB stop observations | 3 stop events; complete | Original document stop reasons, count; no false execution events |
| QEMU running counter via QMP | 195 rounds accepted, no eviction or delivery drops | Every retained counter value equals the sampled event payload; read windows have no invented exact timestamp |
| External QEMU attach | Two attach sessions, same QEMU process survives; breakpoint counter values 1 and 2 | Existing real-engine ownership and synchronization test |
| Renode Monitor live GPIO (final pinned run) | 53 accepted of 54 observed rounds, one aborted, no eviction or delivery drops | Actual Monitor read values and corresponding sampled event payloads; host read windows |
| FreeRTOS live task and tick (final pinned run) | 76 task and 76 tick observations, zero evictions or missing tasks | Actual current-TCB and tick reads; retained counts and sampled provenance, not scheduler switches |

The final pinned run repeated the byte-exact UART and semihosting comparisons
and imported 1,785 trace instructions, 18 peripheral observations and three
GDB stops. Instruction counts can differ between real runs; each is compared
against its own raw artifact. It also repeated the 195-round QMP result.

All completed imports reported zero known dropped source bytes and unknown
source-side loss, not a measurement of zero omissions. The QMP sampler also
reported unknown source loss. The targeted run passed 13 tests and skipped
one optional reader test in 236.18 seconds. The installed pinned Arm archive
was subsequently verified against the workflow's SHA-256
`62a63b981fe391a9cbad7ef51b17e49aeaa3e7b0d029b36ca1e9c3b2a9b78823` and privately
extracted; its GCC 14.2.Rel1 and GDB 15.2.90.20241130-git were used for the pinned
regression run. See the final verification inventory below.

## Preliminary performance and UI review

Linux Debian 13, kernel 6.12.116, Intel Core i7-13650HX (20 logical CPUs),
Python 3.13.5. Test-authored workloads, not real-capture storage benchmarks.
Baseline and current run both request 20,000 rounds of 16 deterministic
integer channels, with tracemalloc enabled and an extra-read callback stopping
the final round. The current measurements ran while the separate full suite
was in progress, so they are approximate local engineering measurements,
not isolated CPU throughput guarantees.

| Measurement | Result |
|---|---|
| Baseline unconstrained sampler | 1.454–1.474 s, about 5.76 MB peak |
| Integrated sampler, 19,999 accepted rounds | 8.830–8.862 s, about 13.06 MB peak; 2,256–2,265 rounds/s (~6.1x elapsed overhead and ~2.27x memory under tracing) |
| Slow consumer, 1,000 retained rounds, 32-item budget | 19,999 accepted, 18,999 retention evictions, 19,967 independent delivery drops, 1 aborted; peak 32 items, 106,144 accounted queue bytes, about 1.21 MB traced peak |
| Sampler stop to join, no blocking transport | 0.087–0.156 ms; dispose 0.128–0.259 ms; thread count returned from 1 to 1 |
| 500,000 test-authored ReTrace instructions, 4,000,021 bytes | 158,024 instructions/s for parser alone, 121,901/s with confined hashing, validation and bulk publication; ~149 KB traced import peak excluding input, 123 blocks/69,372 accounted queue bytes |
| One-item lossless UART queue, cancellation while writer blocked | 0.319 ms cancel-to-join; 2 captured, 1 accepted, 1 aborted; artifact integrity passed |

The elapsed overhead is significant in the test-authored hot loop. The existing
real QMP demonstration at the requested 200 Hz retained 195 rounds in about
one second. These facts do not establish high-channel-count or 2 kHz performance
under real transports. The M4.3 workloads/targets and R11 decision are unchanged.

The production Logic Analyzer and RTOS Graphs widgets were rendered and inspected
in dark and light at 1050×660 and 520×700 with a private profile. The fixture
contains 10,000 requested rounds, two sampled signals and three task identities;
5,000 retained, 4,999 evicted, and one aborted. The images are labelled
`fixture-*`, not real RTOS engine screenshots. CSV and JSONL export used the
actual GUI action and worker, with a 10 ms heartbeat. Max observed gaps were
20.21 ms (CSV, 10,000 rows) and 10.77 ms (JSONL, 10,000 rows), below the existing
0.25 s bound in this small test. This is not M4.4 large-data query responsiveness.
The deterministic stop/GUI loop regressions separately retain their existing
thresholds. Full producer measurements and render scripts are preserved here.
The four final renders were inspected in both themes; the retained-window and
unknown-loss labels are visible, and the RTOS graph explicitly labels sample
share as not CPU utilization. These are fixture-based widget checks. The GUI
export worker is exercised by the evidence script, not a dedicated automated
regression, and the debugger-to-analyzer reset signal path does not yet have a
direct automated integration test. Both remain review items.

## EVT-01 traceability and remaining work

The authoritative acceptance IDs, recovered requirements, verification methods
and milestone mapping remain in Phase 04 specification §12. M4.2 does not
re-open the M4.0 review or invalidate historic M4.1 acceptance.

| Criteria | Evidence / remaining scope |
|---|---|
| AC1, AC3–AC7, AC9, AC13 | Accepted at M4.1, core unchanged; focused local regressions |
| AC2 | M4.1 in-memory version; import format versions checked; persisted schema/query in M4.3 |
| AC8 | M4.1 provenance model; M4.2 sampled and imported producers and retained-window widgets, no future scheduler or CPU-utilization claim; further UI in M4.4 |
| AC10–AC11 | M4.1 queue invariants; M4.2 live publication, bounded overflow, known/unknown losses and truncation; slow-consumer and cancelled import tests; hosted run `52993793697` passed (Linux engines) |
| AC12 | M4.1 shutdown accepted, local bounded producer cancellation/stop; M4.5 final process verification |
| AC14 | Five format adapters + deterministic malformed-input tests, exact UART/semihosting and trace counts, independent actual Renode oracle; hosted run `52993793697` passed |
| AC15 | Round windows, explicit eviction, legacy CSV byte comparison, versioned export, clear/reset epochs and screenshot/heartbeat evidence; hosted run `52993793697` passed |
| AC16 | Retained task statistics, exact sample stream and tick/counter segment tests; actual engine evidence recorded separately, not scheduler tracing |
| AC17 | Schema-1 byte-for-byte fixture comparisons, real integrity checks, legacy Checker compatibility tests; M4.3 index parity remains |
| AC18–AC23 | M4.3 not started (AC23 replay UI also M4.4) |
| AC24–AC27 | M4.4 not started; existing consumer compatibility is not final timeline acceptance |
| AC28 | Local capped parsing, confined hash-checked files, GDB grants, malformed input and cancellation; M4.3 index security remains |
| AC29–AC33 | Event persistence, final real-engine and cross-platform acceptance, documentation and platform limits remain for M4.3–M4.5 |

## M4.3 entry requirements (not authorized)

The owner authorized scoped M4.2 corrections, commit and hosted acceptance
on 31 December 2026. The separate acceptance record documents the local
hardening gates. Run `52993793697` passed and the affected task bindings were
restored to CURRENT from it. Before M4.3 work, obtain separate M4.3
implementation authorization, resolve R11's denominator, use the representative
W1–W3 benchmark workloads and evaluate SQLite versus chunked binary with measured
ingest/query/space/recovery behavior. Only introduce schema 2 for a demonstrated
need; integrate with ADR 0011's consent, budget, retention and integrity, add
rebuildable indexes, versioned queries, bounded replay and the approved records
streams/query CLI. Preserve Windows recording refusal. No M4.4 or later work.

## Verification inventory and resumable state

The local modified-source inventory is `source-manifest-local.json` (the accepted
base is `bdc12e7`; not a commit or hosted manifest). The original audit changes
are excluded. Local checks already completed:

| File | Result |
|---|---|
| `pytest-focused-initial.txt` | 224 passed |
| `pytest-tick-regression-initial.txt` | One legacy tick-rate failure, 53 passed; preserved, not rewritten |
| `pytest-focused-final-exact.txt` | 258 passed after preserving the valid-task tick window and testing concurrent start/dispose; includes 19 producer tests, event core, architecture, live, GDB sampler-stop, graph, Checker and registry tests. A final malformed manifest validation test was added afterward. |
| `pytest-producers-final.txt` | All 20 producer tests passed on the final source inventory |
| `checker-parity.txt` | 3,149 deterministic valid/malformed traces matched the accepted Checker's instructions, found PCs, partial bytes and problem exactly |
| `pytest-real-system-arm.txt` | 13 passed, one optional reader dependency skip; actual engine comparisons above |
| `retrace-oracle.txt` | Official reader independent comparison using the preinstalled system-Python pyelftools |
| `producer-benchmark.json`, `import-cancel.json` | Preliminary measurements above |
| `ui-measurements.json`, `ui/` | Actual widget export and fixture renders, dark/light |
| `task-queue.txt`, `ui-contracts.txt`, `mkdocs-strict.txt` | Registry, UI contracts and strict docs succeeded |
| `task-queue-final.txt`, `ui-contracts-final.txt`, `mkdocs-strict-final.txt` | Final registry and regenerated roadmap, UI contracts, and strict build passed after the result and handoff updates; `git diff --check` clean |
| `help-dom-final.json`, `help-dom-final.txt` | Real Help DOM verifier against the final strict-built site under Xvfb: 404 checks, zero failures, lost replies or renderer terminations, exit code 0 |

The first full pinned run (`pytest-full-pinned-initial.txt`) passed 1,849 with
three environmental skips in 1,011.19 seconds: native Windows Job Objects and
two optional Renode trace-reader tests missing pyelftools in the app venv.
It started before the final narrow tick-window and start/dispose corrections
and added producer/import validation tests. Keep its result as a separate
regression snapshot, not as proof that the final exact local tree passed.
The final full pinned run completed on the 1,858-test snapshot bound in
`source-manifest-local.json`: **1,855 passed, three environmental skips,
zero failures, 1,012.21 seconds**, exit code 0. All 13 modified/new source and
test hashes matched after the run. The three skips have the same causes as
above. The sanitized complete transcript is `pytest-full-pinned-final.txt`;
the original `full-pinned-final.log` remains under `/tmp/forgem-m42-resume/`.
The transcript includes non-failing Qt teardown diagnostics (deleted
MainWindow objects) and an AttributeError from a FakeDebug test double's
missing capability method; these did not fail pytest and are not evidence
of clean teardown in those paths. They are outside the producer changes
and have not been diagnosed here. This checkpoint is local Linux evidence,
not hosted M4.2 acceptance or permission to begin M4.3.

Final Git checkpoint: `main`, HEAD and origin/main both `bdc12e7571859717ec32f16511a3e4266034ce6d`
(local remote-tracking reference). No staged files, no M4.2 commit or push.
The owner's `mkdocs.yml` audit exclusion and untracked `docs/audit/` remain
untouched. Registry: 82 tasks, 28 VERIFIED, one IMPLEMENTED, 11 IMPLEMENTING,
42 DISCOVERED. EVT-01 IMPLEMENTING; ADR 0003 Proposed; R11 deferred.
