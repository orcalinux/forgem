# Phase 03 M3.1 hard staging ceiling (local verification)

This closes the open M3.1 acceptance item recorded in `../README.md`: engine-owned staging files
could grow between recorder polls. Base `bd6c2ef`. Platform: Debian 13 x86_64, Python 3.13.5,
Renode 1.17.1, xPack QEMU 9.2.4-1, Arm GCC 14.2.1, GDB 16.3. Host paths are masked as `$REPO`,
`$HOME`, `$TMP` and `$USER`. The implementation commit and its hosted run are recorded in the
registry and the handoff, not here.

## What changed

- **QEMU: hard ceiling.** A recorded QEMU run's `-chardev file` targets are named pipes
  (`mkfifo`, mode `0600`) created in the ForgeM-owned work folder. The recorder opens the read end
  before the engine starts with `O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC` and refuses anything
  that is not a FIFO owned by this user. Nothing is staged on disk: bytes past the artifact cap
  are read and counted as dropped, and once a source has offered the staging ceiling
  (`min(artifact + 16 MiB, 2 × artifact)`) the engine is stopped (`capture-limit`).
- **Renode 1.17.1: polled ceiling (documented limitation).** Renode cannot write into a pipe:
  `UartFileBackend` opens a `SequencedFilePath` with `FileMode.CreateNew`, and `SequencedFilePath`
  moves an existing file aside (`File.Move`). Renode-infrastructure `137582ff`, the submodule
  commit of tag `v1.17.1`: `src/Emulator/Extensions/Utilities/UartFileBackend.cs` lines 56–62 and
  `src/Emulator/Main/Utilities/Paths/FilePath.cs` lines 177–228. Renode's UART files stay polled
  regular files; overshoot between two 20 ms polls is counted as dropped and never stored.
- **Disk admission.** `RecordStore.begin` no longer checks the system temp folder (QEMU stages
  nothing; Renode's overshoot is bounded by one poll). It refuses a run when the project disk
  cannot hold its reservation plus the `project_disk_bytes` of every active record.
- **Failure handling.** Any exception in the poll thread stops the engine and leaves the record
  interrupted (`finish` raises `RecordError`); a source that never opened, or produced nothing
  in a `start-failed` run, is incomplete with `staged_bytes`/`dropped_bytes` `null`.
- **Checker.** Recorded runs report serial output from `RunRecording.serial_summary()`;
  `SimulationSession.serial()` skips non-regular files so it can never block on, or steal bytes
  from, a capture pipe.

## Results

| Check | Result | Log |
|---|---|---|
| Full regression suite, working tree | 1,598 passed, 1 skipped (native Windows Job Objects) in 13:23 | `full-suite.txt` |
| Real engines (the hosted real-engine job's six files plus `tests/test_recorder_capture.py`) | 95 passed, 0 skipped | `real-engines.txt` |
| Real records (`tests/test_real_records.py`), an earlier run during the work | 80 passed; the same file is part of the 95 above | `real-records.txt` |
| Strict documentation build | passed, no output in quiet mode | `mkdocs-strict.txt` |
| UI contracts | no unreviewed patterns | `ui-contracts.txt` |

The full suite ran before one cleanup edit that removed an unused local variable from
`RunRecording._pump`; the real-engine run and every later check ran on the final content.

## Failure kept

| Log | Failure | Correction |
|---|---|---|
| `renode-fifo-attempt-1-failed.txt` | The first design used a FIFO for Renode too. Renode moved the FIFO aside to `usart1.txt.1` and wrote a new regular file, so the record held 0 bytes (2 failed, 5 passed) | Pipes are used for QEMU only (`PIPE_BACKENDS`); Renode keeps the polled-file guard |

## Limits of this evidence

- Local Linux only. Named pipes exist on Linux and macOS; Windows recording is disabled (fails
  closed), so the pipe path is never used there.
- The Renode ceiling is not a hard bound: Renode's work folder can hold up to one poll interval
  of output past the ceiling until the engine stops.
- A writer that outruns the recorder waits on the pipe. This slows a QEMU guest that floods its
  UART; it does not lose bytes before the ceiling.
- No physical hardware was used. No VS-01 criterion is claimed complete by this item alone.
