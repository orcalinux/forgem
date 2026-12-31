---
description: Every documented Renode capability, and whether ForgeM uses, exposes and tests it.
---
# Renode capability matrix

Reviewed: December 1, 2026. Engine version used for evidence: **Renode 1.17.1** (portable Linux build,
ForgeM-managed install). Documentation: [renode.readthedocs.io](https://renode.readthedocs.io/en/latest/).
Implementation: `forgem/core/simulator.py` (planning and install), `forgem/debug/live.py` (`RenodeMemory`).

Renode is much larger than what ForgeM uses today. ForgeM drives it as a **headless board simulator with a
GDB server**: one machine, a stock platform file plus ForgeM's small register models, the ELF loaded,
UARTs captured to files, and the monitor port used to read memory while the CPU runs. Everything else in
this table is either not exposed or planned. Nothing here claims otherwise in the user guide.

## Status values

Phase 02B contract update (3 December 2026): `RenodeEngine.capability_catalog`
binds the existing firmware planner, mapped target discovery, GDB endpoint,
Renode reset command and live Monitor memory reader to independent protocols
([ADR 0006](../decisions/0006-granular-capabilities.md)). The legacy enum remains.
Snapshots report upstream/adapter/environment/target/session separately; unknown
facts refuse execution. Mapped platforms and an executable are prerequisites,
not end-to-end verification. Phase 02C ([ADR 0007](../decisions/0007-engine-health.md)) reads
`renode --version` off the GUI thread (locally observed; not documented upstream) and reports
1.17.1 as the tested release; Renode has no documented runtime feature query, so no features
are negotiated.
The Target Capabilities dialog and debugger actions consume these snapshots
without running a planner or isolation probe on the GUI thread.
The existing capability-to-task mappings below are unchanged. Phase 02B does not
add Monitor scripting, sensors, tracing, networks or HDL support.

Phase 04 M4.2 adds in-memory sampled events from the existing Monitor reader
and bounded read-only import of finalized Renode 1.17.1 peripheral-access
logs and uncompressed ReTrace v5 PC/PCAndOpcode artifacts. The 31 December
local hardening record is `.forgem/development/evidence/m4-2/acceptance/`.
Sampling uses host-monotonic read windows; trace instruction order is not
elapsed time. The shared Monitor reader also handles a prompt-less reconnect
on pinned Renode 1.17.1 through a bounded, validated version probe, with
deterministic and real repeat-acquisition regression evidence. Transport
throughput is variable and does not guarantee the requested sampling rate.
This does not broaden platform support, add native recorder
formats, or implement a trace studio.

| Status | Meaning |
|---|---|
| **Verified** | ForgeM uses it, and a test runs it against the real Renode (marked *sim*) |
| **Implemented** | ForgeM uses it; tested against fakes or by unit test only |
| **Partial** | ForgeM uses a subset; the gap is named |
| **Not exposed** | Renode supports it; ForgeM offers no way to use it |

## Matrix

| Capability | Renode docs | Status | How ForgeM uses it | GUI | CLI | Tests | Task |
|---|---|---|---|---|---|---|---|
| Installation | [Installing](https://renode.readthedocs.io/en/latest/introduction/installing.html) | Implemented | Portable 1.17.1 download into `~/.config/forgem/tools/renode/`; incomplete installs are detected and replaced; PATH and a configured path also work. Integrity: pinned SHA-256 per release, checked before unpacking | Tool Manager, Simulator Manager | `forgem tools install renode` | `test_simulator` (incomplete install, checksum refusal), `test_tool_manager`; real 1.17.1 archive installed | REN-01 (pin each new release) |
| Headless run | [Running](https://renode.readthedocs.io/en/latest/basic/running.html) | Verified | `renode --disable-gui --plain --port N script.resc` | Debug › Start in Simulator | `forgem simulate` | sim: `test_real_simulation` | — |
| Supported boards | [Supported boards](https://renode.readthedocs.io/en/latest/introduction/supported-boards.html) | Partial | Three platforms are mapped to ForgeM devices: `stm32f103`, `stm32f4`, `nrf52840`. Other Renode boards are not offered | Project Options › Device, with Probe tool set to Simulator (board chosen automatically) | — | sim: STM32F103 UART/GPIO, FreeRTOS on STM32F103, STM32F407, nRF52832 | REN-02 |
| Machines | [Machines](https://renode.readthedocs.io/en/latest/basic/machines.html) | Partial | One machine named `forgem` per session; no multi-machine setups | — | — | sim | REN-03 |
| Platform descriptions (REPL) | [Describing platforms](https://renode.readthedocs.io/en/latest/basic/describing_platforms.html), [format](https://renode.readthedocs.io/en/latest/advanced/platform_description_format.html) | Partial | A generated wrapper `using`s the stock file, sets the NVIC `priorityMask` to the chip's priority bits and adds ForgeM's models. No user platform files, no editor | — | — | `test_simulator` (files), sim | REN-02, REN-05 |
| Python peripherals | [Using Python](https://renode.readthedocs.io/en/latest/basic/using-python.html) | Verified | STM32F1 RCC and flash-interface models report clock readiness, so start-up code passes | — | — | sim: STM32F103 tests run through clock set-up | — |
| C# peripheral models | [Writing peripherals](https://renode.readthedocs.io/en/latest/advanced/writing-peripherals.html) | Not exposed | — | — | — | — | REN-06 |
| Loading firmware | [Running](https://renode.readthedocs.io/en/latest/basic/running.html) | Verified | `sysbus LoadELF` from a space-free copy; `cpu VectorTableOffset` from the ELF's vector table | — | — | sim | — |
| Execution control | [Control](https://renode.readthedocs.io/en/latest/basic/control.html) | Partial | Run, halt and step go through GDB. Renode's own `start`/`pause`/quantum commands are not exposed | Debug toolbar | — | sim | REN-04 |
| Monitor | [Monitor syntax](https://renode.readthedocs.io/en/latest/basic/monitor-syntax.html) | Partial | Used only as a hidden side channel (`--port`) for memory reads. No interactive Renode console; the Debug Console talks to GDB | — | — | sim | REN-05 |
| Memory reads while running | [Monitor syntax](https://renode.readthedocs.io/en/latest/basic/monitor-syntax.html) | Verified | Logic Analyzer and RTOS graphs sample over the monitor port without halting the CPU. Reconnecting after a stop was checked on 1.17.1 | Logic Analyzer, RTOS Live Graphs | — | sim: `test_gpio_blink_on_simulated_stm32f103`, `test_gui_debug_session_in_simulator_with_rtos_view`; fakes: `test_live` | — |
| GDB server | [GDB](https://renode.readthedocs.io/en/latest/debugging/gdb.html) | Verified | `machine StartGdbServer PORT true`; ForgeM waits for "GDB server … started" before attaching. Renode binds every interface, so ForgeM runs it in a private network namespace and relays the GDB and Monitor ports to 127.0.0.1 | All debug views | — | sim; `test_network_exposure.py` | REN-07; SEC-02 remainder (systems without unprivileged namespaces) |
| Multi-process debugging | [Tutorial](https://renode.readthedocs.io/en/latest/tutorials/multiprocess-debugging.html) | Not exposed | — | — | — | — | REN-03, REN-07 |
| UART | [UART integration](https://renode.readthedocs.io/en/latest/host-integration/uart.html) | Partial | Each UART of the platform writes to a log file (`CreateFileBackend`); output appears in the Debug Console and the checker. No input to the target, no PTY or socket terminal | Debug Console | `forgem simulate`, `forgem check` | sim: `test_uart_hello_on_simulated_stm32f103` | REN-10 |
| Logger | [Logger](https://renode.readthedocs.io/en/latest/basic/logger.html) | Verified | The checker turns logged accesses to unmapped memory into a warning | Output | `forgem check` | sim: `test_access_to_missing_memory_is_reported` | — |
| Snapshots (save/load) | [Saving](https://renode.readthedocs.io/en/latest/basic/saving.html) | Not exposed | — | — | — | — | REN-04 |
| Virtual time | [Time framework](https://renode.readthedocs.io/en/latest/advanced/time_framework.html), [scheduling](https://renode.readthedocs.io/en/latest/advanced/virtual_time_scheduling_mechanisms.html) | Not exposed | Sample timestamps are host time, labelled as such in the Logic Analyzer | — | — | — | REN-04 |
| Execution tracing | [Execution tracing](https://renode.readthedocs.io/en/latest/execution-tracing/execution-tracing.html) | Not exposed | — | — | — | — | REN-08 |
| Metrics and profiling | [Metrics](https://renode.readthedocs.io/en/latest/basic/metrics.html), [profiling](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html) | Not exposed | — | — | — | — | REN-08 |
| Coverage report | [Coverage](https://renode.readthedocs.io/en/latest/execution-tracing/coverage-report.html) | Not exposed | — | — | — | — | REN-08 |
| Guest cache modelling | [Cache modelling](https://renode.readthedocs.io/en/latest/execution-tracing/guest-cache-modelling.html) | Not exposed | — | — | — | — | REN-08 |
| Sensors and RESD data | [Sensors](https://renode.readthedocs.io/en/latest/basic/sensors.html), [RESD](https://renode.readthedocs.io/en/latest/basic/resd.html) | Not exposed | — | — | — | — | REN-09 |
| Wired and wireless networks | [Wired](https://renode.readthedocs.io/en/latest/networking/wired.html), [wireless](https://renode.readthedocs.io/en/latest/networking/wireless.html), [machine to machine](https://renode.readthedocs.io/en/latest/networking/machine-to-machine-connections.html) | Not exposed | — | — | — | — | REN-10 |
| Host network and Wireshark | [Host network](https://renode.readthedocs.io/en/latest/networking/host-network.html), [Wireshark](https://renode.readthedocs.io/en/latest/networking/wireshark.html) | Not exposed | — | — | — | — | REN-10 |
| CAN | [CAN](https://renode.readthedocs.io/en/latest/host-integration/can.html) | Not exposed | — | — | — | — | REN-10 |
| BLE, USB/IP, shared files | [BLE](https://renode.readthedocs.io/en/latest/tutorials/ble-simulation.html), [USB/IP](https://renode.readthedocs.io/en/latest/tutorials/usbip.html), [sharing files](https://renode.readthedocs.io/en/latest/host-integration/sharing-files.html) | Not exposed | — | — | — | — | REN-10 |
| Robot Framework testing | [Testing](https://renode.readthedocs.io/en/latest/introduction/testing.html), [testing API](https://renode.readthedocs.io/en/latest/basic/renode-testing-api.html) | Not exposed | ForgeM's own project check covers boot, faults and UART text instead | — | — | — | REN-11 |
| HDL co-simulation | [Co-simulation](https://renode.readthedocs.io/en/latest/advanced/co-simulating-with-an-hdl-simulator.html) | Not exposed | — | — | — | — | REN-12, VS-03 |
| External control and native interface | [External control](https://renode.readthedocs.io/en/latest/api-description/external-control.html), [native interface](https://renode.readthedocs.io/en/latest/api-description/native-interface.html) | Not exposed | ForgeM parses monitor text instead; moving to a documented API is part of the adapter work | — | — | — | REN-13, ENG-02 |
| RISC-V CPUs | [Configuring a RISC-V CPU](https://renode.readthedocs.io/en/latest/basic/configuring-a-risc-v-cpu.html) | Not exposed | ForgeM targets Arm Cortex-M only | — | — | — | REN-02 |

Task IDs refer to the [task queue](../development/MASTER_ROADMAP.md), one task per directive §7
subsection (REN-01…REN-13). On December 2, 2026 this column was remapped from an older, shifted numbering.
`capability_map` in `.forgem/development/tasks.json` pins every mapping, and `scripts/task_queue.py check`
fails when a row and the registry disagree. A dash means no open work remains for a verified row.
