# ForgeM design system

ForgeM's interface has one visual language, defined in code in three places:

| File | What it holds |
|---|---|
| `forgem/ui/design.py` | **Tokens**: colours (dark and light palettes), spacing, corner radii, component sizes, type sizes, font families. |
| `forgem/ui/themes.py` | **Themes**: builds a `Theme` from a palette, applies the Qt palette and generates the application style sheet from the tokens. |
| `forgem/ui/widgets.py` | **Shared components**: `EmptyState`, `flat_tree`, `set_state`, `DialogPolisher`. |

Two more modules are part of it:
- `icons.py` holds the icon family: [Lucide](https://lucide.dev) SVGs (ISC licence), bundled in `forgem/ui/assets/lucide/` with their `LICENSE`, recoloured at run time. Hand-drawn painters remain only for the ForgeM logo, the breakpoint dot and the file-type tags.
- `showcase.py` is a developer-only window with every control family in its states: `python -m forgem.ui.showcase [--theme light] [--screenshot out.png]`. It uses the real style sheet and components. Check a styling change there in both themes before looking at the IDE.
- `transient.py` holds the popup lifecycle.

No other module should contain a colour literal or a hand-picked size. A test checks the palette contrast (`tests/test_ui_design.py`). To find a stray literal: `grep -n "#[0-9a-fA-F]\{6\}" forgem/ui/*.py`. It should only hit `design.py`, plus `icons.py` for the logo.

## Colour

Colours are **semantic**: the name says what the colour is for, never what it looks like.

| Token | Dark | Light | Used for |
|---|---|---|---|
| `editor` | `#101318` | `#FFFFFF` | code editor, logs, data views that show content |
| `panel` | `#161B22` | `#F6F7F9` | sidebars, docks, bottom panels, dialogs |
| `chrome` | `#13171E` | `#EEF0F3` | menu bar, tool bar, status bar, editor tab strip |
| `elevated` | `#202631` | `#FFFFFF` | menus, popups, hover cards, buttons |
| `text` / `text_secondary` / `text_muted` | `#E6EDF3` / `#8B98A8` / `#687586` | `#1F2328` / `#57606A` / `#818B98` | primary, secondary, captions |
| `border` / `divider` | `#303844` / `#232A34` | `#D0D7DE` / `#E1E5EA` | around standalone controls / between regions |
| `accent` | `#699BFF` | `#1F62DA` | active tab line, focus ring, primary button, links |
| `hover` / `pressed` / `selected` | `#1D232C` / `#28303C` / `#253449` | `#EAEEF2` / `#DDE3EA` / `#DBE7FD` | interaction surfaces |
| `success` / `warning` / `error` / `info` | `#3FB950` / `#D29922` / `#F85149` / `#58A6FF` | `#1A7F37` / `#9A6700` / `#CF222E` / `#0969DA` | status |
| `changed` | `#F2C177` | `#B35900` | a debugger value that changed since the last halt |
| `brand` | `#F08A24` | `#D9731A` | **the logo only**; it is not an interface accent |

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

## Geometry and type

- **Spacing** (`SPACE`):
  - Steps are 2, 4, 6, 8, 12, 16, 24 and 32 px.
  - Panel bars use 6–8 px; dialogs use 16 px margins.
  - Form rows are 8 px apart.
- **Radii** (`RADIUS`): 0 / 4 / 6 / 8 / 12 px.
- **Sizes** (`SIZE`):

| Element | Size |
|---|---|
| Controls | 28 px |
| Rows | 24 px |
| Editor tabs | 34 px |
| Toolbar icons | 18 px |
| Close buttons | 18 px |
| Scroll bars | 10 px |

- **Type** (`TYPE`, points):

| Role | Size |
|---|---|
| Body | 9.5 |
| Small / status / table headers | 8.5 |
| Captions | 8 |
| Dialog title | 11.5 |
| Heading | 14 |
| Banner | 22 |
| Code (default) | 10.5 |

- **Fonts**:
  - The interface uses Inter, then Noto Sans, Cantarell and the system sans.
  - Code uses JetBrains Mono, then Cascadia Code, Source Code Pro, Fira Code and DejaVu Sans Mono.
  - The first one installed wins. No font is bundled.
  - Code ligatures are switched off, so `->` and `!=` look like what was typed.
  - Technical values (registers, addresses, memory, analyzer values) use the code font so digits line up.

## Rules

**Borders and corners**
- Rounded corners belong to things that stand alone:
  - inputs, buttons, menus, popups, tooltips, dialogs' fact boxes and cards.
- They never go on:
  - table or tree items, adjacent tabs, docked panels, or tool bar strips.
- Regions are separated by surface colour and a 1 px `divider`, not by boxes around everything.

**Item views (tables and trees)** — build them with `widgets.flat_tree()` (an `InspectorTree`).
- Rows are flat. Hover and selection paint **one continuous surface across the row** (`show-decoration-selected: 1`).
- Items have no border, no radius and no focus rectangle.
- No alternating stripes.
- Create item views with `widgets.flat_tree(headers)`. It uses `RowDelegate`, which removes the per-cell focus rectangle. The tree draws one focus marker (a 2 px accent bar on the focused row), takes its row height from the font (`row_height()`) and sizes inline editors to the cell.
- A cell whose colour carries meaning stores it as data, so `debug_views.retheme_tree()` can recolour it after a theme switch:
  - `CHANGED_ROLE` for changed values;
  - `HINT_ROLE` for muted hints.
- Draw rich cells with a delegate (see `StackBarDelegate`), not `setItemWidget`. Delegates stay inside the cell and follow the row's hover and selection.
- *Why:* the old style sheet gave every `::item` a rounded 1 px border. That made each cell, even an empty one, a separate box: the "fragmented Watch panel" defect.

**Tabs**
- Panel tabs are text on a shared strip; the active one has a 2 px accent underline.
- Editor tabs:
  - The active tab takes the editor's surface and a 2 px accent top line.
  - The close × (`tabs.TabCloseButton`) has its own hover and pressed surfaces.
  - A modified file shows a dot that turns into × on hover, so the tab never changes width.

**Interaction states**
- Every control defines default, hover, pressed, selected/checked, focus and disabled states.
- Hover never changes size, adds a border or moves text: it only changes the surface colour.
- Keyboard focus shows as an accent border on inputs and buttons.

**Status is never colour alone**
- RTOS task states read "● Blocked".
- The status bar reads "● Halted".
- Build problems use ✖ / ▲ marks.

**Empty states**
- A panel with nothing to show says why, and what to do next.
- Use `widgets.EmptyState(view, title, text, action)`. It overlays the list, so headers stay and nothing moves.

**Dialogs**
- `DialogPolisher` (installed in `app.py`) gives every dialog the same form spacing, left-aligned labels and default button.
- Write dialogs with `QFormLayout` and `QDialogButtonBox` and they fit in.

## Icons, sub-controls and buttons

**Icons**
- One family, Lucide, drawn with a 1.75 stroke on its 24-unit grid by `VectorIconEngine`.
  - Each icon is rendered at the exact size and screen scale asked for.
  - States: normal (softened text colour), hover/selected (full text colour), disabled (40 %).
- Colour only where it means something:

| Icon | Colour |
|---|---|
| Run, Start Debug | success |
| Halt | warning |
| Stop | error |
| Status icons | their status colour |

- `icons.LUCIDE` maps ForgeM names to Lucide files:

| ForgeM name | Lucide icon |
|---|---|
| `build` | hammer |
| `rebuild` | refresh-cw |
| `step_into` / `step_out` | arrow-down-to-dot / arrow-up-from-dot |

- Sizes by role are in `icons.SIZES`.

**Sub-controls** (arrows, checks, radios, dock buttons)
- They are SVG files written by `themes.glyphs()` in the theme's colours, so they stay sharp at any scale.
- A check box or radio indicator is **one image that holds both the box and the mark**:
  - The mark is centred on its own bounding box, so it can't drift off-centre.
  - Never style an indicator as a background plus a separate image with padding. That combination put the View menu's check to one side of its box.
- Menu checks are a plain accent check centred in the 30 px left gutter.
- Combo boxes have a 26 px arrow area with a 14 px chevron. Spin boxes have two 22 px stacked buttons with their own hover and pressed states.
- `ForgeStyle` (a `QProxyStyle` over Fusion) turns off stock icons on dialog buttons.

**Control geometry**
- `themes.control_metrics()` derives text padding (≈4–6 px vertical, 10–12 px horizontal), control height (≈28–30 px), row height and tab height from the interface font.
- A larger font or display scale gives larger controls instead of clipped text.
- Qt ignores style-sheet padding for a spin box's inner editor. `widgets.polish_spin_box()` sets its text margin instead, applied automatically through the polisher that `apply_theme` installs.

**Buttons**
- Variants, chosen by role:

| Variant | How it is set | Used for |
|---|---|---|
| Neutral | the default look | Cancel, Close, Help |
| Primary | `primary=true` | the accepting action only |
| Flat | `flat=true` | low-emphasis actions |
| Danger | `variant=danger` | destructive actions |
| Compact | `compact=true` | instrument bars like the Logic Analyzer |
| Icon-only | a `QToolButton` | — |

- `widgets.style_button_box()` sets these from `QDialogButtonBox` roles: AcceptRole/YesRole is primary and the Enter default; DestructiveRole is danger.
- `:default` alone is not highlighted, so a dialog never shows two "main" buttons.

**Tabs and close buttons**
- Editor tabs are inset (5 px top margin, rounded top corners). Hover is a surface inside the tab, never touching its neighbours.
- The active tab takes the editor's surface, and `ModernTabBar.paintEvent` draws a short rounded accent line along its top.
- The close button has its own destructive hover (red-tinted surface, red ×) and a stronger pressed state, without affecting the rest of the tab.
- Dock close buttons use the same red hover.

## Workspace layout

- `MainWindow.DEFAULT_LAYOUT` is the canonical arrangement: area, tab groups, and the front tab of each group.
- `_arrange_default_layout()` builds it at start-up.
- **View › Reset Layout to Default** (`reset_layout()`) rebuilds it at any time:
  - floating panels dock again;
  - every panel is shown and the tool bar returns to the top;
  - the result is saved at once, so a restart keeps it.
  - It touches only the arrangement: open files (even unsaved), the project, breakpoints, watches, theme and settings stay as they are.
- On start-up, the saved layout (`Settings.window_state`, versioned by `LAYOUT_VERSION`) is restored:
  - If Qt refuses it, the default is built instead.
  - Floating panels that would be off every screen are docked (`_rescue_offscreen_docks`).
  - If no panel would be reachable, the layout is reset.
- The View menu lists every panel under WORKSPACE, OUTPUT and DEBUGGING headings (`widgets.menu_section`), plus the tool bar.
- Its checks are the docks' own toggle actions, so they follow every way a panel opens or closes. A tab behind another tab stays checked.

## Transient popups

- Hover help, parameter hints and the suggestion list are **overlays inside the main window** (`transient.HoverCard`, `code_intel.CompletionPopup`), not separate top-level windows.
- `transient.TransientManager` closes them when:
  - the application loses focus (Alt+Tab, another app);
  - a window is minimized, hidden, closed or deactivated;
  - Escape is pressed.
- Owners also call `transient.dismiss_all()` on:
  - tab switch;
  - editor close;
  - project close;
  - end of a debug session.

The debugger value hover is an example. `EditorTabs.set_evaluator(fn)` is set by the main window only while the target is halted. The answer is shown only if:
- the token is still valid;
- the card is still visible;
- the card is still about the same expression.

Anything that shows popup content later than the request:
1. takes `tok = transient.token()` first;
2. passes it to `show_text(..., tok=tok)`.

A dismissal in between makes the token stale and the late answer is dropped. `transient.may_show(anchor)` also refuses while the window is minimized or inactive.

**Root cause of the "hover card stays after minimizing" bug**:
- Hover help used `QToolTip.showText()` and the suggestion list was a `Qt.ToolTip` window. Both are separate top-level windows that the window manager keeps above everything.
- Nothing hid them when ForgeM was minimized or lost focus.
- A hover timer could also fire after minimizing and open one.
- The overlays can't outlive their window, and the manager plus generation tokens cover the remaining cases.

## Adding things

- **A colour**:
  1. Add a field to `Palette` with a semantic name.
  2. Give it a value in both palettes.
  3. Use it as `themes.current().p.<name>` (painting code) or `{p.<name>}` (style sheet).
- **A component style**: add a rule in `themes.style_sheet()`, targeted by object name (`QFrame#myThing`) or a dynamic property (`[role="..."]`, `[state="..."]`). After changing a property at runtime, call `widgets.set_state()` so it re-polishes.
- **An icon**: write `@_register("name") def _p_name(p)` in `icons.py`.
  - `VectorIconEngine` draws it at any size and screen scale.
  - It gets the normal (softened), hover/selected (full colour) and disabled (40 %) states for free.
  - Sizes by role are in `icons.SIZES`.
  - Draw on the 24-unit grid with `_stroke()` (1.6 stroke, round caps).
  - Use colour (`C["success"]`, `C["error"]`...) only when it means something.
- **A widget that paints itself**: read colours from `themes.current()` in `paintEvent`. If it bakes colours into items or text, give it a `retheme()` method. `MainWindow.apply_theme` calls `retheme()` on the debug views, analyzer, RTOS graphs and log panels.
