# Explore FreeRTOS

**Objective:** inspect tasks from compatible FreeRTOS kernel structures and
distinguish a stopped snapshot from sampled runtime observations.

**Prerequisites:** the FreeRTOS template, required CMSIS/FreeRTOS packs, debug
symbols and a compatible simulator or board. Kernel structure layouts must be supported.

1. Create a **FreeRTOS** example for STM32F103C8, STM32F407VG or nRF52832.
2. Install the requested packs and build the Debug target.
3. Start a compatible debug session and let the scheduler run.
4. Halt. Open **Debug → RTOS Tasks**.
5. Refresh the snapshot. Inspect task names, states, priorities, TCB addresses and
   available stack information.
6. Double-click a task to inspect its TCB in Memory.
7. If a live channel is available, open RTOS Live Graphs to sample observed task identity.

![Six FreeRTOS tasks read from an actual halted STM32F103C8 Renode session](../assets/screenshots/rtos-snapshot-dark.png#only-dark)
![Six FreeRTOS tasks read from an actual halted STM32F103C8 Renode session](../assets/screenshots/rtos-snapshot-light.png#only-light)

This capture uses the generated Producer/Consumer example under Renode. The tick,
current task and stack observations vary between runs; they are measurements from
that simulated execution, not guaranteed values for a physical board.

```mermaid
stateDiagram-v2
    Ready --> Running: scheduled
    Running --> Ready: preempted or yields
    Running --> Blocked: waits or delays
    Blocked --> Ready: event or timeout
    Running --> Suspended: explicitly suspended
    Suspended --> Ready: resumed
```

This diagram explains kernel states; it is **not** a captured execution timeline.
Stack fill-pattern scans estimate unused space. Approximate stack sizes are labeled
and do not establish worst-case stack depth.

!!! note "Unavailable information stays unavailable"
    Full queue/semaphore/mutex/timer/event-group browsers, exact CPU utilization and
    a complete scheduling trace are not implemented. See
    [FreeRTOS limitations](../user-guide/freertos.md).
