"""Smoke-test the installed Debian package from outside its source checkout.

Run as an ordinary user inside a clean Debian/Ubuntu Xvfb environment. Requires
the recommended GCC/Binutils/newlib tools for the actual firmware build.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, "/usr/share/forgem")
os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp(prefix="forgem-installed-config-")

from PySide6.QtCore import QCoreApplication, QEventLoop, Qt, QTimer
QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication, QDialogButtonBox
from forgem import __version__
import forgem
from forgem.core.analysis import analyze_file
from forgem.core.project import Project
from forgem.core.settings import Settings
from forgem import docs_site
from forgem.ui import themes
from forgem.ui.about import AboutDialog
from forgem.ui.dialogs import SettingsDialog
from forgem.ui.main_window import MainWindow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    assert Path(forgem.__file__).is_relative_to("/usr/share/forgem")
    assert docs_site.site_root() == Path("/usr/share/forgem/documentation-site")
    commands = []
    work = Path(tempfile.mkdtemp(prefix="forgem-installed-project-"))

    def command(*arguments):
        result = subprocess.run(["forgem", *arguments], cwd=work, capture_output=True, text=True)
        commands.append({"argv": list(arguments), "returncode": result.returncode,
                         "stdout": result.stdout, "stderr": result.stderr})
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    command("--version")
    command("--help")
    command("toolchain")
    command("new", str(work / "blinky"), "--device", "STM32F407VG", "--probe", "simulator")
    project_file = work / "blinky/blinky.forgem"
    command("build", str(project_file))
    project = Project.load(project_file)
    analysis = analyze_file(project.elf_path())
    assert analysis["sections"]
    command("build", str(project_file), "--rebuild")
    app = QApplication([])
    app.setApplicationName("ForgeM")
    themes.apply_theme(app, "dark")
    window = MainWindow(Settings())
    window.resize(1400, 900)
    window.show()
    window.open_project(str(project_file))
    window.editors.open_file(project.abspath("src/main.c"))

    def pause():
        loop = QEventLoop()
        QTimer.singleShot(300, loop.quit)
        loop.exec()

    def wait_for(predicate):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if predicate():
                return
            pause()
        raise AssertionError("Installed Help did not finish loading")

    def visible_help():
        result = []
        window.help_window.page.runJavaScript(
            "!!document.querySelector('article h1') && "
            "document.querySelector('article').getBoundingClientRect().height > 0",
            lambda value: result.append(value))
        wait_for(lambda: bool(result))
        return result[0]

    pause()
    window.grab().save(str(args.out / "installed-workspace.png"))
    about = AboutDialog(window)
    about.show()
    pause()
    assert "MIT" in about.notices.toPlainText()
    assert "Lucide" in about.notices.toPlainText()
    about.grab().save(str(args.out / "installed-about.png"))
    about.reject()
    preferences = SettingsDialog(window.settings, window)
    preferences.show()
    pause()
    assert preferences.font_family.count() > 0
    preferences.reject()
    assert not any(name.startswith("PySide6.QtWebEngine") for name in sys.modules)
    window.a_help.trigger()
    wait_for(lambda: not window.help_window.page.isLoading())
    wait_for(visible_help)
    assert window.help_window.current_route == "getting-started"
    window.help_window.grab().save(str(args.out / "installed-context-help.png"))
    window.help_window.close()
    pause()
    from shiboken6 import isValid
    assert not isValid(window.help_window)
    preferences = SettingsDialog(window.settings, window)
    preferences.open()
    pause()
    buttons = next(box for box in preferences.findChildren(QDialogButtonBox)
                   if box.button(QDialogButtonBox.Help))
    buttons.button(QDialogButtonBox.Help).click()
    wait_for(lambda: not window.help_window.page.isLoading())
    wait_for(visible_help)
    assert window.help_window.parentWidget() is preferences
    window.help_window.grab().save(str(args.out / "installed-modal-help.png"))
    preferences.reject()
    pause()
    assert window.help_window.parentWidget() is window
    assert window.help_window.isVisible()
    window.help_window.close()
    pause()
    window.intel.shutdown()
    window.close()
    command("build", str(project_file), "--clean")
    (args.out / "installed-report.json").write_text(json.dumps({
        "version": __version__, "package": forgem.__file__,
        "documentation": str(docs_site.site_root()), "analysis_sections": len(analysis["sections"]),
        "lazy_webengine": True, "ide_help_action": True, "modal_context_help": True,
        "commands": commands, "failures": []}, indent=2) + "\n")
    print("Installed CLI, GCC build/rebuild/clean, ELF analysis, workspace, About, settings and context Help passed")


if __name__ == "__main__":
    main()
