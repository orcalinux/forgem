# Changelog

## 0.4.0 — the Ember redesign, and ForgeM on Linux, macOS and Windows

### Changed: the interface
- **New visual language, "Ember":** a warm graphite workspace with one copper accent, replacing the blue-grey palette.
  - The editor is the lightest surface; tool bar, panels and status bar step down around it.
  - Regions are separated by 1 px dividers instead of borders around every panel.
  - Both themes meet the contrast checks in `tests/test_ui_design.py`. See `DESIGN.md`.
- **Bundled fonts:** Inter for the interface and JetBrains Mono for code and technical values (SIL OFL, licences in `forgem/ui/assets/fonts/`). The IDE looks the same on every platform.
- **Interface font bug fixed:** desktop themes kept their own fonts for labels, buttons and menus, so most of the interface was the system "Sans" and only lists used the interface font. `themes.apply_ui_font()` now sets it per class, and keeps it after a style-sheet or desktop-theme change.
- **Tool bar redesigned:** one 40 px bar in groups (files · Build, Rebuild All, Clean · Flash · Start Debug, Simulate · execution strip · Target).
  - Only Build, Flash and Start Debug carry labels; Start Debug is the single primary action.
  - Run, Halt, the steps and Reset form one segmented strip, dimmed until a session runs.
  - The Target selector moves onto the tool bar and is sized to its longest name.
- **Icons:** Clean is now a bin (Lucide `trash-2`), Flash a drive-download, Start Debug is drawn in the accent colour, Halt is neutral. Stroke is 1.8 for crisper 16 px icons.
- **Editor tabs are painted by ForgeM** (`ModernTabBar`): fixed geometry, an accent line on the active tab, an inset hover surface that never touches a neighbour, and an independent red close-button hover. Tabs never change width.
- **Panel headers:** a panel on its own shows a compact `DockHeader` (name, Float, Close); a panel in a tab group uses its tab strip. Editor tabs, panel tabs and headers are all 35 px and end on one line.
- **Default workspace:** the right side holds two stacked groups, Watch / Call Stack / RTOS over Registers / Peripherals / Memory (`LAYOUT_VERSION` 4, so older saved layouts are replaced once).
- **Build panel** has its own header with a Problems toggle; long summaries elide instead of widening the window. The main window's minimum width dropped from about 1670 px to about 1190 px.
- **Memory panel:** the address field uses the code font and fits `0x20000000`; the size suffix reads " B"; Read is a compact button.
- **Logic Analyzer:** the "unavailable" message appears once, on the plot; the signal list stretches the Signal column and has no horizontal scroll bar.
- **Menus:** checkable, icon and plain items now start their text at the same x.
- **Start page and status bar:** "Get started" lines up with "Recent projects"; the cursor separator stays hidden until there is a cursor.
- **About** links to the source repository.
- **Component showcase** builds its tool bar, tabs and dock header from production code, forces hover and pressed states, and can write screenshots: `python -m forgem.ui.showcase --shots DIR`.

### Added: cross-platform support
- Settings live in the platform's own place: `%APPDATA%\ForgeM` on Windows, `~/Library/Application Support/ForgeM` on macOS, `$XDG_CONFIG_HOME/forgem` on Linux. `FORGEM_CONFIG_DIR` overrides it.
- Tool discovery searches the usual install locations on each platform (Arm GNU Toolchain, xPack, Homebrew, Program Files) and finds `.exe` files on Windows.
- The one-click QEMU and Renode installers say clearly that they are for Linux x86-64; elsewhere, ForgeM points to the official installers.
- `FORGEM_THEME=dark|light` opens the IDE in a theme without changing saved settings (for screenshots).
- Package metadata: OS classifiers, Python 3.10–3.13, project URLs; the fonts ship in the wheel.
- GitHub Actions CI on Ubuntu, macOS and Windows.

### Fixed
- **Crash on Python 3.10 and 3.11 with PySide6 6.12.0.** That release drops a reference to `None` on every call to a Qt method that returns nothing, so the interpreter aborts after a few minutes of use. Python 3.12+ is immune. ForgeM now requires `PySide6<6.12` on Python < 3.12, and the GUI refuses to start on an affected install with a message saying how to fix it.
- Tests that assumed `/` path separators or unquoted OpenOCD paths now pass on Windows.

### Docs
- New `README.md`; the full user guide moves to `docs/GUIDE.md`.
- `DESIGN.md` rewritten for Ember; new `CONTRIBUTING.md`.

### Tests
`tests/test_ui_redesign.py` covers dock headers, tool bar groups and the Target combo, fonts and per-class fonts, menu text alignment, the Problems toggle, tab geometry, showcase screenshots, config directories, per-platform tool patterns and the simulator-install guard. Tests that need a POSIX shell or Linux x86-64 skip elsewhere.

## 0.3.0 — component polish and workspace reset

### Added
- **View › Reset Layout to Default** puts every panel back in its place, size and tab group:
  - Floating panels dock again, hidden panels and the tool bar come back.
  - The result is saved at once.
  - Open files (including unsaved changes), the project, breakpoints, watches, theme and settings are not touched.
- **Start-up layout recovery:** a damaged or outdated saved layout falls back to the default, floating panels left on a missing monitor are docked again, and an all-hidden layout is reset.
- **The View menu is grouped** under WORKSPACE, OUTPUT, DEBUGGING, APPEARANCE and LAYOUT headings, and gains a Tool Bar toggle.
- **Developer component showcase:** `python -m forgem.ui.showcase` shows every control family in its states, using the real styles.

### Changed
- **Icons are Lucide** (ISC licence, bundled in `forgem/ui/assets/lucide/`, nothing downloaded at run time):
  - one consistent outline family;
  - Build is a hammer and Rebuild All a clean refresh arrow;
  - run, pause and stop are filled, and colour is used only where it means something.
- **Check boxes, radios, menu checks, combo arrows, spin arrows, tree branches and dock buttons are SVG glyphs:**
  - The check is centred in its box, because box and check are one image. This fixes the off-centre check in the View menu.
  - There are hover, focus, partial and disabled states.
- **Control height and padding now come from the font metrics:**
  - Text sits 10–12 px from the edge.
  - Spin-box values no longer touch the border.
  - Combo boxes have a balanced arrow area.
- **Buttons have role-based variants:**
  - Only a dialog's accepting action is primary; Cancel and Close are neutral; destructive actions are red.
  - Dialog buttons no longer show stock icons.
- **Editor tabs:**
  - inset tabs with a rounded hover surface that doesn't touch neighbours;
  - an accent line on the active tab;
  - the close × gets its own red hover and pressed state.
- **Dock close buttons** turn red on hover.
- **Tool bar:** labels are medium weight instead of bold, and hover surfaces are inset with even spacing.
- **Logic Analyzer:** a compact, even control bar, with eraser (clear) and file-export icons.
- **The Settings dialog is taller,** so the found-tools table isn't cramped.

### Tests
`tests/test_ui_polish.py` (17 tests) covers:
- reset after heavy customisation (closed, floating, moved panels, hidden tool bar) with unsaved work kept;
- the layout surviving a restart, and the reset surviving a restart;
- damaged-layout fallback and the off-screen floating panel;
- View-menu sync with dock close buttons;
- the check mark centred in its box (measured on the rendered glyph);
- every style-sheet image being an existing SVG;
- bundled icons and licence;
- combo-box keyboard and popup, spin-box stepping, validation and text inset;
- dialog button variants and no stock icons; About's Escape and neutral Close;
- unsaved-file protection;
- the tab close hover being red without moving the tab;
- the showcase built and destroyed repeatedly in both themes.

## 0.2.1 — interface quality pass

### Added
- **Debugger value hover.** While the program is halted, resting the mouse on a variable (or a `dev->regs.ctrl` chain) adds its current value, read from GDB, to the hover card. The answer arrives asynchronously, so it is dropped if the context has gone by then:
  - the card was dismissed (minimize, app switch, Escape, tab switch);
  - the mouse moved to another word;
  - the program ran on or the session ended.
- **Open-files button at the end of the editor tab strip.** It lists every open file, with the current one checked, for when more tabs are open than fit.

### Changed
- **Inspector rows** (`widgets.InspectorTree`, `RowDelegate`), used by every list, including the project tree:
  - no per-cell focus rectangle; a single 2 px accent marker on the focused row keeps keyboard focus visible;
  - row height comes from the font, not a fixed pixel count;
  - inline cell editors fill the cell exactly.
  - The project tree's palette workaround, which fought the style sheet, is gone.
- **Icons are true vectors** (`icons.VectorIconEngine`): drawn at whatever size and screen scale Qt asks for (sharp at 125–200 %). They have real states:
  - softened in normal state;
  - full colour on hover;
  - 40 % for disabled.
- **RTOS stack use** is readable text with a slim bar inside its cell, instead of a full-height progress bar that overflowed narrow panels.
- **Changed debugger values and hints recolour on a theme switch** (they kept the dark theme's colours before).
- **Dock title bars** have drawn close/float glyphs; the analyzer gives the plot more room.
- **Fractional display scaling** is passed through unrounded (`app.py`).
- **The pending suggestion timer is cancelled** whenever popups are dismissed or the editor loses focus.
- **The last two `setStyleSheet` patches** (New Project note, start-page logo) were replaced by style-sheet roles.

### Tests
- `tests/test_ui_qa.py` (16 tests, QtTest):
  - the selected row is one continuous colour across all cells, gaps and empty cells;
  - the row-level focus marker and keyboard navigation;
  - in-place cell editing;
  - font-based row height;
  - icon states and 2× pixmaps;
  - the tab list, and tab switching and closing by mouse click (one close button per tab, inside the tab, no width change);
  - Escape and tab change close the hover;
  - debugger hover answers: normal, after app switch, after moving to another word, and after the session ends;
  - member-chain expressions;
  - repeated theme switching;
  - repeated window and editor creation and destruction;
  - colours after a theme switch;
  - the CLI never imports PySide6.

## 0.2.0 — interface redesign

### Fixed
- **Hover help could stay on screen after minimizing ForgeM or switching to another application.**
  - *Cause:* hover help, parameter hints and the suggestion list were separate tool-tip windows. Nothing closed them on minimize or focus loss, and a pending hover could open one after the window was minimized.
  - *Fix:*
    - They are now overlays inside the main window (`forgem/ui/transient.py`).
    - One manager closes them on app switch, minimize, window hide or deactivation, and Escape.
    - The editor closes them on tab switch and editor close; the main window on project close and the end of a debug session.
    - Late answers can't reopen a dismissed card (generation tokens).
  - Hover help itself works as before.
- **Watch, Locals, Registers, Peripherals and other lists looked like grids of separate boxes.**
  - *Cause:* every item had a rounded border.
  - *Fix:* rows are now flat, and hover and selection paint one continuous row.
- **The window could not be made smaller than about 1600×920**, so it didn't fit laptop screens.
  - *Cause:* the start page and the Logic Analyzer's controls insisted on their full size.
  - *Fix:* the start page scrolls and the analyzer bar is compact, so the minimum is about 1350×560.
- **Log text kept the old theme's colours after switching themes.** Logs now recolour.
- **Disabled tool-bar buttons with labels looked enabled.**

### Changed
- **New design system** (`forgem/ui/design.py`, described in `DESIGN.md`):
  - semantic colour tokens for a dark and a light palette;
  - spacing, radius, size and type scales;
  - Inter and JetBrains Mono when installed (code ligatures off).
- **Style sheet regenerated from the tokens with targeted selectors** (`themes.py`):
  - The accent is a calm blue; the orange stays in the logo.
- **Theme can follow the desktop** ("Match the system" in Settings, live updates). Ctrl+Shift+T still toggles.
- **One outline icon family:**
  - colour only where it means something (run, stop, breakpoint, halt);
  - file icons by role: C, C++, header, assembly, startup, linker script, configuration, FreeRTOS, build output.
- **Tool bar:**
  - grouped as files | build | board | debug & simulator | execution;
  - icon-only buttons with named tooltips, labels on the main actions;
  - the debug button stays highlighted during a session.
- **Status bar:**
  - debugger state with a dot and words;
  - project › target and the device;
  - tool availability and cursor position.
- **Editor:**
  - code font from the design system;
  - bracket matching and indentation guides;
  - 2 px cursor;
  - clearer gutter colours.
- **Editor tabs:**
  - flat strip; the active tab joins the editor with an accent line;
  - separate hover and pressed states for the close ×;
  - 16 px file icons.
- **Debug panels:**
  - empty states that say what to do (no call stack, no SVD with a *Load SVD…* button);
  - code-font values;
  - one "changed" colour for values that changed since the last halt;
  - an Access (RO/WO/RW) column in Peripherals;
  - RTOS state colours from the palette.
- **Logic Analyzer:**
  - lanes are rows with a colour marker instead of framed boxes;
  - quieter grid and theme-aware series colours;
  - compact control bar;
  - a proper empty state.
- **New About dialog:** logo, version, the tools ForgeM uses, licence and a "Copy version info" button.
- **Dialogs:** the same form spacing and alignment everywhere (`widgets.DialogPolisher`).
- **The window remembers its size, position and panel layout.**

### Tests
- `tests/test_ui_design.py` (22 tests):
  - palette contrast and style-sheet rules (no per-item borders);
  - theme switching, including "system";
  - every icon renders; file-role icons;
  - every popup-lifecycle scenario that can be driven offscreen: minimize and restore, app switch, window deactivation, tab switch, editor close, Escape, stale response, rapid hovers, suggestion list, debug end, project close;
  - empty states, About dialog, layout saving.

## 0.1.0

First version: projects, editor with code intelligence, GCC builds, OpenOCD/pyOCD programming, GDB debugging with SVD peripherals, CMSIS packs, `.uvprojx` import, simulators (Renode, QEMU), FreeRTOS view, Logic Analyzer, `forgem` command line.
