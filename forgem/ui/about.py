"""The About ForgeM dialog: logo, version, what it is built on, licence."""

from __future__ import annotations

import platform
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QTabWidget, QTextBrowser, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem import __version__
from forgem.ui.icons import icon
from forgem.ui.design import SPACE

#: Where the code lives.
SOURCE_URL = "https://github.com/orcalinux/forgem"

#: What ForgeM uses, as stated in the README - no claims beyond that.
FACTS = [
    ("License", "MIT (open source)"),
    ("Build", "GNU Arm Embedded GCC"),
    ("Debug", "GDB/MI · OpenOCD · pyOCD"),
    ("Simulation", "Renode · QEMU"),
    ("Formats", "CMSIS-Pack · CMSIS-SVD · .uvprojx import"),
]


def version_text() -> str:
    try:
        import PySide6
        from PySide6.QtCore import qVersion
        qt = f"Qt {qVersion()} (PySide6 {PySide6.__version__})"
    except Exception:                                   # pragma: no cover - always present in the app
        qt = "Qt"
    py = ".".join(map(str, sys.version_info[:3]))
    return f"ForgeM {__version__} · Python {py} · {qt} · {platform.system()} {platform.machine()}"


class AboutDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("aboutDialog")
        self.setWindowTitle("About ForgeM")
        self.setModal(True)
        logo = QLabel()
        logo.setPixmap(icon("app").pixmap(QSize(64, 64)))
        logo.setFixedSize(72, 72)
        logo.setAlignment(Qt.AlignCenter)
        name = QLabel("ForgeM")
        name.setObjectName("aboutName")
        version = QLabel(f"Version {__version__}")
        version.setObjectName("aboutVersion")
        version.setTextInteractionFlags(Qt.TextSelectableByMouse)
        head_text = QVBoxLayout()
        head_text.setSpacing(SPACE["xxs"])
        head_text.addStretch(1)
        head_text.addWidget(name)
        head_text.addWidget(version)
        head_text.addStretch(1)
        head = QHBoxLayout()
        head.setSpacing(SPACE["xl"])
        head.addWidget(logo)
        head.addLayout(head_text, 1)

        body = QLabel("Open Embedded Systems Engineering Platform. Build, simulate, debug and verify "
                      "Arm Cortex-M firmware from one window.")
        body.setObjectName("aboutBody")
        body.setWordWrap(True)

        facts = QFrame()
        facts.setObjectName("aboutFacts")
        grid = QGridLayout(facts)
        grid.setContentsMargins(SPACE["xl"], SPACE["lg"], SPACE["xl"], SPACE["lg"])
        grid.setHorizontalSpacing(SPACE["xl"])
        grid.setVerticalSpacing(SPACE["sm"])
        for row, (k, v) in enumerate(FACTS):
            key = QLabel(k)
            val = QLabel(v)
            val.setProperty("role", "value")
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(key, row, 0, Qt.AlignLeft | Qt.AlignTop)
            grid.addWidget(val, row, 1)
        from forgem.ui import themes
        link = QLabel(f'<a href="{SOURCE_URL}" style="color:{themes.current().p.accent}; text-decoration:none">'
                      f'{SOURCE_URL.removeprefix("https://")}</a>')
        link.setObjectName("aboutSource")
        link.setOpenExternalLinks(True)
        link.setToolTip("Open the project page: source, issues and releases")
        grid.addWidget(QLabel("Source"), len(FACTS), 0, Qt.AlignLeft | Qt.AlignTop)
        grid.addWidget(link, len(FACTS), 1)
        grid.setColumnStretch(1, 1)

        self.details = QLabel(version_text())
        self.details.setProperty("role", "muted")
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)

        buttons = QDialogButtonBox()
        copy = QPushButton("Copy version info")
        copy.setProperty("flat", True)
        copy.setToolTip("Copy the version line, for a bug report")
        copy.clicked.connect(self.copy_version)
        buttons.addButton(copy, QDialogButtonBox.ActionRole)
        close = buttons.addButton(QDialogButtonBox.Close)
        close.setDefault(True)
        buttons.rejected.connect(self.reject)
        close.clicked.connect(self.accept)

        self.tabs = QTabWidget()
        overview = QWidget()
        overview_layout = QVBoxLayout(overview)
        overview_layout.addWidget(body)
        overview_layout.addWidget(facts)
        copyright_notice = QLabel("Copyright © 2026 ForgeM contributors · Independent open-source software")
        copyright_notice.setProperty("role", "secondary")
        copyright_notice.setWordWrap(True)
        overview_layout.addWidget(copyright_notice)
        overview_layout.addStretch()
        self.tabs.addTab(overview, "Overview")
        from forgem.ui.widgets import flat_tree
        self.system = flat_tree(["Component", "Version / detection"])
        self.system.setRootIsDecorated(False)
        self.system.setColumnWidth(0, 110)
        self._diagnostic_rows = {}
        self.tabs.addTab(self.system, "System")
        from importlib.resources import files
        self.notices = QTextBrowser()
        source = files("forgem")
        notices = source.joinpath("help/licenses.md").read_text(encoding="utf-8")
        self.notices.setMarkdown(notices)
        self.notices.setOpenExternalLinks(True)
        self.notices.append("<h3>ForgeM — MIT</h3><pre>" + __import__("html").escape(
            source.joinpath("help/mit.txt").read_text(encoding="utf-8")) + "</pre>")
        self.notices.append("<h3>Lucide — ISC</h3><pre>" + __import__("html").escape(
            source.joinpath("ui/assets/lucide/LICENSE").read_text(encoding="utf-8")) + "</pre>")
        for asset in source.joinpath("ui/assets/fonts").iterdir():
            if asset.name.endswith(".txt"):
                self.notices.append("<h3>" + asset.name + "</h3><pre>" + __import__("html").escape(
                    asset.read_text(encoding="utf-8")) + "</pre>")
        self.tabs.addTab(self.notices, "Components and Licenses")
        from forgem.ui.diagnostics import ToolDiagnostics
        known = getattr(parent, "tools_known", True)
        self.diagnostics = ToolDiagnostics(getattr(parent, "tc", None) if known else None, self)
        self.diagnostics.changed.connect(self.refresh_diagnostics)
        self.finished.connect(lambda *_args: self.diagnostics.stop())
        self.refresh_diagnostics()
        copy.setText("Copy Diagnostic Information")
        copy.setToolTip("Copy versions and detection status; excludes tool paths and project data")
        copy.clicked.disconnect()
        copy.clicked.connect(self.copy_diagnostics)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["xxl"], SPACE["xxl"], SPACE["xxl"], SPACE["xl"])
        lay.setSpacing(SPACE["xl"])
        lay.addLayout(head)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.details)
        lay.addSpacing(2)
        lay.addWidget(buttons)
        self.setMinimumWidth(660)
        self.resize(720, 510)
        close.setFocus()

    def copy_version(self) -> None:
        QGuiApplication.clipboard().setText(version_text())

    def refresh_diagnostics(self) -> None:
        for name, value in [("Runtime", version_text()), *self.diagnostics.versions.items()]:
            item = self._diagnostic_rows.get(name)
            if item is None:
                item = QTreeWidgetItem([name, value])
                self._diagnostic_rows[name] = item
                self.system.addTopLevelItem(item)
            elif item.text(1) != value:
                item.setText(1, value)
            item.setToolTip(1, value)

    def diagnostic_text(self) -> str:
        return version_text() + "\n" + "\n".join(f"{name}: {value}" for name, value in self.diagnostics.versions.items())

    def copy_diagnostics(self) -> None:
        QGuiApplication.clipboard().setText(self.diagnostic_text())

    def closeEvent(self, event) -> None:  # noqa: N802
        self.diagnostics.stop()
        super().closeEvent(event)
