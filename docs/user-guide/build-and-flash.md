# Build and flash

**Project → Options** configures targets, include paths, defines, optimization,
linker script and the debug backend. The toolbar target selector chooses the
configuration to build.

![Project configuration](../assets/screenshots/project-options-dark.png#only-dark)
![Project configuration](../assets/screenshots/project-options-light.png#only-light)

| Command | Result |
|---|---|
| Build (++f7++) | Compile changed files and link |
| Rebuild All (++ctrl+alt+f7++) | Clean the target output, then build |
| Clean | Remove generated build output |
| Download to Board (++f8++) | Build when needed and program through the configured backend |
| Firmware Memory Analysis | Inspect actual ELF sections, symbols and region allocation |

Build diagnostics retain source locations. Double-click an error to navigate.
Save-before-build and the number of parallel compile jobs are set in
**Preferences → Build**.

```mermaid
flowchart TB
    subgraph Build
        direction LR
        A[Sources and includes] --> B[Compiler] --> O[Object files] --> L[Linker]
        S[Linker script] --> L
    end
    subgraph Program
        direction LR
        E[ELF] --> I[HEX / binary] --> P[OpenOCD or pyOCD] --> T[Physical target flash]
    end
    Build --> Program
```

!!! warning "Programming changes the board"
    Confirm target, probe, power and image before erase/programming. A successful
    simulator run does not prove physical flashing. Debug-server and device-pack
    support vary by target.

Use [toolchain setup](../getting-started/toolchains.md) for detection or
[troubleshooting](../troubleshooting/index.md) for connection/build errors.
The [CLI](../reference/cli.md) offers equivalent build, clean, rebuild and flash entry points.
