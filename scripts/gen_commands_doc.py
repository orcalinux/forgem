"""Write docs/reference/commands.md from the live command registry.

Run from ``app/``:  QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/gen_commands_doc.py
The settings are read from a temporary folder, so your own shortcut changes are not used."""

from __future__ import annotations

import datetime
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def render(commands, today: str) -> str:
    """The reference page for a production registry's ``commands`` (see the freshness test)."""
    from forgem.core.commands import CLI_COMMANDS
    from forgem.docs_site import page_for
    rows = []
    for identifier, command in commands.items():
        action = command.action
        keys = ", ".join(s.toString(QKeySequence.PortableText) for s in action.shortcuts()) or "—"
        name = action.text().replace("&", "")
        if action.property("editorScoped"):
            name += " ¹"
        topic = command.documentation
        page = page_for(topic).replace(".html", ".md")
        cli = f"`{command.cli}`" if command.cli else "—"
        rows.append(f"| `{identifier}` | {name} | {keys} | {command.category} | {cli} | "
                    f"[{topic}](../{page}) |")
    cli_rows = []
    for entry in CLI_COMMANDS:
        gui = ", ".join(f"`{identifier}`" for identifier in entry.gui) or "—"
        page = page_for(entry.topic).replace(".html", ".md")
        cli_rows.append(f"| `{entry.identifier}` | `forgem {entry.name}` | {entry.summary} | {gui} | "
                        f"[{entry.topic}](../{page}) |")
    return "\n".join([
        "# Registered command reference",
        "",
        f"Generated from the production registry on {today} by `scripts/gen_commands_doc.py`.",
        "These are default shortcuts; Ctrl+Alt+K opens searchable, conflict-checked customization.",
        "Ctrl+Shift+P searches commands, including by their command line (for example `forgem build`).",
        "Shortcuts are written in Qt's portable form; on macOS, Ctrl is ⌘ Command and Alt is ⌥ Option.",
        "Actions enable according to project, editor and debugger context. See the packaged guides",
        "for prerequisites.",
        "",
        "| Stable ID | Command | Default shortcut | Category | Command line | Help topic |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
        f"{len(rows)} registered commands. Defaults are tested for ambiguity.",
        "",
        "¹ Line-editing command: its shortcut works only while a source editor has keyboard focus,",
        "so dropdowns and text fields keep keys such as Alt+Down and Ctrl+D.",
        "",
        "## Command-line commands",
        "",
        "The `forgem` subcommands share this catalog (`forgem/core/commands.py`) with the GUI:",
        "`forgem --help` prints the same summaries. A command line is listed for a GUI command only",
        "where it does the same work. Upper-case words are placeholders. See",
        "[Command line](cli.md) for options.",
        "",
        "| Stable ID | Command line | Summary | GUI commands | Help topic |",
        "|---|---|---|---|---|",
        *cli_rows,
        "",
    ])


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp(prefix="forgem-commands-")
    app = QApplication.instance() or QApplication([])
    from forgem.core.settings import Settings
    from forgem.ui import themes
    from forgem.ui.main_window import MainWindow
    themes.apply_theme(app, "dark")
    window = MainWindow(Settings())
    today = datetime.date.today().strftime("%B %-d, %Y")
    text = render(window.action_registry.commands, today)
    out = os.path.join(HERE, "docs", "reference", "commands.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(HERE, "docs", "COMMANDS.md"), "w", encoding="utf-8") as fh:
        fh.write("# Command reference\n\n"
                 "The [registered command reference](reference/commands.md) is generated from\n"
                 "ForgeM's production action registry. It includes default shortcuts, command-line\n"
                 "equivalents and links to the relevant user guides.\n\n"
                 "Regenerate it with `QT_QPA_PLATFORM=offscreen python scripts/gen_commands_doc.py`.\n")
    print(f"wrote {out}: {len(window.action_registry.commands)} commands")
    window.intel.shutdown()
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
