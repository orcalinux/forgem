# ForgeM capability assessment and implementation priorities

Assessment date: November 29, 2026. Baseline: the existing 0.4.0 source plus the
uncommitted Cobalt presentation work. This is an engineering workflow comparison,
not a feature-parity claim. Physical boards and probes are not connected.

## Professional workflow benchmark

| Product | Publicly documented workflow | Lesson for ForgeM |
|---|---|---|
| Keil µVision / MDK | Watch, memory, variable logic analyzer, performance analysis, instruction/data trace with compatible hardware | Make inspection accessible from source and values; distinguish sampled graphs from trace |
| IAR Embedded Workbench / C-SPY | Call stack, sampled graphs, trace-dependent application timelines and firmware event logging | Preserve acquisition provenance; snapshots do not prove a scheduling timeline |
| SEGGER Embedded Studio | Flash/RAM summaries, graphical memory segments, section details, symbol browser, static stack analysis | Expose actual ELF sections and symbols after a build, independently of a running target |
| CLion | Embedded GDB/OpenOCD launch, SVD peripheral selection, memory/ASCII, register watches and RTOS integration | Share contextual commands and explain setup prerequisites |
| STM32CubeIDE | Build analyzer, live expressions, memory and SFRs; SWV data/exception views with trace configuration | Connect build results to analysis; gate advanced trace by real acquisition support |

Sources are vendor documentation, accessed November 29, 2026:

- [Keil debugger features](https://www.keil.com/products/uvision/ide_ov_whatsnew.asp)
- [Keil Logic Analyzer and acquisition prerequisites](https://www.keil.com/products/uvision/db_anl_logicanalyzer.asp)
- [IAR C-SPY for Arm](https://updates.iar.com/SuppDB/Public/UPDINFO/011112/arm/doc/EWARM_DebuggingGuide.ENU.pdf)
- [IAR Arm timeline graphs](https://docs.iar.com/ewarm/10.1x/en/c-spy-debugging/the-application-timeline/analyzing-your-application-s-timeline/displaying-a-graph-in-the-timeline-window.html)
- [SEGGER code analysis](https://www.segger.com/products/development-tools/embedded-studio/technology/code-analysis/)
- [SEGGER memory usage](https://studio.segger.com/ide_memory_usage_window.htm)
- [CLion peripherals](https://www.jetbrains.com/help/clion/peripheral-view.html)
- [CLion memory](https://www.jetbrains.com/help/clion/memory-view.html)
- [CLion embedded workflows](https://www.jetbrains.com/help/clion/embedded-overview.html)
- [STM32CubeIDE user guide, UM2609](https://www.st.com/resource/en/user_manual/um2609-getting-started-with-stm32cubeide-stmicroelectronics.pdf)
- [CMSIS-SVD access semantics](https://arm-software.github.io/CMSIS_5/SVD/html/elem_registers.html)
- [OpenOCD trace transport](https://openocd.org/doc/html/Architecture-and-Core-Commands.html)
- [pyOCD documentation](https://pyocd.io/docs/)

## Source audit before implementation

| Capability / purpose | Existing implementation and limitation | Classification | Support / dependencies | Complexity; priority | Required verification |
|---|---|---|---|---|---|
| Edit / navigate C and C++ | `ui/editor.py`, `code_intel.py`; inconsistent menu icons; platform Find Next can conflict with Ctrl+G | Partially implemented | Qt; GCC preprocessing optional | Medium; A | Focus, undo/copy availability, shortcut uniqueness |
| Command discovery | `_make_actions` creates shared actions; no registry, search or shortcut reference | Missing | Qt | Medium; A | Same QAction in palette/menu/toolbar; disabled actions cannot execute |
| Offline help | `docs/GUIDE.md` exists; Help menu contains only About | Implemented but insufficiently accessible | Packaged Markdown, QTextBrowser | Medium; A | Installed wheel resources, internal links, search, offline navigation |
| Product diagnostics | About shows versions; tool paths available elsewhere | Partially implemented | Toolchain discovery, asynchronous process execution | Medium; A | No UI blocking; unavailable vs undetected; no personal paths in copied report |
| Build / rebuild / clean | `core/builder.py`, CLI, GUI; existing real-GCC tests | Implemented; verification to rerun | Arm GCC/binutils | Low; preserve | All seed devices, errors/overflow, importer, examples |
| Flash / hardware debugging | OpenOCD / pyOCD, GDB/MI | Hardware-dependent | Supported MCU, probe, scripts, target power | High; preserve | Unit transports and simulator do not establish physical support |
| Simulation | Renode / QEMU launch and live side channels | Implemented; verification to rerun | Installed simulator; supported machine | Medium; preserve | Reach main, run/halt, real memory and FreeRTOS tests |
| Watch / locals / core registers | Halted GDB values, changed-value display | Partially implemented | Debug session and debug symbols | Medium; B | Contextual add-to-watch / plot / memory; stale callback handling |
| Logic Analyzer | `debug/live.py`: OpenOCD TCL, Renode monitor, QEMU QMP; shared worker sampler. Numeric/bit curves, wheel zoom, crosshair, pause and CSV already exist | Partially implemented | Built ELF for globals; side channel for live reads | Medium; B | Add/remove/disable/order/label/format; actual vs requested rate |
| Visualization profiles | Signals are transient; session stores watches but not analyzer configuration | Missing | Versioned JSON, symbol re-resolution | Medium; B | Atomic invalid-load rejection; moved/rebuilt symbols; no saved addresses trusted silently |
| Peripherals / SVD | Parser has fields/enums; GUI bulk-reads an entire peripheral span, including gaps and side-effect locations; filter searches peripheral only | Partially implemented | Accurate vendor SVD, halted GDB | High; B | Skip WO/readAction; avoid unsafe aligned neighbors; explicit write confirmation; register search |
| Memory | Halted hex/ASCII, address/expression and byte count; previous data stored but not highlighted | Partially implemented | Halted GDB, readable address | Medium; B | Read failures, changed-byte markers, width/endian, export; no implicit writes |
| FreeRTOS | Halted task-list reader, priorities/stack paint scan; sampled current-TCB graphs | Partially implemented | Compatible kernel debug symbols and lists; side channel for graphs | High; B | Kernel examples; estimated stack labels; sampled share is not exact CPU utilization |
| Firmware memory analysis | ELF parser and build-size summaries exist; no dedicated section/symbol workflow | Implemented but insufficiently accessible | Actual Arm ELF; device region metadata | Medium; C | `.data` counted in load and runtime places; NOBITS; largest symbols; real GCC |
| Build history / trends | No durable measurement history | Planned | Versioned build records, target identity | Medium; C | Comparable target/toolchain/config, cancellation and missing artifacts |
| Full runtime heap/stack | No general runtime instrumentation | Missing | Firmware instrumentation or RTOS-specific support | High; C | Distinguish reservations, static usage, fill-pattern estimates and actual runtime |
| Queues / semaphores / timers | No complete verified object browser | Planned | FreeRTOS configuration, object registry and ABI/version adapter | High; C | Supported kernel versions, unavailable symbols, corrupted lists |
| SWO / ITM / DWT | No verified trace acquisition + decoder integration | Planned; hardware-dependent | Core, target pins/clocks, probe, OpenOCD/pyOCD transport | High; D | Board/probe matrix, packet fixtures, overflow and timestamp handling |
| ETM / exact timeline / coverage | No instruction trace pipeline | Not currently feasible in this environment | Trace-capable target, capture probe, decoder and hardware validation | Very high; D | End-to-end physical capture; loss detection; correlation with ELF |

## Execution order

1. **A: product foundation.** Preserve Cobalt controls and safety fixes. Replace the
   rejected mark with an original open-line F informed by BootWire (later replaced by the
   Wireline M, queue item BRAND-01). Establish command
   metadata, icons, conflict-free defaults, command search, offline guides and diagnostics.
2. **B: existing instruments.** Add source/watch/register/memory routes into plotting,
   signal management and portable profiles. Correct SVD access safety before encouraging
   register monitoring. Improve memory interpretation and RTOS provenance.
3. **C: artifact analysis.** Present actual ELF regions, sections and largest symbols.
   Leave historical trends and instrumentation-driven runtime analysis explicitly planned.
4. **D: trace.** Document a capability-gated acquisition/decoder architecture and a
   hardware verification plan. Do not add pretend SWV, ETM or exact scheduling controls.

## Current status after this implementation

| Capability | Current classification | Verification boundary |
|---|---|---|
| Edit, menus, commands, shortcuts | Fully implemented for the listed production actions; verified | Automated action/icon/enablement tests and actual menus/palette; not full localization |
| Offline Help / About / diagnostics | Fully implemented; verified | Installed-wheel resource and rendered-dialog checks; English only |
| Build / clean / Keil import | Fully implemented; verified by complete regression suite | Installed Arm GCC and actual projects; destructive flash not run |
| Processor-in-the-loop hardware debug / flash | Implemented but hardware-dependent | GDB/MI and transports are tested; no physical probe/target validation |
| Simulator debug and pinned live memory | Fully implemented for verified simulator machines | Real Renode/QEMU tests and captures; other machines/targets vary |
| Variables (Autos, Arguments, Locals, Watch, Globals & Statics) / Call Stack / Registers | Fully implemented; verified for halted targets | Real Arm GCC + GDB + QEMU test and Renode FreeRTOS capture; Autos reads C identifiers around the current line (not a full compiler front end) and never evaluates calls, assignments or `++`/`--`; optimized-out values depend on the target build; no physical probe |
| Breakpoint management | Implemented; software/simulator verified | Central project intentions, session installations, panel, enable/disable, condition rollback, ignore counts, pending locations, function/address/temporary requests and Run to Cursor tested with real Arm GCC/GDB/QEMU; hardware execution and write-watchpoint acceptance by QEMU does not verify physical resources, read/access watchpoints or probes |
| Shared editor gutter | Implemented; intermediate geometry verified | Fixed marker lanes and shared nonshrinking number capacity; event-level activation tests, font/zoom checks and real dark/light sequence captures; no folding controls |
| Logic Analyzer software sampling | Implemented with explicit limitations; verified | Actual samples; host sampled memory, not hardware trace or cycle timing |
| Visualization profiles | Fully implemented; verified | Roundtrip, invalid-load atomicity, symbol re-resolution and session restoration |
| Peripheral / SVD inspection | Implemented with conservative automatic-read safety; verified metadata behavior | Accurate vendor SVD required; arbitrary MMIO and physical read effects need review |
| Memory inspection | Implemented read-only; verified for accessible RAM | Actual halted simulator reads; physical regions/permissions not certified |
| Firmware static memory analysis | Fully implemented; verified | Actual ELF in automated UI test; not runtime heap/stack measurement |
| FreeRTOS snapshots | Implemented and simulator-verified | Requires compatible kernel symbols; no exact timeline/CPU utilization |
| FreeRTOS live graphs | Implemented and simulator-verified | Real Renode start/stop/halt/disconnect/clear sequences, retained recordings, responsive toolbar and metadata-resolved task names; observed sample shares are not CPU utilization |
| Build history / trends | Missing / planned | Needs comparable recorded build records |
| Full RTOS object browser | Missing / planned | Needs ABI-aware verified adapters |
| SWO / ITM / DWT / ETM / coverage | Missing / not currently feasible in this environment | Requires trace-capable probe/target, transport, decoder and physical validation |

Final implementation details and evidence are recorded in
[PRODUCT_REFINEMENT.md](PRODUCT_REFINEMENT.md) and
[PRODUCT_VERIFICATION.md](PRODUCT_VERIFICATION.md).
