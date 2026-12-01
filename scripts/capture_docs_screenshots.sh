#!/usr/bin/env bash
# Refresh the real application screenshots used by the documentation site.
#
#   scripts/capture_docs_screenshots.sh            capture both themes (needs xvfb-run)
#   scripts/capture_docs_screenshots.sh --from DIR reuse captures already in DIR
#
# Captures come from scripts/capture_ui.py, which drives the production windows with a
# private settings folder. With --tight, dialogs and floating panels are saved as their own
# pixels, so no part of the IDE behind them leaks into the documentation.
# The live and halted debug scenes need Renode (Tools -> Install Simulators); without it
# those scenes are skipped and the existing images are kept.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$ROOT/docs/assets/screenshots"
PY="$ROOT/.venv/bin/python"
SCENES=(start workspace analyzer find-replace search-panel replace-preview peripheral-bits
        firmware-analysis firmware-symbols new-project project-options settings appearance
        commands shortcuts tree prefs-editor prefs-keymap prefs-restart tools simulators)

SOURCE=""
if [ "${1:-}" = "--from" ]; then
    SOURCE="$2"
else
    command -v xvfb-run >/dev/null || { echo "xvfb-run is required (apt install xvfb)." >&2; exit 1; }
    SOURCE="$(mktemp -d)"
    RENODE="$(find "${FORGEM_CONFIG_DIR:-$HOME/.config/forgem}/tools/renode" -maxdepth 2 -name renode -type f 2>/dev/null | head -1 || true)"
    EXTRA=()
    [ -n "$RENODE" ] && EXTRA=(debug-halted debug-live memory-live)
    for theme in dark light; do
        FORGEM_CONFIG_DIR="$(mktemp -d)" xvfb-run -a -s '-screen 0 1600x1000x24' \
            "$PY" "$ROOT/scripts/capture_ui.py" --out "$SOURCE" --theme "$theme" --tight \
            --renode "$RENODE" "${SCENES[@]}" "${EXTRA[@]}"
        if [ -n "$RENODE" ] && [ -n "${FORGEM_DOCS_RTOS_PROJECT:-}" ]; then
            xvfb-run -a -s '-screen 0 1600x1000x24' \
                "$PY" "$ROOT/scripts/capture_ui.py" --out "$SOURCE" --theme "$theme" --tight \
                --renode "$RENODE" --project "$FORGEM_DOCS_RTOS_PROJECT" rtos-snapshot
        fi
    done
fi

command -v magick >/dev/null || { echo "ImageMagick 7 (magick) is required." >&2; exit 1; }
mkdir -p "$OUT"
for file in "$SOURCE"/*-dark.png "$SOURCE"/*-light.png; do
    [ -e "$file" ] || continue
    name="$(basename "$file" .png)"
    magick "$file" -strip "$OUT/$name.png"
done
echo "Screenshots written to $OUT"
