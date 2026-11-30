# Your first project

**Result:** a saved project with source, linker/startup support and a real ELF
artifact. No physical board is required for the build.

**Before you start:** [install ForgeM](install.md) and [configure GCC](toolchains.md).

1. Choose **File → New Project**.
2. Enter `blinky` and choose a writable project directory.
3. Select a built-in device template, for example **STM32F407VG**.
4. Choose **Simulator** to work without a board, and the **blinky** example.
5. Create the project. Open `src/main.c` in Project Explorer.
6. Select **Debug** in the toolbar, then press ++f7++.
7. Inspect Build output. Double-click a diagnostic to open its source line.
8. Open **Build → Firmware Memory Analysis** to inspect the ELF sections and symbols.

![New project](../assets/screenshots/new-project-dark.png#only-dark)
![New project](../assets/screenshots/new-project-light.png#only-light)

```mermaid
flowchart TB
    subgraph Compile
        direction LR
        A[Project and target] --> B[C / C++ / assembly] --> C[GCC object files]
    end
    subgraph Link["Link and use"]
        direction LR
        D[Linker + script] --> E[ELF with symbols]
        E --> F[HEX / binary]
        E --> G[Debug and analyze]
    end
    Compile --> Link
```

!!! tip "If the build fails"
    Read the first compiler error before later linker errors. Confirm the active
    target, GCC path and installed device-pack dependencies. See
    [build troubleshooting](../troubleshooting/index.md).

Built-in seed templates include LPC1768, RP2040, STM32F103C8, STM32F401RE,
STM32F407VG and nRF52832. Packs can supply more device metadata; see
[target support](../reference/targets.md).

Next: [debug the project](../tutorials/first-debug-session.md) or
[import a Keil project](../user-guide/examples.md).
