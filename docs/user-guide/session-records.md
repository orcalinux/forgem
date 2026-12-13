# Session records

A session record keeps the evidence of one simulated run inside your project, so you can
look at it, check it and keep it after the simulator has stopped. Records are **off unless
you turn them on**, and they **never leave your computer** unless you share one yourself.

!!! note "Where this stands"
    Session records are recorded from the command line in this version. The GUI's
    **Simulate** and **Check projects** runs do not record yet. The Sessions view, which
    asks for consent before the first recording, arrives with the Phase 03 assertions
    milestone. On Windows recording is turned off for now (see [Limits](#limits)).

## What a record holds

Each record is a folder `.forgem/sessions/<record-id>/` in the project:

| File | Contents |
|---|---|
| `manifest.json` | Versioned description: engine and version, board, firmware SHA-256, how the run ended, artifacts and their SHA-256, caps, whether it is pinned |
| `uart-<n>.bin` | The exact bytes the firmware sent on the serial port: every byte value, invalid UTF-8 and NUL bytes included. Nothing is replaced or dropped silently |
| `uart-<n>.idx` | A binary index: for each chunk, its offset, length and the **host-monotonic** time ForgeM saw it |
| `semihosting-<n>.bin` / `.idx` | QEMU semihosting output, only when it is requested and allowed (see below) |

The index times are when ForgeM **observed** the bytes on this computer (`host-monotonic`).
They are not the simulator's virtual time and are never presented as such.

A record's state is worked out from its files, never stored:

- **finalized**: ForgeM wrote the final manifest. This means the record is complete, *not*
  that the run passed. A run whose engine crashed still ends in a finalized record with
  `run_outcome: engine-crashed`.
- **active**: a ForgeM process is recording it right now.
- **interrupted**: ForgeM stopped before it finished (for example it was killed). An
  interrupted record is never treated as successful.

The verdict stays `not-evaluated` until assertions arrive, except that a crashed or
failed start is `fail`. When a limit cut an artifact short, the record says
`truncated` and how many bytes were dropped. A truncated artifact is never shown as
complete.

## Turning recording on

```sh
forgem simulate PROJECT --record            # record this run
forgem check --simulate --record PROJECT    # record each simulated check
forgem simulate PROJECT --no-record         # never record this run
```

Without `--record` or `--no-record`, ForgeM uses this computer's saved choice for the
project. With no saved choice, nothing is recorded. The flags act for one run only and are
never saved.

If you ask for recording and it cannot be done, the run does not start and the command
exits with code 2. This happens when pinned records already fill the project budget, the
storage is not safe or the computer is not supported. Run again with `--no-record` to
simulate without a record.

### Shared requests and local permissions

Two places describe recording, and they do different jobs:

- The **project file** (shared with everyone who has the project) may contain a `record`
  block per target. It **asks** for what should be captured: `trace`, `peripheral_logs`,
  `semihosting`, `gdb_expressions`, a `run_limit_s`, and assertions. It never grants
  anything.
- **This computer's permissions** live in `.forgem/sessions/local.json`, which Git ignores.
  The file is bound to this project folder and your user, so a cloned, copied or imported
  project never starts recording by itself.

A sensitive category is captured only when the target asks for it **and** it is allowed
here. `--record` alone allows none of them. Allow one for a single run with
`--capture`:

```sh
forgem simulate PROJECT --record --capture semihosting
```

The categories are `gdb-values`, `trace`, `peripheral-logs` and `semihosting`. Each record's
manifest lists what was requested, what was captured, and why anything requested was not
captured (`not-granted`, `unsupported` or `platform-disabled`).

In this version, a recorded run captures UART on Renode and QEMU, and QEMU semihosting
output when you add `--capture semihosting`. The other categories (`gdb-values`, `trace`,
`peripheral-logs`, and semihosting on Renode) arrive in later Phase 03 milestones and are
reported as `unsupported` until then.

## Privacy

Treat a record as data from your program. UART output, semihosting output, peripheral
logs and (later) saved GDB values can contain anything your firmware handles: keys, serial
numbers, sensor readings or customer data.

- Records stay in the project folder on this computer. ForgeM sends them nowhere.
- ForgeM creates `.forgem/sessions/.gitignore` so Git ignores records. It never edits your
  own `.gitignore`. If a different `.forgem/sessions/.gitignore` already exists, ForgeM
  leaves it alone and records nothing until you remove or restore it.
- ForgeM never runs Git to find out whether a record was committed. To share a record, pin
  it first, then add it deliberately with `git add -f`.
- Manifests keep no raw command lines or environment variables, only an allowlist of launch
  facts (engine, version, board, fixed engine flags). Paths are masked as `$PROJECT`,
  `$TOOLS`, `$TMP` and `$HOME`. Any other absolute path becomes `<abs-path>`.

## Limits

| Limit | Default |
|---|---|
| One artifact (data and its index) | 64 MiB |
| One record | 256 MiB |
| All records of a project | 1 GiB |
| Unpinned records kept | 20 |
| Engine output staged in the temporary folder, per artifact | `min(artifact + 16 MiB, 2 × artifact)` |

Before a recorded run starts, ForgeM reserves its worst case in the project budget. Several
ForgeM processes recording the same project share the one budget, so they cannot each
take all of it. When the engine writes more than the staging ceiling, ForgeM stops the
run with `run_outcome: capture-limit`.

When a new record does not fit, ForgeM deletes the oldest finalized, unpinned records that
pass their integrity check. It never deletes pinned, interrupted, damaged or active
records. When pinned records alone fill the budget, the run is refused.

Recording is refused on network filesystems. On **Windows** recording is turned off:
ForgeM has not yet verified that it can keep record files inside the project folder there
when a folder is replaced by a junction while ForgeM writes. Everything else, including
simulation without a record, works normally on Windows.

## Managing records

```sh
forgem records list PROJECT          # every record, its state, size and outcome
forgem records show PROJECT ID       # one record's manifest summary
forgem records check PROJECT ID      # verify the files against the manifest (exit 1 on mismatch)
forgem records pin PROJECT ID        # protect it from retention
forgem records unpin PROJECT ID
forgem records finalize PROJECT ID   # close an interrupted record so it can be kept or deleted
forgem records delete PROJECT ID     # asks you to type the id; --yes skips the question
```

Add `--json` for machine-readable output. A delete removes only the files the record's
manifest names, plus ForgeM's own manifest and lock. A record folder holding anything else
is left in place, and the command reports what remained.

`finalize` marks an interrupted record finalized with `run_outcome: interrupted`. It keeps
the bytes that reached the record, hashes them, and marks every artifact incomplete. It
counts the bytes no index entry covers as `unindexed_tail_bytes` and records the number
of dropped bytes as unknown. It never makes an interrupted run look successful.

Records are separate from the workspace file `.forgem/session.json`, which restores open
files and panels. `forgem session` still reports that workspace state as before.
