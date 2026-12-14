# M3.3b local evidence: shared Renode Monitor client

Local Linux evidence (Debian 13, Python 3.13) for Phase 03 M3.3b (REN-01 R6), recorded
before the implementation commit. Hosted evidence for the commit is in the `ci-*` folder named
in `docs/development/CURRENT_HANDOFF.md`. This is simulator evidence only. No physical hardware
and no native Windows or macOS engines were involved.

Tools: Arm GNU Toolchain 14.2.Rel1 (bundled GDB 15.2.90.20241130-git), Renode 1.17.1 and xPack
QEMU 9.2.4-1, the same pinned versions as the hosted real-engine job.

| File | What it shows |
|---|---|
| `real-engines-before.txt` | First run of the real-engine subset with the new client: **86 passed, 2 failed**. `test_gpio_blink_on_simulated_stm32f103` ("Renode did not answer 'sysbus ReadDoubleWord 0x4001100c'") and `test_gui_debug_session_in_simulator_with_rtos_view` (CPU share `{'IDLE': 1.0}`, the same unanswered live reads). |
| `monitor-raw-unanswered.txt` | Raw Monitor bytes for two unanswered reads, captured by temporary logging that was later removed, during repeat runs of those two tests. The tests passed in that run because the sampler tolerated the missing samples. Each buffer begins with `' sysbus ...'`: the previous reply was accepted at `(forgem)`, and the prompt's trailing space arrived in a later packet, before the next echo. The client's echo pattern allowed only the start of the buffer, a line break or `) ` before the echo, so it never matched. |
| `real-engines-after.txt` | After the fix (optional spaces after the anchor): **89 passed, 0 failed, 0 skipped** (`test_real_toolchain`, `test_real_simulation`, `test_real_records`, `test_breakpoints_real`, `test_external_attach`, `test_renode_monitor`). |
| `repeat-gpio-rtos-5x.txt` | The two affected tests repeated five times after the fix: 10/10 passed. |
| `failed-49198134722/` | Hosted run `49198134722` on `239833e` (the M3.3a evidence commit) **failed** 7/8. macOS Python 3.10 failed `tests/test_debug_lifecycle.py::test_server_that_cannot_be_executed`, which reported only "openocd exited with code 127", without the guardian's "could not start" line. The real-engine job passed (59 passed, 6 skipped) on the first **cache hit**: the cache was restored from the pinned key, nothing was downloaded, and all three archives were SHA-256-checked again before a fresh extraction. |

## Fixes

- `forgem/debug/renode_monitor.py`: the echo may follow optional spaces or tabs after its anchor.
  `tests/test_renode_monitor.py::test_a_prompt_space_that_arrives_late_does_not_hide_the_next_echo`
  fails with the old pattern and passes with the new one.
- `forgem/engines/session.py`: when a start finds its engine already ended, it waits up to
  `EXIT_OUTPUT_GRACE_S` (2 s, previously a fixed 1 s) for the last output before reporting the
  failure. The UI reads that report after `start()` returns, so it includes why the engine ended.
  The exit watcher still moves the session to FAILED as soon as the engine ends.
  `tests/test_engines.py::test_an_engine_that_cannot_be_executed_reports_why_even_when_its_output_lags`
  delays the output reader by 1.3 s and fails with the old code with exactly the hosted
  message, "renode exited with code 127". The cause on the hosted runner is inferred: an output
  reader that had not delivered the line within the old 1 s join. It was not observed directly.
  The test's assertions are unchanged.
- **Rejected first attempt (kept):** `full-suite-rejected-exit-watcher-wait.txt`. Making the exit
  watcher also wait for the output delayed the FAILED transition while helper processes held
  the pipe open. `dispose()` then raced it (`InvalidTransition: failed to stopped`) in
  `tests/test_foundation_safety.py::test_disposal_kills_helpers_after_leader_exit[early-exit]`
  and `test_disposal_survives_macos_eperm_for_a_group_of_zombies[False]`: 2 failed, 1,581
  passed and 8 skipped. That change was reverted. With the final change, the engine,
  foundation-safety, debug-lifecycle, owner-death and external-attach tests pass: 175 passed and
  1 skipped (native Windows Job Objects).
