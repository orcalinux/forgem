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
| `engines` | List simulation engines: installed path and version, capabilities and boards |
| `tools list` / `tools install` | Managed Renode/QEMU helpers |
| `devices` | Known device metadata |
| `toolchain` | Detected compiler/debug tools |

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
