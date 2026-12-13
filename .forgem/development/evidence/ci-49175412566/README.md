# M3.1 cross-platform correction

GitHub Actions run `49175412566` passed all seven jobs on revision
`1b4c4113afb9be8666678c1d7626f6f814acbb01`, tree
`f12400705dea6efd81e86107e66b31b138f4f6b5`.

| Job | Passed | Skipped |
|---|---:|---:|
| Offline docs and rendering | 12 | 0 |
| Ubuntu Python 3.10 and 3.12, per job | 1,503 | 58 |
| macOS Python 3.10 and 3.12, per job | 1,495 | 66 |
| Windows Python 3.10 and 3.12, per job | 1,413 | 148 |

The POSIX filesystem security fixtures exercised real files on both Ubuntu and macOS.
The native Windows lanes passed the explicit recording-refusal test and the portable
binary UART/index tests. They skipped record writing, which is disabled on Windows.
The per-job logs list the complete skip inventories.

The corrected local Linux suite passed 1,560 with one native Windows Job Object skip.
It included the real Renode and QEMU UART tests, QEMU semihosting, and the real-engine
regression tests. See `../m3-1/` for results and verified source scope.

The first hosted run on `05dfc6f` failed and is retained at `../ci-49170669012/`.
This successful run had no real engines installed. It verifies the portable regression
scope at the tested revision. The hard ceiling on each engine's staging file remains a
separate, unresolved M3.1 acceptance requirement, and VS-01 remains IMPLEMENTING.
