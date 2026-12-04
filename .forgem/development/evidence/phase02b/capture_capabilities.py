"""Render the actual capability dialog before/after Phase 02B, using private state."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))


def main():
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    from forgem.core.project import Project, Target
    from forgem.core.toolchain import Toolchain
    from forgem.ui import themes
    from forgem.ui.capabilities import CapabilityDialog

    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    previous = ModuleType("previous_capability_dialog")
    source = subprocess.check_output(
        ["git", "show", "168e4c6:forgem/ui/capabilities.py"], cwd=ROOT, text=True)
    exec(compile(source, "<previous-capability-dialog>", "exec"), previous.__dict__)
    app = QApplication.instance() or QApplication([])
    target = Target(name="Debug", device="STM32F401RE")
    project = Project(name="Capability inspection", targets=[target])
    hub = SimpleNamespace(available=False, channel=None, why_unavailable=lambda: "No active debug session")
    for theme in ("dark", "light"):
        themes.apply_theme(app, theme)
        for label, dialog_type in (("before", previous.CapabilityDialog), ("after", CapabilityDialog)):
            dialog = dialog_type(project, Toolchain(), hub)
            dialog.show()
            loop = QEventLoop()
            QTimer.singleShot(150, loop.quit)
            loop.exec()
            assert dialog.isVisible() and dialog.tree.topLevelItemCount() > 10
            assert dialog.grab().save(str(output / f"{label}-{theme}.png"))
            if label == "after":
                entry = next(dialog.tree.topLevelItem(row) for row in range(dialog.tree.topLevelItemCount())
                             if dialog.tree.topLevelItem(row).childCount() == 5)
                entry.setExpanded(True)
                dialog.tree.scrollToItem(entry)
                loop = QEventLoop()
                QTimer.singleShot(150, loop.quit)
                loop.exec()
                assert dialog.grab().save(str(output / f"{label}-{theme}-details.png"))
            dialog.close()
            dialog.deleteLater()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="forgem-capability-render-") as profile:
        os.environ["FORGEM_CONFIG_DIR"] = profile
        main()
