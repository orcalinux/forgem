# Supported targets

ForgeM targets Arm Cortex-M. **Metadata**, **template**, **simulator model** and
**verified physical board** are different levels of support.

## Built-in templates

LPC1768, RP2040, STM32F103C8, STM32F401RE, STM32F407VG and nRF52832 have seed
templates. New Project shows available devices and example choices. The CLI
`forgem devices` lists known metadata, including entries that have no seed template.

CMSIS packs can supply devices, headers and debug descriptions. Pack availability
does not verify every vendor peripheral, flash algorithm or board wiring.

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
