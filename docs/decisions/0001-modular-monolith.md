# 0001 Modular monolith with one-way layers

**Status:** Accepted · **Checked by:** `tests/test_architecture.py`

## Context

ForgeM is one desktop program with a command-line twin. Its roadmap names many
"studios" (simulation, trace, verification, electronics). Splitting them into
separate programs or services now would add IPC, versioning and packaging work
before there is a second consumer of any interface. What does hurt today is
engineering logic leaking into widgets: such logic cannot run from the CLI or in
tests without a display.

## Decision

ForgeM stays one Python package, split into layers that depend in one direction:

```text
forgem.ui          Qt widgets, dialogs, workers            (only layer that imports PySide6)
   │
forgem.engines     simulation engine adapters and sessions
   │
forgem.core        projects, builder, tools, simulator planning, analysis
forgem.debug       GDB/MI, live memory, FreeRTOS, variables
forgem.packs       CMSIS-Pack metadata and installation
forgem.importers   uVision conversion
   │
forgem.svd         CMSIS-SVD parsing (a leaf)
```

* Only `forgem.ui` imports Qt.
* Nothing outside `forgem.ui` imports `forgem.ui`, except `forgem.cli`, which
  opens the window from inside the `gui` command.
* `core` and `debug` are one domain layer and may import each other (the
  checker drives GDB, visualization resolves live signals).
* A new studio starts as a package in this tree, not as a separate program.

## Consequences

* Every engineering workflow (build, simulate, check, analyse) works from the
  CLI and in tests without a display.
* Widgets call services; they do not run processes or parse tool output
  themselves. Where the UI still runs a process (`forgem.ui.debug_session` uses
  `QProcess` for its event loop), it takes the plan from the domain layer.
* Splitting a studio into its own process later remains possible because its
  domain code already has no Qt dependency.

## How it is checked

`tests/test_architecture.py` parses every module's imports and fails on Qt
outside `forgem.ui`, on `forgem.ui` imported from domain code, and on package
dependencies outside the allowed table.
