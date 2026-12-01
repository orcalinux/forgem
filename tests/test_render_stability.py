"""Pre-exposure lifecycle contracts and actual intermediate WebEngine frames."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    from forgem.ui import themes
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


def test_dialog_preparation_is_complete_before_show_or_first_paint(app):
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QVBoxLayout
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    form.addRow("Input", QLineEdit())
    layout.addLayout(form)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    layout.addWidget(buttons)
    events = []

    class Trace(QObject):
        def eventFilter(self, obj, event):
            if event.type() in (QEvent.Show, QEvent.Paint):
                events.append((event.type(), obj.property("_forgem_polished"), form.horizontalSpacing(),
                               buttons.button(QDialogButtonBox.Ok).property("primary")))
            return False

    trace = Trace(dialog)
    dialog.installEventFilter(trace)
    dialog.show()
    app.processEvents()
    assert events and all(prepared and gap > 0 and primary for _, prepared, gap, primary in events)
    geometry = dialog.geometry()
    dialog.hide()
    dialog.show()
    app.processEvents()
    assert dialog.geometry() == geometry
    dialog.close()
    dialog.deleteLater()


def test_about_updates_rows_in_place_without_recreating_the_system_list(app):
    from forgem.ui.about import AboutDialog
    dialog = AboutDialog()
    original = dialog.system.topLevelItem(1)
    dialog.system.setCurrentItem(original)
    key = original.text(0)
    dialog.diagnostics.versions[key] = "Test version"
    dialog.refresh_diagnostics()
    assert dialog.system.topLevelItem(1) is original
    assert dialog.system.currentItem() is original
    assert original.text(1) == "Test version"
    dialog.diagnostics.stop()
    dialog.deleteLater()


@pytest.mark.skipif(sys.platform == "win32", reason="the slow fake tool is a POSIX shell script")
def test_closing_about_never_waits_for_a_slow_version_probe(app, tmp_path):
    import time
    from types import SimpleNamespace
    from forgem.ui.diagnostics import ToolDiagnostics
    slow = tmp_path / "slow-tool"
    slow.write_text("#!/bin/sh\nsleep 10\n")
    slow.chmod(0o755)
    toolchain = SimpleNamespace(gcc=str(slow), gdb="", openocd="", pyocd="", qemu="", renode=str(slow))
    diagnostics = ToolDiagnostics(toolchain)
    emitted = []
    diagnostics.changed.connect(lambda: emitted.append(True))
    app.processEvents()
    started = time.monotonic()
    diagnostics.stop()
    diagnostics.stop()
    assert time.monotonic() - started < 0.1, "closing About must not block the GUI thread"
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        app.processEvents()
    assert emitted == [], "a killed probe must not rewrite a row afterwards"
    assert diagnostics.versions["gcc"] == "Checking…"
    diagnostics.deleteLater()


def test_theme_script_sets_root_and_body_before_domcontentloaded():
    from forgem.ui.help import theme_script
    script = theme_script(Path("/docs"), True)
    assert "DOMContentLoaded" not in script
    assert "MutationObserver" in script and "subtree:true" in script
    assert "backgroundColor" in script and "colorScheme" in script


def test_help_reader_is_uncovered_even_when_a_javascript_reply_never_arrives(app, tmp_path, monkeypatch):
    """Qt WebEngine 6.8 can lose a runJavaScript reply. The paint-ready deadline used to be
    checked only inside that reply, so the previous page's snapshot could cover the reader
    for good. The deadline is now also enforced by a Qt timer."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    from forgem.ui import help as help_module

    class SilentPage:
        def __init__(self):
            self.calls = 0

        def runJavaScript(self, *args):
            self.calls += 1

    monkeypatch.setattr(help_module, "webengine_available", lambda: False)
    monkeypatch.setattr(help_module, "READY_FALLBACK_SECONDS", 0.3)
    center = help_module.HelpCenter(root=tmp_path)
    center.page = SilentPage()
    center.view = QWidget(center)
    center.reading_surface = QWidget(center.view)
    center._sync_controls = lambda: None
    center._reading_ready = True

    center._navigation_started()
    assert not center._reading_ready and not center.reading_surface.isHidden()
    center._navigation_started()
    QTest.qWait(500)
    assert not center._reading_ready, "the cover must stay until the new page has loaded"

    center._loaded(True)
    assert center.page.calls >= 2 and not center._reading_ready
    QTest.qWait(150)
    assert not center._reading_ready, "the page gets its chance to report paint-ready first"
    QTest.qWait(400)
    assert center._reading_ready and center.reading_surface.isHidden()

    center._navigation_started()
    center._loaded(True)
    center._navigation_started()
    QTest.qWait(500)
    assert not center._reading_ready, "a newer navigation cancels the previous deadline"
    center.page = center.view = None
    center.close()


def test_help_loads_the_page_again_after_its_renderer_crashes(app, tmp_path, monkeypatch):
    """Seen on Debian 13 (Qt WebEngine 6.8.2) under load: Chromium's page process crashed
    and the reader stayed blank. Help now loads the page again, at most twice in a row."""
    web = pytest.importorskip("PySide6.QtWebEngineCore")
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QWidget
    from forgem.ui import help as help_module

    class View(QWidget):
        loads = []

        def url(self):
            return QUrl("file:///docs/user-guide/find-replace.html")

        def load(self, url):
            self.loads.append(url.toString())

    status = web.QWebEnginePage.RenderProcessTerminationStatus
    monkeypatch.setattr(help_module, "webengine_available", lambda: False)
    center = help_module.HelpCenter(root=tmp_path)
    center.view = View(center)
    for _ in range(3):
        center._renderer_ended(status.CrashedTerminationStatus, 5)
        app.processEvents()
    assert center.view.loads == ["file:///docs/user-guide/find-replace.html"] * 2

    center.page = type("Page", (), {"runJavaScript": lambda *args: None})()
    center.reading_surface = QWidget(center.view)
    center._sync_controls = lambda: None
    center._loaded(True)
    center._renderer_ended(status.AbnormalTerminationStatus, 9)
    center._renderer_ended(status.NormalTerminationStatus, 0)
    app.processEvents()
    assert len(center.view.loads) == 3, "a successful load allows recovery again; a normal exit never reloads"
    center.page = center.view = None
    center.close()


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_real_opening_and_navigation_frames(tmp_path, theme):
    if not shutil.which("xvfb-run"):
        pytest.skip("Xvfb is required for native intermediate-frame verification")
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    if not (ROOT / "documentation-site" / "index.html").exists():
        pytest.skip("Build the bundled documentation before rendering it")
    run = subprocess.run(
        ["xvfb-run", "-a", "-s", "-screen 0 1600x1050x24", sys.executable,
         "scripts/verify_render_stability.py", "--theme", theme, "--out", str(tmp_path)],
        cwd=ROOT, env={**os.environ, "QT_QPA_PLATFORM": "xcb"},
        capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stdout + run.stderr
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["sample_count"] > 100
    assert report["failures"] == []
    expected = "#15161b" if theme == "dark" else "#ffffff"
    assert report["page_background"] == expected
    for name, frames in report["scenes"].items():
        assert frames, name
        sizes = {tuple(frame["geometry"][2:]) for frame in frames}
        assert len(sizes) == 1, (name, sizes)
