"""Reviewable UI architecture guard. Run after adding or changing a UI module."""

from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS = ROOT / "tests/fixtures/ui-contract-exceptions.json"


def findings(root: Path = ROOT) -> list[dict]:
    result = []
    for path in sorted((root / "forgem/ui").rglob("*.py")):
        if path.name in ("design.py", "themes.py"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            rule = ""
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                method = node.func.attr
                if method == "setStyleSheet":
                    rule = "local-style"
                elif method in ("setFixedWidth", "setFixedHeight", "setFixedSize"):
                    rule = "fixed-geometry"
                elif method in ("setSpacing", "setHorizontalSpacing", "setVerticalSpacing",
                                "setContentsMargins"):
                    if any(isinstance(arg, ast.Constant) and isinstance(arg.value, (float, int))
                           and (arg.value != 0 or method != "setContentsMargins") for arg in node.args):
                        rule = "literal-spacing"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if re.fullmatch(r"#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?(?:[0-9a-fA-F]{2})?", node.value):
                    rule = "literal-color"
            if rule:
                result.append({"module": path.relative_to(root).as_posix(), "rule": rule,
                               "expression": ast.unparse(node), "line": node.lineno})
    return result


def check(root: Path = ROOT) -> list[str]:
    observed = findings(root)
    rows = json.loads((root / "tests/fixtures/ui-contract-exceptions.json").read_text())
    actual = Counter((row["module"], row["rule"], row["expression"]) for row in observed)
    approved = Counter()
    failures = []
    for row in rows:
        if not row.get("reason", "").strip():
            failures.append("Exception needs a review reason: " + row["module"])
        approved[(row["module"], row["rule"], row["expression"])] += row["count"]
    for key, count in (actual - approved).items():
        failures.append(f"{key[0]}: {key[1]}: {key[2]} ({count} unreviewed)")
    for key, count in (approved - actual).items():
        failures.append(f"{key[0]}: stale exception: {key[2]} ({count})")
    registry = (root / "docs/development/ui-module-registry.md").read_text()
    for path in sorted((root / "forgem/ui").rglob("*.py")):
        module = path.relative_to(root / "forgem/ui").as_posix()
        if f"`{module}`" not in registry:
            failures.append("UI module missing from inventory: " + module)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", action="store_true", help="Print candidates for explicit human review")
    args = parser.parse_args()
    if args.inventory:
        print(json.dumps(findings(), indent=2))
        return 0
    failures = check()
    if failures:
        print("\n".join(failures))
        return 1
    print("UI contracts: no unreviewed patterns; module inventory is complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
