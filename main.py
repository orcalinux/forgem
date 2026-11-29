#!/usr/bin/env python3
"""Run ForgeM straight from the source folder: ``python3 main.py [args]``.

Same arguments as the installed ``forgem`` command (see ``forgem/cli.py``),
e.g. ``python3 main.py build myproj.forgem`` or ``python3 main.py --screenshot shot.png``.

If PySide6 is not installed for this Python but a virtual environment exists
next to this file (``.venv``), the script restarts itself with that
environment's Python so the GUI works without installing anything globally.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _reexec_in_venv() -> None:
    try:
        import PySide6  # noqa: F401
        return
    except ImportError:
        pass
    venv_python = os.path.join(HERE, ".venv", "bin", "python")
    if os.name == "nt":
        venv_python = os.path.join(HERE, ".venv", "Scripts", "python.exe")
    # (compare prefixes, not executables: a venv's python is a symlink to the system one)
    in_venv = os.path.realpath(sys.prefix) == os.path.realpath(os.path.join(HERE, ".venv"))
    if os.path.exists(venv_python) and not in_venv:
        os.execv(venv_python, [venv_python, os.path.abspath(__file__), *sys.argv[1:]])


if __name__ == "__main__":
    needs_gui = len(sys.argv) == 1 or sys.argv[1] in ("gui", "--screenshot") or sys.argv[1].startswith("--screenshot")
    if needs_gui:
        _reexec_in_venv()
    from forgem.cli import main

    raise SystemExit(main())
