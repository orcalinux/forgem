# Supported targets

ForgeM targets Arm Cortex-M. **Metadata**, **template**, **simulator model** and
**verified physical board** are different levels of support.

## Built-in templates

LPC1768, RP2040, STM32F103C8, STM32F401RE, STM32F407VG and nRF52832 have seed
templates. New Project shows available devices and example choices. The CLI
`forgem devices` lists known metadata, including entries that have no seed template.

CMSIS packs can supply devices, headers and debug descriptions. Pack availability
does not verify every vendor peripheral, flash algorithm or board wiring.

## Support levels per device

`forgem devices` (and New Project, under the device) shows four aspects for every part.
They say what ForgeM is set up to do, not that it was verified; whether the tools are
installed is shown by `forgem doctor`.

| Aspect | Levels |
|---|---|
| Known | `built-in` (datasheet values), `cmsis-pack`, `board-package` |
| Build | `generated` (ForgeM writes the startup file and linker script for the core), `unsupported` |
| Debug | `configured` (an OpenOCD target script or pyOCD target is recorded; needs a probe and the board, not verified on hardware), `unknown` |
| Simulation | `peripherals` (a Renode platform models the chip), `core-only` (a QEMU board runs the core, NVIC and SysTick), `none` |

`forgem devices --json` adds `source` and `support` to every device.

## Board packages

A board package is a JSON file that names boards (a device plus its debug wiring) and,
optionally, custom microcontrollers. Install one with `forgem boards --install FILE.json`;
it is checked first and copied into the `boards` folder of the ForgeM configuration
folder. `forgem boards` lists what is installed and every problem.

```json
{"schema": 1, "name": "acme-boards",
 "boards": [{"name": "Acme F4 Dev", "device": "STM32F407VG", "probe": "openocd",
             "interface_cfg": "interface/cmsis-dap.cfg", "target_cfg": "target/stm32f4x.cfg",
             "pyocd_target": "stm32f407vg", "adapter_speed_khz": 4000,
             "sim_machine": "netduinoplus2"}],
 "devices": []}
```

* Board fields: `name`, `device`, `vendor`, `description`, `probe` (`openocd`, `pyocd`,
  `simulator`), `interface_cfg` and `target_cfg` (scripts from OpenOCD's search path such as
  `interface/stlink.cfg`; absolute paths and `..` are refused), `pyocd_target`,
  `adapter_speed_khz` (0 to 100000), `sim_machine` (a board from `forgem engines`) and
  `notes`. There is no field for extra tool arguments.
* Custom devices use the device fields (`name`, `vendor`, `core`, `fpu`, `clock_hz`,
  `flash`, `ram`, ...). A package cannot change a device ForgeM already knows.
* New Project shows a **Board** row when packages are installed; `forgem new --board NAME`
  does the same from the command line.

## Inspect the current context

**Project → Target Capabilities** reports what is known for the selected target,
probe, ELF and session. Unknown capability stays unknown. A Cortex-M core alone
does not establish SWO/ITM/ETM availability.

| Workflow | Additional requirement |
|---|---|
| Compile | Correct startup/linker support and installed GCC |
| Program flash | Compatible probe/server/algorithm and physical target |
| Halted debug | Arm GDB and a matching debug server |
| Simulation | Compatible Renode/QEMU machine model |
| SVD inspection | Matching device description and accessible memory |
| Live graphs | Implemented memory side channel and resolvable signals |
| RTOS snapshot | Compatible FreeRTOS symbols and kernel layouts |

Simulation tests do not prove physical programming, electrical behavior or
cycle-accurate peripheral timing. See [capabilities](capabilities.md).
