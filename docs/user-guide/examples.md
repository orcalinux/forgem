# Keil projects and examples

## Built-in examples

**File → New Project** lists the templates actually available. Blinky exposes
`g_ticks` and `g_seconds` for [variable visualization](../tutorials/visualize-variables.md).
The FreeRTOS template exercises producer/consumer, blink, idle, timer-service and
suspended-task behavior. It requires compatible packs and kernel inspection support.

There is no general wizard for every UART/timer/interrupt combination. Physical
pins, peripherals and probe workflows require board-specific validation.

## Import uVision projects

Use **File → Import .uvprojx…**, or:

```sh
forgem import --fetch-packs path/to/project.uvprojx
forgem check --fetch-packs --simulate -j 4 path/to/folder
```

The CLI `--fetch-packs` downloads missing CMSIS packs. The menu uses installed packs;
its summary names missing components and the install command.
Keil pack paths map to installed content. A missing exact version may use the newest
installed version with a note. ARM-syntax startup files are replaced by generated C
startup code with the same vector table.

!!! warning "Compiler-specific source needs porting"
    FreeRTOS `portable/RVDS/...` ports require Arm Compiler and cannot simply compile
    with GCC. Replace with the matching release's `portable/GCC/<core>` port.

The public MIT-licensed
[stm32f103-keil collection](https://github.com/yohanes-erwin/stm32f103-keil)
was used in earlier simulator verification: 35 of 36 projects built and reached
`main`; `freertos-led` hit the RVDS limitation. That historical result does not
promise compatibility with future upstream revisions or physical boards.

Keep visualization profiles separate from recorded measurement CSVs.
