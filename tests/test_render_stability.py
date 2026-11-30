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
