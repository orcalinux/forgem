# Tab lifecycle and workspace trust verification

Date: December 2, 2026. Base: `e42477d`, with the workspace trust and tab move fixes.

## Editor tabs

The existing ghost-close fix creates controls only in `tabInserted`, removes the closed
control immediately and prunes invalid owners after insertion/removal.

The follow-up regression test failed in both move directions: the close control and
modified marker stayed at their old index after moving a tab. `tabMoved` is a signal;
a method with that name was never called as a move handler. `ModernTabBar` now connects
the signal to `_tab_moved` and updates ownership synchronously.

`scripts/capture_ui.py` has a repeatable `tab-lifecycle` scene. It builds the private
demo project with the installed Arm GCC, opens real source files, edits one, moves
its tab, checks control identity, then clicks close until no files remain.
`tab-lifecycle-{dark,light}.json` records each stage. Both end with zero tabs and zero
visible close controls. The screenshots were inspected for both themes, including
the moved modified marker and the empty editor.

Reproduce from `app/`:

```sh
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python scripts/capture_ui.py --out shots/tab-review --theme dark tab-lifecycle
QT_QPA_PLATFORM=xcb xvfb-run -a -s '-screen 0 1600x1000x24' \
  .venv/bin/python scripts/capture_ui.py --out shots/tab-review --theme light tab-lifecycle
```

The application captures are 1440×900 logical pixels at scale 1. Trust dialog
captures also use real production widgets under Xvfb. Fixture option values in
those dialogs were displayed, not executed.

## Results

| Check | Observed result |
|---|---|
| Full suite, Python 3.13 | 940 passed in 577.68 s; no failures or skips reported |
| Final affected suites | 116 passed in 18.37 s: `test_trust.py`, `test_checker.py`, `test_cli.py`, `test_settings.py`, `test_ui_production.py` |
| Trust regressions | 31 cases; four were added after the full run began and are included in the final affected run |
| Tab interaction/appearance suites | 58 passed: `test_ui_production.py`, `test_ui_qa.py`, `test_ui_polish.py` |
| Real-engine listener checks | Renode and QEMU both passed in the 85-test focused run and full run |
| Help Center | 404 checks; no failures, lost replies or renderer terminations; light-theme firmware tutorial inspected |
| Documentation | `scripts/build-docs.sh` passed with strict validation |
| UI contracts | No unreviewed patterns; module inventory complete |
| Task registry | 62 tasks valid; generated roadmap current |

The full run began before the final optimization/linker-path/check-warning fixes.
The final affected suites verify those changes and all four additional cases.

## Limits and continuation

No new dependency or third-party redistribution was introduced. ForgeM-owned code
remains MIT. Workspace trust checks known option values and paths; it is not a
sandbox and does not hash accepted script contents.

Renode 1.17.1 still listens on all interfaces for GDB and the Monitor. Session output
now names those ports; SEC-02 stays open at P0. QEMU control listeners were verified
on loopback. Renode download checksums remain PKG-01 work.

No new package build/install, Python 3.10 run, physical-board test, Wayland check,
real high-DPI check or CI run was performed in this batch. Continue from
`python scripts/task_queue.py next`; preserve these distinctions.
