# ForgeM production-readiness queue

This is the tracked acceptance queue for the ForgeM premium-product,
brand-identity, editor-experience and production-readiness programme. It is
the single checklist used to ensure no requested outcome is silently omitted.

## Active work and handoff rules

Current ENG-01 and USER-08 acceptance is tracked in `.forgem/development/tasks.json`,
the generated roadmap and `CURRENT_HANDOFF.md`. The dated rows below are historical
acceptance records. Phase 02B passed on `5e0e7be` in run `47234565722`. The later
portable fixture milestone ran all 29 lifecycle cases natively on both Windows
interpreters, macOS and Linux in run `48675407640`. ENG-01 is VERIFIED on `7945fe5`
in run `48764656408`.
CMD-01 is VERIFIED on `80557e3` in run `48873547777`.
CORE-02 is VERIFIED on `b89b7b2` in run `48896889658`.
DEV-01 is VERIFIED on `60b3d1f` in run `48904745194`.
Hosted records identify the SHA tested by each workflow; evidence-only commits
are separate.

M4.1 accepted on `c9b9971` (run `52757385220`, 8/8). Evidence commit run
`52761580185` (7/8) revealed a real attach synchronization defect; the
investigation and correction evidence is in
`.forgem/development/evidence/m4-1/attach-regression/`. Correction `38f7e94`
passed all eight jobs in run `52772176040` after a macOS runner-capacity retry.
The affected ENG-01, ENG-02, REN-07 and USER-08 bindings are CURRENT again.

Last reviewed: **2026-12-03**. Older acceptance rows retain their original dates.
This queue is an acceptance register, not a
claim that the entire programme has been completed. Earlier rows are superseded by
the dated reconciliation sections further down; read those before treating an
original "Open" status as unimplemented.

## README and hosted CI — started 2026-12-02

| ID | Result | Evidence / remaining check |
|---|---|---|
| USER-07 | Verified: README now shows the current debugger, light theme, workflow launcher, Tool Manager and Preferences | Six fresh captures and provenance in `docs/screenshots/current/`; real Renode observations, no mock values |
| USER-08 | Verified: hosted run 46933971980 on `f9c95f1` passed all 7 jobs (2 December 2026; earlier green run 46860065323 on `2db0b1e` is history, and the runs between failed on causes fixed in Phase 01, see `CURRENT_HANDOFF.md`) | Two Windows-only causes fixed: separator-sensitive tool ownership (product) and a `/`-only path assertion in the trust test (test). No tests or matrix entries disabled; hosted runners skip real-engine tests (no Renode/QEMU/Arm GCC) |

## Tab lifecycle and workspace trust — checked 2026-12-02

| ID | Result | Evidence / remaining check |
|---|---|---|
| USER-06 | Closing files leaves no orphan ×; moving tabs keeps the modified marker and close control with their original file | `test_ui_production.py` reproduces both move directions; `capture_ui.py … tab-lifecycle` drives the real IDE through opening, moving a modified tab and closing every file in dark and light themes |
| SEC-01 | Known project execution settings and probe scripts require trust before GUI execution; CLI builds, flashing and checks warn | 31 `test_trust.py` cases, including raw optimization arguments and changes to separate linker paths; Xvfb-rendered trust dialog in both themes |
| SEC-02 | Verified where unprivileged network namespaces are allowed: Renode runs in a private network namespace and its GDB/Monitor ports are relayed to 127.0.0.1 (`forgem/engines/isolate.py`) | Real Renode 1.17.1: ports listen on 127.0.0.1 only, refused from LAN and Docker addresses, GDB and Monitor work through the relay, live GUI debug session sampled 199 values; wrapper SIGKILL takes Renode with it. Restricted systems fall back to the named-port warning (unit-tested, not run on such a system) |
| QA | Full suite: 940 passed. Final affected suites: 116 passed. Help: 404 checks, no failures | The full run began before four additional trust regression cases were added; the final affected run includes all four and the final checker/trust changes. Strict documentation build, UI contracts and queue validation pass |

Screenshots, lifecycle observations, commands and scope limitations:
`docs/screenshots/tab-lifecycle-2026-12-02/verification.md`.
Installed packages, physical hardware, Wayland and real high-DPI displays were not rechecked.

## Documentation and distribution acceptance — closed 2026-11-30

Evidence files are in `docs/test-results/documentation/`; the full narrative is
`docs/development/DOCUMENTATION_DELIVERY.md`.

| ID | Requirement | Status | Evidence / remaining check |
|---|---|---|---|
| DOCS-01 | Reproduce missing text/lists/tables and replace inadequate rendering | Verified | `root-cause.txt` (real `QTextDocument` loses lists, table and prose after `<name>`); before captures in `docs/screenshots/help/before/`; WebEngine Help |
| DOCS-02 | Lazy, isolated local Help renderer and lifecycle | Verified | Installed check: WebEngine not imported before Help, destroyed on close, modal Settings Help returns home (`package-*-v3/installed-report.json`) |
| DOCS-03 | Structured user/tutorial/reference/developer/legal documentation | Verified | Explicit MkDocs nav; `strict-build.txt` (0 warnings); internal delivery reports excluded from the site |
| DOCS-04 | Local fonts, diagrams, code copy, lists/tables/tabs/admonitions | Verified | DOM verifier checks content/tables/lists/SVG diagrams/code copy in both themes; long commands wrapped so the copy button never covers them |
| DOCS-05 | Global offline search, article find, history, anchors and zoom | Verified | Same verifier with the container network disconnected (only `lo`) |
| DOCS-06 | Context routes, theme synchronization and installed resource discovery | Verified | Stable `docs_site.ROUTES` incl. five tutorials; installed context and modal Help captures |
| DOCS-07 | Actual screenshots, visual refinement and regression coverage | Verified | `docs/screenshots/help/` (final renders, inspected), real Renode RTOS/memory captures in `docs/assets/screenshots/`; `tests/test_docs_site.py`, `scripts/verify_help.py` (349 checks) |
| DOCS-08 | Licensing, dependency audit and update/security model | Verified | `THIRD_PARTY_NOTICES`, generated notice directory, `docs/development/packaging.md` |
| HELP-READING | Reading position restored after reopening Help | Verified | Found by the Debian 13 run (Qt 6.8.2 `scrollPosition()` stuck at 0). Fixed in `forgem/ui/help.py`; new check `reading-position-ignores-stale-compositor`; `reading-position-root-cause.txt` |
| DEB-01 | Reproducible system-Python Debian package and launcher | Verified | `dist/forgem_0.4.0_all.deb`; two builds byte-identical (`reproducibility.txt`); `package-control.txt` |
| DEB-02 | Clean Debian dependency/install/CLI/resource/Help verification | Verified | Debian 13 amd64 (Qt 6.8.2) and Ubuntu 26.04 amd64 (Qt 6.10.2): APT install, real GCC build/rebuild/clean, About, Settings, Help |
| DEB-03 | Offline installed search and both themes | Verified | 349/349 Help checks offline in both containers |
| DEB-04 | Upgrade/purge preserve user data | Verified | `0.4.0 → 0.4.0+qa1` upgrade then purge; sentinel config/project files kept |
| DEB-05 | Lintian, desktop metadata, content and reproducibility | Verified with warnings | 0 Lintian errors; 6 `duplicate-font-file` warnings (bundled JetBrains Mono) disclosed, not suppressed; `desktop-file-validate` ok |
| DEB-06 | Ubuntu compatibility | Limitation | 26.04 verified; 24.04 has no `python3-pyside6.qtwebenginewidgets` (`ubuntu2404-repository-probe.txt`), so the package does not support it |
| QA-DOCS | Full suite and Python 3.10 compatibility | Verified | Final code: 553 passed on Python 3.13 (`full-py313-final.txt`). Python 3.10: 553 passed before the HELP-READING fix (`full-py310.txt`); not rerun after it. Focused docs/Help tests after the fix: 11 passed |
| QA-SCALE150 | Help at 150% virtual scale | Verified with caveat | Two software-rendered runs and one GPU-path run: 348/348. One earlier GPU-path run reported a failed `workspace` load status although the page rendered (`scale150-gpu-failed-run2.json`); root cause not proven. Real high-DPI monitors not tested |

Not verified anywhere in this phase: physical probe/board programming and debugging,
Wayland, multiple monitors, ARM64, macOS or Windows installers.

Every implementation batch updates the relevant row with a test, capture or
precise remaining check. New defects get new IDs; they are never silently
dropped. A failed or unexecuted check remains pending. Hardware-dependent
roadmap work is kept separate from achievable desktop fixes.

Status meanings:

- **Verified** - implemented and checked with automated tests and/or an actual
  rendered application capture.
- **Implemented** - code is present but final evidence is still pending.
- **In progress** - actively being worked.
- **Open** - not yet implemented.
- **Limitation** - genuinely unavailable in this environment, with the reason
  and the remaining verification step recorded.

Do not mark an item **Verified** from source inspection alone. UI items need
rendered evidence; interaction items need event-level tests or an actual
interaction capture.

## Queue

| ID | Area | Required outcome | Status | Evidence / notes |
|---|---|---|---|---|
| BRAND-01 | Identity | Replace the Wireline **F** with an original Wireline **M** in the same single-stroke, round-cap language; improve it where possible. | Open | Mandatory latest direction. |
| BRAND-02 | Identity | Provide editable SVG sources for application tile, dark mark, light mark and monochrome mark. | Open | Must replace every current F asset. |
| BRAND-03 | Identity | Generate all platform raster sizes and verify 16, 24, 32, 48, 64, 128 and 256 px legibility. | Open | Actual rendered contact sheet required. |
| BRAND-04 | Identity | Apply the M consistently to window, launcher, taskbar, About, Start page, metadata, README and packaging. | Open | No stale F assets. |
| BRAND-05 | Identity | Preserve ForgeM name, MIT licence and accurate product claims. | Verified | Existing metadata; re-check after branding. |
| DS-01 | Design system | Keep one source of truth for semantic colours, type, spacing, sizes, radii and icon roles. | Verified | `design.py`, `themes.py`, `DESIGN.md`; retain and extend. |
| DS-02 | Design system | Add content-aware geometry and stable interaction-state contracts to shared components. | Open | Dropdown, tabs, buttons and tables. |
| DS-03 | Design system | Audit fixed/min/max sizes for text-bearing controls. | Open | Must remove clipping causes, not every fixed size. |
| DS-04 | Design system | Document component production contracts and extension rules. | Open | `docs/development/ui-quality-standard.md`. |
| DROP-01 | Dropdowns | Reproduce and document `De...` / `Rel...` in the build-target popup. | In progress | Live probe: popup forced to 120 px; item hint 112 px; actual short-label area smaller. |
| DROP-02 | Dropdowns | Calculate popup width from widest item text, font metrics, padding, icons, check gutter, scrollbar and borders. | Open | Shared implementation, no hardcoded target width. |
| DROP-03 | Dropdowns | Keep popup at least field width, widen for content, clamp to available screen and support left/up repositioning. | Open | Multi-monitor geometry. |
| DROP-04 | Dropdowns | Recalculate after model/font/theme/scale/indicator changes. | Open | No stale geometry. |
| DROP-05 | Dropdowns | Preserve keyboard/mouse selection, editable combos, signals and native modal popup behaviour. | Open | Automated tests. |
| DROP-06 | Dropdowns | Show complete text in a tooltip whenever an item is genuinely elided. | Open | Never show needless tooltips. |
| DROP-07 | Dropdowns | Apply the same popup quality to every combo, menu and autocomplete surface. | Open | Application-wide check. |
| ELIDE-01 | Text | Audit truncation across tabs, tree, tables, paths, status, menus, dialogs, selectors and results. | Open | Use ellipsis only under real constraints. |
| ELIDE-02 | Text | Preserve full model text and expose it through correct, context-bound tooltips. | Open | Keyboard-accessible representation where practical. |
| ELIDE-03 | Text | Use middle elision for long file paths while retaining meaningful filename context. | Open | Tabs/project/search results. |
| TABS-01 | Tabs | Reproduce transient rightward shift of close X on activation and insertion. | In progress | Live probe: close button moves 6 px right and 1 px down on first selection change. |
| TABS-02 | Tabs | Find and fix the root cause; do not use delayed repositioning. | In progress | Suspect QTabBar's selected-state internal button layout running after custom placement. |
| TABS-03 | Tabs | Reserve stable slots for icon, name, modified marker and close button. | Open | Same geometry in all states. |
| TABS-04 | Tabs | Keep hover/active/pressed/close-hover geometry stable; one shape model. | Open | Event-sequence regression test. |
| TABS-05 | Tabs | Independent close state: neutral, red hover surface/X, controlled pressed; no whole-tab red. | Verified | Existing implementation; retain and re-verify after geometry fix. |
| TABS-06 | Tabs | Preserve unsaved confirmation, modified indicator, ordering, overflow and keyboard navigation. | Verified | Existing tests; extend for new actions. |
| TABS-07 | Tabs | Add tab context menu: Close, Others, All, Saved, Left, Right, Reopen, Copy Path, Copy Relative Path, Reveal, Open Directory. | Open | Only implemented actions; unsaved protection for every close. |
| ZOOM-01 | Editor | Implement Ctrl+Plus / Ctrl+Equals / Ctrl+Minus / Ctrl+0 editor font zoom. | Open | Central action registry. |
| ZOOM-02 | Editor | Implement Ctrl+wheel zoom limited to editor font and related editor geometry. | Open | Ordinary wheel scrolling unchanged. |
| ZOOM-03 | Editor | Reset to configured font; sensible min/max; persist effective zoom. | Open | No hardcoded arbitrary reset. |
| ZOOM-04 | Editor | Keep gutter, line numbers, markers, selections, breakpoints and search aligned. | Open | Geometry tests. |
| ZOOM-05 | Editor | Zoom must not dirty content, clear undo, move breakpoints or scale the whole app. | Open | Regression tests. |
| FIND-01 | Search | Replace the basic find bar with a polished integrated find/replace experience. | Open | Inputs, match counter, previous/next and option toggles. |
| FIND-02 | Search | Support case, whole-word, regular expressions, selection scope, wrap and history. | Open | Invalid regex and Unicode handled. |
| FIND-03 | Search | Highlight all matches and distinguish the current match. | Open | Transient overlays only. |
| FIND-04 | Search | Replace current/all safely, with accurate counts and one logical undo block. | Open | Zero-length regex protection. |
| FIND-05 | Search | Keep editor context, visible reveal, responsive behaviour and stale-result protection. | Open | No UI freeze on large files. |
| FIND-06 | Search | Provide Ctrl+F, Ctrl+H, F3, Shift+F3 and Escape with no conflicts. | Open | F3/Shift+F3 already verified; extend. |
| PSEARCH-01 | Project search | Create a dockable Find in Files panel with case/word/regex, includes, excludes, scope and counts. | Open | Cancellable/background-safe. |
| PSEARCH-02 | Project search | Group results by file with icons, relative path, line/column, excerpt and highlighted match. | Open | Click opens correct location. |
| PSEARCH-03 | Project search | Apply safe default exclusions for build output, binaries, VCS metadata, caches and large generated files. | Open | Respect project rules. |
| PSEARCH-04 | Project search | Provide Replace in Files with preview, per-result/file selection and confirmation. | Open | Never overwrite unsaved buffers or outside scope. |
| PSEARCH-05 | Project search | Handle read-only files, external modifications, encoding errors and cancellation safely. | Open | Recovery/limitation stated honestly. |
| FLIES-01 | File icons | Build a centralized original file-type registry: exact names, patterns, compound extensions and fallback. | Open | New `filetypes.py`. |
| FLIES-02 | File icons | Cover C/C++, headers, assembly, linker scripts, firmware artifacts, CMSIS, packs, RTOS, build files, configs, docs and media. | Open | Accurate, conservative classification. |
| FLIES-03 | File icons | Create expressive crisp vector icons at 16–18 logical px with licensed/original artwork. | Open | No runtime network. |
| FLIES-04 | File icons | Add folder icon states for source, include, drivers, RTOS, CMSIS, tests, examples, build, docs and fallback. | Open | Collapsed/expanded. |
| FLIES-05 | File icons | Use the same registry in tabs, Project Explorer, search results and file navigation. | Open | Consistency tests. |
| FLIES-06 | File icons | Document asset sources and licences. | Open | README/licences/design docs. |
| EDIT-01 | Editor UX | Audit ordinary copy/paste, indent, comment, duplication, line movement/deletion, folding, completion and navigation. | Open | Implement feasible gaps only. |
| EDIT-02 | Editor UX | Implement close other/all/saved/left/right, reopen, next/previous tab and full context actions. | Open | Shared with TABS-07. |
| EDIT-03 | Editor UX | Audit all shortcuts for duplicates, contexts and layout compatibility. | In progress | Registry exists; final conflict report required. |
| MENU-01 | Commands | Every meaningful action has coherent icon, tooltip, status text and shortcut. | Verified | 85-command registry; re-verify new commands. |
| MENU-02 | Commands | Menus have aligned icon gutters, shortcuts, groups, check/submenu indicators and disabled states. | Verified | Prior visual evidence; retain. |
| MENU-03 | Commands | Command palette exposes only real actions. | Verified | Existing palette; extend with new commands. |
| DLG-01 | Dialogs | All app dialogs use ForgeM semantic variants and content-aware button sizing. | Verified | Existing `message.py`; retain. |
| DLG-02 | Dialogs | Unsaved changes handles Save/Discard/Cancel, failed saves, long names, Escape and multi-file safety. | Verified | Existing tests; extend with long labels. |
| VIEW-01 | Workspace | Reset Layout restores canonical arrangement without discarding work or settings. | Verified | Existing implementation/tests. |
| VIEW-02 | Workspace | View checkmarks stay synchronized with actual dock visibility. | Verified | Existing implementation/tests. |
| GUI-01 | Gallery | Extend the developer component gallery with short/long/truncated combos, popup edges, tab/close states, file icons and themes. | Open | Production components only. |
| QA-01 | QA | Create the tracked queue and map every accepted prompt outcome. | In progress | This document. |
| QA-02 | QA | Add event-level tab displacement tests across activation, insertion, hover, close and keyboard switching. | Open | Record intermediate geometry. |
| QA-03 | QA | Add dropdown geometry, elision and full-text tooltip tests. | Open | Multiple fonts/scales/screen edges. |
| QA-04 | QA | Add file registry, SVG availability and rendered-icon tests. | Open | Include tab/tree consistency. |
| QA-05 | QA | Add editor zoom and search/replace regression tests. | Open | Unicode, regex, zero-length, undo, cancellation. |
| QA-06 | QA | Run full Python 3.13/PySide6 6.12 suite. | Verified | Latest full run: 542 passed, 0 failed (`docs/test-results/product-py313.txt`). |
| QA-07 | QA | Run compatibility Python 3.10/PySide6 6.11 suite. | Implemented | Earlier full: 385 passed; 38 related UI tests re-run after the View-menu change. A full 3.10 re-run is still pending. |
| QA-08 | QA | Run X11 capture matrix at 100% and 150%; report 125%/200% and Wayland constraints. | Open | Actual files under `docs/test-results/`. |
| QA-09 | QA | Perform exploratory workflows: project, build, simulation/debug, visualization, dialogs, theme and layout. | Verified | Prior Renode/GCC evidence; repeat smoke after changes. |
| QA-10 | QA | Capture real before/after screenshots and interaction sequences; no fictional evidence. | Open | Scripts and image files required. |
| DOC-01 | Docs | Document M identity, design system, file icons, tabs, zoom, search, shortcuts and workspace. | Open | User and developer docs. |
| DOC-02 | Docs | Update changelog, README, help bundle, licences and changed-file manifest. | Open | Through final verification report. |
| DOC-03 | Docs | Create `ui-quality-standard.md` and link it from contributor guidance. | Open | Future agents must follow it. |
| ENG-01 | Engineering | Preserve GCC/GDB/OpenOCD/pyOCD/CMake/project/debug/simulation/analyzer/SVD/RTOS behaviour. | Verified | Existing implementation and prior tests; smoke after UI work. |
| ENG-02 | Engineering | Preserve CLI, settings, project format and user data. | Verified | Existing tests. |
| ENV-01 | Limits | Physical hardware debug/flash and advanced trace acquisition remain unverified without probes/targets. | Limitation | State explicitly; never present simulator evidence as hardware proof. |
| TREE-01 | Project Explorer | Make file and folder icons genuinely visible at normal size, with readable rows and consistent expanded/collapsed geometry. | In progress | Current tree uses 20 px icon boxes; enlarged folder silhouette and type tiles need final regression/capture evidence. |
| FILES-01 | Project files | New File must create, register, persist, reveal and open the file in the selected project group. | In progress | Root cause found: main-window New File only writes/opens the file; it does not add it to the project model. |
| FILES-02 | Project files | Separate New File from Add Existing Files; infer selected group, support all project file types, preserve existing contents and handle failures. | In progress | Context menus and import filters need correction and regression coverage. |
| RECENT-01 | Start page | Remove missing recent projects using the × button, including persistence after relaunch. | Implemented | Missing card no longer disables its child close button; click/persistence regression evidence pending. |
| EXAMPLE-01 | Test project | Provide a real permanent example project; investigate the disappeared example and document how to open/build/test it. | Open | Temporary capture/test projects are not durable examples. |
| LAUNCH-01 | Local launcher | Provide and verify an easy local run command. | Implemented | Inspect the existing launcher before adding another script. |
| RENODE-01 | Simulation | Install Renode and execute applicable previously skipped tests; distinguish simulator evidence from hardware evidence. | Implemented | Renode 1.17.1 present in the managed tools folder; fresh execution report pending. |
| PUB-01 | Distribution | Verify public GitHub repository, README accuracy and Windows/macOS/Linux claims. | Implemented | Existing remote is orcalinux/forgem; public visibility and host-specific checks require evidence. |
| CAP-01 | Benchmark | Maintain the evidence-based competitor capability matrix and priorities with real feature classifications. | Implemented | Reconcile docs/CAPABILITIES.md with current code; feature presence alone is not verification. |
| VIZ-01 | Visualization | Review Logic Analyzer signal management, profiles, GUI/context integration, polling limitations and export. | Implemented | Reconcile existing visualization implementation and tests; do not claim hardware timing accuracy. |
| VIZ-02 | Inspection | Review register/SVD safety, memory inspection, FreeRTOS snapshots and static firmware analysis. | Implemented | Verify current tests; writes, trace timelines and runtime utilization must not be inferred from snapshots. |
| TRACE-01 | Advanced capabilities | Record SWV/ITM/DWT/ETM/profiling acquisition dependencies and hardware validation roadmap without placeholder claims. | Limitation | Requires compatible targets/probes, real acquisition/decoding and a separate verified engineering phase. |
| HELP-01 | Help / About | Keep accurate offline guides, diagnostic information, licences and contextual Help; never invent metadata. | Implemented | Reconcile existing help/About implementations and test coverage. |

## Final acceptance rule

The queue is complete only when every **Open** item is either **Verified**,
**Implemented** with named residual evidence, or **Limitation** with a precise
environmental reason. A passing stylesheet test is not evidence for a visual
acceptance item; a settled screenshot is not evidence that a transient
geometry defect is fixed.

## Reconciliation — 2026-11-29 (supersedes the Status column above)

Each row was re-checked against the current code, its named tests or a real xvfb
render. Test names are in `tests/`. "Pending full run" means the targeted files pass;
the full 3.13 and 3.10 suites were still running when this was written.

| ID(s) | Status | Evidence |
|---|---|---|
| BRAND-01..04 | Verified | Wireline M in `forgem/ui/assets/brand/*.svg`, `packaging/icons`, `docs/assets/logo.png`; size sheet `docs/brand/icon-sizes.png` (16–256 px, dark/light/mono) viewed. No F asset remains. |
| DS-02, DS-03, DS-04 | Verified | `test_ui_production` (content-sized combos, tab geometry), `test_ui_identity::test_standard_dialog_box_buttons_are_content_sized`; `docs/development/ui-quality-standard.md`. |
| DROP-01..07 | Verified | `test_ui_production::test_debug_and_release_popup_uses_content_width`, `test_long_item_expands_popup_and_short_item_does_not`, `test_popup_tooltip_only_when_the_row_is_elided`; `test_ui_identity::test_popup_is_bounded_by_the_screen_and_restyles`, `test_dropdown_keeps_keyboard_selection_and_escape`; target/analyzer popup renders (dark, light). Root cause of the padding: `QComboBox padding-right`. |
| ELIDE-01..03 | Verified | Popup tooltips only when elided; dock-tab labels never elided (`test_dock_tab_labels_are_never_elided`); search rows keep the match visible (`test_narrow_result_rows_keep_the_match_visible`). |
| TABS-01..04 | Verified | `test_editor_tab_and_close_geometry_never_moves_on_activation`, `test_inserting_a_file_does_not_move_existing_close_buttons`, `test_editor_tab_hover_and_close_hover_do_not_change_geometry`, `test_tab_margins_never_depend_on_the_tab_position`. |
| TABS-07, EDIT-02 | Verified | `test_tab_commands` (10 tests); tab menu render. |
| ZOOM-01..05 | Verified | `test_editor_zoom` (5 tests). New files now open at the current zoom (ZOOM-NEWFILE-01). |
| FIND-01..06 | Verified | `test_editor_search` (16 tests); find-replace render. |
| PSEARCH-01..05 | Verified | `test_project_search` (19 tests); search-panel and replace-preview renders. |
| FLIES-01..06, TREE-01 | Verified | `test_filetypes`, `test_ui_production::test_project_tree_icons_use_the_shared_visible_size` (22 px); gallery and tree renders; sources in `forgem/ui/assets/lucide/README.md`. |
| FILES-01, FILES-02, RECENT-01 | Verified | `test_project_files` (11 tests, including removing a missing recent project and Enter-does-not-browse). |
| EDIT-01 | Verified | `test_editor_lines` (15 tests): duplicate, move, delete, indent/outdent, matching bracket, word wrap, show whitespace. Not available: code folding, Find References, hiding line numbers (documented in help). |
| EDIT-03, MENU-01..03 | Verified | `test_product_foundation::test_shortcut_defaults_are_unambiguous`; editor-scoped shortcuts (SCOPE-01); `docs/COMMANDS.md` regenerated, 111 commands (CMDDOC-01). |
| GUI-01 | Verified | `python -m forgem.ui.showcase --shots DIR` renders short/long dropdowns, tab/close states, file and folder icons and menus in both themes. |
| QA-02..05 | Verified | The test files named above. |
| QA-06, QA-07 | Pending full run | Re-run started after the final changes; record the counts in `docs/test-results/`. |
| QA-08 | Implemented | 100% and 150% renders exist. Not verified: real 125%/200% DPI, Wayland, multiple monitors. |
| QA-10 | Implemented | Real renders exist in the session scratchpad; copy the chosen ones to `docs/screenshots/`. |
| DOC-01..03 | Implemented | Help (`workspace.md`, `find-replace.md`), `COMMANDS.md` and the UI standard are done; the CHANGELOG and `PRODUCT_CHANGED_FILES.txt` still need this session's entries. |
| EXAMPLE-01 | Verified | `~/forgem-projects/{blinky,freertos_demo,stm32f103-keil}`; 35 of 36 Keil projects build (one fails: the RVDS FreeRTOS port, IMPORT-01 warns about it). |
| LAUNCH-01 | Verified | `./run.sh`, `./run.sh --install-command`, `./run.sh --install-desktop` (stale launcher icon fixed, LAUNCHER-ICON-01). |
| RENODE-01 | Verified | Renode 1.17.1 at `~/.config/forgem/tools/renode`; simulator hang fixed (SIM-HANG-01). Simulator evidence only, not hardware. |
| PUB-01 | Implemented | `orcalinux/forgem` is PUBLIC, but `main` is at 0.4.0: all later work is uncommitted and has not been pushed. Needs the owner's go-ahead. |
| ENV-01, TRACE-01 | Limitation | No physical probe or target: flash/debug on hardware, pyOCD and trace are unverified. |

New rows from this pass, all Verified with tests or renders: DIALOG-ENTER-01, COMBO-PAD-01, FIND-ALIGN-01, SCALE-01 (Settings → Interface size), DOCKTAB-01 (`:first` tab margin), MENU-CHECK-02 (checkable commands hid their checkmark), PSEARCH-REPLACE-01 (a new search cancelled instead of replacing), PSEARCH-EXCERPT-01 (indentation stripped, `line:col` no longer duplicated), PREVIEW-01 (Before/After highlights and scrolls to the change), VIEWMENU-01 (Command Palette moved out of Appearance; fixed a stale section test).

### VIEW-03 — panel state is always visible (Verified 2026-11-29)

The View menu re-asserts `setIconVisibleInMenu(False)` for every checkable action each
time a menu opens and after a theme change, so a checkmark always represents the open
state. Choosing an open panel that is tabbed behind another now raises it, and every
toggle writes "`<name>` panel shown/hidden" to the status bar. Regression coverage:
`test_view_menu_checks_stay_truthful_after_toggles_and_theme_change` and the existing
`test_checkable_commands_show_their_checkmark_not_an_icon`. Real renders (dark):
View menu with Watch hidden (unchecked) and shown (checked, raised tab, status text).
Full suite 542 passed on Python 3.13; 38 related UI tests passed on Python 3.10; see
`docs/test-results/view-menu-2026-11-29.txt`.

## Reconciliation — 2026-11-30 (global precision, layout, state and debugger variables)

This pass addresses sections 1–33 of the global-precision brief. It builds on the
four central systems asked for: layout/spacing, components/icons, state management
and engineering inspection. Evidence commands and counts are in
`docs/test-results/precision-2026-11-30.txt`.

| ID | Requirement | Status | Evidence / notes |
|---|---|---|---|
| LAYOUT-01 | Audit adjacent-control spacing globally; define semantic spacing tokens | Verified | `themes.ForgeStyle.layoutSpacing()` now falls back to `SPACE["md"]` when Qt reports -1; 13 `setSpacing(0)` stacks audited as intentional vertical panel stacks (`test_field_row_keeps_the_action_apart`) |
| LAYOUT-02 | Field + Browse/action rows never touch; New File sized to content | Verified | Shared `widgets.field_row()` used by `NewFileDialog` (`newFileBrowse`) and `dialogs._path_row`; gap measured 8 px (was 0), dialog height 257 (was forced 300); `test_new_file_dialog_is_content_sized` |
| LAYOUT-03 | Hover/action geometry has explicit insets | Verified | Shared `field_row` gap plus existing icon-button contracts; `test_transport_icons_stay_inside_their_box`, `test_ui_production` icon-size tests |
| ICON-IO-01 | Ellipsis overflow icons are professional (three equal dots, no clipping) | Verified | Pixel-snapped `_dots()` painters for `more`/`more_vertical`; `test_ellipsis_is_three_equal_dots`; icon sheet `shots/icon-sheet-after.png` |
| ICON-IO-02 | Transport icons keep optical weight (Pause not oversized vs Start/Stop) | Verified | `TRANSPORT_SHAPES` painters in `icons.py`; `test_pause_and_stop_have_similar_optical_weight` |
| ICON-IO-03 | Contextual Help and overflow buttons have tooltips and accessible names | Verified | Memory/Registers/Watch/RTOS action rows audited; every `more`/`help` button carries tooltip + `setAccessibleName` |
| STATE-01 | One source of truth for analyzer controls; no contradictory enabled states | Verified | Pure `forgem/ui/analyzer_state.py` (`Link`, `Target`, `Acquisition`, `derive`); `tests/test_ui_precision.py` (7 state tests) |
| STATE-02 | Pause unavailable when disconnected; Pause View vs acquisition are distinct | Verified | `test_pause_is_unavailable_with_nothing_connected`, `test_pause_view_only_while_acquiring_and_resuming_restores_following`, `test_idle_analyzer_disables_pause` |
| STATE-03 | A failed sampler never leaves a "claimed" hub | Verified | `LiveHub` clears the claim on sampler exit; recording is retained for export (`test_live.py`) |
| STATE-04 | Time-window selector never blank | Verified | `window_label`/`set_window`/`_sync_window_combo`; `test_time_window_is_never_blank` (incl. 3.2 s and 75 ms custom spans) |
| DBG-01 | Automatic Locals, Arguments, Watch and Globals/Statics, grouped and honest | Verified | `forgem/debug/variables.py`, rebuilt `WatchView`; `tests/test_debugger_variables.py` (27 unit/UI + 1 real GDB) |
| DBG-02 | Lazy structure/array/pointer expansion through variable objects | Verified | Real GDB: `box` struct children read; `test_grouped_inspector_shows_arguments_locals_and_watch` |
| DBG-03 | Call Stack selection drives the frame; stale answers can never repopulate | Verified | `CallStackView.frameSelected` → `main_window._frame_selected` → `WatchView.set_frame`; generation bump on every refresh/frame change; `test_stale_answers_do_not_fill_the_new_frame`; real GDB test switches to frame 1 and verifies replacement |
| DBG-04 | Accurate empty states (no session / running / no frame / no debug info / none / optimized out) | Verified | `locals_reason()` + muted per-value markers; `test_locals_reason_distinguishes_every_situation`, `test_display_never_shows_a_fake_value` |
| DBG-05 | Display formats: natural, decimal, hex, binary (type-aware width, two's complement) | Verified | `format_value()`; `test_format_value` (10 cases), `test_signed_negative_widths_use_the_declared_type` |
| DBG-06 | Globals/statics catalogue from ELF, statics addressed with file scope | Verified | `elfinfo` records binding + owning file; `catalogue()` emits `'main.c'::g_seconds`; `test_catalogue_marks_file_statics_and_needs_file_scope` |
| DBG-07 | Real end-to-end debugger verification (not only mocked MI) | Verified (simulator) | `test_real_gdb_fills_the_inspector`: ForgeM build with Arm GCC → QEMU GDB server → real `gdb-multiarch` MI → production `WatchView`; arguments, locals, struct expansion, watches and frame switching. Not hardware. |
| RTOS-01 | RTOS header not cramped; bare-metal state is explicit | Verified | `status_text` full-width wrapping row, Refresh/Help on separate action row; `test_rtos_header_keeps_text_out_of_the_action_row`, `test_rtos_view_renders_snapshot` |
| QA-PREC-01 | Full suite after this pass | Verified | Second pass: Python 3.10.22 / PySide6 6.11.3 666 passed; Python 3.13.5 665 passed + 1 docs WebEngine test that timed out while `build-docs.sh` was rebuilding the site concurrently, then 8/8 `test_docs_site.py` passed in isolation (see test-results file) |
| LAYOUT-04 | Memory bar never clips the address or Read action | Verified | `widgets.FittedLineEdit` (width from `style().sizeFromContents`), three `ControlFlowLayout` groups; `test_memory_bar_never_clips_the_address_or_read_button[300/400/700]` |
| LAYOUT-05 | Peripherals header: whole filter hint, spaced actions | Verified | Title row (`ElidedLabel` + Load SVD… + Help, 8 px) and full-width filter row; `test_peripheral_bar_shows_the_whole_filter_hint_and_spaces_its_actions[300/400]` |
| LAYOUT-06 | Default dock split leaves room for inspector lists | Verified | `_apply_dock_sizes` re-applied when the workspace first shows (sizes were lost while docks were hidden); `test_default_split_gives_the_inspector_lists_the_room_once_a_project_opens` (fails without the fix) |
| LAYOUT-07 | Placeholders never cut mid-example | Verified | `widgets.AdaptiveLineEdit` picks the longest placeholder variant that fits; analyzer signal entry; `test_signal_entry_shows_a_whole_placeholder_instead_of_cutting_an_example[320/600/1000]`; 150 % render re-checked |
| STATE-05 | Analyzer Clear/Export enable when first samples arrive mid-acquisition | Verified | `_tick()` re-derives controls when `has_samples()` changes; `test_clear_and_export_enable_when_the_first_samples_arrive_during_acquisition` (fails without the fix); real Renode JSON in `shots/precision-r2/acquisition/` |
| DBG-08 | Group notes span the row instead of the Value column | Verified | `SectionRowDelegate` + `setFirstColumnSpanned`; `test_section_notes_span_the_row_instead_of_the_value_column` |
| DBG-09 | A global read once stays read and selected across frame changes | Verified | `WatchView._read_globals` (ordered, capped at 32); `test_a_global_read_once_stays_selected_and_read_across_frame_changes`; real GDB/QEMU caller-frame render `docs/assets/screenshots/variables-caller-*.png` |
| RTOS-02 | RTOS facts wrap; panel never widens the dock | Verified | Facts card in `ControlFlowLayout`, short uptime + tick-rate facts, metric-sized columns; `test_rtos_panel_does_not_widen_the_dock_and_leaves_room_for_tasks`, `test_rtos_facts_wrap_onto_extra_lines_instead_of_being_cut`; real Renode FreeRTOS snapshot |
| QA-PREC-02 | Second exploratory pass: 1280×720, 1366×768, 1920×1080, 150 % scale, dark + light | Verified | Renders in `shots/precision-r2/`; one defect found (analyzer placeholder cut at 150 %) and fixed as LAYOUT-07; chosen renders copied to `docs/screenshots/precision-2026-11-30/` |
| DEB-PREC-01 | Package rebuilt and re-verified after this pass | Verified | `dist/forgem_0.4.0_all.deb` rebuilt; `scripts/test-deb.sh` passed on clean `debian:13` and `ubuntu:26.04` amd64 containers (install, offline launch, CLI, 349/349 Help checks, upgrade, purge); 0 lintian errors |
| USERDOC-PREC | User docs updated (variables, analyzer state, RTOS availability) | Verified | `docs/user-guide/debugging.md`, `logic-analyzer.md`, `freertos.md` |
| ENV-PREC-01 | Hardware, pyOCD and trace behaviour | Limitation | No physical probe/target in this environment; real-GDB evidence is simulator/board-agnostic only |

## Rendering stability and current context

| ID | Requirement | Status | Evidence / notes |
|---|---|---|---|
| RENDER-01 | Reproduce opening/navigation flashes with intermediate frames | Verified | Before: `shots/stability/before-dark` (white Help surface on cold open and reopen; dialogs restyled during Show). After: `scripts/verify_render_stability.py`, Xvfb/X11 samples on Python 3.13 (1224 dark / 1219 light) and Python 3.10 (1223 dark / 1217 light), 0 failures (`shots/stability/final3-*`). The only black samples are taken before the window's first paint (`paint_seen=false`, about 65 ms): a capture limit, not compositor evidence |
| RENDER-02 | Prepare shared dialogs before exposure; avoid diagnostic rebuilds | Verified | `ForgeStyle.polish` → `DialogPolisher.prepare()`; About rows update in place; `ToolDiagnostics.stop()` no longer blocks (`test_closing_about_never_waits_for_a_slow_version_probe`) |
| RENDER-03 | Match WebEngine and early HTML themes; retain reader during navigation | Verified | Page background, early theme script, `_ReadingSurface` snapshot, 2 s fallback after `loadFinished`; anchor, missing page (themed 404), refused navigation, back/forward, theme switch, restore and reopen scenes all pass |
| AUTOS-01 | Safe source-context variables with accurate scope | Verified | `debug/context_variables.py`; `test_context_variables.py`; real QEMU/GDB `work():18` and Renode FreeRTOS `main():71` renders |
| AUTOS-02 | Discover globals/statics without knowing a name | Verified | Filter opens Globals; muted, explained placeholders sized from font metrics (`test_global_placeholders_fit_the_value_column`) |
| AUTOS-03 | Request coordination, session/frame generations, real GDB | Verified (Variables view) | Coalesced reads, failed or unsent reads not cached (`test_failed_or_unsent_reads_are_not_cached_so_a_retry_asks_gdb_again`), real GCC+GDB+QEMU `s_queue` test. Other views keep per-view generations over the single tokenized MI pipe; there is no cross-view deduplication (documented limit) |
| STABLE-QA | Regression, visual review, docs and permanent standards | Verified | Standard §18, CLAUDE.md, debugging.md, documentation.md, CHANGELOG. Full suite, docs build and package checks recorded in `docs/test-results/stability-2026-11-30.txt` |
| STABLE-ENV | Wayland, real compositor, high-DPI monitor, multi-monitor, physical probe | Not verifiable here | Xvfb/X11 only; QT_SCALE_FACTOR emulation, not real monitors |

## Closing reconciliation — 2026-11-30

These original rows were still Open, In progress or Implemented, and no later section
had resolved them. Each was re-checked against the evidence files named here. This
section supersedes their earlier status.

| ID | Status | Evidence |
|---|---|---|
| QA-01 | Verified | This queue: every original row now has a dated resolution. The audit script that found these rows expands ranges such as `DROP-01..07`. |
| QA-06, QA-07 | Verified | 688 passed, 0 skipped on Python 3.13 / PySide6 6.12.0 and on Python 3.10 / PySide6 6.11.3 (`docs/test-results/stability-2026-11-30.txt`) |
| QA-08 | Verified with limitation | X11 at 100 % and 150 % (`shots/precision-r2/`, `shots/stability/final3-*`). Real 125 %/200 % monitors, Wayland and multiple monitors are not available here (STABLE-ENV) |
| QA-10 | Verified | Real captures: `docs/screenshots/product/before`, `docs/screenshots/product/after`, `shots/stability/before-dark` and `final3-*` frame sequences, plus `docs/assets/screenshots/` |
| DOC-01..03 | Verified | User guides, `docs/COMMANDS.md`, `ui-quality-standard.md` (§18), CHANGELOG "Unreleased" entries, `docs/PRODUCT_CHANGED_FILES.txt` regenerated |
| CAP-01 | Verified | `docs/CAPABILITIES.md` current-status table updated for the Variables inspector; the pre-implementation audit table is kept as history |
| VIZ-01 | Verified | `test_live.py`, analyzer state model (STATE-01..05, `test_ui_precision.py`) and profile tests (`test_product_foundation.py`); software sampling is labelled as such, not as hardware timing |
| VIZ-02 | Verified (simulator) | `test_svd.py`, `test_freertos_reader.py`, RTOS-01/02, real Renode memory and RTOS captures; no physical register access |
| HELP-01 | Verified | DOCS-01..08, `test_docs_site.py`, `test_docs_controls.py`, About diagnostics (RENDER-02) |
| PUB-01 | Waiting for the owner | Work since 0.4.0 is uncommitted and unpushed. Publishing needs the owner's go-ahead |

## Design-system integration, gutter and breakpoints — 2026-11-30

Execution order: preserve baseline and capture → shared models → production UI
integration → regression and real-debugger checks → rendered review → documentation,
compliance and package verification. Earlier verified work stays in place.

| ID | Requirement | Status | Evidence / notes |
|---|---|---|---|
| COMPLY-01 | Repository-wide module inventory and adoption matrix | Verified | `docs/development/ui-module-registry.md` lists every production `forgem/ui/**` module with shared components, state model, Help route and coverage; `scripts/check_ui_contracts.py` fails when a module is missing (`tests/test_design_compliance.py::test_checker_requires_nested_modules_in_the_inventory`) |
| COMPLY-02 | Shared-component adoption and permanent compliance checks | Verified | Spacing tokens and token-driven icon palette; `scripts/check_ui_contracts.py` + reviewed exceptions JSON run in CI and pass; `tests/test_design_compliance.py` |
| RTOSG-01 | Live Graphs margins, wrapping toolbar and Clear History | Verified | Inset wrapping toolbar, Clear History (never a target reset); `test_live_graphs_toolbar_is_inset_and_help_opens_the_real_route` at several widths; renders `shots/design-enforcement/rtos-{dark,light}/rtos-narrow-*.png` |
| RTOSG-02 | Derived graph actions and honest sampled observations | Verified (Renode) | `forgem/ui/rtos_graph_state.py`; `test_sampled_graph_state_keeps_connectivity_execution_and_recordings_separate`; real Renode sequence ready → sampling → halted → stopped → disconnected-with-recording → cleared in `shots/design-enforcement/rtos-dark/rtos-graph-states-dark.json`. TCB names come from GDB metadata, no guessed offset. Sampled observations only — not CPU utilization or a scheduling trace |
| DOCICON-01 | Central semantic documentation icons, bundled offline | Verified | `docs_site.PAGE_ICONS` (local Lucide) drives docs tabs, sidebar, cards and search masks **and** the IDE Help menu; `test_every_published_help_page_has_a_semantic_locally_bundled_icon`, `test_help_menu_icons_are_distinct_and_match_the_documentation_pages`; Help verifier 404/404 (`shots/design-enforcement/help-release/report.json`); menu renders `shots/design-enforcement/help-menu/help-menu-{dark,light}.png` |
| GUTTER-01 | Fixed marker lanes and shared line-number width | Verified | `forgem/ui/gutter.py`; `test_open_editors_share_digits_and_fixed_lanes_without_shrinking_on_switch`, `test_zoom_and_font_changes_keep_all_editors_aligned`; event logs `shots/design-enforcement/review-{dark,light,150}/gutter-sequence-*.json` (30–32 move/resize/show/activation events, gutter = viewport x = margin = 112 for every file incl. 150 % scale) |
| GUTTER-02 | Lane-specific interactions and breakpoint state markers | Verified | `test_markers_and_diagnostics_never_shift_source_or_number_lane`, `test_line_number_click_selects_text_and_only_breakpoint_lane_toggles`; gutter context menu render `gutter-menu-dark.png`. Code folding is not implemented (no folding lane is drawn) |
| BP-01 | Logical breakpoint model, session synchronization and persistence | Verified | `forgem/debug/breakpoints.py`, `forgem/ui/breakpoint_manager.py`; 16 tests in `tests/test_breakpoints.py` (no persisted GDB numbers, reconnect, stale-session guard, failed update/delete rollback, corrupt config) |
| BP-02 | Dockable panel, counters, properties and shared commands | Verified | `forgem/ui/breakpoint_panel.py` dock, counters, properties dialog, shared registry commands (F9, Ctrl+F9, Ctrl+F10); `test_panel_checkbox_and_gutter_use_the_same_logical_owner`; renders `breakpoints-dark.png`, `breakpoint-properties-dark.png`, `debug-menu-dark.png` |
| BP-03 | Function, address, temporary, Run to Cursor and hardware requests | Verified (QEMU/GDB) with limits | Function, address, temporary, Run to Cursor and hardware requests map to MI (`test_mi_request_preserves_the_requested_semantics`, `test_run_to_cursor_removes_its_temporary_request_at_any_stop`, `test_unresolved_run_to_cursor_never_continues`). Hardware limits are only what GDB reports; QEMU accepted hardware and write watchpoints; read/access watchpoints and probe resource limits are unverified |
| BP-04 | Real GDB verification and capability assessment | Verified (real GDB + QEMU, no physical probe) | `tests/test_breakpoints_real.py::test_real_gdb_synchronizes_breakpoint_configuration` (arm-none-eabi-gcc + gdb-multiarch + QEMU); session record `shots/design-enforcement/debugger-dark/breakpoint-session-dark.json`: 2 installed, 1 disabled, main.c:42 hit once. Capability table in `docs/CAPABILITIES.md` |
| QA-ENFORCE-01 | Regression suites and actual intermediate geometry evidence | Verified | Python 3.13.5/PySide6 6.12.0: 737 passed; Python 3.10.22/PySide6 6.11.3: 736 passed + 1 Renode halt-timing race (Consumer caught Running) — assertion aligned with the loop that already allowed any Consumer state, affected files then 59/59 on both. Logs `/tmp/forgem-enforce-final-py3{13,10}.log`; summary `docs/test-results/design-enforcement-2026-11-30.txt` |
| QA-ENFORCE-02 | Dark/light and narrow-workspace rendered review | Verified | Renders inspected: `shots/design-enforcement/review-dark` (1280×720), `review-light` (1440×900), `review-150` (1366×768 @1.5), `rtos-{dark,light}`, `help-release` (dark/light/narrow/maximized), `help-menu`. Wayland and physical high-DPI/multi-monitor not tested |
| DOC-ENFORCE-01 | User guides, module registry, architecture and quality standards | Verified | `docs/user-guide/breakpoints.md`, `freertos.md` (real screenshots), `ui-module-registry.md`, `ui-quality-standard.md` §19 + Help-menu icon rule, `CLAUDE.md`, CHANGELOG, `docs/CAPABILITIES.md`, regenerated `reference/commands.md` (122 commands); `scripts/build-docs.sh` strict passes |
| DEB-ENFORCE-01 | Strict docs/DOM checks and rebuilt installed package | Verified (containers) | `dist/forgem_0.4.0_all.deb` SHA256 58a09817…9946, version kept at 0.4.0; `scripts/test-deb.sh` on debian:13 and ubuntu:26.04: offline launch, CLI, Help 404/404, upgrade, purge pass; lintian 0 errors (`shots/design-enforcement/package-final-{debian,ubuntu}`) |

## Product audit, Preferences Center and tool management — 2026-11-30

Brief: "Full Product Audit, Professional Preferences Center, Integrated Tool Management
and Design System Verification" (39 sections). Baseline: `bd1a857` on `main`. Before
captures: `shots/product-audit/before/` (dark + light). Rows start **Open** and are
updated in place as evidence lands.

| ID | Brief § | Requirement | Status | Evidence / notes |
|---|---|---|---|---|
| PA-AUDIT-01 | 1–3 | Re-verify earlier phases against code, tests and the running app; persistent capability matrix with the nine statuses | Verified | `docs/development/product-capabilities.md`: every feature with status, access point, evidence kind (sim/gdb/unit/visual) and limits, plus a settings inventory. Re-checked against code: folding and disassembly found **missing**, syntax highlighting has visual evidence only |
| PA-AUDIT-02 | 3, 36 | Verified / partial / missing / hardware-dependent lists, known issues, release readiness | Verified | `known-issues.md` (7 open gaps with workarounds), `release-readiness.md` (automated + manual + hardware-only checks and a results log) |
| PA-GALLERY-01 | 4 | Gallery uses production widgets only; covers status, steppers, tool rows, settings rows, focus, menus | Verified | `forgem/ui/showcase.py` gains STATUS, STEPPERS (normal/limit/disabled), PREFERENCE ROWS (default/modified/invalid) and TOOL ROWS (installed/missing) built from production widgets; `shots/product-audit/after/showcase-*` |
| PA-GALLERY-02 | 5 | Interaction-state geometry tests on shared components | Verified | `tests/test_component_states.py`: focus ring by input kind, menu and menu-bar hover contrast, stepper limits without movement, stepper digits drawn, status chips, elided-text tooltips |
| PA-COMPLY-01 | 6 | Re-run module compliance; refactor new and old offenders | Verified | First run flagged 8 unreviewed patterns and 1 stale exception. The Preferences sidebar's fixed 240 px is now measured from its widest title and search hint (`test_sidebar_shows_every_category_title_and_the_whole_search_hint`, which fails when the width elides "Keyboard Shortcuts"); icon slots, progress track and measured tool-row slot got exact reviewed exceptions; the stale font-picker exception was removed. `scripts/check_ui_contracts.py` now passes. `preferences.py` and `tool_manager.py` are in `ui-module-registry.md`; `install_dialog.py` removed |
| PA-PREF-01 | 7 | Discover configurable behaviour; add only settings with a real effect | Verified | Settings inventory in `product-capabilities.md`; `test_settings.py::test_every_preference_is_read_by_the_application` fails for any unread setting |
| PA-PREF-02 | 8 | Searchable, category-based Preferences Center with icons, descriptions, Help, restart notes | Verified | `forgem/ui/preferences.py` (Ctrl+,): 9 categories with icons, search, descriptions, per-category Help, restart banner; `test_settings.py` (search, show_category, row height); captures `prefs-*` dark/light |
| PA-PREF-03 | 9 | Editor preferences wired to the editor (spaces/tabs, auto-indent, current line, guides, brackets, cursor, hover, completion, wrap, whitespace, line endings, save hygiene) | Verified | Editor page wired: `test_tab_inserts_spaces_or_a_tab_as_configured`, `test_auto_indent_can_be_turned_off`, `test_cursor_width_and_completion_delay_reach_the_editor`, `test_line_endings_are_preserved_or_converted_on_save`, `test_trim_and_final_newline_are_one_undo_step`, `test_editor_options_are_applied_at_startup` |
| PA-PREF-04 | 10 | Appearance and typography (installed fonts, monospace filter, live preview, scale, theme) | Verified | `test_font_picker_lists_installed_fonts_and_filters_monospaced`, `test_interface_size_shows_a_restart_banner_only_when_it_differs`; captures `appearance-*`, `prefs-editor-*` (the font picker itself is covered by the test, not a capture) |
| PA-PREF-05 | 11 | Scope, versioned persistence, Apply/OK/Cancel revert, Reset Category, Restore Defaults, validation | Verified | `test_apply_is_enabled_only_by_a_real_change_and_emits_the_result`, `test_cancel_changes_nothing`, `test_ok_applies_pending_changes`, `test_invalid_values_block_ok_and_apply_and_say_why`, `test_reset_category_touches_only_that_page`, `test_restore_defaults_asks_first_and_keeps_recent_projects` |
| PA-PREF-06 | 12 | Keymap page on the existing registry: search by name or key, conflicts, reset one/all, import/export | Verified | Keymap page on `ActionRegistry`: `test_keymap_search_matches_shortcuts_and_main_search_reaches_it`, `test_assigning_a_taken_key_moves_it_after_confirmation`, `test_apply_keymap_refuses_a_conflict_and_changes_nothing`, `test_keymap_export_import_round_trip`, `test_keymap_never_lists_two_commands_with_one_name` (found and fixed a duplicate "Breakpoint Properties…") |
| PA-TOOL-01 | 13–14 | Central tool registry; discovery from configured, managed, PATH and known folders; run-to-verify | Verified | `forgem/core/tools.py`; `test_registry_is_consistent_and_names_what_is_not_integrated`, `test_a_path_that_does_not_run_is_never_installed`, `test_discover_finds_missing_companions` |
| PA-TOOL-02 | 15 | Ownership: system, ForgeM-managed, custom, bundled; never modify unowned tools | Verified | `test_ownership_tells_system_managed_custom_and_user_apart`, `test_remove_refuses_anything_forgem_did_not_install`, `test_reinstall_is_offered_only_for_system_packages` |
| PA-TOOL-03 | 16–17 | Install missing/selected tools with a plan (method, location, size, privileges); trusted sources, checksums, safe extraction, disk/arch checks, cleanup, locking, OS authorization only | Implemented | Plan, `pkexec apt` with package-name validation, checksum refusal, unsafe-archive refusal and cleanup are unit-tested (`test_plan_*`, `test_apt_command_*`, `test_run_step_*`, `test_archives_with_unsafe_paths_are_refused`, `test_a_download_that_fails_its_checksum_is_not_installed`). **Not run**: a real `pkexec` install end-to-end. Renode archives are checked against a pinned SHA-256 (`test_renode_download_must_match_its_pinned_checksum`; the real 1.17.1 archive installed and ran on 2026-12-02) |
| PA-TOOL-04 | 18–19 | Tool Manager UI with categories, state-derived primary action + More; installation state machine | Verified | `forgem/ui/tool_manager.py`; `test_rows_offer_one_action_that_matches_their_state`, `test_header_offers_recommended_once_required_tools_work`, `test_busy_row_swaps_detail_for_progress_without_moving`, `test_a_failed_install_ends_in_failed_with_the_reason`, `test_lifecycle_allows_only_real_steps`; captures `tools-*` |
| PA-SIM-01 | 20–21 | Simulator Manager: no checkbox or filled bar for installed tools; progress only during real work | Verified | Simulator Manager rows show a StatusChip, no checkbox or permanent bar; progress only while busy. Captures `simulators-*` before/after in `shots/product-audit/` |
| PA-SIM-02 | 22 | Honest simulator capabilities and only real settings | Verified | `test_simulator_rows_state_their_real_capabilities`; only the Renode and QEMU paths are settings |
| PA-DEB-01 | 23 | Debian dependency classes match runtime / required / optional tools | Verified | `packaging/debian/control` Suggests gains `libstdc++-arm-none-eabi-newlib`; `test_debian_package_relations_follow_the_tool_registry` |
| PA-STEP-01 | 24 | Shared numeric stepper geometry everywhere | Verified | Real defect found: `NoButtons` + stylesheet button rules gave the line edit 1 px, so values were blank. Fixed in `widgets.Stepper`/`themes.py`; `test_stepper_value_is_drawn_with_room_for_its_widest_text[dark|light]` fails on the old code |
| PA-FOCUS-01 | 25–26 | Find the stray focus border; keyboard-visible focus, no stray mouse/programmatic outlines | Verified | `test_automatic_and_mouse_focus_show_no_ring`, `test_keyboard_navigation_shows_the_ring_until_the_pointer_is_used`, `test_text_fields_keep_their_editing_focus`; About/Help/Preferences captures show no stray ring |
| PA-MENU-01 | 27–29 | Clearly visible, inset, geometry-stable menu and menu-bar hover; interaction feedback audit | Verified | Stronger light-theme hover; `test_menu_item_under_the_pointer_is_clearly_visible`, `test_menu_bar_hover_differs_from_the_bar`; captures `menu-*` dark/light |
| PA-STATUS-01 | 30 | Shared status component (icon + text + colour), never a progress bar as a label | Verified | `widgets.StatusChip`; `test_status_chips_carry_a_word_and_an_icon_for_every_state`; used by Tool and Simulator Manager |
| PA-ENFORCE-01 | 32 | Enforcement: gallery, state tests, contract checks, review checklist, exceptions | Verified | Gallery sections, state tests, contract check, `ui-quality-standard.md` §20, `CLAUDE.md` rules for preferences/tools/components |
| PA-TEST-01 | 33 | Tests for settings, tool manager, simulator manager, interaction design; both Pythons | Verified | 2026-12-01: 808 passed on Python 3.13 and 808 passed on Python 3.10, exit 0. The first 3.10 run crashed twice, which exposed two real defects. (1) A Preferences or Tool Manager window destroyed while detection ran took its child `QThread` with it, and Qt aborted. Closing also blocked for up to 20 s. Fixed with `DetectWorker.start_detached()`; `test_closing_the_window_during_detection_neither_waits_nor_aborts`. (2) A cycle collection during the theme broadcast in `apply_theme`; collection is now paused there, and tests collect between cases. Strict docs build, UI contract check and `verify_help.py` (404 checks) pass, and `verify_render_stability.py` finds no failures in dark (1220 frames) or light (1221 frames) |
| PA-VIS-01 | 34–35 | Real exploration and before/after captures, intermediate states | Verified | `shots/product-audit/before/` and `after/` (30 files, dark + light): Preferences pages, keymap, search, restart banner, font picker, Tool Manager, Simulator Manager, menus, showcase. Wayland and physical high-DPI not tested |
| PA-DOC-01 | 37 | User docs (Preferences, tools, simulators, troubleshooting) and developer standards | Verified | New `user-guide/preferences.md`, `user-guide/tools.md`; rewritten `keyboard-shortcuts.md`; updated toolchains, customize, first-debug-session, build-and-flash, troubleshooting; developer: capability matrix, known issues, release readiness, quality standard §20, module registry; regenerated `reference/commands.md` with per-command Help pages |
| PA-REL-01 | 36, 38 | Second review, package rebuild and container checks, preserved engineering features | Open | Second review done on real captures: Preferences, keymap, toolchains, Tool Manager, Help, About and workspace, in dark and light. It found that the `tools-busy` capture never showed a busy row: the scene started while detection was running, then tried `start` on an installed tool. The scene is fixed, and the new captures are in `shots/product-audit/after/`. Engineering features are covered by the full suites, including the real-GDB breakpoint tests. Package rebuilt. Debian 13: everything passed except the offline Help check. Its cause is Chromium renderer crashes under heavy CPU load (Qt WebEngine 6.8.2). Help now reveals the page from a Qt timer and reloads it after a crash. In 9 stressed container runs with the new package, all 3 crashes recovered and 8 runs passed; one failed on a light-theme screenshot (open, in known issues). The Python 3.13 exit segfault after a passing suite is fixed in the test teardown, and the real-GDB variables test now uses a free port. Ubuntu 26.04: not verified, because `archive.ubuntu.com` was unreachable and apt found no packages. `test-deb.sh` now keeps the install log when setup fails. See `release-readiness.md` |
