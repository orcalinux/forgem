# M3.2 cross-platform asynchronous loading

GitHub Actions run `49182398308` passed all seven jobs on revision
`4bfd6dc7e171c9d3367fedb560db201688616328`, tree
`16e01df842f5fbf1c83f9231db903f867aea86cb`.

| Job | Passed | Skipped |
|---|---:|---:|
| Offline docs and rendering | 12 | 0 |
| Ubuntu Python 3.10 and 3.12, per job | 1,508 | 58 |
| macOS Python 3.10 and 3.12, per job | 1,500 | 66 |
| Windows Python 3.10 and 3.12, per job | 1,418 | 148 |

The M3.2 change adds asynchronous workspace/session restore, SVD parsing and New
Project catalog loading on top of M3.1. The six test jobs each ran five more
tests than the M3.1 correction run `49175412566`, and the skip inventories are
unchanged in kind (the same tool/engine/hardware absence, POSIX-only and
Windows-recording-refusal reasons; line numbers vary). The per-job logs in this
folder list the complete skip inventories.

The Windows lanes passed the portable UI/async tests and the recording-refusal
tests. Recording remains disabled on Windows. Hosted runners have no Renode,
QEMU, Arm GCC or physical probes, so this run verifies the portable regression
scope only; real-engine verification is local Linux evidence in `../m3-2/`.
