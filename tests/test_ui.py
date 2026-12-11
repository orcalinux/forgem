"""GUI smoke tests (run off-screen) and a full debug session against mock tools.

Skipped automatically when PySide6 is not installed.
"""

import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.core.settings import Settings  # noqa: E402
from forgem.core.templates import create_project  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def spin(app, until, timeout=10.0):
    deadline = time.monotonic() + timeout
    while not until():
        if time.monotonic() > deadline:
            return False
        app.processEvents()
        time.sleep(0.01)
    return True


@pytest.fixture
def window(app):
    from forgem.ui.main_window import MainWindow
    win = MainWindow(Settings())
    yield win
    if win.session:
        session = win.session
        session.stop()                        # asynchronous: wait until it released everything
        spin(app, lambda: session.state == "ended", 15)
    win.editors.close_all = lambda: True  # don't prompt on close
    win.deleteLater()
    app.processEvents()


def test_open_project_editor_and_diagnostics(app, window, tmp_path):
    from forgem.core.diagnostics import Diagnostic
    p = create_project(str(tmp_path / "ui"), "ui", "STM32F401RE")
    assert window.open_project(p.path)
    assert window.project.name == "ui"
    assert window.project_tree.tree.topLevelItemCount() >= 1

    main_c = p.abspath("src/main.c")
    ed = window.editors.open_file(main_c, line=5)
    assert ed is not None and ed.cursor_line_col()[0] == 5
    ed.toggle_breakpoint(7)
    assert (os.path.normpath(main_c), 7) in [(os.path.normpath(f), ln) for f, ln in window.editors.all_breakpoints()]

    # an error from the build output puts a marker in the editor and jumps there
    window.build_panel.set_diagnostics([Diagnostic("error", "boom", main_c, 3, 1)])
    window.editors.set_diagnostics({main_c: [(3, "error", "boom")]})
    window._jump_to(main_c, 3)
    assert ed.cursor_line_col()[0] == 3

    # find / replace in the current editor
    ed.setPlainText("int a = 1;\nint b = a;\n")
    bar = window.editors.find_bar
    bar.open(replace=True)
    bar.find_edit.setText("a")
    bar.word_box.setChecked(True)
    assert bar.find_next()
    bar.replace_edit.setText("count")
    assert bar.replace_all() == 2
    assert ed.toPlainText() == "int count = 1;\nint b = count;\n"
    bar.find_edit.setText("zzz")
    assert not bar.find_next()


def test_check_project_menu_action(app, window, tmp_path, fake_bin, tool_log):
    window.settings = Settings(toolchain_dir=str(fake_bin), openocd_path=str(fake_bin / "openocd"))
    p = create_project(str(tmp_path / "chk"), "chk", "STM32F103C8", with_release=False)
    assert window.open_project(p.path)
    assert window.a_check.isEnabled()
    window.check_project(False)
    assert "Finding tools for the project check" in window.statusBar().currentMessage()
    assert spin(app, lambda: window.check_worker is not None)     # tools are found off the GUI thread first
    assert not window.a_check.isEnabled()  # no second check while one runs
    assert spin(app, lambda: window.check_worker is None, 30)
    text = window.output.log.toPlainText()
    assert "target 'Debug'" in text and "Build" in text
    assert window.a_check.isEnabled()


def test_theme_switch(app, window):
    window.apply_theme("light")
    window.apply_theme("dark")


def test_debug_session_with_mock_gdb_and_openocd(app, window, tmp_path, fake_toolchain):
    from forgem.ui.debug_session import DebugSession
    p = create_project(str(tmp_path / "dbg"), "dbg", "STM32F103C8")
    os.makedirs(p.output_dir(), exist_ok=True)
    with open(p.elf_path(), "w") as fh:
        fh.write("fake elf")
    s = DebugSession(p, p.target(), fake_toolchain, Settings())
    states, stops, msgs = [], [], []
    s.stateChanged.connect(states.append)
    s.stopped.connect(stops.append)
    s.message.connect(lambda t, k: msgs.append((k, t)))
    try:
        assert s.start([(p.abspath("src/main.c"), 10)])
        assert spin(app, lambda: bool(stops)), msgs
        assert stops[0]["reason"] == "breakpoint-hit"
        assert s.state == "stopped" and "starting" in states
        assert any("Program loaded" in t for _, t in msgs)
        assert s.bp_numbers  # the editor breakpoint was inserted

        s.step_over()
        assert spin(app, lambda: len(stops) >= 2)
        assert stops[1]["reason"] == "end-stepping-range"

        got = []
        s.ctl.evaluate("g_ticks", got.append)
        assert spin(app, lambda: bool(got)) and got[0].results["value"] == "5021"
    finally:
        s.stop()
    assert s.state in ("stopping", "ended")   # stop() returns at once; cleanup finishes later
    assert spin(app, lambda: s.state == "ended", 15), s.lifecycle
    assert s.server.state.value == "disposed" and not s.server.alive()


def test_screenshot_mode_writes_png(tmp_path):
    import subprocess
    import sys
    out = tmp_path / "shot.png"
    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([sys.executable, os.path.join(app_dir, "main.py"), "--screenshot", str(out)],
                       env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert out.is_file() and out.stat().st_size > 10_000
