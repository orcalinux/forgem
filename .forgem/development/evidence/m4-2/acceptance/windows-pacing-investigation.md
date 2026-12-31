# M4.2 hosted pacing investigation

The first implementation acceptance revision
`9c063596a4fafaf17ff3f70c7f542e7ad6d2af77` (run `52988880686`) exposed a
Windows Python 3.10 and 3.12 failures in
`test_aggregate_retention_budget_covers_rounds_channels_and_rtos`.
The ten-second `wait_closed` assertion failed before the 3,000-round test
workload had closed on either interpreter. Six other jobs passed. These
are genuine hosted failures, not runner capacity. The exact failed-job
sections and metadata are preserved under `../../ci-52988880686/`.

The test requests 1 GHz solely to exercise an effectively uncapped deterministic
memory workload. The sampler previously computed the remaining pacing delay
using differences of `time.monotonic()`. On CPython 3.12 for Windows this clock
uses GetTickCount64, with the operating system's tick resolution; two reads
can return the same value for an entire completed round. A positive remaining
delay then requests an operating-system wait even though the desired round
duration has already passed. Source inspected (31 December 2026):
https://raw.githubusercontent.com/python/cpython/3.12/Python/pytime.c
(`py_get_monotonic_clock`, Windows branch). The 3.13 documentation describes
the higher-resolution counter used in that version:
https://docs.python.org/3.13/library/time.html#time.monotonic.
The original hosted transcript does not contain individual timer readings.

The new deterministic regression supplies an observation clock that holds
the same value while the independent elapsed-duration clock advances by
one millisecond. A round at 2 kHz must not request a further wait. Before
the correction the test failed explicitly with an additional 0.0005 s
wait. After the correction, it completes three attempted rounds (two accepted,
one stopped), with no additional wait, and checks the preserved observation
clock's resolution in both the descriptor and versioned export.

Only the elapsed pacing calculation uses `perf_counter_ns`. The original
absolute host-monotonic read windows and legacy relative CSV timestamps remain
unchanged. The clock descriptor and Observations v1 export now report the
actual platform clock's advertised resolution, rounded up to integer
nanoseconds, rather than assuming that the storage unit is the clock
resolution. Sampling rate remains best effort; the correction does not
guarantee a high-resolution operating-system wait. The original 3,000-round
stress workload and ten-second join bound remain unchanged. No CI, dependency,
GUI responsiveness threshold or unrelated production path was modified.

Local focused regression: 184 passed. The same final test executed with
the preceding revision's sampler failed explicitly (`pytest-pacing-before.txt`).
The full pinned Linux suite passed **1,875 with three environmental skips**
in 998.84 s; the source/test hash inventory is `source-manifest-pacing.json`.
The final transcript contains no recurrence of the preceding Qt teardown
diagnostics. The stress harness passed again (`stress-pacing-final.json`).

The additional deterministic measurement repeats two runs per tracing mode
and workload on the same Linux host. The corrected 16-channel uncapped
no-consumer 20,000-round workload took 0.922–0.929 s untraced and
6.760–6.764 s traced, with 11.664–11.665 MB peak traced allocation,
comparable to the preceding hardened snapshot. At 2 kHz requested it
achieved 1,753–1,760 rounds/s untraced. The 128-channel 8 MiB overflow
stress with an undrained consumer retained 437 of 9,999 accepted rounds;
all accounting invariants passed. Full parameters and samples:
`benchmark-pacing-final.json`. These tests do not claim actual high-rate
Windows acquisition or storage performance.

The original hosted outcome and corrected hosted outcome are recorded
separately.

Corrected hosted outcome: revision `ef37536ff78997bbd352c8c004b17a461e8ea786`
passed all eight jobs, including both Windows interpreters, in run
`52993793697`, attempt 3. See `../../ci-52993793697/`.
