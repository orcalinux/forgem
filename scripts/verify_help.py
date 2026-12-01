"""Render and exercise the production Help Center under a private Xvfb session.

Run: xvfb-run -a .venv/bin/python scripts/verify_help.py --out shots/help-review
The JSON report records DOM visibility, offline search and navigation assertions.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp(prefix="forgem-help-qa-")

from PySide6.QtCore import QCoreApplication, QEventLoop, QPoint, QPointF, QTimer, Qt, QUrl
QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtGui import QDesktopServices
from forgem.ui import themes, transient
from forgem.ui.help import HelpCenter
from forgem import docs_site


def pause(milliseconds=100):
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


LOST_REPLIES = []


def evaluate(page, script):
    """Qt WebEngine 6.8 occasionally never delivers a runJavaScript reply. One lost reply
    is re-asked and recorded in the report (``lost_replies``); a page that does not answer
    twice is a failure."""
    for attempt in (1, 2):
        result = []
        page.runJavaScript("JSON.stringify(" + script + ")", 0, lambda value: result.append(value))
        deadline = time.monotonic() + 8
        while not result and time.monotonic() < deadline:
            pause(20)
        if result:
            return json.loads(result[0]) if result[0] else None
        LOST_REPLIES.append({"url": page.url().toString(), "attempt": attempt,
                             "script": " ".join(script.split())[:80]})
    raise AssertionError(f"JavaScript callback timed out twice on {page.url().toString()}")


def reader_grab(window):
    """Grab only after the reader is uncovered; before that the window shows the previous
    page's snapshot by design, which is not evidence of the page being checked."""
    until(lambda: window._reading_ready and not window.reading_surface.isVisible())
    return window.grab()


def until(predicate, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        pause(100)
    raise AssertionError("Timed out waiting for rendered content")


DOM = """(() => {
  const article = document.querySelector('article');
  const visible = el => el && el.getBoundingClientRect().width > 0 &&
    el.getBoundingClientRect().height > 0 && getComputedStyle(el).visibility !== 'hidden' &&
    getComputedStyle(el).color !== 'rgba(0, 0, 0, 0)';
  const luminance = rgb => {
    let linear = rgb.slice(0,3).map(value => {value /= 255;
      return value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4;});
    return linear[0]*.2126 + linear[1]*.7152 + linear[2]*.0722;
  };
  const color = value => (value.match(/[\\d.]+/g) || []).map(Number);
  const contrast = el => {
    let parent=el, background;
    while (parent) {background=color(getComputedStyle(parent).backgroundColor);
      if (background.length===3 || background[3]>0) break; parent=parent.parentElement;}
    if (!parent) background=[255,255,255];
    let fg=luminance(color(getComputedStyle(el).color)), bg=luminance(background);
    return (Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
  };
  const rows = selector => [...article.querySelectorAll(selector)].map(el => ({
    text: el.textContent.trim(), visible: visible(el), color: getComputedStyle(el).color,
    contrast: contrast(el)
  }));
  return {title: document.title, scheme: document.body.dataset.mdColorScheme,
    headings: rows('h1,h2'), paragraphs: rows('p'), bullets: rows('li'),
    cells: rows('td'), code: rows('pre code'), diagrams: article.querySelectorAll('.fm-diagram svg').length,
    images: [...article.querySelectorAll('img')].filter(visible).map(el => ({
      src: el.getAttribute('src'), loaded: el.complete && el.naturalWidth > 0
    })), overflow: document.documentElement.scrollWidth > innerWidth,
    navigationIcons: [...document.querySelectorAll('.md-nav--primary .md-nav__link > svg, .md-tabs__link > svg')]
      .filter(visible).map(el => ({width: el.getBoundingClientRect().width,
                                 height: el.getBoundingClientRect().height,
                                 fill: getComputedStyle(el).fill, stroke: getComputedStyle(el).stroke})),
    ready: document.readyState, mermaid: typeof window.mermaid};
})()"""

SEARCH = """(() => {
  const output = document.querySelector('.md-search__output');
  if (!output) return {visible: false, links: []};
  let opacity = 1, ancestor = output;
  while (ancestor) {
    const style = getComputedStyle(ancestor);
    if (style.display === 'none' || style.visibility === 'hidden') opacity = 0;
    opacity *= Number(style.opacity);
    ancestor = ancestor.parentElement;
  }
  const background = getComputedStyle(document.querySelector('.md-search-result')).backgroundColor;
  return {visible: opacity >= .99 && output.getBoundingClientRect().height > 0,
    background, links: [...output.querySelectorAll('.md-search-result__link')].map(link => ({
      title: link.textContent.trim(), href: link.href,
      width: link.getBoundingClientRect().width
    }))};
})()"""


def verify(out: Path, root=None, report=None):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("ForgeM")
    themes.apply_theme(app, "dark")
    transient.manager()
    window = HelpCenter(root=root)
    if window.page is None:
        raise AssertionError("Build the documentation and install Qt WebEngine before verification")
    window.resize(1360, 900)
    window.show()
    window.activateWindow()
    if not QTest.qWaitForWindowActive(window, 5000):
        raise AssertionError("The Xvfb window must be active for native shortcut verification")
    if report is None:
        report = {}
    report.update({"pages": [], "checks": {}, "failures": [], "navigations": [], "lost_replies": LOST_REPLIES,
                   "renderer_terminations": []})
    # Live lists: kept in the report even when verification stops with an exception.
    report["blocked"] = window.page.interceptor.blocked
    report["console"] = window.page.console
    window.page.renderProcessTerminated.connect(
        lambda status, code: report["renderer_terminations"].append(
            {"url": window.page.url().toString(), "status": getattr(status, "name", str(status)), "code": code}))

    def check(name, value):
        report["checks"][name] = bool(value)
        if not value:
            report["failures"].append(name)

    def navigate(route, action=None):
        from PySide6.QtWebEngineCore import QWebEngineLoadingInfo

        expected = docs_site.page_path(route, window.root)[0]
        loaded = []
        events = []
        crashes_before = len(report["renderer_terminations"])
        failed_at = []

        def handler(info):
            status = info.status()
            events.append({"url": info.url().toString(), "status": status.name,
                           "error": info.errorString(), "code": info.errorCode(),
                           "domain": info.errorDomain().name, "error_page": info.isErrorPage()})
            if info.url().toLocalFile() == str(expected) and status in (
                    QWebEngineLoadingInfo.LoadSucceededStatus, QWebEngineLoadingInfo.LoadFailedStatus):
                loaded.append(status == QWebEngineLoadingInfo.LoadSucceededStatus)

        def settled():
            # Help reloads the page itself after its renderer crashes (at most twice), so a
            # failed load followed by a crash is waited out; a plain failure is final once
            # no crash has been reported for 2 s.
            if not loaded:
                return False
            if loaded[-1]:
                return True
            if len(report["renderer_terminations"]) > crashes_before:
                return loaded.count(False) >= 3
            if not failed_at:
                failed_at.append(time.monotonic())
            return time.monotonic() - failed_at[0] > 2

        window.page.loadingChanged.connect(handler)
        if action:
            action()
        else:
            window.open_page(route)
        try:
            until(settled, timeout=40)
        except AssertionError as error:
            history = window.view.history()
            details = {"route": route, "url": window.url().toString(),
                       "history_index": history.currentItemIndex(),
                       "history": [item.url().toString() for item in history.items()],
                       "events": events}
            raise AssertionError("Navigation failed: " + json.dumps(details)) from error
        finally:
            window.page.loadingChanged.disconnect(handler)
            report["navigations"].append({
                "route": route, "events": events,
                "recovered_after_renderer_crash": bool(loaded) and loaded[-1] and False in loaded})
        check(f"load:{route}", loaded[-1])
        pause(350)
        # A broken image is also "complete" (with no natural width), so this waits only
        # for decoding to finish under load; the image check below still fails it.
        until(lambda: evaluate(window.page, "Array.from(document.images).every(i => i.complete)"), timeout=10)
        return evaluate(window.page, DOM)

    routes = ("home", "getting-started", "first-project", "install", "workspace", "editor", "find-replace",
              "first-firmware", "first-debug-session", "visualize-variables", "peripheral-registers", "explore-freertos",
              "logic-analyzer", "peripherals", "freertos", "memory-analysis", "appearance", "breakpoints",
              "troubleshooting")
    for theme in ("dark", "light"):
        themes.apply_theme(app, theme)
        window.set_dark(theme == "dark")
        for route in routes:
            data = navigate(route)
            check(f"{theme}:{route}:heading", any(row["visible"] and row["text"] for row in data["headings"]))
            check(f"{theme}:{route}:navigation-icons", bool(data["navigationIcons"]) and
                  all(10 <= icon["width"] <= 32 and 10 <= icon["height"] <= 32
                      and icon["fill"] == "none" and icon["stroke"] != "none"
                      for icon in data["navigationIcons"]))
            check(f"{theme}:{route}:body", any(row["visible"] and row["text"] for row in data["paragraphs"]))
            check(f"{theme}:{route}:lists", all(row["visible"] and row["text"] for row in data["bullets"]))
            check(f"{theme}:{route}:cells", all(row["visible"] and row["text"] for row in data["cells"]))
            check(f"{theme}:{route}:images", all(image["loaded"] for image in data["images"]))
            check(f"{theme}:{route}:scheme", data["scheme"] == ("slate" if theme == "dark" else "default"))
            check(f"{theme}:{route}:no-overflow", not data["overflow"])
            check(f"{theme}:{route}:readable-text", all(
                row["contrast"] >= 4.5 for row in data["headings"] + data["cells"]
                if row["visible"] and row["text"]))
            diagrams = evaluate(window.page, "document.querySelectorAll('article .fm-diagram').length")
            if diagrams:
                until(lambda: evaluate(window.page, "document.querySelectorAll('article .fm-diagram svg').length") == diagrams)
                check(f"{theme}:{route}:diagrams", True)
                data = evaluate(window.page, DOM)
            if route == "install":
                until(lambda: evaluate(window.page, "!!document.querySelector('[data-md-type=\"copy\"]')"))
                expected = evaluate(window.page, "document.querySelector('.highlight code').textContent.trim()")
                app.clipboard().setText("forgem-copy-sentinel")
                location = evaluate(window.page, """(() => {
                  let button=document.querySelector('[data-md-type="copy"]');
                  button.scrollIntoView({block:'center'});
                  let rect=button.getBoundingClientRect(); return [rect.x+rect.width/2, rect.y+rect.height/2];
                })()""")
                surface = window.view.focusProxy() or window.view
                point = QPoint(round(location[0]), round(location[1]))
                QTest.mouseMove(surface, point)
                QTest.mouseClick(surface, Qt.LeftButton, pos=point)
                until(lambda: app.clipboard().text().strip() == expected)
                check(f"{theme}:code-copy", True)
            reader_grab(window).save(str(out / f"{route}-{theme}.png"))
            if route in ("first-project", "install", "troubleshooting"):
                selector = {"first-project": ".fm-diagram", "install": ".tabbed-set",
                            "troubleshooting": "table"}[route]
                evaluate(window.page, f"(() => {{document.querySelector('{selector}').scrollIntoView({{block:'center'}}); return true;}})()")
                pause(150)
                reader_grab(window).save(str(out / f"{route}-detail-{theme}.png"))
            report["pages"].append({"route": route, "theme": theme, **data})

        navigate("home")
        window.activateWindow()
        window.view.setFocus()
        pause(100)
        QTest.keyClick(window.view.focusProxy() or window.view, Qt.Key_K, Qt.ControlModifier)
        until(lambda: evaluate(window.page, "document.querySelector('[data-md-toggle=search]').checked"))
        evaluate(window.page, """(() => {
          let input=document.querySelector('[data-md-component="search-query"]');
          input.value='sampling';
          input.dispatchEvent(new Event('input',{bubbles:true}));
          input.dispatchEvent(new KeyboardEvent('keyup',{bubbles:true})); return true;
        })()""")
        until(lambda: evaluate(window.page, "document.querySelectorAll('.md-search-result__item').length") > 0)
        check(f"{theme}:offline-search", True)
        # Material fades the results panel in; capture it settled, and prove it is opaque.
        opaque = "getComputedStyle(document.querySelector('.md-search__output')).opacity === '1'"
        try:
            until(lambda: evaluate(window.page, opaque), timeout=3)
            settled = True
        except AssertionError:
            settled = False
        check(f"{theme}:search-results-opaque", settled)
        pause(150)
        search = evaluate(window.page, SEARCH)
        check(f"{theme}:search-results-visible", search["visible"] and all(
            link["title"] and link["width"] > 0 for link in search["links"]))
        check(f"{theme}:search-results-surface", search["background"] not in
              ("transparent", "rgba(0, 0, 0, 0)"))
        report[f"search-results-{theme}"] = search
        reader_grab(window).save(str(out / f"search-{theme}.png"))
        expected_link = evaluate(window.page, """(() => {
          let link=document.querySelector('.md-search-result__link'); return link.href;
        })()""")
        evaluate(window.page, """(() => {
          document.querySelector('.md-search-result__link').click(); return true;
        })()""")
        until(lambda: window.url().toLocalFile() == QUrl(expected_link).toLocalFile())
        check(f"{theme}:search-navigation", window.url().toLocalFile() == QUrl(expected_link).toLocalFile())
        report[f"search-destination-{theme}"] = expected_link
        navigate("logic-analyzer")
        window.find.setText("samples")
        until(lambda: window.find_matches[1] > 0)
        check(f"{theme}:find-on-page", window.find_matches[1] > 0)
        reader_grab(window).save(str(out / f"find-on-page-{theme}.png"))
        window.find.clear()
        window.set_zoom(1.25)
        check(f"{theme}:zoom", window.view.zoomFactor() == 1.25)
        window.reset_zoom()
        window.resize(760, 740)
        pause(300)
        check(f"{theme}:narrow", not evaluate(window.page, "document.documentElement.scrollWidth > innerWidth"))
        reader_grab(window).save(str(out / f"narrow-{theme}.png"))
        window.resize(1360, 900)

    navigate("first-project")
    navigate("logic-analyzer", window.go_back)
    check("back", window.url().toLocalFile().endswith("logic-analyzer.html"))
    navigate("first-project", window.go_forward)
    check("forward", window.url().toLocalFile().endswith("first-project.html"))
    check("private-profile", window.page.profile().isOffTheRecord())
    evaluate(window.page, "(() => {document.querySelector('a.headerlink').click(); return true;})()")
    until(lambda: bool(window.url().fragment()))
    check("article-anchor", True)
    dispatched = []
    open_url = QDesktopServices.openUrl
    QDesktopServices.openUrl = lambda url: (dispatched.append(url.toString()), True)[1]
    try:
        evaluate(window.page, """(() => {
          let link=document.createElement('a'); link.href='https://example.com/forgem-docs-qa';
          document.body.appendChild(link); link.click(); return true;
        })()""")
        until(lambda: bool(dispatched))
        check("external-link-dispatch", dispatched == ["https://example.com/forgem-docs-qa"])
    finally:
        QDesktopServices.openUrl = open_url
    window.view.setUrl(QUrl.fromLocalFile(str(window.root / "missing-test-page.html")))
    until(lambda: window.url().toLocalFile().endswith("404.html"))
    until(lambda: evaluate(window.page, "!!document.querySelector('article h1')"))
    check("missing-page", "404" in evaluate(window.page, "document.querySelector('article').textContent"))
    reader_grab(window).save(str(out / "missing-page.png"))
    window.focus_site_search()
    evaluate(window.page, """(() => {
      let input=document.querySelector('[data-md-component="search-query"]');
      input.value='compiler'; input.dispatchEvent(new Event('input',{bubbles:true}));
      input.dispatchEvent(new KeyboardEvent('keyup',{bubbles:true})); return true;
    })()""")
    until(lambda: evaluate(window.page, "document.querySelectorAll('.md-search-result__item').length") > 0)
    check("missing-page-search", True)
    navigate("first-project")
    window.set_dark(True)
    until(lambda: evaluate(window.page, "document.body.dataset.mdColorScheme") == "slate")
    window.set_dark(False)
    until(lambda: evaluate(window.page, "document.body.dataset.mdColorScheme") == "default")
    check("live-theme-switch", True)
    check("no-javascript-errors", not any(entry[0] >= 2 for entry in window.page.console))
    requests = []

    class Canary(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"window.forgemNetworkCanary=true;")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Canary)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    evaluate(window.page, f"""(() => {{
      let script=document.createElement('script');
      script.src='http://127.0.0.1:{server.server_port}/canary.js';
      document.body.appendChild(script); return true;
    }})()""")
    pause(600)
    check("blocks-network", not requests and not evaluate(window.page, "!!window.forgemNetworkCanary"))
    server.shutdown()
    server.server_close()
    before = window.url().toString()
    window.view.setUrl(QUrl("file:///etc/passwd"))
    pause(300)
    check("blocks-outside-files", window.url().toString() == before)
    themes.apply_theme(app, "dark")
    window.set_dark(True)
    window.showMaximized()
    pause(400)
    navigate("workspace")
    check("maximized:no-overflow", not evaluate(window.page, "document.documentElement.scrollWidth > innerWidth"))
    reader_grab(window).save(str(out / "maximized-dark.png"))
    window.showNormal()
    window.resize(1360, 900)
    navigate("logic-analyzer")
    evaluate(window.page, "(() => { window.scrollTo(0, 1200); return true; })()")
    pause(300)
    scrolled = evaluate(window.page, "window.scrollY")
    destroyed = []
    window.destroyed.connect(lambda *_args: destroyed.append(True))
    window.close()
    pause(200)
    check("destroyed-on-close", bool(destroyed))
    window = HelpCenter(root=root)
    window.resize(1360, 900)
    window.show()
    report["blocked_after_reopen"] = window.page.interceptor.blocked
    report["console_after_reopen"] = window.page.console
    window.page.renderProcessTerminated.connect(
        lambda status, code: report["renderer_terminations"].append(
            {"url": window.page.url().toString(), "status": getattr(status, "name", str(status)), "code": code}))
    navigate("logic-analyzer")
    try:
        until(lambda: abs(evaluate(window.page, "window.scrollY") - scrolled) < 2, timeout=5)
        restored = scrolled > 0
    except AssertionError:
        restored = False
    check("reading-position-restored", restored)
    # Qt 6.8.2 without GPU compositing left QWebEnginePage.scrollPosition() at 0 while the
    # page was scrolled, so Help remembered the top of the page. Simulate that runtime.
    evaluate(window.page, "(() => { window.scrollTo(0, 900); return true; })()")
    pause(300)
    actual = evaluate(window.page, "window.scrollY")
    window.page.scrollPosition = lambda: QPointF(0, 0)
    offset = window._scroll_offset()
    check("reading-position-ignores-stale-compositor", actual > 0 and abs(offset - actual) < 2)
    window.close()
    pause(200)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    report = {}
    try:
        verify(args.out, args.root, report)
    except Exception as error:
        for widget in QApplication.topLevelWidgets():
            if widget.objectName() == "helpCenter":
                widget.grab().save(str(args.out / "failure.png"))
        report.setdefault("failures", []).append(str(error))
        report["traceback"] = traceback.format_exc()
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"checks": len(report.get("checks", {})), "failures": report["failures"],
                      "lost_replies": len(LOST_REPLIES),
                      "renderer_terminations": report.get("renderer_terminations", [])}))
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
