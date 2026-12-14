# 0011 Session records: opt-in, lossless, local engineering evidence

**Status:** Accepted (VS-01; verified on hosted run `49251023736` at `e193931`. The design was
finalized and owner-approved in milestone M3.0 on 2026-12-13, with the hybrid configuration
decision; the M3.6 acceptance review on 2026-12-14 confirmed that the code follows it)

## Context

ADR 0009 made `forgem.core.workspace` the one owner of `<project>/.forgem/session.json` and said
that debug-session logs, Logic Analyzer captures and RTOS observations are not persisted, and that
"when a later task persists them, their records belong in this service". VS-01 requires the first
such persistence: a simulation or debugging session whose evidence can be kept, reopened,
validated and asserted on later.

Today ForgeM keeps none of it. Renode and QEMU output is read as text with `errors="replace"` and
with stderr merged into stdout (`forgem/engines/session.py`), so arbitrary UART bytes are altered
and the two streams cannot be told apart. A simulator work folder is deleted when the session ends
(`discard_workdir` in `forgem/core/simulator.py`). The QEMU installer downloads its checksum
from the same release page as the archive (`install_qemu` in `forgem/core/simulator.py`), so it
proves nothing about the archive.

The original master directive is unavailable, and `PRODUCT_VISION.md` (workflow 1, VS-01)
is the authoritative source. The acceptance criteria this record points to are **proposed,
owner-approved criteria derived from that text**. They are not original directive text.
The full specification is [Phase 03 specification](../development/phase-03-specification.md).

## Decision

1. **Recording is opt-in per project and Off by default; the configuration is hybrid.**
   * **Shared request.** The shared project file may say *what* a target should capture or check:
     the target's `record` object, with requested trace, peripheral logs, semihosting, suggested
     GDB expressions, the run limit and assertions. It never grants permission.
   * **Local permission.** Permissions are local workspace state in `.forgem/sessions/local.json`,
     owned by `forgem.core.workspace`. That file holds the recording switch, per-category grants
     (`gdb-values`, `trace`, `peripheral-logs`, `semihosting`), caps, retention and acknowledged
     disclosures.
   * **Not shared.** The file sits in the ForgeM-ignored sessions folder, and it is bound to the
     canonical project path and a per-user id. A copied, cloned or moved project therefore records
     nothing until its user enables it.
   * **Effective capture.** A category is captured only when it is requested, granted, switched on
     and supported. The manifest records the requested and effective sets with the reason for each
     difference.
   * **CLI.** `--record`, `--no-record` and `--capture` act for one invocation, are never persisted,
     and `--record` grants no sensitive category.
2. **Records live in the project, in `.forgem/sessions/`, and extend ADR 0009.** There is no second
   persistence system. `forgem.core.workspace` keeps `session.json`; a new Qt-free record service
   in `forgem.core` owns the record folders and uses the same atomic-write and confinement
   primitives. The GUI and the CLI use that one service.
3. **A record is a folder with a versioned manifest.** `manifest.json` carries `"schema": 1`, the
   engine and build identity, an allowlisted and redacted launch description, one entry per
   artifact (files, sizes, SHA-256, **clock domain**, completeness, dropped-byte counts), the
   caps in force, the run outcome and the verdict. A newer schema opens read-only. An older one is
   migrated into a new file and the original is kept. An invalid manifest is preserved and listed as
   invalid, never deleted.
4. **Capture state is derived, not stored.** The manifest stores `complete`, `finalization`
   (`by: recorder|recovery`), `run_outcome` and `verdict`. A record is *finalized* when
   `complete` is true, *active* when it is false and a live ForgeM process holds the record's lock,
   and *interrupted* when it is false and the lock is free. `complete: true` means the record was
   finalized, not that the simulation passed. An engine crash can produce a finalized record; a
   ForgeM crash leaves an interrupted one, which is never treated as success (verdict at most
   `warn`, or `not-evaluated`).
   * **Finalization has one definition.** The record folder is created in place, exclusively, and
     is never renamed. A collision draws a new id and never touches the existing folder.
   * **Staging is outside the project.** Engines write raw output into their ForgeM-owned work
     folder, the staging area, and the recorder copies it into the record under the caps.
   * **The commit point is the manifest replacement.** ForgeM `fsync`s every artifact, writes
     `manifest.json.tmp`, `os.replace`s it onto `manifest.json`, and `fsync`s the folder.
   * **Budget is reserved across processes.** Concurrent runs reserve their worst case under a
     project lock, so they cannot each spend the whole budget.
5. **Lossless UART.** Bytes are stored unchanged in a `.bin` file with a binary `.idx` index
   (`FGMUIDX1` header, 28-byte little-endian entries: sequence, offset, length, host-monotonic
   nanoseconds), one entry per poll. Writes go to the `.bin` first. Truncation is explicit and
   exact: `dropped_bytes`, `unindexed_tail_bytes`, and an index that claims more than the file holds
   is an integrity failure. The UI renders text from the bytes; the stored bytes are never replaced.
   QEMU's UART goes through `-chardev file` into a named pipe the recorder drains, so nothing is
   staged on disk. Renode's goes through its UART file backend into a polled regular file:
   Renode 1.17.1 opens that path with `FileMode.CreateNew` and renames anything already there,
   so it cannot write into a pipe. Stdout and
   stderr stay separate. QEMU semihosting output is a separate `semihosting-bytes` artifact,
   opt-in, off by default, and is never merged with UART or diagnostics.
6. **Clock domains are never converted.** Allowed labels are `host-monotonic`, `host-wallclock`,
   `renode-virtual` and `instruction-order`. Host time is never presented as virtual time, and a
   peripheral log keeps its own source timestamps. Conversion needs a verified synchronization
   model, which is not part of this phase (it belongs to EVT-01, ADR 0003).
7. **Caps are enforced, configurable and validated.** Defaults: 64 MiB per artifact, 256 MiB per
   record, 20 unpinned records and 1 GiB per project. Validation requires artifact ≤ record ≤
   total; an invalid value is reported and the default is used. Caps count every file in the
   record, including metadata. A recording run stops with `run_outcome: capture-limit` once a
   source has offered `min(artifact_cap + 16 MiB, 2 × artifact_cap)` bytes, and is refused
   before it starts when the project disk cannot hold its reservation and the active ones;
   `dropped_bytes` is staged minus stored. For QEMU's pipes the ceiling is hard. For Renode's
   polled files it can be overshot by one poll interval of output, which is counted as dropped
   and never stored. Retention removes only the oldest *unpinned* records
   that carry a valid ForgeM manifest or ownership marker. **Pinned records are never deleted
   automatically.** If pinned records alone exceed the project budget, the GUI offers "Run Without
   Recording" with the reason, and the CLI exits 2 unless `--no-record` is given.
8. **Privacy is local by default.** UART, peripheral, trace and GDB observation artifacts stay on
   this computer. `.forgem/sessions/.gitignore`, created by ForgeM and never overwriting an
   existing file or touching the root `.gitignore`, ignores everything in the folder. A user
   shares a record deliberately (pin it, then `git add -f`). ForgeM runs no `git` command. GDB
   observations store stop locations and reasons, and values only for expressions the user listed
   in the target's record settings; raw console and MI history are never stored. The user is told
   before the first recorded run, in the GUI and on the CLI, that UART output and observed
   values can contain secrets. Launch metadata is allowlist-only, with host paths masked and no
   raw argument vector, environment or credential.
9. **Filesystem safety fails closed.** Creating, finalizing and deleting a record never relies on
   a path checked earlier. POSIX uses directory file descriptors with `O_NOFOLLOW`. Windows uses a
   handle-relative chain without delete sharing, reparse-point checks on each handle, and creation
   relative to the parent handle. That Windows design is **not yet verified**; if the Windows-native
   race test in M3.1 cannot show zero files created outside the project, recording is disabled on
   Windows and ForgeM says so. Network and remote filesystems are refused for recording on every
   system. No directory is renamed, so no same-filesystem assumption is made; an existing record
   id is never reused.
10. **Recorded Renode runs use a ForgeM-owned configuration.** ForgeM reads the user's effective
    configuration by Renode's own precedence, copies an allowlist of compatible keys into a file in
    the run's work folder, overrides only what recording needs, and never writes the user's file.
    Before launch ForgeM names the keys it overrode or dropped. The manifest records the source
    kind, the SHA-256 of the user's file and key *names*, never values. `TMPDIR` is redirected for
    the Renode child process only, into the owned work folder, for every Renode run ForgeM plans,
    recorded or not (M3.3c; checked on Linux against Renode 1.17.1). When that folder's path is
    longer than 60 filesystem-encoded bytes, too long for the .NET runtime's Unix-socket names, as under
    macOS's usual `$TMPDIR`, it is left alone; macOS and Windows containment is not claimed.
    ForgeM never deletes a Renode temporary folder outside its own work folder.
11. **Assertions extend the existing Checker.** UART and trace assertions are added to the Checker
    and its reports. They run offline from saved evidence and give the same result. Missing
    evidence gives `skip`, never `pass`. Over a truncated artifact counts are lower bounds:
    `count ≥ k` and `contains` can pass, `count ≤ k`, `== k` and `absent` can fail, anything
    undecidable is `skip`, and a count is reported as `{observed, bound: "lower"}`. A truncated
    trace is never presented as complete. Robot Framework is not introduced.
12. **Trace is raw and opt-in.** Execution tracing is enabled per target (off by default) and the
    raw Renode-produced trace is stored with provenance and a clock label. Renode's own reader is
    used in tests only and is not vendored. The cross-source event model is EVT-01.
13. **Only synthetic test evidence leaves the machine.** Hosted CI runs synthetic, deterministic
    test firmware and uploads only sanitized test evidence, kept for 14 days. A
    test-only exporter refuses any project outside `tests/fixtures`. Real user-project records are
    never uploaded and there is no `secrets.*` use.
14. **Pinned tools.** The real-engine job installs only archives whose SHA-256 is pinned in the
    repository (Renode 1.17.1, Arm GNU Toolchain 14.2.rel1 with its bundled GDB, xPack QEMU
    9.2.4-1) and verifies every archive again before extraction, including cached ones. The QEMU
    value is `203dc2c71e25fcf97b95181328e9b888cc8092ff404bffd4d267b9defabcb698`; ForgeM no longer
    trusts a checksum fetched from the release page it is verifying. There is no `apt` fallback.
15. **One command group.** `forgem records list|show|pin|unpin|delete|finalize|check PROJECT [ID]`,
    catalogued in the command catalog (ADR 0008). `delete` is destructive and needs explicit
    confirmation (`--yes`, or the record id typed at a prompt; without a terminal and without
    `--yes` it exits 2). A pinned record must be unpinned before it can be deleted. `forgem session
    PROJECT` (ADR 0009) is unchanged.

### ADR 0003

No amendment is made now. ADR 0003 is Proposed and describes a future cross-source event model.
This record does not implement it; it only requires that every artifact names its clock domain, which
is a prerequisite for it. Revisit when EVT-01 starts.

## Consequences

* Session evidence becomes a new kind of project state under ADR 0009's owner. Panels do not write
  it.
* Recorded runs differ from unrecorded ones (owned Renode configuration, separate raw streams,
  staging cap). Unrecorded runs keep today's behaviour: output is decoded as
  text, merged with stderr and held in a bounded in-memory buffer (4,000 lines by default, older
  lines dropped), and is not persisted.
* Recording is refused on network filesystems, and on Windows until the handle-relative design is
  shown to hold.
* The threat model needs a row for session records when M3.1 lands; it is not added before the
  controls exist.
* Nothing here claims Windows or macOS real-engine verification, or any physical hardware.

## How it is checked

M3.1 added tests for the manifest, caps, retention, pinning, redaction, the lossless UART and
index cases (many small chunks, index limit, contiguous offsets, dropped bytes, killed writer,
bytes 0x00–0xFF), `.gitignore` conflicts and filesystem races on Linux. It also added the native
Windows refusal (`test_records.py`, `test_recording_config.py`, `test_real_records.py`). M3.3c
and M3.4 added the Renode lifecycle and capture tests. M3.5 added the assertion evaluator and
truncation matrix (`test_assertions.py`), the golden Renode and QEMU runs (`test_real_golden.py`)
and the Session Records view on real record folders (`test_records_view.py`). Evidence for each
milestone is under `.forgem/development/evidence/`. The M3.6 acceptance review maps every VS-01,
QEMU and REN-01 criterion to its evidence in `.forgem/development/evidence/m3-6/README.md`; the
listed tests passed on hosted run `49251023736` at `e193931` on the platforms they name.
Recording on Windows stays refused (fails closed), so the Windows confinement design is not
verified; no native Windows or macOS engine run and no physical hardware is claimed.
