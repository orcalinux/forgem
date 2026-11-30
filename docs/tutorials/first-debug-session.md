# Your first debug session

**Objective:** stop real execution in a supported simulator or connected board,
inspect variables and step through source.

**Prerequisites:** a successful Debug build with symbols, Arm-capable GDB and a
compatible simulator or probe. This walkthrough can use Renode without hardware.

1. Install Renode through **Tools → Install Simulators** if needed.
2. Build the blinky template. Open `src/main.c`.
3. Click the gutter beside an executable line to set a breakpoint.
4. Choose **Debug → Start in Simulator** (++ctrl+shift+f5++).
5. When halted at `main`, add `g_ticks` to Watch. Inspect Registers and Call Stack.
6. Step over with ++f10++, into with ++f11++, or out with ++shift+f11++.
7. Continue with ++f5++; halt with ++shift+f5++.
8. End the session with ++ctrl+f5++.

![Halted simulator session](../assets/screenshots/debug-halted-dark.png#only-dark)
![Halted simulator session](../assets/screenshots/debug-halted-light.png#only-light)

```mermaid
flowchart LR
    UI[ForgeM debug views] <-->|GDB/MI| G[GDB]
    G <-->|Remote protocol| S[OpenOCD / pyOCD / simulator]
    S <--> T[Board or modeled machine]
```

!!! note "What the values mean"
    Watch and register values describe a halted stop and selected stack frame.
    A running target needs a supported side channel for
    [sampled variable graphs](visualize-variables.md).

If a breakpoint is not reached, confirm the loaded ELF, target model and startup
code. Optimized-out variables may have no inspectable location; use debug information
and `-Og` for source inspection. Simulator success does not verify physical flashing.
