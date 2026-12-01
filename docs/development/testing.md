# Testing and visual verification

## Automated suite

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -p no:cacheprovider -rs
```

Tests use isolated `FORGEM_CONFIG_DIR` directories. Fake-tool tests verify command
behavior; real GCC/GDB/Renode/QEMU integration tests report skips when unavailable.
A simulated target is not a substitute for physical probe testing.

## Documentation

Build first, then run static resource/route tests and the real Chromium DOM checks:

```sh
scripts/build-docs.sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_docs_site.py
xvfb-run -a .venv/bin/python scripts/verify_help.py --out shots/help-review
```

The verifier uses a private profile and normal WebEngine sandbox. It checks visible
content, tables, nested lists, code, SVG diagrams, images, search, theme changes,
navigation, find-on-page and restricted navigation, and writes actual screenshots
plus JSON evidence. It must fail when acceptance checks fail.

The JSON report also records renderer crashes (`renderer_terminations`), JavaScript
replies that had to be asked for twice (`lost_replies`), requests the reader blocked
and the page console, even when a run stops early. When a page load fails because
the renderer crashed, the verifier waits for Help's own reload. Each such page is
marked `recovered_after_renderer_crash` in `navigations`, so a recovery is reported
and never hidden. A load that fails without a crash still fails the run.

Do not rebuild the documentation (`build-docs.sh`, `build-deb.sh`) while the
verifier or the test suite is running: the build empties `documentation-site/`
first, and Help then falls back to the home page.

Scaled Help layout at 150% on a virtual X server:

```sh
QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu QT_SCALE_FACTOR=1.5 QT_QPA_PLATFORM=xcb \
  xvfb-run -a -s '-screen 0 2600x1600x24' \
  .venv/bin/python scripts/verify_help.py --out shots/help-150
```

`--disable-gpu` is a test-only setting: Xvfb has no DRI3 and Chromium's GPU
process can fail transiently there. It does not disable the sandbox and is never
set by ForgeM itself. One GPU-path run at 150% reported a failed `workspace`
load status while the page itself rendered; that run is kept as evidence, not
hidden. The packaged Help is checked by `scripts/test-deb.sh`, which also runs
this verifier inside clean Debian/Ubuntu containers.

## UI captures

```sh
xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python scripts/capture_ui.py --out shots/review --theme dark
python -m forgem.ui.showcase --shots shots/components
```

Inspect both themes and representative DPI factors; do not label untested Wayland,
physical display scales or hardware workflows verified.
Capture intermediate geometry for tabs; a settled screenshot cannot prove the
absence of activation jitter.

See [UI quality contracts](ui-quality-standard.md) and
[installed-package gates](packaging.md#release-gates).
