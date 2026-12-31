# Product capability matrix

Last reviewed: December 11, 2026, CMD-01 command catalog (previously Phase 02B implementation `5e0e7be`).
Historical acceptance retains its original revision and platform scope.
This is the single place that says what ForgeM really does today. Update it in the same change that
adds, removes or re-verifies a feature. A feature is not "Implemented and verified" because a menu
item, dialog or backend class exists: the whole user workflow must have been exercised.

## Statuses

| Status | Meaning |
|---|---|
| **Verified** | Implemented and verified: automated tests on the production component *and* inspected in the running application |
| **Under-verified** | Implemented, but one of those two kinds of evidence is missing |
| **Partial** | Part of the workflow exists; the gap is named |
| **Visually incomplete** | Works, but does not yet meet the [UI quality standard](ui-quality-standard.md) |
| **Functionally incomplete** | Looks finished, but an expected behaviour is missing |
| **Missing** | Not implemented |
| **Hardware-dependent** | Implemented, but only a physical probe and board can verify it; none is connected here |
| **Blocked** | Cannot progress without an external change |
| **Planned** | Scheduled in the [roadmap](roadmap.md); not started |

Evidence kinds are kept apart: **sim** = real GDB against Renode or QEMU, **gdb** = real GDB without a
target, **unit** = automated test of production code, **visual** = capture under `shots/` reviewed by a
person. Nothing here was run against physical hardware.

## Editor and workspace

| Feature | Status | Access | Evidence | Limits / next action |
|---|---|---|---|---|
| Syntax highlighting (C, C++, assembly) | Under-verified | Editor | visual only | Add a `CodeHighlighter` format test |
| Editor zoom (Ctrl+=/−/0, Ctrl+wheel) | Verified | View menu | unit `test_editor_zoom.py`, visual | — |
| Stable tab geometry, independent close hover, cleanup and ownership after moving tabs | Verified | Tab strip | unit `test_tab_commands.py`, `test_ui_precision.py`, `test_ui_production.py`; dark/light `capture_ui.py tab-lifecycle` | No orphan × after closing every file; moved modified marker stays with its file |
| Tab context menu (close others/left/right/saved, reopen, copy path, reveal) | Verified | Right-click tab | unit `test_tab_commands.py` | — |
| Unified gutter (breakpoint lane, numbers, shared width) | Verified | Editor | unit `test_gutter_graphs.py`, visual | — |
| Duplicate / move / delete line, indent, bracket jump | Verified | Edit menu | unit `test_editor_lines.py` | — |
| Toggle comment (`//`, `@` in assembly) | Verified | Ctrl+/ | unit `test_editor_lines.py::test_toggle_comment_*` | — |
| Word wrap, show whitespace | Verified | View menu, Preferences › Editor | unit `test_editor_lines.py`, `test_settings.py` | — |
| Completion, hover info, Go to Definition, back/forward | Under-verified | Ctrl+Space, F12, Alt+←/→ | unit `test_code_intel.py` | ForgeM's own statement scanner (`core/symbols.py`), not a compiler front end or language server |
| Code folding | Verified | Gutter lane, Edit ▸ Folding, context menu | unit and widget `test_editor_folding.py`, visual | Folds are not saved across reopen |
| Minimap | Verified | View ▸ Minimap, Preferences › Editor | widget `test_editor_minimap.py`, visual | Hides below about 48 code columns |
| Multi-cursor editing | Verified | Edit ▸ Multiple Cursors, Alt+click | widget `test_editor_multicursor.py`, visual | Some desktops reserve Alt+click or Ctrl+Alt+Up/Down; alternates provided. No column (box) selection |
| File and folder icon theme | Verified | Explorer, tabs | unit `test_filetypes.py`, visual | — |
| Workspace persistence, Reset Layout to Default | Verified | View menu | unit `test_ui_production.py` | — |
| Per-project workspace state: versioned `session.json`, atomic confined writes, corrupt-file preservation, missing-file and artifact diagnostics | Verified | Automatic on project open/close; `forgem session PROJECT [--json]` | unit `test_workspace.py` (real files, schema 0 migration, newer schema left alone, symlink refusal, interrupted write), widget `test_workspace_ui.py`, visual (dark and light Output, `.forgem/development/evidence/core-02/`); hosted run `48896889658` on Linux, macOS and Windows; ADR 0009 | M3.2 moves workspace state and restored source reads to a worker. Hosted evidence for M3.2 is pending. |
| Engineering session records, assertions and the Session Records view | Verified (Linux engines; POSIX recording) | `forgem simulate --record`, `forgem check --simulate --record`, `forgem records list|show|check|pin|unpin|delete|finalize`; Tools › Session Records, Tools › Check Project in Simulator | ADR 0011, `test_records.py`, `test_recording_config.py`, `test_real_records.py`, `test_assertions.py`, `test_records_view.py`, `test_real_golden.py`; local Linux evidence in `.forgem/development/evidence/m3-5/`; acceptance map `.forgem/development/evidence/m3-6/README.md` | Windows fails closed. UART, trace and `fault.none` assertions are evaluated again offline from the saved files. GDB stop locations are always kept, values only when allowed. QEMU staging has a hard ceiling; Renode keeps a polled guard. VS-01 VERIFIED on hosted run `49251023736` at `e193931` (all eight jobs, golden tests in the pinned Ubuntu engine job). Native Windows and macOS engines and physical hardware are not verified. |
| Start page, recent projects with remove (×) | Verified | Start page | unit `test_examples_ui.py` (real click) | — |
| Start page workflow launcher with tool readiness | Verified | Start page | unit + widget `test_workflows.py`, visual | Checks executables are present, not versions; recent sessions/captures/traces wait for those studios |

## Search

| Feature | Status | Access | Evidence | Limits / next action |
|---|---|---|---|---|
| Find / Replace in editor (case, word, regex, selection, capture groups) | Verified | Ctrl+F, Ctrl+H | unit `test_editor_search.py`, visual | — |
| Find in Files with include/exclude, cancellation | Verified | Ctrl+Shift+F | unit `test_project_search.py`, visual | — |
| Replace in Files with preview, selection, unsaved-buffer protection | Verified | Ctrl+Shift+H | unit `test_project_search.py`, visual | Undo across files is a recovery copy under `.forgem/backups`, not one undo step |

## Build, flash and projects

| Feature | Status | Access | Evidence | Limits / next action |
|---|---|---|---|---|
| Build / Rebuild / Clean with GCC | Verified | Build menu, F7 | unit `test_build.py`; real `test_real_toolchain.py` | — |
| µVision `.uvprojx` import, Makefile export | Verified | File › Import .uvprojx…, Project › Generate Makefile… | unit `test_uvprojx.py`, `test_cli.py` | — |
| CMSIS-Pack install and device selection | Verified | Tools › Device Packs… | unit `test_devices_packs.py`, `test_rte_packs.py` | Network required for new packs |
| Per-device support levels (known, build, debug, simulation) and custom board packages | Verified | File › New Project (Board and Support rows); `forgem devices [--json]`, `forgem boards [--json] [--install FILE]`, `forgem new --board NAME` | `test_device_support.py` and `test_boards.py` on Linux, macOS and Windows (run `48904745194`), New Project captures in both themes and a real Arm GCC build and QEMU run on Linux (`.forgem/development/evidence/dev-01/`); ADR 0010 | Debug levels describe recorded settings. Physical probe support requires a board and probe. M3.2 loads the catalog off-thread. Hosted evidence for M3.2 is pending. |
| Firmware memory analysis (ELF sections, symbols) | Verified | Build › Firmware Memory Analysis… (Ctrl+Alt+M) | unit `test_product_foundation.py`, visual | — |
| Flash programming (OpenOCD, pyOCD) | Hardware-dependent | Build › Download | unit `test_flasher.py` (command lines only) | Needs a probe and board |
| CMake / Ninja projects | Missing | — | Tool Manager lists them as "not integrated" | — |
| Workspace trust (asks before project-supplied code runs) | Verified | Build, Download, Debug, Check projects | unit + widget `test_trust.py` | Findings list must follow new tools and options; Renode's network ports are handled separately: private network namespace, SEC-02 |

## Debugging

| Feature | Status | Access | Evidence | Limits / next action |
|---|---|---|---|---|
| Simulator debug session (Renode, QEMU) | Verified | Debug › Start in Simulator (Ctrl+Shift+F5) | sim `test_real_simulation.py` (incl. process and work-folder cleanup) | Only the modelled machines |
| Simulation engine adapters (capabilities, selection, session lifecycle) | Partial | `forgem engines`, `forgem simulate --engine renode\|qemu`; automatic in the IDE | Independent typed catalogs: `test_capability_contracts.py`, `test_capability_ui_cli.py`; real-engine/session tests; ADRs 0005–0007 | Phase 02C passed hosted run `48669715436` on `5441643`. All 29 portable debugger lifecycle cases passed natively on Windows, macOS and Linux in run `48675407640` on `349fb47`. Sampler stop and abrupt owner-death supervision passed run `48685056768` on `5fb9320`. Real engine verification is local Linux. Session artifacts belong to CORE-02. |
| Hardware debug session (OpenOCD, pyOCD) | Hardware-dependent | Debug › Start | unit `test_gdb_controller.py`; lifecycle with a fake server `test_debug_lifecycle.py` | Needs a probe |
| Attach to an external GDB server | Partial | Project Options › Debug › GDB server: Attach; then Debug › Start | `test_external_attach.py` with a portable test server (run `48695776940` on `3f4d406`), and a real external QEMU attached twice. M4.1 follow-up corrects premature pause before connection/breakpoint/frame acknowledgement; before/after evidence in `.forgem/development/evidence/m4-1/attach-regression/`; full hosted run `52772176040` passed on `38f7e94`, including real QEMU on Ubuntu | Loopback hosts only; never starts, stops or signals the server; reset only for the OpenOCD and pyOCD dialects; no live sampling while attached; physical OpenOCD/pyOCD/J-Link attach unverified (no probe) |
| Debug panel MI capability enforcement | Verified for `9241c54` | Debug panels, editor hover, RTOS inspection and Breakpoints | All 15 `test_mi_catalog.py` cases ran on every OS/Python job in run `48701688000`. Local debugger regression suites include real engines. Both Cobalt themes were inspected. | The expert Debug Console sends raw commands. Hardware-specific MI effects require separate verification. |
| Run / halt / step / run to cursor | Verified | Debug toolbar | sim `test_real_simulation.py`, unit `test_breakpoints.py` | — |
| Arguments, Locals, Autos, Watch, Globals & Statics | Verified | Variables panel | sim + unit `test_debugger_variables.py`, `test_context_variables.py` | — |
| Call stack with frame selection | Verified | Call Stack panel | unit `test_debugger_variables.py`, `test_gdb_controller.py` | — |
| Breakpoints: line, function, temporary, conditional, ignore count, enable/disable, persistence | Verified | Gutter, Breakpoints panel | sim `test_breakpoints_real.py`, unit `test_breakpoints.py` | — |
| Watchpoints (write / read / access) | Verified in simulator | Breakpoints panel | sim `test_breakpoints_real.py` | Hardware comparator limits are hardware-dependent |
| Hardware breakpoints | Hardware-dependent | Breakpoints panel | unit `test_breakpoints.py` | Resource exhaustion only seen on a real core |
| Registers, peripherals (CMSIS-SVD), memory view | Verified | Debug panels | unit `test_svd.py`, `test_debugger_variables.py`, visual | M3.2 parses SVD files off-thread and discards a result if the selected SVD changes. Hosted evidence for M3.2 is pending. |
| Disassembly view | Verified | View ▸ Disassembly, Debug ▸ Step Into/Over Instruction | real GDB 16 + QEMU `test_disassembly.py`, widget, visual | Simulator only (no hardware run); literal pools decode as instructions; no breakpoints set from the listing; no default shortcuts for instruction steps |
| SWO / ITM / ETM trace | Planned | — | [roadmap](roadmap.md) | Needs trace-capable probe |

## Visualization and RTOS

| Feature | Status | Access | Evidence | Limits / next action |
|---|---|---|---|---|
| Logic Analyzer (sampled variables, Pause View, export) | Verified (prior checkpoint) | Debug › Logic Analyzer (Ctrl+Shift+L) | unit `test_live.py`, `test_gutter_graphs.py`, `test_live_stop.py` (non-blocking stop, restart, GUI responsiveness), visual; sim: live memory read and reconnect through real QEMU QMP (`test_live_memory_through_real_qemu_qmp`); M4.2 adds read windows, loss accounting and Observations v1 export (hosted run `52993793697`) | Sampled, not traced: short pulses can be missed; Stop no longer blocks the GUI thread |
| FreeRTOS task inspector | Verified | Debug › RTOS Tasks | sim `test_real_simulation.py::test_gui_debug_session_in_simulator_with_rtos_view`, unit `test_freertos_reader.py` | FreeRTOS only |
| RTOS live graphs | Verified (prior checkpoint) | Debug › RTOS Live Graphs | unit `test_gutter_graphs.py`, `test_live.py`, visual; M4.2 retained-window correction passed hosted run `52993793697` | Sampled observations, not a scheduling trace |
| Unified event producers and read-only artifact import | Partial (M4.2 accepted; EVT-01 continues) | Developer API; Observations v1 export in Logic Analyzer | `test_event_producers.py`, `test_sampler_acceptance_ui.py`, real-engine producer tests; `.forgem/development/evidence/m4-2/acceptance/README.md` | Shared accounted retention budget and separate subscriber bounds; no persistent index, shared query CLI or unified timeline. POSIX confined artifact reads only; no hardware or native Windows/macOS engines claimed |

## Preferences, tools and help

| Feature | Status | Access | Evidence | Limits / next action |
|---|---|---|---|---|
| Preferences Center: categories, search, Apply/OK/Cancel, reset, validation, restart notice | Verified | Tools › Preferences (Ctrl+,) | unit `test_settings.py`, visual `prefs-*` | — |
| Keymap editor: search by name or key, conflicts, reset, import/export | Verified | Preferences › Keyboard Shortcuts | unit `test_settings.py::test_keymap_*` | — |
| Tool registry, discovery, run-to-verify, ownership | Verified | Tools › Tool Manager | unit `test_tool_manager.py`, visual | Install-method PATH lookups run on the detection worker (CORE-02, hosted run `48896889658`) |
| Command catalog: each palette command shows and matches its command line | Verified | Ctrl+Shift+P | unit `test_commands.py` (production registry and palette, no list shift), visual (dark and light palette) | Commands cannot yet be run by ID from scripts (EXT-01) |
| Installation report (`forgem doctor`) | Verified | `forgem doctor [--json] [--check] [--redact]` | unit `test_health_integration.py` (same policy and exit codes 0/3/4 as `toolchain`), real tools on local Linux (`.forgem/development/evidence/cmd-01/`) | Reports what is installed; it starts no engine, probe or build |
| Install missing tools through APT (`pkexec`) | Under-verified | Tool Manager | unit (plan, command validation, error paths) | Never run end-to-end against a real `pkexec` prompt |
| Managed simulator downloads | Partially verified | Simulator Manager, `forgem tools install` | `test_simulator.py`, `test_renode_lifecycle.py` and a real Renode archive retry on Linux | Renode and QEMU archives are checked against repository-pinned SHA-256 values. Managed downloads are Linux x86-64 only. |
| Renode concurrent runs and crash records | Verified on Linux | CLI simulation and project checks | Hosted `49220944541` on `03fbf82`, pinned Renode 1.17.1 and `test_real_renode_lifecycle.py` | Two concurrent recorded checks, signal-based crash reporting and temporary-directory containment for supported path lengths passed. Native Renode runs on Windows and macOS remain unverified. |
| Renode execution trace and named peripheral logs | Verified | `forgem simulate` and `forgem records show --json` | `test_real_renode_capture.py`, `test_renode_capture.py`; hosted run `49235000396` (pinned Ubuntu engines, portable tests on Linux, macOS and Windows) | Opt-in on Renode 1.17.1 only, verified on Linux. Raw instruction order and peripheral virtual time remain separate. The trace reader is test-only. Recording fails closed on Windows. |
| Documentation Center (offline MkDocs site, search, context Help) | Verified | Help menu, F1 | unit `test_docs_site.py`, `test_docs_controls.py`; `verify_help.py` | — |
| Debian package | Under-verified | `.deb` | `test-deb.sh` on Debian 13 and Ubuntu 26.04 for the previous build | Rebuild and retest for this change |
| CI (Ubuntu, macOS, Windows) | Verified for `80557e3` | GitHub Actions | Run `48873547777` passed all seven jobs. Ubuntu: 1,333 passed/51 skipped; macOS: 1,326/58; Windows: 1,280/104 per Python 3.10/3.12; offline docs/WebEngine: 12 passed | Hosted runners lack the real engines/toolchain. The 29 lifecycle cases, owner-death (including version probes), asynchronous discovery and CMD-01 catalog tests run natively on Windows and macOS. ENG-01 and CMD-01 are VERIFIED. |

## Settings inventory

Every row below is read by the application; `test_settings.py::test_every_preference_is_read_by_the_application`
fails if one is not. Settings that only make sense per project (target, optimisation, defines, probe,
linker script) live in **Project › Options**, not here.

| Category | Settings | Applied |
|---|---|---|
| General | Reopen last project | Next start |
| Appearance | Theme, interface size, editor font, font size, editor zoom | Immediately; interface size after restart |
| Editor | Tab width, spaces/tabs, auto-indent, wrap, whitespace, current line, indent guides, brackets, cursor width, completion and its delay, hover info, line endings, trim trailing spaces, final newline | Immediately |
| Keyboard Shortcuts | Every registered command | Immediately |
| Build | Save before build, parallel jobs | Next build |
| Toolchains | Toolchain folder, prefix, GDB, OpenOCD, OpenOCD scripts, pyOCD | Next build or session |
| Debugger | Values on hover while halted | Immediately |
| Simulation | Renode, QEMU paths | Next session |
| Devices and Packs | Pack index URL | Next refresh |

Deliberately **not** preferences: Logic Analyzer sample rate and time window (per session, in the panel),
gutter lane widths (design tokens), and internal timeouts with no user-visible meaning.
