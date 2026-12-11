# ENG-01 non-blocking live sampler stop

10 December 2026. This milestone removes the last GUI-thread wait in the live
sampling path. It is based on `a12e538` (debugger lifecycle fixture acceptance)
and is staged separately from the owner-death supervision milestone.

## Before

`Sampler.stop()` set the stop event and then joined the sampler worker for up to
two seconds on the caller's thread. `LiveHub.release()` and `stop_all()` called
it directly, so ending a debug session or stopping the Logic Analyzer could
pause the Qt GUI thread while QEMU or Renode finished closing the side channel.

`before-head.txt` shows the new `test_live_stop.py` suite running against HEAD:
13 of 13 tests fail, including a measured 2.001 s GUI-thread block.
`before-closing-guard.txt` shows the two session-end/status regressions failing
before the closing-status precedence fix.

## After

`Sampler` keeps a stop token and worker set per run. `request_stop()` ends the
current run at once and the worker closes the transport in the background;
`stop(wait)` keeps the blocking contract only for non-GUI callers. `_run` and
the new `_transport_lock` serialise side-channel connections so a rapid restart
waits for the previous connection to close (QEMU serves one QMP client at a
time), and a cancelled restart cannot bypass a connection that is still
closing. `LiveHub.closing` is a queued, thread-safe fact that drives the
analyzer and RTOS graph status lines; Start stays available while a stopped run
closes, and "Debug session ended" still wins over the transitional text.

## Verification

- Focused: 86 passed (`focused-run.txt`).
- Full suite: **1290 passed, 8 skipped, 0 failed** in 524.35 s
  (`full-run.txt`). Skips are the native Windows Job Object test and the five
  docs-site cases that need the offline build.
- Real live-memory workflows: 77 passed (`real-live.txt`), including the real
  QEMU QMP read/reconnect cases.
- Renode 1.17.1 capture (`scripts/capture_ui.py analyzer-states`): stop click
  took 4.09–4.49 ms (dark) and 4.14–4.2 ms (light); the run stopped, reported
  the closing status, restarted immediately and resumed sampling. State JSON
  and PNGs for both themes are in this directory.

Environment: Debian 13 x86-64, Python 3.13.5, Qt 6.12.0, Renode 1.17.1,
xPack QEMU 9.2.4. Hosted verification is recorded after the implementation
commit. `manifest.json` fingerprints the sources, tests and logs above.
