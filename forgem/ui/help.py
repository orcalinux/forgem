"""ForgeM Help Center: the bundled documentation site in a sandboxed web view.

The documentation is a static site generated at build time (MkDocs + Material, see
``docs/development/documentation.md``) and shipped with the application. This window
shows it with Qt WebEngine, which is imported only when Help is first opened.

Security model (trusted, local, read-only content):

* A private, off-the-record profile: no disk cache, cookies or persistent storage.
* A request interceptor allows ``file:`` URLs inside the site folder and ``data:``,
  ``blob:`` and ``about:`` only. Every network request is blocked, so the site cannot
  load anything remote, even by mistake.
* Links to web pages (``http``, ``https``, ``mailto``) open in the system browser.
* No QWebChannel or other bridge: page scripts cannot reach Python or Qt objects.
* Plugins, window opening, WebGL, screen capture and clipboard reads are disabled;
  permission requests (camera, location, notifications...) are denied.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QEventLoop, QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QGuiApplication, QKeySequence, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

from forgem import docs_site
from forgem.ui.design import SIZE, SPACE
from forgem.ui.icons import icon

#: Zoom steps offered by the toolbar, the keyboard and Ctrl+wheel.
ZOOM_STEPS = (0.5, 0.67, 0.75, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5)
READY_FALLBACK_SECONDS = 2.0     # after loadFinished, show the page even if it never reports paint-ready
EXTERNAL_SCHEMES = ("http", "https", "mailto")
INTERNAL_SCHEMES = ("data", "blob", "about")

#: Stable Help routes, kept under the historical name for callers and tests.
TOPICS = dict(docs_site.ROUTES)


def webengine_available() -> bool:
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
    except ImportError:
        return False
    return True


def allowed_url(url: QUrl, root: Path) -> bool:
    """True if the web view may load ``url``: local site files and inline data only."""
    scheme = url.scheme().lower()
    if scheme in INTERNAL_SCHEMES:
        return True
    if scheme != "file":
        return False
    return docs_site.contains(root, Path(url.toLocalFile()))


def theme_script(root: Path, dark: bool) -> str:
    """JavaScript run before each page: select Material's palette and mark the page as
    embedded (the IDE owns the theme, so the page's own toggle is hidden)."""
    palette = {"index": 0 if dark else 1,
               "color": {"media": "(prefers-color-scheme: dark)" if dark else "(prefers-color-scheme: light)",
                         "scheme": "slate" if dark else "default", "primary": "custom", "accent": "custom"}}
    root_url = QUrl.fromLocalFile(str(root) + "/").toString(QUrl.FullyEncoded)
    return ("(function(){"
            f"var root=new URL({json.dumps(root_url)});"
            f"try{{localStorage.setItem(root.pathname+'.__palette',{json.dumps(json.dumps(palette))});}}catch(e){{}}"
            f"var scheme={json.dumps(palette['color']['scheme'])};"
            f"var background={json.dumps(documentation_background(dark))};"
            f"var mode={json.dumps('dark' if dark else 'light')};"
            "function apply(){var d=document.documentElement;if(d){d.classList.add('fm-embedded');"
            "d.style.backgroundColor=background;d.style.colorScheme=mode;}"
            "if(document.body){document.body.setAttribute('data-md-color-scheme',scheme);return true;}return false;}"
            "if(!apply()){new MutationObserver(function(m,o){if(apply())o.disconnect();})"
            ".observe(document,{childList:true,subtree:true});}"
            "})();")


def documentation_background(dark: bool) -> str:
    from forgem.ui.themes import THEMES
    return THEMES["dark"].p.panel if dark else THEMES["light"].p.editor


class _ReadingSurface(QWidget):
    """An initial reading state, or the last painted page while a new one loads."""

    def __init__(self, parent):
        super().__init__(parent)
        self.snapshot = QPixmap()
        self.setAccessibleName("Loading ForgeM documentation")
        self.setAutoFillBackground(True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if not self.snapshot.isNull():
            painter.drawPixmap(0, 0, self.snapshot)
        else:
            from forgem.ui import themes
            painter.setPen(QColor(themes.current().text))
            painter.drawText(self.rect().adjusted(24, -24, -24, -24), Qt.AlignCenter, "ForgeM Documentation")
            painter.setPen(QColor(themes.current().dim_text))
            painter.drawText(self.rect().adjusted(24, 24, -24, 24), Qt.AlignCenter, "Opening the offline guide…")


def _is_dark() -> bool:
    try:
        from forgem.ui import themes
        return bool(themes.current().dark)
    except Exception:  # noqa: BLE001 - no theme applied yet (tests, early start)
        return QApplication.palette().window().color().lightness() < 128


class _MissingSite(QWidget):
    """Shown when the documentation has not been built or WebEngine is unavailable."""

    def __init__(self, title: str, text: str, action: str = "", handler=None, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("helpMissing")
        badge = QLabel()
        badge.setPixmap(icon("help").pixmap(QSize(40, 40), self.devicePixelRatioF()))
        badge.setAlignment(Qt.AlignCenter)
        heading = QLabel(title)
        heading.setProperty("role", "title")
        heading.setAlignment(Qt.AlignCenter)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignCenter)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.setProperty("role", "secondary")
        body.setMaximumWidth(460)
        self.title = heading
        self.text = body
        self.button = None
        column = QVBoxLayout(self)
        column.addStretch(1)
        column.addWidget(badge)
        column.addSpacing(SPACE["md"])
        column.addWidget(heading)
        column.addSpacing(SPACE["sm"])
        column.addWidget(body, 0, Qt.AlignHCenter)
        if action and handler is not None:
            self.button = QPushButton(action)
            self.button.clicked.connect(handler)
            column.addSpacing(SPACE["lg"])
            column.addWidget(self.button, 0, Qt.AlignHCenter)
        column.addStretch(2)


class HelpCenter(QWidget):
    """The ForgeM Help window. Create it lazily: it starts Qt WebEngine."""

    #: Emitted with the page URL after each navigation.
    pageChanged = Signal(QUrl)

    def __init__(self, parent=None, root: Path | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.Window, True)
        self.setObjectName("helpCenter")
        self.setWindowTitle("ForgeM Help")
        self.resize(self._initial_size())
        self.root = root if root is not None else docs_site.site_root()
        self.view = None
        self.page = None
        self.current_route = ""
        self._dark = _is_dark()
        self._zoom = 1.0
        self.find_matches = (0, 0)
        self._restore = None
        self._navigation_generation = 0
        self._reading_ready = False
        self._ready_deadline = float("inf")
        self._ready_poll = QTimer(self)
        self._ready_poll.setSingleShot(True)
        self._ready_poll.setInterval(16)
        self._ready_poll.timeout.connect(lambda: self._reveal_when_ready(self._navigation_generation))
        # The deadline is also enforced from Qt: a runJavaScript reply that never arrives
        # (seen with Qt WebEngine 6.8 under load) must not leave the cover up for good.
        self._ready_fallback = QTimer(self)
        self._ready_fallback.setSingleShot(True)
        self._ready_fallback.timeout.connect(self._reveal_at_deadline)
        self._renderer_reloads = 0
        self._find_timer = QTimer(self)
        self._find_timer.setSingleShot(True)
        self._find_timer.timeout.connect(lambda: self.find_next(restart=True))

        self._build_toolbar()
        self.stack = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.bar)
        layout.addWidget(self.stack, 1)

        self.missing = None
        if self.root is None:
            self.missing = _MissingSite(
                "The documentation has not been built",
                "Installed ForgeM packages include it. In a source checkout, build it once with "
                "scripts/build-docs.sh (the first build downloads its tools), then open Help again.")
            self.stack.addWidget(self.missing)
        elif not webengine_available():
            self.missing = _MissingSite(
                "Help needs Qt WebEngine",
                "This PySide6 installation has no QtWebEngine module, so the installed documentation "
                "opens in your web browser instead. On Debian and Ubuntu install "
                "python3-pyside6.qtwebenginewidgets to read it inside ForgeM.",
                "Open documentation in browser", self.open_externally)
            self.stack.addWidget(self.missing)
        else:
            self._create_view()
        self._sync_controls()

    # ------------------------------------------------------------------ construction
    def _initial_size(self) -> QSize:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QSize(1180, 800)
        area = screen.availableGeometry()
        return QSize(min(1280, int(area.width() * 0.82)), min(860, int(area.height() * 0.86)))

    def _action(self, text: str, handler, shortcut=None, name: str = "") -> QAction:
        action = QAction(icon(name), text, self) if name else QAction(text, self)
        if shortcut is not None:
            sequence = shortcut if isinstance(shortcut, QKeySequence) else QKeySequence(shortcut)
            action.setShortcut(sequence)
            action.setShortcutContext(Qt.WindowShortcut)
            keys = sequence.toString(QKeySequence.NativeText)
            if keys:
                action.setToolTip(f"{text} ({keys})")
        action.triggered.connect(lambda _checked=False: handler())
        self.addAction(action)
        return action

    def _tool(self, name: str, text: str, handler, shortcut=None) -> QToolButton:
        button = QToolButton()
        button.setDefaultAction(self._action(text, handler, shortcut, name))
        button.setAutoRaise(True)
        button.setIconSize(QSize(SIZE["toolbar_icon"], SIZE["toolbar_icon"]))
        button.setAccessibleName(text)
        return button

    def _build_toolbar(self) -> None:
        self.bar = QWidget()
        self.bar.setObjectName("helpToolbar")
        self.bar.setAttribute(Qt.WA_StyledBackground, True)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(SPACE["md"], SPACE["sm"], SPACE["md"], SPACE["sm"])
        row.setSpacing(SPACE["xs"])
        self.back = self._tool("back", "Back", self.go_back, QKeySequence(QKeySequence.Back))
        self.forward = self._tool("forward", "Forward", self.go_forward, QKeySequence(QKeySequence.Forward))
        self.home = self._tool("home", "Documentation home", lambda: self.open_page("home"), "Alt+Home")
        self.search_docs = self._tool("find", "Search documentation", self.focus_site_search, "Ctrl+K")
        for button in (self.back, self.forward, self.home):
            row.addWidget(button)
        row.addSpacing(SPACE["sm"])
        row.addWidget(self.search_docs)
        row.addStretch(1)

        self.find_result = QLabel()
        self.find_result.setProperty("role", "secondary")
        self.find_result.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        self.find_result.setMinimumWidth(self.find_result.fontMetrics().horizontalAdvance("No matches") + SPACE["sm"])
        self.find = QLineEdit()
        self.find.setObjectName("helpFind")
        self.find.setPlaceholderText("Find on this page")
        self.find.setClearButtonEnabled(True)
        self.find.setAccessibleName("Find on this page")
        self.find.setMinimumWidth(200)
        self.find.setMaximumWidth(280)
        self.find.textChanged.connect(lambda _text: self.find_next(restart=True))
        self.find.returnPressed.connect(self.find_next)
        self._action("Find on page", self.focus_find, QKeySequence(QKeySequence.Find))
        self.find_prev_button = self._tool("find_prev", "Previous match", self.find_previous, "Shift+F3")
        self.find_next_button = self._tool("find_next", "Next match", self.find_next, "F3")
        row.addWidget(self.find_result)
        row.addWidget(self.find)
        row.addWidget(self.find_prev_button)
        row.addWidget(self.find_next_button)
        row.addSpacing(SPACE["md"])

        self.zoom_out = self._tool("zoom_out", "Zoom out", lambda: self.step_zoom(-1),
                                   QKeySequence(QKeySequence.ZoomOut))
        self.zoom_label = QToolButton()
        self.zoom_label.setAutoRaise(True)
        self.zoom_label.setToolTip("Reset zoom (Ctrl+0)")
        self.zoom_label.setAccessibleName("Reset zoom")
        self.zoom_label.setMinimumWidth(self.zoom_label.fontMetrics().horizontalAdvance("250%") + SPACE["lg"])
        self.zoom_label.clicked.connect(self.reset_zoom)
        self._action("Reset zoom", self.reset_zoom, "Ctrl+0")
        self._action("Zoom in", lambda: self.step_zoom(1), "Ctrl+=")
        self.zoom_in = self._tool("zoom_in", "Zoom in", lambda: self.step_zoom(1), QKeySequence(QKeySequence.ZoomIn))
        self.browser = self._tool("external", "Open in system browser", self.open_externally)
        for widget in (self.zoom_out, self.zoom_label, self.zoom_in):
            row.addWidget(widget)
        row.addSpacing(SPACE["sm"])
        row.addWidget(self.browser)
        self._action("Clear find", self._escape, Qt.Key_Escape)

    def _create_view(self) -> None:
        """Register Quick wrapper types before application filters see renderer events."""
        import PySide6.QtQuick
        import PySide6.QtQuickWidgets
        from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.view = QWebEngineView(self)
        self.view.setObjectName("helpView")
        self.page = _make_docs_page(self.root, self.view)
        self.page.setBackgroundColor(QColor(documentation_background(self._dark)))
        self.view.setPage(self.page)
        self.reading_surface = _ReadingSurface(self.view)
        self._set_render_background()
        settings = self.page.settings()
        attribute = QWebEngineSettings.WebAttribute
        for name, value in (("JavascriptEnabled", True), ("LocalStorageEnabled", True),
                            ("LocalContentCanAccessFileUrls", True), ("LocalContentCanAccessRemoteUrls", False),
                            ("PluginsEnabled", False), ("JavascriptCanOpenWindows", False),
                            ("JavascriptCanAccessClipboard", True), ("JavascriptCanPaste", False),
                            ("AllowRunningInsecureContent", False), ("AllowGeolocationOnInsecureOrigins", False),
                            ("WebGLEnabled", False), ("ScreenCaptureEnabled", False), ("PdfViewerEnabled", False),
                            ("DnsPrefetchEnabled", False), ("NavigateOnDropEnabled", False),
                            ("ErrorPageEnabled", True)):
            if hasattr(attribute, name):
                settings.setAttribute(getattr(attribute, name), value)
        self.script = QWebEngineScript()
        self.script.setName("forgem-theme")
        self.script.setInjectionPoint(QWebEngineScript.DocumentCreation)
        self.script.setWorldId(QWebEngineScript.MainWorld)
        self.script.setRunsOnSubFrames(False)
        self._install_theme_script()
        self.view.urlChanged.connect(self._url_changed)
        self.view.titleChanged.connect(self._title_changed)
        self.view.loadFinished.connect(self._loaded)
        self.view.loadStarted.connect(self._navigation_started)
        self.page.renderProcessTerminated.connect(self._renderer_ended)
        self.page.findTextFinished.connect(self._find_finished)
        self.view.installEventFilter(self)
        self.stack.addWidget(self.view)

    def _loaded(self, ok: bool) -> None:
        if ok:
            self._renderer_reloads = 0
        for child in self.view.findChildren(QWidget):
            child.installEventFilter(self)
        restore, self._restore = self._restore, None
        if restore and restore[1] > 0 and self.view.url().path() == restore[0] and not self.view.url().hasFragment():
            self.page.runJavaScript(RESTORE_SCRIPT % int(restore[1]), self._application_world())
        self._sync_controls()

        generation = self._navigation_generation
        self._ready_deadline = time.monotonic() + READY_FALLBACK_SECONDS
        self._ready_fallback.start(round(READY_FALLBACK_SECONDS * 1000))
        self.page.runJavaScript(
            "window.__forgemPaintReady=false;"
            "Promise.resolve(document.fonts ? document.fonts.ready : null).then(function(){"
            "requestAnimationFrame(function(){requestAnimationFrame(function(){window.__forgemPaintReady=true;});});});")
        self._reveal_when_ready(generation)

    def _set_render_background(self) -> None:
        background = QColor(documentation_background(self._dark))
        self.page.setBackgroundColor(background)
        for widget in (self.view, self.reading_surface):
            palette = widget.palette()
            palette.setColor(QPalette.Base, background)
            palette.setColor(QPalette.Window, background)
            widget.setPalette(palette)

    def _navigation_started(self) -> None:
        self._navigation_generation += 1
        self._ready_deadline = float("inf")
        self._ready_poll.stop()
        self._ready_fallback.stop()
        self.reading_surface.setGeometry(self.view.rect())
        if self._reading_ready and not self.reading_surface.isVisible():
            self.reading_surface.snapshot = self.view.grab()
        self._reading_ready = False
        self.reading_surface.show()
        self.reading_surface.raise_()

    def _reveal_when_ready(self, generation: int) -> None:
        if generation != self._navigation_generation:
            return

        def checked(ready):
            from shiboken6 import isValid
            if not isValid(self) or generation != self._navigation_generation:
                return
            if ready or time.monotonic() >= self._ready_deadline:
                # Past the deadline (failed load, error page without scripts) the page is
                # shown as it is: the cover must never hide the reader indefinitely.
                self._reveal_reader()
            elif self.isVisible():
                self._ready_poll.start()

        self.page.runJavaScript("window.__forgemPaintReady === true", checked)

    def _reveal_reader(self) -> None:
        self._ready_poll.stop()
        self._ready_fallback.stop()
        self._reading_ready = True
        self.reading_surface.hide()
        self.reading_surface.snapshot = QPixmap()

    def _reveal_at_deadline(self) -> None:
        if not self._reading_ready:
            self._reveal_reader()

    def _renderer_ended(self, status, _exit_code: int) -> None:
        """Chromium's page process can crash (seen with Qt WebEngine 6.8 on Debian 13 under
        heavy load); the reader would stay blank. Load the page again, which starts a new
        process. Two attempts in a row at most, so a page that always crashes cannot loop."""
        from PySide6.QtWebEngineCore import QWebEnginePage
        url = self.view.url()
        if (status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus
                or url.isEmpty() or self._renderer_reloads >= 2):
            return
        self._renderer_reloads += 1

        def load_again():
            from shiboken6 import isValid
            if isValid(self) and self.view is not None:
                self.view.load(url)
        QTimer.singleShot(0, load_again)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.page is not None and not self._reading_ready:
            self._ready_poll.start()

    def hideEvent(self, event) -> None:
        self._ready_poll.stop()
        super().hideEvent(event)

    @staticmethod
    def _application_world() -> int:
        from PySide6.QtWebEngineCore import QWebEngineScript
        world = QWebEngineScript.ApplicationWorld
        return int(getattr(world, "value", world))

    def remember_reading_position(self) -> None:
        """Keep this page's scroll offset for the rest of the session (see :func:`open_page`)."""
        if self.view is not None and self.page is not None and not self.view.url().isEmpty():
            _READING[self.view.url().path()] = self._scroll_offset()

    def _scroll_offset(self) -> float:
        """The page's vertical scroll offset, read from the page itself.

        ``QWebEnginePage.scrollPosition()`` is fed by compositor frames and can stay at 0
        on some runtimes (seen on Qt 6.8.2 without GPU acceleration) while the page is
        scrolled, so the document is asked first, in the isolated application world, with
        a short bounded wait. ``scrollPosition()`` remains the fallback."""
        answer: list = []
        loop = QEventLoop()

        def done(value) -> None:
            answer.append(value)
            loop.quit()

        self.page.runJavaScript("window.scrollY", self._application_world(), done)
        if not answer:
            QTimer.singleShot(250, loop.quit)
            loop.exec(QEventLoop.ExcludeUserInputEvents)
        if answer and isinstance(answer[0], (int, float)):
            return float(answer[0])
        return float(self.page.scrollPosition().y())

    def _install_theme_script(self) -> None:
        scripts = self.page.scripts()
        for old in scripts.find("forgem-theme"):
            scripts.remove(old)
        self.script.setSourceCode(theme_script(self.root, self._dark))
        scripts.insert(self.script)

    # ------------------------------------------------------------------ navigation
    def open_page(self, route: str = "home") -> None:
        """Open a stable Help route (see :data:`forgem.docs_site.ROUTES`)."""
        self.current_route = route if route in docs_site.ROUTES else "home"
        if self.view is None:
            return
        path, anchor = docs_site.page_path(self.current_route, self.root)
        url = QUrl.fromLocalFile(str(path))
        if anchor:
            url.setFragment(anchor)
        if self.view.url() == url and self._reading_ready:
            return
        self._restore = None if anchor else (url.path(), _READING.get(url.path(), 0.0))
        self.view.setUrl(url)

    def url(self) -> QUrl:
        if self.view is not None and not self.view.url().isEmpty():
            return self.view.url()
        location = docs_site.page_path(self.current_route or "home", self.root)
        return QUrl.fromLocalFile(str(location[0])) if location else QUrl()

    def go_back(self) -> None:
        if self.view is not None:
            self.view.back()

    def go_forward(self) -> None:
        if self.view is not None:
            self.view.forward()

    def open_externally(self) -> None:
        url = self.url()
        if url.isValid() and not url.isEmpty():
            QDesktopServices.openUrl(url)

    def focus_site_search(self) -> None:
        if self.view is not None:
            self.view.setFocus(Qt.ShortcutFocusReason)
            self.page.runJavaScript("window.forgemOpenSearch && window.forgemOpenSearch()")

    def _url_changed(self, url: QUrl) -> None:
        self._sync_controls()
        if self.find.text():
            self._find_timer.start(250)
        self.pageChanged.emit(url)

    def _title_changed(self, title: str) -> None:
        title = title.removesuffix(" - ForgeM Documentation").strip()
        self.setWindowTitle(f"{title} — ForgeM Help" if title and title != "ForgeM Documentation" else "ForgeM Help")

    # ------------------------------------------------------------------ find on page
    def focus_find(self) -> None:
        self.find.setFocus(Qt.ShortcutFocusReason)
        self.find.selectAll()

    def find_next(self, restart: bool = False) -> None:
        self._find(backward=False, restart=restart)

    def find_previous(self) -> None:
        self._find(backward=True)

    def _find(self, backward: bool, restart: bool = False) -> None:
        if self.page is None:
            return
        from PySide6.QtWebEngineCore import QWebEnginePage
        text = self.find.text()
        if not text:
            self.page.findText("")
            self.find_matches = (0, 0)
            self.find_result.clear()
            return
        if restart:
            self.page.findText("")
        flags = QWebEnginePage.FindFlag.FindBackward if backward else QWebEnginePage.FindFlag(0)
        self.page.findText(text, flags)

    def _find_finished(self, result) -> None:
        total, active = result.numberOfMatches(), result.activeMatch()
        self.find_matches = (active, total)
        self.find_result.setText((f"{active} / {total}" if total else "No matches") if self.find.text() else "")

    def _escape(self) -> None:
        if self.find.hasFocus() and self.find.text():
            self.find.clear()
        elif self.view is not None:
            self.view.setFocus()

    # ------------------------------------------------------------------ zoom and theme
    def step_zoom(self, direction: int) -> None:
        if direction > 0:
            larger = [step for step in ZOOM_STEPS if step > self._zoom + 1e-6]
            if larger:
                self.set_zoom(larger[0])
        else:
            smaller = [step for step in ZOOM_STEPS if step < self._zoom - 1e-6]
            if smaller:
                self.set_zoom(smaller[-1])

    def reset_zoom(self) -> None:
        self.set_zoom(1.0)

    def set_zoom(self, factor: float) -> None:
        self._zoom = max(ZOOM_STEPS[0], min(ZOOM_STEPS[-1], factor))
        if self.view is not None:
            self.view.setZoomFactor(self._zoom)
        self._sync_controls()

    def zoom_factor(self) -> float:
        return self._zoom

    def is_dark(self) -> bool:
        return self._dark

    def set_dark(self, dark: bool) -> None:
        """Follow the IDE theme: the current page switches at once, later pages too."""
        if dark == self._dark:
            return
        self._dark = dark
        if self.page is not None:
            self._set_render_background()
            self.reading_surface.snapshot = QPixmap()
            self.reading_surface.update()
            self._install_theme_script()
            self.page.runJavaScript(self.script.sourceCode())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Chromium draws into a child widget of the view; watch it for Ctrl+wheel once it is
        # fully built (ChildAdded arrives while the child is still being constructed).
        if event.type() == QEvent.Resize and watched is self.view:
            self.reading_surface.setGeometry(self.view.rect())
        if event.type() == QEvent.ChildPolished and watched is self.view:
            child = event.child()
            if child is not None and child.isWidgetType():
                child.installEventFilter(self)
        if event.type() == QEvent.Wheel and event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                self.step_zoom(1 if delta > 0 else -1)
            return True
        return super().eventFilter(watched, event)

    def _sync_controls(self) -> None:
        has_view = self.view is not None
        history = self.view.history() if has_view else None
        self.back.defaultAction().setEnabled(bool(history and history.canGoBack()))
        self.forward.defaultAction().setEnabled(bool(history and history.canGoForward()))
        for button in (self.home, self.search_docs, self.find_prev_button, self.find_next_button,
                       self.zoom_in, self.zoom_out):
            button.defaultAction().setEnabled(has_view)
        self.find.setEnabled(has_view)
        self.zoom_label.setEnabled(has_view)
        self.zoom_label.setText(f"{round(self._zoom * 100)}%")
        self.browser.defaultAction().setEnabled(self.root is not None)

    def closeEvent(self, event) -> None:
        # Closing frees the web renderer process; Help reopens quickly from local files,
        # at the same reading position when the same page is opened again.
        self.remember_reading_position()
        self._navigation_generation += 1
        self._ready_poll.stop()
        self._ready_fallback.stop()
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        super().closeEvent(event)

    # ------------------------------------------------------------------ modality
    def follow_modal(self, home: QWidget | None) -> None:
        """Keep Help usable while a modal dialog is open.

        Qt blocks input to every window except the modal dialog and its own child windows,
        so Help opened from a dialog's Help button would be visible but unusable. Help is
        lent to the dialog while it runs and returned to ``home`` when the dialog finishes,
        keeping its geometry, page and visibility."""
        modal = QApplication.activeModalWidget()
        if modal is None or modal is self or self.isAncestorOf(modal):
            return
        if self.parentWidget() is modal:
            return
        self._reparent(modal)
        finished = getattr(modal, "finished", None)
        if finished is None:
            return

        def give_back(*_args) -> None:
            from shiboken6 import isValid
            try:
                finished.disconnect(give_back)
            except (RuntimeError, TypeError):
                pass
            if not isValid(self) or self.parentWidget() is not modal:
                return
            outer = QApplication.activeModalWidget()
            target = outer if outer is not None and outer is not modal else home
            if target is not None and not isValid(target):
                target = None
            self._reparent(target)

        finished.connect(give_back)

    def _reparent(self, parent: QWidget | None) -> None:
        geometry = self.geometry()
        visible = self.isVisible()
        self.setParent(parent, self.windowFlags() | Qt.Window)
        self.setGeometry(geometry)
        if visible:
            self.show()


#: Session-only reading positions: page file path -> vertical scroll offset in CSS pixels.
_READING: dict[str, float] = {}

# Scroll back to a remembered offset once the document is tall enough to hold it (images
# and diagrams can lay out after ``loadFinished``). Gives up after 3 s and never fights a
# reader who has already started scrolling.
RESTORE_SCRIPT = """(function (target) {
  var started = Date.now(), moved = false;
  function stop() { moved = true; }
  addEventListener('wheel', stop, {once: true, passive: true});
  addEventListener('keydown', stop, {once: true});
  addEventListener('pointerdown', stop, {once: true});
  (function step() {
    if (moved) return;
    var room = document.documentElement.scrollHeight - innerHeight;
    if (room >= target || Date.now() - started > 3000) {
      window.scrollTo(0, Math.min(target, Math.max(room, 0)));
      return;
    }
    setTimeout(step, 50);
  })();
})(%d)"""

_PAGE_CLASS = None


def _make_docs_page(root: Path, parent):
    """A QWebEnginePage restricted to the documentation folder (classes built lazily so
    importing this module never loads Qt WebEngine)."""
    global _PAGE_CLASS
    if _PAGE_CLASS is None:
        _PAGE_CLASS = _define_page_class()
    return _PAGE_CLASS(root, parent)


def _define_page_class():
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor

    class DocsInterceptor(QWebEngineUrlRequestInterceptor):
        """Runs on WebEngine's IO thread: pure checks only, no widgets."""

        def __init__(self, root: Path, parent=None) -> None:
            super().__init__(parent)
            self.root = root
            self.blocked: list[str] = []

        def interceptRequest(self, info) -> None:
            url = info.requestUrl()
            if not allowed_url(url, self.root):
                self.blocked.append(url.toString())
                info.block(True)

    class ExternalLinkPage(QWebEnginePage):
        """Receives links that ask for a new window and hands them to the system browser."""

        def acceptNavigationRequest(self, url, _type, _main) -> bool:
            if url.scheme().lower() in EXTERNAL_SCHEMES:
                QDesktopServices.openUrl(url)
            self.deleteLater()
            return False

    class DocsPage(QWebEnginePage):
        def __init__(self, root: Path, parent=None) -> None:
            profile = QWebEngineProfile()  # no storage name: off the record
            profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
            profile.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
            profile.setSpellCheckEnabled(False)
            profile.downloadRequested.connect(lambda download: download.cancel())
            interceptor = DocsInterceptor(root, profile)
            profile.setUrlRequestInterceptor(interceptor)
            super().__init__(profile, parent)
            # A profile must outlive its pages: as the page's child it is destroyed only
            # after the page itself has been torn down.
            profile.setParent(self)
            self.root = root
            self.interceptor = interceptor
            self.opened_externally: list[str] = []
            self.console: list[tuple[int, str, str, int]] = []
            if hasattr(self, "permissionRequested"):
                self.permissionRequested.connect(lambda permission: permission.deny())
            elif hasattr(self, "featurePermissionRequested"):
                self.featurePermissionRequested.connect(
                    lambda origin, feature: self.setFeaturePermission(
                        origin, feature, QWebEnginePage.PermissionDeniedByUser))

        def acceptNavigationRequest(self, url, nav_type, is_main_frame) -> bool:
            if url.scheme().lower() in EXTERNAL_SCHEMES:
                if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                    self.opened_externally.append(url.toString())
                    QDesktopServices.openUrl(url)
                return False
            if is_main_frame and url.scheme() in ("data", "blob"):
                return False
            if is_main_frame and url.isLocalFile() and allowed_url(url, self.root):
                if not Path(url.toLocalFile()).is_file():
                    missing = self.root / "404.html"
                    if missing.is_file():
                        QTimer.singleShot(0, lambda: self.setUrl(QUrl.fromLocalFile(str(missing))))
                    return False
            return allowed_url(url, self.root)

        def chooseFiles(self, mode, old_files, accepted_mime_types):
            return []

        def createWindow(self, _type):
            return ExternalLinkPage(self.profile(), self)

        def javaScriptConsoleMessage(self, level, message, line, source) -> None:
            self.console.append((getattr(level, "value", level), message, source, line))

    return DocsPage


def open_help(route: str = "getting-started", parent: QWidget | None = None):
    """Open Help at ``route`` from any widget: the main window's Help Center if there is
    one, otherwise a standalone Help window."""
    owner = parent.window() if parent is not None else None
    while owner is not None and not hasattr(owner, "show_help") and owner.parentWidget() is not None:
        owner = owner.parentWidget().window()
    if owner is not None and hasattr(owner, "show_help"):
        owner.show_help(route)
        return owner.help_window
    window = HelpCenter(owner)
    window.follow_modal(owner)
    window.open_page(route)
    window.show()
    window.raise_()
    window.activateWindow()
    return window
