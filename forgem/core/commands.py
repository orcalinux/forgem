"""One command catalog for the GUI, the command palette and the command line (CMD-01).

The command line is defined here, not in ``forgem.cli``: each subcommand's one-line summary,
its Help topic, and the GUI commands that do the same work.  ``forgem.cli`` builds its
``--help`` from :data:`CLI_COMMANDS`, the GUI's :class:`forgem.ui.actions.ActionRegistry`
attaches :func:`cli_equivalent` to every registered command (the palette searches and shows
it), and ``scripts/gen_commands_doc.py`` writes both into the command reference.

An equivalent is listed only where the command line does the same work as the GUI command.
"Start in Simulator" opens an interactive debug session, which ``forgem simulate`` does not,
so it has none.  This module stays free of Qt so the CLI never loads it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CliCommand:
    """A ``forgem`` subcommand: stable ID ``cli.<name>``, ``--help`` summary and Help topic."""

    name: str
    summary: str
    topic: str

    @property
    def identifier(self) -> str:
        return "cli." + self.name

    @property
    def gui(self) -> tuple[str, ...]:
        """GUI command IDs whose command-line equivalent is this subcommand."""
        return tuple(command for command, invocation in GUI_EQUIVALENTS.items()
                     if subcommand(invocation) == self.name)


CLI_COMMANDS: tuple[CliCommand, ...] = (
    CliCommand("gui", "open the IDE", "workspace"),
    CliCommand("build", "build a project", "build"),
    CliCommand("flash", "download the built image to the board", "build"),
    CliCommand("import", "convert a .uvprojx project", "workspace"),
    CliCommand("packs", "list or install CMSIS packs", "targets"),
    CliCommand("check", "build and verify projects (.forgem/.uvprojx files or folders of them)", "build"),
    CliCommand("new", "create a project from templates", "first-project"),
    CliCommand("simulate", "build a project and run it in the simulator", "build"),
    CliCommand("engines", "list simulation engines, their health, capabilities and boards", "capabilities"),
    CliCommand("tools", "list or install helper programs (simulators)", "tools"),
    CliCommand("devices", "list known devices and their build, debug and simulation support", "targets"),
    CliCommand("boards", "list or install board packages (named boards and custom devices)", "targets"),
    CliCommand("toolchain", "show detected tools, their versions and compatibility", "toolchains"),
    CliCommand("doctor", "check this installation: tools, engines and devices in one report", "troubleshooting"),
    CliCommand("session", "show a project's saved workspace state and missing artifacts", "workspace"),
    CliCommand("records", "list, show, pin, delete, finalize or check a project's session records", "session-records"),
)

#: GUI command ID -> the command line that does the same work.  Upper-case words are
#: placeholders the user fills in; ``PROJECT`` is the project file or its folder.
GUI_EQUIVALENTS: dict[str, str] = {
    "file.new": "forgem new FOLDER --device DEVICE",
    "file.import": "forgem import FILE.uvprojx",
    "project.makefile": "forgem build PROJECT --makefile FILE",
    "project.capabilities": "forgem engines",
    "build.build": "forgem build PROJECT -t TARGET",
    "build.rebuild": "forgem build PROJECT -t TARGET --rebuild",
    "build.clean": "forgem build PROJECT -t TARGET --clean",
    "build.download": "forgem flash PROJECT -t TARGET",
    "tools.packs": "forgem packs list",
    "tools.tools": "forgem toolchain",
    "tools.install_sim": "forgem tools install TOOL",
    "tools.check": "forgem check PROJECT",
    "tools.check_board": "forgem check PROJECT --on-board",
    "tools.check_sim": "forgem check PROJECT --simulate",
    "tools.records": "forgem records list PROJECT",
}

_BY_NAME = {command.name: command for command in CLI_COMMANDS}


def subcommand(invocation: str) -> str:
    """``"forgem build PROJECT"`` -> ``"build"``."""
    words = invocation.split()
    return words[1] if len(words) > 1 and words[0] == "forgem" else ""


def cli_command(name: str) -> CliCommand:
    """The catalogued subcommand ``name`` (``KeyError`` for an unknown one)."""
    return _BY_NAME[name]


def cli_equivalent(identifier: str) -> str:
    """The command line for a GUI command, or ``""`` when it has none."""
    return GUI_EQUIVALENTS.get(identifier, "")


def problems() -> list[str]:
    """Inconsistencies in the catalog itself ([] when it is sound)."""
    found = []
    names = [command.name for command in CLI_COMMANDS]
    found += [f"duplicate subcommand {name}" for name in sorted({n for n in names if names.count(n) > 1})]
    for command in CLI_COMMANDS:
        if not command.summary or command.summary != command.summary.strip() or command.summary.endswith("."):
            found.append(f"{command.identifier}: summary must be one trimmed phrase without a full stop")
    for identifier, invocation in GUI_EQUIVALENTS.items():
        if "." not in identifier or identifier.startswith("cli."):
            found.append(f"{identifier}: not a GUI command ID")
        if subcommand(invocation) not in _BY_NAME:
            found.append(f"{identifier}: {invocation!r} names no catalogued subcommand")
    return found
