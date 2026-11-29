<div align="center">

<img src="docs/assets/logo.png" alt="ForgeM logo" width="112">

# ForgeM

**The open-source, cross-platform IDE for Arm Cortex-M.**<br>
Edit, build, flash, debug and simulate firmware from one window on Linux, macOS and Windows.

[![CI](https://github.com/orcalinux/forgem/actions/workflows/ci.yml/badge.svg)](https://github.com/orcalinux/forgem/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-E0915A.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg?logo=python&logoColor=white)
![Qt 6 / PySide6](https://img.shields.io/badge/Qt%206-PySide6-41CD52.svg?logo=qt&logoColor=white)
![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-555.svg)

[Install](#install) · [Features](#features) · [Coming from Keil](#coming-from-keil) · [Command line](#command-line) · [Guide](docs/GUIDE.md) · [Contributing](CONTRIBUTING.md)

<img src="docs/screenshots/workspace-dark.png" alt="ForgeM workspace, dark theme: project tree, editor with a breakpoint, build result, watch and registers" width="100%">

</div>

---

## Why ForgeM

Keil µVision is a capable embedded IDE, but it runs only on Windows and it is proprietary.
ForgeM is an independent, MIT-licensed alternative for the same everyday workflow:

- **Runs where you work.** One Python/Qt 6 application for Linux, macOS and Windows.
- **Brings your projects with it.** Import your existing `.uvprojx` projects in one step.
- **Built on open tools.** It drives the GNU Arm toolchain, GDB, OpenOCD and pyOCD, and reads public CMSIS-Pack and CMSIS-SVD files. There's no licence server, no dongle and no code-size limit.
- **No board needed to start.** Run and debug firmware in the Renode or QEMU simulator, including a FreeRTOS example.
- **Scriptable.** Build, flash, import, check and simulate from a headless CLI, ready for CI pipelines.

ForgeM is not affiliated with Arm. It contains no code, artwork or files from Keil or any other commercial IDE.

## Features

| | |
|---|---|
| **Editor** | Syntax highlighting, code completion (`Ctrl+Space`), go to definition (`F12` / `Ctrl+click`), find and replace, breakpoints in the gutter, variable values on hover while debugging |
| **Build** | `arm-none-eabi-gcc` with Debug and Release targets, parallel builds, clickable errors, Flash and RAM usage after every build, GNU Makefile export |
| **Flash** | OpenOCD or pyOCD: download, erase, verify, reset (ST-LINK, CMSIS-DAP/DAPLink, J-Link and more, through those tools) |
| **Debug** | GDB/MI: run, halt, step into, over and out, watch, locals, call stack, core registers, memory |
| **Peripherals** | CMSIS-SVD register and bit-field view, read live while halted |
| **RTOS** | FreeRTOS task list with state, priority and stack use, plus live graphs |
| **Logic Analyzer** | Plot variables, single bits, SVD registers or raw addresses while the program runs; export to CSV |
| **Simulator** | Renode or QEMU instead of a board: same debugger, same views |
| **Devices** | Built-in device list plus CMSIS-Pack install (`.pack` / `.pdsc`) |
| **Project check** | Build and verify a whole folder of projects (vector table, entry point, memory layout), optionally in the simulator |
| **Workspace** | Dockable, tabbable, floatable panels; **View › Reset Layout to Default**; dark and light themes |

<table>
<tr>
<td width="50%"><img src="docs/screenshots/workspace-light.png" alt="ForgeM in the light theme"></td>
<td width="50%"><img src="docs/screenshots/start-page.png" alt="ForgeM start page"></td>
</tr>
<tr>
<td align="center"><sub>Light theme</sub></td>
<td align="center"><sub>Start page: new project, FreeRTOS example, Keil import</sub></td>
</tr>
</table>

## Install

ForgeM needs **Python 3.10 or newer**. The tools it drives are installed separately, and any you leave out simply turn the matching feature off. **Tools › Settings** shows what ForgeM found and where.

| You need | For |
|---|---|
| GNU Arm toolchain (`arm-none-eabi-gcc`) | Building |
| `arm-none-eabi-gdb` or `gdb-multiarch` | Debugging |
| OpenOCD or pyOCD | Flashing and on-board debugging |
| Renode or QEMU (`qemu-system-arm`) | Optional: simulation without a board |

<details open>
<summary><b>Linux</b> (Debian / Ubuntu)</summary>

```bash
sudo apt install python3-venv gcc-arm-none-eabi gdb-multiarch openocd
git clone https://github.com/orcalinux/forgem.git && cd forgem
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
forgem
```

On Linux x86-64, ForgeM can install Renode and QEMU for you: run `forgem tools install renode qemu`, or use **Tools › Install Simulators (Renode, QEMU)…**.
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

The importer keeps targets, groups and files, the device and its memory, defines, include paths and Run-Time Environment components. Arm Compiler options are translated to GCC. Scatter files become a generated GNU ld script, and Arm-syntax startup files are replaced by a generated C startup with the same vector table. Anything GCC can't use is reported as a warning in the project. The [guide](docs/GUIDE.md#forgemimporters--uvprojx) has the details.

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
| Toggle breakpoint | `F9` |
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

See [CONTRIBUTING.md](CONTRIBUTING.md) to get started, [docs/GUIDE.md](docs/GUIDE.md) for the full user and developer guide, and [CHANGELOG.md](CHANGELOG.md) for what changed.

## Credits

- [Lucide](https://lucide.dev) icons, under the ISC licence
- [Inter](https://rsms.me/inter/) and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) fonts, under the SIL Open Font License 1.1
- The GNU Arm toolchain, GDB, OpenOCD, pyOCD, Renode and QEMU, which ForgeM drives as separate programs

*Arm, Keil, µVision and Cortex are trademarks or registered trademarks of Arm Limited (or its subsidiaries). They are used here only to describe compatibility.*

## License

[MIT](LICENSE) © ForgeM contributors
