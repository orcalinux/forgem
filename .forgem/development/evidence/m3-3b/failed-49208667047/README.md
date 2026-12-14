# Hosted run 49208667047 on bd6c2ef: failed 6/8 (kept as recorded)

`bd6c2ef` only adds evidence to `cdbce23`, which passed 8/8 in run 49206151076, so both
failures below are intermittent. The logs are the hosted job logs as GitHub served them,
with no edits.

| Job | Result |
|---|---|
| Offline documentation and rendering | 12 passed |
| Ubuntu real engines (pinned) | 83 passed, 6 skipped |
| ubuntu-latest, Python 3.10 | 1532 passed, 59 skipped |
| ubuntu-latest, Python 3.12 | 1532 passed, 59 skipped |
| macos-latest, Python 3.10 | 1524 passed, 67 skipped |
| **macos-latest, Python 3.12** | **1 failed**, 1523 passed, 67 skipped |
| windows-latest, Python 3.10 | 1441 passed, 150 skipped |
| **windows-latest, Python 3.12** | **1 failed**, 1440 passed, 150 skipped |

## macOS 3.12: `tests/test_renode_monitor.py::test_closing_from_another_thread_ends_a_waiting_command`

The thread running a Monitor command was still alive after another thread called
`RenodeMonitor.close()`. The client relied on `shutdown()`/`close()` from the closing thread
to wake the reader blocked in `recv()`. Inferred cause: on that runner the blocked `recv()`
was not woken, and the reader waited out its whole timeout. This is inferred, not observed
directly. On Linux, `recv()` on a closed socket fails at once, and the failure never
reproduced here.

Fix (in the commit that adds this folder): `execute()` waits in slices of at most
`CLOSE_CHECK_S` (0.1 s) and checks between slices whether the connection was closed, so
closing no longer depends on the operating system waking the reader. The regression test
`test_close_ends_a_waiting_command_even_when_the_socket_does_not_wake_it` uses a socket
whose `shutdown`/`close` never wake the reader. It fails on the old code
(`../monitor-close/before-fix.txt`), and the module passed 20 repeats after the fix
(`../monitor-close/after-fix-x20.txt`; counts of identical summary lines).

## Windows 3.12: `tests/test_tool_discovery_async.py::test_starting_a_build_waits_for_the_tools_without_blocking`

The worst gap between 10 ms Qt timer ticks was 0.439 s (bound 0.25 s) in the 0.817 s
between releasing the held discovery and the build starting. Nearly all of that interval is
the test's own 0.8 s detector delay on a worker thread, which releases the GIL. Measured
locally (Linux, Python 3.13, full suite, same position in the run), the GUI-thread work in
the interval was small: `MainWindow._tools_found` took 8-11 ms, and the longest garbage
collection was 35 ms. No product cause was found, and the 0.25 s bound is **unchanged**. The
three stall assertions in that module now say where the worst gap fell and which garbage
collections overlapped it, so a recurrence identifies its cause instead of being retried.
It remains an open, unexplained intermittent stall on hosted Windows, Python 3.12.

These logs come from GitHub-hosted runners and hold runner paths only (`/Users/runner`,
`/home/runner`, `C:\Users\runneradmin`), no user-project data.
