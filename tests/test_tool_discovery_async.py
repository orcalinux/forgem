"""Finding the tools never blocks the GUI thread (ENG-01, ADR 0007).

:func:`forgem.core.toolchain.detect` only reads the filesystem, but a slow or unreachable folder
on ``PATH`` (a network share, a sleeping disk) used to freeze the main window while it was being
built, and froze the standalone About dialog while it opened.  These tests hold discovery with a
controlled delay and check that the event loop keeps ticking, that nothing claims a tool is
missing before the answer arrives, and that superseded or abandoned answers are dropped.
"""

from __future__ import annotations

import gc
import threading
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.core.settings import Settings  # noqa: E402
from forgem.core.toolchain import Toolchain  # noqa: E402

DELAY = 0.8


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Ticks:
    """Largest gap between 10 ms timer ticks: how long the event loop was blocked.

    Some platforms coalesce timers (macOS runners deliver roughly every 50 ms), so tests
    bound the gaps over an interval instead of counting ticks.  Intervals are measured with
    ``time.perf_counter``: before Python 3.13, ``time.monotonic`` on Windows advances in
    15.6 ms steps while ``time.sleep`` uses a high-resolution timer, so a full 0.8 s sleep
    could measure as 0.797 s (hosted run 48900019756)."""

    def __init__(self) -> None:
        self.stamps: list[float] = []
        self.pauses: list[tuple[float, float, int]] = []
        self._gc_began = 0.0
        gc.callbacks.append(self._gc)
        self.timer = QTimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(lambda: self.stamps.append(time.perf_counter()))
        self.timer.start()

    def _gc(self, phase: str, info: dict) -> None:
        if phase == "start":
            self._gc_began = time.perf_counter()
        elif self._gc_began:
            self.pauses.append((self._gc_began, time.perf_counter(), info.get("generation", -1)))

    def _points(self, start: float | None, end: float | None) -> list[float]:
        return ([start] if start is not None else []) + self.stamps + ([end] if end is not None else [])

    def worst(self, start: float | None = None, end: float | None = None) -> float:
        """Largest gap; ``start``/``end`` also count the gaps before the first and after the last tick."""
        self.timer.stop()
        if self._gc in gc.callbacks:
            gc.callbacks.remove(self._gc)
        points = self._points(start, end)
        return max((b - a for a, b in zip(points, points[1:])), default=0.0)

    def explain(self, start: float | None = None, end: float | None = None) -> str:
        """Where the worst gap fell and which garbage collections overlapped it, for a failure message."""
        points = self._points(start, end)
        if len(points) < 2:
            return "no ticks"
        a, b = max(zip(points, points[1:]), key=lambda gap: gap[1] - gap[0])
        origin = points[0]
        overlapping = [f"gen{g} {e - s:.3f} s" for s, e, g in self.pauses if s < b and e > a]
        return (f"worst gap {b - a:.3f} s from +{a - origin:.3f} s to +{b - origin:.3f} s, "
                f"{len(self.stamps)} ticks, garbage collection in it: {', '.join(overlapping) or 'none'}")


def spin(app, until, timeout=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while not until():
        if time.monotonic() > deadline:
            return False
        app.processEvents()
        time.sleep(0.005)
    return True


def settle(app, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)


class Detector:
    """Answers ``Toolchain(gcc=settings.toolchain_dir)``; ``gate`` holds every search until set."""

    def __init__(self, delay: float = 0.0, gate: bool = False) -> None:
        self.delay = delay
        self.gate = threading.Event()
        if not gate:
            self.gate.set()
        self.seen: list[str] = []

    def __call__(self, settings) -> Toolchain:
        self.gate.wait(10)
        time.sleep(self.delay)
        folder = getattr(settings, "toolchain_dir", "") if settings is not None else ""
        self.seen.append(folder)
        return Toolchain(gcc=folder, problems=[f"searched {folder or 'PATH'}"])


def settings_for(folder: str) -> Settings:
    s = Settings()
    s.toolchain_dir = folder
    return s


# ------------------------------------------------------------ ToolchainDiscovery
def test_requests_return_at_once_and_only_the_newest_answer_is_published(app):
    from forgem.ui.health_model import ToolchainDiscovery
    detector = Detector(gate=True)
    discovery = ToolchainDiscovery(detector=detector)
    found = []
    discovery.found.connect(found.append)
    for folder in ("/a", "/b", "/c"):
        discovery.request(settings_for(folder))
    assert detector.seen == [], "a request must not wait for the held search"
    assert discovery.pending and not found
    detector.gate.set()
    assert spin(app, lambda: not discovery.pending)
    settle(app, 0.1)
    assert [tc.gcc for tc in found] == ["/c"], "a superseded answer must never be shown"
    assert detector.seen == ["/a", "/c"], "requests made during a search coalesce to the newest one"
    assert discovery.searches == 2
    discovery.close()


def test_each_request_searches_with_the_settings_as_they_were_when_it_was_made(app):
    from forgem.ui.health_model import ToolchainDiscovery
    detector = Detector(gate=True)
    discovery = ToolchainDiscovery(detector=detector)
    found = []
    discovery.found.connect(found.append)
    settings = settings_for("/before")
    discovery.request(settings)
    settings.toolchain_dir = "/after"
    detector.gate.set()
    assert spin(app, lambda: found)
    assert found[0].gcc == "/before"
    discovery.close()


def test_a_failing_search_is_reported_as_a_problem_not_lost(app):
    from forgem.ui.health_model import ToolchainDiscovery

    def broken(_settings):
        raise OSError("folder went away")
    discovery = ToolchainDiscovery(detector=broken)
    found = []
    discovery.found.connect(found.append)
    discovery.request(None)
    assert spin(app, lambda: found)
    assert found[0].gcc == "" and "folder went away" in found[0].problems[0]
    assert not discovery.pending
    discovery.close()


def test_close_during_a_search_publishes_nothing_and_is_idempotent(app):
    from forgem.ui.health_model import ToolchainDiscovery
    detector = Detector(gate=True)
    discovery = ToolchainDiscovery(detector=detector)
    found = []
    discovery.found.connect(found.append)
    discovery.request(settings_for("/a"))
    discovery.request(settings_for("/b"))
    discovery.close()
    discovery.close()
    assert discovery.closed and not discovery.pending
    detector.gate.set()
    settle(app, 0.3)
    assert found == [] and detector.seen == ["/a"], "the queued search is dropped and the late answer ignored"
    discovery.request(settings_for("/c"))
    settle(app, 0.1)
    assert found == [] and detector.seen == ["/a"]


# ------------------------------------------------------------------ main window
@pytest.fixture
def slow_window(app, monkeypatch):
    """A main window whose discovery takes ``DELAY`` seconds (held, not busy)."""
    from forgem.ui import main_window, themes
    themes.apply_theme(app, "dark")
    detector = Detector(delay=DELAY)
    monkeypatch.setattr(main_window, "detect", detector)
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    windows = []

    def make():
        win = main_window.MainWindow(settings)
        windows.append(win)
        return win
    yield make, detector
    for win in windows:
        win.editors.close_all = lambda: True
        win.close()
        win.deleteLater()
    settle(app, 0.05)


def pills(window):
    lay = window.start_page.banner.status
    return [lay.itemAt(i).widget().objectName() for i in range(lay.count())]


def test_the_main_window_opens_while_the_tools_are_still_being_found(app, slow_window):
    make, detector = slow_window
    detector.gate.clear()      # every search is held: a window that waited for one could not open
    window = make()
    assert detector.seen == [], "building the window waited for discovery"
    assert window.tools_known is False
    assert "Finding tools" in window.st_tools.text()
    assert pills(window) == ["pillChecking"] * 4, "no pill may claim a tool is missing before the answer"
    assert all(card.note.isHidden() for card in window.start_page.workflow_cards.values())
    assert "searched" not in window.output.log.toPlainText()
    ticks = Ticks()
    released = time.perf_counter()
    detector.gate.set()
    assert spin(app, lambda: window.tools_known)
    answered = time.perf_counter()
    assert answered - released >= DELAY, "the answer arrived before the slow search could finish"
    worst = ticks.worst(start=released, end=answered)
    assert worst < 0.25, f"event loop stalled: {ticks.explain(start=released, end=answered)}"
    assert pills(window) == ["pillMissing"] * 4
    assert "Finding tools" not in window.st_tools.text()
    assert window.output.log.toPlainText().count("searched PATH") == 1   # problems are written once
    assert window.start_page.workflow_cards["check"].note.text() == "Needs Arm GCC"
    assert window.discovery.searches == 1


def project_pair(tmp_path):
    from forgem.core.devices import all_devices
    from forgem.core.templates import create_project
    device = next(iter(all_devices()))
    return (create_project(str(tmp_path / "one"), "one", device, with_release=False),
            create_project(str(tmp_path / "two"), "two", device, with_release=False))


def test_an_action_waiting_for_the_tools_runs_once_with_the_newest_answer(app, slow_window, tmp_path):
    make, detector = slow_window
    window = make()
    one, _two = project_pair(tmp_path)
    assert window.open_project(one.path)
    assert spin(app, lambda: not window.discovery.pending)
    ran = []
    window._with_tools("first", lambda: ran.append(("first", window.tc.gcc)))
    window.settings.toolchain_dir = "/newer"
    window._with_tools("second", lambda: ran.append(("second", window.tc.gcc)))
    assert window.statusBar().currentMessage() == "Finding tools for second…"
    assert ran == []
    assert spin(app, lambda: ran)
    settle(app, DELAY + 0.3)
    assert ran == [("second", "/newer")], "only the newest action runs, after the newest answer"
    assert "Finding tools" not in window.statusBar().currentMessage()


def test_an_action_is_dropped_when_the_project_changes_while_the_tools_are_found(app, slow_window, tmp_path):
    make, detector = slow_window
    window = make()
    one, two = project_pair(tmp_path)
    assert window.open_project(one.path)
    assert spin(app, lambda: not window.discovery.pending)
    ran = []
    window._with_tools("the build", lambda: ran.append(window.project.name))
    assert window.open_project(two.path)
    assert spin(app, lambda: not window.discovery.pending)
    settle(app, 0.2)
    assert ran == [], "an action asked for in one project must not run in another"
    assert window.tools_known


def test_closing_the_window_while_the_tools_are_found_publishes_nothing_afterwards(app, slow_window):
    make, detector = slow_window
    detector.gate.clear()
    window = make()
    ran, found = [], []
    window.discovery.found.connect(found.append)
    window._with_tools("the build", lambda: ran.append(1))
    window.editors.close_all = lambda: True
    window.close()
    assert detector.seen == [], "closing must not wait for the held search"
    assert window.discovery.closed and not window.discovery.pending
    detector.gate.set()
    settle(app, DELAY + 0.4)
    assert detector.seen, "the abandoned search finished after the window closed"
    assert found == [] and ran == [] and window.tools_known is False


def test_starting_a_build_waits_for_the_tools_without_blocking(app, slow_window, tmp_path, monkeypatch):
    make, detector = slow_window
    window = make()
    one, _two = project_pair(tmp_path)
    assert window.open_project(one.path)
    monkeypatch.setattr(window, "ensure_trusted", lambda *_a, **_k: True)
    assert spin(app, lambda: not window.discovery.pending)
    began = []
    monkeypatch.setattr(window, "_start_build_now", lambda rebuild, then: began.append(rebuild))
    detector.gate.clear()
    window.start_build(True)
    assert began == [] and window.statusBar().currentMessage() == "Finding tools for the build…"
    ticks = Ticks()
    released = time.perf_counter()
    detector.gate.set()
    assert spin(app, lambda: began)
    assert began == [True]
    answered = time.perf_counter()
    worst = ticks.worst(start=released, end=answered)
    assert worst < 0.25, f"event loop stalled: {ticks.explain(start=released, end=answered)}"


# ------------------------------------------------------------------ About dialog
def test_the_standalone_about_dialog_opens_at_once_and_finds_the_tools_in_the_background(app, monkeypatch):
    from forgem.core import toolchain
    from forgem.ui.about import AboutDialog
    detector = Detector(delay=DELAY, gate=True)
    monkeypatch.setattr(toolchain, "detect", lambda settings=None: detector(settings))
    dialog = AboutDialog()
    try:
        assert detector.seen == [], "the About dialog waited for discovery"
        diagnostics = dialog.diagnostics
        assert set(diagnostics.versions.values()) == {"Checking…"}
        assert diagnostics.pending() >= 1
        ticks = Ticks()
        released = time.perf_counter()
        detector.gate.set()
        assert spin(app, lambda: diagnostics.pending() == 0)
        answered = time.perf_counter()
        worst = ticks.worst(start=released, end=answered)
        assert worst < 0.25, f"event loop stalled: {ticks.explain(start=released, end=answered)}"
        assert set(diagnostics.versions.values()) == {"Unavailable (not detected)"}
    finally:
        dialog.diagnostics.stop()
        dialog.deleteLater()
        settle(app, 0.05)


def test_the_about_dialog_reuses_the_windows_answer_once_it_is_known(app, slow_window, monkeypatch):
    from forgem.core import toolchain
    from forgem.ui.about import AboutDialog
    make, detector = slow_window
    window = make()
    calls = []
    monkeypatch.setattr(toolchain, "detect", lambda settings=None: calls.append(1) or Toolchain())
    early = AboutDialog(window)
    assert early.diagnostics.discovery is not None, "an unknown answer is found, never shown as missing"
    early.diagnostics.stop()
    early.deleteLater()
    assert spin(app, lambda: window.tools_known)
    later = AboutDialog(window)
    try:
        assert later.diagnostics.discovery is None
    finally:
        later.diagnostics.stop()
        later.deleteLater()
        settle(app, 0.05)
