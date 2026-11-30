# Visualize firmware variables

**Objective:** collect actual samples of two counters, inspect a waveform and export it.

**Prerequisites:** blinky built with global symbols and an OpenOCD, Renode or QEMU
session supporting ForgeM's memory side channel. Ordinary pyOCD halted debugging
does not supply that live channel.

1. Start the [debug session](first-debug-session.md) and stop at `main`.
2. Open Logic Analyzer with ++ctrl+shift+l++.
3. Enter `g_ticks` in the signal field and press Enter. Add `g_seconds` too.
   You can also right-click a source variable or Watch row and select
   **Add to Logic Analyzer**.
4. Continue execution with ++f5++ and choose **Start** in the analyzer.
5. Inspect the requested and effective rates. Choose a time window that shows
   several changes.
6. **Pause** freezes the view while acquisition continues. Drag the paused
   waveform to pan; Fit shows available history and Follow returns to recent data.
7. Export CSV. Use Profiles to export the signal configuration separately.

![Live software sampling](../assets/screenshots/debug-live-dark.png#only-dark)
![Live software sampling](../assets/screenshots/debug-live-light.png#only-light)

```mermaid
flowchart LR
    M[Target memory] --> S[Shared background sampler]
    S --> B[Bounded timestamped buffers]
    B --> W[Waveform / RTOS sampled graphs]
    B --> C[CSV measurements]
```

!!! warning "Software sampling is not hardware trace"
    Samples are timestamped on the host. Signal reads are sequential and can miss
    changes between observations. Requested rate is not a guarantee; USB, transport
    latency and simulator acceleration affect timing. Never infer precise edge
    timing or full task execution from these samples.

The [Logic Analyzer guide](../user-guide/logic-analyzer.md) covers supported
expressions, formats, profiles and errors.
