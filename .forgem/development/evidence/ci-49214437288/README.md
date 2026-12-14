# M3.1 staging ceiling and M3.3b monitor fix: hosted verification

GitHub Actions run `49214437288` passed all eight jobs on revision
`526cbe38148053e57ff8713696c76210467b6ed2`. It covers two commits on top of `bd6c2ef`:

* `ce34941` (M3.1): a hard staging ceiling for QEMU capture pipes.
* `526cbe3` (M3.3b): the Renode Monitor client notices a close while a command waits, and the
  event-loop stall tests report where a stall fell and which garbage collections overlapped it.
  The stall bound is unchanged at 0.25 s.

| Job | Passed | Skipped |
|---|---:|---:|
| Offline docs and rendering | 12 | 0 |
| Ubuntu real engines (pinned) | 84 | 6 |
| Ubuntu Python 3.10 and 3.12, per job | 1,541 | 59 |
| macOS Python 3.10 and 3.12, per job | 1,533 | 67 |
| Windows Python 3.10 and 3.12, per job | 1,442 | 158 |

Skips are not passes. Once line numbers are removed, the skip inventories match run
`49206151076` (`../ci-49206151076/`) for the real-engine, Ubuntu and macOS jobs. Each Windows job
adds eight skips, all from the tests `ce34941` added:

* Seven skip with "recording is disabled on Windows (ADR 0011, fails closed)": six in
  `tests/test_recorder_capture.py` and one in `tests/test_records.py`.
* One `tests/test_engines.py` case skips with "named pipes are POSIX only".

The added passes are those same eight tests on Ubuntu and macOS, plus
`test_close_ends_a_waiting_command_even_when_the_socket_does_not_wake_it` from `526cbe3`, which
passes in every job and adds the real-engine job's extra pass.

## Real-engine job

* The pinned archives are unchanged from `ci-49206151076`: Arm GNU Toolchain 14.2.Rel1 with its
  bundled GDB, Renode 1.17.1 and xPack QEMU 9.2.4-1. Each archive was checked against its SHA-256
  in `.github/workflows/ci.yml` before extraction. Python dependencies come from
  `requirements-real-engine.txt` with `--require-hashes`.
* The six skips are FreeRTOS cases: the `ARM.CMSIS-FreeRTOS` pack is not installed on the runner.
* The firmware and UART data are test-authored and deterministic. No user-project session record
  is produced or uploaded, and the run uploads no artifacts.

## The failed run that came before

Run `49208667047` on `bd6c2ef` failed 6/8 with two intermittent failures. Its logs and cause
analysis are kept in `../m3-3b/failed-49208667047/`.

* macOS Python 3.12 failed `test_closing_from_another_thread_ends_a_waiting_command`: a close
  from another thread did not wake a Monitor command waiting on its socket. `526cbe3` fixes
  this; the new test fails before the fix and passed 20 of 20 local repeats after it
  (`../m3-3b/monitor-close/`). Both macOS jobs pass here.
* Windows Python 3.12 measured a 0.439 s event-loop gap in
  `tests/test_tool_discovery_async.py`. No product cause was found. `526cbe3` adds diagnostics
  and keeps the 0.25 s bound. Both Windows jobs pass here. That shows only that the stall did
  not recur in this run, not that it cannot. It stays an open intermittent issue in
  `docs/development/CURRENT_HANDOFF.md`.

## What this run does not show

* Hosted simulator evidence on Ubuntu only. No physical hardware, and no native Windows or macOS
  engine runs.
* Recording fails closed on Windows, so record writes run only on POSIX.
* REN-01 R1 to R5 and R7 (M3.3c) are not in this revision.
