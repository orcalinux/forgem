# DEV-01 evidence checkpoint failure

GitHub Actions run `48907182112` tested evidence commit
`60babf790f81988d0e153cfb1b97f732e0699c8a` and tree
`878b52b708481be0660191db141434ea6d2322e6`. Six jobs passed and one failed on
attempt 1. `jobs.json` records all seven terminal outcomes.

The macOS Python 3.10 job (`150413020436`) failed the engine health
responsiveness test. The version probe ran on a worker. The request-duration
and event-loop gap assertions passed, but Qt delivered 20 timer ticks during
the simulated 0.8-second probe, one fewer than the test required. The hosted
excerpt includes the failing assertion and test totals. The temporary runner
path is redacted.

The test now holds the version probe open with an explicit release event. It
requires at least 0.8 seconds and more than 20 GUI timer ticks while that same
probe is pending, then releases it and verifies successful publication. The
0.05-second request and 0.25-second maximum gap assertions are retained. The
gap measurement includes the first and last intervals. Production source is
unchanged.

Local Debian 13, Python 3.13.5, X11/Qt offscreen: `QT_QPA_PLATFORM=offscreen
.venv/bin/python -m pytest -q -rs -p no:cacheprovider
tests/test_health_integration.py tests/test_tool_discovery_async.py
tests/test_task_queue.py` passed all 80 tests. The earlier local pre-record
run passed 79 and failed the registry check because it still bound the three
affected tasks to the previous test hash. Those bindings are marked STALE
until the corrected test passes hosted CI.
