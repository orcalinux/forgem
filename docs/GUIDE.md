# ForgeM guide

The full user and developer guide. For an overview, screenshots and per-platform
installation, see the [README](../README.md).

**ForgeM** is a free, open-source (MIT) embedded systems engineering platform. Today it
covers **Arm Cortex-M** firmware on Linux, macOS and Windows, written in Python 3 and PySide6 (Qt 6).

It drives only open tools and public formats:

| Job | Tool / format |
|---|---|
| Compile, assemble, link | `arm-none-eabi-gcc` (+ `objcopy`, `size`) |
| Flash (download, erase, verify, reset) | OpenOCD or pyOCD |
| Debug | GDB in machine-interface mode (GDB/MI) talking to the OpenOCD / pyOCD GDB server |
| Peripheral registers | CMSIS-SVD files |
| Device data | built-in seed list + public CMSIS-Pack `.pack` / `.pdsc` files |
| Import | your own `.uvprojx` project files (plain XML) |

ForgeM is a new tool in this category: its name, logo, themes, layout and
wording are its own; its interface icons are the open-source Lucide set. It contains no code, artwork or files from any
commercial IDE.

---

## Quick start

```bash
# Tools ForgeM drives (Debian/Ubuntu names; see the README for macOS and Windows)
sudo apt install gcc-arm-none-eabi gdb-multiarch openocd     # pyOCD: pip install pyocd

# ForgeM itself
python3 -m venv .venv && . .venv/bin/activate
pip install -e .            # or: pip install -r requirements.txt

forgem                      # open the IDE
python3 main.py             # same, straight from the source folder
```

Command line (headless; needs no Qt):

```bash
forgem new    blinky --device STM32F103C8          # project from templates
forgem build  blinky/blinky.forgem [-t Release] [--rebuild] [--clean] [-j 8] [-v]
forgem build  blinky/blinky.forgem --makefile Makefile   # write an equivalent GNU Makefile
forgem flash  blinky/blinky.forgem [--probe pyocd] [--erase] [--no-verify] [--no-reset]
forgem import MyBoard.uvprojx [-o MyBoard.forgem]
forgem check  ~/my-projects [--strict] [--on-board] [--fetch-packs] [--report report.md]   # build + verify many
forgem packs  install Keil.STM32F1xx_DFP.2.4.1 ARM.CMSIS.5.9.0    # or a URL / local .pack file
forgem packs  list
forgem tools  install renode qemu     # the simulators, into ForgeM's own folder (no root needed)
forgem new    rtos --device STM32F103C8 --example freertos --probe simulator --fetch-packs
forgem simulate rtos/rtos.forgem      # build, run in the simulator, show tasks/tick/serial output
forgem check  ~/my-projects --simulate
forgem devices        # list known devices
forgem toolchain      # show which tools were found
forgem --screenshot shot.png   # open the IDE with a demo project, save a picture, exit
```

Exit status: `0` success, `1` build/flash failure, `2` usage error. `forgem toolchain --check` also uses `3` (a required tool is missing) and `4` (a required tool is incompatible, does not answer or cannot be read).

### Simulator: run and debug without a board

Choose **Simulator (no board needed)** as the probe (New Project wizard or
Project Options › Debug), or press **Start in Simulator** (Ctrl+Shift+F5) to try
any project once. Debugging then works exactly as on a board: breakpoints,
stepping, registers, memory, peripherals, RTOS view. Serial output of the
simulated chip appears in the Debug Console.

Two open-source simulators are used, chosen per chip:

| Simulator | Chips | What is simulated |
|---|---|---|
| **Renode** (Antmicro, MIT) | STM32F103, STM32F4, nRF52 | the whole chip: CPU, NVIC, SysTick, GPIO, USART, timers, EXTI, DMA... For the STM32F103 ForgeM adds a clock-control model so `HSERDY`/`PLLRDY` wait loops pass like on hardware |
| **QEMU** (xPack build) | other Cortex-M0/M3/M4/M7 parts whose memory fits a QEMU board (Netduino 2/Plus 2, MPS2 AN385/386/500) | the CPU core, NVIC and SysTick only - vendor peripherals are absent |

The simulated NVIC is given the real chip's number of priority bits (so RTOS
start-up checks behave as on hardware). Install both with *Tools › Install
Simulators* (or click the "✗ Simulator" badge on the start page): a window
shows each download with a progress bar, megabytes, speed and time left, then
the checksum check (QEMU) and unpacking; *Cancel* stops it and keeps nothing
half-finished. From the command line: `forgem tools install`. System packages
(`renode`, `qemu-system-arm`) work too.

### RTOS view (FreeRTOS)

*View › RTOS* (or *Debug › RTOS Tasks*) shows, whenever the target is halted:
the **system tick count** (and uptime from `configTICK_RATE_HZ`), whether the
scheduler runs, the running task, and every task with its **state** (Running,
Ready, Blocked - including blocked forever on a queue -, Suspended, Deleted),
**priority** (and base priority while a mutex raises it) and **stack use**: the
peak from the 0xA5 fill pattern against the stack size (exact with
`configRECORD_STACK_HIGH_ADDRESS`, otherwise estimated from heap_4's block
header). Nearly full stacks are shown in red. It works on a board and in the
simulator; the kernel's own lists are read through GDB, nothing has to be added
to the program.

**FreeRTOS example**: *New Project › Start from: FreeRTOS* (or the start page
card) copies the FreeRTOS kernel (MIT) from Arm's public ARM.CMSIS-FreeRTOS pack,
picks the right GCC port for the core (CM0/CM3/CM4F/CM7), writes a
`FreeRTOSConfig.h` for the chip (reset clock, NVIC priority bits) and a `main.c`
with four tasks and a queue so every task state shows up in the RTOS view.

**Live graphs** (the *RTOS* panel's second tab, or *Debug › RTOS Live Graphs*)
draw, while the program **runs**: a timeline with one lane per task showing when
it held the CPU, the CPU share of each task, and the tick count with its rate.
They sample `pxCurrentTCB` and `xTickCount` without stopping the CPU (see below),
so the share is statistical; in a simulator the tick rate is higher than
`configTICK_RATE_HZ` because simulated time runs faster than real time.

### Logic Analyzer (live signals while the program runs)

*Debug › Logic Analyzer* (Ctrl+Shift+L) plots variables and register bits over
time like an oscilloscope, **without halting the CPU**. Type a signal and press
Enter:

| You type | Plotted |
|---|---|
| `g_count` | a global variable (its size and address come from the ELF) |
| `g_flags.3` or `g_flags:3` | one bit of it, as a digital lane |
| `GPIOC.ODR.13` or `GPIOC->ODR` | a peripheral register (or bit) from the target's SVD |
| `0x4001100C.13` | any address, or one bit of it |
| `*(int16_t *)0x20000010` | an address read as a given type |

Lanes fit the panel (bits are slim digital lanes, values are drawn with their
minimum/maximum per pixel so fast changes aren't lost). Hover for the values at
that time, scroll to zoom, *Pause view* to freeze while sampling continues,
right-click a signal to show it as signed/float or as one bit, *Export CSV* to
save the samples. The status line shows the real sample rate.

Memory is read through the debug server's side channel, beside GDB:

* **QEMU** — its QMP socket (`-qmp`, on the GDB port + 1); about 2000 reads/s.
* **Renode** — its monitor (`--port`, on the GDB port + 2); about 600 reads/s.
* **OpenOCD** — its Tcl port (`tcl_port`, on the GDB port + 3), using
  `read_memory` (or `mdw` on older versions); the probe reads memory in the
  background on Cortex-M.

If one of those ports is busy, ForgeM picks a free one by itself (the GDB port
of a simulator too). pyOCD has no such channel yet, so the analyzer says so.

### Checking projects ("does it build, and is the firmware sane?")

`forgem check` takes project files or whole folders, finds every `.forgem` and
`.uvprojx` inside, and for each one, without writing anything into your folders
(imports and build output go to a separate work folder):

1. builds every target from scratch with the real toolchain;
2. reads the resulting ELF and verifies it: Arm ELF with a Thumb entry, the
   float ABI the target asks for, everything programmed lies in flash and
   everything in RAM fits in RAM (from the linker script, cross-checked with the
   device database), the vector table's stack pointer points into RAM (8-byte
   aligned) and its reset vector is a Thumb address in flash matching
   `Reset_Handler`, `main` exists, and the `.hex` (every checksum) and `.bin`
   hold exactly the bytes the ELF will program;
3. with `--simulate`: runs it in the simulator - it must reach `main`, must not
   end in a fault handler or sit on a failed `assert`/`configASSERT`; wait loops
   and idle loops are named; serial output, accesses to memory the chip doesn't
   have, and the FreeRTOS state (scheduler, tick, every task) are reported;
4. with `--on-board`: programs the connected board, then starts the GDB server
   and GDB, loads, runs to `main` and reads the registers.

Each check is PASS / WARN / FAIL; `--strict` turns compiler warnings into
failures; `--report x.md` (or `.json`) writes a report. Exit status is 1 when any
project fails. In the IDE: *Tools › Check Project* / *Check Project on Board*.

### Running the tests

```bash
pip install pytest
QT_QPA_PLATFORM=offscreen python -m pytest
```

No board is needed. About 330 tests in these layers:

* **Unit tests** for the project format, build commands, diagnostics, flashing
  commands, the GDB/MI parser and controller, SVD, packs, the importer, the
  checker and the CLI. Stand-ins in `tests/fixtures/` play the tools:
  `fake_tool.py` (GCC/objcopy/size/OpenOCD/pyOCD) and `fake_gdb.py` (GDB/MI).
  `tests/elfmaker.py` writes small valid Arm ELF files so every firmware rule
  can be tested exactly.
* **GUI tests** (off-screen): opening projects, editor, find/replace, the check
  action and a full debug session against the mock GDB and OpenOCD.
* **Stress tests** (`test_stress.py`): thousands of random or damaged inputs
  for every parser (they may refuse input, never crash), 2000-file projects,
  parallel builds, cancelling, 100 000 lines of compiler output, a 3000-file
  `.uvprojx`. Fixed random seeds keep failures reproducible.
* **Real simulation tests** (`test_real_simulation.py`, skipped without Renode
  or QEMU): test programs written for the suite run in the simulators - the
  FreeRTOS example on STM32F103/STM32F407/nRF52 (every task in its expected
  state), a UART "hello" and a GPIO blinker on the simulated STM32F103, a program
  that faults, one that fails an assert, one that writes to missing memory, and
  a GUI debug session that halts and reads the RTOS view. Point them at tools
  with `FORGEM_TEST_RENODE`, `FORGEM_TEST_QEMU`, `FORGEM_TEST_PACKS`.
* **Real toolchain tests** (`test_real_toolchain.py`, skipped when
  `arm-none-eabi-gcc` is missing): every seed device and the imported Keil-style
  sample are built and verified for real; flash overflow, compile errors and
  linker errors must be reported with file and line; C++ and preprocessed
  assembler build; the generated Makefile must produce valid firmware; and real
  GDB output is parsed.

---

## Using the IDE

* **Window layout.** Menu bar and toolbar (New/Open/Save, **Build**, **Rebuild All**,
  **Download to Board**, **Start Debug**, run/halt/step buttons). Left: *Project*
  and *Registers*. Centre: editor tabs. Bottom: *Build*, *Output*, *Debug Console*.
  Right: *Watch* / *Call Stack*, *Peripherals* / *Memory*. Every panel is a dock
  you can drag, tab together, float or hide (*View* menu). Open files,
  breakpoints and watch expressions are remembered per project (in `.forgem/`);
  the window's size, position and panel layout are remembered between runs. The
  window fits a 1366×768 laptop screen.
* **Look.** A flat, quiet interface built from one design system (see
  [`DESIGN.md`](../DESIGN.md)): surfaces and thin dividers instead of boxes, flat
  table rows, a calm blue accent (the orange is the logo's), Inter and JetBrains
  Mono when installed. The tool bar is grouped: files | build | board | debug and
  simulator | run, halt and step. The status bar shows the debugger state
  ("● Running", "● Halted"), project › target, the device, which tools were
  found, and the cursor position. Empty panels say what to do next (no call
  stack yet, no SVD file loaded…).
* **Layout.** *View › Reset Layout to Default* puts every panel back in its place, size and
  tab group (floating panels dock again); open files, the project and settings are untouched.
  The View menu lists every panel by group (Workspace, Output, Debugging) with a check for
  the ones that are open, plus the tool bar.
* **Themes.** Dark, Light, or *Match the system* (Tools › Preferences › Appearance;
  follows the desktop when it switches). Ctrl+Alt+T toggles dark/light.
* **Projects.** *Project › New Project…* picks a device and writes a C startup
  file, a linker script and a minimal `main.c`. Right-click the project tree to
  add files, create/rename groups, exclude a file from a target or remove it.
  *Project Options…* (Alt+F7) edits device, CPU/FPU, defines, include paths,
  flags, linker script, output and debug-probe settings per target.
* **Editor.** C/C++/assembler highlighting, line numbers, find/replace (Ctrl+F /
  Ctrl+H, match case, whole word, regex), go to line (Ctrl+G), toggle comment
  (Ctrl+/). Build errors and warnings are underlined and marked in the gutter;
  double-click an entry in the *Build* panel to jump to `file:line`.
* **Code intelligence** (the project is indexed in the background; the status
  bar says how many names were found):
  * **Suggestions** - Ctrl+Space (also Meta+Space), or by themselves after three
    letters, or after `.`/`->` for struct members: functions, macros, types,
    enum constants, variables of your project and of every header it includes
    (CMSIS, FreeRTOS, the C library), C keywords, and words of the current file.
    Inside a function its **parameters and local variables come first**
    (badges `p` and `l`; only those in scope at the cursor, innermost first), and
    after `obj.` or `ptr->` the members of *that* variable's struct type come
    first (also through typedefs and CMSIS casts such as `GPIOA->`). Hover and
    Ctrl+click know locals too.
    Each entry has a kind badge (ƒ # T S E v m k) and its signature; the line
    below shows the declaration, the first line of its documentation comment and
    where it is. Enter/Tab accepts (functions get `()` and the cursor inside),
    Esc closes.
  * **Parameter hints** - typing `(` after a function shows its parameters.
  * **Hover** - rest the mouse on a name to see its declaration, documentation
    comment and file:line; on a number to see it in decimal, hex and binary; on
    an `#include` to see which file it is; on an underlined line to see the
    compiler message.
  * **Go to definition** - Ctrl+click (the name is underlined while Ctrl is
    held) or F12: opens an `#include`d header (searched like GCC: the file's
    folder, the include paths, then the compiler's own folders) or the
    definition of a name (the function body is preferred over prototypes and
    macros; a menu appears when there are several). **Alt+Left** goes back.
* **Editor tabs.** A flat strip; the active tab joins the editor with an accent
  line. The close × sits next to the name, shows on the active or hovered tab and
  has its own hover and pressed states; an unsaved file shows a dot instead (×
  on hover). Middle-click or Ctrl+W closes a tab; long names are shortened in
  the middle. The editor also matches brackets and draws indentation guides.
* **Hover cards and suggestions close when they should.** They are drawn inside
  the ForgeM window, and close when you minimize it, switch to another
  application, press Escape, change tab, close the file or the project, or stop
  debugging.
* **Hover help everywhere.** Every toolbar button and menu item explains what it
  does and shows its shortcut; every panel, every field of the Options and
  Settings dialogs, every start-page card and every file of the project tree
  (path, size, lines, last change, excluded or missing) has a tooltip.
* **Build.** F7 builds what changed, Ctrl+Alt+F7 rebuilds everything, *Clean*
  removes `build/<target>/`. The Build panel lists parsed errors/warnings and the
  flash/RAM use from `arm-none-eabi-size`.
* **Flash.** F8 builds if needed, then programs the board with OpenOCD or pyOCD
  (set per target). *Erase Chip* and *Reset Board* are in the *Build* menu.
* **Debug.** Ctrl+F5 builds, starts the GDB server, connects GDB, loads the
  program and runs to `main`. F5 run, Shift+F5 halt, F10/F11/Shift+F11 step
  over/into/out. Click the gutter (or F9) to set breakpoints; the current line is
  highlighted. The *Debug Console* accepts any GDB command (`monitor reset`…).
* **Packs.** *Tools › Device Packs…* reads the public pack index, downloads a
  `.pack`, or installs one from disk. Its devices then appear in the New Project
  wizard with their SVD file attached.
* **Preferences.** *Tools › Preferences…* (Ctrl+,) holds every application-wide
  setting in searchable categories: appearance, editor, keyboard shortcuts, build,
  toolchain paths, debugger, simulation and packs. *Tools › Tool Manager…* shows
  each program ForgeM drives, re-scans the `PATH` and common install folders, and
  installs what is missing.

---

## Architecture

Everything except `forgem/ui` is plain Python without Qt, so the build, flash,
import and parsing logic can be used from scripts and tested without a display.

```
app/
├── main.py                 run from source (re-launches in ./.venv if PySide6 lives there)
├── pyproject.toml          package metadata; entry point `forgem = forgem.cli:main`
├── forgem/
│   ├── cli.py              the `forgem` command (argparse sub-commands)
│   ├── core/               project model, devices, templates, toolchain, build, flash
│   ├── debug/              GDB/MI parser + transport-independent GDB controller
│   ├── svd/                CMSIS-SVD parser
│   ├── packs/              CMSIS-Pack (.pack/.pdsc/.pidx) reading, installing, downloading
│   ├── importers/          .uvprojx -> .forgem converter
│   ├── data/               demo SVD (fictional chip) used by the demo and tests
│   └── ui/                 PySide6 application
└── tests/                  pytest suite + fake tools
```

### `forgem.core` — the engine

* **`project.py`** — the `.forgem` file format. A project is pretty-printed JSON:
  `name`, `active_target`, `groups` (name + file list) and `targets`. A `Target`
  holds the device, `-mcpu`, float ABI/FPU, optimisation, C/C++ standards,
  defines, include paths, extra C/C++/asm/linker flags, libraries, linker script,
  output folder/name, `.hex`/`.bin` switches, per-target excluded files and a
  `DebugSettings` block (probe `openocd`/`pyocd`, interface/target `.cfg`, pyOCD
  target, adapter speed, GDB port, SVD file, run-to-main, erase/verify/reset).
  Paths are stored relative to the project file with `/`, so projects can be moved
  or committed. Unknown keys are ignored and missing ones get defaults; a file
  written by a *newer* format version is refused. Saving is atomic.
* **`devices.py`** — the device database: six seed parts (STM32F103C8, STM32F401RE,
  STM32F407VG, nRF52832, RP2040, LPC1768) with core, FPU, flash/RAM layout, IRQ
  count and OpenOCD/pyOCD target names, plus user devices from
  `~/.config/forgem/devices/*.json` (written by the pack installer). Lookup is
  case-insensitive and accepts package suffixes (`STM32F103C8T6`).
  `core_to_gcc_cpu` / `fpu_for_core` translate CMSIS core names to GCC flags.
* **`templates.py`** — text written for this project: a C startup file (vector
  table, `.data` copy, `.bss` clear, weak default handlers), a GNU ld linker
  script from the memory layout (with RP2040 `.boot2` handling), a SysTick blinky
  `main.c`, and `create_project()` which never overwrites existing files.
* **`toolchain.py`** — finds `arm-none-eabi-*`, GDB (`arm-none-eabi-gdb` or
  `gdb-multiarch`), OpenOCD, pyOCD and make: explicit settings first, then `PATH`,
  then common folders (`/opt/*arm*/bin`, xPack, PlatformIO). Returns a
  `Toolchain` of absolute paths plus readable `problems`.
* **`builder.py`** — two phases. *Planning* (`plan_build`) is pure: it builds the
  argv for every compile (`-c … -MMD -MP -MF x.d -o obj/<path>.o`), the link
  (`-T script`, `--specs=nano.specs`, `-Wl,-Map=…`, `-Wl,--gc-sections`), `objcopy`
  to `.hex`/`.bin`, and `size`. An object is rebuilt only if it is missing, older
  than its source or any header listed in its `.d` file, or its exact command
  line changed (hashes kept in `build/<target>/.forgem-state.json`). *Running*
  (`run_plan`) compiles in parallel threads, streams output to a callback, parses
  diagnostics and sizes, and can be cancelled. `generate_makefile` writes an
  equivalent stand-alone GNU Makefile.
* **`diagnostics.py`** — turns `file:line:col: error|warning|note: …`, GNU ld
  `undefined reference` lines and linker failures (region overflow, missing
  library) into `Diagnostic` objects; parses Berkeley `size` output.
* **`flasher.py`** — pure argv builders: OpenOCD `program <elf> verify reset exit`,
  `flash erase_sector 0 0 last`, `reset run`, and `gdb_port N`; pyOCD `flash`,
  `erase --chip`, `reset`, `gdbserver --port N --persist`. `run_command` runs one
  synchronously for the CLI (the GUI uses `QProcess`).
* **`elfinfo.py`** — a pure-Python reader for 32-bit Arm ELF files (load
  segments, sections, symbols, float-ABI flag) and Intel HEX (checksums
  verified). Damaged files raise `ElfError`/`HexError`, never anything else.
* **`checker.py`** — `forgem check`: finds projects, prepares them in a work
  folder, builds every target, verifies the firmware (see *Checking projects*)
  and optionally tests on the board; renders text, Markdown or JSON reports.
* **`simulator.py`** — board choice and command lines for both simulators
  (`plan_simulation` → Renode when it models the chip, else the QEMU machine
  whose memory map and core fit the ELF), ForgeM's Renode register models, and
  the QEMU/Renode installers.
* **`settings.py`** — per-user settings in `~/.config/forgem/settings.json`
  (`$FORGEM_CONFIG_DIR` overrides the folder; the tests use that).

### `forgem.debug` — talking to GDB

* **`mi_parser.py`** — a small recursive-descent parser for the GDB/MI output
  grammar (GDB manual, "GDB/MI Output Syntax"). Each line becomes an `MiRecord`
  (`result` `^done/^error/^running/^connected`, `exec` `*stopped/*running`,
  `status` `+download`, `notify` `=…`, streams `~ @ &`, prompt). C-strings are
  unescaped (including octal UTF-8 bytes), tuples become dicts, lists become
  lists; repeated keys are collected; malformed lines never raise.
* **`gdb_controller.py`** — `GdbController` knows MI but not I/O: give it a
  `write(line)` function and `feed()` it every line GDB prints. Commands get
  numeric tokens and per-command callbacks; `*stopped`, `*running`, console text,
  notifications and errors go to event listeners (`on("stopped", fn)`). Helper
  methods spell the commands (`connect_remote`, `load`, `break_insert`,
  `exec_next`, `read_memory`, `register_values`…) and decoder functions turn
  results into `Frame`, `Variable` and `Breakpoint` objects. `GdbProcess` wraps
  it with `subprocess` for scripts and tests.

* **`freertos.py`** — FreeRTOS awareness. A generator walks the kernel's
  lists (`pxReadyTasksLists[]`, delayed, pending, suspended, terminating) and
  TCBs by yielding GDB expressions and memory reads; `run_sync` drives it over a
  blocking connection (checker, tests) and `AsyncReader` over the GUI's
  non-blocking one, so one piece of code serves both.
* **`live.py`** — reading memory while the target runs: `QmpMemory`,
  `RenodeMemory`, `OpenOcdMemory` (`connect(kind, port)`), `resolve_signal`
  (the Logic Analyzer syntax), a threaded `Sampler` with CSV export, and
  `RtosSampler` (running task, CPU share, tick rate).

### `forgem.svd` — peripheral descriptions

`parser.py` reads CMSIS-SVD into `Device → Peripheral → Register → Field`. It
handles `derivedFrom`, inherited `size`/`access`/`resetValue`, `<cluster>`s
(flattened as `CH0_CCR`), `dim` arrays of peripherals, registers and fields
(`%s`, `[%s]`, `dimIndex` lists and ranges), the three ways of giving bit
positions, and `enumeratedValues`. `decode_fields()` splits a register value into
field values with their symbolic names.

### `forgem.packs` — CMSIS-Packs

`cmsis_pack.py` parses `.pdsc` device trees (family → subFamily → device →
variant, inheriting processor, memory and SVD), reads the `.pdsc` inside a
`.pack` zip, installs a pack under `~/.config/forgem/packs/<vendor>/<name>/<ver>/`
(refusing zip entries that would escape that folder) and registers its devices.
It also reads the public pack index (`.pidx`) and downloads packs with `urllib`.

`components.py` uses installed packs from projects: a `ComponentRef`
(`Cclass:Cgroup:Csub:Cvariant` + the pack it comes from) is looked up in the
pack's `.pdsc`, its `<conditions>` are evaluated for GCC (`require` / `accept` /
`deny` on `Tcompiler`, `Dcore`, `Dfpu`, `Dname`...), and the matching source
files and include folders are returned (config and template files are skipped).
`device_compile_info` gives a device's header folder and `<compile define>`.
`fetch_and_install` downloads a pack by `Vendor.Name[.version]`.

### `forgem.importers` — `.uvprojx`

`uvprojx.py` reads the XML of your own project file: targets, groups and files,
device and `Cpu` memory string, optimisation and C99 settings, defines, include
paths and misc options. Known compiler options are translated to GCC; anything
else is dropped **with a warning**. Things GCC cannot use are reported and
replaced: scatter files → a generated GNU ld script; ARM-syntax assembler startup
files (`AREA`/`EXPORT`/`DCD`) → excluded and replaced by a generated C startup;
armlink `.lib` files → warned. All warnings are also saved in the project's
`notes` and shown when it opens.

Projects that use the *Run-Time Environment* (the `<RTE>` section) are
supported too:

* the config files copied into the project's `RTE/` folder (startup, system
  file, `RTE_Device.h`, RTOS config...) join an **RTE** group, and their folders
  plus `RTE/_<target>` (for `RTE_Components.h`) become include paths;
* the ARM-syntax startup's `__Vectors` table is read, so the generated GCC
  startup keeps the **same handler names in the same slots**
  (`EXTI0_IRQHandler`, `USART1_IRQHandler`...) and the same stack/heap sizes;
* components are taken from installed packs (sources chosen by GCC
  conditions, include folders, the device's header folder and define such as
  `STM32F10X_MD`), and `_RTE_` is defined; missing packs are named in a warning
  (`--fetch-packs` downloads them);
* a copied RTE source whose headers can't be found (e.g. the system file when
  the device pack isn't installed) is left out with a warning instead of
  failing the build;
* Arm Compiler 6 C dialects become their GNU form (`c90` → `gnu99`, `c99` →
  `gnu99`...), because armclang accepts `//` comments and `for (int i...)` there
  and GCC wouldn't.

Tested on a real set of ten STM32F103 Keil projects (GPIO, EXTI, NVIC, SysTick,
USART, LCD and FreeRTOS): all import and build with GCC and pass every firmware
check, with interrupt handlers in the right vector slots.

### `forgem.ui` — the desktop app

* `app.py` — creates the `QApplication`, theme and main window; implements
  `--screenshot` (opens without taking focus, loads a demo project, draws about
  120 frames, saves the window as PNG, exits).
* `main_window.py` — menus, toolbar, docks, status bar and all actions. Builds run
  in a `QThread` (`BuildWorker`) using `builder.run_plan`; flashing uses `QProcess`, so the
  UI never blocks. Closing the window during a debug session waits for the session to end
  without blocking (at most 20 s).
* `debug_session.py` — `DebugSession`, the single owner of one debug session (ADR 0005). The
  GDB server (simulator, OpenOCD or pyOCD) runs in a shared `SimulationSession` on a worker
  thread; GDB is a `QProcess`. `stop()` returns at once and `ended` is emitted when every
  process, port and work folder it owned is released.
* `editor.py` — `CodeEditor` (gutter with line numbers, breakpoints, diagnostics
  and the current-line arrow), `EditorTabs` and the find/replace `FindBar`.
* `highlighter.py` — C/C++/GNU-assembler syntax highlighting.
* `project_tree.py` — the groups → files tree with its context menu and target
  selector.
* `panels.py` — Output, Build (log + problem list) and Debug Console panels.
* `debug_session.py` — starts the GDB server, then GDB, connects, loads, inserts
  breakpoints and runs to `main`, translating controller events to Qt signals.
* `debug_views.py` — Registers (with xPSR decoding), Call Stack, Watch/Locals,
  Memory (hex + ASCII), Peripherals (SVD tree, read while halted) and RTOS
  (tick card + task table with state badges and stack bars).
* `start_page.py` — the welcome screen: gradient banner with tool status,
  action cards, searchable recent-project cards (chip, target, last change,
  remove button). It gets the whole window; panels return with a project.
* `dialogs.py` — New Project wizard, Project Options, Pack Manager.
* `preferences.py` — the Preferences Center (`CATEGORIES`, `PrefRow`, keymap page).
* `code_intel.py` — background indexing (`CodeIntel`) and the suggestion popup;
  the scanner itself is `forgem/core/symbols.py` (Qt-free: comments/strings
  blanked, statements split at brace depth 0 and classified; `#include`
  resolution; `ProjectIndex` rescans only changed files).
* `tool_manager.py` — Tool Manager and Simulator Manager: discovery, state-aware actions, install plans, progress and cancel (model in `core/tools.py`).
* `analyzer.py` — the Logic Analyzer (`LogicAnalyzer`, `ScopeView`), the RTOS
  live graphs (`RtosGraphs`) and `LiveHub`, which opens the session's side
  channel and shares it between them.
* `tabs.py` — the editor tab bar with its own close/unsaved button.
* `tips.py` — every hover text in one place (actions, panels, dialog fields).
* `design.py` — the design tokens: colour palettes, spacing, radii, sizes, type, fonts.
* `themes.py` — builds the dark/light/system themes and the style sheet from the tokens.
* `icons.py` — the outline icon set, drawn in code.
* `widgets.py` — shared components: empty states, flat lists, dialog polishing.
* `transient.py` — hover cards and the popup lifecycle (what closes them, stale requests).
* `about.py` — the About dialog.
* `showcase.py` — developer-only component showcase (`python -m forgem.ui.showcase`): every
  control family in its states, with the real styles, in either theme.
* `assets/lucide/` — the bundled Lucide icons and their licence.

---

## Extending ForgeM

* **A new device:** add a `_dev(...)` line in `core/devices.py`, or drop a JSON
  list of device dicts into `~/.config/forgem/devices/`.
* **A new probe tool:** add argv builders in `core/flasher.py` next to the
  OpenOCD/pyOCD ones and a choice in the Project Options dialog.
* **A new MI command:** add a helper on `GdbController` and, if it returns data,
  a decoder function beside `frames_from`.
* **A new importer:** add a module under `forgem/importers/` returning a
  `Project`, and a sub-command in `cli.py`.

## Why Python (and not Rust)?

ForgeM's heavy lifting is done by GCC, GDB, OpenOCD and pyOCD; the IDE mostly
reads files, builds command lines, parses text and draws Qt widgets, where
Python's speed is ample (a 2000-file project plans in well under a second).
Python + PySide6 keeps the code short and easy to read and change, uses Qt's
mature editor and docking widgets, and lets the core be reused from scripts and
tests. Rust would give a single fast binary and stricter typing, but Qt
bindings for Rust are less complete and every change takes more code. A later
option is to move one hot spot (e.g. a big-symbol ELF browser) into a Rust
extension module without rewriting the app.

## Third-party assets

* **Lucide icons** (ISC licence): the SVG files in `forgem/ui/assets/lucide/`, with their
  `LICENSE`. They are bundled; nothing is downloaded while ForgeM runs.
* **Inter** and **JetBrains Mono** fonts (SIL Open Font License 1.1): `forgem/ui/assets/fonts/`,
  with `OFL-Inter.txt` and `OFL-JetBrainsMono.txt`.

## License

MIT — see [LICENSE](../LICENSE).
