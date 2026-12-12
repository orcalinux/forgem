# DEV-01 local verification

The tested working tree is based on `e7504372f55f4551a88042dbc690d2e576f5311c`. The export contained the
ADR 0010 navigation entry and excluded the user's unrelated audit changes.
The two authoritative acceptance criteria remain in `tasks.json`.

| Check | Result |
|---|---|
| Full regression, with the strict offline documentation site built | 1480 passed, 1 skipped in 728.45s (0:12:08). The native Windows Job Object test accounts for the single skip. |
| Board packages, support levels, commands, CLI, architecture and discovery responsiveness | 105 passed in 15.97s. |
| Real toolchain, simulator, breakpoints and external attach test files | 58 passed in 78.43s (0:01:18). |
| Board CLI integration | Installed a package from JSON, created its project, built with Arm GCC, listed four owned artifacts and ran firmware in QEMU. |
| Strict docs, UI contracts and Help | Docs and UI contracts passed. Help executed 404 checks with zero failures, lost replies or renderer terminations. |

Environment: Debian 13 x86-64, Python 3.13.5, PySide6 6.12.0, Arm GCC 14.2.1,
GDB 16.3, Renode 1.17.1 and QEMU 9.2.4. See `doctor.json` for tool results.
The four `dev01-newproject-*.png` files show the production dialog in both
Cobalt themes for an STM32F4 board and a board with no mapped simulator.
Temporary paths in the text logs were redacted.

## Acceptance

- **Known/build/debug/simulation levels per MCU.** The immutable result uses
  the existing capability facts, Cortex-M templates and simulator mappings.
  Installed-tool diagnostics remain separate from support levels. Every seed
  MCU and the matching rules are covered by `test_device_support.py`.
- **Custom board packages.** `test_boards.py` covers schema, data boundaries,
  ownership of known parts, atomic installation of validated content, CLI
  output, project generation and the real New Project widget. The board
  integration logs demonstrate an actual build and simulator run on Linux.

## Earlier runs

The two earlier full-suite logs are retained and attributed to their prior
sources. `mutation-checks-first.txt` records two surviving mutations. The next
round caught all six after adding two focused regressions. These are deliberate
failures in temporary mutated copies.

CORE-02 evidence commit `e750437` ran on GitHub Actions in run `48900019756`.
The first attempt's Windows 3.12 discovery test measured an expected 0.800 s
wait as 0.797 s. Local tests use `perf_counter()` for interval measurements
with the existing assertions and thresholds. The first attempt's metadata
and failed log excerpt are retained here.

Hosted runners and physical hardware require separate evidence. See ADR 0010
and the known issues for the GUI-thread catalog-read limitation. The manifest
is written after execution logs are final and verified in a later validation
stage recorded in `POST_RECORD.md`.
