# ENG-01 discovery ownership: initial hosted run (failed: test timing proxies)

GitHub Actions run `48760386346` tested commit
`e81ec633a15024c75d2e348fe9aa7db2c039356d`, tree
`2fc3d9b040d85ec44296cdfe0ff12bc9f9447855`
(`fix(engines): own POSIX probes with the guardian and find tools off the GUI thread`).

Workflow: https://github.com/orcalinux/forgem/actions/runs/48760386346

| Runner | Python | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Ubuntu | 3.10 | 1,306 | **1** | 51 |
| Ubuntu | 3.12 | 1,307 | 0 | 51 |
| macOS | 3.10 and 3.12, each | 1,299 | **1** | 58 |
| Windows | 3.10 | 1,254 | 0 | 104 |
| Windows | 3.12 | 1,253 | **1** | 104 |
| Strict docs and WebEngine | 3.13 | 12 | 0 | 0 |

Four of seven jobs failed. Every failure is
`tests/test_tool_discovery_async.py::test_the_main_window_opens_while_the_tools_are_still_being_found`,
and no other test failed on any job. `jobs.json` is the run metadata; the job
logs are excerpts from the failure section to the result line, with runner
work, home and temporary paths replaced by `<work>`, `<home>` and `<tmp>`.

## The failures

- **Ubuntu 3.10 and Windows 3.12** failed the wall-clock proxy
  `built < DELAY / 2`: building the main window took 0.45 s and 0.52 s
  against a 0.4 s limit (`ubuntu-py3.10.txt`, `windows-py3.12.txt`).
- **macOS 3.10 and 3.12** failed `len(ticks.stamps) > 20` with 14 and 15
  ticks (`macos-py3.10.txt`, `macos-py3.12.txt`). The macOS runners delivered
  the 10 ms timer about every 55 ms, as the recorded stamps show.

On every job the event-loop check that the test exists for,
`worst < 0.25`, passed before the failing assertion was reached, or it had
no chance to be reached (Ubuntu 3.10, Windows 3.12). Neither failure shows
the window waiting for discovery. Construction time is dominated by building
the window itself on a shared runner, and timer coalescing is a platform
scheduling policy. Both assertions measured the runner, not the property.

## Correction

The next commit makes the test deterministic instead of loosening it.
Each responsiveness test now holds every search behind a gate, then asserts
that the window, the About dialog, a request or a close returned **before any
search ran** (`detector.seen == []`). A blocking implementation cannot pass
this: it would wait on the gate. After the gate is released the tests bound the
event-loop gaps over the whole interval, including the gaps before the first and
after the last tick, so coalesced timers cannot hide a stall. The main-window
test also checks that the answer arrives no sooner than the slow search could
finish. The close test checks that the abandoned search does finish and
publishes nothing.

Against parent `29acd21`, which still found tools on the GUI thread, the
corrected main-window and About tests fail with "building the window waited for
discovery" and "the About dialog waited for discovery". The production code is
unchanged.
