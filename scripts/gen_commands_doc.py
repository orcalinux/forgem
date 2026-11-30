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
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp(prefix="forgem-commands-")

from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main() -> int:
    app = QApplication.instance() or QApplication([])
    from forgem.core.settings import Settings
    from forgem.ui import themes
    from forgem.ui.main_window import MainWindow
    from forgem.docs_site import page_for
    themes.apply_theme(app, "dark")
    window = MainWindow(Settings())
    commands = window.action_registry.commands
    today = datetime.date.today().strftime("%B %-d, %Y")
    rows = []
    for identifier, command in commands.items():
        action = command.action
        keys = ", ".join(s.toString(QKeySequence.NativeText) for s in action.shortcuts()) or "—"
        name = action.text().replace("&", "")
        if action.property("editorScoped"):
            name += " ¹"
        topic = command.documentation
        page = page_for(topic).replace(".html", ".md")
        rows.append(f"| `{identifier}` | {name} | {keys} | {command.category} | "
                    f"[{topic}](../{page}) |")
    text = "\n".join([
        "# Registered command reference",
        "",
        f"Generated from the production registry on {today} by `scripts/gen_commands_doc.py`.",
        "These are default shortcuts; Ctrl+Alt+K opens searchable, conflict-checked customization.",
        "Ctrl+Shift+P searches commands. Actions enable according to project, editor and debugger",
        "context. See the packaged guides for prerequisites.",
        "",
        "| Stable ID | Command | Default shortcut | Category | Help topic |",
        "|---|---|---|---|---|",
        *rows,
        "",
        f"{len(rows)} registered commands. Defaults are tested for ambiguity.",
        "",
        "¹ Line-editing command: its shortcut works only while a source editor has keyboard focus,",
        "so dropdowns and text fields keep keys such as Alt+Down and Ctrl+D.",
        "",
    ])
    out = os.path.join(HERE, "docs", "reference", "commands.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(HERE, "docs", "COMMANDS.md"), "w", encoding="utf-8") as fh:
        fh.write("# Command reference\n\n"
                 "The [registered command reference](reference/commands.md) is generated from\n"
                 "ForgeM's production action registry. It includes default shortcuts and\n"
                 "links to the relevant user guides.\n\n"
                 "Regenerate it with `QT_QPA_PLATFORM=offscreen python scripts/gen_commands_doc.py`.\n")
    print(f"wrote {out}: {len(rows)} commands")
    window.intel.shutdown()
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
