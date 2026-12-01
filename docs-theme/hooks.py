"""MkDocs build hooks for the ForgeM documentation site.

The interface fonts are shipped once, with the application (forgem/ui/assets/fonts), and
copied into the generated site here so the site never needs a font CDN. The Help Center
route map is written next to the pages so the application and the site cannot drift.
"""

from __future__ import annotations

import json
import re
import shutil
import gzip
from importlib.metadata import distribution, version
from pathlib import Path
from urllib.parse import quote
import posixpath

from mkdocs.utils import get_relative_url
from jinja2 import ChoiceLoader, DictLoader

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "forgem" / "ui" / "assets" / "fonts"
FONT_FILES = ("Inter-Regular.ttf", "Inter-Medium.ttf", "Inter-SemiBold.ttf",
              "JetBrainsMono-Regular.ttf", "JetBrainsMono-Medium.ttf", "JetBrainsMono-Italic.ttf",
              "OFL-Inter.txt", "OFL-JetBrainsMono.txt")
#: Material's offline plugin loads this polyfill (it lets the search worker run from
#: file:// pages) from a CDN; the same MIT-licensed file is vendored in the docs instead.
IFRAME_WORKER_CDN = "https://unpkg.com/iframe-worker/shim"
IFRAME_WORKER_LOCAL = "javascripts/vendor/iframe-worker-shim.js"
#: Anything a page would fetch by itself: scripts, stylesheets, images, fonts, frames.
REMOTE_RESOURCE = re.compile(r"<(?:script|link|img|iframe|source)\b[^>]*\b(?:src|href)=\"(?:https?:)?//", re.I)
CSP = ("default-src 'self' file: data: blob:; "
       "script-src 'self' file: 'unsafe-inline' 'unsafe-eval' blob: data:; "
       "style-src 'self' file: 'unsafe-inline'; "
       "connect-src 'none'; object-src 'none'; form-action 'none'; base-uri 'self'")


def _routes() -> dict[str, str]:
    import sys
    sys.path.insert(0, str(ROOT))
    from forgem.docs_site import ROUTES
    return dict(ROUTES)


def on_files(files, config):
    docs = {file.src_uri for file in files.documentation_pages()}
    missing = sorted(f"{route} -> {page}" for route, page in _routes().items()
                     if page.split("#")[0].replace(".html", ".md") not in docs)
    if missing:
        raise SystemExit("Help routes point to missing pages: " + ", ".join(missing))
    return files


def _icons():
    import sys
    sys.path.insert(0, str(ROOT))
    from forgem.docs_site import PAGE_ICONS, documentation_icon
    return PAGE_ICONS, documentation_icon


def _svg(name):
    source = ROOT / "forgem/ui/assets/lucide" / f"{name}.svg"
    if not source.is_file():
        raise SystemExit(f"Missing documentation icon: {source.name}")
    # Lucide ships each attribute on its own line.  Markdown ends a raw HTML block at a
    # newline inside a list item or table row and escapes the rest, so the icon is flattened
    # to a single line before it is placed in the page source.
    text = re.sub(r"<!--.*?-->", "", source.read_text(), flags=re.S)
    text = re.sub(r"\s+", " ", text).replace("> <", "><").replace(" >", ">").replace(" />", "/>").strip()
    return re.sub(r"<svg\b", '<svg aria-hidden="true"', text, count=1)


def on_env(env, config, files):
    mapping, _ = _icons()
    from forgem.docs_site import FALLBACK_PAGE_ICON
    env.loader = ChoiceLoader([DictLoader({f".icons/forgem/{name}.svg": _svg(name)
                                          for name in set(mapping.values()) | {FALLBACK_PAGE_ICON}}),
                               env.loader])
    return env


def on_page_markdown(markdown, page, config, files):
    _, icon_for = _icons()
    page.meta["icon"] = "forgem/" + icon_for(page.file.src_uri)

    def render(token):
        return '<span class="fm-doc-icon">' + _svg(icon_for(token.group(1))) + "</span>"
    markdown = re.sub(r"\{icon:([^}]+)\}", render, markdown)
    if page.file.src_uri.endswith("index.md"):
        def category(match):
            label, destination = match.group(1), match.group(2)
            path = posixpath.normpath(posixpath.join(posixpath.dirname(page.file.src_uri), destination))
            return f'| <span class="fm-doc-icon">{_svg(icon_for(path))}</span> [{label}]({destination})'
        markdown = re.sub(r"\| \[([^\]]+)\]\(([^)]+\.md)\)", category, markdown)
    return markdown


def on_post_page(output, page, config):
    output = output.replace(IFRAME_WORKER_CDN, get_relative_url(IFRAME_WORKER_LOCAL, page.url))
    remote = [match.group(0) for match in REMOTE_RESOURCE.finditer(output)
              if "rel=\"canonical\"" not in match.group(0)]
    if remote:
        raise SystemExit(f"{page.file.src_uri} loads a remote resource; bundle it instead: {remote[0]}")
    return output.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{CSP}">', 1)


def on_post_template(output, template_name, config):
    if template_name == "404.html":
        output = re.sub(r'((?:href|src)=["\'])/(?!/)', r"\1", output)
        output = output.replace('new URL("/",location)', 'new URL(".",location)')
        match = re.search(r'(<script id="__config" type="application/json">)(.*?)(</script>)', output, re.S)
        if match:
            settings = json.loads(match.group(2))
            settings["base"] = "."
            if isinstance(settings.get("search"), str):
                settings["search"] = settings["search"].lstrip("/")
            output = output[:match.start(2)] + json.dumps(settings) + output[match.end(2):]
        output = output.replace(IFRAME_WORKER_CDN, IFRAME_WORKER_LOCAL)
        output = output.replace("<head>", f'<head><meta http-equiv="Content-Security-Policy" content="{CSP}">', 1)
    return output


def on_post_build(config):
    site = Path(config["site_dir"])
    sitemap = site / "sitemap.xml.gz"
    if sitemap.exists():
        sitemap.write_bytes(gzip.compress(gzip.decompress(sitemap.read_bytes()), mtime=0))
    target = site / "assets" / "fonts"
    target.mkdir(parents=True, exist_ok=True)
    for name in FONT_FILES:
        shutil.copy2(FONTS / name, target / name)
    (site / "forgem-routes.json").write_text(json.dumps(_routes(), indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8")
    mapping, _ = _icons()
    rules = []
    for page, name in mapping.items():
        svg = _svg(name).replace('stroke="currentColor"', 'stroke="black"')
        image = 'url("data:image/svg+xml,' + quote(svg, safe="") + '")'
        rules.append(f'.md-search-result__item:has(a[href*="{page}.html"]) '
                     f'.md-search-result__icon:after {{ mask-image: {image}; -webkit-mask-image: {image}; }}')
    (site / "stylesheets/semantic-icons.css").write_text("\n".join(rules) + "\n")
    notices = site / "assets" / "licenses"
    notices.mkdir(parents=True, exist_ok=True)
    components = {}
    for name in ("mkdocs", "mkdocs-material", "pymdown-extensions", "markdown", "pygments",
                 "mkdocs-material-extensions", "lunr"):
        try:
            package = distribution(name)
        except Exception:
            if name == "lunr":
                continue
            raise
        components[name] = version(name)
        for file in package.files or ():
            if file.name.lower().startswith(("license", "copying", "notice")):
                source = package.locate_file(file)
                if source.is_file():
                    destination = notices / name / str(file)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
    for name, source in {
        "ForgeM-MIT.txt": ROOT / "LICENSE",
        "Lucide-ISC.txt": ROOT / "forgem/ui/assets/lucide/LICENSE",
        "Inter-OFL.txt": FONTS / "OFL-Inter.txt",
        "JetBrainsMono-OFL.txt": FONTS / "OFL-JetBrainsMono.txt",
        "Mermaid-MIT.txt": ROOT / "docs/javascripts/vendor/mermaid.LICENSE",
        "iframe-worker-MIT.txt": ROOT / "docs/javascripts/vendor/iframe-worker.LICENSE",
    }.items():
        shutil.copy2(source, notices / name)
    javascript_notices = ROOT / "docs/javascripts/vendor/licenses"
    if not (javascript_notices / "manifest.json").is_file():
        raise SystemExit("Missing vendored JavaScript notices: run scripts/vendor_docs_notices.py")
    shutil.copytree(javascript_notices, notices / "javascript", dirs_exist_ok=True)
    (notices / "components.json").write_text(json.dumps(components, indent=2) + "\n")
