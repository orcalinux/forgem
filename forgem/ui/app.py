"""Start the ForgeM desktop application.

``run_gui(project, screenshot)`` creates the ``QApplication``, applies the
theme and shows :class:`~forgem.ui.main_window.MainWindow`.

With ``screenshot`` set (``forgem --screenshot out.png``) the window opens
*without taking focus*, a demo project is created in a temporary folder and
opened, about 120 frames are drawn, the window's picture is saved as PNG and
the program exits.  This is used to check the UI automatically.
"""

from __future__ import annotations

import os
import sys
import tempfile

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtWidgets import QApplication

from forgem import APP_NAME
from forgem.core.settings import Settings

DEMO_SVD = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "demo_device.svd")


def _prepare_demo(window) -> None:
    """Create and open a small demo project (used by --screenshot)."""
    from forgem.core.templates import create_project

    folder = tempfile.mkdtemp(prefix="forgem-demo-")
    proj = create_project(os.path.join(folder, "blinky"), "blinky", "STM32F407VG")
    proj.target().debug.svd_file = DEMO_SVD
    proj.save()
    window.open_project(proj.path)
    main_c = proj.abspath("src/main.c")
    ed = window.editors.open_file(main_c)
    if ed:
        text = ed.toPlainText().splitlines()
        marked = next((i + 1 for i, ln in enumerate(text) if "breakpoint here" in ln), 0)
        if marked:
            ed.toggle_breakpoint(marked)
            ed.go_to_line(marked - 6, focus=False)
    window.editors.open_file(proj.abspath(proj.groups[0].files[0]))
    window.editors.tabs.setCurrentIndex(0)
    window.watch.set_watches(["g_ticks", "g_seconds"])
    # expand one peripheral so the panel shows its registers and fields
    tree = window.peripherals.tree
    for i in range(tree.topLevelItemCount()):
        if tree.topLevelItem(i).text(0) == "TIMER0":
            tree.topLevelItem(i).setExpanded(True)
            tree.topLevelItem(i).child(0).setExpanded(True)
    window.start_build(False)  # shows the real result (e.g. toolchain missing) in the Build panel


def qt_binding_leaks_none() -> bool:
    """True for a Qt binding that drops a reference to ``None`` on every call to a method that
    returns nothing (PySide6 6.12.0 on Python < 3.12).  ``None`` then reaches a zero count and
    the interpreter aborts within minutes.  From Python 3.12 ``None`` is immortal, so it can't."""
    if sys.version_info >= (3, 12):
        return False
    from PySide6.QtCore import QObject
    probe = QObject()
    before = sys.getrefcount(None)
    for _ in range(64):
        probe.setObjectName("probe")
    return sys.getrefcount(None) - before <= -32


def scale_factor(percent) -> str:
    """``QT_SCALE_FACTOR`` for the *Interface size* setting ("" = leave the desktop's size)."""
    if not isinstance(percent, int) or percent == 100:
        return ""
    return f"{min(200, max(75, percent)) / 100:g}"


def fit_to_screen(window) -> None:
    """Never open larger than the screen (a bigger Interface size, or a smaller monitor)."""
    screen = window.screen() or QApplication.primaryScreen()
    if screen is None:
        return
    area = screen.availableGeometry()
    if window.width() > area.width() or window.height() > area.height():
        window.setGeometry(area)
        window.setWindowState(window.windowState() | Qt.WindowMaximized)


def run_gui(project: str | None = None, screenshot: str | None = None) -> int:
    if qt_binding_leaks_none():
        import PySide6
        sys.stderr.write(
            f"ForgeM can't start: PySide6 {PySide6.__version__} has a known defect on Python "
            f"{sys.version_info.major}.{sys.version_info.minor} that crashes the interpreter after "
            "a few minutes.\nInstall an earlier release:  pip install \"PySide6>=6.5,<6.12\"\n"
            "or run ForgeM on Python 3.12 or newer.\n")
        return 1
    from forgem.ui import themes
    from forgem.ui.icons import icon
    from forgem.ui.main_window import MainWindow

    scaled_here = False
    if QApplication.instance() is None and not screenshot:
        factor = scale_factor(Settings.load().ui_scale)
        if factor and "QT_SCALE_FACTOR" not in os.environ:     # an explicit variable wins
            os.environ["QT_SCALE_FACTOR"] = factor
            scaled_here = True
    if QApplication.instance() is None:
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
        # Fractional scales (125 %, 150 %) are used as they are instead of being rounded, so
        # text and the vector icons stay sharp and sized as the desktop asks.
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if scaled_here:
        del os.environ["QT_SCALE_FACTOR"]       # Qt has read it; tools ForgeM starts must not
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ForgeM")
    app.setDesktopFileName("forgem")
    settings = Settings.load()
    if screenshot:
        # Never touch the person's real settings/recent list during a check.
        os.environ.setdefault("FORGEM_CONFIG_DIR", tempfile.mkdtemp(prefix="forgem-cfg-"))
        settings = Settings()
        settings.theme = os.environ.get("FORGEM_THEME", settings.theme)   # capture either theme
    themes.apply_theme(app, settings.theme)
    from forgem.ui import transient
    transient.manager()                   # closes hover cards on minimize / app switch / Escape
    from forgem.ui.widgets import install_dialog_polisher
    install_dialog_polisher(app)          # same spacing and alignment in every dialog
    app.setWindowIcon(icon("app"))
    win = MainWindow(settings)

    if screenshot:
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        win.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
        if sys.platform.startswith("win"):
            win.setWindowFlag(Qt.WindowStaysOnBottomHint, True)
        win.resize(1440, 900)
        win.show()
        _prepare_demo(win)
        frames = {"n": 0}

        def tick() -> None:
            frames["n"] += 1
            win.update()
            win.repaint()
            if frames["n"] >= 120:
                timer.stop()
                out = os.path.abspath(screenshot)
                os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
                ok = win.grab().save(out, "PNG")
                print(f"screenshot {'saved to' if ok else 'FAILED for'} {out}", flush=True)
                win.settings.save = lambda: None  # type: ignore[method-assign]
                app.exit(0 if ok else 1)

        timer = QTimer()
        timer.timeout.connect(tick)
        timer.start(16)
        return app.exec()

    fit_to_screen(win)
    win.show()
    start = startup_project(settings, project)
    if start:
        win.open_project(start)
    code = app.exec()
    from forgem.core.health import default_service
    default_service().shutdown(wait=True, timeout=2.0)
    return code


def startup_project(settings: Settings, project: str | None) -> str:
    """The project to open at startup: the one named on the command line, else the
    last one used when Preferences › General asks for it and it still exists, else
    none (the Start page is shown)."""
    if project:
        return os.path.abspath(project)
    if settings.reopen_last_project and settings.recent_projects and os.path.isfile(settings.recent_projects[0]):
        return settings.recent_projects[0]
    return ""
