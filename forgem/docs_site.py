"""Locate the bundled documentation site and map stable Help routes to its pages.

Qt-free so the build hook and tests can use it. The route IDs are a public contract:
menus, tool panels and the command registry open Help with them, and the documentation
build fails if a route points to a page that does not exist.
"""

from __future__ import annotations

import os
from pathlib import Path

#: Stable route ID -> page (relative to the site root, with an optional #anchor).
ROUTES: dict[str, str] = {
    "home": "index.html",
    "getting-started": "getting-started/index.html",
    "install": "getting-started/install.html",
    "toolchains": "getting-started/toolchains.html",
    "first-project": "getting-started/first-project.html",
    "tutorials": "tutorials/index.html",
    "first-firmware": "tutorials/first-firmware.html",
    "first-debug-session": "tutorials/first-debug-session.html",
    "visualize-variables": "tutorials/visualize-variables.html",
    "peripheral-registers": "tutorials/peripheral-registers.html",
    "explore-freertos": "tutorials/freertos.html",
    "user-guide": "user-guide/index.html",
    "workspace": "user-guide/workspace.html",
    "session-records": "user-guide/session-records.html",
    "editor": "user-guide/editor.html",
    "find-replace": "user-guide/find-replace.html",
    "build": "user-guide/build-and-flash.html",
    "debugging": "user-guide/debugging.html",
    "breakpoints": "user-guide/breakpoints.html",
    "logic-analyzer": "user-guide/logic-analyzer.html",
    "peripherals": "user-guide/registers-memory.html",
    "memory-analysis": "user-guide/firmware-analysis.html",
    "freertos": "user-guide/freertos.html",
    "examples": "user-guide/examples.html",
    "shortcuts": "user-guide/keyboard-shortcuts.html",
    "preferences": "user-guide/preferences.html",
    "tools": "user-guide/tools.html",
    "appearance": "tutorials/customize.html",
    "targets": "reference/targets.html",
    "commands": "reference/commands.html",
    "capabilities": "reference/capabilities.html",
    "troubleshooting": "troubleshooting/index.html",
    "architecture": "development/architecture.html",
    "trace-roadmap": "development/roadmap.html",
    "release-notes": "releases/index.html",
    "licenses": "legal/index.html",
}

# Local Lucide names are shared by navigation, category cards and search results.
PAGE_ICONS = {
    "index": "house",
    "getting-started/index": "rocket", "getting-started/install": "download",
    "getting-started/toolchains": "settings", "getting-started/first-project": "file-plus",
    "tutorials/index": "lightbulb", "tutorials/first-firmware": "hammer",
    "tutorials/first-debug-session": "bug-play", "tutorials/visualize-variables": "activity",
    "tutorials/peripheral-registers": "cpu", "tutorials/freertos": "list-tree",
    "user-guide/index": "book-open", "user-guide/workspace": "layout-template",
    "user-guide/renode": "monitor-play", "user-guide/session-records": "history",
    "user-guide/editor": "file-code", "user-guide/find-replace": "search",
    "user-guide/build-and-flash": "hammer", "user-guide/debugging": "bug",
    "user-guide/breakpoints": "circle-dot", "user-guide/logic-analyzer": "activity",
    "user-guide/registers-memory": "cpu", "user-guide/firmware-analysis": "chart-no-axes-column",
    "user-guide/freertos": "list-tree", "user-guide/examples": "circuit-board",
    "user-guide/keyboard-shortcuts": "keyboard", "reference/index": "files",
    "user-guide/preferences": "sliders-horizontal", "user-guide/tools": "wrench",
    "tutorials/customize": "palette",
    "reference/targets": "cpu", "reference/toolchains": "settings", "reference/cli": "terminal",
    "reference/commands": "command", "reference/file-types": "file-code",
    "reference/capabilities": "circle-check", "troubleshooting/index": "wrench",
    "development/index": "list-tree", "development/architecture": "layout-template",
    "development/ui-quality-standard": "layout-template", "development/documentation": "book-open",
    "development/packaging": "package", "development/testing": "circle-check",
    "development/roadmap": "activity", "development/ui-module-registry": "layout-template",
    "development/product-capabilities": "chart-no-axes-column", "development/known-issues": "triangle-alert",
    "development/release-readiness": "circle-check", "development/MASTER_ROADMAP": "history",
    "development/PRODUCT_VISION": "lightbulb", "development/CURRENT_HANDOFF": "clipboard",
    "development/phase-03-specification": "clipboard",
    "development/phase-04-specification": "clipboard",
    "development/phase-04-maintenance": "wrench",
    "architecture/REPOSITORY_AUDIT": "search",
    "capabilities/RENODE_CAPABILITY_MATRIX": "monitor-play",
    "capabilities/QEMU_CAPABILITY_MATRIX": "cpu",
    "decisions/index": "scale", "decisions/0001-modular-monolith": "scale",
    "decisions/0002-engine-adapters": "scale", "decisions/0003-event-model": "scale",
    "decisions/0004-workspace-trust": "scale", "decisions/0005-debug-session-lifecycle": "scale",
    "decisions/0006-granular-capabilities": "scale", "decisions/0007-engine-health": "scale",
    "decisions/0008-command-catalog": "scale", "decisions/0009-workspace-state": "scale",
    "decisions/0010-device-support-and-boards": "scale",
    "decisions/0011-session-records": "scale",
    "security/THREAT_MODEL": "triangle-alert",
    "releases/index": "history", "legal/index": "scale",
}

#: Icon for a page that has no entry above.
FALLBACK_PAGE_ICON = "file"


def documentation_icon(page_or_route: str) -> str:
    page = ROUTES.get(page_or_route, page_or_route).split("#")[0]
    return PAGE_ICONS.get(page.removesuffix(".html").removesuffix(".md"), FALLBACK_PAGE_ICON)

#: Folder name of the generated site, next to the ``forgem`` package (source checkout and
#: the Debian package both use this layout).
SITE_DIR_NAME = "documentation-site"


def candidates() -> list[Path]:
    """Folders that may hold the generated site, most specific first."""
    found = []
    override = os.environ.get("FORGEM_DOCS_DIR")
    if override:
        found.append(Path(override))
    package = Path(__file__).resolve().parent
    found.append(package.parent / SITE_DIR_NAME)
    found.append(package / SITE_DIR_NAME)
    found.append(Path("/usr/share/forgem") / SITE_DIR_NAME)
    return found


def site_root() -> Path | None:
    """The generated site folder, or None when the documentation has not been built."""
    for folder in candidates():
        if (folder / "index.html").is_file():
            return folder.resolve()
    return None


def page_for(route: str) -> str:
    """The page for a route ID; unknown IDs open the documentation home page."""
    return ROUTES.get(route, ROUTES["home"])


def page_path(route: str, root: Path | None = None) -> tuple[Path, str] | None:
    """(file, anchor) for a route inside ``root``, or None if the site is missing."""
    root = root or site_root()
    if root is None:
        return None
    page, _, anchor = page_for(route).partition("#")
    path = root / page
    return (path if path.is_file() else root / ROUTES["home"]), anchor


def contains(root: Path, path: Path) -> bool:
    """True if ``path`` is inside the site folder (symlinks and ``..`` resolved)."""
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True
