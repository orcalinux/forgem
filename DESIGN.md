# ForgeM design system — "Cobalt"

ForgeM has one visual language. It is defined in code, and every widget takes its look from there.

| File | What it holds |
|---|---|
| `forgem/ui/design.py` | **Tokens**: the dark and light palettes, spacing, corner radii, component sizes, type sizes, the font stacks, and the loader for the bundled fonts. |
| `forgem/ui/themes.py` | **Themes**: builds a `Theme` from a palette, applies the Qt palette and the interface font, writes the sub-control glyphs and generates the application style sheet. `control_metrics()` derives control heights and padding from the font. |
| `forgem/ui/widgets.py` | **Shared components**: `DockHeader`, `ElidedLabel`, `EmptyState`, `flat_tree` / `InspectorTree` / `RowDelegate`, `menu_section`, `set_state`, `style_button_box`, `polish_spin_box`, `DialogPolisher`. |
| `forgem/ui/layouts.py` | `ControlFlowLayout` wraps instrument groups by their measured content width. |
| `forgem/ui/tabs.py` | `ModernTabBar` (painted editor tabs), `TabCloseButton`, `_TabCorner`. |
| `forgem/ui/icons.py` | The icon family: bundled Lucide SVGs, recoloured and rendered at the exact size and scale asked for. |
| `forgem/ui/showcase.py` | A developer-only window with every control family in its states, built from the production components. |
| `forgem/ui/transient.py` | The popup lifecycle. |
| `forgem/ui/message.py` | `ForgeMessage`, semantic notices and confirmations, safe Save / Don't Save / Cancel, font-aware button sizing. |
| `forgem/ui/assets/brand/` | Wireline M SVG sources: application tile, light and dark marks, monochrome mark. |
| `forgem/ui/actions.py` | Stable command metadata, shared QAction lookup, command search, shortcut validation and reference. |
| `forgem/ui/help.py`, `forgem/docs_site.py`, `docs/` | Lazy isolated WebEngine Help; MkDocs sources generate the bundled offline site. |

No other module should contain a colour literal or a hand-picked size. `tests/test_ui_design.py` checks palette contrast and `tests/test_ui_redesign.py` checks the shared geometry. To find a stray literal:

```sh
grep -n "#[0-9a-fA-F]\{6\}" forgem/ui/*.py
```

New interface colours belong in `design.py`. Brand SVGs hold fixed distribution colours;
icon recolouring and theme-generated glyphs use the semantic palette.

## Art direction

Cobalt is a cool graphite workspace with a Wireline M identity. The open-line monogram
uses a single round-ended stroke, blue on navy, informed by BootWire's restrained mark.
See [the concept study](docs/brand/README.md).

- **Calm surfaces.** Three greys a few steps apart (chrome, panel, editor) separate regions. There are no boxes around panels; a 1 px divider is enough.
- **The editor is the centre.** It is the lightest surface in the dark theme (white in the light one); everything around it is quieter.
- **Separate brand, interface and action colours.** Cobalt marks focus and selection.
  Filled buttons use a darker cobalt with white text. Engineering actions have stable
  semantic hues; ordinary file and navigation actions remain neutral.
- **Dense but legible.** 24 px rows, 28 px controls, 35 px headers. The interface uses Inter, technical values use JetBrains Mono.
- **Precision over decoration.** No glass, glows or large interface radii. The application
  icon uses a flat navy tile; working surfaces stay quiet.

## Colour

Colours are **semantic**: the name says what the colour is for, never what it looks like.

| Token | Dark | Light | Used for |
|---|---|---|---|
| `editor` | `#191A20` | `#FFFFFF` | code editor, logs, content |
| `panel` | `#15161B` | `#F6F7F9` | sidebars, docks, bottom panels |
| `chrome` | `#101115` | `#EDEFF3` | menu bar, tool bar, status bar |
| `elevated` | `#1F2129` | `#FFFFFF` | menus, popups, message dialogs |
| `text` | `#E4E6EE` | `#1A1C24` | primary text |
| `text_secondary` | `#A3A8B8` | `#555A6A` | secondary text, inactive tabs |
| `text_muted` | `#7E8396` | `#737889` | captions, hints, placeholders |
| `border` | `#2C2F3A` | `#D4D7E0` | around standalone controls |
| `divider` | `#22242C` | `#E3E5EB` | between regions |
| `accent` | `#8792FF` | `#4351E0` | active tab, focus, links |
| `accent_fill` | `#4E5CEB` | `#4351E0` | filled accepting actions, checked controls |
| `hover` | `#1E2028` | `#ECEEF3` | hover surface |
| `pressed` | `#272A35` | `#E1E4EB` | pressed surface |
| `selected` | `#262B4A` | `#E1E5FC` | selected rows and items |
| `success` | `#4FD18B` | `#157A45` | status |
| `warning` | `#F2B84B` | `#9A6400` | status |
| `error` | `#F26560` | `#C92D36` | status, destructive hover |
| `info` | `#6CA9F0` | `#0B65CF` | status |
| `changed` | `#F5B65E` | `#B35900` | a debugger value that changed since the last halt |
| `brand` | `#82B9F5` | `#245B97` | the untiled Wireline M identity mark |
| `brand_signal` | `#4FE3EF` | `#0FB5C4` | reserved secondary identity colour; unused by the Wireline M mark |

Each palette also defines:
- the editor colours: gutter, current line, execution line, bracket match, indent guides;
- the syntax colours;
- ten **series** colours for analyzer lanes and charts;
- the RTOS task-state colours.

`tests/test_ui_design.py` holds every palette to these contrast ratios:

| Text | Minimum contrast |
|---|---|
| Body text | 7:1 |
| Secondary text | 4.5:1 |
| Captions | 3:1 |
| Accent | 4.5:1 |
| Status colours | 4.5:1 |
| Comments | 4.5:1 |
| White text on `accent_fill` | 4.5:1 |
| Semantic action icons on chrome | 3:1 |

## Geometry

- **Spacing** (`SPACE`): 2, 4, 6, 8, 12, 16, 24 and 32 px. Panel bars use 6–8 px; dialogs use 16 px margins; form rows are 8 px apart.
- **Radii** (`RADIUS`): 0 / 4 / 6 / 8 / 12 px.
- **Sizes** (`SIZE`):

| Element | Size |
|---|---|
| Controls | 28 px (compact: 24 px) |
| Rows | 24 px |
| Editor tabs, panel tab strips, dock headers | 35 px |
| Tool bar | 40 px |
| Status bar | 24 px |
| Tool bar, panel and menu icons | 16 px |
| Close buttons | 18 px |
| Scroll bars | 10 px |
| Splitters | 3 px |

`themes.control_metrics()` turns these into real heights for the current font: a larger font or display scale gives larger controls instead of clipped text. All three header rows (editor tabs, panel tab strips, `DockHeader`) use its `header_h`, so they end on the same line across the window.

## Type

- **Fonts are bundled** in `forgem/ui/assets/fonts/` (SIL Open Font Licence, licence files beside them) and registered by `design.register_fonts()`, so every platform looks the same:
  - interface: **Inter** (Regular, Medium, SemiBold);
  - code and technical values: **JetBrains Mono** (Regular, Medium, Italic).
  - Fallbacks: Noto Sans, Cantarell, Segoe UI, SF Pro; Cascadia Code, Source Code Pro, Fira Code, DejaVu Sans Mono.
- `themes.apply_ui_font()` sets the font on the application **and** on every class in `THEMED_FONT_CLASSES`. Desktop themes (GTK, Windows, macOS) give labels, buttons and menus fonts of their own, and Qt prefers those over the application font. It runs before and after `setStyleSheet`, because a new style sheet reloads the platform fonts, and `_FontKeeper` puts it back on `ThemeChange`.
- Sizes (`TYPE`, points):

| Role | Size |
|---|---|
| Body | 9.5 |
| Small / status / table headers | 8.5 |
| Captions | 8 |
| Dialog title | 11.5 |
| Heading | 14 |
| Banner | 22 |
| Code (default) | 10.5 |

- Code ligatures are off, so `->` and `!=` look like what was typed.
- Registers, addresses, memory and analyzer values use the code font, so digits line up.
- Labels that may receive long text (build summary, facts) are `widgets.ElidedLabel`: they elide instead of widening their dock.

## Workspace composition

- **Tool bar** (`MainWindow._make_toolbars`), one 40 px row in groups separated by thin dividers:
  1. files: New, Open, Save;
  2. build: **Build**, Rebuild All, Clean;
  3. **Flash**;
  4. **Start Debug** (a soft green action surface), Simulate;
  5. execution control: Run, Halt, Step Into/Over/Out, Reset, as one segmented strip (`#execStrip`) that is dimmed until a session runs;
  6. on the right, the **Target** combo, sized from the style's own edit-field rectangle (`_fit_target_combo`) so it fits the longest target name.
  - Only Build, Flash and Start Debug carry a label. The rest are icon-only, with a tooltip naming the action and its shortcut. Labels are medium weight, never bold.
- **Dock headers.** A panel that stands alone or floats shows a `DockHeader`: its name, then Float and Close. A panel in a tab group shows no header; its tab strip is the header. `_sync_dock_headers` swaps them whenever the arrangement changes.
- **Editor tab strip.** `_TabCorner` (the open-files button) is exactly as tall as the tabs, so the strip's bottom divider runs across the whole width.
- **Status bar** shows only what is known: the cursor position and its separator appear once there is a cursor.

## Rules

**Borders and corners**
- Rounded corners belong to things that stand alone: inputs, buttons, menus, popups, tooltips, fact boxes and cards.
- They never go on table or tree items, adjacent tabs, docked panels or tool bar strips.
- Regions are separated by surface colour and a 1 px `divider`, not by boxes around everything.

**Item views (tables and trees)**
- Build them with `widgets.flat_tree(headers)` (an `InspectorTree` with `RowDelegate`).
- Rows are flat. Hover and selection paint **one continuous surface across the row**.
- Items have no border, no radius and no per-cell focus rectangle; the tree draws one focus marker, a 2 px accent bar on the focused row.
- No alternating stripes. Row height comes from the font (`row_height()`).
- A cell whose colour carries meaning stores it as data (`CHANGED_ROLE`, `HINT_ROLE`), so `debug_views.retheme_tree()` can recolour it after a theme switch.
- Draw rich cells with a delegate (see `StackBarDelegate`), not `setItemWidget`.
- *Why:* the old style sheet gave every `::item` a rounded 1 px border, which made each cell a separate box (the "fragmented Watch panel" defect).

**Editor tabs** (`ModernTabBar.paintEvent`)
- Inside a tab, left to right: 11 px, file icon (18), 7 px, the name (elided in the middle), 8 px, close button (18), 7 px. `tabSizeHint` reserves all of it, so no state changes a tab's width.
- Active tab: the editor's surface, so it flows into the code; a 2 px accent line along its top and 1 px dividers at its sides.
- Hovered tab: a rounded surface inset 5 px from the top and bottom and 3 px from the sides. It never touches the strip's edges or a neighbour.
- Other tabs: secondary text on the strip, with short dividers between them.
- The close button (`TabCloseButton`) has its own states: a neutral ×; on its own hover a red × on a red-tinted 4 px-radius surface; pressed, a stronger tint. The rest of the tab never turns red.
- A modified file shows a dot that becomes × on hover.
- Dock close buttons use the same red hover.

**Menus**
- Checkable, icon and plain items start their text at the same x. `QMenu::indicator` is 16 px wide with `padding-left: 4px`, the same box an icon uses. Change both together.
- A menu check is a plain accent check, centred in that box.

**Interaction states**
- Every control defines default, hover, pressed, selected/checked, focus and disabled states.
- Hover never changes size, adds a border or moves text: it only changes the surface colour.
- Keyboard focus shows as an accent border on inputs and buttons.

**Status is never colour alone**
- RTOS task states read "● Blocked"; the status bar reads "● Halted"; build problems use ✖ / ▲ marks.

**Empty states**
- A panel with nothing to show says why, and what to do next: `widgets.EmptyState(view, title, text, action)`. It overlays the list, so headers stay and nothing moves.

**Dialogs**
- Use `message.info`, `warning`, `error`, `confirm` or `ask_save` for notices and questions.
  `ForgeMessage` owns the modal lifetime, vector badge, title, supporting text and footer.
  It returns a named choice. Escape and window close return the safe escape choice.
- Unsaved changes: Don't Save on the left in restrained red; Cancel and Save on the right.
  Save is the accepting default. Destructive confirmations default to Cancel.
- `fit_button` measures polished `sizeHint()` and font advance plus padding. It sets a
  minimum, never a fixed width. `style_button_box` uses it for ordinary dialog buttons too.
- The text column wraps between 300 and 460 logical pixels. Long technical identifiers
  receive invisible break opportunities; the complete original is accessible and in a tooltip.
- `DialogPolisher` keeps forms aligned, standardizes spacing and clears stock button icons.
  Use `QFormLayout` and `QDialogButtonBox` for settings and multi-field dialogs.
- `EditorTabs.resolve_unsaved` resolves the entire close operation before removing tabs.
  A failed save retains the tab and its changes. Discard decisions are local to that operation,
  so cancelling a later file never permits silent disposal on the next close.

## Icons, sub-controls and buttons

**Icons**
- One family: [Lucide](https://lucide.dev) (ISC licence), bundled in `forgem/ui/assets/lucide/` with its `LICENSE`. Nothing is downloaded at run time.
- `VectorIconEngine` recolours the SVG and draws it with a **1.8 stroke** (`STROKE_SVG`) at the exact size and screen scale asked for.
- States: neutral normal (softened text), hover/selected (full text); semantic icons retain
  their hue with a small lightness step. Disabled engineering icons drop the hue and use
  muted at 40% drawing opacity.
- Colour only where it means something:

| Icon | Colour |
|---|---|
| Build / Rebuild | `act_build`: cobalt |
| Flash / target / analyzer | `act_flash`: cyan |
| Start Debug / Run | `act_debug` / `act_run`: green |
| Pause / Halt | `act_pause`: amber |
| Stop | `act_stop`: red |
| Simulator / RTOS | `act_sim`: violet |
| Status icons | their status colour |
| Open / Save / Clean / navigation | neutral |

- `icons.LUCIDE` maps ForgeM names to Lucide files, for example:

| ForgeM name | Lucide icon |
|---|---|
| `build` | hammer |
| `rebuild` | refresh-cw |
| `clean` | trash-2 |
| `download` (Flash) | zap |
| `debug` | bug-play |
| `simulate` | monitor-play |
| `step_into` / `step_out` | arrow-down-to-dot / arrow-up-from-dot |

- Custom painters handle the ForgeM logo, breakpoint dot, file-type tags and
  optically balanced transport glyphs. Overflow uses three equal device-aligned
  dots; menu buttons suppress the extra native arrow and its padding.
- Sizes by role are in `icons.SIZES`.

**Sub-controls** (arrows, checks, radios, dock buttons)
- SVG files written by `themes.glyphs()` in the theme's colours, so they stay sharp at any scale.
- A check box or radio indicator is **one image that holds both the box and the mark**, so the mark can't drift off-centre. Never style an indicator as a background plus a separate image with padding: that put the View menu's check to one side of its box.
- Combo boxes have a 26 px arrow area with a chevron (20 px on the tool bar's Target combo); spin boxes have two stacked buttons with their own hover and pressed states.
- Qt ignores style-sheet padding for a spin box's inner editor. `widgets.polish_spin_box()` sets its text margin instead, applied automatically by the polisher that `apply_theme` installs.
- `ForgeStyle` (a `QProxyStyle` over Fusion) turns off stock icons on dialog buttons.

**Dropdowns**
- `DialogPolisher` installs `ComboPopupDelegate` for every production `QComboBox` on Show.
  Keep the actual Qt model, view, input, signals and selection mechanics.
- Rows follow font height plus 12 px. Selection/hover is inset 4 px from popup edges;
  the selected value also has a vector check. Disabled rows retain disabled semantics.
- `PopupFrame` shapes the existing container, fits short lists without scroll strips,
  anchors it 4 px from the field and keeps it inside the available screen.
- The private popup container needs its own generated `popup_style_sheet()`: the
  application sheet does not reliably style that private top-level frame.
  `restyle_combo_popups()` refreshes it when the theme changes.
- Never override the combo's popup with a drawing that loses keyboard or editable input.

**Buttons**

| Variant | How it is set | Used for |
|---|---|---|
| Neutral | the default look | Cancel, Close, Help |
| Primary | `primary=true` | the accepting action only |
| Flat | `flat=true` | low-emphasis actions |
| Link | `link=true` | inline links (About › Source) |
| Danger | `variant=danger` | destructive actions |
| Compact | `compact=true` | instrument bars such as the Logic Analyzer and Memory |
| Icon-only | a `QToolButton` | — |

- `widgets.style_button_box()` sets these from `QDialogButtonBox` roles: AcceptRole/YesRole is primary and the Enter default; DestructiveRole is danger.
- `:default` alone is not highlighted, so a dialog never shows two "main" buttons.

## Workspace layout

- `MainWindow.DEFAULT_LAYOUT` is the canonical arrangement: area, tab groups, and the front tab of each group. `LAYOUT_VERSION` is 5. The default is:
  - left: Project;
  - right: two stacked groups, `[Watch, Call Stack, RTOS]` over `[Registers, Peripherals, Memory]`;
  - bottom: the output and analyzer panels.
- **View › Reset Layout to Default** (`reset_layout()`) rebuilds it at any time:
  - floating panels dock again; every panel is shown and the tool bar returns to the top;
  - the result is saved at once;
  - it touches only the arrangement: open files (even unsaved), the project, breakpoints, watches, theme and settings stay as they are.
- On start-up the saved layout (`Settings.window_state`, versioned by `LAYOUT_VERSION`) is restored. If Qt refuses it, the default is built; floating panels left on a missing screen are docked (`_rescue_offscreen_docks`); if no panel would be reachable, the layout is reset.
- The View menu lists every panel under WORKSPACE, OUTPUT and DEBUGGING headings (`widgets.menu_section`). Its checks are the docks' own toggle actions, so a tab behind another tab stays checked.

## Transient popups

- Hover help, parameter hints and the suggestion list are **overlays inside the main window** (`transient.HoverCard`, `code_intel.CompletionPopup`), not separate top-level windows.
- `transient.TransientManager` closes them when the application loses focus, a window is minimized, hidden, closed or deactivated, or Escape is pressed.
- Owners also call `transient.dismiss_all()` on tab switch, editor close, project close and the end of a debug session.
- Anything that shows popup content later than the request takes `tok = transient.token()` first and passes it to `show_text(..., tok=tok)`. A dismissal in between makes the token stale, so the late answer is dropped. `transient.may_show(anchor)` refuses while the window is minimized or inactive.

## Checking your work

Look at the real rendering before and after any visual change.

```sh
python -m forgem.ui.showcase                     # interactive, every control family
python -m forgem.ui.showcase --theme light
python -m forgem.ui.showcase --shots out/        # writes showcase-{dark,light}.png and -menu.png
FORGEM_THEME=light python main.py                # the IDE in a given theme, without touching settings
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python scripts/capture_ui.py --out shots/review --theme dark
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -p no:cacheprovider -rs
```

The showcase uses production controls and includes message and dropdown captures.
`scripts/capture_ui.py` drives the real IDE with QtTest, in an isolated profile; its
hover and pressed captures are actual interactions. Set `QT_SCALE_FACTOR=1.5` and use
a 2600×1600 Xvfb screen for fractional scaling. Check both themes and zoom in on edges.

## Adding things

- **A colour**: add a field to `Palette` with a semantic name, give it a value in both palettes, and use it as `themes.current().p.<name>` (painting code) or `{p.<name>}` (style sheet). Run `tests/test_ui_design.py` for contrast.
- **A component style**: add a rule in `themes.style_sheet()`, targeted by object name (`QFrame#myThing`) or a dynamic property (`[role="..."]`, `[state="..."]`). After changing a property at runtime, call `widgets.set_state()` so it re-polishes.
- **A message**: use a helper in `message.py`; use `Button(key, label, variant)` with
  `ask()` for more choices. Never branch on displayed or translated labels.
- **An engineering action**: map its icon to an existing `act_*` token in `icons.LUCIDE`.
  Add the matching `hue` property for toolbar hover/pressed surfaces. Shape and tooltip
  must still identify the action without colour.
- **The identity**: edit the SVG sources, then run `.venv/bin/python scripts/export_brand.py`.
  This regenerates PNG sizes, the Windows ICO, macOS ICNS, README logo and concept boards.
- **An icon**:
  1. Copy the SVG from [lucide-static](https://www.npmjs.com/package/lucide-static) into `forgem/ui/assets/lucide/` (keep the file name).
  2. Add an entry to `icons.LUCIDE`: `"forgem_name": ("lucide-name", colour_token_or_None, filled)`.
  3. Use `icon("forgem_name")`. Size, scale and states come for free.
  - Draw a custom icon only when Lucide has nothing that fits. Use its 24-unit grid, round caps and joins, and the same stroke.
- **A panel**: create it as a dock through the main window so it gets a `DockHeader`, a View menu entry and a place in `DEFAULT_LAYOUT`. Bump `LAYOUT_VERSION` when the default changes.
- **A widget that paints itself**: read colours from `themes.current()` in `paintEvent`. If it bakes colours into items or text, give it a `retheme()` method; `MainWindow.apply_theme` calls `retheme()` on the debug views, analyzer, RTOS graphs and log panels.
