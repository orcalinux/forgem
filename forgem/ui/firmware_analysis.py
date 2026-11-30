"""Actual ELF analysis in a worker; region bars, sections, searchable symbols and export."""

from __future__ import annotations

import json
import os

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QGridLayout, QHeaderView, QMenu, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QTabWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QFileDialog)

from forgem.ui import message
from forgem.ui.icons import icon
from forgem.ui.widgets import flat_tree, style_button_box
from forgem.ui.editor import editor_font
from forgem.ui.design import SPACE


class AnalysisWorker(QThread):
    completed = Signal(object, str)

    def __init__(self, path, device, parent=None) -> None:
        super().__init__(parent)
        self.path, self.device = path, device

    def run(self) -> None:
        from forgem.core.analysis import analyze_file
        try:
            self.completed.emit(analyze_file(self.path, self.device), "")
        except (OSError, ValueError) as exc:
            self.completed.emit(None, str(exc))


class NumericItem(QTreeWidgetItem):
    def __lt__(self, other) -> bool:
        column = self.treeWidget().sortColumn()
        left, right = self.data(column, Qt.UserRole), other.data(column, Qt.UserRole)
        if isinstance(left, int) and isinstance(right, int):
            return left < right
        return self.text(column).casefold() < other.text(column).casefold()


class FirmwareAnalysisDialog(QDialog):
    def __init__(self, project, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Firmware Memory Analysis")
        self.resize(950, 660)
        self.result_data = None
        self.title = QLabel(f"{project.name}  /  {project.active_target}")
        self.title.setProperty("role", "heading")
        self.status = QLabel("Reading the active ELF…")
        self.status.setWordWrap(True)
        self.summary = QWidget()
        self.regions = QGridLayout(self.summary)
        self.regions.setContentsMargins(0, 0, 0, 0)
        self.sections = flat_tree(["Section", "Runtime address", "Load address", "Size (B)", "Storage"])
        self.sections.setRootIsDecorated(False)
        self.symbols = flat_tree(["Symbol", "Kind", "Address", "Size (B)"])
        self.symbols.setRootIsDecorated(False)
        self.symbols.setContextMenuPolicy(Qt.CustomContextMenu)
        self.symbols.customContextMenuRequested.connect(self.symbol_menu)
        for tree in (self.sections, self.symbols):
            tree.header().setStretchLastSection(False)
            tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
            for column in range(1, tree.columnCount()):
                tree.header().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.search = QLineEdit(placeholderText="Find a function or global object…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_symbols)
        symbols_page = QWidget()
        symbols_layout = QVBoxLayout(symbols_page)
        symbols_layout.addWidget(self.search)
        symbols_layout.addWidget(self.symbols, 1)
        tabs = QTabWidget()
        tabs.addTab(self.sections, "Allocated sections")
        tabs.addTab(symbols_page, "Symbols by size")
        self.tabs = tabs
        self.export = QPushButton("Export analysis…")
        self.export.setIcon(icon("export"))
        self.export.setEnabled(False)
        self.export.clicked.connect(self.export_report)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.addButton(self.export, QDialogButtonBox.ActionRole)
        style_button_box(buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*([SPACE["xl"]] * 4))
        layout.setSpacing(SPACE["lg"])
        layout.addWidget(self.title)
        layout.addWidget(self.status)
        layout.addWidget(self.summary)
        layout.addWidget(tabs, 1)
        note = QLabel("Static allocation from the ELF · includes linker reservations · not runtime stack or heap usage")
        note.setProperty("role", "secondary")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(buttons)
        from forgem.core.devices import get_device
        self.worker = AnalysisWorker(project.elf_path(), get_device(project.target().device), self)
        self.worker.completed.connect(self.show_report)
        self.worker.start()

    def show_report(self, report, error: str = "") -> None:
        if error:
            self.status.setText("Build the active target first, then reopen this view.\n" + error)
            return
        self.result_data = report
        self.status.setText(os.path.basename(report["artifact"]) + " · actual build artifact · Arm ELF")
        for index, region in enumerate(report["regions"]):
            label = QLabel(f'{region["name"]}  0x{region["start"]:08X}')
            label.setFont(editor_font(size=9))
            self.regions.addWidget(label, index, 0)
            bar = QProgressBar()
            capacity, used = region["capacity"], region["used"]
            bar.setRange(0, 1000)
            bar.setValue(round(used * 1000 / capacity) if capacity else 0)
            bar.setFormat(f"{used:,} / {capacity:,} B" + (f"   {used / capacity:.1%}" if capacity else ""))
            self.regions.addWidget(bar, index, 1)
        self.regions.setColumnStretch(1, 1)
        if not report["regions"]:
            self.regions.addWidget(QLabel("Device capacity unknown. Section and symbol data remain available."), 0, 0, 1, 2)
        for section in report["sections"]:
            item = NumericItem([section["name"], f'0x{section["address"]:08X}',
                                f'0x{section["load_address"]:08X}' if section["stored"] else "—",
                                f'{section["size"]:,}', "File + runtime" if section["stored"] else "NOBITS / runtime"])
            for column in (1, 2, 3):
                item.setFont(column, editor_font(size=9))
            item.setData(3, Qt.UserRole, section["size"])
            item.setTextAlignment(3, Qt.AlignRight | Qt.AlignVCenter)
            self.sections.addTopLevelItem(item)
        self.sections.setSortingEnabled(True)
        self.sections.sortItems(1, Qt.AscendingOrder)
        for symbol in report["symbols"]:
            item = NumericItem([symbol["name"], symbol["kind"], f'0x{symbol["address"]:08X}', f'{symbol["size"]:,}'])
            item.setData(3, Qt.UserRole, symbol["size"])
            item.setToolTip(0, symbol["name"])
            item.setTextAlignment(3, Qt.AlignRight | Qt.AlignVCenter)
            item.setFont(2, editor_font(size=9))
            item.setFont(3, editor_font(size=9))
            self.symbols.addTopLevelItem(item)
        self.symbols.setSortingEnabled(True)
        self.symbols.sortItems(3, Qt.DescendingOrder)
        self.export.setEnabled(True)

    def symbol_menu(self, position) -> None:
        item = self.symbols.itemAt(position)
        owner = self.parent()
        if not item or item.text(1) != "Object" or not hasattr(owner, "plot_expression"):
            return
        name = item.text(0)
        if not name.isidentifier():
            return
        menu = QMenu(self)
        def invoke(method):
            self.accept()
            QTimer.singleShot(0, lambda: getattr(owner, method)(name if method != "inspect_memory" else "&" + name))
        menu.addAction(icon("plus"), "Add to Watch", lambda: invoke("add_watch"))
        menu.addAction(icon("analyzer"), "Add to Logic Analyzer", lambda: invoke("plot_expression"))
        menu.addAction(icon("chip"), "Inspect Memory", lambda: invoke("inspect_memory"))
        menu.exec(self.symbols.viewport().mapToGlobal(position))
        menu.deleteLater()

    def filter_symbols(self, text: str) -> None:
        for index in range(self.symbols.topLevelItemCount()):
            item = self.symbols.topLevelItem(index)
            item.setHidden(text.casefold() not in item.text(0).casefold())

    def export_report(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export static firmware analysis", "firmware.json", "JSON (*.json)")
        if path and self.result_data:
            try:
                with open(path, "w", encoding="utf-8") as stream:
                    json.dump(self.result_data, stream, indent=2)
            except OSError as exc:
                message.error(self, "Analysis not exported", str(exc))

    def done(self, result) -> None:
        self.worker.wait()
        super().done(result)
