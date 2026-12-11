# Direct MI capability catalog hosted acceptance

GitHub Actions run `48701688000` tested `9241c545745e554da55cf997c852e0b6f1d66dd8`, tree
`4aff29a8ab19b1f2a6b504984a270f38e6921958` (`feat(debug): enforce capability checks for direct MI requests`).
All seven jobs succeeded on attempt 1. The workflow matrix is unchanged.

Workflow: https://github.com/orcalinux/forgem/actions/runs/48701688000

| Runner | Python | Collected | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Ubuntu | 3.10 and 3.12, each | 1,345 | 1,294 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,345 | 1,287 | 0 | 58 |
| Windows | 3.10 and 3.12, each | 1,345 | 1,241 | 0 | 104 |
| Strict docs and real WebEngine | 3.13 | 12 | 12 | 0 | 0 |

The six test jobs ran the full enabled test collection, CLI startup, task registry
checks and UI contracts. The skip inventories match the external-attach run.
Fifteen direct MI cases, all 29 portable debugger lifecycle cases, sixteen sampler
stop cases, two owner-death cases and twenty-seven portable attach cases ran on
each OS/Python pair. The native Windows Job Object foundation case ran on both
Windows jobs. The real attach case skips because the runner lacks QEMU, Arm GCC
or GDB. Windows also skips the POSIX-only delayed guardian case. The complete
skip summaries are retained per job. No dedicated security scanner is configured.

Local tests of the implementation sources are in the sibling `mi-catalog/`
folder. The full run passed 1,344 of 1,345 with a native-Windows-only skip. The
130-test debugger group exercised real Renode, QEMU, Arm GCC and GDB. Local
post-record validation against the staged tree independently matched all four
new manifests and passed 44 registry, documentation and rendering tests. Its
receipt was recorded here after the validated run was already complete.
The local 150% captures supplement the dark and light renders in `mi-catalog/`.
There was no physical attach or flashing.

The ENG-01 acceptance review is in `eng-01-review.md`. USER-08 is CURRENT for
this scope. This later evidence commit records the run on the implementation
SHA, and its own tests are attributed separately.
