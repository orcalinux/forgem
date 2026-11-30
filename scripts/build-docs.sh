#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DOCS_ENV="${FORGEM_DOCS_ENV:-$ROOT/.venv-docs}"
if ! "$DOCS_ENV/bin/python" - "$ROOT/requirements-docs.lock" <<'PY'
import importlib.metadata
from pathlib import Path
import sys

try:
    for requirement in Path(sys.argv[1]).read_text().splitlines():
        if not requirement.strip() or requirement.startswith("#"):
            continue
        name, expected = requirement.split("==", 1)
        if importlib.metadata.version(name) != expected:
            raise ValueError(name)
except (importlib.metadata.PackageNotFoundError, ValueError):
    raise SystemExit(1)
PY
then
    [ -x "$DOCS_ENV/bin/python" ] || python3 -m venv "$DOCS_ENV"
    "$DOCS_ENV/bin/python" -m pip install -r "$ROOT/requirements-docs.txt"
fi
cd "$ROOT"
export NO_MKDOCS_2_WARNING=1
exec "$DOCS_ENV/bin/python" -m mkdocs build --strict "$@"
