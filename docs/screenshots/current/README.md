# Current README screenshots

Captured on December 2, 2026: workspace, start page and debugger from ForgeM
`ab807ad`; dialogs recaptured from `c0def53`. That fix changes tool ownership
detection, not the interface.
These images replace the older `product/after/` screenshots in the repository README.
Historical audit captures stay in their original folders.

Every image is a direct Qt capture of the production application under Xvfb, at
scale 1. Workspace and start-page images are 1440×900 logical pixels.
Each capture process uses a private configuration folder and temporary project.
No generated artwork, mock inspector values or fabricated signal data is used.

| Image | State and provenance |
|---|---|
| `debug-halted-dark.png` | Demo STM32F407 firmware compiled with installed Arm GCC, executed in Renode 1.17.1 and inspected through real GDB. The target is halted in `delay_ms`. The Logic Analyzer shows software-sampled `g_ticks` and `g_seconds`, not electrical or cycle-accurate traces. The capture checked 185 real observations before halting |
| `workspace-dark.png`, `workspace-light.png` | The same compiled project, editor/minimap and successful build output; no debug session |
| `start-dark.png` | Workflow launcher with installed-tool presence and an empty recent-project list in the private profile |
| `tools-dark.png` | Actual detected tool versions and owners; production Tool Manager, captured as a whole widget |
| `prefs-editor-dark.png` | Production Preferences Center on the Editor category, captured as a whole widget |

From `app/`, use your installed Renode executable in place of `/path/to/renode`:

```sh
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1100x24' \
  .venv/bin/python scripts/capture_ui.py --out docs/screenshots/current \
  --theme dark --renode /path/to/renode start workspace debug-halted

QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1100x24' \
  .venv/bin/python scripts/capture_ui.py --out docs/screenshots/current \
  --theme light workspace

QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1100x24' \
  .venv/bin/python scripts/capture_ui.py --out docs/screenshots/current \
  --theme dark --tight tools prefs-editor
```

Review each capture before replacing it. Stop on a build, debugger or acquisition
error. A screenshot is visual evidence for the state shown, not evidence for
physical hardware support, a new platform or an entire studio.
