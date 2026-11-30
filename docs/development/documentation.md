# Documentation architecture

## Why replace the old renderer?

The previous Help used `QTextBrowser.setMarkdown`. A workspace article contained
the literal `<name> panel shown` in body text. Raw HTML parsing treated `<name>` as
an unclosed element, swallowing subsequent content into empty-looking lists,
tables and blank space. Qt's rich-text subset also cannot implement the responsive
CSS and interactive reading experience required here.

The replacement separates authoring, generation and viewing:

```mermaid
flowchart LR
    M[Markdown + assets] --> K[MkDocs / Material build]
    K --> S[Static offline site]
    S --> W[Lazy Qt WebEngine Help Center]
    S --> B[System browser]
```

## Build and maintain

```sh
scripts/build-docs.sh
# With the pinned tools already installed:
NO_MKDOCS_2_WARNING=1 .venv-docs/bin/python -m mkdocs build --strict
```

`mkdocs.yml` owns navigation and extensions. `docs-theme/hooks.py` validates stable
routes, bundles fonts/notices, rewrites the offline worker dependency locally and
rejects remote page resources. Generated output lives in ignored `documentation-site/`.
It is bundled by the Debian builder; users never run MkDocs to read installed Help.
Generation uses Python 3.11+ with `requirements-docs.txt` and the pinned
`requirements-docs.lock`, separate from the application's Python 3.10+ runtime.
The build script verifies the complete installed lock before reusing its environment;
installing only an arbitrary version of MkDocs is not a reproducible build.

Material's offline plugin creates a JavaScript search index and iframe worker so
search works over `file:` without a server. Both the shim and Mermaid are vendored.
Fonts are the application's local Inter and JetBrains Mono. No CDN is required.

Material/MkDocs are build-only dependencies. Review upstream maintenance and security
before each release; changing generators later should preserve `forgem.docs_site.ROUTES`.
Do not adopt a successor generator without validating offline search and links.

## Flicker-free presentation

`ui/help.py` sets `QWebEnginePage.setBackgroundColor()` and the view palette to the
documentation background of the active theme before the first load. A document
script installed at `DocumentCreation` sets the root background, `color-scheme`
and Material's scheme attribute on `<body>` as soon as the elements exist, so no
frame is painted with the default background. On each `loadStarted` a
`_ReadingSurface` covers the view with a snapshot of the previous page (or a themed
loading surface on cold open). It lifts when the new page reports that its fonts
are ready and two animation frames have passed, or `READY_FALLBACK_SECONDS` after
`loadFinished`, whichever comes first. Every check is tied to a navigation generation. Opening
the URL that is already shown does nothing. Missing pages go to the themed
`404.html`. `scripts/verify_render_stability.py` records these transitions frame by
frame; see the UI quality standard, section 18.

## Security model

Help imports QtQuick/WebEngine only on demand. Global Python application filters
caused recursive Shiboken wrapper creation for internal Quick objects, including
on Debian's Qt 6.8. ForgeStyle now installs filters only on QWidget instances;
font restoration uses application signals. Quick wrapper types are registered
before view creation. `AA_ShareOpenGLContexts` is set before QApplication.

The renderer uses an off-the-record profile, no privileged JavaScript bridge and
denied permissions. Requests are restricted to the resolved documentation directory
(including symlink resolution), inline data and local worker schemes. Remote
resources are blocked. Clicked HTTP(S)/mailto links go to the system browser.
Plugins, WebGL, file choosers, downloads, dropped navigation, remote access and clipboard reads are disabled.
Code copy may write the clipboard. Do not disable Chromium's sandbox to make tests pass.
Generated pages carry a Content Security Policy blocking network connections,
remote scripts, objects and form submission.

Treat generated HTML/JavaScript as trusted application code; never load arbitrary
user Markdown into this origin. External browsing stays outside the renderer.
Closing Help deletes its view/profile. The IDE remains independent.

## Sources and review

User guides explain workflows; technical reference states limits; developer
documentation explains implementation; roadmap pages state future work.
README stays an introduction. Historical reports are not published as tutorials.

Refresh real screenshots with:

```sh
scripts/capture_docs_screenshots.sh
# Also capture an actual FreeRTOS task snapshot from a local project:
FORGEM_DOCS_RTOS_PROJECT=/path/to/freertos_demo.forgem \
    scripts/capture_docs_screenshots.sh
```

The RTOS project is copied into a private capture directory before it is built.
Live, halted and memory scenes use a real simulator connection; task captures fail
if no tasks were acquired. Resuming a halted capture must actually resume the
target before labeling the following screenshot live.

Use isolated profiles and Xvfb. Preserve old screenshots when a hardware-dependent
scene is unavailable, and identify stale captures before release.
Run the static-site and WebEngine DOM tests in both themes. A load-finished signal
is insufficient: verify visible text, lists, tables, diagrams, images and search.
Search captures must wait for the results surface and its ancestors to become opaque;
an indexed result behind a fading or hidden container is not usable evidence.
The homepage is deliberately excluded from search so tutorial matches open relevant
articles instead of returning its navigation cards as a long excerpt.

Upstream references:
[Material offline](https://squidfunk.github.io/mkdocs-material/plugins/offline/),
[Qt WebEngine settings](https://doc.qt.io/qtforpython-6/PySide6/QtWebEngineCore/QWebEngineSettings.html).
