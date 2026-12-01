---
title: ForgeM Documentation
description: ForgeM, the open embedded systems engineering platform. Build, simulate, debug and verify Arm Cortex-M firmware.
hide:
  - navigation
  - toc
  - footer
search:
  exclude: true
---

# ForgeM Documentation

<div class="fm-hero" markdown>
<div markdown>
<p class="fm-hero__kicker"><img src="assets/forgem-mark-dark.svg#only-dark" alt=""><img src="assets/forgem-mark.svg#only-light" alt="">ForgeM 0.4 documentation</p>

<h1>Firmware work, end to end.</h1>

ForgeM is an open embedded systems engineering platform: **Build. Simulate. Debug. Verify.
Engineer.** Today it covers Arm Cortex-M firmware. Write C and assembly, build with
GCC, program a board, debug through GDB, run in Renode or QEMU, and watch variables
change while the firmware runs. Linux is the primary platform and has a Debian package.
ForgeM is designed to run from source on macOS and Windows too; see the
[platform status](getting-started/install.md#from-source) before choosing a distribution.

<div class="fm-search" data-fm-search role="button" tabindex="0" aria-label="Search the documentation">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
<span>Search guides, commands and errors</span>
<kbd>/</kbd>
</div>

<div class="fm-hero__actions" markdown>
[Get started](getting-started/index.md){ .md-button .md-button--primary }
[Build your first firmware](tutorials/first-firmware.md){ .md-button }
</div>
</div>
<div class="fm-hero__shot" markdown>
![ForgeM debugging a blinky project in Renode, with the Logic Analyzer sampling two counters](assets/screenshots/debug-live-dark.png#only-dark)
![ForgeM debugging a blinky project in Renode, with the Logic Analyzer sampling two counters](assets/screenshots/debug-live-light.png#only-light)
</div>
</div>

<h2 class="fm-section-title">Start here</h2>

<div class="grid cards" markdown>

-   {icon:getting-started} **Get started**

    ---

    Install ForgeM, connect the Arm GNU Toolchain and create a project in a few minutes.

    [Installation and first project](getting-started/index.md)

-   {icon:first-firmware} **Build your first firmware**

    ---

    Create a blinky project, build it with GCC and read what the linker produced.

    [Start the tutorial](tutorials/first-firmware.md)

-   {icon:first-debug-session} **Your first debug session**

    ---

    Run the firmware in the simulator, stop at a breakpoint, step and inspect values.

    [Start the tutorial](tutorials/first-debug-session.md)

-   {icon:visualize-variables} **Visualize variables**

    ---

    Plot firmware variables in the Logic Analyzer and understand what sampling can show.

    [Start the tutorial](tutorials/visualize-variables.md)

</div>

<h2 class="fm-section-title">Learn the workspace</h2>

<div class="grid cards" markdown>

-   {icon:workspace} **Workspace and editor**

    ---

    Panels, tabs, the source editor, zoom, line editing and layout recovery.

    [Workspace](user-guide/workspace.md) · [Editor](user-guide/editor.md)

-   {icon:find-replace} **Find and replace**

    ---

    Search one file or the whole project, with previews and backups for safe replacing.

    [Find and replace](user-guide/find-replace.md)

-   {icon:peripherals} **Registers and memory**

    ---

    CPU registers, CMSIS-SVD peripherals with bit fields, and halted memory reads.

    [Registers, peripherals and memory](user-guide/registers-memory.md)

-   {icon:freertos} **FreeRTOS**

    ---

    Task snapshots, stack estimates and sampled task graphs, and what each one means.

    [FreeRTOS inspection](user-guide/freertos.md)

</div>

<h2 class="fm-section-title">Look something up</h2>

<div class="grid cards" markdown>

-   {icon:shortcuts} **Keyboard shortcuts**

    ---

    Every default shortcut, and how to change them.

    [Shortcuts](user-guide/keyboard-shortcuts.md)

-   {icon:reference/cli} **Command line**

    ---

    Build, flash, import and check projects without opening the IDE.

    [CLI reference](reference/cli.md)

-   {icon:troubleshooting} **Troubleshooting**

    ---

    Compiler not found, probe not detected, missing symbols and more.

    [Fix a problem](troubleshooting/index.md)

-   {icon:development/index} **Developers**

    ---

    Architecture, the design system, packaging and how to contribute.

    [Developer documentation](development/index.md)

</div>
