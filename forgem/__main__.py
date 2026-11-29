"""Allow ``python -m forgem ...`` (same as the ``forgem`` command)."""

from forgem.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
