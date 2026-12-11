# Native debugger lifecycle fixture acceptance

GitHub Actions run `48675407640` tested commit
`349fb4740bd476eb0f560cc2e37b3af218531462`, tree
`d3673fa3e9b70915aaa34d4f050e571a6d393456`.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48675407640

| Runner | Python | Collected | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Ubuntu | 3.10, 3.12 each | 1,282 | 1,232 | 0 | 50 |
| macOS | 3.10, 3.12 each | 1,282 | 1,226 | 0 | 56 |
| Windows | 3.10, 3.12 each | 1,282 | 1,181 | 0 | 101 |
| Strict docs and WebEngine | 3.13 | 12 | 12 | 0 | 0 |

All six test jobs ran the unrestricted pytest suite and passed CLI startup and
UI contract checks. Neither Windows skip list contains `test_debug_lifecycle.py`.
Each Windows job ran 29 more tests with 29 fewer skips than the Phase 02C matrix.
The 29 cases now exercise native Qt processes and real subprocess fixtures on
all three platforms. POSIX signalling and Windows Job Object cleanup use their
respective native paths. Real simulation and physical hardware require separate
evidence. See the retained `-rs` logs for uninstalled tools and other skips.

The acceptance evidence commit
`a12e538836e69537c11e38fb6e56d6a24be1dbf0` passed all seven jobs in run
`48679052554` on the same tree, so the native lifecycle fixture milestone is
accepted at hosted scope for that revision. Its implementation commit
`349fb47` remains the tested revision recorded above.
