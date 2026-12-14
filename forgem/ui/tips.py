"""Hover help for the whole IDE, in one place.

Every menu/toolbar action, dock panel and settings field gets a short
explanation shown when the mouse rests on it (and in the status bar).  Keeping
the texts here makes them easy to review and translate.

* :data:`ACTIONS` - keyed by the ``MainWindow`` attribute name (``a_build``...)
* :data:`DOCKS`   - keyed by dock key (``project``, ``watch``...)
* :data:`FIELDS`  - keyed by a form label as shown in a dialog ("Device:")

:func:`apply_action_tips` and :func:`apply_form_help` attach them.
"""

from __future__ import annotations

from html import escape

ACTIONS = {
    "a_new": "Create a project: pick a microcontroller and a starting program (blinky or FreeRTOS). "
             "Startup code, linker script and main.c are written for you.",
    "a_open": "Open an existing ForgeM project (.forgem file).",
    "a_import": "Convert your own Keil µVision project (.uvprojx) into a ForgeM project for GCC.",
    "a_open_file": "Open any source file in an editor tab.",
    "a_save": "Save the file in the current tab.",
    "a_save_all": "Save every changed file and the project.",
    "a_close": "Close the project and return to the start page.",
    "a_quit": "Quit ForgeM.",
    "a_undo": "Undo the last edit.",
    "a_redo": "Redo what was undone.",
    "a_cut": "Cut the selection.",
    "a_copy": "Copy the selection.",
    "a_paste": "Paste.",
    "a_find": "Find text in the current file (match case, whole word, regular expressions).",
    "a_replace": "Find and replace in the current file.",
    "a_find_next": "Jump to the next match.",
    "a_goto": "Jump to a line number.",
    "a_comment": "Comment or uncomment the selected lines.",
    "a_complete": "Show code suggestions for the word at the cursor: functions, macros, types and "
                  "variables of your project, and C keywords.",
    "a_goto_def": "Go to where the name under the cursor is defined (or open the #include file). "
                  "Also: Ctrl+click.",
    "a_go_back": "Go back to where you were before the last jump.",
    "a_add_files": "Add source files to a group of the project.",
    "a_add_group": "Create a new group (folder) in the project tree.",
    "a_options": "Options of the active target: chip, compiler flags, defines, include paths, linker "
                 "script, output files and debug probe.",
    "a_add_target": "Add another build configuration (for example Release), copied from the current one.",
    "a_makefile": "Write a GNU Makefile that builds the project the same way, for use outside ForgeM.",
    "a_build": "Compile the files that changed since the last build, then link the program.",
    "a_rebuild": "Delete the previous build and compile everything again.",
    "a_clean": "Delete this target's build output (objects, .elf, .hex, .bin).",
    "a_stop_build": "Stop the running build.",
    "a_download": "Build if needed, then program the board's flash through the debug probe.",
    "a_erase": "Erase the whole flash of the connected chip.",
    "a_reset_board": "Reset the connected board so the program starts again.",
    "a_debug": "Build, start the debug probe's GDB server, load the program and stop at main(). "
               "Press again to stop debugging.",
    "a_simulate": "Debug without a board: the program runs in the simulator (Renode or QEMU). "
                  "Breakpoints, stepping, registers and the RTOS panel all work.",
    "a_rtos": "Show the RTOS panel: tick count, scheduler state and every FreeRTOS task.",
    "a_analyzer": "Logic Analyzer: plot variables, single bits and peripheral registers over time while the "
                  "program runs - like an oscilloscope connected to your code.",
    "a_rtos_live": "Sampled RTOS observations: task identity, observed sample share and tick history; not CPU utilization.",
    "a_run": "Continue running until a breakpoint or Halt.",
    "a_halt": "Stop the running program where it is.",
    "a_step_over": "Run the current line; function calls run without stopping inside them.",
    "a_step_into": "Run the current line, stopping inside a function it calls.",
    "a_step_out": "Run until the current function returns.",
    "a_reset_target": "Reset the target and stop at the start of the program.",
    "a_toggle_bp": "Set or remove a breakpoint on the current line (or click the leftmost breakpoint lane).",
    "a_enable_bp": "Enable or disable the breakpoint at the cursor without deleting its configuration.",
    "a_bp_properties": "Edit the breakpoint's condition, ignore count and enabled state.",
    "a_run_to_cursor": "Install a resolved temporary breakpoint and continue; remove it at the next stop.",
    "a_clear_bps": "Remove all breakpoints.",
    "a_settings": "Every preference, searchable: appearance, editor, keyboard shortcuts, build, toolchains, "
                  "debugger and simulation.",
    "a_packs": "Browse and install CMSIS packs: more chips, SVD register files and software components.",
    "a_tools": "Find, verify, install and update the compiler, debugger, probe tools and simulators.",
    "a_install_sim": "Install, update or verify Renode and QEMU so programs run without a board.",
    "a_check": "Build every target from scratch and check the firmware: vector table, memory use, "
               ".hex/.bin. Results appear in Output.",
    "a_check_board": "Like Check Project, then program the board and run to main().",
    "a_theme": "Switch between the dark and the light theme.",
    "a_reset_layout": "Put every panel back in its default place, size and tab group (floating panels dock "
                      "again). Open files, the project, breakpoints and settings are not changed.",
    "a_about": "Version and licence.",
}

DOCKS = {
    "project": "Your project: groups and files. Double-click to open, right-click to add, remove or exclude "
               "files. Hover a file to see its path and size.",
    "registers": "CPU registers while the program is halted. Values that changed since the last stop are "
                 "highlighted; xPSR is decoded into its flags.",
    "build": "Compiler output. Double-click an error or warning to jump to the line.",
    "output": "Messages from ForgeM, the debug probe and the simulator.",
    "console": "GDB console: type any GDB command. Serial output of the simulated chip appears here too.",
    "watch": "Local variables and the expressions you add (e.g. g_ticks, *ptr, buf[3]); refreshed at each stop.",
    "stack": "The chain of function calls that led to the current line. Double-click a frame to see it.",
    "breakpoints": "Configured source, function, address and data breakpoints. Enable or disable a row, "
                   "edit conditions and ignore counts, or inspect GDB installation status and hit counts.",
    "memory": "Raw memory as hex and text, from any address or expression.",
    "disassembly": "Machine instructions around the selected frame, with source lines in between. The "
                   "arrow marks the program counter; Step Instruction runs one instruction at a time.",
    "peripherals": "The chip's peripheral registers and their bit fields, from its SVD file. Expand a "
                   "peripheral to read it; double-click a value to change it.",
    "rtos": "FreeRTOS: the system tick, the scheduler and every task with its state, priority and stack use; "
            "the Live graphs tab shows sampled task identity and observed sample share, not CPU utilization.",
    "analyzer": "Logic Analyzer: add variables (g_counter), bits (g_flags.3), registers (GPIOC.ODR.13) or "
                "addresses and watch them change over time while the program runs.",
    "search": "Find in Files (Ctrl+Shift+F) and Replace in Files (Ctrl+Shift+H) across the project. Build "
              "output, binaries and version-control folders are skipped. Replacements are previewed first "
              "and every changed file is backed up under .forgem/backups.",
}

FIELDS = {
    # New project
    "Project name:": "Used for the folder, the .forgem file and the program file (.elf).",
    "Board:": "Use an installed board package to select the device and set up its debug wiring.",
    "Create in folder:": "The project gets its own folder inside this one.",
    "Device:": "The microcontroller. It decides the CPU flags, memory layout, startup code and simulator.",
    "Debug probe tool:": "How ForgeM talks to the board: OpenOCD or pyOCD with a debug probe, or the "
                         "simulator when you have no board.",
    "Probe interface:": "OpenOCD script for your probe (ST-Link, CMSIS-DAP, J-Link...).",
    "Start from:": "The first program: a SysTick blinky, or a FreeRTOS demo with four tasks.",
    # Project options
    "CPU (-mcpu):": "GCC -mcpu value, e.g. cortex-m3. Normally set from the device.",
    "Float ABI:": "soft: no FPU instructions. hard: use the FPU and pass floats in FPU registers.",
    "FPU (-mfpu):": "GCC -mfpu value, e.g. fpv4-sp-d16 for a Cortex-M4F.",
    "C standard:": "C language version (gnu11 = C11 with GNU extensions).",
    "Extra C flags:": "Extra compiler options for every C file, e.g. -Wextra.",
    "C++ standard:": "C++ language version (gnu++17 = C++17 with GNU extensions).",
    "Extra C++ flags:": "Extra options for C++ files only (C flags apply too), e.g. -fno-exceptions.",
    "Assembler flags:": "Extra options for assembler (.s/.S) files.",
    "Extra tool args:": "Additional command-line arguments for OpenOCD/pyOCD.",
    "Pack index URL:": "Where the list of public CMSIS packs is downloaded from.",
    "Renode:": "Renode program for the whole-chip simulator (empty: the one ForgeM installed, or PATH).",
    "QEMU:": "qemu-system-arm for the core simulator (empty: the one ForgeM installed, or PATH).",
    "Optimisation:": "-Og is best for debugging; -Os makes the smallest program; -O2 the fastest.",
    "Defines:": "Preprocessor symbols, one per line (NAME or NAME=value).",
    "Include paths:": "Folders searched for #include files, one per line, relative to the project.",
    "C flags:": "Extra options for every C file.",
    "Linker script:": "GNU ld script describing flash and RAM (generated for you for known chips).",
    "Linker flags:": "Extra options for the linker.",
    "Libraries:": "Libraries to link: m for -lm, or a path to a .a file.",
    "Output folder:": "Where objects and the program files go (default build/<target>).",
    "Output name:": "Base name of the .elf/.hex/.bin files.",
    "Probe tool:": "OpenOCD or pyOCD for a real board, or Simulator to run without one.",
    "Simulated board:": "Which simulated board runs the program. Automatic picks Renode for chips it models "
                        "(peripherals included) and QEMU otherwise.",
    "OpenOCD interface:": "Probe script passed to OpenOCD with -f (e.g. interface/stlink.cfg).",
    "OpenOCD target:": "Chip script passed to OpenOCD with -f (e.g. target/stm32f1x.cfg).",
    "pyOCD target:": "pyOCD's name for the chip (pyocd list --targets).",
    "Adapter speed:": "Debug clock; lower it if the connection is unreliable.",
    "GDB server:": "Start it with ForgeM, or attach GDB to a server you started yourself (OpenOCD, pyOCD, "
                   "J-Link, a simulator). ForgeM never stops or signals a server it attached to.",
    "Server host:": "Host of the running server. Only this computer is accepted; forward a remote server "
                    "to a local port with an SSH tunnel.",
    "GDB port:": "TCP port of the GDB server.",
    "Extra arguments:": "Additional command-line arguments for the probe tool.",
    "SVD file:": "Register description used by the Peripherals panel.",
    # Settings
    "Toolchain folder:": "Folder containing arm-none-eabi-gcc (empty: search the PATH).",
    "Tool prefix:": "Name prefix of the compiler tools, normally arm-none-eabi-.",
    "GDB:": "The debugger: arm-none-eabi-gdb or gdb-multiarch (empty: find it).",
    "OpenOCD:": "OpenOCD program (empty: find it).",
    "pyOCD:": "pyOCD program (empty: find it).",
    "OpenOCD scripts:": "Extra folder of OpenOCD scripts (-s).",
    "Theme:": "Dark or light.",
    "Editor font:": "Font family of the code editor.",
    "Font size:": "Size of the code editor font.",
    "Editor zoom:": "Zoom of the code editor only, as a percentage of the font size. Ctrl+Plus, Ctrl+Minus "
                    "and Ctrl+mouse wheel change it; Ctrl+0 resets it to 100%.",
    "Tab width:": "Spaces inserted for a Tab.",
    "Interface size:": "Makes the whole IDE larger or smaller - useful on a laptop screen where icons look "
                       "small. Restart ForgeM to apply it.",
    "Parallel jobs:": "How many files compile at the same time (0 = one per CPU core).",
}


def rich_tip(title: str, text: str, shortcut: str = "") -> str:
    key = f" &nbsp;<span style='color:gray'>{escape(shortcut)}</span>" if shortcut else ""
    return f"<b>{escape(title)}</b>{key}<br>{escape(text)}"


def apply_action_tips(window) -> None:
    """Give every known action a rich tooltip (title, shortcut, explanation) and a status tip."""
    for name, text in ACTIONS.items():
        act = getattr(window, name, None)
        if act is None:
            continue
        title = act.text().replace("&", "").rstrip("…").rstrip(".")
        shortcut = act.shortcut().toString()
        act.setToolTip(rich_tip(title, text, shortcut))
        act.setStatusTip(text)


def apply_dock_tips(docks: dict) -> None:
    for key, dock in docks.items():
        text = DOCKS.get(key)
        if text:
            dock.setToolTip(rich_tip(dock.windowTitle(), text))
            dock.toggleViewAction().setToolTip(
                text + " A checkmark in View means the panel is open; choosing it while it is "
                       "tabbed behind another panel brings it to the front.")
            dock.toggleViewAction().setStatusTip(text)


def apply_form_help(form) -> None:
    """Attach :data:`FIELDS` help to the label and field of every row of a ``QFormLayout``."""
    from PySide6.QtWidgets import QFormLayout
    for row in range(form.rowCount()):
        label_item = form.itemAt(row, QFormLayout.LabelRole)
        field_item = form.itemAt(row, QFormLayout.FieldRole)
        label = label_item.widget() if label_item else None
        if label is None or not hasattr(label, "text"):
            continue
        text = FIELDS.get(label.text())
        if not text:
            continue
        label.setToolTip(text)
        field = field_item.widget() if field_item else None
        if field is not None and not field.toolTip():
            field.setToolTip(text)
            for child in field.findChildren(object):
                if hasattr(child, "setToolTip") and hasattr(child, "toolTip") and not child.toolTip():
                    child.setToolTip(text)
