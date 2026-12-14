# M3.5 assertions, golden workflows and Session Records acceptance

GitHub Actions run `49243788588` passed all eight jobs on commit `d20f26000e4d6347d9fb42379768ebfaeffbdeb9`,
tree `e00b91de18b1dd4aa39086210359fd2e91992066`. The run and job identities are in `run.json` and `jobs.json`.

| Job | Result |
|---|---|
| Offline documentation and rendering | 12 passed in 45.63s |
| macos-latest · Python 3.10 | 1636 passed, 82 skipped in 542.02s (0:09:02) |
| ubuntu-latest · Python 3.10 | 1648 passed, 70 skipped in 568.62s (0:09:28) |
| ubuntu-latest · Python 3.12 | 1648 passed, 70 skipped in 898.68s (0:14:58) |
| windows-latest · Python 3.12 | 1510 passed, 208 skipped in 692.78s (0:11:32) |
| windows-latest · Python 3.10 | 1510 passed, 208 skipped in 578.87s (0:09:38) |
| macos-latest · Python 3.12 | 1636 passed, 82 skipped in 525.02s (0:08:45) |
| Ubuntu real engines (pinned) | 95 passed, 6 skipped in 307.04s (0:05:07) |

The Ubuntu real-engine job used Renode 1.17.1, xPack QEMU 9.2.4-1 and Arm GNU
Toolchain 14.2.Rel1 with its bundled GDB, after verifying every pinned archive. It
now also runs `tests/test_real_golden.py`: the Renode golden run passes UART, trace
and `fault.none` assertions and reproduces them offline through `forgem records check`;
a faulting firmware gives a failed assertion that also reproduces; without the
`gdb-values` grant no value is kept; and the QEMU golden run passes UART and fault
assertions with trace marked unavailable (VS-01 AC12). The six native OS/Python jobs ran
the portable regressions, including `tests/test_assertions.py` and
`tests/test_records_view.py`. Their logs retain each skip and its reason, including the
Windows fail-closed recording cases. The docs job built MkDocs strictly and ran the real
WebEngine checks.

The local evidence for this commit, including the first failed full run and its
corrections, is in `../m3-5/README.md`.

Native macOS and Windows engine runs and physical hardware have no coverage here.
Recording fails closed on Windows. The FreeRTOS cases skip in the engine job.

The retained job transcripts contain only the pytest totals and skip reasons, with
runner paths masked. All run data came from test-authored fixtures. The workflow
uploaded no session records.
