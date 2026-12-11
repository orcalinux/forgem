# Command line

`forgem --help` and `forgem <command> --help` are authoritative for the installed
version. Command-line project operations do not need to open the GUI.

```sh
forgem --version
forgem devices
forgem toolchain
forgem new ./blinky --device STM32F407VG --probe simulator
forgem build ./blinky/blinky.forgem -t Debug
forgem simulate ./blinky/blinky.forgem --run-ms 2000
```

| Command | Useful options / purpose |
|---|---|
| `gui [project]` | Open the IDE and optional project |
| `build project` | `-t`, `--rebuild`, `--clean`, `-j`, `-v`, `--makefile FILE` |
| `flash project` | `--image`, `--probe openocd\|pyocd`, `--erase`, `--no-verify`, `--no-reset` |
| `import file` | Convert `.uvprojx`; `-o`, `--fetch-packs` |
| `packs list` | List installed CMSIS packs |
| `packs install SPEC...` | Vendor/name/version, pack URL or local `.pack` |
| `new folder` | `--device`, `--name`, `--probe`, `--example blinky\|freertos`, `--fetch-packs` |
| `check paths...` | Build/verify project files or recursively discovered folders |
| `simulate project [--engine renode\|qemu]` | Build and run in a compatible simulator; `--engine` overrides the automatic choice |
| `engines [--refresh]` | List simulation engines: path, checked version and compatibility, capabilities and boards |
| `tools list` / `tools install` | Managed Renode/QEMU helpers |
| `devices` | Known device metadata; `--json` |
| `toolchain` | Detected tools with checked version, compatibility and restrictions; `--json`, `--check`, `--refresh`, `--redact` |
| `doctor` | One installation report: tool health, simulation engines and the device database; `--json`, `--check`, `--refresh`, `--redact` |

The subcommands and their summaries come from the same catalog as the GUI's command
palette, so **Ctrl+Shift+P** finds a GUI command by its command line (for example
`forgem flash`). The [command reference](commands.md) lists every GUI command's
command-line equivalent.

## Tool health

`forgem toolchain` runs each detected tool's version query once (bounded, no shell, cached
for five minutes) and, for GDB and QEMU, asks the installed build what it supports
(`-list-features`, `-machine help`). It prints how each tool was found, its version, and
whether that version is one ForgeM's own tests ran against (**tested**) or **untested**.
Untested versions are not blocked. A version answer is not proof that a board, a probe or
a firmware workflow works.

| Option | Effect |
|---|---|
| `--json` | Machine-readable report (state, version, compatibility, restrictions, probe outcome) |
| `--check` | Exit 3 when a required tool (Arm GCC, Arm binutils, GDB) is missing, 4 when one is incompatible, does not answer or cannot be read; otherwise 0 |
| `--refresh` | Ask the tools again instead of using cached answers |
| `--redact` | Replace your home folder with `~` in paths (for sharing a report) |

Without `--check` the command always exits 0.

## Installation report

`forgem doctor` runs the same tool checks as `forgem toolchain` and adds the simulation
engines (`forgem engines`, without their capability lists) and the number of known
devices and installed CMSIS packs. It never starts an engine, a probe or a build. With
`--check` it uses the same exit codes as `toolchain --check`: 3 when a required tool is
missing, 4 when one is unusable, otherwise 0. `--redact` replaces your home folder with
`~`, so the report can be shared.

## Batch verification

```sh
forgem check --fetch-packs --simulate -j 4 examples/ \
  --run-ms 1500 --report verification.json
```

`--strict` treats warnings as failures; `--work DIR` selects output;
`--report` writes Markdown or JSON. `--on-board` requests physical programming
and must only be used with an intended connected target.
Simulated verification and hardware verification are separate claims.

`forgem --screenshot out.png` captures the real IDE using a temporary demonstration
project. Developer capture scripts provide broader interaction coverage.
