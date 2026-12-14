# UI module registry and adoption audit

This inventory covers every Python module under `forgem/ui/` on November 30, 2026.
It is a source and component audit, accompanied by focused production renders and
interaction tests. It does **not** imply that every dialog/state/platform was
visually tested in this pass.

## Adoption matrix

**Compliant** means the module uses the shared architecture, with any deliberate
geometry exception reviewed in `tests/fixtures/ui-contract-exceptions.json`.
**Partial** identifies a real workflow limitation, not permission to bypass tokens.
**Support** modules contain no independent widget surface.

| Modules | Purpose and primary components | Adoption / state ownership | Keyboard / Help | Evidence and limits |
|---|---|---|---|---|
| `design.py`, `themes.py` | Tokens, font metrics, palette, QProxyStyle and generated QSS | Compliant; sole definition of appearance | Focus and disabled states in shared theme | UI design, redesign and precision suites; real dark/light captures |
| `widgets.py`, `layouts.py` | Buttons, fields, item views, empty states, popup delegates, wrapping controls | Compliant; `SPACE`, `control_metrics`, `ControlFlowLayout` | Accessible names, Qt keyboard focus | Production/dropdown/precision suites; reviewed popup QSS exceptions |
| `icons.py`, `filetypes.py` | Lucide actions and original file/folder icons | Compliant; startup icon palette now also derives from design tokens | QAction tips and file descriptions | File-type, identity and icon tests; fixed branding assets are deliberate |
| `tabs.py`, `gutter.py` | Stable tab slots, close controls, independent gutter lanes including folding | Compliant; deterministic slot and lane geometry | Tab shortcuts; lane tooltips/context menus | Tab transient-geometry and new gutter event tests |
| `editor_folding.py` | Fold regions and per-editor fold state | Compliant; draws nothing itself, markers come from the shared gutter | Fold/Unfold/Fold All/Unfold All; Editor Help | `test_editor_folding.py` |
| `multi_cursor.py` | Extra carets: typing, deleting, movement, clipboard, word-level undo | Compliant; palette caret/selection colours, caret width from Preferences | Edit ▸ Multiple Cursors; Alt+click; Editor Help | `test_editor_multicursor.py` |
| `disassembly_view.py` | Function disassembly with source lines, PC / return-address marker, instruction steps | Compliant; `flat_tree`, `icon_button`, `control_group`, `EmptyState`, theme exec-line colour | View ▸ Disassembly; Debug menu; Debugging Help | `test_disassembly.py` (real GDB + QEMU) |
| `minimap.py` | File miniature, viewport slider, breakpoint/diagnostic/execution marks | Compliant; `SIZE["minimap_w"]`, theme colours, hides in narrow editors | View ▸ Minimap; click, drag and wheel; Editor Help | `test_editor_minimap.py` |
| `editor.py` | Source editor, shared gutter capacity, integrated Find/Replace | Compliant; editor preferences and shared breakpoint owner | Editor/search/zoom commands; Editor Help | Editor search/line/zoom suites; short and 1205-line activation sequences |
| `search_panel.py` | Project search, preview and safe replacement | Compliant; worker generation, shared option buttons and flat trees | Search shortcuts; Find and Replace route | Project-search and replacement suites; no cross-file transactional undo |
| `code_intel.py`, `highlighter.py` | Indexing, completion popup, syntax | Partial; shared popup lifecycle and semantic syntax palette | F12, Ctrl+Space; Editor guide | Code-intelligence tests; lightweight parser is not a full C++ language server |
| `main_window.py` | Workspace, menus, commands and docks | Compliant; action registry, project/debug state and breakpoint manager | All registered commands; contextual Help | Foundation, workspace, shortcut tests; new Debug menu and panel renders |
| `actions.py`, `capabilities.py` | Stable command metadata, command search, honest capability presentation | Compliant; shared QAction instances and contextual capability snapshots; information dialog never plans or probes | Ctrl+Shift+P, shortcut editor, capability Help; unavailable action reasons | Foundation, shortcut-conflict and `test_capability_ui_cli.py` tests; long capability explanations remain elided with full tooltips |
| `project_tree.py`, `file_dialogs.py` | Projects, file/folder actions, New File | Compliant; shared file icons, fields and dialog contracts | Context actions, validation, labels | Project-files tests and previous real file/tree captures |
| `dialogs.py` | New project/file, project options, device and pack dialogs | Compliant; form/button helpers, token spacing, background workers | Qt focus order and contextual field tips | UI production, pack suites; OS-owned file picker is delegated |
| `preferences.py` | Preferences Center: searchable categories, `PrefRow`s, keymap editor page, restart banner | Compliant; every row declared once in `CATEGORIES`, pending changes owned by the dialog until Apply | Ctrl+, ; search box; per-category Help | `test_settings.py`; `prefs-*` captures in both themes |
| `tool_manager.py` | Tool Manager and Simulator Manager rows over `core/tools.py` | Compliant; one state-derived primary action plus More, `StatusChip`, progress only while busy | Row actions are buttons; Tools guide Help | `test_tool_manager.py`; `tools`/`simulators` captures; real `pkexec` install not exercised |
| `records_view.py` | Tools › Session Records: record list, reopened record detail and this computer's Recording Settings (ADR 0011) | Compliant; `StatusChip` per fact (state, run outcome, verdict, integrity, truncation, pinned), `EmptyState`, `flat_tree` with `SectionRowDelegate`, `WrapLabel`, `message.confirm`; listing, hashing, offline evaluation and every action run on `LatestLoad` workers and older answers are dropped | Check Again/Pin/Finalize…/Delete… buttons, destructive delete defaults to Cancel; Session records guide Help | `test_records_view.py` on real record folders, including a held slow review that keeps the event loop ticking; dark/light captures in M3.5 evidence |
| `about.py`, `diagnostics.py` | Product/legal information and asynchronous tool diagnostics | Compliant; token margins, shared dialog preparation | Copy diagnostics, tabs, Close | Rendering stability and diagnostics tests; dark/light About captures |
| `help.py` | Isolated offline WebEngine Help | Compliant; retained reader, themed loading surface, stable route IDs | History, global search, page find and zoom | Help DOM verifier and rendering-stability tests; X11/Xvfb only |
| `analyzer.py`, `analyzer_state.py`, `rtos_graph_state.py` | Waveform and sampled FreeRTOS graphs | Compliant; pure state derivation, shared controls, wrapping toolbar | Help, time window, clear/export actions | Analyzer/graph state tests and real simulator captures; sampled observations are not a scheduling trace |
| `debug_views.py`, `register_bits.py` | Variables, Autos, frame stack, registers, memory, peripherals and RTOS tasks | Partial; shared flat rows, fields, token margins and per-view generations | Copy/Watch/plot/memory actions, contextual Help | Real GDB variables test and existing inspector suites; no global cross-view request deduplication |
| `breakpoint_manager.py`, `breakpoint_panel.py` | Single logical breakpoint owner, panel, properties and context actions | Compliant; acknowledged MI operations, rollback, session generations | F9, Ctrl+F9, Ctrl+F10; Breakpoints guide | Pure, Qt and real GCC/GDB/QEMU tests; probe resource limits unverified |
| `firmware_analysis.py` | ELF sections, region allocation and symbol sizes | Compliant; shared trees, measured technical text and token margins | Filtering, export, analysis Help | ELF/foundation suites and real firmware analysis captures; static allocation only |
| `panels.py` | Build output, logs and debug console | Compliant; token padding and coherent vertical surfaces | Console submission, diagnostic navigation | Build/UI tests; existing log recoloring retained |
| `message.py` | Semantic notices and unsaved-change protection | Compliant; shared dialog/field geometry | Safe defaults, Escape and Save/Cancel | Unsaved and rendering tests; measured wrapping widths are explicit exceptions |
| `start_page.py` | Projects, system tools, recent project removal | Compliant; token spacing and shared theme | Keyboard-reachable cards and removal, full-path tips | Recent-project/file tests; no user recent entries modified by QA |
| `transient.py`, `tips.py` | Dismissal, hover cards and contextual tooltips | Compliant; owner/generation lifecycle and token padding | Escape, context invalidation | Transient/production suites; no tooltip suppression workaround |
| `showcase.py` | Developer-only real component gallery | Compliant with explicit specimen exceptions | Real widget keyboard behavior | Deliberately constrained widths test long-text behavior; never loaded in normal workspace |
| `health_model.py` | Qt adapter over the shared tool-health service (`core/health.py`) for the Tool Manager, Diagnostics and debug start | Support; no widgets, results delivered through a queued signal under a lock, nothing emitted after `close()` | Tool Manager Detect Again; Tools guide Help | `test_health_integration.py` (event-loop gap, no emission after close, stale-path drop); Windows probe path not natively verified |
| `app.py`, `debug_session.py` | Startup, backend transport and session lifecycle | Support; no independent component styling | CLI and debug actions | CLI, mock transport and real simulation tests |
| `__init__.py` | Package marker | Support | — | No widgets |

Documentation navigation also uses `forgem/docs_site.py` for semantic icon mapping;
the MkDocs hook bundles the same local Lucide family for cards, navigation and
search results.

## Defects and architectural causes

| Component | Reproduction / actual behavior | Cause | Correction | Verification |
|---|---|---|---|---|
| Source gutter | Switch a small file and one requiring four digits; source starts at different x coordinates | Each editor independently calculated digits and shared marker space | Fixed breakpoint, execution and diagnostic lanes; shared nonshrinking digit capacity | Event recorder checks Move, Resize, Show and Paint through repeated activation |
| RTOS Live Graphs | Open a narrow inspector; controls crowd edges and Reset is ambiguous | Local toolbar margins and ad hoc button state | Inset wrapping groups, `StateButton`, pure graph state, Clear History | Production widths 320/420/800; simulator state sequence |
| RTOS Help | Click Help beside the Window selector | `self.window` combo shadows `QWidget.window()` | Resolve owner through `QWidget.window(self)` | Real button click invokes `freertos` route |
| Search option control | Construct an editor or project search panel | New helper referenced an undefined token import and nonexistent metrics key | Shared token import and actual `control_h` | Focused editor/foundation suites and full regression |
| Temporary breakpoint | Configure before starting the debugger; it disappears before insertion | Session attach reused teardown that discards old-session temporary requests | Preserve newly configured temporary intentions during attach; discard at session end | Unit and real GDB temporary-main test |
| Run to Cursor | GDB returns a pending location; target nevertheless continues | Insertion success was mistaken for successful resolution | Require acknowledged resolved installation; clean up failed request | Pending-GDB regression and real QEMU run |
| Breakpoint actions | Remove/disable in the panel; cursor actions keep old availability | Separate action-state refresh paths | Manager changes refresh editor action state; one `can_run_to` capability | Shared owner/panel tests |
| General spacing | Inspect About, output, variables and start page | Positive spacing literals bypassed semantic tokens | Migrate production spacing to `SPACE`; retain reviewed structural zero/divider geometry | Architecture guard and existing layout suites |
| Icon initialization | Use icons before applying a theme | Separate legacy fallback palette in icons module | Derive initial and active icon palettes from the design system | Icon/theme suites; no independent hex palette |

## Ongoing enforcement

Run `python scripts/check_ui_contracts.py`. It scans all UI Python files, including
new subdirectories, for local stylesheets, literal spacing, literal colors and fixed
dimensions. An exact expression/count may be exempted with a concrete reason.
Removed patterns leave stale exceptions and fail the check. A new module must be
added to this inventory. The check is also a regression test.

This is a review aid, not proof of visual quality: custom painters, minimum sizes,
state correctness and resource loading still need tests and real renders.

## Breakpoint architecture

`debug/breakpoints.py` defines serializable intentions and MI command construction.
`ui/breakpoint_manager.py` owns them alongside separate transient installations.
The editor, panel, properties dialog and commands all consume that owner.
Session setup installs saved intentions before running to main.

Mutations serialize while halted; running-target edits queue until the next stop.
Forward updates have reverse operations. A failure restores the previous intention
and reports rollback errors. Session generations reject late replies. A source
edit while an image is loaded marks affected locations **source changed**, requiring
a rebuild/restart instead of silently installing against stale code.

Multi-location information and actual GDB hit counters are retained. Hardware
execution and read/write/access watchpoints are explicit requests to the active
backend. The application neither guesses comparator counts nor substitutes an
unsupported kind silently. Automatic rename/content anchoring, batch transaction
rollback and physical probe verification remain limitations.
