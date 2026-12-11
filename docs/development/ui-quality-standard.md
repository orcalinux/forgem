# ForgeM UI quality standard

This is the acceptance contract for every user-facing component. The repository `DESIGN.md`
says how ForgeM looks (tokens, icons, variants). This file says what a component
must guarantee before it ships, and how that is proven. Pull requests that add or
change UI follow both, and the tracked queue
(`docs/development/PRODUCTION_READINESS_QUEUE.md`) records the evidence.

## 1. Evidence rules

- A visual claim needs a real render of the production component: the IDE through
  `scripts/capture_ui.py`, or the gallery through `python -m forgem.ui.showcase --shots`.
  Mockups and generated images are never evidence.
- An interaction claim (hover, press, activation, popup, dismissal) needs an
  event-level test with QtTest or real input events. A settled screenshot does not
  prove that nothing moved in between.
- Capture scripts and tests use a private `FORGEM_CONFIG_DIR`. They never read or
  write the user's settings.
- Never weaken an assertion to make a test pass. Fix the component, or record the
  defect in the queue.

## 2. Component contract

Every shared component defines, and keeps:

| Property | Requirement |
|---|---|
| Geometry | Default, minimum usable and preferred size come from font metrics plus `design.SIZE`/`SPACE` tokens. |
| Text | Fits without ellipsis when space allows. When it must be elided, the full text is in the model and in a tooltip. |
| Padding | From tokens. Text never touches a border. |
| Icons | Size from `icons.SIZES`; optically centred in a fixed slot. |
| States | Normal, hover, pressed, checked/selected, focus and disabled are all defined. |
| Stability | No state changes the size, padding, border width, font weight or position of anything. |
| Keyboard | Reachable and operable; focus is visible. |
| Theme | Correct in dark and light; recolours on a live theme switch (`retheme()` or a style sheet). |
| Scale | Correct at 100% and 150%, with no physical-pixel assumptions. |
| Accessibility | Has an accessible name; status is never conveyed by colour alone. |

Components with popups also define sizing, anchoring, screen-edge handling,
selection indicator, keyboard navigation, dismissal and long-text behaviour.
Components with inner buttons reserve the buttons' space at all times.

## 3. Stable interaction geometry

- Hover, press and focus change colour, opacity or an inset surface. They never
  change layout.
- Something that appears on hover (a tab's close ×) has its space reserved from the
  start and is painted, or shown at a stable position. Showing it must not trigger
  a relayout.
- Do not create, destroy or reparent child widgets on activation. Editor tabs keep
  one `TabCloseButton` per tab for the tab's whole life.
- A hover surface stays inside its owner, inset from the owner's edges and clear of
  its neighbours.
- One shape model per component: one radius rule and one border width in every
  state.

Proof: `tests/test_ui_production.py` records tab and close-button rectangles
through activation, insertion, hover and close-hover, and fails on any transient
displacement.

## 4. Content-aware sizing

- A text-bearing control never gets `setFixedWidth`/`setFixedSize`. Use a minimum
  derived from `sizeHint()` and font advance (`widgets.fit_button`).
- Fixed sizes are allowed for icon-only controls and deliberately uniform slots.
- Test with long content on purpose: long file names, long labels, translated-length
  strings and technical values.
- Never fix clipping by shrinking the font.

## 5. Dropdowns and popup lists

- `DialogPolisher` gives every production `QComboBox` the shared `ComboPopupDelegate`
  and `PopupFrame`. Do not style combo popups one by one.
- Popup width = max(field width, widest item text + text padding + icon + check
  gutter + scroll bar when shown + frame). It is recomputed when the model, font,
  theme or screen changes.
- The popup is clamped to the available geometry of the field's screen. It opens
  upward or shifts left when needed and stays anchored to the field.
- A row shows a tooltip only when its text is actually elided.
- Keyboard selection, editable input and signals are Qt's own and must keep working.

Proof: `test_debug_and_release_popup_uses_content_width`,
`test_long_item_expands_popup_and_short_item_does_not` and
`test_popup_tooltip_only_when_the_row_is_elided`.

## 6. Text elision and tooltips

- File paths use middle elision, which keeps the file name and extension.
- Names (tabs, tree rows) are elided only when the space is really too small; a tab
  is never narrower than its `tabSizeHint` (`test_tabs_are_never_narrower_than_their_hint`).
- A tooltip belongs to the item under the pointer and shows the full original text.
- Transient popups follow DESIGN.md › Transient popups: anything that shows content
  late takes a `transient.token()` first, so a stale answer can never reopen a
  dismissed popup.

## 7. Icons

- Action icons are Lucide at the shared 1.8 stroke; semantic colour only on
  engineering actions (DESIGN.md › Icons).
- File and folder icons come only from `forgem/ui/filetypes.py`: `file_icon(path)`
  and `folder_icon(name, expanded)` classify the file, and the painters in `icons.py`
  draw it. Do not pick file icons anywhere else.
- A file-type tile fills the 24-unit grid (`QRectF(1.5, 1.5, 21, 21)`, radius 5).
  Folders are stretched to the same box. Rendered sizes: 22 px in the Project tree,
  18 px in editor tabs and search results.
- Classification is conservative: a file is marked startup or RTOS only from a
  reliable name, never a guess.

Proof: `tests/test_filetypes.py` (registry, distinct rendered silhouettes, open and
closed folders at production size) and the real tree captures.

## 8. Editor tabs

Slots, left to right: padding, file icon, gap, name, gap, close button, padding,
all reserved by `tabSizeHint` (DESIGN.md › Editor tabs). The close button is
neutral, turns red on its own hover, and is stronger when pressed; the tab itself
never turns red. Every close command goes through `EditorTabs.resolve_unsaved`.

Proof: `tests/test_ui_production.py` and `tests/test_tab_commands.py`.

## 9. Editor zoom

Zoom changes only the editor font (gutter, markers and selections follow it), stays
within safe limits, persists, and resets to the configured size. It never dirties
the document, clears undo, moves breakpoints or scales the rest of the application.
Ctrl+wheel zooms; a plain wheel scrolls.

Proof: `tests/test_editor_zoom.py`.

## 10. Keyboard shortcuts

- Every command lives in the action registry with a stable identifier, tooltip,
  status text, icon and documentation reference.
- Defaults follow common IDE conventions: Ctrl+F/H, F3/Shift+F3, Ctrl+G,
  Ctrl+Shift+F/H, Ctrl+W, Ctrl+Tab, Ctrl+Shift+T (reopen), Ctrl+Shift+P (palette),
  Ctrl+Alt+T (theme).
- No two registered actions share a shortcut
  (`test_shortcut_defaults_are_unambiguous`). User reassignment refuses conflicts.
- `docs/user-guide/keyboard-shortcuts.md` is updated with any change to the defaults.

## 11. Visual verification matrix

| Check | How |
|---|---|
| Dark and light, 100% | `xvfb-run -a -s '-screen 0 1600x1000x24' .venv/bin/python scripts/capture_ui.py --out <dir> --theme dark` (then `light`) |
| 150% | the same with `QT_SCALE_FACTOR=1.5` and a 2600×1600 screen |
| Component families | `python -m forgem.ui.showcase --shots <dir>` |
| 125%, 200%, Wayland, multi-monitor | run on real hardware when available, otherwise record them as unverified in the queue |

Look at the result zoomed in. Check edges, centring, clipping and both themes.

## 12. Regression expectations

Before a UI change is merged:

1. Run the full suite: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -p no:cacheprovider -rs`.
2. Add an event-level test for any new interaction, and a geometry test for any new
   component with states.
3. Capture the affected surface in both themes, and attach before and after images.
4. Update the queue row with the test name or capture path.

## 13. Layout and spacing system (added 2026-11-30)

Spacing comes from `design.SPACE`, never from guesses at a call site:

| Token | Use |
|---|---|
| `SPACE["xs"]` (4) | inside one composite control |
| `SPACE["sm"]` (6) | adjacent compact controls in a row |
| `SPACE["md"]` (8) | field plus its own action button; the default layout gap |
| `SPACE["lg"]` (12) | between related control groups |
| `SPACE["xl"]` (16) | section margins |
| `SPACE["xxl"]` (24) | structural separation |

Rules:

- A field and its Browse/Clear/Help action always use `widgets.field_row()`. Never
  rely on the parent layout's spacing: `QFormLayout.spacing()` can be -1 and the
  nested row then inherits 0 px.
- `ForgeStyle.pixelMetric(PM_Layout*Spacing)` and `ForgeStyle.layoutSpacing()` fall
  back to `SPACE["md"]` whenever Qt reports -1, so a nested layout never collapses.
- `setSpacing(0)` is only for vertical panel stacks (a tree above its toolbar);
  horizontal control rows use a token.
- A dialog sizes to its content (`adjustSize()`/`sizeHint`), never to a remembered
  pixel height.

Proof: `test_field_row_keeps_the_action_apart`, `test_new_file_dialog_is_content_sized`.

## 14. State models (added 2026-11-30)

Any view whose controls depend on more than one fact gets a pure state model
before it gets widgets:

- `forgem/ui/analyzer_state.py` is the reference. Link (disconnected / no channel /
  connected), target (unknown / starting / running / halted), acquisition (idle /
  active / failed) and view pause are independent dimensions; `derive()` returns
  every button text, icon, enabled flag, tooltip and empty state from one snapshot.
- No UI code keeps its own private copy of a fact that another control also shows.
- Impossible combinations must be unrepresentable: Pause View is enabled only while
  acquisition is active, so it cannot look active next to "Not connected".
- A failing background worker must release its claim/state as well as report the
  error; the next Start must be a real Start, not a silent unlock.
- Destroying a context (session end, frame change, project close) bumps a generation
  counter; asynchronous replies from an older generation are dropped.

Proof: `tests/test_ui_precision.py` (state), `test_debugger_variables::test_stale_answers_do_not_fill_the_new_frame`.

## 15. Engineering inspection (added 2026-11-30)

- Values are only ever the debugger's own. Missing data is labelled with the real
  reason (`optimized out`, `not in scope`, `unavailable`, `no debug information for
  this frame`, `none in this function`) - never a fabricated number.
- Locals and arguments are read automatically for the selected Call Stack frame;
  selecting another frame replaces them, it never merges two scopes.
- Complex values expand lazily through GDB variable objects, which are deleted
  after use. Do not poll every symbol in the ELF.
- Formatting is type-aware: hex width from the declared integer width, two's
  complement for signed narrow types, and char suffixes (`3 '\003'`) stripped.
- The debugger path is verified against real GDB where the toolchain exists
  (`tests/test_debugger_variables.py::test_real_gdb_fills_the_inspector`); mocked MI
  alone is not evidence of the end-to-end workflow.

## 16. Responsive controls and asynchronous inspection

- Instrument bars group related controls with `layouts.ControlFlowLayout`. A group
  stays intact; groups wrap when their content no longer fits. Width is measured
  from production widgets, never a device-name breakpoint.
- State labels use `widgets.StateButton`: measure with Qt's mnemonic text metrics,
  reserve the widest label and keep the same icon slot.
- Help and overflow use `widgets.icon_button`. Its hit target is font-aware, its
  hover surface is inset, its focus border is reserved, and overflow has no second
  native arrow or hidden arrow padding.
- Wait for successful `-stack-select-frame` before issuing variable requests.
  Every selection and refresh has a generation; failed and empty frames terminate
  the read instead of recursively refreshing.
- Expand members lazily. Resolve each child's expression through GDB's
  `-var-info-path-expression` before deleting the temporary variable object.
  Never treat a temporary `forgem_N.member` name as a C expression.
- Opening a symbol catalogue must not evaluate every entry. Read the selected
  global only. Do not treat linker names for function statics as valid expressions.
- Reject explicit writes and calls in automatically evaluated watches. This is a
  conservative C-expression guard, not a general C++ side-effect proof.
- Cancel an RTOS reader between requests as well as ignoring its final stale
  callback. A transport error and absent kernel symbols are different states.
- Stop never waits on the GUI thread for live sampling: `request_stop()` ends
  the run at once, the worker closes the side channel in the background, and
  the `closing` fact drives the status line while Start stays available.
  Session end takes precedence over the transitional closing status.
- Custom-painted explanations use measured wrapped text height. Never reserve an
  arbitrary two-line rectangle for text that can become four lines in a narrow dock.

Proof: `test_debugger_variables.py`, `test_ui_precision.py`; real acquisition
states are captured by `scripts/capture_ui.py ... analyzer-states --renode <path>`.

## 17. Fields, section rows and derived controls (second precision pass)

- A text field that must show a known value (an address, a register name) uses
  `widgets.FittedLineEdit(text, sample=...)`. Its minimum width comes from the
  style's `sizeFromContents(CT_LineEdit)`, so style-sheet padding and the frame are
  counted. Never write `fontMetrics().horizontalAdvance(text) + <guess>`: that
  guess clipped the Memory address to `:20000000`.
- Instrument and inspector bars build their groups with `layouts.control_group()`
  inside a `ControlFlowLayout`. Wrapping happens between groups, never inside one.
  Pass `stretch=` to the field that should take a wrapped row's spare width.
- A search field shares a row only when its whole placeholder still fits at the
  narrowest supported dock width (300 px). Otherwise it gets its own full-width row
  (Peripherals). Disable a search field while there is nothing to search; do not
  hide it, because hiding shifts the layout.
- Section header rows in inspectors (Arguments, Locals, Watch, Globals) are spanned
  rows painted by `widgets.SectionRowDelegate`: a bold title plus a muted note in
  the remaining row width. Do not put explanatory notes in a narrow data column.
- A label in a docked panel that can be long is an `ElidedLabel`, or is split into
  short facts that a flow layout can wrap. A single non-wrapping label sets the
  panel's minimum width and widens the whole dock column.
- Control state is re-derived whenever one of its input facts changes, not only on
  user actions. Example: the analyzer's `_tick()` re-applies the controls when the
  first samples arrive, so Clear/Export cannot stay disabled during acquisition.
- Rebuilding a list (frame change, filter) restores the user's selection by a
  stable key, such as the expression, never by item identity, and preserves values
  the user explicitly asked for, within a bound.
- Default dock sizes are applied when the panels are actually on screen. Sizes
  applied to hidden docks are discarded by Qt.
- A placeholder that lists examples is an `widgets.AdaptiveLineEdit` with variants
  from most to least detailed. It shows the longest variant that fits and never
  cuts an example mid-word ("Add signal: g_cou…" at 150 %). The shortest variant is
  the field's minimum width, and the full list stays in the tooltip.
- A form field that applies only in one mode is disabled while another mode is
  selected, not hidden, so the form keeps its rows. Project Options › Debug
  disables Server host and "Reset and load the program after attaching" while
  the GDB server is started by ForgeM. Help text for a form row lives in
  `tips.FIELDS`, so both the label and the field get the tooltip.

Proof: `test_ui_precision.py` (memory bar at 300/400/700 px, peripheral bar, first
samples enable Clear/Export), `test_debugger_variables.py` (section notes span the
row, a read global survives frame changes, RTOS panel width and room for tasks),
`test_ui_polish.py` (default split after a project opens),
`test_external_attach.py` (attach fields follow the server mode),
`test_code_intel.py` (every dialog field has help).

## 18. Window presentation and current-context inspection (added 2026-11-30)

Window presentation:

- A window is complete before it is exposed. Dialog spacing, button roles and
  sizes are prepared in `ForgeStyle.polish` via `DialogPolisher.prepare()`, so
  `show()` never paints a half-styled layout and then corrects it. Do not apply a
  stylesheet, palette or layout change from `showEvent` or a deferred timer.
- Never hide a rendering defect with a delay, an animation or `setUpdatesEnabled`
  across an event loop. Fix the order of initialization instead.
- A dialog that gathers slow facts (tool versions, probes) shows its final layout at
  once, fills rows in place as answers arrive, and never blocks the GUI thread:
  probes run as `QProcess` and closing kills them without waiting
  (`ui/diagnostics.py`).
- A worker `QThread` is never a child of a window that can close while it runs: Qt
  aborts the process when a running thread is destroyed with its parent. Read-only
  work (tool detection) starts with `DetectWorker.start_detached()` and delivers to a
  bound method of the window, never a lambda, so a late result reaches nobody.
  Work that changes things (installs) is cancelled and the window closes when it stops.
- An embedded web view sets `QWebEnginePage.setBackgroundColor()` to the active
  documentation background before its first load, and an early document script sets
  the root background and `color-scheme` before the stylesheet arrives. The view,
  page and profile are created once per Help window; navigation reuses them.
- Between two pages the reader keeps the previous page (a snapshot) or a themed
  loading surface until the new page reports fonts ready plus two animation frames.
  The surface is generation-checked, polled only while visible, and lifts after
  `READY_FALLBACK_SECONDS` following `loadFinished`, so a failed load can never
  leave the reader covered. That deadline is a Qt timer, not a check inside a
  `runJavaScript` reply: a reply can be lost, and nothing may wait on it forever.
  Missing pages redirect to the themed `404.html`.

Current-context variables:

- **Autos** lists names from the current line ±2 that GDB reports for the frame or
  that are data objects in the ELF, at most eight. Source text is never sent to GDB;
  only plain names are read.
- Scope is never guessed. Arguments and locals come only from the frame;
  globals and statics only from the ELF. A global is never inserted into Locals.
- Automatic reads of globals/statics are limited to addresses inside loaded image
  sections below `0x40000000`. Anything else requires an explicit selection.
- Variable reads are keyed by (generation, expression, children). Identical
  in-flight reads are coalesced. Only successful answers are cached; a failed or
  unsent read is forgotten so that a retry reaches GDB.
- Placeholders in value cells ("select to read", "in function") use the muted
  colour, carry an explanatory tooltip, and fit the Value column, which is sized
  from font metrics and re-sized on font change.

Proof: `scripts/verify_render_stability.py` samples native X11 frames every 16 ms
while dialogs, a floating inspector and Help open, navigate, go back and forward,
follow an anchor, hit a missing and a refused page, restore from minimized, switch
theme and reopen. It fails on white frames in the dark theme, black frames after the
application has painted, renderer recreation and a reader that never uncovers.
`test_render_stability.py`, `test_context_variables.py` and
`test_debugger_variables.py` (coalescing, retry after failure, placeholder fit,
real-GDB `s_queue`) are the regression tests. A sample taken before the window's first paint is a
capture limit, not evidence about the compositor.

## 19. Module compliance, gutters and breakpoints

Every UI module belongs in the [module registry](ui-module-registry.md), including
its component adoption, state owner, keyboard behavior, Help route, tests and
verification limits. `scripts/check_ui_contracts.py` scans recursively for local
QSS, color literals, literal layout spacing and fixed geometry. Exact documented
exceptions permit real icon slots, frame/divider pixels, measured columns and
developer stress fixtures; they are not a general exemption for future code.
The test suite rejects new patterns and stale exceptions.

Gutters use independent breakpoint, execution, number and diagnostic lanes from
`ui/gutter.py`. All open editors share a minimum three-digit number capacity.
Capacity grows for a larger document and does not shrink during activation or
tab closure. Font/zoom changes update every editor. No lane is added or removed
because of marker state. Line numbers select text; only the breakpoint lane
toggles a breakpoint. Do not paint unsupported folding controls.

Breakpoint configuration and current installation are different data. Only the
central manager may mutate them. UI displays requested configuration plus the
actual saved/queued/pending/installed/error/source-changed status. Mutations wait
for a halted target and serialize over MI. Failed edits restore acknowledged
configuration; failed rollback is reported. Generation checks prevent late replies
from an old session changing the current one. A moved marker is never silently
reinstalled into an old binary.

Test temporary startup requests, condition rejection, disabled configuration,
queued edits, persistence without debugger IDs, source remapping, and failed
Run to Cursor resolution. Use real GDB when available. A simulator accepting
hardware breakpoint/watchpoint commands does not establish real probe support or
hardware comparator limits.

Graph toolbars use inset `ControlFlowLayout` groups and state-derived `StateButton`
controls. Test disconnected, ready, halted/running acquisition, failed acquisition,
retained recording and cleared-history states. A Clear History action must never
send a hardware reset. TCB names require metadata; unknown offsets display an address.

Documentation icons are centralized in `docs_site.PAGE_ICONS` and locally bundled.
Verify the navigation icon itself, not just an asset file's existence.
Every IDE Help menu entry that opens a documentation page uses that page's
`PAGE_ICONS` icon, and no two Help menu entries share an icon; a repeated generic book
is a defect (`test_help_menu_icons_are_distinct_and_match_the_documentation_pages`).

## 20. Preferences, tools and status (added 2026-12-01)

A preference exists only if the application reads it; `test_every_preference_is_read_by_the_application`
enforces this. Every row has a label, a one-line description and a category Help route. A value that
needs a restart says so only while it differs from the running value. Cancel discards every pending
change; Reset Category touches only its page; Restore Defaults asks first and keeps recent projects.

List rows that may be built before their view is shown (category sidebars, tool lists) set an explicit
size hint from font metrics and `SPACE` tokens. Otherwise Qt measures them at a fallback size and the
rows collapse when the dialog opens straight onto a page.

`widgets.Stepper` keeps Qt's spin buttons and hides them through the theme (zero width). Do not use
`QAbstractSpinBox.NoButtons` with stylesheet button rules: the stylesheet style then sizes the inner line
edit to one pixel and the number disappears. The stepper tests measure the drawn digits, not just the value.

Command names are unique within a menu category; the keymap lists commands by name, and two
identical names cannot be told apart (`test_keymap_never_lists_two_commands_with_one_name`).
Each command's Help topic is its own guide when one exists, never a generic landing page.

Status is a `StatusChip`: an icon and a word, never colour alone and never a progress bar used as a
label. Progress appears only while work runs, takes the place of the detail text without moving the row,
and is indeterminate when the real fraction is unknown. A tool row shows one primary action derived
from its state and ownership; everything else lives under More. ForgeM never removes or modifies a tool
it did not install.

Focus rings appear for keyboard navigation only. Automatic and mouse focus draw no ring; text fields keep
their editing border. Menu and menu-bar hover must differ clearly from the surface in both themes
(`test_component_states.py`).
