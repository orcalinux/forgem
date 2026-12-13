# Phase 03 M3.1 local verification (session record and artifact persistence)

Implementation commit: `05dfc6f567abfc7db184900495f58f15d3c82bc2` (base `653e3cd`). The local
runs below were made on the working tree that became this commit; `manifest.json` hashes the bound
files from a `git archive` export of the commit, not from the working tree. Platform: Debian 13
x86_64, Python 3.13.5, Renode 1.17.1, xPack QEMU 9.2.4-1, Arm GCC 14.2.1, GDB 16.3. Host paths are
masked as `$REPO`, `$HOME` and `$TMP`.

| Check | Result | Log |
|---|---|---|
| Full regression suite, final tree | 1560 passed, 1 skipped (native Windows Job Objects) in 12:36 | `full-suite.txt` |
| Record store (`tests/test_records.py`) | 42 passed | `records-attempt-3.txt` |
| Recording configuration (`tests/test_recording_config.py`) | 30 passed | `recording-config.txt` |
| Real engines (`tests/test_real_records.py`) | 5 passed, then the 2 semihosting cases passed | `real-records-attempt-3.txt`, `real-semihosting-attempt-2.txt` |
| Concurrent link-swap race, repeated | 8 of 8 passed | `race-repeat-8.txt` |
| Focused set (records, configuration, real engines, commands, simulator, CLI, workspace, project, checker, gutter graphs) | 208 passed | `focused.txt` |
| Strict documentation build | built, no warnings | `mkdocs-strict.txt` |
| Docs, help-icon and architecture tests | 25 passed | `docs-tests.txt` |
| UI contracts | no unreviewed patterns | `ui-contracts.txt` |
| `task_queue.py check` | 82 tasks valid; roadmap current | `task_queue.txt` |

The focused set ran before the architecture correction below (`forgem/core/health.py`,
`forgem/engines/providers.py`, `forgem/core/recorder.py`); the full suite and the docs and
architecture tests ran after it, on the committed content.

## What the real-engine tests show

- Renode 1.17.1 (STM32F103) and QEMU 9.2.4-1 (netduino2) firmware send bytes 0x00 to 0xFF,
  invalid UTF-8, NUL bytes and a repeated pattern; the stored UART artifact equals the sent
  bytes exactly and its index covers it contiguously.
- A firmware that never stops writing is cut at the staging ceiling; the artifact is marked
  incomplete, the record truncated, dropped bytes are counted, and the kept bytes are an exact
  prefix of the stream. The check reports a warning, not a pass.
- A recorded Renode run leaves no `forgem-renode-*` work folder behind.
- QEMU semihosting, with `-semihosting-config enable=on,chardev=<id>` and its own
  `-chardev file`, lands only in the `semihosting-bytes` artifact. Without the grant no
  semihosting artifact exists and the manifest gives the reason `not-granted`.

## Failures kept, and what fixed them

| Log | Failure | Correction |
|---|---|---|
| `records-attempt-1-failed.txt` | Retention removed a newer record; after the record folder was swapped for a link, `finalize` reopened the record by path, was (correctly) refused, and so failed to return its result | `_next_record_id` (below); `finalize` builds its result from the descriptor it already holds |
| `records-attempt-2-failed.txt` | Retention order still wrong for same-second ids | `_next_record_id` |
| `real-records-attempt-1-failed.txt` | Linux refused to record: `platform_problem` looked for `os.replace` in `os.supports_dir_fd`, where CPython never lists it | Check `os.rename`, which uses the same `renameat` |
| `real-records-attempt-2-failed.txt` | Renode cap case kept 0 bytes: a fixed 1 MiB manifest allowance exceeded the 256 KiB record cap | `Caps.manifest_allowance = min(1 MiB, record cap / 4)` |
| `real-semihosting-attempt-1-failed.txt` | Test firmware did not compile (`REG` undefined) | Fixture corrected; no product change |
| `full-suite-attempt-1-aborted.txt` | `test_core_reaches_engines_only_for_ports_and_the_registry`: `forgem/core/recorder.py` imported `forgem.engines.providers` | `installed_version` moved to `forgem/core/health.py`; the providers function delegates to it. The run was stopped after the fix because it was testing a mixed tree |

An earlier full-suite attempt (`full-suite-2`) produced no output: its background process ended
with the shell session that started it. It tested nothing and is not counted.

## Cross-platform correction

Hosted run `49170669012` failed on the original implementation commit. The retained failure
excerpts and job metadata are in `../ci-49170669012/`. Correction
`1b4c4113afb9be8666678c1d7626f6f814acbb01` opens byte streams in binary mode and exercises
the directory-swap race until both record creation and refusal are observed.

| Check on the correction | Result | Log |
|---|---|---|
| Full Linux regression suite | 1,560 passed, 1 skipped (native Windows Job Objects) | `full-suite-after-correction.txt` |
| Focused architecture, record, configuration, simulator and Checker tests | 132 passed, including 7 real simulator cases | `focused-after-correction.txt` |
| Directory-swap race | 8 of 8 passed | `race-repeat-after-correction.txt` |
| Race sensitivity check | 5 of 5 failed on the outside-write assertion during a temporary source mutation that removed the no-follow protection | `race-negative-control.txt` |
| Strict documentation build | Passed | `mkdocs-after-correction.txt` |

The sensitivity check used disposable filesystem fixtures. The correction preserves the
no-follow protection and the invariant that the outside directory stays empty.

## Limits of this evidence

- Local Linux only. Hosted CI on the correction is run `49175412566`, without real engines.
- Windows recording is disabled (fails closed); the Windows refusal is tested natively only on
  the hosted Windows jobs. macOS confinement runs only on the hosted macOS jobs.
- The GUI does not record until M3.5. GDB values, trace and peripheral logs are not captured.
- No physical hardware was used. No VS-01 criterion is claimed complete by M3.1 alone.
