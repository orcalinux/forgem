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

## Trusting a project

Most project settings are data. A few make a tool run code that comes from the project:
compiler options such as `-wrapper`, `-fplugin` or `-B`, OpenOCD scripts stored in the project
folder, the `pyocd_user.py` that pyOCD runs automatically, and extra probe arguments. Before
the first build, download or debug session of a project that has any of them, ForgeM lists
them and asks **Trust “project”?**. **Cancel** is the default.

- Trust is remembered for that project file in your settings, not in the project.
- ForgeM asks again only when a new setting of this kind appears, for example after you pull
  someone else's changes. Changes you make in Project Options of a trusted project stay trusted.
- **Check projects** asks once for the whole folder, for that run only.
- The command line does not ask. `forgem build` and `forgem flash` print a `warning:` that
  lists the same settings.

The [threat model](../security/THREAT_MODEL.md) explains what is and is not covered.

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
