# External GDB attach hosted acceptance

GitHub Actions run `48695776940` tested `3f4d406477175d1ca2a8b0510999681a87b59ec9`,
tree `4c99fdd2201cca1d802ab64f57a98dd141673a40`. The tree contains attach (`968948b`),
the guardian readiness test correction (`72399ab`) and a registry freshness correction.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48695776940

| Runner | Python | Collected | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,330 | 1,279 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,330 | 1,272 | 0 | 58 |
| Windows | 3.10 and 3.12, each | 1,330 | 1,226 | 0 | 104 |
| Strict offline docs and WebEngine | 3.13 | 12 | 12 | 0 | 0 |

Attempt 1 passed all six test jobs. Strict docs built, but a transient WebEngine
navigation failure on the workspace page failed its rendering test. The failed
excerpt and both attempts' job metadata are retained. The failed-job rerun on the
same SHA passed the unchanged docs suite. Three strict local Help runs on the same
SHA also passed. The cause of the transient navigation failure remains unknown.

All 29 portable debugger lifecycle cases and the attach cases using a local
subprocess fixture ran natively on all three platforms. The real QEMU attach case
requires QEMU, Arm GCC and GDB and skipped on every hosted runner. The only other
new skip since the owner-death run is the POSIX guardian-delay case on Windows.
Real QEMU attach and real Renode/QEMU regressions were exercised on local Linux.
No physical probe was used.
