# M3.2 local verification

Local Debian 13 x86_64 evidence for the M3.2 asynchronous loading work, taken at
revision `4bfd6dc7e171c9d3367fedb560db201688616328` (tree
`16e01df842f5fbf1c83f9231db903f867aea86cb`).

| Check | Result |
|---|---|
| Focused async/UI suite | 202 passed in 34.82s |
| Full suite | 1,566 passed, 1 skipped (native Windows Job Objects) in 12:51 |
| Real Renode/QEMU GUI debug | 2 passed in 8.95s |
| Strict documentation build | passed |
| UI contracts | passed |
| Docs/task-registry tests | 25 passed in 44.80s |
| Render stability | 1,226 dark and 1,225 light frames, zero failures |

The measured Qt event-loop gaps under deliberately slow loaders were 20.2 ms
(workspace restore), 12.0 ms (SVD parsing) and 14.4 ms (New Project catalog),
all below the 250 ms threshold. The real debug run started Renode 1.17.1 and
QEMU 9.2.4-1 GUI debug sessions, hit the breakpoint, read variables, restarted
and cleaned up.
