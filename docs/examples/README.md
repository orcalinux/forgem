# Guided visualization example

Use the built-in **Blinky** template with STM32F407VG and its Simulator configuration.
Install Arm GCC/GDB and Renode first; **Tools → Toolchain Status** shows configured tools.
The actual template and installed simulator determine support.

1. Create the project through File → New Project and build with F7.
2. Open Logic Analyzer with Ctrl+Shift+L.
3. From the instrument tools menu, import [blinky-signals.json](blinky-signals.json).
   The expressions resolve against the current ELF; the profile contains no fixed addresses.
4. Start the simulator, reach `main`, continue with F5, then Start acquisition.
5. `g_ticks` increments in SysTick; `g_seconds` increments in the main loop.
   Simulation may advance faster than host time. Host sampling can miss transitions.
6. Pause the picture, fit/zoom/pan, then export actual samples as CSV.
7. Halt and inspect `&g_ticks` in Memory. Open Build → Firmware Memory Analysis
   to inspect the same ELF's real sections and symbol sizes.

The profile saves display configuration, not measurements. Ordinary use can instead
add the two variables directly in the GUI without importing or writing a file.
Renode live, halt, memory and FreeRTOS tests are separate from physical-board validation.

For the FreeRTOS template and its kernel/pack prerequisites, see the packaged
[guided examples](../../forgem/help/examples.md) and [FreeRTOS guide](../../forgem/help/freertos.md).
