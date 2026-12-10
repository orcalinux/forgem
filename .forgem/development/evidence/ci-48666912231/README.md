# Phase 02C initial hosted verification

Implementation `ef0f002234edaab82894e8bf4997778c5f3f6b66`, tree
`3f74d3fb78e6b342debb7ec7b8d3651dc2c8dbd4`.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48666912231

Both macOS jobs and both Windows jobs failed the same two assertions. The tests
expected a Linux-verified tool release to display as tested on every platform.
ForgeM correctly reports that release as available with untested compatibility
on macOS and Windows. The correction asserts both policy outcomes on every
runner and sets both platform home variables in the CLI redaction fixture.
Production compatibility policy, existing assertions, and the workflow matrix
remain in force.

| Platform | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,230 | 0 | 50 |
| macOS | 3.10 and 3.12, each | 1,222 | 2 | 56 |
| Windows | 3.10 and 3.12, each | 1,148 | 2 | 130 |
| Strict offline docs and WebEngine | 3.13 | 12 | 0 | 0 |

Each platform job collected 1,280 tests. The Windows probe process-tree and native
Job Object foundation checks passed in both Windows jobs independently of the
failed display assertions. Windows skipped all 29 debugger lifecycle cases.

The original pytest failure and skip excerpts are preserved with runner paths
sanitized. The local run on the staged implementation tree collected 1,280
tests. It passed 1,279 with one skip for native Windows Job Objects.
The local correction run then passed all 94 tests in `test_health.py`,
`test_health_integration.py` and `test_probe.py`.
