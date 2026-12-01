"""Static documentation contracts; real Chromium interaction is in verify_help.py."""

from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote, urlsplit

import pytest

from forgem import docs_site

ROOT = Path(__file__).resolve().parents[1]


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.links = []
        self.resources = []
        self.ids = set()
        self.feed(text)

    def handle_starttag(self, tag, attributes):
        values = dict(attributes)
        if "id" in values:
            self.ids.add(values["id"])
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        if tag in ("script", "img", "link", "iframe", "source"):
            url = values.get("src") or values.get("href")
            if url and values.get("rel") != "canonical":
                self.resources.append(url)


@pytest.fixture
def site():
    folder = ROOT / "documentation-site"
    if not (folder / "index.html").is_file():
        pytest.skip("Build the offline site with scripts/build-docs.sh")
    return folder


def test_routes_resolve_to_authored_articles():
    for route, page in docs_site.ROUTES.items():
        assert (ROOT / "docs" / page.split("#")[0].replace(".html", ".md")).is_file(), route


def test_resource_discovery_is_independent_of_working_directory(tmp_path, monkeypatch):
    folder = tmp_path / "site"
    folder.mkdir()
    (folder / "index.html").write_text("<h1>Local docs</h1>")
    monkeypatch.setenv("FORGEM_DOCS_DIR", str(folder))
    monkeypatch.chdir(tmp_path)
    assert docs_site.site_root() == folder
    assert docs_site.page_path("unknown")[0] == folder / "index.html"
    outside = tmp_path / "outside"
    outside.mkdir()
    (folder / "escape").symlink_to(outside, target_is_directory=True)
    assert not docs_site.contains(folder, folder / "escape/private.txt")
    assert not docs_site.contains(folder, folder / "../outside/private.txt")


def test_every_generated_link_resource_and_anchor_exists(site):
    pages = {path: Page(path.read_text()) for path in site.rglob("*.html")}
    errors = []
    for path, page in pages.items():
        for link in page.links + page.resources:
            parsed = urlsplit(link)
            if parsed.scheme or parsed.netloc:
                if link in page.resources and parsed.scheme not in ("data", "blob"):
                    errors.append(f"Remote resource {path}: {link}")
                continue
            target = (path.parent / unquote(parsed.path)).resolve() if parsed.path else path
            if not docs_site.contains(site, target) or not target.is_file():
                errors.append(f"Missing/out-of-scope {path.name}: {link}")
            elif parsed.fragment and target in pages and unquote(parsed.fragment) not in pages[target].ids:
                errors.append(f"Missing anchor {path.name}: {link}")
    assert not errors, "\n".join(errors[:30])


def test_search_and_local_assets_are_bundled(site):
    assert json.loads((site / "forgem-routes.json").read_text()) == docs_site.ROUTES
    index = json.loads((site / "search/search_index.json").read_text())
    contents = "\n".join(page["text"] for page in index["docs"])
    for token in ("sampling", "FreeRTOS", "Ctrl", "compiler"):
        assert token.lower() in contents.lower()
    assert (site / "search/search_index.js").is_file()
    assert not any(page["location"].split("#")[0] == "index.html" for page in index["docs"])
    assert (site / "javascripts/vendor/iframe-worker-shim.js").is_file()
    assert (site / "javascripts/vendor/mermaid.min.js").stat().st_size > 100000
    for font in ("Inter-Regular.ttf", "JetBrainsMono-Regular.ttf"):
        assert (site / "assets/fonts" / font).is_file()
    for name in ("ForgeM-MIT.txt", "Lucide-ISC.txt", "Mermaid-MIT.txt", "iframe-worker-MIT.txt"):
        assert (site / "assets/licenses" / name).is_file()
    for css in site.rglob("*.css"):
        for resource in re.findall(r"url\([\"']?([^)'\"\s]+)", css.read_text()):
            if resource.startswith("data:"):
                continue
            assert not urlsplit(resource).scheme
            assert (css.parent / unquote(resource.split("#")[0].split("?")[0])).is_file(), (css, resource)


def test_strict_site_contains_rich_content(site):
    assert '<pre class="fm-diagram">' in (site / "getting-started/first-project.html").read_text()
    for fragment in ("<table>", "<td>", "Compiler not found"):
        assert fragment in (site / "troubleshooting/index.html").read_text()
    install = (site / "getting-started/install.html").read_text()
    assert "tabbed-set" in install and "highlight" in install
    assert 'https://unpkg.com/iframe-worker/shim' not in install
    missing = (site / "404.html").read_text()
    assert '"base": "."' in missing
    assert 'new URL(".",location)' in missing
    assert '"search": "/' not in missing


def test_no_page_shows_markup_as_text(site):
    """Inline icons and HTML must render, never appear escaped as visible source text."""
    leaked = []
    for page in site.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        text = re.sub(r"<(code|pre)\b.*?</\1>", "", text, flags=re.S)
        for marker in ("&lt;svg", "&lt;path", "&lt;/svg", "stroke-linejoin=&quot;", "&lt;span class"):
            if marker in text:
                leaked.append(f"{page.relative_to(site)}: {marker}")
                break
    assert not leaked, leaked
    home = (site / "index.html").read_text(encoding="utf-8")
    assert home.count('<span class="fm-doc-icon"><svg aria-hidden="true"') >= 6
    guide = (site / "user-guide/index.html").read_text(encoding="utf-8")
    assert guide.count('<td><span class="fm-doc-icon"><svg') >= 10


def test_webengine_security_and_missing_site_do_not_need_webengine(app=None):
    from PySide6.QtCore import QUrl
    from forgem.ui.help import allowed_url, theme_script
    folder = ROOT / "docs"
    assert not allowed_url(QUrl("file:///etc/passwd"), folder)
    assert not allowed_url(QUrl("https://example.com/"), folder)
    assert allowed_url(QUrl.fromLocalFile(str(folder / "index.md")), folder)
    assert "slate" in theme_script(folder, True)
    assert "default" in theme_script(folder, False)


def test_webengine_is_not_imported_by_core_or_help_module():
    result = subprocess.run([sys.executable, "-c",
        "import sys; import forgem.ui.help; "
        "assert not any(name.startswith('PySide6.QtWebEngine') for name in sys.modules)"],
        cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_real_help_rendering_and_interactions(site, tmp_path):
    if not shutil.which("xvfb-run"):
        pytest.skip("Xvfb is required for real WebEngine DOM verification")
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    result = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x1050x24",
                             sys.executable, "scripts/verify_help.py", "--out", str(tmp_path)],
                            cwd=ROOT, capture_output=True, text=True, timeout=180,
                            env={**os.environ, "QT_QPA_PLATFORM": "xcb"})
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / "report.json").read_text())
    assert not report["failures"]
    assert report["checks"]["blocks-network"]
    assert report["checks"]["blocks-outside-files"]
    for theme in ("dark", "light"):
        assert report["checks"][f"{theme}:search-results-visible"]
        assert report["checks"][f"{theme}:search-results-surface"]
