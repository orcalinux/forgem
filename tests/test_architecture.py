"""Dependency direction (docs/decisions/0001-modular-monolith.md).

    forgem.ui  ->  forgem.engines  ->  forgem.core / forgem.debug / forgem.packs / forgem.importers  ->  forgem.svd

Only ``forgem.ui`` may use Qt.  Domain code never imports the UI, so the CLI and
tests run every engineering workflow without a display.  The one exception is
``forgem.cli`` opening the GUI from inside ``cmd_gui``.
"""

import ast
import pathlib

import forgem

ROOT = pathlib.Path(forgem.__file__).parent


def _imports(path: pathlib.Path):
    """(module imported, imported at module level?) for every import in a file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = ".".join(path.relative_to(ROOT.parent).with_suffix("").parts[:-1])
    top_level = {id(node) for node in tree.body}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, id(node) in top_level
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                name = ".".join(base + ([node.module] if node.module else []))
            else:
                name = node.module or ""
            yield name, id(node) in top_level


def _modules():
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT.parent).with_suffix("")
        yield ".".join(rel.parts), path


def _layer(module: str) -> str:
    parts = module.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "forgem" else ""


def test_only_the_ui_package_uses_qt():
    offenders = [(m, imp) for m, path in _modules() if _layer(m) != "ui"
                 for imp, _ in _imports(path) if imp.split(".")[0] in ("PySide6", "shiboken6")]
    assert not offenders, offenders


def test_domain_code_never_imports_the_ui():
    offenders = []
    for module, path in _modules():
        if _layer(module) == "ui":
            continue
        for imp, top in _imports(path):
            if imp == "forgem.ui" or imp.startswith("forgem.ui."):
                if module == "forgem.cli" and not top:
                    continue                      # 'forgem gui' opens the window
                offenders.append((module, imp))
    assert not offenders, offenders


ALLOWED = {
    "svd": set(),
    "packs": {"core", "svd"},
    "importers": {"core", "packs"},
    "core": {"debug", "importers", "packs", "svd", "engines"},
    "debug": {"core", "svd"},
    "engines": {"core", "debug"},
    "help": set(),
}


def test_package_dependencies_follow_the_layers():
    """``core`` and ``debug`` form one domain layer (checker and visualization use the GDB
    controller); ``engines`` sits above it; ``svd`` is a leaf."""
    offenders = []
    for module, path in _modules():
        layer = _layer(module)
        if layer not in ALLOWED:
            continue
        for imp, _ in _imports(path):
            target = _layer(imp)
            if target and target != layer and target not in ALLOWED[layer]:
                offenders.append((module, imp))
    assert not offenders, offenders


def test_core_reaches_engines_only_for_ports_and_the_registry():
    """Simulator planning and probe ownership reuse the existing engine infrastructure (ADR 0007)."""
    uses = sorted({(m, imp) for m, path in _modules() if _layer(m) == "core"
                   for imp, _ in _imports(path) if _layer(imp) == "engines"})
    assert uses == [("forgem.core.checker", "forgem.engines.registry"),
                    ("forgem.core.probe", "forgem.engines.guardian"),
                    ("forgem.core.probe", "forgem.engines.session"),
                    ("forgem.core.probe", "forgem.engines.windows_job"),
                    ("forgem.core.simulator", "forgem.engines"),
                    ("forgem.core.simulator", "forgem.engines.registry")], uses
