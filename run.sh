#!/usr/bin/env bash
# Run ForgeM from the source folder (Linux and macOS).
#
#   ./run.sh                      open the IDE (first run sets everything up)
#   ./run.sh path/to/x.forgem     any `forgem` arguments work, e.g. build, flash, tools
#   ./run.sh --install-command    add a `forgem` command to ~/.local/bin
#   ./run.sh --install-desktop    add ForgeM to the Linux applications menu
set -euo pipefail

# Follow symlinks, so the installed `forgem` command still finds the project.
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do
    LINK="$(readlink "$SELF")"
    case "$LINK" in
        /*) SELF="$LINK" ;;
        *) SELF="$(dirname "$SELF")/$LINK" ;;
    esac
done
DIR="$(cd "$(dirname "$SELF")" && pwd)"
PY="$DIR/.venv/bin/python"

if [ "${1:-}" = "--install-desktop" ]; then
    exec python3 "$DIR/scripts/install_desktop.py"
fi

if [ "${1:-}" = "--install-command" ]; then
    TARGET="$HOME/.local/bin/forgem"
    if [ -e "$TARGET" ] && [ ! -L "$TARGET" ]; then
        echo "$TARGET already exists and is not a link; leaving it alone." >&2
        exit 1
    fi
    mkdir -p "$HOME/.local/bin"
    ln -sfn "$DIR/run.sh" "$TARGET"
    echo "Installed: type 'forgem' to start ForgeM (remove with: rm $TARGET)"
    case ":$PATH:" in
        *":$HOME/.local/bin:"*) ;;
        *) echo "Note: add $HOME/.local/bin to your PATH." ;;
    esac
    exit 0
fi

# First run, or a broken environment: create .venv and install the requirements.
if ! "$PY" -c "import PySide6.QtWidgets, PySide6.QtSvg" >/dev/null 2>&1; then
    command -v python3 >/dev/null || { echo "Python 3.10 or newer is required." >&2; exit 1; }
    python3 -c "import sys; sys.exit(sys.version_info < (3, 10))" ||
        { echo "Python 3.10 or newer is required." >&2; exit 1; }
    echo "Setting up ForgeM (first run only, downloads PySide6)..."
    if ! "$PY" -m pip --version >/dev/null 2>&1; then
        python3 -m venv "$DIR/.venv" ||
            { echo "Could not create .venv. On Debian/Ubuntu: sudo apt install python3-venv" >&2; exit 1; }
    fi
    "$PY" -m pip install -r "$DIR/requirements.txt"
fi

# Opening the IDE from a fresh checkout: build the offline Help once. A failure (for
# example no network for the documentation tools) never stops ForgeM from starting;
# Help then explains how to build it.
case "${1:-}" in
    ""|*.forgem)
        if [ ! -f "$DIR/documentation-site/index.html" ] && [ -x "$DIR/scripts/build-docs.sh" ]; then
            echo "Building the offline documentation (first run only)..."
            "$DIR/scripts/build-docs.sh" --quiet ||
                echo "The documentation could not be built now; run scripts/build-docs.sh later for Help." >&2
        fi
        ;;
esac

exec "$PY" "$DIR/main.py" "$@"
