# M3.3a hosted real-engine verification

GitHub Actions run `49195959181` passed all eight jobs on revision
`0aafbc218f19a0002f5eaa853a49f2e88382bcf5`. This is the first passing run of the
independent **Ubuntu real engines (pinned)** job together with the unchanged
cross-platform matrix.

| Job | Passed | Skipped |
|---|---:|---:|
| Offline docs and rendering | 12 | 0 |
| Ubuntu real engines (pinned) | 59 | 6 |
| Ubuntu Python 3.10 and 3.12, per job | 1,508 | 58 |
| macOS Python 3.10 and 3.12, per job | 1,500 | 66 |
| Windows Python 3.10 and 3.12, per job | 1,418 | 148 |

The six matrix skip inventories match run `49182398308` (M3.2) once line numbers are
removed.

## Real-engine job

Every tool comes from a pinned archive. Its SHA-256 is stored in `.github/workflows/ci.yml`
and checked on every run before extraction. A mismatch fails the job. There is no `apt` or
unpinned fallback.

| Tool | Version reported in the log | Archive SHA-256 |
|---|---|---|
| Arm GNU Toolchain | 14.2.Rel1 (arm-14.52), GCC 14.2.1 20241119 | `62a63b981fe391a9cbad7ef51b17e49aeaa3e7b0d029b36ca1e9c3b2a9b78823` |
| GDB (bundled with the toolchain) | 15.2.90.20241130-git | (inside the toolchain archive) |
| Renode | v1.17.1 (linux-portable) | `ac94177678f0ad8f76f0a95bb1b8ad666b448d9a71545b1a06c80b3a847f8d9c` |
| xPack QEMU | 9.2.4-1 | `203dc2c71e25fcf97b95181328e9b888cc8092ff404bffd4d267b9defabcb698` |

The job ran `tests/test_real_toolchain.py`, `test_real_simulation.py`, `test_real_records.py`,
`test_breakpoints_real.py` and `test_external_attach.py` against those tools. The six skips
are FreeRTOS cases: the `ARM.CMSIS-FreeRTOS` pack is not installed on the runner. They are
skips, not passes.

The cache holds only the downloaded archives (`real-engine-archives-v2`). Every run checks
them again and extracts them into fresh folders, so no cached binary is run without
verification. This run missed the cache, downloaded all three archives, verified them and
extracted them.

The real-engine firmware and UART data are test-authored and deterministic. No user-project
session record is produced or uploaded. The run uploads no artifacts, and the logs kept here
contain no credentials.

## How M3.3a got here

Failed and superseded runs are kept and not counted as verification.

| Run | Revision | Result | Root cause or reason kept |
|---|---|---|---|
| `49187598821` | `1de4a51` | **failed** | All six matrix jobs failed `test_task_queue`: the workflow change made USER-08's bound `ci.yml` stale. The real-engine job had 8 failures, all because Arm GNU ld 2.43.1 prints `LOAD segment with RWX permissions`, which ForgeM counted as a compiler warning. The cache key was a placeholder. See `failed-49187598821/`. |
| `49191436261` | `18c134b` | **failed** | Matrix passed. Real-engine: 1 failure, `test_gpio_blink_on_simulated_stm32f103`. The Logic Analyzer got only 4 samples in a fixed 1.5 s sleep on the loaded runner. See `failed-49191436261/`. |
| `49193861236` | `ec8e8cb` | passed 8/8, superseded | The cache stored extracted tool folders, so a cache hit would have run cached binaries without checking them again. Fixed in `0aafbc2`. See `superseded-49193861236/`. |
| `49195959181` | `0aafbc2` | **passed 8/8** | This record. |

Fixes: `forgem/core/diagnostics.py` ignores only the generic ld *warning* about RWX LOAD
segments (other linker warnings still count, and strict mode still fails on a real compiler
warning with the pinned toolchain). The GPIO test now waits up to 20 s for more than 50 samples
and a rising counter. Its assertions are unchanged. The cache key is a fixed string, and the
cache holds archives only.

## Limits

* This is hosted simulator evidence on Ubuntu. It verifies nothing on physical hardware or on
  native Windows or macOS engines.
* The real-engine job installs its Python test dependencies (PySide6, pytest) from PyPI without
  pinned versions or hashes. The engine and toolchain archives are pinned; the Python packages
  are not. Open, to be closed with the next workflow change.
* The cache-hit path, where archives are restored, checked again and extracted, runs for the
  first time on the next push.
* Locally on Linux, one run of the full real-engine subset with the pinned toolchain gave 64
  passed and 1 failed: `test_external_attach` QEMU case got `signal-received` instead of
  `breakpoint-hit`. It passed 5 of 5 isolated reruns and passed in every hosted run here. It
  is recorded as intermittent and not hidden.
