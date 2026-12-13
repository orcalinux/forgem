# M3.1 hosted run 49170669012: failed (kept)

GitHub Actions run `49170669012` tested the M3.1 implementation commit
`05dfc6f567abfc7db184900495f58f15d3c82bc2`. Conclusion: **failure**. It is not counted as
verification for anything.

Workflow: https://github.com/orcalinux/forgem/actions/runs/49170669012

| Job | Result |
|---|---|
| docs | 12 passed in 49.79s |
| macos-py3.10 | 1495 passed, 66 skipped in 426.81s (0:07:06) |
| macos-py3.12 | **1 failed**, 1494 passed, 66 skipped in 607.92s (0:10:07) |
| ubuntu-py3.10 | 1503 passed, 58 skipped in 647.39s (0:10:47) |
| ubuntu-py3.12 | 1503 passed, 58 skipped in 846.20s (0:14:06) |
| windows-py3.10 | **2 failed**, 1411 passed, 148 skipped in 702.11s (0:11:42) |
| windows-py3.12 | **2 failed**, 1411 passed, 148 skipped in 840.38s (0:14:00) |

## Failures

- **Windows, both interpreters:** `test_every_byte_value_and_invalid_utf8_are_kept` and
  `test_many_tiny_chunks_keep_a_contiguous_index_within_the_cap` read `\r\n` where `\n` was
  written. The test helper opened the UART files with `os.open` without `O_BINARY`, so Windows
  translated line endings. Review found the same omission in `SafeDir.create`,
  `SafeDir.open_regular` and the recorder's staging reader. Those paths are not reached on
  Windows today, because recording fails closed there, but every byte-level open is now binary
  (`fsafe.O_BINARY`). The assertions are unchanged.
- **macOS Python 3.12:** `test_racing_link_swaps_never_write_outside_the_project` failed its own
  precondition: the adversary swapped the folder 49 times, one short of the required 50, during
  300 attempts. Containment held (nothing appeared outside). Investigation showed the adversary
  could stall: when ForgeM re-created the missing `sessions` folder, the adversary could no
  longer move the original back. It also held the link only for an instant, so a mutation that
  dropped `O_NOFOLLOW` in `SafeDir.child` passed the race test (it was caught by
  `test_linked_forgem_folders_are_refused`). The adversary now moves whatever it finds to a
  unique spare name inside the project and holds the link for 0.5 ms; the test runs until at
  least 300 attempts, 20 recorded, 20 refused and 50 swaps (120 s limit) and stops at once if
  anything appears outside. The same mutation now fails the race test on its first record.

Excerpts (failure sections and totals; runner paths masked as `$REPO` and `$TMP`):
`windows-py3.10-failure.txt`, `windows-py3.12-failure.txt`, `macos-py3.12-failure.txt`. Job
metadata: `jobs.json`.
