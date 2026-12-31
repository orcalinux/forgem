# M4.2 engineering acceptance review (31 December 2026)

Status: local engineering gates passed on the initial revision, but hosted
run 52988880686 failed both Windows retention stress tests. The narrow
pacing correction passed 184 focused tests and the full pinned suite
(1,875 passed, three environmental skips). See
`windows-pacing-investigation.md`. The corrected revision `ef37536` passed
all eight jobs in run `52993793697`, attempt 3 (`../../ci-52993793697/`).
The sections below record the review as it stood before commit.
The implementation base is `bdc12e7571859717ec32f16511a3e4266034ce6d`.
The original local M4.2 snapshot and its evidence remain in the parent directory.

## Sampler investigation

The deterministic 16-channel, 20,000-round cProfile run on the pre-hardening
implementation spent 2.15 s cumulatively in `freeze_payload` (of approximately
5.1 s profiled elapsed time). Dataclass equality during linear trace membership
checks made approximately 2.4 million comparisons. Neither operation is target
memory transport I/O. The original implementation also constructed a delivery
wrapper for each accepted but unrouted item. The retained read-window objects
duplicated Python integer allocation overhead even when there was no subscriber.

The hardening changes use identity membership, compact immutable packed read
windows shared between traces, the same event validation with an identical
size/element-accounting fast path for immutable label/scalar tuples, and avoid
delivery wrapper creation when no subscriber matches. The event item is still
validated, with accepted/unrouted/rejected/sequence counters updated, so a
concurrent subscriber cannot race a separate publication decision. No
validation bypass, decimation or mutable shared event payload was introduced.

## Deterministic comparative measurements

The matrix uses 1, 16, 64 and 128 sequential scalar reads, two repetitions,
requested rates of 200/500/1,000/2,000 Hz and uncapped hot loops. The hot-loop
workload is 20,000 requested rounds at 16 channels and 2,000 at other channel
counts. With tracing on or off, a final cancelled round is distinguished from
the accepted 19,999 or 1,999 rounds. The accepted baseline has no event
consumer; comparisons to it are for the no-consumer configuration only.
The initial M4.2 and hardened results additionally cover fast and slow
consumers. See the benchmark JSON files for individual repetitions, CPU time,
RSS snapshots, interval and read-window statistics, delivery drops, peak queue
occupancy and stop latency. Linux 6.12, CPython 3.13.5, Intel i7-13650HX,
20 logical CPUs. No simulator I/O or persistence is involved in this table.

| Channels | Base elapsed (s), untraced/traced | Initial M4.2 elapsed (s) | Hardened elapsed (s) | Base / initial / hardened peak traced MB |
|---:|---:|---:|---:|---:|
| 1 | 0.006 / 0.044 | 0.042 / 0.298 | 0.049 / 0.324 | 0.112 / 0.757 / 0.608 |
| 16 | 0.456 / 1.477 | 1.351 / 8.768 | 0.921 / 6.641 | 5.968 / 13.232 / 11.663 |
| 64 | 0.499 / 0.812 | 0.723 / 2.989 | 0.214 / 1.703 | 2.298 / 3.924 / 3.787 |
| 128 | 1.880 / 2.463 | 2.271 / 6.696 | 0.380 / 3.137 | 4.520 / 7.239 / 7.125 |

Values are medians of two runs (decimal MB). The accepted-baseline re-run
with RSS instrumentation is also preserved. For 16 channels, hardening
reduces untraced elapsed time by about 32%, traced elapsed by 24% and traced
peak memory by 12% relative to initial M4.2. The residual allocation and
validation overhead is real: the hardened hot loop is about 2.0 times the
accepted baseline untraced and 4.5 times traced, with about 1.95 times traced
peak bytes. It processes about 21,723 untraced rounds/s without a subscriber,
19,253 with a fast subscriber and 19,739 with a slow one. The 128-channel
untraced rate is about 5,266 rounds/s without a consumer. These rates are
not guaranteed acquisition rates. Allocation tracing magnifies Python
allocation overhead; the untraced rates are the representative hot-loop
timings.

| Channels | Hardened paced, untraced achieved rounds/s at 200 / 500 / 1,000 / 2,000 requested |
|---:|---|
| 1 | 193 / 461 / 860 / 1,715 |
| 16 | 194 / 461 / 862 / 1,733 |
| 64 | 194 / 460 / 873 / 1,761 |
| 128 | 193 / 462 / 902 / 1,777 |

The existing relative wait loop has scheduler jitter and does not guarantee
requested deadlines, even with a deterministic memory transport. The JSON
records intervals exceeding 110% of the desired period as a lateness proxy,
not a count of target-side missed samples. For instance, the two 16-channel
2 kHz untraced runs achieved 1,718 and 1,749 rounds/s with median read windows
of 34.3 and 31.4 µs. End-of-trial RSS snapshots include the Python allocator's
retained arenas and are not independent peak measurements; at 16 channels
the untraced median RSS increase was 4.22 MiB for the baseline re-run and
8.48 MiB for the hardened run.

The final matrix has 148 trials. Under an intentionally small 8 MiB retention
budget, with 10,000 requested rounds and a subscriber that never drains its
32-item queue, representative untraced runs were:

| Channels | Accepted | Retained | Budget evictions | Delivery drops | Accounted retained bytes | Queue peak bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 16 | 9,999 | 5,580 | 4,419 | 9,967 | 8,387,478 | 105,632 |
| 128 | 9,999 | 437 | 9,562 | 9,967 | 8,386,066 | 615,456 |

Both maintained the 8,388,608-byte admission limit and independent queue
budget, with one aborted round and unknown source loss. Across repeated
stress runs traced peak was at most 3.86 MB (16 channels) and 2.62 MB (128
channels). Across the entire matrix, maximum measured cooperative
stop-to-join latency was 0.318 ms; these are synthetic cooperative reads,
not worst-case network cancellation latency.

The separate external-cancellation stress test (`stress-sampler.json`)
repeated three 5,000-round acquisitions with 16 channels, a 1 MiB retention
limit and an undrained eight-item subscriber. Each finished with 4,999
accepted, 367 retained, 4,632 evicted, 4,991 consumer drops and one aborted
round; accounted retention was 1,047,574 bytes. Request-to-join latency
after releasing a deliberately gated cooperative read was 0.107–0.199 ms.
At 512 KiB, removing four of eight channels released 132,708 accounted
bytes; adding four new channels and resuming stayed within the budget.
Clear and channel removal released all retained charges. A round too large
for the remaining budget yielded nine accepted, nine retention evictions,
zero retained and one aborted. Both accounting identities passed at every
checkpoint.

## Real transport comparison

The final paired comparisons use the same counter firmware, pinned simulator,
corrected shared Monitor client, transport and sequential address reads for
both sampler snapshots. Two repetitions per configuration, alternating order,
one-second acquisition windows (three seconds for Renode with 16 channels).
No allocation tracing or event subscribers. These are not synchronized
hardware acquisitions. Achieved rounds/s, median of the two repetitions:

| Engine | Channels | Requested Hz | Accepted baseline | Hardened |
|---|---:|---:|---:|---:|
| QEMU | 1 | 200 | 194.9 | 194.8 |
| QEMU | 1 | 2,000 | 1,792 | 1,794 |
| QEMU | 16 | 200 | 189.2 | 193.9 |
| QEMU | 16 | 2,000 | 281.9 | 309.2 |
| Renode | 1 | 200 | 111.4 | 114.4 |
| Renode | 1 | 2,000 | 213.4 | 207.0 |
| Renode | 16 | 200 | 11.9 | 12.9 |
| Renode | 16 | 2,000 | 6.1 | 4.9 |

The last comparison was repeated in two additional fresh Renode processes,
each with four alternating trials, because a throughput reduction at high
requested rates could not initially be ruled out. Baseline achieved
2.98–15.50 rounds/s (median 6.92); hardened achieved 5.23–15.88 (median 11.60).
In the slower original pair the mean individual transport read increased
from about 10.5 ms to 12.4–13.9 ms and the sum of read durations accounted
for essentially the entire acquisition window. The sums include the first
round before the measurement and the last in-flight read, so they are not
precise percentages of wall time. The repeated comparison does not establish
a sustained sampler-caused acquisition regression; the increased Python
processing and retained allocation costs shown by the deterministic benchmark
remain. Renode throughput is highly variable and transport-limited, not a
guarantee of the requested rate. Actual real-transport stop latencies were
0.11–26.31 ms. Individual trials, transport timings, sampling jitter,
accounting and incomplete observations are retained in `real-qemu-final.json`,
`real-renode-paired.json` and `real-renode-high-rate.json`; earlier results
are preserved separately. No new acceptance threshold is inferred.

## Retained-data budget

The shared budget belongs to one live sampler session and its associated RTOS
readers. Default 384 MiB, independently bounded from the existing event-session
queue admission budget. The constructor permits smaller limits for stress
testing. The existing maximum round, task and tick counts also apply. The
default has room in the accounting model for 200,000 rounds of 16 channels
plus the ordinary maximum RTOS history; wider configurations can shorten
the retained window. This is a logical/conservative retained-data reservation,
not an exact RSS limit or a machine-wide memory reservation.

| Retained object | Accounted bytes |
|---|---:|
| Signal and its initial ring metadata | 32 KiB plus sizes of signal attributes |
| Shared round, including packed window, display timestamp and ring entry | 256 |
| Scalar observation and three trace ring entries | 72 |
| RTOS task observation, window, changes, count/name metadata | 768 plus size of name |
| RTOS tick observation | 192 |

On the measured 64-bit CPython build, a packed window object is 48 bytes and
its immutable bytes object 73 bytes; a float is 24 bytes, a maximum unsigned
64-bit integer 36 bytes and a large deque uses approximately 8.25 bytes per
entry plus its base object. The charges cover those retained backing objects
and references conservatively. Repeated immutable values, names and shared
timestamps are not credited for incidental interning. This remains an
estimate across supported Python builds.

Admission and release use the same synchronized shared budget. Older signal
rounds are removed as whole rounds (including corresponding channel entries).
RTOS task and tick rings remove their oldest observations independently.
Under shared pressure RTOS admission may remove old signal rounds, keeping the
latest signal round where it fits; a new signal round may release old RTOS
history if there are no older signal rounds to release. This is not a globally
time-sorted eviction policy. An observation that cannot fit even without
previous rounds is not retained; retention eviction is counted, independently
of the event publication result. Added channels reserve metadata before
acceptance; removed channels clear their rings and release the metadata
reservation. Charges for shared historical windows remain conservative until
their round expires. Clear/reset release the corresponding history and start
new observation-counter windows; a disposed session intentionally retains
inspectable history until its owner releases it. No new session recording is
enabled.

Event subscribers have independent item/byte admission limits, and delivery
loss remains distinct from retention eviction. The bound does not cover
temporary view/export snapshots, interpreter/allocator overhead, transport
buffers, or references deliberately retained by external callers. Snapshot
copies remain a limitation of the existing GUI. No claim of simultaneous
reads, known polling loss or exact CPU utilization is made.

## Integration and security review

- The direct debugger-to-analyzer signal test gates a read during reset, verifies
  the original and new epochs and aborted rounds, switches sessions, and verifies
  that a late signal from the old debugger cannot affect the new sampler.
- Dedicated background export tests cover repeated success, versioned JSONL,
  CSV byte parity, error propagation, cancellation on session and widget
  closure, temporary file cleanup, previous destination preservation, and
  the existing 250 ms heartbeat/closure bound. CSV now uses a same-directory
  temporary file, like Observations v1; only a completed write is installed.
- The earlier transcript's deleted-MainWindow diagnostics and FakeDebug
  capability AttributeError were traced to a context-free deferred dock-header
  callback and an incomplete test double. The callback now has QObject context,
  and the double implements the contract. The final full-suite transcript with
  captured successful-test diagnostics shows neither previous diagnostic, nor
  a QThread/QObject teardown warning or traceback. Ordinary offscreen plugin
  size-hint diagnostics remain; they have not been suppressed.
- UART and semihosting retain the original binary chunks. ReTrace support stays
  uncompressed v5 PC/PCAndOpcode only, with explicit unsupported/truncated
  diagnostics. Peripheral imports recognize only supported access records.
  GDB values require the original explicit manifest grant.
- The 256 MiB combined artifact limit, bounded record/line/document sizes,
  confined handles and SHA-256 checks remain. File handle and path identity,
  size and modification/change times and finalized artifact metadata/grants
  are checked before and after parsing. Replacement and grant-change tests
  fail closed. A failed import can have already streamed a prefix; its terminal
  result must not be interpreted as complete. This is not protection against
  every hostile filesystem or privileged actor. Windows refusal remains.
- The paired real-transport benchmark exposed an existing prompt-less Renode
  Monitor reconnect: both the accepted and hardened sampler timed out on the
  second connection. A separate raw-socket observation confirmed that a
  read-only `version` request yields the missing reply/prompt. The shared
  client now performs one bounded, version-validated probe after a quiet
  negotiation-only startup. Fresh and repeated acquisitions are tested;
  see `renode-reconnect-investigation.md`. The corrected repeated benchmark
  completed all eight acquisition cycles (four per sampler implementation,
  both using the corrected shared client).

## Verification state

Focused event-core, producer, sampler and GUI lifecycle regressions on the
hardening source: **162 passed**. Complete pinned local Linux regression
before the Monitor correction:
**1,872 passed, 3 environmental skips, zero failures, 998.33 seconds**. All
19 modified/new source/test hashes match `source-manifest-before-monitor.json`. The
skips are native Windows Job Objects and two optional official-reader tests
without pyelftools in the pinned app environment. Independent deterministic
Checker hardening corpus: 3,149/3,149 exact matches. The Monitor correction passed
72 focused tests including the real reconnect regression; its final 21-file
source/test inventory is `source-manifest-local.json`. All 21 hashes match the
final pinned full regression: **1,874 passed, 3 environmental skips, 0 failures
in 1,004.20 seconds** (`pytest-full-pinned-final.txt`). The two optional
reader skips were separately exercised using the already installed system
pyelftools via a private import path, without changing app dependencies:
nine real golden/capture tests passed in 177.08 s (`pytest-official-reader.txt`).
The final full suite recorded exact 550-byte Renode and QEMU UART captures,
23-byte semihosting and separate 21-byte UART, 1,785 execution instructions,
18 peripheral accesses, three GDB observations, 53 Monitor rounds, 195 QMP
rounds, and 51 task/51 tick observations. Source loss remains unknown.
The external-attach test passed with the pinned GDB. These are Linux
simulator observations, not physical hardware or native non-Linux engines.
UI contracts and strict docs passed; real Help rendering passed all 404
checks with no lost replies or renderer termination. The light/dark widget
captures in `ui/` use fixtures; CSV and Observations v1 export achieved
maximum event-loop gaps of 23.4 and 10.7 ms on that render workload
(`ui-final.json`), below the unchanged 250 ms limit. Historical evidence of 1,855 passes and
three environmental skips applies to the earlier local source snapshot, not to
these corrections. No new commit or push has occurred.

EVT-01 remains IMPLEMENTING; ADR 0003 Proposed; ADR 0011 Accepted.
R11 remains deferred to M4.3. No persistence, indexes, new CLI or timeline
implementation is authorized by this review.

## Acceptance coverage

| Acceptance IDs | M4.2 hardening evidence | Remaining milestone boundary |
|---|---|---|
| AC1–AC7, AC9, AC13 | Existing M4.1 core, immutable pair accounting/validation tests, producer clock/epoch tests and full regression | No persisted schema or production clock alignment |
| AC8 | Imported represented semantics, sampled task/round and derived change provenance | M4.4 consumer provenance display |
| AC10–AC11 | Fast/slow/no-consumer trials, budget stress, independent source/retention/delivery loss and queue accounting | Persistent captures and consumers in M4.3–M4.4 |
| AC12 | Blocked and active sampler cancellation, export cancellation/cleanup, direct reset, repeated real Monitor acquisitions | Final process-level acceptance in M4.5 |
| AC14 | Five supported artifact adapters; malformed/cancellation and real-artifact comparisons | No new format variants |
| AC15 | Packed exact read windows, aggregate budget, channel admission, legacy CSV, versioned export and GUI worker regression | No unified timeline |
| AC16 | Retained task counts/share, task/tick eviction, missing observations and counter discontinuity | No scheduler tracing or measured CPU utilization |
| AC17 | Exact binary comparisons, schema-1 integrity, independent 3,149-input Checker corpus | M4.3 index parity |
| AC18–AC23 | No new persistence/index/query implementation | M4.3, plus M4.4 replay presentation |
| AC24–AC27 | Existing-view compatibility only | M4.4 consumer and large-data rendering acceptance |
| AC28 | Size and record bounds, malformed formats, confined SHA-256 handles and metadata/grant change detection | M4.3 index security |
| AC29–AC33 | Existing consent, platform limits, local pinned evidence and documentation | M4.3–M4.5 final integrity, hosted and acceptance mapping |

The hosted verdict and source binding are in `../../ci-52993793697/`. The original-directive qualification
and all downstream task dependencies remain unchanged.
