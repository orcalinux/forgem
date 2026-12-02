---
description: Subsystem-by-subsystem audit of the ForgeM repository, with code and test evidence.
---
# Repository audit

Audited: December 1, 2026, at commit `9d6bb6a` (ForgeM 0.4.0 plus unreleased work).
Scope: the `forgem` package (73 modules plus 7 package `__init__` files, about 33,200 lines), `tests/` (52 test files, 860 collected tests),
`scripts/`, `packaging/` and `docs/`.

This page classifies **subsystems**. Feature-level status, with access points and evidence, lives in the
[capability matrix](../development/product-capabilities.md); open defects live in
[known issues](../development/known-issues.md); planned work lives in the
[task queue](../development/MASTER_ROADMAP.md). Update this audit when a subsystem changes class.

## How to read the classifications

| Class | Meaning |
|---|---|
| **Verified** | Implemented; automated tests on the production code; exercised against real tools (GCC, GDB, QEMU or Renode) where it talks to one |
| **Under-tested** | Implemented and used, but one kind of evidence is missing (named in the row) |
| **Partial** | Part of the intended subsystem exists; the gap is named |
| **Missing** | Required by the [product direction](../development/MASTER_ROADMAP.md) but not in the code |
| **Requires investigation** | Exists, but its current state was not observed in this audit |

Evidence kinds follow the capability matrix: **sim** = real GDB against QEMU or Renode, **real-tool** = a
real external program (GCC, GDB) without a target, **unit** = automated test of production code,
**visual** = an inspected capture. **No row has hardware evidence**: no probe or board was connected.

## Layering

| Package | Responsibility | Qt-free |
|---|---|---|
| `forgem.core` | Projects, settings, build, toolchain and tool registry, checker, ELF analysis, simulator launch, search, templates | Yes |
| `forgem.debug` | GDB/MI parser and controller, breakpoints, variables, source context, FreeRTOS reader, live memory | Yes |
| `forgem.svd`, `forgem.packs`, `forgem.importers` | CMSIS-SVD, CMSIS-Pack and components, `.uvprojx` conversion | Yes |
| `forgem.docs_site` | Help routes and page icons | Yes |
| `forgem.cli` | Headless commands; imports the GUI only for `forgem gui` | Yes |
| `forgem.ui` | All widgets, workers and the design system | No |

Checked by grep at audit time: no module outside `forgem.ui` imports `PySide6` or `forgem.ui` (the CLI's
`gui` command imports it lazily). The ARCH-01 task turns this into an automated test.

## Subsystems

| Subsystem | Modules | Class | Evidence | Gap |
|---|---|---|---|---|
| Project model and templates | `core/project.py`, `core/templates.py` | Verified | unit: `test_project`, `test_project_files`; real-tool: `test_real_toolchain` builds every template | — |
| Build | `core/builder.py`, `core/diagnostics.py`, `ui/panels.py` | Verified | real-tool: `test_build`, `test_real_toolchain`, `test_stress` | No Meson/CMake project import |
| Project check | `core/checker.py` | Verified | real-tool and sim: `test_checker`, `test_real_simulation` | — |
| Toolchain discovery | `core/toolchain.py` | Verified | unit and real-tool across 8 test files | — |
| Tool registry and Tool Manager | `core/tools.py`, `ui/tool_manager.py` | Under-tested | unit: `test_tool_manager` (state machine, safe extraction, ownership); visual | APT through `pkexec` not run end-to-end; Renode downloads had no pinned checksum at the time of this audit (resolved 2026-12-02, see the table below) |
| Flash programming | `core/flasher.py` | Under-tested | unit: `test_flasher` (command lines) | Hardware-dependent: never run against a probe here |
| GDB/MI debugger | `debug/mi_parser.py`, `debug/gdb_controller.py`, `ui/debug_session.py` | Verified | unit: `test_mi_parser`, `test_gdb_controller`; sim: `test_real_simulation`, `test_debugger_variables` | Hardware probes unverified |
| Breakpoints | `debug/breakpoints.py`, `ui/breakpoint_manager.py`, `ui/breakpoint_panel.py` | Verified | unit: `test_breakpoints`; sim: `test_breakpoints_real` | Hardware breakpoint limits only as GDB reports them |
| Variables, Autos, Globals | `debug/variables.py`, `debug/context_variables.py`, `ui/debug_views.py` | Verified | sim: `test_debugger_variables`; unit: `test_context_variables` | — |
| Disassembly | `ui/disassembly_view.py` | Verified | sim: `test_disassembly` (GCC + GDB 16.3 + QEMU netduino2); visual | No breakpoints from the listing |
| Registers, memory, peripherals | `ui/debug_views.py`, `ui/register_bits.py`, `svd/parser.py` | Verified | unit: `test_svd`; sim: `test_real_simulation`, `test_live` | — |
| Live acquisition (Logic Analyzer, RTOS graphs) | `debug/live.py`, `ui/analyzer.py`, `ui/analyzer_state.py`, `ui/rtos_graph_state.py` | Verified | sim: `test_live`; unit: `test_ui_precision`, `test_gutter_graphs` | Host sampling only, no hardware trace (SWO/ETM) |
| FreeRTOS awareness | `debug/freertos.py` | Verified | unit: `test_freertos_reader`; sim: FreeRTOS example in `test_debugger_variables` | Other RTOSes missing |
| Simulation | `core/simulator.py`, `engines/` | Partial | sim: `test_simulator`, `test_engines`, `test_real_simulation` (QEMU and Renode boot, GDB, UART logs, memory side channel, engine override, cleanup) | Engines sit behind adapters with declared capabilities and a session state machine (ADR 0002). Still missing: monitor console, snapshots, tracing, QMP machine discovery (REN-04/05/08, QEMU-01) |
| CMSIS-Packs and components | `packs/cmsis_pack.py`, `packs/components.py`, `core/devices.py` | Verified | unit with fixture packs: `test_rte_packs`, `test_devices_packs` | Not re-run against current vendor packs in this audit |
| Keil project import | `importers/uvprojx.py` | Verified | unit with fixture projects: `test_uvprojx`, `test_stress` | — |
| Firmware memory analysis | `core/elfinfo.py`, `core/analysis.py`, `ui/firmware_analysis.py` | Verified | unit: `test_product_foundation`; visual | — |
| Project search and replace | `core/search.py`, `ui/search_panel.py` | Verified | unit: `test_project_search` | Replace in Files is not one undo step |
| Editor | `ui/editor.py`, `ui/editor_folding.py`, `ui/minimap.py`, `ui/multi_cursor.py`, `ui/gutter.py`, `ui/tabs.py` | Verified | unit: `test_editor_*` (folding, minimap, multi-cursor, lines, zoom, search), `test_tab_commands`; visual | `multi_cursor.py` and `gutter.py` are tested only through the editor |
| Syntax highlighting | `ui/highlighter.py` | Under-tested | visual only | No format test (known issue) |
| Code intelligence | `core/symbols.py`, `ui/code_intel.py` | Verified | unit: `test_code_intel` | Own index, not clangd/LSP |
| Design system and shared components | `ui/design.py`, `ui/themes.py`, `ui/widgets.py`, `ui/layouts.py`, `ui/icons.py`, `ui/transient.py`, `ui/message.py`, `ui/showcase.py` | Verified | unit: `test_ui_*`, `test_component_states`, `test_design_compliance`; `scripts/check_ui_contracts.py` | — |
| Commands, keymap, Preferences | `ui/actions.py`, `ui/preferences.py`, `core/settings.py` | Verified | unit: `test_settings` | — |
| Help Center and docs site | `ui/help.py`, `docs_site.py`, `mkdocs.yml` | Verified | unit: `test_docs_site`, `test_docs_controls`, `test_render_stability`; `scripts/verify_help.py` | Intermittent WebEngine issues under load (known issues) |
| Start page, About, main window | `ui/start_page.py`, `ui/about.py`, `ui/main_window.py` | Verified | unit through `test_ui`, `test_ui_identity`, `test_render_stability`; visual | Start page scrolls sideways below about 900 px |
| Target capabilities dialog | `ui/capabilities.py` | Under-tested | used by **Project › Target Capabilities**; no direct test | Add a test |
| CLI | `cli.py` | Verified | unit: `test_cli` | — |
| Debian package | `packaging/`, `scripts/build-deb.sh`, `scripts/test-deb.sh` | Under-tested | earlier `test-deb.sh debian:13` runs | Not re-run since the folding, minimap, multi-cursor and disassembly work |
| Continuous integration | `.github/workflows/ci.yml` | Requires investigation | workflow file exists | No run observed from this machine |
| Task queue | `.forgem/development/tasks.json`, `scripts/task_queue.py` | Verified | unit: `test_task_queue` | — |

## Missing subsystems

Required by the product direction and absent from the code. Each has a task in the queue; none is
claimed anywhere in the user documentation.

| Subsystem | Task |
|---|---|
| Unified event and trace infrastructure | EVT-01 |
| Renode monitor, RESC/REPL editing, execution tracing, snapshots | REN-04, REN-05, REN-08 |
| QEMU QMP client, machine discovery, monitor, tracing | QEMU-01 |
| Waveform files (VCD/FST), protocol decoders, virtual instruments | see queue |
| RTOS trace studio (event-based, not sampled) | see queue |
| Verification studio (test runners, coverage, Robot Framework) | see queue |
| HDL co-simulation, electronics, network lab, extension SDK | see queue |
| Renode control ports reachable from the network (Renode has no bind option). Resolved 2026-12-02 where unprivileged network namespaces are allowed: Renode runs in a private namespace with its ports relayed to 127.0.0.1; elsewhere the ports are disclosed | SEC-02 |

## Technical debt

| Item | Where | Why it matters | Proposed action |
|---|---|---|---|
| Very large modules | `ui/editor.py` (2,543 lines), `ui/main_window.py` (1,984), `ui/debug_views.py` (1,795), `ui/analyzer.py` (1,310) | Harder review; unrelated changes collide | Split along existing seams (editor search bar, debug view per panel) when next touched |
| UI debug session outside the session state machine | `ui/debug_session.py` runs the engine with `QProcess` and keeps its own states (starting, running, stopped, ended) | Two lifecycle vocabularies for the same simulator; the CLI path uses `SessionState` | Drive `SessionState` from the Qt side (ENG-02 follow-up). Process-group stop, port reservation and work-folder cleanup are already shared |
| Same module name, two meanings | `core/diagnostics.py` (compiler output) and `ui/diagnostics.py` (tool versions) | Confusing imports and search results | Rename the UI one to `tool_versions.py` |
| Legacy report files | `docs/CAPABILITIES.md`, `docs/GUIDE.md`, `docs/PRODUCT_*.md`, `docs/UI_*.md`, `docs/TEST_RESULTS.md` | Excluded from the site and partly superseded by `docs/development/` | Move under `docs/releases/` as history, or delete after review |
| Integration-only coverage | `ui/multi_cursor.py`, `ui/gutter.py`, `ui/start_page.py`, `ui/capabilities.py` | A refactor of the host widget can hide a regression | Add focused tests |
| ~~Unpinned Renode download~~ | `core/simulator.py` | Resolved 2026-12-02: `RENODE_SHA256` pins each release; a mismatching archive is refused before unpacking | Pin the next release when `RENODE_VERSION` moves |

Fixed during this audit: the `core/simulator.py` docstring still described a QEMU-only simulator.

## Duplicates and placeholders

- **Duplicated logic:** none found. `core/tools.py` builds on `core/toolchain.py` (discovery) instead of
  repeating it, and all editors share `ui/gutter.py` lane metrics.
- **Placeholders:** none that pose as features. The only `NotImplementedError` is the abstract
  `LiveMemory._read_words`. The Registers panel shows the core register names with `—` until the first
  stop; lazy tree items in the Variables panel use a child placeholder to show an expand arrow.
  Remaining "placeholder" hits are input hint texts.
