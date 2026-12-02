"""Start-page workflows and what each one needs from the installed tools.

Pure data: no Qt.  The start page asks :func:`readiness` how every workflow stands
against the detected toolchain (``forgem.core.toolchain.Toolchain`` or anything with
the same attributes) and :func:`environment` for the tool and engine summary.

A *requirement* blocks the workflow: without it the workflow cannot do its job, so the
start page sends the user to the Tool Manager instead.  A *follow-up* is needed only for
a later step (creating a project needs nothing; building it needs GCC), so the workflow
stays available and the card names the missing tool.
"""

from __future__ import annotations

from dataclasses import dataclass, field

TOOLS: dict[str, tuple[str, str]] = {
    "gcc": ("Arm GCC", "arm-none-eabi-gcc compiles and links the firmware"),
    "gdb": ("GDB", "arm-none-eabi-gdb or gdb-multiarch drives the debugger"),
    "probe": ("Probe server", "OpenOCD or pyOCD connects GDB to a debug probe on a real board"),
    "renode": ("Renode", "Simulates the chip and its peripherals"),
    "qemu": ("QEMU", "Emulates the Cortex-M core on a fixed set of boards"),
    "simulator": ("a simulator", "Renode or QEMU runs firmware without a board"),
}


def present(tc, key: str) -> bool:
    if key == "probe":
        return bool(getattr(tc, "openocd", "") or getattr(tc, "pyocd", ""))
    if key == "simulator":
        return present(tc, "renode") or present(tc, "qemu")
    return bool(getattr(tc, key, ""))


def tool_name(key: str) -> str:
    return TOOLS[key][0]


@dataclass(frozen=True)
class Workflow:
    id: str
    group: str
    icon: str
    title: str
    subtitle: str
    tip: str
    requires: tuple[str, ...] = ()
    follow_up: tuple[tuple[str, str], ...] = ()       # (tool key, the step that needs it)


@dataclass(frozen=True)
class Readiness:
    workflow: Workflow
    blocked_by: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ready(self) -> bool:
        return not self.blocked_by

    @property
    def chip(self) -> str:
        """One short line for the card: what is missing, or empty when nothing is."""
        if self.blocked_by:
            return "Needs " + " and ".join(tool_name(k) for k in self.blocked_by)
        return self.notes[0] if self.notes else ""


GROUPS = ("Create", "Verify and analyse", "Environment")

WORKFLOWS: tuple[Workflow, ...] = (
    Workflow("new", "Create", "new", "New project", "Pick a chip, get a ready-to-build project",
             "Choose a microcontroller; ForgeM writes the startup code, linker script and a first main.c "
             "(blinky or FreeRTOS).<br><i>Ctrl+Shift+N</i>",
             follow_up=(("gcc", "Building"),)),
    Workflow("open", "Create", "open", "Open project", "Open a .forgem project",
             "Open an existing ForgeM project file.<br><i>Ctrl+Shift+O</i>"),
    Workflow("freertos", "Create", "debug", "FreeRTOS example", "4 tasks + a queue, runs in the simulator",
             "A ready FreeRTOS program: Blink, Producer, Consumer and Sleeper tasks.<br>Run it with "
             "<b>Start in Simulator</b> and open the RTOS panel to watch the tick and every task.",
             follow_up=(("gcc", "Building"), ("simulator", "Running it"))),
    Workflow("import", "Create", "import", "Import Keil project", "Convert your own .uvprojx",
             "Read a µVision project file (yours) and turn it into a GCC project: groups, files, defines, "
             "include paths, Run-Time Environment and startup are converted.",
             follow_up=(("gcc", "Building"),)),
    Workflow("check", "Verify and analyse", "build", "Check projects", "Build + verify a whole folder",
             "Pick a folder: every project in it is built from scratch and its firmware checked "
             "(vector table, memory, .hex/.bin). Your files are not changed.",
             requires=("gcc",)),
    Workflow("packs", "Verify and analyse", "pack", "Device packs", "CMSIS devices, SVDs, RTOS",
             "Download CMSIS packs: more chips, their register descriptions (SVD) and software such as "
             "FreeRTOS."),
    Workflow("tools", "Environment", "tools", "Tool Manager", "Find, install and verify tools",
             "See every tool ForgeM uses, where it was found and which version it is; install the "
             "missing ones."),
    Workflow("docs", "Environment", "help", "Documentation", "Guides, tutorials and reference",
             "Open the offline Documentation Center.<br><i>F1</i>"),
)


def readiness(tc) -> list[Readiness]:
    out = []
    for wf in WORKFLOWS:
        blocked = tuple(k for k in wf.requires if not present(tc, k))
        notes = tuple(f"{step} needs {tool_name(k)}" for k, step in wf.follow_up if not present(tc, k))
        out.append(Readiness(wf, blocked, notes))
    return out


@dataclass(frozen=True)
class ToolStatus:
    key: str
    name: str
    found: bool
    detail: str            # the executable path, or why it matters when missing


ENVIRONMENT = ("gcc", "gdb", "probe", "renode", "qemu")


def environment(tc) -> list[ToolStatus]:
    """Executable presence only: versions come from the Tool Manager, which runs the tools."""
    rows = []
    for key in ENVIRONMENT:
        if key == "probe":
            path = getattr(tc, "openocd", "") or getattr(tc, "pyocd", "")
        else:
            path = getattr(tc, key, "")
        rows.append(ToolStatus(key, tool_name(key), bool(path), path or TOOLS[key][1]))
    return rows
