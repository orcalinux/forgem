# Session records

A session record keeps the evidence of one simulated run inside your project, so you can
look at it, check it and keep it after the simulator has stopped. Records are **off unless
you turn them on**, and they **never leave your computer** unless you share one yourself.

!!! note "Where this stands"
    Records are made by `forgem simulate`, by `forgem check --simulate` and by
    **Tools › Check Project in Simulator**. **Tools › Session Records** lists, reopens and
    manages them, and its **Recording Settings…** is where you turn recording on. On
    Windows, recording is turned off for now (see [Limits](#limits)).

## What a record holds

Each record is a folder `.forgem/sessions/<record-id>/` in the project:

| File | Contents |
|---|---|
| `manifest.json` | Versioned description: engine and version, board, firmware SHA-256, how the run ended, artifacts and their SHA-256, caps, whether it is pinned |
| `uart-<n>.bin` | The exact bytes the firmware sent on the serial port: every byte value, invalid UTF-8 and NUL bytes included. Nothing is replaced or dropped silently |
| `uart-<n>.idx` | A binary index: for each chunk, its offset, length and the **host-monotonic** time ForgeM saw it |
| `semihosting-<n>.bin` / `.idx` | QEMU semihosting output, only when it is requested and allowed (see below) |
| `execution-trace.trace` | Renode execution trace (`PCAndOpcode`, clock `instruction-order`), only when requested and allowed. See [Renode](renode.md) |
| `peripheral-log.log` | Renode accesses to the named peripherals (Renode's own `renode-virtual` timestamps), only when requested and allowed |
| `gdb-observations.json` | Where GDB stopped the target during a simulated check: reason, function, file name and line (`host-monotonic`). Expression values only when `gdb-values` is allowed |

The index times are when ForgeM **observed** the bytes on this computer (`host-monotonic`).
They are not the simulator's virtual time and are never presented as such.

A record's state is worked out from its files, never stored:

- **finalized**: ForgeM wrote the final manifest. This means the record is complete, *not*
  that the run passed. A run whose engine crashed still ends in a finalized record with
  `run_outcome: engine-crashed`.
- **active**: a ForgeM process is recording it right now.
- **interrupted**: ForgeM stopped before it finished (for example it was killed). An
  interrupted record is never treated as successful.

The verdict comes from the target's [assertions](#assertions). Without assertions it is
`not-evaluated`, except that a crashed engine or a failed start is `fail`. When a limit
cut an artifact short, the record says `truncated` and how many bytes were dropped. A
truncated artifact is never shown as complete.

## Turning recording on

```sh
forgem simulate PROJECT --record            # record this run
forgem check --simulate --record PROJECT    # record each simulated check
forgem simulate PROJECT --no-record         # never record this run
```

Without `--record` or `--no-record`, ForgeM uses this computer's saved choice for the
project. With no saved choice, nothing is recorded. The flags act for one run only and are
never saved.

In the GUI, open **Tools › Session Records** and choose **Recording Settings…**. Turn on
**Record simulated runs of this project** and any sensitive captures you allow. The first
time you turn something on, ForgeM asks you to confirm that records can contain sensitive
data. That acknowledgement is kept in `local.json` with the settings. Then run **Tools ›
Check Project in Simulator**: each target runs in the simulator and its run is recorded.

If you ask for recording and it cannot be done, the run does not start and the command
exits with code 2. This happens when pinned records already fill the project budget, the
storage is not safe or the computer is not supported. Run again with `--no-record` to
simulate without a record. In the GUI, ForgeM explains why and offers **Run Without
Recording** or **Session Records…** to unpin or delete records first. It never deletes a
pinned record to make room.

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

What each engine can capture:

| Category | Renode | QEMU |
|---|---|---|
| UART | always, when recording | always, when recording |
| `trace` | yes | `unsupported` |
| `peripheral-logs` | yes | `unsupported` |
| `semihosting` | `unsupported` | yes |
| `gdb-values` | yes, during `forgem check --simulate` | yes, during `forgem check --simulate` |

GDB stop locations (no values) are kept in every recorded simulated check.

## Privacy

Treat a record as data from your program. UART output, semihosting output, peripheral
logs, execution traces and saved GDB values can contain anything your firmware handles:
keys, serial numbers, sensor readings or customer data.

**GDB values** deserve particular care. With `gdb-values` allowed, each stop keeps the
current values of the target's `gdb_expressions`, so a record can hold buffers, keys or
personal data that never appear on a serial port. ForgeM keeps only those listed
expressions, at most 512 characters each, and never the raw GDB/MI exchange or console
history. Allow `gdb-values` only for expressions you would be comfortable sharing.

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

## Assertions

A target's `record` block can list assertions. ForgeM evaluates them from the record's
saved files just before it finalizes the record, and again whenever you reopen or check
the record:

```json
"record": {
  "trace": true,
  "assertions": [
    {"kind": "uart.contains", "text": "boot ok"},
    {"kind": "uart.absent", "hex": "deadbeef", "uart": "usart2"},
    {"kind": "uart.count", "text": "tick", "op": ">=", "count": 3, "name": "ticks"},
    {"kind": "trace.reaches", "symbol": "main_loop"},
    {"kind": "trace.absent", "address": "0x08000200"},
    {"kind": "fault.none"}
  ]
}
```

| Kind | Passes when | Needs |
|---|---|---|
| `uart.contains` / `uart.absent` | the bytes (`text` as UTF-8, or `hex`) are / are not in the UART output | UART. Name the port with `uart` when a record has several |
| `uart.count` | the number of occurrences compares with `count` by `op` (`>=`, `<=`, `==`) | UART |
| `trace.reaches` / `trace.absent` | the `symbol` or `address` was / was never executed | an execution trace (Renode). Symbols come from the ELF that ran |
| `fault.none` | GDB stopped the target, and never in a fault handler | GDB stop observations from `forgem check --simulate` |

Each result is `pass`, `fail` or `skip`. Missing evidence is always `skip`, never `pass`:
for example a trace that was not requested, not allowed, or that the engine cannot make.
The record's verdict is `fail` if any result fails, otherwise `skip` if any is skipped,
otherwise `pass`. A crashed engine or a failed start makes the verdict `fail`. A finalized
record is *complete*; whether the run *passed* is this verdict.

### Truncated evidence

An artifact that is not complete (cut by a limit, not flushed, or from an interrupted run)
can prove only what it contains:

| Assertion | Complete artifact | Truncated or incomplete artifact |
|---|---|---|
| `uart.contains`, `trace.reaches` | pass or fail | pass if found, otherwise `skip` |
| `uart.absent`, `trace.absent` | pass or fail | fail if found, otherwise `skip` |
| `uart.count` with `>=` | pass or fail on the exact count | pass if the count already reaches it, otherwise `skip` |
| `uart.count` with `<=` or `==` | pass or fail on the exact count | fail if the count already exceeds it, otherwise `skip` |
| `fault.none` | pass or fail | fail if a fault was seen, otherwise `skip` |

A count from incomplete data is reported as a lower bound (`"bound": "lower"`), never as
an exact count.

### Reproducing a verdict offline

The record stores the assertion definitions it was evaluated with, symbols already
resolved, and their results. `forgem records check PROJECT ID` and the Session Records view
hash every file and evaluate the stored definitions again from the saved files alone. They
then report whether the results equal the recorded ones (`Reproduced`). A record without
stored definitions is evaluated with the target's current ones, with symbols resolved only
from an ELF whose SHA-256 matches the one that ran. A record whose files fail the
integrity check is not evaluated.

## Managing records

**Tools › Session Records** lists the open project's records, newest first, with their state,
run outcome and size. Selecting one reopens it in the background: ForgeM hashes its files and
evaluates its assertions again, and shows separate badges for the record's state, a crashed
run, the verdict, the integrity check, truncation and pinning. **Pin**/**Unpin**,
**Finalize…** for an interrupted record and **Delete…** act on the selected record. Delete
asks first and is unavailable for a pinned record. A slow disk or a large record never
blocks the window.

The same operations are available on the command line:

```sh
forgem records list PROJECT          # every record, its state, size and outcome
forgem records show PROJECT ID       # one record's manifest summary
forgem records check PROJECT ID      # verify the files and evaluate the assertions again
forgem records pin PROJECT ID        # protect it from retention
forgem records unpin PROJECT ID
forgem records finalize PROJECT ID   # close an interrupted record so it can be kept or deleted
forgem records delete PROJECT ID     # asks you to type the id; --yes skips the question
```

`check` exits with 1 when a file does not match the manifest, the verdict is `fail`, or the
offline results differ from those recorded at finalization. Add `--json` for
machine-readable output. A delete removes only the files the record's
manifest names, plus ForgeM's own manifest and lock. A record folder holding anything else
is left in place, and the command reports what remained.

`finalize` marks an interrupted record finalized with `run_outcome: interrupted`. It keeps
the bytes that reached the record, hashes them, and marks every artifact incomplete. It
counts the bytes no index entry covers as `unindexed_tail_bytes` and records the number
of dropped bytes as unknown. It never makes an interrupted run look successful.

Records are separate from the workspace file `.forgem/session.json`, which restores open
files and panels. `forgem session` still reports that workspace state as before.
