# Cobalt refinement: verification results

These are results for the preceding Cobalt phase. Current product-foundation,
visualization and Wireline identity checks are recorded separately in
[PRODUCT_VERIFICATION.md](PRODUCT_VERIFICATION.md).

Recorded November 29, 2026 on Linux x86-64. All tests use private settings/project
folders. No physical board was connected.

| Check | Environment | Result |
|---|---|---|
| Baseline focused design/polish/redesign suite | Python 3.13.5, Qt/PySide6 6.12.0, offscreen | 55 passed |
| Final complete suite | Python 3.13.5, Qt/PySide6 6.12.0, offscreen | **355 passed, 0 skipped**, 230.52 s |
| Final complete suite | Python 3.10.22, Qt/PySide6 6.11.3, offscreen | **355 passed, 0 skipped**, 241.97 s |
| New identity/safety regressions | Python 3.13.5, offscreen | 27 passed |
| Identity/safety and existing polish interaction suites | Python 3.13.5, X11/xcb under Xvfb | **44 passed**, 20.13 s |
| About standard-button lookup after X11 portability correction | Python 3.13.5, offscreen | 1 passed |
| Real application capture matrix | Python 3.13.5, X11/xcb under Xvfb | Both themes; 100% and 150% scaling; actual mouse hover/pressed and expanded/modal states |
| Real Renode capture | Renode 1.17.1, Arm GCC and GDB | Both themes: reached `main`, sampled signals while running, halted and read Watch/Registers |
| Wheel build | `uv build --wheel --out-dir /tmp/forgem-cobalt-wheel` | Passed; all four brand SVGs and Lucide license present |
| Desktop formats | Qt `QImageReader` | ICO: all 7 sizes read; ICNS: all 7 sizes read |
| Launcher | `bash -n run.sh`, `./run.sh --help`, offscreen `./run.sh --screenshot ...` | Passed; actual launch screenshot saved |
| Desktop entry | `desktop-file-validate` on template and installed entry | Passed; installed for current Linux user |
| Source validation | `python -m compileall -q forgem scripts`, `git diff --check` | Passed |

Raw outputs: [Python 3.13](test-results/cobalt-py313.txt),
[Python 3.10](test-results/cobalt-py310.txt), [X11](test-results/cobalt-x11.txt).

## Commands

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -p no:cacheprovider -rs
QT_QPA_PLATFORM=offscreen /tmp/forgem-cobalt-py310/bin/python \
  -m pytest -q -p no:cacheprovider -rs
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/test_ui_identity.py tests/test_ui_polish.py
```

The Python 3.10 environment was created outside the repository. The declared
`PySide6<6.12` constraint for Python below 3.12 was respected.

## Real tools, not only substitutes

The complete suite runs fake transports for deterministic unit cases **and** installed
tools for integration cases. With zero skips, the following were exercised:

- Real GCC builds/verifies all six seed devices: LPC1768, RP2040, STM32F103C8,
  STM32F401RE, STM32F407VG and nRF52832.
- Keil project import and real GCC build, overflow/compile/link/warning diagnostics,
  C++/assembler sources, generated Makefile and real GDB/MI parsing.
- FreeRTOS on Renode: STM32F103C8, STM32F407VG and nRF52832.
- FreeRTOS on QEMU: STM32F103C8 and nRF52832.
- Simulated STM32F103 UART/GPIO; fault, inaccessible-memory and failed-assert reports.
- GUI debug session with FreeRTOS inspection and live signal/task sampling.
- Existing UI, project management, code intelligence, build/debug/simulation,
  example-project and stress regression coverage.

Renode is installed at `~/.config/forgem/tools/renode/1.17.1/renode`.
Captures normally use an empty profile, so their start-page Simulator pill is
unavailable unless `--renode` is explicitly supplied. This avoids using personal
settings while reviewing UI.

## Visual review versus automated checks

The [review](UI_REFINEMENT.md) links actual before/after and state captures. Those were
inspected separately from the assertions. Xvfb has no normal desktop compositor/window
manager, so these images do not validate native title bars, taskbar/dock icon caches,
Wayland behaviour, mixed-DPI monitor transitions or Windows/macOS rendering.

A first full pass exposed indistinguishable normal/active action icon output. That was
corrected while retaining semantic hues; disabled alpha was also corrected to preserve
the existing state regression. X11 exposed a test assumption that the About button
always displayed exactly “Close”; its lookup now uses `QDialogButtonBox.Close` rather
than platform text. No test was removed or weakened.

Physical flashing/probe connections, disk-full conditions, a complete translation/RTL
flow, and a screen-reader audit remain unverified. Save I/O failure is injected in
regression tests; it is not presented as a physical disk-failure test.
