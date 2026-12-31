# FreeRTOS inspection

Create the FreeRTOS example, install its required packs, build with debug
information and start a compatible simulator or board. The
[tutorial](../tutorials/freertos.md) walks through this.

## Halted task snapshot

Halt and open **Debug → RTOS Tasks**. The inspector reads kernel lists through
GDB: names, states, priorities, TCB addresses and available stack data.
Refresh takes a new snapshot. Double-click a task to inspect its TCB in Memory.

The first row of the panel states what was detected:

- **No active debug session** — start debugging first; Refresh is unavailable.
- **RTOS unavailable — no FreeRTOS kernel symbols** — `pxCurrentTCB` and the
  kernel's task lists were not found. This is expected for bare-metal firmware.
  For a FreeRTOS build, check that the selected ELF retains the kernel symbols.
- **FreeRTOS detected · N tasks** — the snapshot below is real data read while
  halted. It describes one moment, not a scheduling timeline.
- **Target running** — halt before refreshing; any visible tasks belong to the
  previous halted snapshot.
- **RTOS read failed** — an inspection request failed. The error is shown and
  Refresh is available again while halted. Connection errors are not diagnosed
  as a bare-metal program.

Refresh and the Help button sit on their own action row, so the explanation is
never squeezed into a narrow column when the dock is small.
Resuming or ending debugging invalidates the current read and stops further
requests from that snapshot. Halting again permits a fresh read.

Kernel symbols and compatible list/TCB layouts must remain available.
Unknown data is shown as unavailable. Fill-pattern scanning estimates the minimum
unused stack region. Approximate sizes are labeled and are not worst-case
stack-depth guarantees.

## Sampled live graphs

RTOS Live Graphs samples `pxCurrentTCB` and available `xTickCount` through the
shared live-memory channel. The graph represents **observed tasks and sampled
share**, not every context switch or exact CPU utilization.
Host time differs from accelerated simulator time.

1. Open **Debug → RTOS Live Graphs** after starting a compatible debug session.
2. Choose **Start Live Graphs**. The status distinguishes sampling while running
   from sampling while halted.
3. Choose a **Window** span to inspect the timeline. Labels show task names only
   when the debugger can determine their TCB name offset; otherwise a TCB address
   is shown. Hover over a shortened name to read it in full.
4. Choose **Stop Live Graphs** to stop this acquisition. Logic Analyzer sampling
   continues if it is using the shared channel.
5. **Clear History** clears observations and tick history. It does not reset the
   target or change execution state. A stopped/disconnected recording remains
   inspectable until cleared or replaced by a recording from a new session.

![RTOS Live Graphs acquiring real FreeRTOS observations in Renode](../assets/screenshots/rtos-live-graphs-dark.png)

The same production controls follow the light theme:

![RTOS Live Graphs in the light theme](../assets/screenshots/rtos-live-graphs-light.png)

The toolbar reports effective sampling rounds and requested frequency. These are
host acquisition rates, not measured RTOS tick frequency. The task marks show
individual observations, not inferred execution intervals. The share bars and observed
change count use the retained task observations; the status names that window and
the total and evicted counts. The task and tick histories share the session's
retained-data budget with the Logic Analyzer; the status reports budget evictions.
Tick rate uses its own recent tick-observation window
with a known task identity; a decreasing counter starts a new segment because a
wrap and a reset cannot be distinguished by polling alone.
**Observed sample share is not CPU utilization.** Repeated samples of a halted
task are not scheduling activity. Short tasks may be absent from the observations;
source-side loss is unknown.

!!! warning "Snapshot, sample and trace are different"
    A task list describes one stopped state. A graph describes observations.
    A complete scheduling timeline requires instrumented event acquisition.
    Do not infer trace from intermittent memory polling.

Full object browsers for queues, semaphores, mutexes, timers and event groups are
not implemented. Other RTOS implementations are not claimed as supported.
See [capabilities](../reference/capabilities.md) and [troubleshooting](../troubleshooting/index.md).
