# ForgeM — Open Embedded Systems Engineering Platform

**Build. Simulate. Debug. Verify. Engineer.**

ForgeM is an original, modular, extensible open-source desktop engineering platform.
The product architecture is **Core Application + Engine Adapters + Optional Feature
Packs + Extension SDK**. Users work inside one coherent application and install
only the engines their workflows need. Linux is primary; portability is explicit
and verified per capability.

This document preserves long-term requirements. It does **not** claim the following
studios or integrations currently work. Current support belongs in the
[capability record](product-capabilities.md); the implementation authority remains
the [generated roadmap](MASTER_ROADMAP.md) and `.forgem/development/tasks.json`.
The 2 December 2026 recovery audit retains 72 feature records, 61 Renode
capabilities, 27 QEMU capabilities and 58 integration candidates in
`docs/audit/audit_inventory.json`. That folder is a local, uncommitted working copy and is
absent from a fresh clone; the audit evidence the registry cites is committed under
`.forgem/development/evidence/audit-20261202/`.

## Shared foundation

A modular monolith shares projects, workspaces, targets, devices/boards, symbols,
source navigation, settings, commands, diagnostics, logging, sessions, artifacts,
tool discovery, event/trace contracts, documentation and authentication-free local
workflows. Engines remain behind typed adapters and granular capabilities.
Domain code does not import widgets; engines never manipulate UI.
Session state, cancellation, timeouts, port ownership, crash recovery and resource
cleanup must be independently testable. Feature packs and extensions consume the
same SDK, not disconnected application shells.

## Required engineering scope

| Domain | Long-term requirements and candidates | Queue coverage |
|---|---|---|
| Embedded development | C/C++, assembly and appropriate Rust workflows; GCC/LLVM; clangd/LSP; CMake/Ninja/Make; GDB and DAP; source navigation, semantic refactoring, folding/minimap/multiple cursors, disassembly, registers/memory/peripherals, physical debugging/flashing | EDIT-01, BUILD-01, DBG-01, IDE-02, DEV-01 |
| Renode | Discovery/versioned installation, REPL/RESC/platform/model editing, multiple machines/CPUs/images, firmware/symbols, Monitor/expert scripting, GDB, UART and real GPIO/bus events, virtual time/scheduling, snapshots/restore, verified reverse support, instruction/function/peripheral traces, profiling/coverage/cache models, sensors/RESD, networks/CAN/BLE/PCAP/host interfaces, Robot and HDL/external control | REN-01 through REN-13, VS-01 |
| QEMU | Applicable architecture/machine/CPU/device discovery, bare metal/RTOS/Linux, firmware, QMP events/errors, HMP/expert monitor, GDB/UART, execution, networking, snapshots, record/replay, tracing/TCG plugins, explicit installed-build capabilities | QEMU-01, QEMU-02 |
| Additional engines | simavr, PICSimLab, SimulIDE, GPSIM, Unicorn, Spike, TinyEMU, gem5, SystemC/TLM and appropriate future open-source engines | SIM-01, AUD-04 |
| Virtual hardware | Graphical board/peripheral canvas, real model bindings, wiring/pin maps/IRQs, GPIO/bus interaction, validated virtual components and reproducible scenarios | VHL-01, REN-02, REN-06 |
| Instruments | Logic analyzer, protocol decoders, waveform import/export (VCD/FST), oscilloscope, signal generator, serial monitor/plotter, physical instrument providers | LA-01, WAVE-01, INST-01, SERIAL-01, PHY-01 |
| RTOS and trace | FreeRTOS, Zephyr, ThreadX, NuttX, RT-Thread; actual events/live capture/import/replay, scheduler/ISR timelines, kernel objects, task/CPU utilization, scheduling/interrupt latency, stack/heap/source correlation, loss/overhead reporting, export/reopen; Perfetto, CTF/Babeltrace, Trace Compass, Orbuculum, SWO/ITM/RTT where supported | EVT-01, RTOS-01, TRACE-02, VS-02, DBG-01 |
| Firmware verification | Robot Framework, Unity/CMock/Ceedling, CppUTest, GoogleTest; test discovery/runners, structured reports, gcovr/LCOV coverage, clang-tidy/Cppcheck/static analysis, controlled fault injection, regression scenarios and HIL | VER-01, VER-02, FI-01, QA-01, PHY-01 |
| Hardware/software co-design | Verilator, Icarus Verilog, GHDL, NVC, cocotb, Yosys, SymbiYosys, nextpnr; HDL build/simulation, memory-mapped firmware/RTL co-simulation, actual VCD/FST waveforms, synthesis/formal verification | HW-01, HDL-02, REN-12, VS-03, WAVE-01 |
| Electronics | ngspice/Xyce, KiCad/Qucs-S interoperability, validated circuit/netlist/units/results, analog/digital analysis and researched multi-domain synchronization | EL-01, EL-02, INST-01 |
| Networking | Isolated multi-machine Ethernet/CAN/BLE topologies, repeatable scenarios, actual packet capture, explicit external exposure, optional ns-3 and appropriate network providers | NET-01, REN-10, QEMU-01, NET-02 |
| Physical hardware | OpenOCD, pyOCD, probe-rs, CMSIS-DAP/ST-Link/DAPLink/Black Magic Debug; Sigrok/libsigrokdecode/PulseView instruments; verified target testing/HIL and explicit flash/erase safety | PHY-01, PHY-02 |
| Packages and extensions | Tool/package manifests, licenses/integrity/offline mirrors, detection/install/version pinning/repair, optional feature packs, stable extension lifecycle/compatibility and automation/CLI | PKG-01, EXT-01, EXT-02, CMD-01 |
| Product experience | Original Cobalt UI, coherent studio navigation/workspace presets, modern start page, searchable settings, contextual offline docs, accessible keyboard/focus/status, dark/light themes, real empty/error/loading states, responsiveness | UX-01 through UX-04, DOC-01 |
| Hardening | Measured performance budgets, privacy/local workflows/workspace trust, safe subprocesses/downloads/archives, vulnerability scanning, dependency license inventory/SPDX SBOM, reproducible packages and matching-revision CI/release evidence | PERF-01, PERF-02, SEC-01 through SEC-03, LIC-01, REL-01, QA-01 |

## Acceptance principles

Preserve existing functionality and user changes. Audit relevant code before modifying
it. Prefer maintained open-source components and documented interfaces; never copy
proprietary code, branding or assets. ForgeM-owned original code remains MIT where
legally possible; engines and bundled third-party components keep their own licenses.
Subprocess integration alone does not settle distribution obligations.

Never present fixtures, sample shares, generated register skeletons, UI controls,
successful executable discovery or upstream documentation as real operational
support. Distinguish functional, timing, cycle-accurate and electrical simulation.
Separate source inspection, unit/mock/real-engine/hardware/widget/visual/hosted-CI
and performance evidence. Unsupported capabilities remain explicitly unavailable,
planned, experimental or dependency-gated.

Every integration needs supported versions/platforms, validated configuration,
owned resources, actual output/errors, GUI and automation access where applicable,
documentation, license review, reproducible examples and real-engine acceptance.
Keep expert engine interfaces available without claiming every command is a
verified ForgeM workflow. Quality, security, testing, accessibility, documentation
and licensing apply throughout all 22 execution phases.

## Required complete workflows

1. **VS-01:** new project/target → real compiler build → generated Renode configuration
   → actual firmware/UART → GDB breakpoint/variables → real peripheral observations
   → trace/assertion → clean shutdown → persisted artifacts reopened.
   Deliver the corresponding applicable QEMU workflow.
2. **VS-02:** real FreeRTOS or Zephyr instrumentation → actual events → task/context
   switch/ISR timeline → deterministic utilization/duration/latency validation →
   supported synchronization inspection → export/reopen; measure instrumentation
   overhead and disclose lost events and clock limitations.
3. **VS-03:** actual Verilog/SystemVerilog peripheral built with Verilator →
   documented Renode bridge → C firmware MMIO → verified behavior → real RTL
   waveforms viewed inside ForgeM → automated assertions and collected artifacts.

## Requirements provenance

**Traceability limitation (open):** the original master engineering directive is not in the
repository. No complete verbatim, versioned copy was found, and the copies seen in work
sessions were truncated. This document therefore preserves a **requirements
reconciliation**, not a claimed exact transcription, and remains the current authoritative
product vision until the user supplies the original document.
Existing detailed requirements and the recovery audit remain intact.
The Phase 01 directive's full scope above, existing task IDs/acceptance and the
audit inventory are linked through the registry's requirement mappings. A later
complete original document can be added as a separately versioned reference
without replacing this authority or resetting completed work.
