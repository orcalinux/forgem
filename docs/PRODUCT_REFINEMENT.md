# ForgeM product refinement

Working-tree review: November 29, 2026. These changes extend the existing Cobalt UI;
they are not a published release or a claim of commercial IDE feature parity.
The public repository is configured as `orcalinux/forgem`. No commit or push was
performed during this refinement.

## Findings and design direction

The inspected baseline already had a calm graphite workspace, semantic toolbar
icons, custom editor tabs, safe unsaved-change dialogs and refined combo popups.
Those improvements were retained. Its deeper product gaps were discoverability,
disconnected inspection workflows and uncertainty about what measurements meant:

- Editing commands had inconsistent icons and shortcut behavior. Find Next could
  compete with Go to Line on platforms whose standard binding is Ctrl+G.
- Help existed in repository files without an integrated offline navigation experience.
- The rejected filled logo did not match the open-line BootWire reference.
- Analyzer signals lacked portable configuration and convenient contextual entry points.
- Peripheral refresh swept address spans rather than respecting individual read semantics.
- Memory and RTOS displays needed clearer provenance, interpretation and navigation.
- ELF information existed without a dedicated region/section/symbol exploration workflow.

The resulting direction is **Wireline M over Cobalt** (first drawn as an F, then redrawn
as an M at the owner's request): a round-ended, single-weight blue monogram, quiet graphite surfaces, precise technical typography and color reserved
for meaningful engineering actions. The editor remains the composition's center.
Inter, JetBrains Mono, Lucide and the existing font-aware production controls are retained.

## Identity and shared components

The [identity study](brand/README.md) retains three original alternatives and records
the rejected concept. The selected fourth direction follows BootWire's open-line
character with original F geometry. Editable sources live in
`forgem/ui/assets/brand/`; the study and 16–256 px review are in `docs/brand/`.
PNG sizes through 1024 px, Windows ICO and macOS ICNS live in `packaging/icons/`.
The Linux launcher and installed user icon entries were refreshed.

The mark uses `#82B9F5` on navy `#152C45`, or `#245B97` on light surfaces.
Brand, interface focus, action hues, syntax and status remain separate semantic roles.
Build is cobalt; programming cyan; debug/run green; pause amber; stop red; simulation
violet. Ordinary editing/file actions are neutral. Shape and text still identify actions.

The [design system](../DESIGN.md) explains the production architecture: tokens in
`design.py`, Qt palette/proxy style/QSS in `themes.py`, shared controls in `widgets.py`,
painted tabs in `tabs.py`, and semantic dialogs in `message.py`.
Lucide vectors are bundled locally under ISC; fonts retain their OFL notices.
New menu/navigation icons come from `lucide-static` 1.84.0.

Previously fixed dialog clipping came from insufficient button geometry relative to
polished font metrics, text and QSS padding. `fit_button` measures both content and
Qt size hints and sets a minimum rather than a fixed width. Save / Don't Save / Cancel,
failed-save protection, safe Escape and multi-file close decisions remain covered.
Combo popups retain real Qt selection, validation, editable input and keyboard behavior;
their shared delegate/container supplies inset selection, vector checks and screen bounds.

## Implemented workflow improvements

| Area | Result | Scope of verification |
|---|---|---|
| Commands | 85 stable IDs and metadata; shared QActions; consistent icons; Ctrl+Shift+P palette; persistent conflict-checked shortcuts | Registry reuse, disabled execution, conflict/prefix checks, persistence and keyboard navigation |
| Editing | F3 / Shift+F3 search; Ctrl+G line navigation; forward/back history; selection/clipboard/undo enablement | Focused tests plus existing editing/unsaved suite |
| Help | 13 packaged offline guides; content search, page find, history and bounded local links; contextual instrument Help | Source and installed-wheel rendering; topic/navigation tests |
| About | Overview, System, Components/Licenses; asynchronous actual tool versions; copyable diagnostics without tool/project paths | Process success/failure behavior, clipboard and real rendered dialog |
| Analyzer | GUI labels, enable/disable, ordering, color, decimal/hex/binary integer formats, digital bits, details, zoom, fit, follow and paused pan | Profiles, sampling, CSV precision, format validation, paused-history refresh and real Renode samples |
| Profiles | Versioned import/export and project-session restoration; atomic validation; current ELF/SVD re-resolution | Roundtrip, failed loads, project close/reopen and invalid interpretations |
| Contextual inspection | Source and Watch/Locals → Watch/plot/memory; SVD fields/registers → plot; memory address → plot; ELF symbols → inspection | Context signals and real supported expressions; arbitrary local expressions are not live-memory symbols |
| Peripherals | Register/field search, safe individual refresh, access/read/write semantics, explicit write confirmation, cached-value bit diagram | Parser and request tests; graphical metadata capture has no invented live values |
| Memory | Width/endian rendering, changed groups, loaded-block text search, actual byte export, halted/cached provenance | Formatting/change/error/stale-callback tests; actual halted Renode RAM capture |
| FreeRTOS | Contextual guide, TCB-to-memory navigation, cached snapshot labels and sampled-share wording | Existing real Renode/QEMU kernel examples and GUI integration; no exact scheduling trace |
| Firmware analysis | Background Arm ELF analysis, known-region bars, allocated sections, largest symbols, sorting/filtering and JSON export | Real GCC artifact rendering and synthetic accounting tests |
| Capability context | Detected software, target memory, SVD/simulator prerequisites; unknown hardware resources stay unknown | UI tests and actual metadata; no physical capability certification |

Find Next changes intentionally to F3. Find Previous uses Shift+F3; Go to Line keeps
Ctrl+G. Ctrl+Alt+K opens shortcut configuration and Ctrl+Alt+M opens artifact analysis.
Existing source standalone close behavior remains available without duplicating the
main window's Ctrl+W action.
The generated [85-command reference](COMMANDS.md) lists stable IDs, labels, defaults,
categories and guide mappings from the real production registry.

## Acquisition architecture and correctness

The [developer guide](../forgem/help/architecture.md) documents six layers:
acquisition, interpretation, bounded models, rendering, interaction and persistence/export.
`LiveHub` shares one worker sampler across Analyzer and RTOS views. It uses a separate
OpenOCD TCL, Renode monitor or QEMU QMP connection; halted inspectors use GDB/MI.
No per-view live polling thread was introduced.

Samples retain integer precision, including uint64, and CSV uses proper quoting.
Effective rounds per second exclude stopped idle time. Requested rate remains an
upper scheduling request, not a guaranteed hardware rate. Sequential reads and host
timestamps are explicit. Float hexadecimal/binary truncation is rejected; non-finite
float samples do not contaminate autoscaling. Flat uint64 and extreme finite float
series retain valid plot geometry. A real running capture exposed a stale Halted
message: Continue now updates the status and labels cached Watch/Memory snapshots.
Resume/halt transitions invalidate outstanding inspector responses.

Profiles contain expressions, not trusted target addresses. Rebuild/session changes
re-resolve symbols. Stale callbacks cannot overwrite a newer debug context or deleted
Watch item. Known write-only/read-action locations and unsafe aligned neighbors are
excluded from automatic reads. Missing SVD metadata cannot establish MMIO safety.
Explicit writes still require the device reference manual; no successful physical write
is claimed by the UI tests.

Static ELF allocation counts file loads and runtime reservations in their actual
regions. It does not measure stack depth, heap consumption or CPU utilization.
Region capacities require target metadata; unknown capacities are not invented.

## Documentation and examples

Essential Help ships in the wheel under `forgem/help/`: installation, workspace/editor,
build/debug, Analyzer, registers/memory, firmware analysis, FreeRTOS, examples,
troubleshooting, developer architecture, trace roadmap, release notes and licenses.
The existing [full guide](GUIDE.md) and [contribution guide](../CONTRIBUTING.md) remain.

The [guided Blinky workflow and ready profile](examples/README.md) use the actual
`g_ticks` / `g_seconds` template variables. Source or Watch context actions also let
users plot a supported global without writing any configuration file.
FreeRTOS examples explain required packs, compatible simulators and snapshot limits.

## Rendered evidence

Screenshots are actual application widgets captured by QtTest under X11/Xvfb using
isolated settings. They are not mockups. Baseline images predate this product phase
but include the earlier uncommitted Cobalt work.

| Area | Before | After |
|---|---|---|
| Workspace | [Baseline](screenshots/product/before/workspace-dark.png) | [Dark](screenshots/product/after/workspace-dark.png), [Light](screenshots/product/after/workspace-light.png) |
| Start / identity | [Baseline](screenshots/product/before/start-dark.png) | [New start](screenshots/product/after/start-dark.png) |
| About | [Baseline](screenshots/product/before/about-dark.png) | [Overview](screenshots/product/after/about-dark.png), [actual detection](screenshots/product/after/about-system-light.png) |
| Analyzer | [Baseline](screenshots/product/before/analyzer-dark.png) | [Instrument](screenshots/product/after/analyzer-dark.png), [popup](screenshots/product/after/analyzer-popup-light.png) |
| Menus | [Baseline View](screenshots/product/before/view-menu-dark.png) | [View](screenshots/product/after/view-menu-dark.png), [Edit](screenshots/product/after/edit-menu-dark.png) |
| Discovery | No prior implementation | [Commands](screenshots/product/after/commands-light.png), [shortcuts](screenshots/product/after/shortcuts-dark.png), [Help](screenshots/product/after/help-light.png) |
| Build artifacts | No prior dedicated view | [Regions/sections](screenshots/product/after/firmware-analysis-dark.png), [symbols](screenshots/product/after/firmware-symbols-light.png) |
| SVD fields | No prior bit diagram | [Metadata-only demonstration](screenshots/product/after/peripheral-bits-dark.png) |
| Live firmware | Existing simulator backend | [Renode acquisition](screenshots/product/after/debug-live-dark.png), [halted RAM](screenshots/product/after/memory-live-light.png) |

Critical states include [toolbar hover](screenshots/product/after/toolbar-hover-dark.png),
[toolbar press](screenshots/product/after/toolbar-pressed-dark.png),
[independent tab-close hover](screenshots/product/after/tab-close-dark.png),
[destructive hover](screenshots/product/after/unsaved-hover-dark.png),
[destructive press](screenshots/product/after/unsaved-pressed-dark.png),
[long filename](screenshots/product/after/unsaved-long-light.png),
[warning](screenshots/product/after/warning-dark.png) and
[error](screenshots/product/after/error-light.png).
Keyboard focus, disabled commands, checked items and expanded dropdowns are visible
in the command/menu/popup captures. Fractional-scale evidence is under
`screenshots/product/after/scale150/`.

The SVD scene deliberately says **Fictional SVD demo · metadata only**; all bits are
unknown until acquired. It is not hardware evidence. Live Renode captures and final
test counts are recorded in [the verification report](PRODUCT_VERIFICATION.md).

## Quality-gate review

| Gate | Assessment |
|---|---|
| Identity / visual coherence | Original open-line mark, local formats and consistent theme-aware presentation; no new ornamental surfaces |
| Composition / hierarchy | Existing editor-centered dock composition retained; new instruments use the same bars, rows, fonts and spacing |
| Icons / alignment | Single Lucide family; command icons and shortcuts aligned; disabled semantic icons lose hue |
| Type / geometry | Font-aware buttons, long-filename wrapping, aligned numeric columns; narrow signals elide with full-value tooltips |
| Interaction | Independent destructive hovers, pressed/focused states, real dropdown keyboard selection and command dispatch exercised |
| Data presentation | Static, live software sampling, simulated acquisition, halted/cached snapshots and unknown bit values explicitly separated |
| Consistency / accessibility | Both palettes and shared controls tested; color is accompanied by words/icons; manual assistive-technology review remains outstanding |
| High DPI | Actual 100%/150% captures inspected in both themes; mixed-monitor/native compositor validation remains outstanding |
| Functional reliability | Regression results and simulator evidence are reported separately; no physical-board certification |

No numerical design score is assigned. Narrow dock widths necessarily truncate some
technical names, and native platform packaging and advanced instrument workflows remain
real limitations.

## Current limits and roadmap

The [benchmark and capability matrix](CAPABILITIES.md) records purpose, baseline,
requirements, complexity, dependencies and verification. The [trace roadmap](../forgem/help/trace-roadmap.md)
separates feasible foundations from work requiring another engineering phase.

- Physical flash/debug/register writes, probe resources, SWO/ITM/DWT/ETM and target
  coverage have not been verified on a board.
- No exact RTOS schedule, CPU utilization, generic heap measurement, full RTOS object
  browser, build history, linker-map ingestion or instruction-trace decoder is claimed.
- Grouped lanes, advanced triggers, manual ranges, recorded-data import and persistent
  multi-cursors remain planned. Color/order/format/profile and paused pan/fit work now.
- SVD/vendor/ABI completeness and arbitrary MMIO safety require target-specific review.
  Unknown semantics are not a proof that a register is safe.
- Linux widget rendering was checked at 100% and 150%; native Windows/macOS bundles,
  taskbar composition, mixed-monitor behavior and physical screen-reader usage need
  their respective environments.
- Help is English. Long labels are tested, but this is not a full localization system.

## Extending the product

1. Put colors/type/geometry in the design tokens and reuse production components.
2. Register real commands with stable IDs, meaningful status text, icons and a guide key.
   Reuse QActions only when their semantics and context are identical.
3. Keep acquisition in debugger services. A new view should consume shared observations
   and label live, cached, simulated, static or unavailable data accurately.
4. Version portable profiles and validate/re-resolve them before replacing current state.
5. Add a packaged guide and contextual Help alongside a feature, not afterward.
6. Add focused workflow regressions; inspect actual dark/light and fractional-scale
   rendering with `scripts/capture_ui.py` and the production component gallery.

The [changed-file manifest](PRODUCT_CHANGED_FILES.txt) lists the whole current worktree,
including earlier preserved UI changes and generated assets; it is not an attribution
of every listed line to this continuation.
