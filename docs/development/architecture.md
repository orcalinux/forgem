# Architecture

## Layers

| Package | Responsibility |
|---|---|
| `forgem.core` | Projects/settings, builder, tools, ELF analysis, simulation and search |
| `forgem.debug` | GDB/MI, FreeRTOS adapters and live-memory acquisition |
| `forgem.svd` | CMSIS-SVD parsing and register semantics |
| `forgem.packs` | Pack metadata, installation and resolution |
| `forgem.importers` | uVision conversion |
| `forgem.engines` | Simulation engine adapters (Renode, QEMU), registry, session lifecycle and ports |
| `forgem.ui` | Qt Widgets presentation and UI workers |
| `forgem.docs_site` | Qt-free stable Help routes and resource discovery |

Core operations remain usable from the CLI without importing GUI modules.
The dependency direction is recorded in [ADR 0001](../decisions/0001-modular-monolith.md) and
checked by `tests/test_architecture.py`; simulators follow [ADR 0002](../decisions/0002-engine-adapters.md).

## UI and commands

`design.py` defines tokens; `themes.py` builds QPalette/QSS/proxy styles.
`widgets.py`, `tabs.py` and `message.py` own shared components.
`MainWindow._make_actions` defines production QActions. `actions.py` registers
those same objects with stable IDs, descriptions, categories and Help routes.
Menus, toolbars and Command Palette reuse them.

Shortcut overrides are checked and persisted in Settings. Context-specific
operations can use distinct actions; reuse only identical semantics.

## Visualization

```mermaid
flowchart TB
    A[GDB stopped reads / memory side channels] --> B[Interpretation: ELF symbols, SVD, typed signals]
    B --> C[Models: bounded traces / snapshots]
    C --> D[Qt waveform and technical views]
    D --> E[Interaction and configuration]
    C --> F[Measurement export]
```

`LiveHub` shares a sampler among analyzer and RTOS graphs. Do not add independent
polling loops inside widgets. Acquisition uses background connections; GDB halted
reads and live side channels have different prerequisites.
Preserve MMIO safety metadata, re-resolve named signals after target/build changes
and distinguish host timestamps from target clocks.

Configuration profiles and recorded samples are separate persistence formats.
See [documentation architecture](documentation.md) for the isolated Help renderer.
