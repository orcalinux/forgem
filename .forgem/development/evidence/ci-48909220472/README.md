# Health responsiveness fixture correction: hosted acceptance

GitHub Actions run `48909220472` tested commit `2ccdf34d3426bcd5bad266ff7e19449c3c5ff731` and tree `1ecec323ec67bff0bbd17ba1105a0888f85a1967`
(`test(engines): coordinate the health responsiveness probe`).

Workflow: https://github.com/orcalinux/forgem/actions/runs/48909220472

| Job | Result |
|---|---|
| docs | 12 passed in 55.03s |
| macos-py3.10 | 1423 passed, 58 skipped in 591.82s (0:09:51) |
| macos-py3.12 | 1423 passed, 58 skipped in 585.11s (0:09:45) |
| ubuntu-py3.10 | 1430 passed, 51 skipped in 406.95s (0:06:46) |
| ubuntu-py3.12 | 1430 passed, 51 skipped in 580.97s (0:09:40) |
| windows-py3.10 | 1377 passed, 104 skipped in 1013.82s (0:16:53) |
| windows-py3.12 | 1377 passed, 104 skipped in 971.08s (0:16:11) |

All seven jobs passed. Each matrix job ran `forgem --help`, the regression
suite and the UI architecture contracts. Totals equal DEV-01 run `48904745194`,
and skip inventories match it when source line numbers are ignored. The
corrected `test_the_health_model_never_blocks_the_event_loop_while_a_probe_is_slow`
is not skipped anywhere, so it ran and passed on all six OS/Python jobs. That
includes macOS Python 3.10, which failed in run `48907182112` (evidence in
`ci-48907182112/`).

Only `tests/test_health_integration.py` differs from `60b3d1f`. Production
source is unchanged. The test still checks the 0.05-second request bound and
the 0.25-second maximum event-loop gap. It now checks the gap including the first
and last intervals, and it requires more than 20 GUI ticks over at least 0.8
seconds while the version probe is held open.

Local verification of the same bound files (Debian 13, Python 3.13.5) on a
staged export: the full suite passed 1,480 with one native Windows Job Object
skip. Focused health, discovery and registry tests passed 80. Strict docs and UI
contracts passed. A controlled check delivered the Qt timer every 45 ms. The
previous fixture failed it (18 ticks); the corrected fixture passed.

Hosted logs are sanitized excerpts. Hosted runners have no real simulation
engines, Arm GCC or physical targets. Real-engine evidence remains local Linux.
