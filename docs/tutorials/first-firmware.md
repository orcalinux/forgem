# Build your first firmware

**Objective:** understand where the firmware comes from and verify static memory
allocation without connecting hardware.

**Prerequisites:** working GCC tools and a [template project](../getting-started/first-project.md).

## Compile and inspect

The generated blinky source contains a counter updated by SysTick:

```c title="src/main.c — excerpt" linenums="1" hl_lines="5"
volatile uint32_t g_ticks;

void SysTick_Handler(void)
{
    g_ticks++;
}
```

Keep the template's startup/clock configuration; this excerpt is not a standalone
firmware image. The counter is a useful [sampling signal](visualize-variables.md).

1. Open `src/main.c`. Locate `g_ticks` and the SysTick handler.
2. Select the **Debug** target. Open **Project → Options** to review defines,
   include paths, optimization and the linker script.
3. Press ++f7++ to Build. Build compiles changed files; **Rebuild All** cleans first.
4. Read the actual compiler/linker result in Build. A failed build is not a new
   valid artifact; check timestamps before using an older ELF.
5. Open **Build → Firmware Memory Analysis**.
6. Inspect section sizes and search for `main` in the symbol table.

![ELF analysis](../assets/screenshots/firmware-analysis-dark.png#only-dark)
![ELF analysis](../assets/screenshots/firmware-analysis-light.png#only-light)

## Interpret the result

| Section | Typical role | Storage consequence |
|---|---|---|
| `.text` / `.rodata` | Instructions and constants | Usually stored in flash |
| `.data` | Initialized writable objects | Initial bytes in flash and working storage in RAM |
| `.bss` | Zero-initialized objects | Reserves RAM, no initial load bytes |

The linker script and actual ELF determine placement. These are **static**
allocations, not runtime stack/heap measurements. See the
[firmware analysis guide](../user-guide/firmware-analysis.md).

??? failure "No artifact appears"
    Check the first build error, active target, linker-script path and installed
    toolchain. Use **Tools → Toolchain Status**. Do not analyze an unrelated ELF.

Continue with [your first debug session](first-debug-session.md).
