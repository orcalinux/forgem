# ForgeM: Cobalt identity and product refinement

Historical report for the preceding UI phase. Its Rising Edge identity was subsequently
rejected and replaced with Wireline F, which was in turn redrawn as the current Wireline M. See [the current product report](PRODUCT_REFINEMENT.md)
for the active identity, capability changes, screenshots and final verification.

Review date: November 29, 2026. This phase continues the existing PySide6/Qt Widgets
application. It changes presentation and the safety of dialog-driven close operations;
the build, debugger, transport, simulator and project backends retain their architecture.

## Original problems and preserved strengths

The baseline was captured from the running application in both themes, independently
of implementation summaries. The previous work already supplied useful compact workspace
proportions, Inter/JetBrains Mono, inset tab hovers, independent red close controls, flat
inspector rows, centered checks, docking recovery and transient-popup invalidation.
Those were retained.

| Finding | Cause | Resolution |
|---|---|---|
| Orange hexagonal M lacked a distinctive firmware identity | Brand concept, not an SVG rendering defect | Original Rising Edge identity; three different editable concept directions |
| Important toolbar actions were too similar at a glance | Almost all actions used neutral foreground | Controlled semantic hues, with matching hover/pressed tints and distinct disabled rendering |
| Unsaved-changes destructive label was visibly clipped | Native `QMessageBox` size negotiation plus styled button padding and a long platform label | Replace message-box composition; measure polished buttons and let the layout request its width |
| Native question graphic and weak message hierarchy | Platform message-box presentation | Production `ForgeMessage` with vector badge, title, explanation and separated action footer |
| Analyzer time popup had scroll strips and a harsh selection rectangle | Combo's native menu-mode container and default item rendering | List-mode popup, shared item delegate, explicit private-container styling and inset selection |
| Long identifiers clipped even after button fixes | Fixed text-column width with no legal wrap point | Measured wrapping and invisible break opportunities; full original text remains accessible |
| A cancelled close could affect later decisions | Persistent discard marks | Decisions remain local to one close operation |
| Cancel could stop services before the user had agreed to close | Shutdown occurred before resolving unsaved work | Resolve unsaved work first; preserve services/session after Cancel |
| Start-page colours could remain from the previous theme | Labels held rendered pixmaps | Refresh the identity mark and semantic action images with the theme |
| Analyzer Value column disappeared in narrow signal lists | Several content-sized columns exceeded the viewport while horizontal scrolling was suppressed | Keep Address/Value content-sized; share remaining width between Name/Type, expose full content in tooltips |

The original X11 message-box probe reported a fixed 316×104 dialog and 294 px for a
button box requesting 361 px. The desktop's “Close without Saving” text was squeezed
into a 94 px button. The offscreen platform used the shorter “Discard” label, which
masked the problem. Shrinking the font or hard-coding an equally narrow width would
not have corrected this.

## Identity and colour

![Three original directions](brand/concepts.png)

> **Superseded.** This section records an earlier phase. The current mark is the
> **Wireline M over Cobalt**; see [PRODUCT_REFINEMENT.md](PRODUCT_REFINEMENT.md).

The selected **Rising Edge** combines an F monogram with the geometry of a digital
signal and a cyan probe arm. **Crosspoint** explores a digital interconnect; **Forged
Joint** explores two pieces joining around negative space. The selected concept has
the clearest small-size silhouette. See [the editable sources, rationale and size
review](brand/README.md).

The application tile, light and dark untiled marks, and monochrome source are in
`forgem/ui/assets/brand/`. PNG sizes are 16, 24, 32, 48, 64, 128, 256, 512 and 1024.
Windows ICO and macOS ICNS containers are in `packaging/icons/`. Application/window
icons, About, start page, README and the Linux launcher use the new identity.

Cobalt uses cool graphite surfaces, a readable focus/link accent and a separate darker
fill for white button text. Brand cyan is separate from functional programming cyan.
Syntax and graph colours have their own roles. Exact palettes live in `design.py`;
[DESIGN.md](../DESIGN.md) documents both themes and extension rules.

| Action family | Token | Dark / light | Shape examples |
|---|---|---|---|
| Build / Rebuild | `act_build` | `#7C8CFF` / `#3F4DDB` | hammer / circular arrows |
| Flash / target / analyzer | `act_flash` | `#3FD0DE` / `#0A8796` | zap / CPU / activity |
| Debug | `act_debug` | `#4FD18B` / `#157A45` | bug-play |
| Run / Continue | `act_run` | `#4FD18B` / `#157A45` | play |
| Pause / Halt | `act_pause` | `#F2B84B` / `#A26A00` | pause |
| Stop | `act_stop` | `#F26560` / `#C92D36` | square |
| Simulation / RTOS | `act_sim` | `#B48CFF` / `#7449D1` | monitor-play / list-tree |
| Files, Clean, stepping and ordinary navigation | neutral foreground | theme-dependent | existing Lucide geometry |

The professional UI icon family remains **Lucide**, bundled locally under its ISC
license in `forgem/ui/assets/lucide/LICENSE`. The two additional icons preserve their
source notices. No icon, font or logo requires a runtime download. The brand artwork
is original and uses the repository's MIT license.

## Shared component architecture

| Source | Responsibility |
|---|---|
| `design.py` | Semantic palette, action colours, geometry, typography and bundled font registration |
| `themes.py` | Application palette, shared QSS, generated vector subcontrols and theme refresh |
| `icons.py` | Locally bundled SVGs, semantic colour roles, mode/DPI rendering and brand sources |
| `message.py` | `ForgeMessage`, named choices, vector badges, font-aware button sizing and safe dismissal |
| `widgets.py` | Standard dialog button sizing; combo delegate, popup bounds/mask and explicit popup stylesheet |
| `editor.py` | Save failure handling and transactional tab-close decisions |
| `main_window.py` | Toolbar groups/states, project/exit cancellation and existing workspace lifecycle |
| `showcase.py` | Developer-only production component gallery, states, menus, dialogs and dropdown captures |

No new Python `QProxyStyle` drawing subclass, GUI framework or runtime dependency was
introduced. The existing style continues to handle platform integration. Native file
pickers retain their platform behaviour.

### Dialogs and safe closing

Use `message.info`, `warning`, `error`, `confirm` or `ask_save`. More complex questions
use `ask()` with `Button(key, label, variant)`; callers branch on keys, never labels.
The helpers schedule closed dialogs for deletion.

Unsaved changes offers **Don't Save**, **Cancel**, **Save**. Save is the default;
Escape and window close cancel. Enter activates the focused action. Destructive
confirmations initially default to Cancel. Save must succeed before the tab closes;
a failed write leaves its editor and modified state intact. Cancelling a multi-file
close retains all tabs and leaves no discard flag for a later operation. Cancelling
project close or application exit keeps the debugger/services alive.

`fit_button` takes the maximum of the polished size hint and font advance plus padding.
It sets a minimum rather than a fixed width. `style_button_box` applies this to ordinary
dialog buttons too. About no longer forces a fixed width. The shared fonts and vector
subcontrols remain; fonts were not reduced to hide geometry defects.

### Dropdowns and numbers

Every shown production ComboBox gets `ComboPopupDelegate`: font-aware rows, 4 px inset
hover/selection, a selected-value check and disabled semantics. `PopupFrame` shapes the
existing Qt popup, fits short lists, leaves a small anchor gap and respects the screen.
The private frame needs its own generated stylesheet; it is refreshed on theme changes.
The real model/view, keyboard navigation, editable text and signals remain in Qt.

SpinBox stepping, validation, limits, suffixes and keyboard use retain their native
implementation, with the existing shared chevrons and text margins. The signal table's
numeric values use the code font and right alignment.

## Actual rendered evidence

All application images below are real Qt/X11 captures. The concept board is a vector
study and is labelled separately. Captures use temporary projects and an isolated
settings folder. Build output comes from the installed compiler; the live/halted
debugger captures contain actual Renode data.

### Main workspace

| Before | After |
|---|---|
| ![Original dark workspace](screenshots/cobalt/before/ws_dark.png) | ![Cobalt dark workspace](screenshots/cobalt/after/workspace-dark.png) |
| ![Original light workspace](screenshots/cobalt/before/ws_light.png) | ![Cobalt light workspace](screenshots/cobalt/after/workspace-light.png) |

### Clipped buttons and popup rendering

| Before | After |
|---|---|
| ![Clipped native unsaved prompt](screenshots/cobalt/before/unsaved_dark.png) | ![Production save prompt](screenshots/cobalt/after/unsaved-dark.png) |
| ![Original expanded analyzer dropdown](screenshots/cobalt/before/analyzer_popup_dark.png) | ![Production expanded analyzer dropdown](screenshots/cobalt/after/analyzer-popup-dark.png) |

### Brand and interaction states

| Area | Dark | Light |
|---|---|---|
| Start page | [capture](screenshots/cobalt/after/start-dark.png) | [capture](screenshots/cobalt/after/start-light.png) |
| About | [capture](screenshots/cobalt/after/about-dark.png) | [capture](screenshots/cobalt/after/about-light.png) |
| Toolbar normal / hover / pressed | [normal](screenshots/cobalt/after/toolbar-dark.png) · [hover](screenshots/cobalt/after/toolbar-hover-dark.png) · [pressed](screenshots/cobalt/after/toolbar-pressed-dark.png) | [normal](screenshots/cobalt/after/toolbar-light.png) · [hover](screenshots/cobalt/after/toolbar-hover-light.png) · [pressed](screenshots/cobalt/after/toolbar-pressed-light.png) |
| Independent tab close hover | [capture](screenshots/cobalt/after/tab-close-dark.png) | [capture](screenshots/cobalt/after/tab-close-light.png) |
| Long filename | [capture](screenshots/cobalt/after/unsaved-long-dark.png) | [capture](screenshots/cobalt/after/unsaved-long-light.png) |
| Don't Save hover / pressed | [hover](screenshots/cobalt/after/unsaved-hover-dark.png) · [pressed](screenshots/cobalt/after/unsaved-pressed-dark.png) | [hover](screenshots/cobalt/after/unsaved-hover-light.png) · [pressed](screenshots/cobalt/after/unsaved-pressed-light.png) |
| Warning / error | [warning](screenshots/cobalt/after/warning-dark.png) · [error](screenshots/cobalt/after/error-dark.png) | [warning](screenshots/cobalt/after/warning-light.png) · [error](screenshots/cobalt/after/error-light.png) |
| View menu | [capture](screenshots/cobalt/after/view-menu-dark.png) | [capture](screenshots/cobalt/after/view-menu-light.png) |
| Target / theme / device dropdowns | [target](screenshots/cobalt/after/target-popup-dark.png) · [theme](screenshots/cobalt/after/theme-popup-dark.png) · [device](screenshots/cobalt/after/device-popup-dark.png) | [target](screenshots/cobalt/after/target-popup-light.png) · [theme](screenshots/cobalt/after/theme-popup-light.png) · [device](screenshots/cobalt/after/device-popup-light.png) |
| Settings / new project / project options | [settings](screenshots/cobalt/after/settings-dark.png) · [new](screenshots/cobalt/after/new-project-dark.png) · [options](screenshots/cobalt/after/project-options-dark.png) | [settings](screenshots/cobalt/after/settings-light.png) · [new](screenshots/cobalt/after/new-project-light.png) · [options](screenshots/cobalt/after/project-options-light.png) |
| Context menu | [capture](screenshots/cobalt/after/context-menu-dark.png) | [capture](screenshots/cobalt/after/context-menu-light.png) |
| Component states, including disabled | [gallery](screenshots/cobalt/components/showcase-dark.png) | [gallery](screenshots/cobalt/components/showcase-light.png) |
| 150% long-name dialog | [capture](screenshots/cobalt/scale-150/unsaved-long-dark.png) | [capture](screenshots/cobalt/scale-150/unsaved-long-light.png) |
| 150% expanded dropdown | [capture](screenshots/cobalt/scale-150/analyzer-popup-dark.png) | [capture](screenshots/cobalt/scale-150/analyzer-popup-light.png) |

The `scale-150` directory also contains complete workspaces, toolbars, tab-close hover,
About, warning/error, View menu, theme dropdown, and destructive hover/pressed captures
in both themes. Logical workspace size is 1440×900; physical output is 2160×1350 at 150%.

### Real simulation and engineering panels

![Halted firmware with actual watch/register values and recorded signals](screenshots/cobalt/after/debug-halted-dark.png)

[Live dark](screenshots/cobalt/after/debug-live-dark.png) ·
[Live light](screenshots/cobalt/after/debug-live-light.png) ·
[Halted light](screenshots/cobalt/after/debug-halted-light.png).

These were captured after building the demo, starting Renode, reaching `main`, running
the CPU, sampling `g_ticks` / `g_seconds`, and halting. Acquisition rates are measured
by the application; the requested 200 Hz is not claimed as the achieved rate.

## Verification

Final automated results are recorded in [TEST_RESULTS.md](TEST_RESULTS.md). This
distinguishes the offscreen regression suites from the actual X11 screenshot/interaction
review. The full suite includes real toolchain, simulator and FreeRTOS coverage.

New regressions cover Save/Discard/Cancel/Escape/window close; Enter and focused buttons;
failed writes; multi-file cancellation; cancelled exit/project close; long filenames and
translated labels at enlarged fonts; dialog deletion; editable and ordinary dropdown
navigation; popup bounds/theme refresh; SpinBox stepping; action-icon modes/DPI;
start-page theme changes; and analyzer Value-column visibility.

Existing tests continue to cover tab geometry/close controls, unsaved protection,
layout reset and restart persistence, View check synchronization, hover/completion
dismissal on deactivation/minimization/Escape/context change, stale response suppression,
and engineering workflows. Reset remains layout-only; no factory reset was introduced.

### Quality review and limits

| Gate | Evidence / remaining limit |
|---|---|
| Identity, small sizes and monochrome | SVG size board inspected at all required sizes; desktop format exports checked |
| Composition, hierarchy and colour | Both full workspaces inspected; distinct but connected surfaces and semantic action colours |
| Type, geometry and padding | Shared fonts preserved; long-label tests and 100%/150% actual renders inspected |
| Toolbar, tabs and interactions | QtTest hover/press captures; independent close state and existing geometry regressions |
| Dialogs and dropdowns | Actual expanded/modal captures, mouse and keyboard tests, deletion checks |
| Engineering data | Real Renode watch/register/waveform captures; narrow signal-list Value-column test |
| Accessibility | Measured palette contrast, text labels/tooltips, focus and keyboard tests; no full screen-reader audit |
| Linux / DPI | X11/Xvfb at 100% and 150%; no compositor/window-manager decorations in these captures |
| Hardware | Physical probes, flashing and board debugging were not exercised; simulator tests are not hardware validation |
| Other OSs | Windows/macOS exports supplied, but native shell integration, signed bundles and GUI rendering were not run there |
| Desktop shell | Linux desktop entry installed and syntax-validated; dock/taskbar cache presentation and mixed-monitor DPI transitions remain unverified |
| Localization | Long German button text tested; no complete translation or RTL localization was introduced |

## Reproduce and extend

```sh
./run.sh
./run.sh --install-command
./run.sh --install-desktop
.venv/bin/python -m forgem.ui.showcase
.venv/bin/python -m forgem.ui.showcase --shots shots/components
.venv/bin/python scripts/export_brand.py
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python scripts/capture_ui.py --out shots/review --theme dark
QT_SCALE_FACTOR=1.5 QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 2600x1600x24' \
  .venv/bin/python scripts/capture_ui.py --out shots/review-150 --theme light
```

For live debugger evidence, add `--renode /path/to/renode debug-live debug-halted`.
These optional scenes require the installed compiler, GDB and complete Renode package.
They refuse to produce a live capture if no real samples arrive.

Add colours to `Palette` in both themes; add icons to the existing Lucide map with a
semantic role. Use the message helpers and shared control rendering. Extend the gallery
with production widgets, then inspect both themes and interaction states. See
[DESIGN.md](../DESIGN.md) for component contracts and preserved workspace/popup rules.

The complete changed/new file inventory is in [UI_CHANGED_FILES.txt](UI_CHANGED_FILES.txt).
This phase is local, documented as Unreleased, and has not created a release or pushed
these changes to the public repository.

## Design references reviewed

Primary product documentation was used for workflow and hierarchy study, not copied
branding or assets: Keil µVision User Interface/Debug Windows, IAR Embedded Workbench
IDE/C-SPY guide, SEGGER Embedded Studio Graphical Debugger, CLion New UI, Zed Getting
Started and VS Code User Interface. Lucide's own license and Qt's QComboBox documentation
were consulted for asset and popup behaviour. The product-specific decisions above
remain ForgeM's own.
