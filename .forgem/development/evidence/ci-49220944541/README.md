# M3.3c Renode lifecycle acceptance

GitHub Actions run `49220944541` passed all eight jobs on commit `03fbf82645c0339467b0bac4d120b9936ffb7b98`,
tree `8e786797f50a6e794e4cd673b2cb6bb72cb5dd8e`. The run and job identities are in `run.json` and `jobs.json`.

| Job | Result |
|---|---|
| Offline documentation and rendering | 12 passed in 47.79s |
| windows-latest · Python 3.10 | 1458 passed, 167 skipped in 1059.03s (0:17:39) |
| ubuntu-latest · Python 3.12 | 1563 passed, 62 skipped in 669.43s (0:11:09) |
| macos-latest · Python 3.10 | 1551 passed, 74 skipped in 495.10s (0:08:15) |
| macos-latest · Python 3.12 | 1551 passed, 74 skipped in 646.46s (0:10:46) |
| Ubuntu real engines (pinned) | 87 passed, 6 skipped in 209.33s (0:03:29) |
| ubuntu-latest · Python 3.10 | 1563 passed, 62 skipped in 873.32s (0:14:33) |
| windows-latest · Python 3.12 | 1458 passed, 167 skipped in 904.50s (0:15:04) |

The Ubuntu real-engine job verified the pinned archives before extraction and used
Renode 1.17.1, xPack QEMU 9.2.4-1 and Arm GNU Toolchain 14.2.Rel1 with GDB
15.2.90.20241130-git. Six FreeRTOS cases skipped because the pack was absent.
The six native OS/Python jobs ran the portable regressions. Their logs retain each
skip and its reason, including the Windows fail-closed recording cases.

| Criterion | Evidence |
|---|---|
| Original task criteria | The [Renode guide](../../../../docs/user-guide/renode.md) covers setup and lifecycle. ForgeM builds on the official Renode implementation and exercises it in the pinned Ubuntu real-engine job. |
| R1 | `test_two_recorded_renode_sessions_at_once_do_not_collide` exercised concurrent real Renode runs with isolated endpoints and owned folders. |
| R2 | `test_a_renode_killed_while_running_leaves_a_finalized_crash_record` checked a finalized failure record, signal and redacted output summary. Portable tests check bounded diagnostics and CLI presentation. |
| R3 | `test_renode_lifecycle.py` checks pinned archive reuse, modified-cache refusal and interrupted install behavior. The independent local retry used the official release archive and ran the installed engine (`../m3-3c/managed-install.txt`). |
| R4 | Strict MkDocs and the hosted docs lane passed. The local staged source passed all 404 rendered Help checks, with dark and light Renode guide captures under `../m3-3c/`. |
| R5 | `test_renode_keeps_its_temporary_files_in_the_forgem_work_folder` checked Linux child-only `TMPDIR` and cleanup. The long-path test covers the fallback. |
| R6 | Pinned engine and portable lanes ran `test_renode_monitor.py`. The same shared Monitor client supplies the live sampler, with original evidence in `../ci-49206151076/`. |
| R7 | The pinned Ubuntu lane ran `test_real_simulation.py`. The local staged full suite also ran the real Renode/QEMU regression cases and passed 1,624 tests with one native Windows Job Objects skip. |

This verifies Renode workflows on Linux. Native Renode on macOS and Windows, and
physical hardware, have no coverage here. Recording continues to fail closed on
Windows. Renode keeps the system temporary directory when its owned path would
exceed the `.NET` runtime socket allowance.

The retained job transcripts contain only the pytest totals and skip reasons,
with runner paths masked. All run data came from test-authored fixtures. The
workflow uploaded no session records. Earlier failed and cancelled results remain
in their original evidence directories.
