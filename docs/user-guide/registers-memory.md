# Registers, peripherals and memory

## CPU registers

Registers displays GDB core/system/FPU groups while halted, highlights changed
values and decodes xPSR flags. Right-click a register to watch `$name` or inspect
memory at its address. Values belong to the current stop.

## CMSIS-SVD peripherals

Set an SVD in **Project Options → Debug** or use **Load SVD** in Peripherals.
Search matches peripheral/register names, descriptions and fields. Expand a
peripheral while halted to read safe registers. Children show bit positions and
enumerated values. Tooltips include access, reset and read/write semantics.

![Bit-field details](../assets/screenshots/peripheral-bits-dark.png#only-dark)
![Bit-field details](../assets/screenshots/peripheral-bits-light.png#only-light)

Automatic reads skip write-only registers and `readAction` side effects, including
field-level effects and unsafe aligned neighbors. Reads do not sweep gaps.
Protection depends on accurate metadata; consult the reference manual.

!!! danger "Explicit whole-register writes"
    Double-click a writable value to request a write. Confirmation shows address,
    raw value and special semantics. Reserved bits and hardware constraints remain
    your responsibility. There is no automatic field read-modify-write operation;
    GDB failures are reported.

## Memory

Halt, enter an address or GDB expression such as `&g_ticks`, choose a length and
Read. Hex and ASCII appear together. Changed bytes are compared with the preceding
read at the same address. Byte/half-word/word and little/big-endian selectors change
interpretation, not target memory. Export saves the actual last-read bytes.

![A real halted Renode memory read of g_ticks, with hexadecimal bytes and ASCII](../assets/screenshots/memory-live-dark.png#only-dark)
![A real halted Renode memory read of g_ticks, with hexadecimal bytes and ASCII](../assets/screenshots/memory-live-light.png#only-light)

Memory is **read-only** in this release. Search examines the loaded block, not all
target memory. Plot adds the current address as a sampled unsigned value; use a
typed analyzer expression for another width/kind. MMIO reads can have side effects
even while halted.

Follow the [peripheral tutorial](../tutorials/peripheral-registers.md) for a safe workflow.
