# External GDB attach: initial hosted run (failed on macOS 3.12)

GitHub Actions run `48691269090` tested commit
`968948b70d0e11ed731d0bbeb1986bae2dd10a9d`, tree
`88a2b6e499d3b1416552193455bf08cc5d4c6647`
(`feat(debug): attach to an external GDB server without owning it`).

Workflow: https://github.com/orcalinux/forgem/actions/runs/48691269090

| Runner | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10, 3.12 each | 1,278 | 0 | 51 |
| macOS | 3.10 | 1,271 | 0 | 58 |
| macOS | 3.12 | 1,270 | **1** | 58 |
| Windows | 3.10, 3.12 each | 1,226 | 0 | 103 |
| Strict docs and WebEngine | 3.13 | 12 | 0 | 0 |

## The failure

`tests/test_foundation_safety.py::test_session_start_failure_releases_resources_on_disposal`
failed on macOS 3.12 with `test did not start its GDB server within 0 s: `
(`macos-py3.12.txt`). The test starts a session whose engine executable does
not exist and expects the start failure to be reported.

Root cause: since `5fb9320`, POSIX engines start under a Python guardian, so a
missing executable is reported by the guardian after the guardian has itself
started (about 0.05 s locally). The test gave `start()` a 0.1 s ready budget; on
a slow macOS runner the guardian had not reported yet, so the session correctly
reported a timeout instead. The same test passed on this runner in runs
`48685056768` and `48688275196`, and on every other job of this run. It is a
test-budget race, not a regression in the production code: production starts
use budgets of several seconds.

`missing-engine-race.txt` is the local investigation log, kept unmodified. Its
first block (budget 0.02 s) did **not** reproduce the hosted message on this
machine: the guardian's report arrived first, as the lines show, despite the
block's header. Its last two lines come from `slow_guardian_repro` and do
reproduce it: with `/bin/sh -c 'sleep 0.5; exec …'` in front of the guardian,
a 0.1 s budget gives exactly the hosted message, and a 10 s budget gives the
real cause, `exited with code 127: forgem: could not start …`.

## Correction

Commit `72399ab`: the test uses a 10 s budget with an unchanged assertion; a new
POSIX test delays the guardian to reproduce both outcomes; the timeout message
prints sub-second budgets (`within 0.1 s`, not `within 0 s`). That commit's own
hosted run, `48693603944`, failed for a separate reason (see its folder).

All six test jobs ran `tests/test_external_attach.py`; only the real-QEMU case
(`test_external_attach.py:429`) skipped, because hosted runners have no QEMU,
Arm GCC or GDB. No physical hardware was used.
