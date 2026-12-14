# M3.3b hosted verification

GitHub Actions run `49206151076` passed all eight jobs on revision
`cdbce2355245a7a0f22ba3782bc1696caf4202c7`. It verifies M3.3b: the shared Renode Monitor
client, the hash-pinned real-engine Python dependencies and the start-failure output fix.

| Job | Passed | Skipped |
|---|---:|---:|
| Offline docs and rendering | 12 | 0 |
| Ubuntu real engines (pinned) | 83 | 6 |
| Ubuntu Python 3.10 and 3.12, per job | 1,532 | 59 |
| macOS Python 3.10 and 3.12, per job | 1,524 | 67 |
| Windows Python 3.10 and 3.12, per job | 1,441 | 150 |

Skips are not passes. The matrix skip inventories match run `49195959181` (M3.3a) once line
numbers are removed, with two additions from M3.3b tests:

* `tests/test_renode_monitor.py` skips its real-Renode case in every matrix job (Renode is not
  installed there; it runs in the real-engine job).
* Windows has one more `tests/test_engines.py` "process groups" skip: the lagging-output start
  failure test uses a POSIX shell stand-in.

## Real-engine job

* The same pinned archives as `ci-49195959181`: Arm GNU Toolchain 14.2.Rel1 with its bundled
  GDB, Renode 1.17.1 and xPack QEMU 9.2.4-1. The archives-only cache was restored, and every
  archive was checked against its SHA-256 in `.github/workflows/ci.yml` again before extraction.
* Python test dependencies now come from `requirements-real-engine.txt` with
  `pip install --require-hashes --only-binary=:all:`, then `pip install --no-deps -e .` and
  `pip check` ("No broken requirements found."). This closes the M3.3a limitation that they
  were unpinned.
* The six skips are FreeRTOS cases: the `ARM.CMSIS-FreeRTOS` pack is not installed on the runner.
* The firmware and UART data are test-authored and deterministic. No user-project session record
  is produced or uploaded. The run uploads no artifacts.

## How M3.3b got here

Failed runs are kept and not counted as verification.

| Run | Revision | Result | Root cause |
|---|---|---|---|
| `49198134722` | `239833e` | **failed** 7/8 | macOS Python 3.10 failed `test_server_that_cannot_be_executed`. A failed start read the engine's output before the drain thread had it and reported only "exited with code 127". Fixed in `32962e3` (`EXIT_OUTPUT_GRACE_S`). Logs: `../m3-3b/failed-49198134722/`. |
| `49204251224` | `32962e3` | **failed** 6/8 | Both Windows jobs failed only `test_the_monitor_protocol_has_one_handler`: the guard compared paths with `/` while Windows produced `\`. Fixed in `cdbce23` by comparing POSIX forms; the guard still covers every module. Logs: `failed-49204251224/`. |
| `49206151076` | `cdbce23` | **passed 8/8** | This record. |

## What this run does not show

* Hosted simulator evidence on Ubuntu only. No physical hardware, and no native Windows or macOS
  engine runs.
* Recording fails closed on Windows, so record writes run only on POSIX.
* REN-01 R1 to R5 and R7 are M3.3c work and are not shown here.
