---
description: The QEMU capabilities ForgeM relies on for Cortex-M simulation, and those it does not expose.
---
# QEMU capability matrix

Reviewed: December 1, 2026. Engine version used for evidence: **QEMU 9.2.4** (xPack build `9.2.4-1`,
ForgeM-managed install). Documentation: [qemu.org/docs/master](https://www.qemu.org/docs/master/); the
`master` pages can describe options newer than 9.2.
Implementation: `forgem/core/simulator.py` (`qemu_command`, `choose_machine`, `install_qemu`),
`forgem/debug/live.py` (`QmpMemory`).

ForgeM uses QEMU as the fallback simulator when Renode does not model the chip. QEMU models the Cortex-M
**core, NVIC, SysTick and memory** faithfully; the vendor peripherals of the boards ForgeM uses are a
different chip's, so the session is labelled "CPU core, NVIC and SysTick only".

## Status values

Phase 02B contract update (3 December 2026): `QemuEngine.capability_catalog`
binds existing firmware planning, static target discovery, GDB endpoint,
`system_reset` and QMP live memory through independent typed protocols
([ADR 0006](../decisions/0006-granular-capabilities.md)).
Availability separates upstream/adapter/environment/target/session facts.
Automatic board compatibility stays unknown until ELF planning; explicitly mapped
boards still need firmware validation. Phase 02C (9 December 2026, [ADR 0007](../decisions/0007-engine-health.md)):
the installed build's `-version` and `-machine help` are read off the GUI thread; once
negotiated, only mapped boards that build offers are listed, and a build offering none is
incompatible. This is installation evidence, not firmware validation. These declarations add no QMP commands, device discovery,
tracing, snapshots or replay. GDB/MI owns CPU operations separately from QEMU.

Phase 04 M4.2 adds in-memory sampled events from the existing QMP reader
and read-only import of finalized binary UART, semihosting and GDB observation
artifacts. The 31 December local hardening record is
`.forgem/development/evidence/m4-2/acceptance/`. The event producer is
not a QEMU trace backend and does not own another debugger or simulator.
Engine verification remains Linux-only.

| Status | Meaning |
|---|---|
| **Verified** | ForgeM uses it, and a test runs it against the real QEMU (marked *sim*) |
| **Implemented** | ForgeM uses it; tested by unit test or fakes only |
| **Partial** | ForgeM uses a subset; the gap is named |
| **Not exposed** | QEMU supports it; ForgeM offers no way to use it |
| **Not applicable** | Outside ForgeM's Cortex-M scope today |

## Matrix

| Capability | QEMU docs | Status | How ForgeM uses it | GUI | CLI | Tests | Task |
|---|---|---|---|---|---|---|---|
| Installation | — | Verified | xPack 9.2.4-1 download, **SHA-256 checked** against the published `.sha`, unpacked under `~/.config/forgem/tools/qemu-arm/`; or any `qemu-system-arm` on PATH (`apt install qemu-system-arm`) | Tool Manager, Simulator Manager | `forgem tools install qemu` | `test_simulator::test_install_qemu_checks_sha` | — |
| Cortex-M machines | [Arm system emulator](https://www.qemu.org/docs/master/system/target-arm.html), [STM32](https://www.qemu.org/docs/master/system/arm/stm32.html), [MPS2](https://www.qemu.org/docs/master/system/arm/mps2.html) | Partial | Five machines: `netduino2` (M3), `netduinoplus2` (M4F), `mps2-an385` (M3), `mps2-an386` (M4F), `mps2-an500` (M7). Chosen from the ELF: every segment must fit the board's flash/RAM, the stack top must be in RAM, hard-float needs an FPU. Other Cortex-M machines (for example Cortex-M33 boards) are not offered | Project Options › Device, with Probe tool set to Simulator (board chosen automatically) | `forgem simulate` | unit: `test_choose_machine*`, `test_qemu_command`; sim: below | QEMU-01 |
| Machine and CPU discovery | [Arm system emulator](https://www.qemu.org/docs/master/system/target-arm.html) | Not exposed | The list above is static; `-machine help` / `-cpu help` are not queried | — | — | — | QEMU-01 |
| GDB stub | [GDB usage](https://www.qemu.org/docs/master/system/gdb.html) | Verified | Started halted (`-S -gdb tcp:127.0.0.1:PORT`), then ForgeM attaches GDB | All debug views | — | sim: `test_debugger_variables`, `test_disassembly`, `test_breakpoints_real` | — |
| NVIC priority bits | [Arm system emulator](https://www.qemu.org/docs/master/system/target-arm.html) | Verified | `-global armv7m_nvic.num-prio-bits=N` matches the real chip, so FreeRTOS priority checks pass | — | — | sim: `test_freertos_example_on_qemu` | — |
| QMP | [QMP specification](https://www.qemu.org/docs/master/interop/qmp-spec.html), [command reference](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html) | Partial | Used only to read memory while the CPU runs (`human-monitor-command` → `xp`). No structured client, no event handling, no run control | Logic Analyzer, RTOS Live Graphs | — | sim: `test_live_memory_through_real_qemu_qmp` (includes reconnecting); fakes: `test_live` | QEMU-01 |
| Human monitor (HMP) | [Monitor](https://www.qemu.org/docs/master/system/monitor.html) | Not exposed | Started with `-monitor none`; HMP is reached only through QMP for `xp` | — | — | — | QEMU-01 |
| Serial port | [Arm system emulator](https://www.qemu.org/docs/master/system/target-arm.html) | Implemented | `-serial stdio`; output goes to the Debug Console. Useful only when the firmware drives a UART the simulated board has | Debug Console | `forgem simulate` | no real-QEMU test on a machine where Renode is installed (the tests prefer Renode) | QA-01 |
| Semihosting | [Emulation](https://www.qemu.org/docs/master/about/emulation.html) | Implemented | `-semihosting-config enable=on,target=native`, so semihosted output reaches the process output. ForgeM's templates do not use semihosting | Debug Console | — | none | — |
| Snapshots | [Disk images](https://www.qemu.org/docs/master/system/images.html) | Not exposed | `savevm` needs a writable disk image; the Cortex-M boards ForgeM uses have none | — | — | — | QEMU-01 |
| Record and replay | [Record/replay](https://www.qemu.org/docs/master/system/replay.html) | Not exposed | — | — | — | — | QEMU-01 |
| Trace events | [Tracing](https://www.qemu.org/docs/master/devel/tracing.html) | Not exposed | — | — | — | — | QEMU-01 |
| TCG plugins | [TCG plugins](https://www.qemu.org/docs/master/devel/tcg-plugins.html) | Not exposed | Whether the xPack build ships plugin support has not been checked | — | — | — | QEMU-01 |
| Arm CPU feature options | [CPU features](https://www.qemu.org/docs/master/system/arm/cpu-features.html) | Not applicable | Mostly A-profile options | — | — | — | — |
| Cortex-A, AArch64, RISC-V, Linux guests | [Arm system emulator](https://www.qemu.org/docs/master/system/target-arm.html) | Not applicable | ForgeM targets Arm Cortex-M firmware today | — | — | — | — |

## Fixed during this review

Restarting Logic Analyzer acquisition or RTOS Live Graphs against QEMU never reconnected: closing the
QMP reader left its socket open through a `makefile()` handle, and QEMU serves one QMP client at a
time. `QmpMemory.close()` now closes both, and `test_live_memory_through_real_qemu_qmp` reconnects to a
real QEMU to keep it fixed.
