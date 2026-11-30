# Inspect peripheral registers

**Objective:** inspect a register and its fields using actual target data and
matching CMSIS-SVD metadata.

**Prerequisites:** a halted debug session and the SVD for the selected device.
A simulator must implement the peripheral you want to inspect.

1. In **Project Options → Debug**, select a matching SVD; alternatively use
   **Load SVD** in Peripherals.
2. Halt the target. Search for a peripheral or register.
3. Expand a peripheral to read safe registers.
4. Expand a register to view field positions, descriptions and enumerated values.
5. Inspect the value/bit-field view and access tooltip.
6. For a safe, readable register or field, use its context menu to add a sampled signal.

![Register field inspection](../assets/screenshots/peripheral-bits-dark.png#only-dark)
![Register field inspection](../assets/screenshots/peripheral-bits-light.png#only-light)

!!! danger "Respect register semantics"
    Reading can change hardware. Automatic reads skip write-only registers and SVD
    `readAction` side effects, including field-level effects and unsafe neighbors.
    Incomplete vendor metadata cannot guarantee safety: consult the reference manual.

Double-clicking a writable register value requests an explicit whole-register write
with confirmation. Check write-one-to-clear semantics and reserved bits.
No automatic field read-modify-write is promised. Failed access is reported.

To inspect ordinary RAM instead, use Memory with `&g_ticks`. See the
[register and memory reference](../user-guide/registers-memory.md).
