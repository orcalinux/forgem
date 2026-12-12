# DEV-01 hosted acceptance

GitHub Actions run `48904745194` tested commit `60b3d1f4228679be1e8f3620a9ca557d9a7c2e6c` and tree `9dac3b4669e3017205c3d19ba9716ecfa72e433f`.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48904745194

| Job | Result |
|---|---|
| docs | 12 passed in 43.43s |
| macos-py3.10 | 1423 passed, 58 skipped in 704.69s (0:11:44) |
| macos-py3.12 | 1423 passed, 58 skipped in 688.64s (0:11:28) |
| ubuntu-py3.10 | 1430 passed, 51 skipped in 512.09s (0:08:32) |
| ubuntu-py3.12 | 1430 passed, 51 skipped in 439.94s (0:07:19) |
| windows-py3.10 | 1377 passed, 104 skipped in 857.06s (0:14:17) |
| windows-py3.12 | 1377 passed, 104 skipped in 539.43s (0:08:59) |

All seven jobs completed successfully. Each matrix job exercised `forgem
--help`, the regression suite and the UI architecture contracts. Each passed
63 more cases than CORE-02's implementation run `48896889658`. The skip
inventories match with source line numbers ignored. Device support, board
packages and asynchronous tool discovery had zero skips on all six jobs.

## Acceptance review

| Criterion | Evidence |
|---|---|
| Known, build, debug and simulation levels per MCU | `test_device_support.py` classified the seed devices and checked simulation memory and FPU matching, actionable reasons and no tool launches. CLI output and the New Project display ran through the capability model in `test_boards.py`. |
| Custom board packages | `test_boards.py` exercised schema and path validation, preservation of existing devices, atomic installation of the checked payload, project creation, CLI diagnostics and the New Project controls. The local `dev-01/` evidence also includes the real Arm GCC build, QEMU run and Cobalt screenshots. |

DEV-01 is VERIFIED. The first CORE-02 evidence-commit attempt's Windows 3.12
failure is retained under `dev-01/`. The elapsed-time test uses the
high-resolution performance counter at this revision and retains its
previous bounds. Attempt 2 passed all seven jobs on evidence revision
`e7504372f55f4551a88042dbc690d2e576f5311c` (run `48900019756`,
`core-02-evidence-attempt-2.json`).

The local X11 render check sampled 1,219 dark and 1,237 light frames,
including 18 New Project frames in each theme, with zero reported failures
(`local-render-stability.json`). Offscreen QtTest keyboard interaction also
exercised tab order, board selection and resetting to manual device selection
in both themes.

Hosted logs are sanitized excerpts. Real simulation engines,
Arm GCC and physical targets were unavailable to the hosted tests. Local
integration evidence is Linux only. New Project still reads device and board
files on the GUI thread. Original directive section 11 is unavailable.
