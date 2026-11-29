"""The About ForgeM dialog: logo, version, what it is built on, licence."""

from __future__ import annotations

import platform
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

from forgem import __version__
from forgem.ui.icons import icon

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
        head_text.setSpacing(2)
        head_text.addStretch(1)
        head_text.addWidget(name)
        head_text.addWidget(version)
        head_text.addStretch(1)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(logo)
        head.addLayout(head_text, 1)

        body = QLabel("An open-source IDE for Arm Cortex-M microcontrollers: edit, build, program, "
                      "debug and simulate firmware from one window.")
        body.setObjectName("aboutBody")
        body.setWordWrap(True)

        facts = QFrame()
        facts.setObjectName("aboutFacts")
        grid = QGridLayout(facts)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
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

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(14)
        lay.addLayout(head)
        lay.addWidget(body)
        lay.addWidget(facts)
        lay.addWidget(self.details)
        lay.addSpacing(2)
        lay.addWidget(buttons)
        self.setFixedWidth(460)
        close.setFocus()

    def copy_version(self) -> None:
        QGuiApplication.clipboard().setText(version_text())
