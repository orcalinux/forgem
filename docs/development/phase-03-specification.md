# Phase 03 specification: session records and the first vertical slice

**Status:** design recorded in milestone M3.0 (2026-12-13) and accepted by the owner with the
hybrid configuration decision and the single finalization definition below. Implementation
proceeds milestone by milestone from M3.1. Milestones M3.1 to M3.6 are complete; the M3.6
acceptance map is `.forgem/development/evidence/m3-6/README.md`.
**Decision record:** [ADR 0011](../decisions/0011-session-records.md) (Accepted at M3.6).
**Tasks:** VS-01 and REN-01, both VERIFIED for the scopes in the registry (at M3.0 they were
DESIGNED and IMPLEMENTED). Both are in
`.forgem/development/tasks.json`; this page adds no task ID.

## Provenance

The original master directive is unavailable and is not reconstructed.
[Product vision](PRODUCT_VISION.md) (workflow 1, VS-01) is authoritative. Every acceptance
criterion below is **proposed and owner-approved, derived from that text**; none is original
directive text. The owner's wording for test data is "synthetic, deterministic test firmware and
evidence": test-authored, reproducible, never a user's project. Software verification is separated from
hardware: nothing here claims physical hardware, or native Windows or macOS real-engine
behaviour, that has not been run.

## Owner decisions

| Decision | Binding detail |
|---|---|
| Size limits | 64 MiB per artifact, 256 MiB per record, 20 unpinned records and 1 GiB per project. All configurable; artifact ≤ record ≤ project is validated, and an invalid value is reported and replaced by the default. |
| Staging margin | A recording run stops at `min(artifact_cap + 16 MiB, 2 × artifact_cap)` of staged data. |
| Recording | Opt-in per project, **Off by default**, stored as a local permission (below). An explicit `--record` or `--no-record` overrides it for one invocation and is never persisted. |
| Trace | Opt-in per target, off by default. Renode's own trace reader is used in tests only and is never vendored. |
| Peripheral log | Named-peripheral logging is opt-in per target, off by default. Golden tests enable it. |
| Semihosting (QEMU) | A separate `semihosting-bytes` artifact, opt-in, off by default, never merged with UART or diagnostics. |
| GPIO firmware | A test-only fixture, not a template. |
| QEMU QMP | Existing QMP memory reads stay outside Phase 03. |
| Git | `.forgem/sessions/.gitignore` is ForgeM-owned. ForgeM runs no `git` command. The user pins a record, then shares it with `git add -f`. |
| Pinned records over budget | GUI: "Run Without Recording" with an explanation. CLI: exit 2 unless `--no-record`. Pinned records are never deleted automatically. |
| Renode configuration | A ForgeM-owned configuration for **every** recorded run, merged safely from the user's, with the overridden and dropped settings disclosed before launch. |
| Renode `TMPDIR` | Redirected for the Renode child process only, for every ForgeM-planned Renode run (checked on Linux, see below). |
| QEMU checksum | The xPack QEMU 9.2.4-1 SHA-256 is pinned in the repository. |
| CI artifacts | Sanitized test evidence only, 14 days. Real user-project records are never uploaded. |
| ADR 0003 | Not amended in M3.0 (see ADR 0011). |

## Configuration: shared requests, local permissions

Owner decision (2026-12-13). Two layers, each in a store that already exists; there is no third
configuration system.

**Shared request: the project file.** Each target in the `.forgem` project file may carry an
optional `record` object (project format 1, additive: an older ForgeM ignores the key). It states
what *should* be captured or evaluated, and it grants nothing:

```json
"record": {
  "trace": false,
  "peripheral_logs": ["gpioPortC"],
  "semihosting": false,
  "gdb_expressions": ["counter"],
  "run_limit_s": 5,
  "assertions": [{"kind": "uart.contains", "uart": "usart1", "text": "ready"}]
}
```

**Local permission: `.forgem/sessions/local.json`.** Owned by `forgem.core.workspace` (CORE-02:
schema field, confinement, atomic write, an unreadable file kept and reported). It holds the
recording switch (default off), the per-category grants (`gdb-values`, `trace`,
`peripheral-logs`, `semihosting`), caps, retention and the acknowledged disclosures.

* It lives in the ForgeM-ignored `.forgem/sessions/` folder, so `git add .` never stages it.
  `session.json` is not used, because nothing ignores it in a user's repository.
* It carries a `binding`: the SHA-256 of the canonical project-folder path and a random per-user
  id kept in the ForgeM user configuration folder. A file whose binding does not match is ignored:
  recording is off and ForgeM says why. This covers a copied, cloned, moved or force-added file,
  and a project opened by another user. The file is never deleted.
* If `.forgem/sessions/.gitignore` is missing and cannot be created, or exists with other
  content, ForgeM does not write `local.json` and records nothing. It reports the conflict.

**Effective capture.** Each category is captured only when all of these hold:

1. The category is requested in the shared file. UART is always requested.
2. It is granted locally, or by `--capture` for this invocation. UART is granted by turning
   recording on.
3. Recording is on: the local switch is on, or `--record` was given, and `--no-record` was not.
4. The engine and platform support it.

The manifest records `requested`, `effective` and, for each difference, the reason:
`not-granted`, `unsupported` or `platform-disabled`.

**CLI.**

* `--record` and `--no-record` act for one invocation.
* `--capture gdb-values,trace,peripheral-logs,semihosting` grants the named categories for that
  invocation only.
* Neither is persisted.
* With no flag the local switch is used. With no local file, recording is off.
* `--record` alone never grants a sensitive category.

## Acceptance criteria

### VS-01 (Renode workflow)

Proposed, owner-approved, derived from `PRODUCT_VISION.md`, workflow 1.

| ID | Criterion |
|---|---|
| AC1 | A project for the supported board can be created and builds with the pinned Arm GCC. The ELF SHA-256 is recorded. |
| AC2 | Simulation runs under Renode 1.17.1 through the shared Monitor client, with start, stop and run-limit handled and a clean shutdown. |
| AC3 | ForgeM generates the Renode `.repl`/`.resc` configuration for the target and runs it. Configuration provenance is recorded without values. |
| AC4 | UART capture is lossless (every byte value, invalid UTF-8) with sequence numbers and a labelled `host-monotonic` clock. |
| AC5 | GDB debugging works against the simulated target. Recorded observations follow the GDB privacy rules below. |
| AC6 | Opt-in trace capture stores the raw Renode trace with provenance and a clock label. A truncated trace is never presented as complete. |
| AC7 | UART and trace assertions extend the existing Checker, follow the truncation rules, and give the same result offline from saved evidence. Missing evidence gives `skip`. |
| AC8 | A record is finalized atomically, closed, reopened (GUI and CLI) and integrity-checked. |
| AC9 | The size limits, retention and pinning hold. Pinned records are never deleted automatically. Pinned records over budget produce the Q2 behaviour. |
| AC10 | Interrupted records are detected and never treated as successful. |
| AC11 | The GUI stays responsive while loading session state, SVD files and the New Project catalog. |
| AC12 | A hosted real-engine job verifies the golden path on Linux. Hardware is not claimed. |
| AC13 | Recording is Off by default per project. Permissions are local (`local.json`, bound to the checkout and user) and never granted by the shared project file. `--record`/`--no-record`/`--capture` act for one invocation and are not persisted. A copied or cloned project records nothing until the user enables it. |
| AC14 | `forgem records list, show, pin, unpin, delete, finalize, check` work as specified below, with confirmation for `delete`. |

### QEMU (limited Phase 03 scope)

QEMU has its own criteria. None requires Renode `.repl` or `.resc` generation.

| ID | Criterion |
|---|---|
| QAC1 | A project for a supported QEMU machine (netduino2, netduinoplus2, mps2-an385, mps2-an386, mps2-an500) can be created. |
| QAC2 | It builds with the pinned Arm GCC. The ELF SHA-256 is recorded. |
| QAC3 | Launch provenance records the machine and allowlisted fixed flags only. |
| QAC4 | UART capture is lossless through `-chardev file,id=…,path=…`. Semihosting output, when the owner-approved opt-in is on, is a separate `semihosting-bytes` artifact. |
| QAC5 | GDB debugging works over the existing gdbstub connection. |
| QAC6 | UART and fault assertions use the same Checker extension and truncation rules. |
| QAC7 | Shutdown is clean and no process is orphaned. |
| QAC8 | The record is finalized, reopened and integrity-checked like a Renode record. |
| QAC9 | Trace, peripheral log and QMP-based features are marked **unavailable** in the record and UI, never simulated. |

### REN-01 remaining criteria

REN-01 stays IMPLEMENTED. Proposed, owner-approved additions to its three original criteria:

| ID | Criterion |
|---|---|
| R1 | Concurrent Renode sessions run without port, work-folder or temporary-folder collisions. |
| R2 | Crash diagnostics include the exit status or signal and a bounded, redacted summary of the last engine log lines. An engine crash gives `run_outcome: engine-crashed`. |
| R3 | The managed install is repeatable: pinned archive SHA-256 checked before extraction and again for a cached archive. |
| R4 | A dedicated Renode user guide page exists. |
| R5 | Renode's temporary files are contained in the ForgeM-owned work folder (verified on Linux; other systems are stated, not claimed). |
| R6 | One shared Renode Monitor client is the only handler of the Monitor text protocol. |
| R7 | REN-07 (Renode GDB debugging, VERIFIED) is unchanged and still passes. |

## Milestones and dependencies

```text
M3.0 ─┬─► M3.1 ─────────────────────────┐
      ├─► M3.2 ─────────────────────────┤
      └─► M3.3a ─► M3.3b ─┬─► M3.3c      │
                          └─► M3.4 ◄── M3.1
                                │
                      M3.5 ◄────┴── M3.1, M3.2, M3.4 ─► M3.6
```

M3.1, M3.2 and M3.3a touch disjoint modules and may run in parallel only after M3.0 is accepted.
M3.4 needs M3.1 and M3.3b. M3.5 needs M3.1, M3.2 and M3.4. M3.6 needs everything.
Each milestone is committed, pushed and verified on hosted CI separately, and none starts
without its own authorization.

| Milestone | Scope | Independent exit criteria |
|---|---|---|
| **M3.0** | Acceptance definition and architecture gate: this page, ADR 0011, registry and handoff. No source change. | Registry check and strict documentation build pass; no file outside the listed documents changed; owner accepts. |
| **M3.1** | Record service, manifest, caps, retention, pinning, redaction, `.gitignore`, filesystem safety, lossless UART (Renode and QEMU), the `forgem records` group, `--record/--no-record`, pinned QEMU checksum, threat-model row | Manifest round trip and migration. Cap, retention, pinning and Q2 tests. The UART cases below on real files. Symlink and junction race tests on Linux and Windows-native, or Windows recording disabled. Redaction and `.gitignore` conflict tests. Kill-the-writer recovery. QEMU UART byte-exactness through a real guest. |
| **M3.2** | Asynchronous `session.json`, SVD and New Project catalog loading; the Tool Manager installation-method issue if still present | Stale results rejected when the project changes; safe cancellation; a controlled slow-load test with a measured event-loop stall bound. Reuses the Phase 02 services. |
| **M3.3a** | Hosted real-engine CI job | Job passes with every archive verified before extraction; existing jobs unchanged. |
| **M3.3b** | Shared Renode Monitor client | Existing Renode and Logic Analyzer tests pass; no second text-protocol handler. |
| **M3.3c** | REN-01 R1 to R7 | Concurrency, crash and managed-install tests; the `TMPDIR` containment test; the Renode user guide page. |
| **M3.4** | Opt-in trace and peripheral logging; ForgeM-owned Renode configuration | Trace has provenance and clock labels; truncation flagged; pre-launch notice shown; provenance holds no values. |
| **M3.5** | Checker UART and trace assertions, golden Renode and QEMU runs, GUI record view (premium-ui) | Truncation matrix passes; offline results reproduce; both golden runs pass; GUI reopen verified on the real widget. |
| **M3.6** | Final acceptance | Every AC, QAC and R item has linked evidence; independent post-record validation; hosted run terminal state recorded; limitations listed. |

## Session record design

### Layout

```text
.forgem/sessions/
  .gitignore                 ForgeM-owned, ignores everything below
  <record-id>/
    manifest.json
    record.lock              held by the recording process; released by the OS if it dies
    uart-0.bin  uart-0.idx
    …other artifacts…
```

A record folder is created in place and never renamed, moved or replaced; the commit point is
the atomic replacement of its manifest (see *Finalization*). Only folders with a valid ForgeM
manifest are ever removed by retention or `delete`.

### Manifest (`schema: 1`)

```json
{
  "schema": 1,
  "record_id": "20261213T154500Z-3f9a",
  "engine": {"kind": "renode", "version": "1.17.1", "binary_sha256": "…",
             "launch": {"…": "allowlisted, redacted"}},
  "build": {"toolchain": "arm-none-eabi-gcc 14.2.1", "elf_sha256": "…"},
  "run_outcome": "ran-to-limit",
  "complete": true,
  "finalization": {"by": "recorder", "utc": "…"},
  "verdict": "pass",
  "pinned": false,
  "disclosures": ["uart-local", "gdb-values"],
  "config_provenance": {"source_kind": "user", "user_file_sha256": "…",
                        "keys_used": [], "keys_overridden": [], "keys_dropped": []},
  "artifacts": [{
    "id": "uart-0", "kind": "uart", "source": "…", "clock": "host-monotonic",
    "files": [{"path": "uart-0.bin", "bytes": 0, "sha256": "…"},
              {"path": "uart-0.idx", "bytes": 0, "sha256": "…"}],
    "complete": true, "dropped_bytes": 0, "unindexed_tail_bytes": 0
  }],
  "caps": {"artifact": 67108864, "record": 268435456, "project": 1073741824, "unpinned": 20},
  "totals": {"bytes": 0}
}
```

* `run_outcome`: `stopped-by-user`, `ran-to-limit`, `engine-exited`, `engine-crashed`,
  `start-failed`, `timed-out`, `capture-limit`, `interrupted`.
* `verdict`: `pass`, `warn`, `fail`, `not-evaluated`, `skip`.
* There is **no `capture` field**. State is derived when reading: `complete: true` is
  *finalized*; `complete: false` with the lock held by a live process is *active*;
  `complete: false` with the lock free is *interrupted*.
* `complete: true` means finalized, **not** that the simulation passed. `engine-crashed` and
  `start-failed` give `fail`. `timed-out` and `capture-limit` give at most `warn`. An interrupted
  or recovered record gives at most `warn`, or `not-evaluated`, and a recovery finalization is
  labelled `by: "recovery"`.
* Every artifact names its clock: `host-monotonic`, `host-wallclock`, `renode-virtual` or
  `instruction-order`. No value is converted between domains. Peripheral logs keep their own
  source timestamps.
* A manifest whose JSON is invalid, or whose files do not match their SHA-256, is kept and listed
  as invalid or "integrity failed". It is never deleted automatically.
* A newer schema opens read-only. An older one is migrated into a new file, and the original is
  kept as `manifest.v<old>.json`; a failed migration leaves the original unchanged.
* The record cap counts every file in the folder, including manifests and indexes.

### Lifecycle

1. **Start:** check storage is local, take the budget reservation (below), check free space and
   that pinned records fit the budget (Q2), then create the record folder and its
   `complete: false` manifest.
2. **Capture:** the engine writes its raw output into its ForgeM-owned work folder (*staging*).
   The recorder copies it into the record's artifact files up to the artifact cap.
3. **Stop:** engine exit, user stop, run limit, crash, start failure, timeout or capture limit sets
   `run_outcome`.
4. **Finalize:** the commit point described below, then release the lock and the reservation. A
   ForgeM crash before it leaves an interrupted record.
5. **Retention:** after finalization, remove the oldest unpinned records beyond the count and
   total limits. Never a pinned record, and never anything without ForgeM ownership evidence.
6. **Recovery:** `records finalize` can close an interrupted record by hand as `by: "recovery"`.
   Nothing is deleted.

### Finalization (the single authoritative definition)

Earlier revisions described both a staging-folder rename and an in-place manifest replacement.
**Only the in-place manifest replacement is used.** No directory is ever renamed.

* **Creation.** The record folder is created exclusively (`mkdir`, relative to the confined
  `sessions` directory handle) with an id `<UTC time>-<random>`.
  * A collision (`EEXIST`) never touches the existing folder. A new id is drawn, up to 16
    attempts, then the run is refused.
  * `record.lock` is created and locked (`fcntl.flock` on POSIX). The OS releases the lock if
    ForgeM dies.
  * `manifest.json` is written atomically with `complete: false`, `run_outcome: null` and the
    run's `reserved_bytes`.
* **Staging.** An engine never writes into the project. Renode and QEMU write UART, trace and
  logs into their ForgeM-owned work folder in the system temp folder, which may be on another
  filesystem. The recorder copies those bytes into the record (the *promotion*), so no
  cross-filesystem rename is ever needed.
  * The staging ceiling is `min(artifact_cap + 16 MiB, 2 × artifact_cap)` per source. Once a
    source has offered that many bytes the engine is stopped and the run ends `capture-limit`.
  * **QEMU: hard ceiling.** A recorded QEMU run's `-chardev file` targets are named pipes
    (`mkfifo`, mode `0600`) whose read end the recorder opens before the engine starts and
    checks (a FIFO owned by this user, opened with `O_NOFOLLOW`). Nothing is staged on disk:
    the kernel pipe buffer is the only staging space, bytes past the artifact cap are read and
    counted as dropped without being written anywhere, and a writer that outruns the recorder
    waits instead of filling a disk.
  * **Renode 1.17.1: polled ceiling.** Renode's `UartFileBackend` opens a `SequencedFilePath`
    with `FileMode.CreateNew`, and `SequencedFilePath` first moves a file already at the path
    aside with `File.Move` (v1.17.1 source, linked under *Sources*).
    Locally observed with 1.17.1: a pre-created FIFO was renamed to `usart1.txt.1` and Renode
    wrote a new regular file. Renode's UART files therefore stay polled regular files. The
    guard stops Renode as soon as it observes a file at the ceiling, so the file can overshoot
    by what Renode writes between two 20 ms polls. The overshoot is counted in
    `dropped_bytes` and never stored. This is a documented Renode limitation, not a hard bound.
  * Earlier attempt, kept for the record: a process-wide `RLIMIT_FSIZE` also limited engine
    startup files and failed with both real engines.
  * Staged bytes that do not fit are counted as `dropped_bytes`. A source that never appeared
    (or produced nothing in a `start-failed` run) is incomplete with `staged_bytes: null`, and
    an I/O error leaves the record interrupted for explicit recovery.
* **Commit point.**
  1. `fsync` each artifact file.
  2. Write `manifest.json.tmp` in the record folder and `fsync` it.
  3. Replace `manifest.json` with it (`os.replace`).
  4. `fsync` the folder on POSIX.
  * On POSIX `rename(2)` within one directory is atomic.
  * On Windows (`MoveFileExW`, `MOVEFILE_REPLACE_EXISTING`) atomicity is not documented. A
    reader that finds no `manifest.json`, or only `manifest.json.tmp`, treats the record as
    interrupted and never reads the `.tmp` as a manifest.
* **Crash recovery.** A crash before the commit point leaves `complete: false` with a free lock,
  so the record is *interrupted*. `records finalize` closes it from the files actually present,
  re-hashed, as `by: "recovery"`. It deletes nothing, and its verdict is at most `warn` or
  `not-evaluated`.
* **Platform guarantees.**
  * Linux and macOS: atomic replacement, and confinement through directory descriptors.
  * Windows: recording stays disabled until the M3.1 native gate passes (see *Filesystem
    safety*).

### Budget reservation across processes

Each recording run reserves its worst case in the project before it starts:
`min(record cap, n × artifact cap + manifest allowance)` for `n` enabled artifacts (the manifest
allowance is 1 MiB, or a quarter of the record cap when that is smaller, so a small record cap
never leaves negative room for artifacts). Under an exclusive lock on
`.forgem/sessions/budget.lock`, ForgeM checks the project filesystem's current free space
against this reservation plus one manifest allowance (transient manifest replacement), plus
the same amount for every active record of the project (`project_disk_bytes` in each active
manifest). Staging takes no reservation: QEMU stages in pipes, and Renode's polled files are
bounded by the ceiling above in the system temp folder. This is admission control for ForgeM
runs in this project. Other projects and processes can still use the disk; a run that then
meets a full disk ends with an I/O error and an interrupted record.

* **Budget check:** finalized and interrupted bytes, plus the `reserved_bytes` of every active
  record (lock held), plus the new reservation, must be ≤ the project budget. The new reservation
  must also fit the filesystem's free space.
* **On failure** the run is refused before the engine starts. The GUI offers "Run Without
  Recording"; the CLI exits 2.
* **After finalization** the reservation is replaced by the record's real size. Concurrent ForgeM
  processes therefore cannot each spend the whole budget.

## Lossless UART

* `uart-<id>.bin` holds the raw bytes. `uart-<id>.idx` starts with `FGMUIDX1` and then has
  28-byte little-endian entries `{seq u64, offset u64, length u32, t_ns u64}`, one per poll
  (about 20 ms) covering every byte read in it. Entry count is bounded by elapsed time.
* The pair counts together against the artifact cap.
* Write the `.bin` first, then the `.idx`. After an interruption, unindexed tail bytes are
  reported as `unindexed_tail_bytes`; a partial trailing entry is ignored and reported; an index
  that claims more bytes than the `.bin` holds is an integrity mismatch.
* `dropped_bytes` is exactly staged minus stored. Unrecorded runs keep today's behaviour:
  output decoded as text with replacement, merged with stderr, in a bounded in-memory buffer
  (`SimulationSession` keeps 4,000 lines by default). Phase 03 does not change it.
* The UI renders text from the bytes; it never rewrites them.
* Required tests: many tiny chunks, index size limit and index integrity, contiguous offsets,
  dropped-byte accounting, a killed writer, bytes 0x00 to 0xFF, invalid UTF-8.

### Assertions over truncated UART

| Assertion | Complete data | Truncated data |
|---|---|---|
| `count ≥ k` | exact | pass if satisfied, otherwise `skip` |
| `count ≤ k`, `count == k` | exact | `fail` if exceeded, otherwise `skip` |
| `contains` | exact | pass if found, otherwise `skip` |
| `absent` | exact | `fail` if found, otherwise `skip` |

Reports show `count: {observed, bound: "lower"}` when truncated. `uart.count` never reports an
exact count from incomplete data.

### Assertions as implemented (M3.5)

`forgem.core.assertions` (Qt-free, read-only) extends the Checker. Kinds: `uart.contains`,
`uart.absent`, `uart.count`, `trace.reaches`, `trace.absent` and `fault.none`. An unknown kind
is kept in the project file and evaluates to `skip`. Trace rules follow the UART table:
`reaches` is treated like `contains` and `absent` like `absent`. `fault.none` reads the
`gdb-observations` document. It fails when any stop is in a fault handler, gives `skip`
when GDB never stopped the target or the observations are incomplete, and otherwise passes.
The verdict is `fail` if any result fails, else `skip` if any is skipped, else `pass`.
`engine-crashed` and `start-failed` force `fail`. Without assertions it is `not-evaluated`.

The recorder resolves symbols against the ELF that ran and stores the resolved definitions
and their results in the manifest's `assertions` block before the commit point. `forgem
records check` and the GUI's Session Records view share one function,
`recorder.offline_evaluation`. It evaluates the stored definitions again from the saved
files only and reports `reproduced` when the results compare equal. A record without stored
definitions uses the target's current ones. Symbols then resolve only from an ELF with the
SHA-256 that ran. A record that fails its integrity check is not evaluated.

**Tools › Session Records** (`forgem/ui/records_view.py`) lists, reopens, pins, finalizes and
deletes records. It is the only GUI writer of `local.json`, through Recording Settings, which
requires the privacy acknowledgement before it enables anything not yet acknowledged.
Listing, hashing, evaluation and every action run on `LatestLoad` workers, and answers for
an older selection are dropped. **Tools › Check Project in Simulator** records according to
this computer's setting. When pinned records fill the budget, it offers Run Without
Recording (Q2).

## Privacy and redaction

* **Local:** UART, peripheral logs, traces, GDB observations and manifests of real projects stay
  on the computer. They can contain secrets the firmware prints or application values.
* **Launch metadata** is an allowlist: engine kind and version, machine or platform name, fixed
  ForgeM-generated flags, memory size, the target's run limit. Never stored: the raw argument
  vector, environment variables, tokens or credentials. Host paths are masked (`$PROJECT`,
  `$HOME`, `$TOOLS`, `$TMP`, otherwise `<abs-path>`).
* **GDB observations:** stop location and reason always; values only for expressions the user
  listed in the target's record settings; never values browsed in Variables or Watch; never
  raw console or MI history. Disclosure: an inline note in settings, a one-time notice per
  project before the first recorded run, a one-line notice on stderr in the CLI, and
  `disclosures` in the manifest.
* **`.gitignore`:** created exclusively. If a file exists with other content ForgeM reports the
  conflict and replaces nothing. The root `.gitignore` is never changed.
* **CI:** only deterministic, test-authored firmware and its output run in hosted CI. Only
  sanitized test evidence is uploaded, for 14 days. No `secrets.*`, credentials, host paths or
  personal data. What leaves the runner: sanitized evidence and tool logs. What stays local:
  every real project record. The sanitized exporter is test-only support code that refuses any
  project outside `tests/fixtures` and accepts only an allowlist of artifact kinds.

## Filesystem safety

* **POSIX:** directory file descriptors with `O_NOFOLLOW | O_DIRECTORY`; children are created
  relative to the descriptor, so a swapped path component cannot redirect them.
* **Windows (design, not verified):** open the project root, `.forgem`, `sessions` and the record
  folder with `FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT`, without delete
  sharing; reject reparse points on each handle; compare `GetFinalPathNameByHandleW` with the
  parent; create children relative to the folder handle (`NtCreateFile`, `RootDirectory`,
  `FILE_CREATE`, `FILE_OPEN_REPARSE_POINT`); delete through the handle. The folders are kept
  non-empty because a junction cannot be set on a non-empty directory. **That statement is
  unconfirmed** and must be checked against Microsoft's `FSCTL_SET_REPARSE_POINT`
  documentation and by test.
* **Gate:** a Windows-native race test (an adversary thread repeatedly swapping a junction while
  recording; zero files may appear outside the project) must pass in M3.1. Otherwise recording
  is disabled on Windows with a clear message, "Run Without Recording" is offered, and the
  residual risk is not accepted silently. Complete confinement is not claimed until then.
* **Unsupported storage, all systems:** network and remote filesystems (Linux NFS, CIFS, SMB2,
  9p; macOS nfs, smbfs, afpfs, webdav; Windows remote drives, UNC paths, cloud-placeholder
  reparse tags). Recording is refused there.
* No directory rename is used (see *Finalization*), so no same-filesystem assumption is needed.
  An existing record id is never reused or overwritten. An interrupted record is never removed
  automatically.
* Record ids are allocated under the budget lock. An id from the same second as an existing
  record gets a suffix that sorts after it, so retention always removes the oldest record first.

## Renode design

### Trace

Renode's execution tracer is enabled per target through the Monitor. The raw trace file is stored
with provenance (Renode version, trace options, output format), the `instruction-order`
clock label and completeness. ForgeM uses synchronous binary `PCAndOpcode`, format version
5, without compression. Synchronous writing avoids Renode's default unbounded trace queue.
The reader in Renode's own tooling is used in tests only. The raw file has no wall-clock or
virtual timestamps.

The recorder enables capture before continuing the target with GDB. A healthy stop pauses
emulation and requests a native flush before the owned engine is stopped. The record marks a
trace incomplete if a command fails, Renode dies, the header is missing, or any offered bytes
are lost to a cap. Each raw artifact counts toward the same project reservation and artifact
and record caps as UART. The Renode staging guard polls native files, so a writer can overshoot
the staging ceiling between polls. The recorder counts the excess and keeps only the permitted
prefix.

### Clocks

`log-timestamps-type=Both` prints `[host: … | virt: …]` lines in the Renode logger. It is
**undocumented**: it rests on the v1.17.1 source and one local observation, so it is a labelled
implementation detail pinned to 1.17.1. Virtual-time resolution is coarse, and host time is never
converted to virtual time.

The file sink runs with synchronous logging, repeat collapse disabled and per-write flushing.
ForgeM promotes only complete bus-access lines from the selected peripherals. It preserves
both source timestamps byte for byte, designates `renode-virtual` as the primary artifact
clock, and lists `host-wallclock` alongside it in provenance. The wall-clock field is a local
time of day without a date or timezone. Unrelated log lines count as filtered bytes and are
left in the private staging folder. The raw staging ceiling counts those bytes too.

### ForgeM-owned configuration

1. Read the user's effective configuration by Renode's own order: `--config`, else
   `<renode root>/renode.config`, else `~/.config/renode/config` (platform equivalent).
2. Copy only allowlisted compatible keys (display and terminal behaviour, log presentation) into
   a configuration file in the run's work folder. Behaviour-affecting translation keys and
   plugins are excluded unless allowlisted.
3. Override only what recording needs: log timestamp type when peripheral logging is on, history
   path into the work folder, and logging synchronicity as required.
4. Before launch, show the *names* of overridden and dropped keys. A recorded run also
   suppresses a nonempty inherited `STARTUP_COMMAND` and names that override in the notice.
5. Record the source kind, the SHA-256 of the user's file and allowlisted key names.
   Unknown keys can themselves contain sensitive text, so the record holds only their count.
6. Never write the user's file. Document how recorded and unrecorded runs differ.

### `TMPDIR`

Checked in this milestone against Renode 1.17.1 on Debian 13 (Linux only). With `TMPDIR` set to
a ForgeM-owned folder, Renode's `renode-<pid>` folder and the .NET runtime's `clr-debug-pipe-*`
and `dotnet-diagnostic-*` files were created inside it and nothing new appeared in `/tmp`. After
SIGTERM the pipes were gone but `renode-<pid>` with a temporary file remained inside the owned
folder, so removing the work folder cleans it. Renode's own start-up cleanup deletes *other*
dead `renode-<pid>` folders in its temporary directory; redirecting keeps that sweep inside the
ForgeM folder. Open: Unix-socket path length (108 bytes on Linux, 104 on macOS) must be checked
with macOS's long `$TMPDIR`; macOS and Windows behaviour is unverified.

**M3.3c outcome.** `renode_temp_env` (`forgem/core/simulator.py`) gives Renode
`TMPDIR=<work>/tmp` (mode 0700) for every Renode run ForgeM plans, recorded or not, because the
leak it prevents does not depend on recording. Before the change a `renode-<pid>` folder was
left in `/tmp`; after it, Renode 1.17.1 made its `renode-<pid>` folder, `clr-debug-pipe-*` and
`dotnet-diagnostic-*-socket` inside `<work>/tmp`, nothing new appeared in `/tmp`, and the work
folder was deleted (`tests/test_real_renode_lifecycle.py`, Linux). The socket-length question
was **not** checked on a macOS runner as planned: the hosted macOS job has no Renode, and ForgeM
has no managed Renode for macOS. Instead, a `<work>/tmp` longer than 60 filesystem-encoded bytes
(`RENODE_TMPDIR_MAX`) is not used, which leaves room for the runtime's
`/dotnet-diagnostic-<pid>-<key>-socket` name within the 104-byte macOS limit. Renode then keeps
the system temporary folder, as before Phase 03. macOS's usual `$TMPDIR` takes this path, so
macOS containment is not claimed; Windows is not checked.

**R3 note (M3.3c).** A downloaded archive is deleted after a successful unpack. It is kept only
when unpacking did not finish, and it is hashed again against the pinned SHA-256 before the next
attempt reuses it. A mismatch discards it and downloads again. `.part` files and archives that
fail the check are always deleted (`_fetch_pinned`, `tests/test_renode_lifecycle.py`).

### Monitor client

Today the Monitor text protocol is used by the live sampler (`forgem/debug/live.py`). M3.3b
extracts one client and the sampler uses it. It stays separate from debugger and simulator
logic and respects the private-network isolation (SEC-02).

## QEMU design

* UART: `-chardev file,id=…,path=…` with the serial device attached to it, replacing
  `-serial stdio` for recorded runs. Stdout then holds only diagnostics and, unless the
  opt-in artifact is on, semihosting output. `-chardev file` opens `O_WRONLY|O_CREAT|O_BINARY` and
  writes raw bytes (QEMU 9.2.4 `chardev/char-file.c`, `chardev/char-fd.c`). End-to-end
  byte-exactness through a guest UART was verified in M3.1 with real firmware sending
  0x00–0xFF, invalid UTF-8, NUL bytes and repeated patterns (`tests/test_real_records.py`).
* Semihosting stays a separate channel and artifact (`semihosting-bytes`), opt-in. M3.1
  verified the separation on QEMU 9.2.4-1: `-semihosting-config enable=on,chardev=<id>` with a
  dedicated `-chardev file` keeps semihosting bytes out of stdout diagnostics and out of UART.
  Without the grant no semihosting artifact is written and UART stays byte-exact
  (`tests/test_real_records.py`).
* Pinned install: the archive SHA-256 below, compared before extraction.
* Machines: the five mapped today. QMP, snapshots and tracing remain QEMU-01 (Phase 05).

## Command line

`forgem records list|show|pin|unpin|delete|finalize|check PROJECT [ID]`, catalogued in the
command catalog (ADR 0008) and the generated command reference. `forgem session PROJECT` is
unchanged.

| Subcommand | Behaviour |
|---|---|
| `list` | Records with state (active, interrupted, finalized, invalid), size, outcome, verdict, pinned. |
| `show` | One record's manifest, artifacts and integrity result. `--json` for automation. |
| `pin`, `unpin` | Toggle protection from retention. |
| `delete` | **Destructive.** Requires `--yes`, or the record id typed at a prompt. Without a terminal and without `--yes` it exits 2. A pinned record must be unpinned first. |
| `finalize` | Close an interrupted record as `by: "recovery"`. Refuses an active record. Deletes nothing. |
| `check` | Verify integrity, then evaluate assertions offline from the saved evidence. |

Exit codes follow `forgem session`: 0 success, 1 a problem was found (integrity, failed check),
2 usage error, unopenable project, missing confirmation or the Q2 budget refusal.
`--record`, `--no-record` and `--capture` are added to `forgem simulate` and
`forgem check --simulate`.

## Responsiveness (M3.2)

Asynchronous loading of `session.json` (ADR 0009 known issue), SVD parsing and the New Project
catalog (ADR 0010 known issue), reusing the Phase 02 health and discovery services (ADR 0007).
Results carry the project identity and are dropped when it changed. Cancellation is safe. The
test measures the Qt event-loop gap against a deliberately slow loader and states the bound.

## Hosted real-engine job (M3.3a)

A new Ubuntu job, independent of the existing seven. Evidence tooling counts eight jobs.

| Tool | Pin and check |
|---|---|
| Renode 1.17.1 | Archive SHA-256 `ac94177678f0ad8f76f0a95bb1b8ad666b448d9a71545b1a06c80b3a847f8d9c` (already pinned in the installer); tag commit `e91f8232b77f0b73d8f0804da6d2b231be4af046`. |
| Arm GNU Toolchain 14.2.rel1 (x86_64 Linux) | SHA-256 `62a63b981fe391a9cbad7ef51b17e49aeaa3e7b0d029b36ca1e9c3b2a9b78823`, equal to Arm's published checksum and to the archive downloaded for this design (149,739,784 bytes). |
| GDB | The GDB bundled with that toolchain: `GNU gdb (Arm GNU Toolchain 14.2.Rel1 (Build arm-14.52)) 15.2.90.20241130-git`. |
| xPack QEMU 9.2.4-1 | SHA-256 `203dc2c71e25fcf97b95181328e9b888cc8092ff404bffd4d267b9defabcb698`, stored in the repository. |

Every archive is verified before extraction, cached ones again. A mismatch fails the job. No `apt`
fallback, no checksum fetched from the page being verified, no `secrets.*`. The runner image
version is recorded in the evidence, because system libraries can drift against the bundled GDB.
The `pyelftools` hash is pinned in M3.4. Coverage is Linux only: no Windows, no macOS, no hardware.

## Test matrix

| Area | Unit | Real files | Real engine | GUI | Linux | Windows | macOS |
|---|---|---|---|---|---|---|---|
| Manifest, migration, caps, retention | yes | yes | no | no | yes | CI | CI |
| Filesystem races | no | yes | no | no | yes | **native required** | yes |
| UART lossless and index | yes | yes | Renode, QEMU | no | yes | portable parts | portable parts |
| Redaction and `.gitignore` | yes | yes | no | no | yes | CI | CI |
| Monitor client, REN-01 | yes | yes | Renode | no | yes | not verified | not verified |
| Trace and peripheral log | yes | yes | Renode | no | yes | not verified | not verified |
| Assertions and offline replay | yes | yes | golden | no | yes | CI (pure Python) | CI (pure Python) |
| Async loading and record view | yes | yes | no | yes | yes | CI | CI |
| Hosted real-engine | no | no | Renode, QEMU, GCC, GDB | no | yes | no | no |

Mocks are not accepted as evidence for engine or filesystem behaviour. Skipped tests are reported as
skipped. OpenOCD, pyOCD and J-Link remain unverified on physical hardware.

## Expected implementation boundaries

Names marked *new* are provisional and are decided in M3.1 and later.

* **Extend:** `forgem/core/workspace.py` (atomic write, confinement, schema), `forgem/core/simulator.py`
  (QEMU command line, `install_qemu`, work-folder disposal, Renode script), `forgem/engines/session.py`
  (separate raw streams), `forgem/engines/renode.py`, `forgem/engines/qemu.py`,
  `forgem/core/checker.py`, `forgem/core/commands.py`, `forgem/cli.py`, `forgem/debug/live.py`
  (use the shared Monitor client), `docs/security/THREAT_MODEL.md`, `docs/reference/commands.md`
  (generated), `.github/workflows/ci.yml`.
* **New:** a Qt-free record service and manifest module, a filesystem-safety module with POSIX and
  Windows backends, a redaction module, a UART store, the shared Renode Monitor client, the Renode
  configuration merge, test-only sanitized-export support, test fixtures including the GPIO firmware.
* **Out of Phase 03:** QMP memory reads, the EVT-01 event model, Robot Framework, vendoring Renode's
  trace reader, any hardware claim, any Git command, converting between clock domains.

## Risks and limitations

| Item | Mitigation or status |
|---|---|
| Windows confinement is unverified | M3.1 native race test, otherwise recording is disabled on Windows |
| `log-timestamps-type` is undocumented | Labelled implementation detail, pinned to 1.17.1 |
| Virtual-time resolution is coarse | Stated in the record |
| Renode logger INFO lines reach the console | Documented |
| macOS socket-path length with a long `TMPDIR` | Not checked on macOS (no Renode on the hosted macOS runner); ForgeM skips the redirect when `<work>/tmp` is over 60 characters, so macOS keeps the system folder and containment there is not claimed (M3.3c) |
| Unrecorded runs keep lossy, bounded in-memory output (4,000 lines) | Pre-existing; not changed by Phase 03 |
| Network filesystems are refused for recording | By design, with a message |
| Runner image drift against the bundled GDB | Record the image version |
| QEMU UART byte-exactness not yet tested end to end | M3.1 test |
| A moved project folder loses its local recording permission (binding mismatch) | By design: recording turns off and ForgeM says why |
| Windows replacement of `manifest.json` is not documented as atomic | A missing manifest or a lone `.tmp` reads as interrupted |
| No native Windows or macOS real-engine runs, no hardware | Not claimed |
| Renode source line references were read from a local checkout and not opened as links | Re-checked when each command is implemented |

## Sources

Official documentation and the pinned source are the references for each command; anything only
observed locally is labelled as such. Line numbers were read from a local checkout of the tags,
not by opening each link.

**Renode 1.17.1** (`renode` at `e91f8232b77f0b73d8f0804da6d2b231be4af046`, `renode-infrastructure` at
`137582ff0564c25f0bf3ea24870018c87a66f88c`):

* [Renode documentation](https://renode.readthedocs.io/en/latest/) (latest only; no version-specific guarantee is taken from it)
* [Monitor syntax](https://renode.readthedocs.io/en/latest/basic/monitor-syntax.html)
* [Execution tracing](https://renode.readthedocs.io/en/latest/execution-tracing/execution-tracing.html)
  documents `CreateExecutionTracing` and `DisableExecutionTracing`. The pinned
  [`ExecutionTracer.cs` implementation](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Peripherals/Peripherals/CPU/ExecutionTracer/ExecutionTracer.cs#L25-L59)
  defines the binary, compression and synchronous options. The matching
  [`execution-tracing.robot` test](https://github.com/renode/renode/blob/e91f8232b77f0b73d8f0804da6d2b231be4af046/tests/unit-tests/execution-tracing.robot#L265-L281)
  exercises binary `PCAndOpcode`.
* [Logger commands](https://renode.readthedocs.io/en/latest/basic/logger.html) document
  `logFile` and `LogPeripheralAccess`. The per-write flush option is in
  [`LoggerFileCommand.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Extensions/UserInterface/Commands/LoggerFileCommand.cs#L30-L53)
  and [`FileBackend.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Main/Logging/Backends/FileBackend.cs#L19-L47).
  [`SystemBus.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Main/Peripherals/Bus/SystemBus.cs#L685-L701)
  defines the `LogPeripheralAccess` enable and disable switches. ForgeM tests the exact
  `Both` output and the selected GPIO line shape in `tests/test_real_renode_capture.py`.
* [Working with machines](https://renode.readthedocs.io/en/latest/basic/machines.html)
  describes pausing. The exact Monitor `pause` acknowledgement is defined in
  [`PauseCommand.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Extensions/UserInterface/Commands/PauseCommand.cs#L14-L23).
* [`Program.cs`, configuration selection, lines 113 to 128](https://github.com/renode/renode/blob/e91f8232b77f0b73d8f0804da6d2b231be4af046/src/Renode/Program.cs#L113-L128)
  defines `--config` precedence. [`ShellProvider.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Extensions/UserInterface/ShellProvider.cs#L21-L41)
  defines the history setting and reads the startup command environment setting.
* [`TemporaryFilesManager.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Main/Utilities/Paths/TemporaryFilesManager.cs#L119-L150)
* [`UartFileBackend.cs`, `FileMode.CreateNew`, lines 56 to 62](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Extensions/Utilities/UartFileBackend.cs#L56-L62)
* [`FilePath.cs`, `SequencedFilePath` moves an existing file aside, lines 177 to 228](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Main/Utilities/Paths/FilePath.cs#L177-L228)
* [`Logger.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Main/Logging/Logger.cs) and [`LogEntry.cs`](https://github.com/renode/renode-infrastructure/blob/137582ff0564c25f0bf3ea24870018c87a66f88c/src/Emulator/Main/Logging/LogEntry.cs)

**QEMU 9.2.4** (tag `v9.2.4`, commit `b2995afed254e4804611df52210067a4d5dbdf0b`):

* [`chardev/char-file.c`](https://gitlab.com/qemu-project/qemu/-/blob/v9.2.4/chardev/char-file.c#L74-L78)
* [`chardev/char-fd.c`](https://gitlab.com/qemu-project/qemu/-/blob/v9.2.4/chardev/char-fd.c#L37)
* [`qemu-options.hx`](https://gitlab.com/qemu-project/qemu/-/blob/v9.2.4/qemu-options.hx#L3693)

**Locally observed, not documented:** `log-timestamps-type=Both` output and the Renode `TMPDIR`
behaviour above (Debian 13, Linux only).

**Windows design (not read or verified in M3.0):** Microsoft Learn pages for `CreateFileW`,
`NtCreateFile`, `GetFinalPathNameByHandleW`, `GetFileInformationByHandleEx` and
`FSCTL_SET_REPARSE_POINT` are to be read and cited in M3.1 before any Windows claim is made.
