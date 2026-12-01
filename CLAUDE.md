# ForgeM development contracts

Read `DESIGN.md` and `docs/development/ui-quality-standard.md` before UI work.
Apply the user's premium-ui skill when it is available.
Preserve existing engineering behavior and unrelated working-tree changes.

Track acceptance evidence in `docs/development/PRODUCTION_READINESS_QUEUE.md`.
Start every session with `python3 scripts/task_queue.py next`: `.forgem/development/tasks.json`
is the queue for the platform directive. Update a task's status and evidence in the same change
as the work, then run `python3 scripts/task_queue.py render` (a test fails on a stale roadmap).
Never push to GitHub without the user's explicit go-ahead for that push.
Keep `docs/development/product-capabilities.md` (what really works, with evidence),
`known-issues.md` and `release-readiness.md` current in the same change as the feature.
Do not call a feature verified merely because a widget exists or a page loads.
Use private `FORGEM_CONFIG_DIR` profiles and Xvfb for real rendered QA.

Documentation sources live in `docs/`. Build with `scripts/build-docs.sh`.
Generated `documentation-site/` is ignored and bundled by the Debian builder.
Keep Help route IDs in `forgem/docs_site.py` stable. Never restore QTextBrowser
as the Help renderer or add network assets to installed Help.

Run relevant tests, strict docs validation and the real Help DOM verifier.
Packaging changes also require clean installed-package checks.
Keep physical hardware claims separate from simulator evidence.
Never disable WebEngine's sandbox or expose Python objects to documentation scripts.
Do not install Python dependencies as root in package maintainer scripts.

## Global precision rules (added 2026-11-30)

These are permanent; a change that breaks one of them is incomplete even if its
own widget looks right.

- **Spacing is a token.** Adjacent controls are separated by `design.SPACE`; a field
  and its action button use `widgets.field_row()`. `setSpacing(0)` is only valid
  for a vertical panel stack. Do not trust `QFormLayout.spacing()` (it can be -1);
  `ForgeStyle.layoutSpacing()` supplies the fallback.
- **Dialogs size to content.** No remembered pixel heights, no fixed-width buttons
  for text labels.
- **State before widgets.** A view whose controls depend on several facts gets a
  pure model first (see `forgem/ui/analyzer_state.py`); every control is derived
  from the same snapshot and impossible states stay unrepresentable.
- **Generations for async.** Every context change (session, frame, project, popup
  owner) invalidates in-flight requests; stale replies must be dropped, not shown.
- **Honest engineering values.** Missing values are labelled with the real reason;
  never fabricate a number, a task state, or a measurement.
- **Icons are vector, aligned and optically balanced.** Overflow is a designed
  ellipsis (`dots`), not three periods. Check `more`, `help` and transport icons
  when touching `icons.py`.
- **Real evidence.** Debugger/inspection changes need a real-GDB run when the
  toolchain is present, and UI changes need an actual render; mocked MI or a
  screenshot of a mockup is not enough.
- **Complete before exposure.** Windows are styled and laid out before `show()`.
  Never mask a flash with a delay, an animation or a deferred restyle. Slow facts
  fill rows in place and never block the GUI thread. Prove flicker fixes with
  `scripts/verify_render_stability.py` (intermediate frames), not a final screenshot.
- **Scope is never guessed.** Autos/current-context rows come only from frame
  variables or ELF data objects. Globals never go in Locals. Source text is never
  sent to GDB, and only successful reads are cached.

Use `ControlFlowLayout` for wrapping instrument groups, `StateButton` for changing
labels, and `icon_button` for Help/overflow actions. Test state transitions and
intermediate geometry. Never read a frame before its selection is acknowledged,
reuse deleted GDB object names, recursively retry empty frames, or poll the whole
Globals catalogue on expansion. RTOS readers must cancel between requests.

## Module integration, gutter and breakpoint rules

- Update `docs/development/ui-module-registry.md` whenever a UI module is added.
  Run `python scripts/check_ui_contracts.py`; an exception needs an exact expression,
  occurrence count and concrete reason in `tests/fixtures/ui-contract-exceptions.json`.
  Do not blanket-exempt a new module or move a color literal to evade the check.
- Reuse the shared `EditorTabs` gutter capacity and `gutter.geometry()` lanes.
  Marker state never changes viewport margins. Tab activation never recalculates
  per-file gutter capacity. Test intermediate Move/Resize/Show/Paint events.
- Breakpoint intentions belong to `BreakpointManager`; GDB numbers belong only to
  its session installations. New UI must not maintain an independent breakpoint list.
  Queue mutations while running, require acknowledgements, invalidate stale replies
  and preserve previous configuration after a rejected edit.
- Temporary requests configured before startup must survive attach, but never
  persist between sessions. Run to Cursor must resolve before continuing and clean
  up at any following stop.
- RTOS graphs derive controls from `rtos_graph_state`; Clear History clears observations,
  never the target. Names require a verified TCB offset. Never label sample shares as
  CPU utilization or observed task changes as a complete scheduler trace.
- Help icon semantics belong to `docs_site.PAGE_ICONS`; bundle local assets and
  validate the actual navigation and search rendering.
  Help menu entries reuse the icon of the page they open, and no two entries share one.

## Preferences, tools and component states

- Add a preference only to `preferences.CATEGORIES`, and only if the application reads it;
  give it a description and keep its restart flag honest. Project-specific settings
  belong in Project › Options.
- Tool knowledge (names, versions, packages, sources) lives in `core/tools.py`. The UI
  derives one primary action from state and ownership; never modify a tool ForgeM did
  not install, never run downloaded scripts as root, never fake progress.
- Show status with `StatusChip`, numbers with `widgets.Stepper` (never `NoButtons`),
  and add every new shared component and its states to the gallery in `ui/showcase.py`.
- Command names are unique per category and point at their own Help page; regenerate
  `docs/reference/commands.md` with `scripts/gen_commands_doc.py` after changing them.
