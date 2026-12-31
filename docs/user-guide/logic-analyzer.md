# Logic Analyzer

The Logic Analyzer displays **software-sampled memory values**. It is not a dedicated
external hardware logic analyzer. Open it with ++ctrl+shift+l++.

## Add signals without a configuration file

Build an ELF with global symbols. Right-click a source variable, Watch/Locals row,
safe SVD register/field, or use Memory's plot action. Alternatively type an expression
in the signal field and press Enter:

| Input | Interpretation |
|---|---|
| `g_ticks` | Global/static symbol from the current ELF |
| `g_flags.3` | Bit of a resolved symbol |
| `GPIOC.ODR.13` | SVD register field/bit, subject to safe-read metadata |
| `0x20000000` | Absolute memory address |
| `*(uint16_t *)0x20000000` | Explicit numeric width |

Locals, arbitrary C expressions, `$r0` and optimized-out objects are not general
live signals. Unsupported input explains the prerequisite. Named expressions are
re-resolved against the current ELF; stale stored addresses are not silently reused.

![Analyzer controls](../assets/screenshots/analyzer-dark.png#only-dark)
![Analyzer controls](../assets/screenshots/analyzer-light.png#only-light)

## Manage and inspect

Right-click a signal to rename its display label, enable/disable acquisition,
reorder, change color, select numeric/bit interpretation or hex/binary/decimal
format, inspect details or remove it. Disabled signals do not poll.

Start/Stop controls acquisition. **Pause View** freezes only the drawing while
acquisition keeps running, and **Resume View** follows the newest samples again;
neither control touches the target's execution. Pause View is disabled whenever
no acquisition is running, so it can never look active while the panel says
"Not connected". Wheel/zoom changes the time window (the selector shows the
resulting span, including a custom value such as "3.2 s"). Drag a paused
waveform to pan. Fit shows available history; Follow returns to recent samples.
Hover inspects the nearest sample, value and host timestamp. Clear removes
recorded history. After a session ends, the last recording stays available to
inspect and export until you clear it.

The status line distinguishes a connected but halted target ("values will not
change until it runs") from an active acquisition, and acquisition failures
report the reason and return Start to its idle state.

Control groups wrap onto separate rows when the dock is narrow. **Start/Stop**
and **Pause View/Resume View** reserve the width of both labels, so state changes
do not shift neighbouring controls. The three-dot **More actions** button contains
zoom, profile and Help commands.

| Situation | Acquisition control | View control | Recording |
|---|---|---|---|
| Disconnected, no samples | Start unavailable | Pause View unavailable | None |
| Connected, signals enabled | Start | Pause View unavailable | Earlier samples, if any |
| Acquiring | Stop | Pause View | Growing |
| Acquiring, view frozen | Stop | Resume View | Still growing |
| Acquisition stopped | Start | Pause View unavailable | Retained |
| Session ended | Start unavailable | Pause View unavailable | Retained for inspection and export |

## Timing and provenance

OpenOCD TCL, Renode monitor and QEMU QMP feed one shared background sampler.
Effective rate is measured completed rounds per host second. The requested rate
is an upper scheduling request. Signals are read sequentially, not atomically.
USB latency, signal count, RTOS sampling and simulator speed affect timing.

!!! warning "Expect missed transitions"
    Aliasing is possible. Host sample timestamps are not target-cycle timestamps.
    Occasional samples cannot establish a complete execution or scheduling timeline.

SVD write-only/read-side-effect registers are rejected. Manual addresses bypass
SVD knowledge: consult the target manual before sampling MMIO.

## Profiles and CSV

Profiles imports/exports a versioned JSON **configuration**: expressions, labels,
colors, formats, enabled state, requested rate and time window. Project sessions
restore these settings. Invalid/unavailable expressions are reported before
replacing the current configuration.

CSV contains actual recorded measurements as `time_s,signal,value` and remains
compatible with existing scripts. The **Observations v1** (`.jsonl`) export includes
stream and clock identity, integer nanosecond read windows, round sequence and epoch,
sampled provenance, per-signal retention and loss metadata. It contains only retained
observations, not every value since acquisition started. The read window describes
sequential memory reads, not simultaneous measurements. Export is an explicit operation
and does not enable session recording. Bounded ring buffers limit history to at most
200,000 rounds, subject to a shared 384 MiB conservative retained-data budget for
the session's signals and RTOS observations. This is not an operating-system memory
limit. More channels can shorten the retained window. Old observations are
evicted from their rings when space is needed, and the status distinguishes budget evictions.
Source-side loss is unknown. Cancelling an export does not replace a previously
completed file. Profiles do not
contain recorded measurements.
See the [tutorial](../tutorials/visualize-variables.md) and
[troubleshooting](../troubleshooting/index.md).
