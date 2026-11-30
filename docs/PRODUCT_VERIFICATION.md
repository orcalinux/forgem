# Product refinement verification

November 29, 2026; Linux x86-64. Test settings, capture profiles and generated example
projects are isolated from normal user data. This report covers the Wireline identity (now the
Wireline M) and engineering-product phase. [Earlier Cobalt results](TEST_RESULTS.md) remain separate.

## Automated checks

| Check | Environment | Result |
|---|---|---|
| Baseline full suite before this product phase | Python 3.13 / PySide6 6.12, offscreen | 355 passed, 0 skipped |
| Final full suite | Python 3.13.5 / PySide6 and Qt 6.12.0, offscreen | **385 passed, 0 skipped**, 296.06 s |
| Final compatibility suite | Python 3.10.22 / PySide6 and Qt 6.11.3, offscreen | **385 passed, 0 skipped**, 318.17 s |
| Focused product, existing UI, live and identity tests | Python 3.13.5, offscreen | 74 passed, 37.88 s |
| Product, identity and existing polish interactions | Python 3.13.5, X11/xcb under Xvfb | 74 passed, 39.80 s |
| Wheel build and isolated installed-wheel check | Python 3.13.5 | Built; all 13 Help topics, four brand SVGs, font/Lucide/MIT notices present; Help and About rendered |
| Example profile | Real GCC-built Blinky ELF | `g_ticks` and `g_seconds` resolved to the artifact's current addresses |
| Desktop launcher | Current Linux user | Updated icon theme assets and launcher; desktop entry validates |
| Distribution icon containers | Qt image readers | All seven ICO sizes, seven ICNS sizes and nine PNG dimensions decoded correctly |
| Source / launcher checks | `compileall`, `git diff --check`, `bash -n` | Passed |

Raw outputs live in `docs/test-results/product-*.txt`. The final 385-test results
follow the last visual-review fixes. All 385 passed on both supported Python/PySide6
combinations, with zero skips: real GCC, GDB, QEMU, Renode and FreeRTOS checks ran.

Commands:

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -p no:cacheprovider -rs
QT_QPA_PLATFORM=offscreen /tmp/forgem-cobalt-py310/bin/python \
  -m pytest -q -p no:cacheprovider -rs
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/test_product_foundation.py tests/test_ui_identity.py tests/test_ui_polish.py
uv build --wheel --out-dir /tmp/forgem-product-wheel
```

The compatibility environment is outside the repository. The Python <3.12 dependency
constraint `PySide6<6.12` remains intact.

## Regression coverage

The existing suite covers project creation/import/settings, all six seed-device builds,
build diagnostics, real GDB/MI, code intelligence, workspace and stress behavior, simulated
UART/GPIO, fault reporting and FreeRTOS simulation.

Focused additions cover shared action identity/icons/metadata, shortcut conflicts and
persistence, keyboard command discovery, editing enablement/history, source context
commands, offline navigation/search, asynchronous diagnostics, profile validation and
atomic replacement, SVD read/write metadata and aligned-neighbor safety, exact integer/CSV
roundtrips, static ELF allocation, worker completion/sorting, memory interpretation and
changes, stale callbacks, unknown/cached bit diagrams and project profile persistence.
Final visual feedback added regression coverage for paused-history fitting, disabled-signal
Stop availability, non-finite/extreme/uint64 rendering and resume/halt snapshot invalidation.

Existing safety coverage was rerun: Save/Discard/Cancel outcomes, failed saving, window-close
and Escape, multi-file unsaved protection, translated button sizing, dropdown keyboard and
editable behavior, bounded popups, SpinBox stepping/validation, theme changes, independent
tab-close hover, reset/persistence/View synchronization and transient-popup invalidation.

## Actual rendering and interaction checks

`scripts/capture_ui.py` drives the production application with QtTest under X11/Xvfb.
The normal window is 1440×900 logical pixels on a 1600×1000 virtual screen.
The fractional-scale matrix uses `QT_SCALE_FACTOR=1.5` on a 2600×1600 screen.
Both supported palettes were rendered and inspected.

Captured and inspected areas include workspace, start/identity, About/System, editing menus,
command/shortcut discovery, Help, ELF regions/sections/symbols, Analyzer and its expanded
dropdown, independent tab-close hover, long unsaved filenames and destructive pressed state.
Additional captures include toolbar hover/press, View checks, warning/error and instrument
tools. Screenshots exercise real mouse hover/press and open popup/modal state, rather than
only static styling.

Visual review corrected numeric-column geometry, aligned memory-region bars, strengthened
command-list hierarchy, exposed SVD field labels and found the stale Halted status after
Continue. That status was fixed and the live captures were repeated.

[Before](screenshots/product/before/) and [after](screenshots/product/after/) folders
retain actual widgets. The [product report](PRODUCT_REFINEMENT.md) links representative
images and the [brand study](brand/README.md) labels vector boards separately.

## Simulator verification

Renode 1.17.1 is installed at `~/.config/forgem/tools/renode/1.17.1/renode`.
GCC, Arm-capable GDB, QEMU and OpenOCD are detected by the normal local configuration.
pyOCD is not installed in this environment.

Final live captures in both palettes:

1. Build actual Blinky firmware with the installed Arm compiler.
2. Launch Renode and GDB; wait for the stop in `main`.
3. Add `g_ticks` / `g_seconds` through the real Analyzer entry.
4. Continue, start acquisition and require at least ten real samples before capturing.
5. Halt, inspect actual Watch/Registers, then read real simulated RAM at `&g_ticks`.

The sampler footer reports measured host rounds and requested rate. Watch explicitly
labels its last-halt values as cached while acquisition runs. Simulator time can advance
faster than host time. Screenshots do not claim deterministic hardware timing.

The full integration suite also exercises FreeRTOS on Renode (STM32F103C8, STM32F407VG,
nRF52832) and QEMU (STM32F103C8, nRF52832), including task snapshots/live observation.
These are simulator checks; they do not certify physical target/probe combinations.

## Unverified and intentionally unavailable

- No physical board/probe is connected. Flash, physical register effects, interrupt
  timing and hardware resource limits require target-specific testing.
- SWO/ITM/DWT/ETM acquisition/decoding, instruction coverage and exact scheduling
  timelines remain planned; no placeholder controls claim otherwise.
- The SVD bit-diagram screenshot uses the explicitly fictional bundled metadata.
  Unknown `?` values are retained; it is not evidence of hardware register access.
- Windows ICO and macOS ICNS are generated distribution inputs, not native packaged
  application validation. Native taskbars, compositors, signing and mixed-DPI desktops
  were not tested here.
- Automated contrast/keyboard checks and X11 interaction do not replace a manual
  screen-reader and platform accessibility review.
- Empty-profile screenshots may show Simulator unavailable because they deliberately
  omit personal tool paths. The live captures explicitly configure installed Renode.
