# Contributing to ForgeM

Thanks for helping build an open, cross-platform IDE for Arm Cortex-M. Bug reports, board and device support, importer fixes and UI work are all welcome.

## Set up

You need Python 3.10 or newer. For building and debugging firmware you also need the Arm GNU Toolchain (`arm-none-eabi-gcc`, `arm-none-eabi-gdb`) and OpenOCD or pyOCD; the test suite skips the parts that need them.

```sh
git clone https://github.com/orcalinux/forgem.git
cd forgem
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[test]"
python main.py                     # or: forgem
```

## Run the tests

```sh
QT_QPA_PLATFORM=offscreen pytest -q -rs
```

On Windows PowerShell: `$env:QT_QPA_PLATFORM="offscreen"; pytest -q -rs`.

`-rs` lists skipped tests with the reason. Tests skip, rather than fail, when a tool they need (Arm GCC, GDB, QEMU, Renode, a CMSIS pack) isn't installed, or when they need a POSIX shell or Linux x86-64. Say in your pull request which ones were skipped.

CI runs the suite on Ubuntu, macOS and Windows with Python 3.10 and 3.12.

## Layout of the code

| Folder | What lives there |
|---|---|
| `forgem/core/` | Projects, the Keil importer, builder, toolchain discovery, GDB/MI, flashing, CMSIS packs and SVD, the simulator. No Qt. |
| `forgem/ui/` | The PySide6 interface. |
| `forgem/cli.py` | `forgem build`, `flash`, `import`. Runs without Qt. |
| `tests/` | pytest suite. |

Keep the core free of Qt imports, so the command line keeps working without a GUI.

## Working on the interface

Read [`DESIGN.md`](DESIGN.md) first, then the acceptance contract in
[`docs/development/ui-quality-standard.md`](docs/development/ui-quality-standard.md). In short:

- Colours, sizes and fonts come from `forgem/ui/design.py`. Don't put a colour literal or a hand-picked size anywhere else.
- Styles go in `themes.style_sheet()`, targeted by object name or a dynamic property.
- Use the shared components in `forgem/ui/widgets.py` (`flat_tree`, `EmptyState`, `DockHeader`, `ElidedLabel`, `style_button_box`) instead of styling widgets one by one.
- Icons come from the bundled Lucide set: add the SVG and an entry in `icons.LUCIDE`.

Then look at the real result, in both themes:

```sh
python -m forgem.ui.showcase --shots out/    # every control family, hover and pressed included
FORGEM_THEME=light python main.py
```

Attach before and after screenshots to UI pull requests.

## Pull request checklist

- [ ] The test suite passes locally; skipped tests are listed in the description.
- [ ] New behaviour has a test (UI behaviour too: see `tests/test_ui_redesign.py` and `tests/test_ui_polish.py`).
- [ ] UI changes were checked in the dark and light themes, with screenshots attached.
- [ ] No new runtime dependency without discussion. ForgeM's only runtime dependency is PySide6.
- [ ] Bundled third-party files keep their licence notices.
- [ ] `CHANGELOG.md` has a line for user-visible changes.

## Licence

By contributing you agree that your contribution is released under the project's [MIT licence](LICENSE).
