# ForgeM design system — "Ember"

ForgeM has one visual language. It is defined in code, and every widget takes its look from there.

| File | What it holds |
|---|---|
| `forgem/ui/design.py` | **Tokens**: the dark and light palettes, spacing, corner radii, component sizes, type sizes, the font stacks, and the loader for the bundled fonts. |
| `forgem/ui/themes.py` | **Themes**: builds a `Theme` from a palette, applies the Qt palette and the interface font, writes the sub-control glyphs and generates the application style sheet. `control_metrics()` derives control heights and padding from the font. |
| `forgem/ui/widgets.py` | **Shared components**: `DockHeader`, `ElidedLabel`, `EmptyState`, `flat_tree` / `InspectorTree` / `RowDelegate`, `menu_section`, `set_state`, `style_button_box`, `polish_spin_box`, `DialogPolisher`. |
| `forgem/ui/tabs.py` | `ModernTabBar` (painted editor tabs), `TabCloseButton`, `_TabCorner`. |
| `forgem/ui/icons.py` | The icon family: bundled Lucide SVGs, recoloured and rendered at the exact size and scale asked for. |
| `forgem/ui/showcase.py` | A developer-only window with every control family in its states, built from the production components. |
| `forgem/ui/transient.py` | The popup lifecycle. |

No other module should contain a colour literal or a hand-picked size. `tests/test_ui_design.py` checks palette contrast and `tests/test_ui_redesign.py` checks the shared geometry. To find a stray literal:

```sh
grep -n "#[0-9a-fA-F]\{6\}" forgem/ui/*.py
```

It should only hit `design.py`, plus `icons.py` for the logo.

## Art direction

Ember is a warm, low-glare graphite workspace with a single copper accent.

- **Calm surfaces.** Three greys a few steps apart (chrome, panel, editor) separate regions. There are no boxes around panels; a 1 px divider is enough.
- **The editor is the centre.** It is the lightest surface in the dark theme (white in the light one); everything around it is quieter.
- **One accent, used sparingly.** Copper marks the active tab, focus, the primary action, links, selection and the debug action. It is never a fill behind large areas.
- **Dense but legible.** 24 px rows, 28 px controls, 35 px headers. The interface uses Inter, technical values use JetBrains Mono.
- **Precision over decoration.** No gradients, glass, glows or large radii. Quality comes from alignment, consistent geometry and complete interaction states.

## Colour

Colours are **semantic**: the name says what the colour is for, never what it looks like.

| Token | Dark | Light | Used for |
|---|---|---|---|
| `editor` | `#1B1C1F` | `#FFFFFF` | code editor, logs, data views that show content |
| `panel` | `#17181A` | `#F7F7F5` | sidebars, docks, bottom panels, dialogs |
| `chrome` | `#121315` | `#EFEFEC` | menu bar, tool bar, status bar |
| `elevated` | `#232427` | `#FFFFFF` | menus, popups, hover cards, buttons |
| `text` | `#E6E4E1` | `#1D1C1A` | primary text |
| `text_secondary` | `#A3A09B` | `#5D5A55` | secondary text, inactive tabs |
| `text_muted` | `#86837E` | `#7E7A74` | captions, hints, placeholders |
| `border` | `#303136` | `#D6D4CF` | around standalone controls |
| `divider` | `#25262A` | `#E5E3DF` | between regions |
| `accent` | `#E0915A` | `#B0521C` | active tab line, focus ring, primary button, links |
| `hover` | `#202124` | `#EDECE9` | hover surface |
| `pressed` | `#2A2B2F` | `#E3E1DD` | pressed surface |
| `selected` | `#322B25` | `#F5E2D4` | selected rows and items |
| `success` | `#5CC27E` | `#1A7F37` | status |
| `warning` | `#DDB045` | `#8F6000` | status |
| `error` | `#F2665C` | `#C8242F` | status, destructive hover |
| `info` | `#6CA9F0` | `#0B65CF` | status |
| `changed` | `#F0B45E` | `#B35900` | a debugger value that changed since the last halt |
| `brand` | `#F08A24` | `#D9731A` | **the logo only**; it is not the interface accent |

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
  4. **Start Debug** (the bar's one primary action, a soft accent surface), Simulate;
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
- Inside a tab, left to right: 12 px, file icon (16), 7 px, the name (elided in the middle), 8 px, close button (18), 7 px. `tabSizeHint` reserves all of it, so no state changes a tab's width.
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
- `DialogPolisher` (installed in `app.py`) gives every dialog the same form spacing, left-aligned labels and default button. Write dialogs with `QFormLayout` and `QDialogButtonBox` and they fit in.

## Icons, sub-controls and buttons

**Icons**
- One family: [Lucide](https://lucide.dev) (ISC licence), bundled in `forgem/ui/assets/lucide/` with its `LICENSE`. Nothing is downloaded at run time.
- `VectorIconEngine` recolours the SVG and draws it with a **1.8 stroke** (`STROKE_SVG`) at the exact size and screen scale asked for.
- States: normal (softened text colour), hover/selected (full text colour), disabled (40 %).
- Colour only where it means something:

| Icon | Colour |
|---|---|
| Start Debug | accent |
| Run | success |
| Stop | error |
| Halt | neutral |
| Status icons | their status colour |

- `icons.LUCIDE` maps ForgeM names to Lucide files, for example:

| ForgeM name | Lucide icon |
|---|---|
| `build` | hammer |
| `rebuild` | refresh-cw |
| `clean` | trash-2 |
| `download` (Flash) | hard-drive-download |
| `debug` | bug-play |
| `simulate` | monitor-play |
| `step_into` / `step_out` | arrow-down-to-dot / arrow-up-from-dot |

- Hand-drawn painters remain only for the ForgeM logo, the breakpoint dot and the file-type tags.
- Sizes by role are in `icons.SIZES`.

**Sub-controls** (arrows, checks, radios, dock buttons)
- SVG files written by `themes.glyphs()` in the theme's colours, so they stay sharp at any scale.
- A check box or radio indicator is **one image that holds both the box and the mark**, so the mark can't drift off-centre. Never style an indicator as a background plus a separate image with padding: that put the View menu's check to one side of its box.
- Combo boxes have a 26 px arrow area with a chevron (20 px on the tool bar's Target combo); spin boxes have two stacked buttons with their own hover and pressed states.
- Qt ignores style-sheet padding for a spin box's inner editor. `widgets.polish_spin_box()` sets its text margin instead, applied automatically by the polisher that `apply_theme` installs.
- `ForgeStyle` (a `QProxyStyle` over Fusion) turns off stock icons on dialog buttons.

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

- `MainWindow.DEFAULT_LAYOUT` is the canonical arrangement: area, tab groups, and the front tab of each group. `LAYOUT_VERSION` is 4. The default is:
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
```

The showcase builds its tool bar, tabs and dock header from the production code, and forces hover and pressed states so they can be inspected in a still image. Check both themes, and zoom in on edges, centring and text baselines.

## Adding things

- **A colour**: add a field to `Palette` with a semantic name, give it a value in both palettes, and use it as `themes.current().p.<name>` (painting code) or `{p.<name>}` (style sheet). Run `tests/test_ui_design.py` for contrast.
- **A component style**: add a rule in `themes.style_sheet()`, targeted by object name (`QFrame#myThing`) or a dynamic property (`[role="..."]`, `[state="..."]`). After changing a property at runtime, call `widgets.set_state()` so it re-polishes.
- **An icon**:
  1. Copy the SVG from [lucide-static](https://www.npmjs.com/package/lucide-static) into `forgem/ui/assets/lucide/` (keep the file name).
  2. Add an entry to `icons.LUCIDE`: `"forgem_name": ("lucide-name", colour_token_or_None, filled)`.
  3. Use `icon("forgem_name")`. Size, scale and states come for free.
  - Draw a custom icon only when Lucide has nothing that fits. Use its 24-unit grid, round caps and joins, and the same stroke.
- **A panel**: create it as a dock through the main window so it gets a `DockHeader`, a View menu entry and a place in `DEFAULT_LAYOUT`. Bump `LAYOUT_VERSION` when the default changes.
- **A widget that paints itself**: read colours from `themes.current()` in `paintEvent`. If it bakes colours into items or text, give it a `retheme()` method; `MainWindow.apply_theme` calls `retheme()` on the debug views, analyzer, RTOS graphs and log panels.
