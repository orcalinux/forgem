"""Architecture checks allow exact, explained exceptions rather than blanket bans."""

import importlib.util
from pathlib import Path


def checker():
    path = Path(__file__).resolve().parents[1] / "scripts/check_ui_contracts.py"
    spec = importlib.util.spec_from_file_location("check_ui_contracts", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_production_modules_have_only_reviewed_design_exceptions():
    assert checker().check() == []


def test_checker_detects_new_literals_and_styles_in_nested_modules(tmp_path):
    folder = tmp_path / "forgem/ui/new_feature"
    folder.mkdir(parents=True)
    (folder / "panel.py").write_text(
        "layout.setSpacing(13)\nbutton.setStyleSheet('background: red')\n"
        "field.setFixedWidth(48)\ncolor = '#123456'\nlayout.setSpacing(SPACE['md'])\n")
    rows = checker().findings(tmp_path)
    assert [row["rule"] for row in rows].count("literal-spacing") == 1
    assert {row["rule"] for row in rows} == {
        "literal-spacing", "local-style", "fixed-geometry", "literal-color"}


def test_checker_requires_nested_modules_in_the_inventory(tmp_path):
    folder = tmp_path / "forgem/ui/new_feature"
    folder.mkdir(parents=True)
    (folder / "panel.py").write_text("")
    exceptions = tmp_path / "tests/fixtures"
    exceptions.mkdir(parents=True)
    (exceptions / "ui-contract-exceptions.json").write_text("[]")
    registry = tmp_path / "docs/development"
    registry.mkdir(parents=True)
    inventory = registry / "ui-module-registry.md"
    inventory.write_text("`panel.py`\n")
    assert checker().check(tmp_path) == ["UI module missing from inventory: new_feature/panel.py"]
    inventory.write_text("`new_feature/panel.py`\n")
    assert checker().check(tmp_path) == []
