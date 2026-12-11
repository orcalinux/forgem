"""One command catalog for the GUI, the palette and the command line (CMD-01).

``forgem.core.commands`` names every ``forgem`` subcommand and the command line that does
the same work as a GUI command.  These tests hold the three surfaces to it: the parser's
subcommands and summaries, the production action registry and palette, and the generated
command reference.
"""

from __future__ import annotations

import argparse
import re
import shlex
from pathlib import Path

import pytest

from forgem import cli
from forgem.core import commands

ROOT = Path(__file__).resolve().parents[1]


def subparsers() -> dict[str, argparse.ArgumentParser]:
    parser = cli.build_parser()
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return dict(action.choices)


def help_texts() -> dict[str, str]:
    parser = cli.build_parser()
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return {choice.dest: choice.help for choice in action._choices_actions}


def test_the_catalog_is_consistent():
    assert commands.problems() == []


def test_the_catalog_reports_its_own_inconsistencies(monkeypatch):
    monkeypatch.setitem(commands.GUI_EQUIVALENTS, "build.nothing", "forgem launch PROJECT")
    monkeypatch.setitem(commands.GUI_EQUIVALENTS, "cli.build", "forgem build PROJECT")
    found = commands.problems()
    assert "build.nothing: 'forgem launch PROJECT' names no catalogued subcommand" in found
    assert "cli.build: not a GUI command ID" in found


def test_every_subcommand_is_catalogued_and_its_help_comes_from_the_catalog():
    names = [command.name for command in commands.CLI_COMMANDS]
    assert list(subparsers()) == names
    assert help_texts() == {command.name: command.summary for command in commands.CLI_COMMANDS}


def test_every_cli_command_has_a_stable_id_and_a_help_topic():
    from forgem.docs_site import ROUTES
    for command in commands.CLI_COMMANDS:
        assert command.identifier == "cli." + command.name
        assert command.topic in ROUTES, command
    with pytest.raises(KeyError):
        commands.cli_command("launch")


PLACEHOLDERS = {"PROJECT": "demo.forgem", "FOLDER": "demo", "DEVICE": "STM32F407VG", "FILE": "out.mk",
                "FILE.uvprojx": "demo.uvprojx", "TARGET": "Debug", "TOOL": "qemu"}


@pytest.mark.parametrize("identifier,invocation", sorted(commands.GUI_EQUIVALENTS.items()))
def test_every_listed_command_line_is_accepted_by_the_parser(identifier, invocation):
    """A listed command line parses (placeholders filled in) and reaches its subcommand."""
    raw = shlex.split(invocation)
    assert raw[0] == "forgem"
    assert all(word in PLACEHOLDERS for word in raw if word.split(".")[0].isupper()), raw
    words = [PLACEHOLDERS.get(word, word) for word in raw]
    args = cli.build_parser().parse_args(words[1:])
    assert args.command == commands.subcommand(invocation)
    assert args.func is getattr(cli, "cmd_" + args.command)


def test_the_cli_reference_documents_every_subcommand():
    text = (ROOT / "docs" / "reference" / "cli.md").read_text(encoding="utf-8")
    for command in commands.CLI_COMMANDS:
        assert re.search(rf"^\| `{command.name}\b", text, re.M), command.name


def test_devices_json_lists_the_device_database(capsys):
    import json
    from forgem.core.devices import all_devices
    assert cli.main(["devices", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [d["name"] for d in report["devices"]] == [d.name for d in all_devices().values()]
    assert {"vendor", "core", "flash", "ram"} <= set(report["devices"][0])


# ------------------------------------------------------------------ GUI and palette
@pytest.fixture(scope="module")
def window():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from forgem.core.settings import Settings
    from forgem.ui import themes
    from forgem.ui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    themes.apply_theme(app, "dark")
    settings = Settings()
    settings.save = lambda: None
    win = MainWindow(settings)
    yield win
    win.editors.close_all = lambda: True
    win.intel.shutdown()
    win.close()
    win.deleteLater()


def test_every_listed_gui_command_is_registered_and_carries_its_command_line(window):
    registered = window.action_registry.commands
    missing = sorted(set(commands.GUI_EQUIVALENTS) - set(registered))
    assert not missing, f"the catalog names GUI commands that do not exist: {missing}"
    for identifier, command in registered.items():
        assert command.cli == commands.cli_equivalent(identifier)


def test_the_palette_finds_a_command_by_its_command_line_and_shows_it(window):
    from PySide6.QtWidgets import QApplication
    from forgem.ui.actions import CommandPalette
    registry = window.action_registry
    assert [c.identifier for c in registry.search("forgem flash")] == ["build.download"]
    assert {c.identifier for c in registry.search("forgem build")} >= {
        "build.build", "build.rebuild", "build.clean", "project.makefile"}
    palette = CommandPalette(registry, window)
    try:
        palette.show()
        palette.search.setText("forgem flash")
        assert palette.list.count() == 1
        assert palette.detail.text().endswith("\nCommand line: forgem flash PROJECT -t TARGET")
        QApplication.processEvents()
        with_line = palette.list.height()
        palette.search.setText("Undo")
        assert "Command line" not in palette.detail.text(), "commands without one show none"
        QApplication.processEvents()
        assert palette.list.height() == with_line, "showing a command line must not shift the list"
    finally:
        palette.reject()
        palette.deleteLater()


def test_the_generated_command_reference_is_current(window):
    """docs/reference/commands.md is what scripts/gen_commands_doc.py writes today
    (only the generation date may differ): regenerate it after changing a command."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_commands_doc", ROOT / "scripts" / "gen_commands_doc.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    committed = (ROOT / "docs" / "reference" / "commands.md").read_text(encoding="utf-8")
    date = re.search(r"registry on (.+?) by", committed).group(1)
    assert gen.render(window.action_registry.commands, date) == committed, (
        "run: QT_QPA_PLATFORM=offscreen python scripts/gen_commands_doc.py")
