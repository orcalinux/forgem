# Documentation platform and Debian delivery

Review date: November 30, 2026. This records local implementation and execution
evidence. Application version remains **0.4.0**; no new public release is implied.
The existing working tree contains earlier product work, which was preserved.

The active acceptance checklist is
[PRODUCTION_READINESS_QUEUE.md](PRODUCTION_READINESS_QUEUE.md).
Raw reports are under `docs/test-results/documentation/`; real rendered captures
are under `docs/screenshots/help/` and `docs/assets/screenshots/`.

## Findings and corrections

| ID | Component / reproduction | Actual cause and consequence | Severity | Correction / evidence |
|---|---|---|---|---|
| HELP-RENDER | Render the former workspace article containing literal `<name>` with `QTextDocument.setMarkdown` | The unclosed HTML-like placeholder swallows following content. A minimal reproduction loses both list items, table cells and trailing prose. | High | Escape technical literals; replace the limited Help renderer with WebEngine. Raw reproduction retained in `root-cause.txt`; content visibility checked through Chromium. |
| HELP-LAYOUT | Read lists, tables, diagrams and long technical pages in the old Help | Qt rich text implements a limited HTML/CSS subset; it cannot support the requested responsive documentation layout and scripts. | High | Build standard HTML with MkDocs/Material. Shared documentation tokens cover navigation, reading measure, typography, tables, code and semantic notices. |
| HELP-STARTUP | Open WebEngine after IDE application filters have been installed | Global Python event filters could wrap internal Quick objects recursively and crash in native code. | High | Filter QWidget instances only; register Quick wrapper types before creating the view; initialize shared GL contexts before QApplication. Check installed IDE Help, not just a standalone browser view. |
| HELP-MODAL | Open Help from a modal settings dialog | A sibling top-level window is blocked by the active modal dialog. | High | Temporarily parent Help to the modal dialog and return it to the IDE afterward, preserving page, geometry and visibility. |
| HELP-OFFLINE | Open generated pages over `file:` with no network | Search workers, a CDN iframe shim, remote fonts and directory-style URLs can fail offline. | High | Material offline index/worker, local shim/fonts/Mermaid, `.html` links, CSP and request restrictions. Installed tests disconnect the container's network. |
| HELP-404 | Navigate to a missing local article | Material's generated 404 resource/config paths assumed a hosted root. | Medium | Rewrite 404 paths and worker/search configuration for the local site; test search from the 404 page. |
| HELP-SEARCH-QA | Capture a search immediately after results enter the DOM | A screenshot could capture the fade before results become readable; DOM presence alone falsely suggested success. | Medium | Wait for opacity and verify ancestor visibility and an opaque result surface. Review the resulting images. |
| HELP-SEARCH-NOISE | Search for a technical term from Home | Homepage navigation cards produced a long, weakly relevant search excerpt. | Medium | Exclude Home from indexing; index real guides and section anchors. |
| HELP-CLAIMS | Read the documentation homepage | It claimed the current tests passed on Linux, macOS and Windows without execution evidence for this pass. | Medium | State design intent separately from tested platform boundaries. |
| DOCS-REPRODUCIBILITY | Reuse a documentation venv with different tool versions | Import success alone did not enforce the pinned generation environment. | Medium | Validate every lock entry before reusing the docs venv. |
| CAPTURE-LIVE | Capture halted then live debugger scenes in one process | The capture helper reused a stopped session without resuming it. | Medium | Resume and wait for the actual running state before labeling the next capture live. |
| CAPTURE-RTOS | Read the task screenshot in the normal narrow inspector | Only a subset of columns/tasks fit. | Medium | Capture the real floating inspector at readable geometry; require a nonempty acquired snapshot. No fabricated task data. |
| PACKAGE-QA | Run Lintian as part of package testing | Ignoring its exit status could label a package verified despite errors. | Medium | Fail on Lintian errors; retain and disclose warnings/informational findings. |
| HELP-READING | Clean Debian 13 package run (Qt 6.8.2, Xvfb): scroll an article, close Help, reopen the article | `QWebEnginePage.scrollPosition()` is fed by compositor frames and stayed at `0.0` while the document was at `scrollY = 1200` (4 of 4 diagnostic runs), so Help remembered the top of the page. The verifier's `reading-position-restored` check caught it; Ubuntu/Qt 6.10 and source/Qt 6.12 runs had passed. | Medium | Read `window.scrollY` from the page in the isolated application world (bounded 250 ms wait, `scrollPosition()` fallback, no JS bridge); restore once the page is tall enough. New check `reading-position-ignores-stale-compositor`. Record: `reading-position-root-cause.txt`. |

The root-cause reproduction is intentionally separate from screenshots of the old
reader: a good-looking settled screenshot does not prove that the original parser
preserved all article content.

## Architecture and technology choice

| Option | Decision |
|---|---|
| Continue extending QTextBrowser | Rejected for Help: wrong rendering capability for this scope. It remains suitable for simple license text elsewhere. |
| Only open the system browser | Useful fallback/external action, but insufficient as the primary integrated Help experience. |
| Write another custom Markdown/navigation/search stack | Rejected: unnecessary maintenance and another source of rendering defects. |
| MkDocs + Material + Pymdown, viewed in Qt WebEngine | Selected: build-time standard HTML, local search, highlighted code, diagrams, content tabs, notices and native IDE integration. |

Authoring sources live in `docs/`, custom templates/hooks in `docs-theme/`, and
configuration in `mkdocs.yml`. Generated output is ignored under
`documentation-site/` and copied into the Debian package. It is not generated
when a user opens Help.

`forgem/docs_site.py` owns stable route IDs and resource discovery. User guides,
tutorials, reference, troubleshooting, developer material, releases and legal
notices are separate sections. Internal QA reports are not published as user help.
The README remains a product/install entry point.

The Help window provides Home, Back/Forward, documentation search (`Ctrl+K`),
Find on Page (`Ctrl+F`, F3/Shift+F3), separate documentation zoom and system-browser
access. Site navigation, breadcrumbs and on-page contents perform different jobs.
The IDE synchronizes the theme; the embedded site's independent theme toggle is
hidden. The same generated site can still be opened independently in a browser.
Closing Help destroys its page/view; reopening the same article restores its
session reading position.

## Security and dependencies

Qt WebEngine loads lazily. It uses an off-the-record profile, no Python/Qt script
bridge, denied permissions, cancelled downloads and disabled unnecessary browser
capabilities. Local requests resolve within the documentation root, including
symlink checks; remote requests and out-of-scope file access are blocked.
Clicked external web links are handed to the system browser. Chromium sandboxing
is preserved. Trusted generated scripts require inline/eval capabilities for the
selected offline worker/diagram stack; this origin must never host user-supplied
HTML or arbitrary Markdown.

| Dependency class | Components | Distribution |
|---|---|---|
| Required GUI runtime | Python and compatible PySide6 Core/Gui/Widgets/SVG/Quick/WebEngine | APT distribution packages |
| Application/static runtime assets | ForgeM, icons/fonts, generated HTML/CSS/JS/search, diagram library and notices | Inside the `.deb` |
| Documentation generation | Locked MkDocs, Material, Pymdown, Markdown, Pygments and dependencies | Build-only isolated venv; Python 3.11+ |
| Package generation | Python, shell and dpkg-deb | Build host |
| Recommended engineering tools | Arm GCC/Binutils/newlib, GDB, OpenOCD | APT recommendations |
| Optional workflows | pyOCD, QEMU/Renode, vendor device packs | Separately selected tools/content |

ForgeM code and original branding remain MIT. Bundled assets and generated
JavaScript retain their own notices. `THIRD_PARTY_NOTICES`, the generated
`assets/licenses/` tree and Debian copyright metadata distinguish these from
distribution Qt/Chromium licenses. No Qt binaries are bundled in this package.
Distribution security updates, especially WebEngine updates, remain essential.
This is an engineering inventory, not a legal opinion covering future artifacts.

## Build and install

From `app/`:

```sh
scripts/build-docs.sh
scripts/build-deb.sh --skip-docs
sudo apt install ./dist/forgem_0.4.0_all.deb
forgem
```

The strict build command is `mkdocs build --strict` inside the pinned docs
environment; the script creates/validates that environment. The package is
`dist/forgem_0.4.0_all.deb`, with a sibling SHA-256 checksum.

Runtime files install under `/usr/share/forgem`, with `/usr/bin/forgem`, a desktop
entry, hicolor icons, a manual page and license records. Installed resource lookup
does not depend on the development checkout or working directory. There are no
root pip downloads or silent repository changes in maintainer scripts.

Package bytes were compared across two independent staging builds. This tests
reproducibility with the same sources, generated site, metadata and
`SOURCE_DATE_EPOCH`; it does not establish bit-for-bit reproducibility across every
host or generator version.

To build an archive without Git metadata, explicitly supply
`SOURCE_DATE_EPOCH` and the real `FORGEM_DEB_MAINTAINER="Name <email>"`.
`scripts/release.sh` performs local validation/building and does not publish.

## Verification record

Raw logs and JSON reports are in `docs/test-results/documentation/`. Installed tests
use clean containers with no source mount, install dependencies with APT, disconnect
the bridge network and run the GUI as an ordinary user on Xvfb.

| Check | Runtime | Result | Evidence |
|---|---|---|---|
| Full regression suite, final code | Python 3.13.5, PySide6/Qt 6.12.0 | 553 passed, 401 s | `full-py313-final.txt` |
| Full compatibility suite, before the HELP-READING fix | Python 3.10.22, PySide6/Qt 6.11.3 | 553 passed, 434 s | `full-py310.txt` |
| Focused docs/Help tests (after the last code change) | Python 3.13.5, Qt 6.12.0 | 11 passed, incl. real Chromium | `focused-tests.txt` |
| Strict documentation build | pinned `requirements-docs.lock` | 0 warnings | `strict-build.txt` |
| Source Help verifier, 100% | Qt 6.12.0, Xvfb | 348/348 | `source-help-report-qt612.json` |
| Source Help verifier, 150% | Qt 6.12.0, software rendering | 348/348 twice | `scale150-software-run{1,2}.json` |
| Installed package | Debian 13 trixie amd64, Python 3.13.5, Qt 6.8.2 | 349/349 Help, CLI/GCC/About/Settings/context Help, upgrade + purge kept user data | `package-debian13-*` |
| Installed package | Ubuntu 26.04 amd64, Python 3.14.4, Qt 6.10.2 | same as above | `package-ubuntu2604-*` |
| Lintian | both containers | 0 errors, 6 duplicate-font warnings | `package-*-lintian.txt` |
| Reproducibility | two independent builds | byte-identical | `reproducibility.txt` |

The final package is `dist/forgem_0.4.0_all.deb`, 5,886,164 bytes, SHA-256
`5555965acf4e1ba5d971e36ce033de5cd180d152386d1f08b59ac76770c6d939`.

The Python 3.13 full suite was rerun on the final code. The Python 3.10 run predates
the reading-position fix and was not repeated; the fix is covered by the focused
tests, three Qt 6.8.2 verifier runs and both installed-package runs.

The Debian run of the previous package failed `reading-position-restored`; that is
how HELP-READING was found. Its record is kept in `reading-position-root-cause.txt`.

- Root parser defect reproduced with actual Qt, not inferred from source alone.
- Real Renode FreeRTOS captures contain six acquired tasks; real blinky sessions
  provide running/ halted/ memory captures in both themes. Simulator only.

The DOM verifier checks meaningful headings, paragraphs, nonempty list and table
content, readable text contrast, images, generated SVG diagrams, code copy,
search results/navigation, article anchors, history, article find, zoom, live
theme switching, missing pages, restricted requests and teardown/reading position.
It captures standard, narrow and maximized layouts in dark and light.

The installed verifier checks the actual CLI, GCC build/rebuild/clean and ELF
analysis, workspace, About and Settings, lazy Help from an IDE action, and Help
opened from a modal Settings dialog. A real package-version upgrade and purge
must preserve sentinel files in user configuration and project directories.

## Visual evidence

- Before: `docs/screenshots/help/before/` (real captures of the old reader).
- After: `docs/screenshots/help/` (final Qt 6.12 renders: home, search, lists/tables,
  code, diagrams, tutorials, narrow and maximized layouts, both themes).
- Installed: `docs/screenshots/help/installed/` (Debian 13 package: IDE workspace,
  About, context Help and Help opened from modal Settings).
- Guides embed actual application images from `docs/assets/screenshots/`, including
  the Renode FreeRTOS snapshot and live memory view.

## Remaining limits

- This is a Debian distribution foundation, not Debian archive acceptance,
  repository hosting, signing, or a published binary release.
- Debian 13 and Ubuntu 26.04 amd64 container/X11 checks do not verify every Linux
  desktop, Wayland, multiple monitors, ARM64, macOS or Windows installers.
- Ubuntu 24.04 lacks the necessary distribution PySide6 WebEngine package.
- One GPU-path Help verifier run at 150% scale reported a failed `workspace`
  load status although the page rendered; later GPU-path and software-rendered
  runs passed. The cause is not proven; the failing report is retained.
- Lintian reports bundled font duplication and informational private-resource/
  license-location findings. They are retained without blanket overrides.
- Physical probe/board programming, hardware debugging and trace remain
  unverified here. Simulator observations do not establish hardware accuracy.
- Generation and runtime dependency updates require strict builds, real DOM/
  screenshot tests, refreshed notices and clean installed-package verification.
