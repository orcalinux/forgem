<div align="center">

<img src="docs/assets/logo.png" alt="ForgeM logo" width="112">

# ForgeM

**Open Embedded Systems Engineering Platform**<br>
**Build. Simulate. Debug. Verify. Engineer.**<br>
Firmware editing, builds, flashing, debugging, simulation and analysis for Arm Cortex-M in one MIT-licensed desktop application.

[![CI](https://github.com/orcalinux/forgem/actions/workflows/ci.yml/badge.svg)](https://github.com/orcalinux/forgem/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-4E5CEB.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg?logo=python&logoColor=white)
![Qt 6 / PySide6](https://img.shields.io/badge/Qt%206-PySide6-41CD52.svg?logo=qt&logoColor=white)
![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-555.svg)

[Install](#install) · [Features](#features) · [Coming from Keil](#coming-from-keil) · [Command line](#command-line) · [Documentation](docs/index.md) · [Contributing](CONTRIBUTING.md)

<img src="docs/screenshots/current/debug-halted-dark.png" alt="Current ForgeM UI: real firmware halted in Renode, Autos, Arguments, Locals, CPU registers and recorded software-sampled counters" width="100%">

<sub>Current application, December 2, 2026. Real GCC-built firmware and GDB/Renode data; the target is halted and the plots retain the last software samples.</sub>

</div>

---

## Why ForgeM

ForgeM is an original, open-source engineering platform for embedded systems. Its goal is one coherent desktop
environment for firmware development, debugging, virtual hardware, simulation, instrumentation and verification,
built on open tools rather than locked to one vendor.

**What exists today** is a complete Arm Cortex-M firmware workflow. Larger studios (virtual hardware lab, RTOS trace,
HDL co-simulation, electronics) are on the [roadmap](docs/development/MASTER_ROADMAP.md) and are not part of this release.

The architecture is a **Core Application + Engine Adapters + Optional Feature Packs + Extension SDK**.
The shared desktop core and dedicated Renode/QEMU adapters exist today. Broader feature packs and the
extension SDK are planned; engines remain optional installations. The
[capability matrix](docs/development/product-capabilities.md) separates verified workflows from partial,
missing and hardware-dependent functionality.

- **Runs where you work.** One Python/Qt 6 application for Linux, macOS and Windows.
- **Brings your projects with it.** Import your existing `.uvprojx` projects in one step.
- **Built on open tools.** It drives the GNU Arm toolchain, GDB, OpenOCD and pyOCD, and reads public CMSIS-Pack and CMSIS-SVD files. There's no licence server, no dongle and no code-size limit.
- **No board needed to start.** Run and debug firmware in the Renode or QEMU simulator, including a FreeRTOS example.
- **Scriptable.** Build, flash, import, check and simulate from a headless CLI, ready for CI pipelines.

ForgeM is not affiliated with Arm. It contains no code, artwork or files from Keil or any other commercial IDE;
Keil compatibility (project import, CMSIS-Packs) is one feature, not the product's definition.

## Features

| | |
|---|---|
| **Editor** | Syntax highlighting, code completion (`Ctrl+Space`), go to definition (`F12` / `Ctrl+click`), in-editor find and replace with regex and selection scope, code folding, a minimap, multiple cursors (`Alt+click`, `Alt+J`), editor zoom, a shared gutter whose marker lanes never shift the source, embedded file-type icons, variable values on hover while debugging |
| **Search** | Find in Files and Replace in Files with include/exclude patterns, build-output exclusions, a replacement preview and cancellation |
| **Build** | `arm-none-eabi-gcc` with Debug and Release targets, parallel builds, clickable errors, Flash and RAM usage after every build, GNU Makefile export |
| **Flash** | OpenOCD or pyOCD: download, erase, verify, reset (ST-LINK, CMSIS-DAP/DAPLink, J-Link and more, through those tools) |
| **Debug** | GDB/MI: run, halt, step into, over and out, Run to Cursor, call stack, core registers, memory; Disassembly with interleaved source and instruction stepping; Variables inspector with Autos, Arguments, Locals, Watches and a searchable Globals & Statics catalogue |
| **Breakpoints** | Dockable Breakpoints panel with counters; enable/disable without losing settings; conditions, ignore counts, function, address and temporary breakpoints; hardware breakpoints and watchpoints where the debugger accepts them; saved per project |
| **Peripherals** | CMSIS-SVD register and bit-field view, read live while halted |
| **RTOS** | FreeRTOS task snapshots with state, priority and stack estimates, plus RTOS Live Graphs of sampled running-task observations (not CPU utilization or a scheduler trace) |
| **Logic Analyzer** | GUI-driven global-variable, bit, safe SVD register and address plots; labels, formats, profiles, zoom/pan/fit and CSV; host sampling, not hardware trace |
| **Firmware analysis** | Actual ELF regions, static allocation, sections and largest symbols; JSON export |
| **Simulator** | Renode or QEMU instead of a board: same debugger, same views |
| **Devices** | Built-in device list plus CMSIS-Pack install (`.pack` / `.pdsc`) |
| **Project check** | Build and verify a whole folder of projects (vector table, entry point, memory layout), optionally in the simulator |
| **Workspace** | Dockable, tabbable, floatable panels; **View › Reset Layout to Default**; dark and light themes |
| **Preferences** | Searchable Preferences Center (`Ctrl+,`) for appearance, editor behaviour, keyboard shortcuts (with conflict checks and import/export), build, toolchains, debugger, simulation and packs |
| **Tool Manager** | Finds GCC, GDB, OpenOCD, pyOCD, Make, Renode and QEMU, shows version and owner, and installs missing ones through APT or a ForgeM-managed download (QEMU and Renode downloads are SHA-256 checked) |
| **Discovery and Help** | Command Palette, configurable shortcuts and a searchable offline documentation site in a lazy Qt WebEngine Help Center, with semantic icons shared by the Help menu and the documentation |

<table>
<tr>
<td width="50%"><img src="docs/screenshots/current/workspace-light.png" alt="Current ForgeM light theme: editor with minimap, Variables inspector, Disassembly tab and successful firmware build"></td>
<td width="50%"><img src="docs/screenshots/current/start-dark.png" alt="Current ForgeM start page: project creation, FreeRTOS example, import, project checks, device packs, Tool Manager and Documentation"></td>
</tr>
<tr>
<td align="center"><sub>Light theme</sub></td>
<td align="center"><sub>Start page: engineering workflows and environment tools</sub></td>
</tr>
</table>

<details>
<summary><b>Tool Manager and Preferences</b></summary>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/current/tools-dark.png" alt="Current Tool Manager showing detected tool versions, ownership and state-specific actions"></td>
<td width="50%"><img src="docs/screenshots/current/prefs-editor-dark.png" alt="Current searchable Preferences Center with editor options"></td>
</tr>
</table>

</details>

All images are captures of the production application, refreshed on December 2, 2026.
[Capture commands and provenance](docs/screenshots/current/README.md) are kept with the images.

## Install

The Debian packaging foundation uses distribution Python/Qt and bundles the generated
offline documentation. Build a local package with:

```sh
scripts/build-deb.sh
sudo apt install ./dist/forgem_0.4.0_all.deb
forgem
```

The package is tested in clean **Debian 13** and **Ubuntu 26.04 LTS** amd64 containers,
including offline Help and actual firmware builds. Ubuntu 24.04 lacks the required
distribution PySide6 WebEngine module. This is a local build command,
not a claim that a binary release has been published. See
[packaging](docs/development/packaging.md) for dependency policy and verification limits.

ForgeM needs **Python 3.10 or newer**. The tools it drives are installed separately, and any you leave out simply turn the matching feature off. **Tools › Tool Manager** shows what ForgeM found and where, and installs what is missing.

From a source checkout on Linux or macOS, the easy launcher creates the local Python
environment and installs dependencies on first use:

```sh
./run.sh
./run.sh --install-command     # then start it with: forgem
./run.sh --install-desktop     # Linux applications menu and desktop icon
scripts/build-docs.sh          # build the offline Help site once in a source checkout
```

The interface uses ForgeM's original **Wireline M** identity and **Cobalt** design system.
See the [logo concept study](docs/brand/README.md), [component standards](DESIGN.md),
and [rendered review and regression evidence](docs/PRODUCT_REFINEMENT.md).

**Ctrl+Shift+P** searches commands. The offline **Help** center includes getting started,
debugging, signal visualization, FreeRTOS and troubleshooting. Build an ELF, then open
**Build → Firmware Memory Analysis** for actual regions, sections and largest symbols.
Read the [current capability matrix](docs/development/product-capabilities.md),
[known issues](docs/development/known-issues.md) and
[release readiness](docs/development/release-readiness.md) for verified scope and limitations.

| You need | For |
|---|---|
| GNU Arm toolchain (`arm-none-eabi-gcc`) | Building |
| `arm-none-eabi-gdb` or `gdb-multiarch` | Debugging |
| OpenOCD or pyOCD | Flashing and on-board debugging |
| Renode or QEMU (`qemu-system-arm`) | Optional: simulation without a board |

<details open>
<summary><b>Linux</b> (Debian / Ubuntu)</summary>

```bash
sudo apt install python3-venv gcc-arm-none-eabi libnewlib-arm-none-eabi gdb-multiarch openocd
git clone https://github.com/orcalinux/forgem.git && cd forgem
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
forgem
```

On Linux x86-64, ForgeM can install Renode and QEMU for you: run `forgem tools install renode qemu`, or use **Tools › Simulator Manager…**.
</details>

<details>
<summary><b>macOS</b> (Apple silicon or Intel)</summary>

```bash
brew install python open-ocd qemu          # pyOCD instead of OpenOCD: pip install pyocd
brew install --cask gcc-arm-embedded
git clone https://github.com/orcalinux/forgem.git && cd forgem
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
forgem
```

ForgeM also looks in `/Applications/ArmGNUToolchain`, `/opt/homebrew/bin` and `/usr/local/bin`.
</details>

<details>
<summary><b>Windows</b> 10 / 11</summary>

1. Install [Python 3](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.
2. Install the [Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) (arm-none-eabi). It includes GDB.
3. Install [OpenOCD](https://github.com/xpack-dev-tools/openocd-xpack/releases) (xPack) or run `pip install pyocd`.

```powershell
git clone https://github.com/orcalinux/forgem.git; cd forgem
py -m venv .venv; .venv\Scripts\activate
pip install -e .
forgem
```

ForgeM also looks in `Program Files\Arm GNU Toolchain …`, `Program Files\Arm\GNU Toolchain …` and the xPack folders.
</details>

Settings, packs and installed tools are kept in `~/.config/forgem` on Linux, `~/Library/Application Support/ForgeM` on macOS and `%APPDATA%\ForgeM` on Windows. Set `FORGEM_CONFIG_DIR` to use another folder.

## Coming from Keil

| | Keil µVision (MDK) | ForgeM |
|---|---|---|
| Licence | Proprietary; the free Community edition is for non-commercial use | MIT, open source, free for any use |
| Host platforms | Windows | Linux, macOS, Windows |
| Compiler | Arm Compiler 6 (`armclang`) | GNU Arm toolchain (`arm-none-eabi-gcc`) |
| Debug probes | ULINK, CMSIS-DAP, ST-LINK, J-Link… | Any probe OpenOCD or pyOCD supports |
| Simulation | Built-in instruction simulator | Renode / QEMU whole-board simulation |
| Device support | CMSIS-Packs | CMSIS-Packs (`.pack`, `.pdsc`) and built-in devices |
| Projects | `.uvprojx` | `.forgem` (JSON); imports `.uvprojx` |
| Automation | `UV4` command line | `forgem` CLI for build, flash, import, check and simulate |

Arm also offers **Keil Studio**, a set of VS Code extensions that runs on Linux, macOS and Windows under the same MDK licences. ForgeM is a standalone desktop IDE under the MIT licence.

**Importing a project:** use **File › Import .uvprojx…** (or **Import Keil project** on the start page), or run:

```bash
forgem import MyBoard.uvprojx -o MyBoard.forgem
forgem build  MyBoard.forgem
```

The importer keeps targets, groups and files, device memory, defines, include paths and Run-Time Environment components. Compiler-specific source can require porting; the [import guide](docs/user-guide/examples.md) explains the workflow and limitations.

## Command line

Everything below runs without Qt, so it works on a CI runner:

```bash
forgem new      blinky --device STM32F103C8            # a ready-to-build project
forgem build    blinky/blinky.forgem -t Release -j 8
forgem flash    blinky/blinky.forgem --probe pyocd
forgem import   MyBoard.uvprojx
forgem check    ~/my-projects --strict --report report.md
forgem packs    install Keil.STM32F1xx_DFP.2.4.1
forgem simulate rtos/rtos.forgem                        # build, run in Renode/QEMU, show tasks
forgem toolchain                                        # which tools were found
```

Exit status is `0` on success, `1` when a build or flash fails, and `2` for a usage error.

## Keyboard

| Action | Key |
|---|---|
| Build / Rebuild All | `F7` / `Ctrl+Alt+F7` |
| Download to board | `F8` |
| Start / stop debugging | `Ctrl+F5` |
| Run, step over, into, out | `F5`, `F10`, `F11`, `Shift+F11` |
| Toggle / enable-disable breakpoint | `F9` / `Ctrl+F9` |
| Run to Cursor | `Ctrl+F10` |
| Find, replace, go to line | `Ctrl+F`, `Ctrl+H`, `Ctrl+G` |
| Find / Replace in Files | `Ctrl+Shift+F` / `Ctrl+Shift+H` |
| Zoom in, out, reset | `Ctrl++` (or `Ctrl+=`), `Ctrl+-`, `Ctrl+0` |
| Command Palette | `Ctrl+Shift+P` |
| Preferences, keyboard shortcuts | `Ctrl+,`, `Ctrl+Alt+K` |
| Completion, go to definition | `Ctrl+Space`, `F12` |

Every action's shortcut is shown in its menu entry and tooltip.

## Architecture

```
forgem/
├── core/       projects, builder, toolchain discovery, flasher, simulator, checker   (no Qt)
├── debug/      GDB/MI controller, FreeRTOS reader, live sampling                     (no Qt)
├── svd/        CMSIS-SVD parser
├── packs/      CMSIS-Pack download and index
├── importers/  .uvprojx import
├── cli.py      the headless command line
└── ui/         PySide6 desktop app: design system (design.py, themes.py), icons, editor, panels
```

The engine has no Qt dependency, so the CLI and the tests use it directly. The interface follows the [design system](DESIGN.md): semantic colour tokens, a spacing and size scale, Inter and JetBrains Mono, and Lucide icons. Run `python -m forgem.ui.showcase` to see every control in every state.

## Development

```bash
pip install -e ".[test]"
QT_QPA_PLATFORM=offscreen python -m pytest          # ~330 tests; no board needed
python main.py --screenshot shot.png                 # open a demo project, save a picture, exit
```

See [CONTRIBUTING.md](CONTRIBUTING.md), the [User Guide](docs/user-guide/index.md), [developer documentation](docs/development/index.md), and [CHANGELOG.md](CHANGELOG.md).

## Credits

- [Lucide](https://lucide.dev) icons, under the ISC licence
- [Inter](https://rsms.me/inter/) and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) fonts, under the SIL Open Font License 1.1
- The GNU Arm toolchain, GDB, OpenOCD, pyOCD, Renode and QEMU, which ForgeM drives as separate programs

*Arm, Keil, µVision and Cortex are trademarks or registered trademarks of Arm Limited (or its subsidiaries). They are used here only to describe compatibility.*

## License

[MIT](LICENSE) © ForgeM contributors
