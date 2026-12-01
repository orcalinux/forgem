"""Capture native X11 frames during real window opening and Help navigation.

Run under xvfb-run; reports actual sampled frames, not an assertion about frames
between samples or desktop compositors unavailable in the test environment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp(prefix="forgem-render-qa-")

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject, QTimer, Qt, QUrl
QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication, QDockWidget, QWidget

from forgem.core.settings import Settings
from forgem.ui import themes
from forgem.ui.about import AboutDialog
from forgem.ui.dialogs import NewProjectDialog, PackManagerDialog, ProjectOptionsDialog, SettingsDialog
from forgem.ui.help import HelpCenter


def pause(milliseconds):
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


EVENTS = None


class Events(QObject):
    """Window lifecycle recorder, installed on each captured window.

    Never install it on the application: a Python application-wide filter makes PySide6
    wrap QtQuick internals (Help's WebEngine), which crashed PySide6 6.11."""

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def eventFilter(self, obj, event):
        if isinstance(obj, QWidget) and obj.isWindow() and event.type() in (
                QEvent.Show, QEvent.Hide, QEvent.Resize, QEvent.Polish, QEvent.Paint):
            self.rows.append({"time": time.monotonic(), "window": obj.objectName() or type(obj).__name__,
                              "event": event.type().name,
                              "geometry": obj.geometry().getRect(),
                              "prepared": bool(obj.property("_forgem_polished"))})
            if event.type() == QEvent.Paint:
                obj.setProperty("_qa_painted", True)
        return False


def capture(app, widget, action, out, duration=1300, ready=None):
    out.mkdir(parents=True, exist_ok=True)
    samples = []
    started = time.monotonic()
    timer = QTimer()
    timer.setInterval(16)
    previous = ""
    if EVENTS is not None:
        widget.installEventFilter(EVENTS)

    def frame():
        nonlocal previous
        if not widget.isVisible():
            return
        pixmap = widget.screen().grabWindow(int(widget.winId()))
        image = pixmap.toImage()
        if image.isNull():
            return
        digest = hashlib.sha256(image.constBits()).hexdigest()
        colors = [image.pixelColor(x, y)
                  for y in range(max(0, image.height() // 3), image.height(), 24)
                  for x in range(image.width() // 4, image.width() * 3 // 4, 24)]
        fraction = sum(min(c.red(), c.green(), c.blue()) > 245 for c in colors) / max(1, len(colors))
        black = sum(max(c.red(), c.green(), c.blue()) < 4 for c in colors) / max(1, len(colors))
        filename = f"{len(samples):03}.png"
        if digest != previous:
            image.save(str(out / filename))
        else:
            filename = samples[-1]["file"] if samples else filename
        samples.append({"ms": round((time.monotonic() - started) * 1000, 2),
                        "file": filename, "white_fraction": round(fraction, 4),
                        "black_fraction": round(black, 4), "paint_seen": bool(widget.property("_qa_painted")),
                        "geometry": widget.geometry().getRect()})
        previous = digest

    timer.timeout.connect(frame)
    timer.start()
    action()
    pause(duration)
    deadline = time.monotonic() + 15
    while ready is not None and not ready() and time.monotonic() < deadline:
        pause(20)
    timer.stop()
    return samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--theme", choices=("dark", "light"), default="dark")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    themes.apply_theme(app, args.theme)
    global EVENTS
    events = EVENTS = Events(app)
    owner = QWidget()
    owner.resize(1280, 900)
    owner.show()
    pause(40)
    report = {"theme": args.theme, "platform": app.platformName(), "scenes": {},
              "qt_scale": os.environ.get("QT_SCALE_FACTOR", "1"), "failures": []}
    for index in range(2):
        dialog = AboutDialog(owner)
        report["scenes"][f"about-{index}"] = capture(app, dialog, dialog.show, args.out / f"about-{index}", 400)
        dialog.reject()
        dialog.deleteLater()
        pause(20)
    settings = SettingsDialog(Settings(), owner)
    report["scenes"]["settings"] = capture(app, settings, settings.show, args.out / "settings", 400)
    settings.reject()
    settings.deleteLater()
    from forgem.core.templates import create_project
    from forgem.ui.file_dialogs import NewFileDialog
    from forgem.ui.firmware_analysis import FirmwareAnalysisDialog
    from forgem.ui.tool_manager import simulator_manager
    from forgem.ui.message import ForgeMessage
    from forgem.ui.debug_views import WatchView
    project = create_project(str(Path(os.environ["FORGEM_CONFIG_DIR"]) / "sample"), "sample", "STM32F407VG")
    factories = {
        "new-project": lambda: NewProjectDialog(Settings(), owner),
        "new-file": lambda: NewFileDialog(project, parent=owner),
        "project-options": lambda: ProjectOptionsDialog(project, owner),
        "pack-manager": lambda: PackManagerDialog(Settings(), owner),
        "simulators": lambda: simulator_manager(Settings(), owner),
        "firmware-analysis": lambda: FirmwareAnalysisDialog(project, owner),
        "confirmation": lambda: ForgeMessage(owner, "warning", "Keep your changes?", "Opening and closing is safe."),
    }
    for name, factory in factories.items():
        dialog = factory()
        dialog.setObjectName(name)
        report["scenes"][name] = capture(app, dialog, dialog.show, args.out / name, 300)
        dialog.reject()
        dialog.deleteLater()
        pause(20)
    dock = QDockWidget("Variables", owner)
    dock.setWidget(WatchView())
    dock.setFloating(True)
    dock.resize(560, 650)
    report["scenes"]["floating-inspector"] = capture(app, dock, dock.show, args.out / "floating-inspector", 300)
    dock.close()
    dock.deleteLater()
    help_window = HelpCenter(owner)
    help_window.resize(1200, 800)
    identity = (help_window.view, help_window.page, help_window.page.profile())
    report["page_background"] = help_window.page.backgroundColor().name()
    for index, route in enumerate(("home", "workspace", "debugging", "workspace", "logic-analyzer")):
        def navigate(selected=route):
            help_window.open_page(selected)
            help_window.show()
        report["scenes"][f"help-{index}-{route}"] = capture(
            app, help_window, navigate, args.out / f"help-{index}-{route}", ready=lambda: help_window._reading_ready)
        if not help_window._reading_ready:
            report["failures"].append(f"{route}: reading surface did not become ready")
        if identity != (help_window.view, help_window.page, help_window.page.profile()):
            report["failures"].append("renderer was recreated")
    report["scenes"]["help-restore"] = capture(
        app, help_window, lambda: (help_window.showMinimized(), help_window.showNormal()),
        args.out / "help-restore", 400)
    report["scenes"]["help-back"] = capture(app, help_window, help_window.go_back, args.out / "help-back", 500)
    report["scenes"]["help-forward"] = capture(app, help_window, help_window.go_forward, args.out / "help-forward", 500)
    anchored = QUrl(help_window.view.url())
    anchored.setFragment("forgem-anchor-check")
    report["scenes"]["help-anchor"] = capture(
        app, help_window, lambda: help_window.view.setUrl(anchored), args.out / "help-anchor", 500)
    if not help_window._reading_ready or help_window.reading_surface.isVisible():
        report["failures"].append("anchor: same-page navigation left the reading surface covered")
    missing = QUrl.fromLocalFile(str(Path(help_window.root) / "no-such-page" / "index.html"))
    report["scenes"]["help-missing"] = capture(
        app, help_window, lambda: help_window.view.setUrl(missing), args.out / "help-missing", 3200,
        ready=lambda: help_window._reading_ready)
    if not help_window._reading_ready or help_window.reading_surface.isVisible():
        report["failures"].append("missing page: the cover never lifted after a failed load")
    if "404" not in help_window.view.url().path():
        report["failures"].append(f"missing page did not show the themed 404: {help_window.view.url().toString()}")
    refused = QUrl.fromLocalFile(str(Path(help_window.root).parent / "outside-docs.html"))
    report["scenes"]["help-refused"] = capture(
        app, help_window, lambda: help_window.view.setUrl(refused), args.out / "help-refused", 3200,
        ready=lambda: help_window._reading_ready)
    if help_window.reading_surface.isVisible():
        report["failures"].append("refused navigation: the cover never lifted")
    if help_window.view.url() == refused:
        report["failures"].append("refused navigation loaded a file outside the documentation")
    other = "light" if args.theme == "dark" else "dark"
    report["scenes"]["theme-switch"] = capture(
        app, help_window, lambda: (themes.apply_theme(app, other), help_window.set_dark(other == "dark")),
        args.out / "theme-switch", 500)
    themes.apply_theme(app, args.theme)
    help_window.set_dark(args.theme == "dark")
    pause(100)
    help_window.close()
    pause(100)
    reopened = HelpCenter(owner)
    report["scenes"]["help-reopen"] = capture(
        app, reopened, lambda: (reopened.open_page("workspace"), reopened.show()), args.out / "help-reopen",
        ready=lambda: reopened._reading_ready)
    reopened.close()
    pause(100)
    if args.theme == "dark":
        for scene, frames in report["scenes"].items():
            if scene != "theme-switch" and any(frame["white_fraction"] > 0.8 for frame in frames):
                report["failures"].append(f"{scene}: white intermediate frame")
    for scene, frames in report["scenes"].items():
        if any(frame["paint_seen"] and frame["black_fraction"] > 0.95 for frame in frames):
            report["failures"].append(f"{scene}: black frame after application painting")
    report["events"] = events.rows
    report["sample_count"] = sum(len(frames) for frames in report["scenes"].values())
    report["prepaint_samples"] = sum(not frame["paint_seen"] for frames in report["scenes"].values() for frame in frames)
    report["capture_limit"] = "Native X11 samples at requested 16 ms; pre-expose surfaces and intervals between samples are not compositor verification."
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"samples": report["sample_count"], "failures": report["failures"],
                      "page_background": report["page_background"]}))
    owner.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
