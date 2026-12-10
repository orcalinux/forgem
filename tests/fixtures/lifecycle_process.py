"""Run the test debugger through a real QProcess without a shell wrapper."""

import sys
from pathlib import Path

from PySide6.QtCore import QProcess

FAKE_GDB = str(Path(__file__).with_name("fake_gdb.py"))


class FixtureGdbProcess(QProcess):
    def start(self, program, arguments):
        if program == FAKE_GDB:
            super().start(sys.executable, [FAKE_GDB, *arguments])
        else:
            super().start(program, arguments)
