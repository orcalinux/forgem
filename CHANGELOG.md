# Changelog

## Unreleased — Cobalt identity and product refinement

- Session records (VS-01, ADR 0011): a simulated run can now be kept as a local engineering
  record in `<project>/.forgem/sessions/`. Recording is off until you turn it on for a project
  on this computer (Tools › Session Records › Recording Settings) or pass `--record`. A record
  keeps every UART byte exactly, and only when you allow it the GDB values, a raw Renode trace,
  named peripheral logs or QEMU semihosting output, each labelled with its own clock. UART,
  trace and `fault.none` assertions are evaluated during the run and again offline from the
  saved files. `forgem records list|show|check|pin|unpin|delete|finalize` and Tools › Session
  Records manage records. Records are size-limited, retained oldest-first (pinned records are
  never deleted), ignored by Git through their own `.gitignore`, and confined to the project
  folder. Recording is refused on Windows until its confinement can be verified; runs without
  recording work as before.

- Debugging (ENG-01): stopping a debug session or closing the window no longer freezes
  ForgeM. The session used to wait on the GUI thread for GDB and the GDB server to exit, up
  to 4.5 s, and starting it planned the simulator on the GUI thread too. Now the GDB server
  runs in the same session lifecycle as the command line, started and stopped on a worker
  thread. The status bar shows "Stopping…" until everything is released, a stop during startup
  cancels the wait for the server, and closing the window waits for the session to end
  (at most 20 s) before it closes. Probe servers (OpenOCD, pyOCD) now also get the process-group and
  Windows Job Object cleanup that simulators had.
  If the 20 s run out, the server is still stopped before ForgeM exits. Late output from a
  server that is shutting down can no longer reach a session the window has already
  deleted, and a cleanup failure at that point is written to stderr.
- Safety (Phase 01): installing a CMSIS-Pack no longer trusts the vendor, name or version
  in its metadata as folder names. Each must be one plain path component, links below the
  pack store are refused, and only installs ForgeM made are replaced, through a staged copy
  that is rolled back if anything fails.
- Safety (Phase 01): Clean and Rebuild delete only the files a build recorded, inside the
  project's output folder. Linked, escaping or unrecorded locations are refused, and the Build
  panel says why. Clean in the IDE runs off the GUI thread.
- Simulator helpers no longer outlive a session. An engine that starts a helper and exits
  first used to leave the helper running; the session now keeps the exited engine process
  unreaped until it has stopped the whole process group. Linux uses `waitid`, macOS a kqueue
  exit filter, and Windows a kill-on-close Job Object. On macOS, stopping a group whose
  processes have all exited no longer fails with "Operation not permitted".
- The isolation module imports on Windows again (the hosted Windows jobs failed on `fcntl`).
- Breakpoints panel: ticking or unticking a row's checkbox could crash ForgeM. The panel
  rebuilt its rows while the row being changed was still reporting the change, so the row
  was freed in use (it crashed hosted Windows CI once). The model and summary still update
  at once; the rows are rebuilt on the next event-loop turn.
- Development records: the task queue validates dependencies, evidence paths and SHA-256
  source manifests (line endings normalized), so a verification goes stale when the files it
  covers change. New `AGENTS.md`, product vision and current handoff documents.
- Security: Renode now runs in a private network. Renode opens its GDB server and Monitor on
  every network interface; ForgeM starts it in its own Linux network namespace (no
  administrator rights needed) and makes those ports available on this computer only. Where
  the system does not allow that, the session warns and names the ports, as before.
- Renode downloads are checked against a pinned SHA-256 before they are unpacked. Renode
  publishes no checksum file, so ForgeM pins each release it installs; a changed archive is
  refused and a release without a pin is not downloaded.
- Tool ownership detection normalizes system paths using the same containment check as managed
  installations. Windows paths no longer fail the system ownership check; trailing separators
  and similarly named sibling folders are covered by a regression test.
- Workspace trust. Some project settings make a tool run code from the project: compiler
  options such as `-wrapper`, `-fplugin` and `-B`, OpenOCD scripts in the project folder,
  pyOCD's automatic `pyocd_user.py`, and extra probe arguments. ForgeM now lists them and asks
  before the first build, download, debug session or check. Your answer is kept in your
  settings, never in the project. The CLI prints the same list as a warning.
- Security: new threat model in `docs/security/THREAT_MODEL.md`. Real-engine tests check which
  network interfaces Renode and QEMU listen on.
- Editor tabs: closing a tab could leave its × button behind, floating where the tab used to be.
  Opening a file created a close button that was then shifted past the last tab and never hidden.
  Buttons for indices that no longer exist are now removed after every insert and close. A
  regression test closes tabs and checks there is exactly one visible × per tab.
- Editor tab dragging now keeps each file's modified marker and close control with that
  file. The move handler is connected to Qt's `tabMoved` signal. Regression tests cover both
  directions, and a new `tab-lifecycle` capture scene checks the real IDE in both themes.
- Start page is now a workflow launcher in three groups (Get started, Verify and analyse,
  Environment), with Tool Manager and Documentation cards. Each card names what it needs from
  the tools found (*Building needs Arm GCC*, *Needs Arm GCC*). A workflow that cannot run sends
  you to the Tool Manager. The Simulator pill names the engines found.
- New product identity: **ForgeM — Open Embedded Systems Engineering Platform**
  ("Build. Simulate. Debug. Verify. Engineer."). README, About, start page, CLI help,
  package metadata, desktop entry and documentation home use it. Today's scope is
  still Arm Cortex-M firmware; the wider studios are roadmap items, not features.
- Simulators now sit behind engine adapters (ADR 0002). Each declares what ForgeM really uses it
  for. New `forgem engines` lists path, version, capabilities and boards, and `forgem simulate
  --engine renode|qemu` overrides the automatic choice. When no simulator fits, the message
  gives each one's reason.
- Simulator cleanup: ending a debug session or check now stops the simulator's whole process
  group and deletes the scripts ForgeM generated for Renode. Before, every Renode run left a
  `forgem-renode-*` folder (with a copy of the firmware) in the temp folder; one machine had
  1,200 of them. Old folders are not removed automatically; delete them with
  `find /tmp -maxdepth 1 -name 'forgem-renode-*' -mtime +1 -exec rm -r {} +` if you wish.
- Two simulator sessions started together no longer risk receiving the same free port.
- Architecture decision records (`docs/decisions/`) and a test that keeps Qt and the UI out of
  domain code.
- Logic Analyzer and RTOS Live Graphs in the QEMU simulator: stopping and starting
  them again timed out, because the old QMP connection stayed half-open and QEMU serves
  one client at a time. The connection is now fully closed. A new test reads live
  memory through a real QEMU and reconnects.
- Developer documentation: a repository audit (every subsystem classified with
  evidence) and Renode and QEMU capability matrices that link each feature to the
  official documentation, its status in ForgeM, its tests and its queue task.
- About: closing ForgeM while the About dialog's version probes ran printed a
  Python traceback. Late probe results are now ignored.
- Disassembly panel (**View → Disassembly**): the halted function's instructions with
  their source lines, the program counter marked, and Step Into / Step Over Instruction
  (also in the **Debug** menu). Selecting an outer Call Stack frame marks its return
  address.
- Multiple cursors: Alt+click, Add Cursor Above/Below, Add Next Occurrence and Select All
  Occurrences (**Edit → Multiple Cursors**). Typing, deleting, Enter, movement and the
  clipboard act on every caret; breakpoints stay on their lines.
- Minimap beside the scroll bar: syntax colours, click and drag navigation, marks for
  breakpoints, problems and the execution line. **View → Minimap** turns it off.
- Code folding: braces, block comments, preprocessor sections and regions fold from a
  new gutter lane, **Edit → Folding**, the context menu or the keyboard. Folding never
  edits the file; Go to Line, search and the execution point unfold what hides them.
- Help: icons on the home page cards and in the User guide table showed their SVG
  source as text. They render as icons again.
- Preferences Center and tool management:
  - **Tools › Preferences** (Ctrl+,) replaces Settings: searchable categories
    (General, Appearance, Editor, Keyboard Shortcuts, Build, Toolchains, Debugger,
    Simulation, Devices and Packs), a description and Help link on every row,
    Apply/OK/Cancel, Reset Category, Restore Defaults and a restart notice that
    appears only while a value differs from the running one. Every setting is
    read by the application; there are no decorative options.
  - New editor preferences: spaces or tabs, automatic indentation, current-line
    highlight, indentation guides, bracket matching, cursor width, suggestions and
    their delay, hover information, line endings on save (CRLF files stay CRLF
    unless you choose otherwise), trim trailing spaces and final newline.
  - The keymap page searches by command or by key, warns before taking a key
    from another command, resets one or all shortcuts, and imports or exports JSON.
  - **Tools › Tool Manager** lists every program ForgeM drives (Arm GCC, binutils, GDB,
    OpenOCD, pyOCD, Make, Renode, QEMU, plus G++ for C++) with its version, path and owner (system,
    ForgeM-managed or your own). Each row offers one action that matches its state.
    Missing tools install through APT with a plan shown first and the system's own
    password prompt. ForgeM never removes or changes a tool it did not install.
  - **Tools › Simulator Manager** replaces Install Simulators. Installed simulators
    show a status, not a checkbox and a full progress bar; progress appears only
    while a download or install runs.
- Interaction fixes:
  - Number fields in Preferences showed no value (the spin box's text area was one
    pixel wide). They now always show their number.
  - Preferences category rows no longer collapse when the dialog opens on a page.
  - Menu hover is clearly visible in the light theme as well.
  - Focus rings show for keyboard navigation only, not after a click or when a
    dialog opens.
  - The Breakpoints panel's edit command is now "Edit Selected Breakpoint…", so the
    keymap no longer lists two commands called "Breakpoint Properties…".
  - Preferences, Tool Manager, Simulator Manager, Keyboard Shortcuts and Theme now
    open their own Help page instead of Getting Started.
  - Closing Preferences, the Tool Manager or the Simulator Manager while tools were
    still being detected froze the window for up to 20 seconds. If the window was
    destroyed some other way, the whole application aborted. Detection now outlives
    its window, and closing is immediate.
  - The Preferences category list is as wide as its longest title, so "Keyboard
    Shortcuts" is no longer cut off.
  - Changing the theme no longer lets Python's garbage collector free a widget while
    Qt is restyling every window, which could crash the application.
  - Help could stay stuck on the previous page's picture if Qt WebEngine (seen with
    6.8 on Debian 13) never answered the page's "ready to show" query. A Qt timer
    now shows the page 2 seconds after it loads, whatever the page reports.
  - If Help's page renderer (Chromium) crashes, Help loads the same page again by
    itself, at most twice in a row. Before, the reader stayed blank until you
    navigated. Crashes were seen on Debian 13 (Qt 6.8.2) under heavy CPU load.
  - The test suite no longer crashes Python 3.13 at exit after every test has
    passed: windows left open by tests are deleted while Qt still runs, and
    tool-detection threads are awaited at interpreter exit.
- Continuous integration: Linux jobs install the XCB libraries Qt needs; Windows
  skips the POSIX-shell test; breakpoint files always store `/` separators.
- Design-system enforcement and professional breakpoint management:
  - Audit all UI modules, migrate production spacing to shared tokens, and add an
    architecture check with exact reviewed exceptions and CI coverage.
  - RTOS Live Graphs uses an inset wrapping toolbar, explicit Start/Stop states
    and Clear History. Task names require the TCB offset from debug metadata.
    Graphs remain sampled observations, not CPU utilization or a scheduler trace.
  - Documentation navigation, category cards and search use semantic local icons.
  - All open editors share fixed marker lanes and a nonshrinking line-number
    capacity, preserving source alignment throughout tab activation and zoom.
  - Add a dockable Breakpoints panel, counters, properties, enabled/disabled
    markers, conditions, ignore counts, function/address/temporary requests and
    Run to Cursor. Logical project configuration is separate from session GDB IDs.
    Changes wait for a halted target; rejected edits roll back. Hardware execution
    breakpoints and data watchpoints are requests subject to backend capabilities.
  - Source edits mark affected loaded locations as source changed instead of
    silently reinstalling them against stale firmware.
  - The Help menu no longer repeats one book icon: each entry uses the icon of the
    documentation page it opens (rocket, book, bug, waveform, tasks, wrench,
    history, scale), shared with the documentation tabs and sidebar. User Guide
    now opens the user-guide overview.
- Rendering stability:
  - Help no longer flashes white on opening, reopening or between articles. The
    web page background and an early document script follow the theme before
    the stylesheet loads, and the reader keeps the previous page until the next
    one has painted. A failed or refused load can no longer leave it covered.
  - The documentation 404 page now links back to the home page, Getting started
    and Troubleshooting.
  - Dialogs are fully prepared before they are shown.
  - About updates tool versions in place, and closing it no longer waits for a
    slow version probe.
- Debugger variables:
  - New **Autos** group lists the variables used on and around the current line,
    with a Scope column (argument, local, global, static), safe bounded reads,
    and no source expressions sent to GDB.
  - Typing in the filter opens Globals & Statics.
  - A failed member read can be retried by collapsing and expanding the row.
  - Unread placeholders are muted, explained in tooltips and never cut off.
- Centralize field/action spacing and add wrapping instrument groups, stable
  Start/Stop and Pause View/Resume View labels, and inset accessible Help/overflow
  buttons. Remove the redundant dropdown arrow that overlapped overflow dots.
- Derive analyzer controls from link, target, acquisition and presentation state;
  keep recordings after disconnect and keep custom time windows visible.
- Expand the Variables inspector with Arguments, automatic Locals, Watches and
  a lazy ELF globals/statics catalogue. Acknowledge stack-frame selection before
  reading, reject stale responses, distinguish request errors from empty scopes,
  and resolve nested member expressions before releasing GDB variable objects.
- Cancel stale RTOS snapshot reads, distinguish connection failures from absent
  kernel symbols, and disable memory reads while the target runs.
- Second precision pass:
  - The Logic Analyzer signal field shows the longest example hint that fits
    instead of cutting it to "Add signal: g_cou…" in narrow or 150 % layouts.
  - Clear and Export now enable as soon as the first samples arrive during
    acquisition. Before, they stayed disabled until Pause View.
  - The Memory bar wraps its groups instead of clipping the address to `:20000000`.
    Address fields are sized from the style, padding included.
  - Variables group notes span the row instead of being elided in the Value column.
    A global you have read stays selected and keeps its value across frame changes.
  - The RTOS panel uses a compact tick card hidden until a kernel snapshot exists,
    font-sized columns and short wrapping facts, so it no longer widens the dock.
  - The Peripherals filter shows its whole hint on its own row and is disabled
    until an SVD is loaded.
  - The default dock split is applied once the panels are on screen, so the
    Watch/Call Stack/RTOS group gets the larger share.

- Replace the limited Markdown Help reader with a lazy, isolated Qt WebEngine Help
  Center and a prebuilt MkDocs/Material site: local search, diagrams, code copy,
  article navigation/find/zoom, dark and light themes, and contextual Help.
- Separate user tutorials, references, developer documentation, release notes and
  legal notices; bundle local fonts, scripts, search indexes and dependency notices.
- Add a Debian package builder, desktop integration, reproducible documentation
  tooling and clean-container offline install, build, Help, upgrade and purge checks.
  These are local artifacts; no new release has been published.
- Help reopens an article at the place you left it on every Qt runtime. Qt 6.8.2
  could report a stale scroll offset of 0, so Help now asks the page for its position.
- View menu: panel items always show a checkmark (never an icon) for their open/closed
  state, re-applied on every menu open and theme switch. Choosing an open panel that is
  tabbed behind another brings it to the front, and the status bar reports
  "… panel shown/hidden", so a toggle always has a visible result.
- View-menu verification: full suite 542 passed in 310 s on Python 3.13/PySide6 6.12;
  38 related UI tests passed on Python 3.10/PySide6 6.11; dark/light renders inspected.
- Earlier local verification: 385 passed, zero skipped on Python 3.13/PySide6 6.12
  and Python 3.10/PySide6 6.11; actual dark/light 100%/150% captures; real Renode live
  and halted capture. These remain working-tree changes, not a published release.
- Replace the rejected identity with Wireline M, an original single-stroke, round-cap M
  informed by BootWire (an interim F version was redrawn as the M); retain the three preceding SVG concepts and provide light/dark/mono marks,
  PNG sizes, Windows ICO and macOS ICNS.
- Introduce cool graphite surfaces, separate focus and filled-accent tokens, and semantic
  engineering icon colours: cobalt build, cyan programming, green debug/run, amber pause,
  red stop and violet simulation. Ordinary file actions stay neutral.
- Replace application message boxes with `ForgeMessage`: vector badges, clear hierarchy,
  content-sized buttons and safe Escape/window-close semantics.
- Fix clipped destructive labels with polished font metrics and layout-driven button widths.
  Long technical filenames wrap without losing their original accessible text.
- Preserve unsaved edits when saving fails or a multi-file close is cancelled.
  Cancelled application exit leaves debugging and code intelligence running.
- Refine all combo popups through the shared delegate and container: inset selection,
  selected-value check, font-aware rows, screen bounds, coherent theme surface, no native strips.
- Extend the component gallery and add reproducible real-application QtTest captures.
- Add source launcher commands `./run.sh`, `--install-command`, and Linux `--install-desktop`.
- Register shared commands with stable IDs; add searchable commands and conflict-checked
  persistent shortcut assignments. Find Next is F3, Find Previous is Shift+F3 and Go to
  Line remains Ctrl+G. Add consistent editing/navigation icons and forward history.
- Package searchable offline Help and contextual engineering guides. About now includes
  asynchronous tool-version detection, copyable diagnostics and bundled license texts.
- Add analyzer labels, enable switches, ordering, colors, numeric formats, fit/pan/follow,
  portable profiles and project-session restoration. Re-resolve expressions against the
  current ELF; preserve integer precision and CSV escaping. Report effective host sample
  rounds without counting stopped idle time; reject misleading float-to-integer formats.
- Connect source, Watch/Locals, register/field, memory and ELF-symbol inspection workflows.
- Honor SVD access/read/write semantics, avoid known unsafe aligned reads, confirm explicit
  writes and discard obsolete debug callbacks. Add read-only register bit diagrams.
- Add memory width/endian display, changed-byte emphasis, loaded-block search and byte export.
  Label FreeRTOS information as snapshots or sampled observations, and connect TCB navigation.
- Add background static ELF memory analysis with region utilization, sections, largest
  symbols and JSON export. Keep runtime heap/stack use distinct from static reservations.
- Document capability evidence, prerequisites and the hardware-dependent trace roadmap.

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
