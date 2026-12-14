"""Dialogs: New Project, Project Options and the CMSIS-Pack manager (Preferences: :mod:`preferences`)."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QApplication, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QTabWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.ui import message
from forgem.core.devices import GCC_CPUS, all_devices, core_to_gcc_cpu, fpu_for_core, get_device
from forgem.core.project import Project, Target
from forgem.core.settings import Settings
from forgem.packs import cmsis_pack
from forgem.ui.health_model import LatestLoad

INTERFACES = ["interface/stlink.cfg", "interface/cmsis-dap.cfg", "interface/jlink.cfg",
              "interface/picoprobe.cfg", "interface/ftdi/olimex-arm-usb-ocd-h.cfg", "interface/raspberrypi-swd.cfg"]
OPT_LEVELS = ["-O0", "-Og", "-O1", "-O2", "-O3", "-Os", "-Oz", "-Ofast"]
CPUS = list(GCC_CPUS)
FPUS = ["", "fpv4-sp-d16", "fpv5-sp-d16", "fpv5-d16"]


def _path_row(edit: QLineEdit, caption: str, directory: bool = False, filt: str = "", base: str = "") -> QWidget:
    """Line edit + browse button in one widget."""
    from forgem.ui.widgets import field_row
    w = QWidget()
    btn = QPushButton("Browse…")
    btn.setToolTip(caption)
    lay = field_row(edit, btn)
    w.setLayout(lay)

    def browse() -> None:
        start = os.path.expanduser(edit.text().strip()) or base or os.path.expanduser("~")
        if directory:
            p = QFileDialog.getExistingDirectory(w, caption, start)
        else:
            p, _ = QFileDialog.getOpenFileName(w, caption, start, filt)
        if p:
            edit.setText(p)

    btn.clicked.connect(browse)
    return w


def _attach_help(dialog) -> None:
    """Hover help for every form row of a dialog (texts in :mod:`forgem.ui.tips`)."""
    from forgem.ui.tips import apply_form_help
    for form in dialog.findChildren(QFormLayout):
        apply_form_help(form)


def _help_button(buttons, dialog, route) -> None:
    from forgem.ui.help import open_help
    buttons.addButton(QDialogButtonBox.Help)
    buttons.helpRequested.connect(lambda: open_help(route() if callable(route) else route, dialog))


def _lines(items: list[str]) -> QPlainTextEdit:
    e = QPlainTextEdit("\n".join(items))
    e.setPlaceholderText("one per line")
    e.setMaximumHeight(90)
    return e


def _from_lines(e: QPlainTextEdit) -> list[str]:
    return [ln.strip() for ln in e.toPlainText().splitlines() if ln.strip()]


# ------------------------------------------------------------ new project
def _new_project_catalog(_request):
    from forgem.core.boards import catalog
    return all_devices(), catalog().boards


class NewProjectDialog(QDialog):
    """Pick a name, folder, device and probe; files come from templates."""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New ForgeM Project")
        self.resize(640, 460)
        self.name = QLineEdit("blinky")
        self.location = QLineEdit(os.path.join("~", "forgem-projects"))
        self.location.setToolTip("Parent folder for the new project. ~ is your home folder.")
        self.device = QComboBox()
        self.device.setEnabled(False)
        self.devices, self.boards, self._board_devices = {}, {}, {}
        self.board = QComboBox()
        self.board.addItem("None (choose the device below)", "")
        self.board.setToolTip("Boards come from installed board packages ('forgem boards'). A board sets the "
                              "device and its debug wiring.")
        from forgem.ui.widgets import WrapLabel
        self.info = WrapLabel("Loading devices and boards…")
        self.info.setTextFormat(Qt.RichText)
        self.support = WrapLabel()
        self.support.setTextFormat(Qt.RichText)
        self.probe = QComboBox()
        self.probe.addItem("OpenOCD", "openocd")
        self.probe.addItem("pyOCD", "pyocd")
        self.probe.addItem("Simulator (no board needed)", "simulator")
        self.interface = QComboBox()
        self.interface.setEditable(True)
        self.interface.addItems(INTERFACES)
        self.example = QComboBox()
        from forgem.core.templates import EXAMPLES
        for key, label in EXAMPLES.items():
            self.example.addItem(label, key)
        self.release = QCheckBox("Also create a 'Release' target (-Os)")
        self.release.setChecked(True)
        self.device.currentIndexChanged.connect(self._update_info)
        self.board.currentIndexChanged.connect(self._board_changed)
        self.probe.currentIndexChanged.connect(lambda: self.interface.setEnabled(self.probe.currentData() == "openocd"))
        self.form = form = QFormLayout()
        form.addRow("Project name:", self.name)
        form.addRow("Create in folder:", _path_row(self.location, "Parent folder", directory=True))
        form.addRow("Board:", self.board)
        form.setRowVisible(self.board, False)
        form.addRow("Device:", self.device)
        form.addRow("", self.info)
        support_label = QLabel("Support:")
        support_label.setToolTip("What ForgeM is set up to do for this device. It is not a verification; "
                                 "'forgem doctor' shows whether the tools are installed.")
        form.addRow(support_label, self.support)
        form.addRow("Debug probe tool:", self.probe)
        form.addRow("Probe interface:", self.interface)
        form.addRow("Start from:", self.example)
        form.addRow("", self.release)
        note = QLabel("ForgeM writes a C startup file, a GNU linker script and a small main.c for the device. "
                      "Nothing is copied from vendor SDKs.")
        note.setWordWrap(True)
        note.setProperty("role", "muted")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.create_button = buttons.button(QDialogButtonBox.Ok)
        self.create_button.setText("Create")
        self.create_button.setEnabled(False)
        _help_button(buttons, self, "first-project")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(note)
        lay.addStretch(1)
        lay.addWidget(buttons)
        _attach_help(self)
        self.catalog_loader = LatestLoad(self, _new_project_catalog, "forgem-project-catalog")
        self.catalog_loader.found.connect(self._apply_catalog)
        self.catalog_loader.failed.connect(self._catalog_failed)
        self.finished.connect(self.catalog_loader.cancel)
        self.catalog_loader.request(None)

    def _apply_catalog(self, catalog) -> None:
        self.info.setToolTip("")
        self.devices, self.boards = catalog
        device_names = {name.lower(): name for name in reversed(self.devices)}
        self._board_devices = {name: device_names[board.device.lower()] for name, board in self.boards.items()
                               if board.device.lower() in device_names}
        self.device.blockSignals(True)
        for name, device in self.devices.items():
            self.device.addItem(f"{name}   —   {device.vendor}", name)
        self.device.setCurrentIndex(max(0, self.device.findData("STM32F103C8")))
        self.device.blockSignals(False)
        for name, device_name in self._board_devices.items():
            self.board.addItem(f"{name}   —   {device_name}", name)
        self.form.setRowVisible(self.board, bool(self._board_devices))
        self.device.setEnabled(bool(self.devices))
        self.create_button.setEnabled(bool(self.devices))
        if self.devices:
            self._update_info()
        else:
            self.info.setText("No devices are available.")

    def _catalog_failed(self, error: Exception) -> None:
        self.info.setText("Could not load devices and boards.")
        self.info.setToolTip(str(error))

    def _board_changed(self) -> None:
        board = self.boards.get(self.board.currentData())
        self.device.setEnabled(board is None)
        if board is None:
            return
        self.device.setCurrentIndex(self.device.findData(self._board_devices[board.name]))
        if board.probe:
            self.probe.setCurrentIndex(max(0, self.probe.findData(board.probe)))
        if board.interface_cfg:
            self.interface.setCurrentText(board.interface_cfg)
        self._update_info()

    @property
    def selected_board(self):
        """The chosen board with the probe and interface as shown in the dialog, or None."""
        import dataclasses
        board = self.boards.get(self.board.currentData())
        if board is None:
            return None
        return dataclasses.replace(board, probe=self.probe.currentData(), interface_cfg=self.interface.currentText())

    def _update_info(self) -> None:
        from html import escape
        from forgem.engines.device_support import device_support
        d = self.devices.get(self.device.currentData())
        if not d:
            return
        fpu = {"none": "no FPU", "sp": "single-precision FPU", "dp": "double-precision FPU"}.get(d.fpu, d.fpu)
        support = device_support(d)
        aspects = [item for item in support.aspects if item.name != "known"]
        levels = " &nbsp;·&nbsp; ".join(f"{escape(item.name.capitalize())} <b>{escape(item.level)}</b>"
                                         for item in aspects)
        gaps = "".join(f"<br>{escape(item.name.capitalize())}: {escape(item.fact.reason)}"
                       for item in aspects if not item.fact.available)
        self.support.setText(levels + gaps)
        self.support.setToolTip("\n".join(f"{item.name.capitalize()} ({item.level}): {item.fact.reason}"
                                          for item in support.aspects))
        board = self.boards.get(self.board.currentData())
        board_line = (f"<br><b>Board:</b> {escape(board.name)} ({escape(board.package)})"
                      + (f" — {escape(board.description)}" if board.description else "") if board else "")
        self.info.setText(
            f"<b>{d.core}</b>, {fpu}, up to {d.clock_hz // 1_000_000 or '?'} MHz<br>"
            f"Flash {d.flash.size // 1024} KiB @ 0x{d.flash.start:08X} &nbsp; RAM {d.ram.size // 1024} KiB @ "
            f"0x{d.ram.start:08X}<br><i>{escape(d.notes)}</i>{board_line}")
        self._fit_height()

    def _fit_height(self) -> None:
        """Grow (never shrink) to the height the wrapped device and support text need at this width."""
        layout = self.layout()
        if layout is None:
            return
        layout.activate()
        needed = layout.totalHeightForWidth(self.width()) if layout.hasHeightForWidth() else -1
        needed = max(needed, layout.totalSizeHint().height())
        if needed > self.height():
            self.resize(self.width(), needed)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.devices and not self.catalog_loader.pending:
            self.info.setText("Loading devices and boards…")
            self.info.setToolTip("")
            self.catalog_loader.request(None)
        self._fit_height()

    @property
    def project_dir(self) -> str:
        return os.path.join(os.path.expanduser(self.location.text().strip()), self.name.text().strip())

    def accept(self) -> None:
        if not self.create_button.isEnabled():
            return
        name = self.name.text().strip()
        if not name or any(c in name for c in "/\\:*?\"<>|"):
            message.warning(self, "Choose another name", "A project name cannot be empty or contain / \\ : * ? \" < > |.",
                            window_title="New project")
            return
        if os.path.exists(os.path.join(self.project_dir, name + ".forgem")):
            message.warning(self, "This project already exists", f"There is already a project named “{name}” in this folder.",
                            window_title="New project")
            return
        if self.example.currentData() == "freertos" and not _ensure_freertos_pack(self):
            return
        super().accept()


def _ensure_freertos_pack(parent) -> bool:
    """Offer to download the ARM.CMSIS-FreeRTOS pack (about 4 MB) when it is missing."""
    from PySide6.QtGui import QCursor
    from forgem.core.templates import find_freertos_pack
    if find_freertos_pack():
        return True
    if not message.confirm(
            parent, "Download the FreeRTOS pack?",
            "The FreeRTOS example copies the FreeRTOS kernel (MIT licence) from Arm's public "
            "ARM.CMSIS-FreeRTOS pack, which is not installed.", "About 4 MB, downloaded once.",
            action="Download", window_title="FreeRTOS example"):
        return False
    from forgem.packs.components import PackRef, fetch_and_install
    QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
    try:
        fetch_and_install(PackRef("ARM", "CMSIS-FreeRTOS"))
    except (OSError, ValueError) as exc:
        QApplication.restoreOverrideCursor()
        message.error(parent, "Could not download the pack", str(exc), window_title="FreeRTOS example")
        return False
    QApplication.restoreOverrideCursor()
    return True


# -------------------------------------------------------- project options
class ProjectOptionsDialog(QDialog):
    """Edit one target: device/CPU, C/C++ options, linker and debug probe."""

    def __init__(self, project: Project, parent=None) -> None:
        super().__init__(parent)
        self.project = project
        self.target = project.target()
        t = self.target
        self.setWindowTitle(f"Options for target '{t.name}'")
        self.resize(720, 560)
        tabs = QTabWidget()

        # Device tab
        dev = QWidget()
        f = QFormLayout(dev)
        self.device = QComboBox()
        self.device.setEditable(True)
        self.device.addItems(list(all_devices()))
        self.device.setCurrentText(t.device)
        self.cpu = QComboBox()
        self.cpu.setEditable(True)
        self.cpu.addItems(CPUS)
        self.cpu.setCurrentText(t.cpu)
        self.float_abi = QComboBox()
        self.float_abi.addItems(["soft", "softfp", "hard"])
        self.float_abi.setCurrentText(t.float_abi)
        self.fpu = QComboBox()
        self.fpu.setEditable(True)
        self.fpu.addItems(FPUS)
        self.fpu.setCurrentText(t.fpu)
        from_dev = QPushButton("Use the device's defaults")
        from_dev.clicked.connect(self._device_defaults)
        f.addRow("Device:", self.device)
        f.addRow("", from_dev)
        f.addRow("CPU (-mcpu):", self.cpu)
        f.addRow("Float ABI:", self.float_abi)
        f.addRow("FPU (-mfpu):", self.fpu)
        tabs.addTab(dev, "Device")

        # C/C++ tab
        cc = QWidget()
        f = QFormLayout(cc)
        self.opt = QComboBox()
        self.opt.setEditable(True)
        self.opt.addItems(OPT_LEVELS)
        self.opt.setCurrentText(t.optimization)
        self.debug_info = QCheckBox("Generate debug information (-g3)")
        self.debug_info.setChecked(t.debug_info)
        self.c_std = QComboBox()
        self.c_std.setEditable(True)
        self.c_std.addItems(["gnu11", "c11", "gnu99", "c99", "gnu17", "c17", "gnu2x"])
        self.c_std.setCurrentText(t.c_standard)
        self.cxx_std = QComboBox()
        self.cxx_std.setEditable(True)
        self.cxx_std.addItems(["gnu++17", "c++17", "gnu++14", "c++14", "gnu++20", "c++20"])
        self.cxx_std.setCurrentText(t.cxx_standard)
        self.defines = _lines(t.defines)
        self.includes = _lines(t.include_paths)
        self.c_flags = QLineEdit(" ".join(t.c_flags))
        self.cxx_flags = QLineEdit(" ".join(t.cxx_flags))
        self.asm_flags = QLineEdit(" ".join(t.asm_flags))
        f.addRow("Optimisation:", self.opt)
        f.addRow("", self.debug_info)
        f.addRow("C standard:", self.c_std)
        f.addRow("C++ standard:", self.cxx_std)
        f.addRow("Defines:", self.defines)
        f.addRow("Include paths:", self.includes)
        f.addRow("Extra C flags:", self.c_flags)
        f.addRow("Extra C++ flags:", self.cxx_flags)
        f.addRow("Assembler flags:", self.asm_flags)
        tabs.addTab(cc, "C / C++ / Asm")

        # Linker tab
        ld = QWidget()
        f = QFormLayout(ld)
        self.ld_script = QLineEdit(t.linker_script)
        self.ld_flags = QLineEdit(" ".join(t.ld_flags))
        self.libs = QLineEdit(" ".join(t.libraries))
        self.nano = QCheckBox("newlib-nano (--specs=nano.specs)")
        self.nano.setChecked(t.use_nano_specs)
        self.nosys = QCheckBox("system call stubs (--specs=nosys.specs)")
        self.nosys.setChecked(t.use_nosys_specs)
        self.out_dir = QLineEdit(t.output_dir)
        self.out_dir.setPlaceholderText(f"build/{t.name}")
        self.out_name = QLineEdit(t.output_name)
        self.out_name.setPlaceholderText(project.name)
        self.hex = QCheckBox("Create .hex")
        self.hex.setChecked(t.make_hex)
        self.bin = QCheckBox("Create .bin")
        self.bin.setChecked(t.make_bin)
        f.addRow("Linker script:", _path_row(self.ld_script, "Linker script", filt="Linker scripts (*.ld *.lds)",
                                             base=project.directory))
        f.addRow("Linker flags:", self.ld_flags)
        f.addRow("Libraries:", self.libs)
        f.addRow("", self.nano)
        f.addRow("", self.nosys)
        f.addRow("Output folder:", self.out_dir)
        f.addRow("Output name:", self.out_name)
        f.addRow("", self.hex)
        f.addRow("", self.bin)
        tabs.addTab(ld, "Linker / Output")

        # Debug tab
        dbg = QWidget()
        f = QFormLayout(dbg)
        d = t.debug
        self.probe = QComboBox()
        self.probe.addItem("OpenOCD", "openocd")
        self.probe.addItem("pyOCD", "pyocd")
        self.probe.addItem("Simulator (no board needed)", "simulator")
        probe = "simulator" if d.probe in ("simulator", "qemu") else d.probe
        self.probe.setCurrentIndex(max(0, self.probe.findData(probe)))
        from forgem.core.simulator import MACHINES, RENODE_PLATFORMS
        self.sim_board = QComboBox()
        self.sim_board.addItem("Automatic (best match for the device)", "")
        for p in RENODE_PLATFORMS:
            self.sim_board.addItem(f"Renode: {p.description}", p.name)
        for m in MACHINES:
            self.sim_board.addItem(f"QEMU {m.name}: {m.description} - core only", m.name)
        self.sim_board.setCurrentIndex(max(0, self.sim_board.findData(d.sim_machine)))
        self.iface = QComboBox()
        self.iface.setEditable(True)
        self.iface.addItems(INTERFACES)
        self.iface.setCurrentText(d.interface_cfg)
        self.tcfg = QLineEdit(d.target_cfg)
        self.pyocd_t = QLineEdit(d.pyocd_target)
        self.speed = QSpinBox()
        self.speed.setRange(0, 100000)
        self.speed.setSuffix(" kHz")
        self.speed.setSpecialValueText("tool default")
        self.speed.setValue(d.adapter_speed_khz)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(d.gdb_port)
        self.server_mode = QComboBox()
        self.server_mode.addItem("Start it with ForgeM", False)
        self.server_mode.addItem("Attach to a running server", True)
        self.server_mode.setCurrentIndex(1 if d.attach is True else 0)
        self.gdb_host = QLineEdit(d.gdb_host)
        self.gdb_host.setPlaceholderText("127.0.0.1")
        self.attach_load = QCheckBox("Reset and load the program after attaching")
        self.attach_load.setChecked(d.attach_load)
        self.extra = QLineEdit(" ".join(d.extra_args))
        self.svd = QLineEdit(d.svd_file)
        self.run_main = QCheckBox("Run to main() when debugging starts")
        self.run_main.setChecked(d.run_to_main)
        self.erase = QCheckBox("Erase whole chip before download")
        self.erase.setChecked(d.erase_chip)
        self.verify = QCheckBox("Verify after download")
        self.verify.setChecked(d.verify)
        self.reset = QCheckBox("Reset and run after download")
        self.reset.setChecked(d.reset_after_flash)
        f.addRow("Probe tool:", self.probe)
        f.addRow("Simulated board:", self.sim_board)
        f.addRow("OpenOCD interface:", self.iface)
        f.addRow("OpenOCD target:", self.tcfg)
        f.addRow("pyOCD target:", self.pyocd_t)
        f.addRow("Adapter speed:", self.speed)
        f.addRow("GDB server:", self.server_mode)
        f.addRow("Server host:", self.gdb_host)
        f.addRow("GDB port:", self.port)
        f.addRow("", self.attach_load)
        f.addRow("Extra tool args:", self.extra)
        f.addRow("SVD file:", _path_row(self.svd, "CMSIS-SVD file", filt="SVD (*.svd *.xml)", base=project.directory))
        f.addRow("", self.run_main)
        f.addRow("", self.erase)
        f.addRow("", self.verify)
        f.addRow("", self.reset)
        self.server_mode.currentIndexChanged.connect(self._attach_mode_changed)
        self.attach_load.toggled.connect(self._attach_mode_changed)
        self._attach_mode_changed()
        tabs.addTab(dbg, "Debug / Flash")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        _help_button(buttons, self, lambda: "debugging" if tabs.currentIndex() == 3 else "build")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)
        _attach_help(self)

    def _device_defaults(self) -> None:
        d = get_device(self.device.currentText())
        if not d:
            message.info(self, "Unknown device", "Fill in the CPU options by hand.", window_title="Device")
            return
        self.cpu.setCurrentText(core_to_gcc_cpu(d.core))
        fpu = fpu_for_core(d.core, d.fpu)
        self.fpu.setCurrentText(fpu)
        self.float_abi.setCurrentText("hard" if fpu else "soft")
        if d.openocd_target:
            self.tcfg.setText(d.openocd_target)
        if d.pyocd_target:
            self.pyocd_t.setText(d.pyocd_target)
        if d.svd_path and not self.svd.text():
            self.svd.setText(d.svd_path)

    def _attach_mode_changed(self) -> None:
        attach = self.server_mode.currentData() is True
        self.gdb_host.setEnabled(attach)
        self.attach_load.setEnabled(attach)
        self.run_main.setEnabled(not attach or self.attach_load.isChecked())

    def apply(self) -> None:
        """Copy widget values back into the target."""
        t: Target = self.target
        t.device = self.device.currentText().strip()
        t.cpu = self.cpu.currentText().strip()
        t.float_abi = self.float_abi.currentText()
        t.fpu = self.fpu.currentText().strip()
        t.optimization = self.opt.currentText().strip()
        t.debug_info = self.debug_info.isChecked()
        t.c_standard = self.c_std.currentText().strip()
        t.cxx_standard = self.cxx_std.currentText().strip()
        t.defines = _from_lines(self.defines)
        t.include_paths = _from_lines(self.includes)
        t.c_flags = self.c_flags.text().split()
        t.cxx_flags = self.cxx_flags.text().split()
        t.asm_flags = self.asm_flags.text().split()
        t.linker_script = self._rel(self.ld_script.text().strip())
        t.ld_flags = self.ld_flags.text().split()
        t.libraries = self.libs.text().split()
        t.use_nano_specs = self.nano.isChecked()
        t.use_nosys_specs = self.nosys.isChecked()
        t.output_dir = self.out_dir.text().strip()
        t.output_name = self.out_name.text().strip()
        t.make_hex = self.hex.isChecked()
        t.make_bin = self.bin.isChecked()
        d = t.debug
        d.probe = self.probe.currentData()
        d.sim_machine = self.sim_board.currentData() or ""
        d.interface_cfg = self.iface.currentText().strip()
        d.target_cfg = self.tcfg.text().strip()
        d.pyocd_target = self.pyocd_t.text().strip()
        d.adapter_speed_khz = self.speed.value()
        d.gdb_port = self.port.value()
        d.attach = self.server_mode.currentData() is True
        d.gdb_host = self.gdb_host.text().strip() or "127.0.0.1"
        d.attach_load = self.attach_load.isChecked()
        d.extra_args = self.extra.text().split()
        d.svd_file = self._rel(self.svd.text().strip())
        d.run_to_main = self.run_main.isChecked()
        d.erase_chip = self.erase.isChecked()
        d.verify = self.verify.isChecked()
        d.reset_after_flash = self.reset.isChecked()

    def _rel(self, path: str) -> str:
        """Store paths inside the project folder as relative paths."""
        if path and os.path.isabs(path) and os.path.abspath(path).startswith(self.project.directory + os.sep):
            return self.project.relpath(path)
        return path


# ----------------------------------------------------------------- settings
#: Tools › Preferences.  The name is kept for code and scripts written against 0.4.0.
from forgem.ui.preferences import PreferencesDialog as SettingsDialog  # noqa: E402,F401


# ------------------------------------------------------------- pack manager
class _Bridge(QObject):
    """Carries results from a worker thread back to the UI thread."""
    done = Signal(object, object)       # result, error
    progress = Signal(int, int)


class PackManagerDialog(QDialog):
    """Browse a public pack index, download/install packs or install a local .pack."""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("CMSIS-Pack Manager")
        self.resize(760, 560)
        self.index: list[cmsis_pack.PackIndexEntry] = []
        self.changed = False
        self.url = QLineEdit(settings.pack_index_url)
        load_btn = QPushButton("Load index")
        load_btn.clicked.connect(self._load_index)
        self.filter = QLineEdit(placeholderText="Filter packs, e.g. STM32F4, nRF52, LPC17")
        self.filter.textChanged.connect(self._fill)
        from forgem.ui.widgets import flat_tree
        self.list = flat_tree(["Vendor", "Pack", "Version"])
        self.list.setRootIsDecorated(False)
        self.list.header().setSectionResizeMode(1, QHeaderView.Stretch)
        install_btn = QPushButton("Download && install selected")
        install_btn.clicked.connect(self._install_selected)
        local_btn = QPushButton("Install local .pack file…")
        local_btn.clicked.connect(self._install_local)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.status = QLabel("Packs are ZIP files with a .pdsc device description; ForgeM reads device "
                             "memory layouts and SVD files from them.")
        self.status.setWordWrap(True)
        self.installed = QListWidget()
        self._refresh_installed()

        top = QHBoxLayout()
        top.addWidget(QLabel("Index:"))
        top.addWidget(self.url, 1)
        top.addWidget(load_btn)
        avail = QGroupBox("Available packs")
        al = QVBoxLayout(avail)
        al.addWidget(self.filter)
        al.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(install_btn)
        row.addWidget(local_btn)
        row.addStretch(1)
        al.addLayout(row)
        inst = QGroupBox("Installed packs")
        il = QVBoxLayout(inst)
        il.addWidget(self.installed)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(avail, 3)
        lay.addWidget(inst, 1)
        lay.addWidget(self.progress)
        lay.addWidget(self.status)
        lay.addWidget(buttons)

    def _refresh_installed(self) -> None:
        self.installed.clear()
        for vendor, name, ver, _folder in cmsis_pack.installed_packs():
            self.installed.addItem(f"{vendor}.{name}  {ver}")
        if not self.installed.count():
            self.installed.addItem("(none yet)")

    def _run(self, fn, on_done) -> None:
        bridge = _Bridge(self)
        bridge.done.connect(lambda res, err: on_done(res, err))
        bridge.progress.connect(self._on_progress)
        self._bridge = bridge  # keep alive

        def work() -> None:
            try:
                bridge.done.emit(fn(bridge), None)
            except Exception as exc:  # noqa: BLE001 - shown to the user
                bridge.done.emit(None, exc)

        threading.Thread(target=work, daemon=True).start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setVisible(True)
        self.progress.setMaximum(total or 0)
        self.progress.setValue(done)

    def _load_index(self) -> None:
        url = self.url.text().strip()
        self.status.setText(f"Downloading {url} …")
        tmp = os.path.join(cmsis_pack.packs_dir(), ".index.pidx")

        def fn(_b):
            cmsis_pack.download(url, tmp)
            with open(tmp, "rb") as fh:
                return cmsis_pack.parse_pidx(fh.read())

        def done(res, err) -> None:
            if err:
                self.status.setText(f"Could not load the index: {err}")
                return
            self.index = res
            self.status.setText(f"{len(res)} packs in the index.")
            self._fill()

        self._run(fn, done)

    def _fill(self) -> None:
        text = self.filter.text().lower()
        self.list.clear()
        for e in self.index:
            if text and text not in f"{e.vendor}.{e.name}".lower():
                continue
            it = QTreeWidgetItem([e.vendor, e.name, e.version])
            it.setData(0, Qt.UserRole, e)
            self.list.addTopLevelItem(it)

    def _install_selected(self) -> None:
        item = self.list.currentItem()
        if not item:
            self.status.setText("Select a pack first (load the index, then filter).")
            return
        entry: cmsis_pack.PackIndexEntry = item.data(0, Qt.UserRole)
        dest = os.path.join(cmsis_pack.packs_dir(), ".downloads", os.path.basename(entry.pack_url))
        self.status.setText(f"Downloading {entry.pack_url} …")

        def fn(b):
            cmsis_pack.download(entry.pack_url, dest, progress=lambda d, t: b.progress.emit(d, t), timeout=300)
            return cmsis_pack.install_pack(dest)

        self._run(fn, self._installed)

    def _install_local(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Install CMSIS-Pack", os.path.expanduser("~"), "Packs (*.pack *.zip)")
        if path:
            self.status.setText(f"Installing {path} …")
            self._run(lambda _b: cmsis_pack.install_pack(path), self._installed)

    def _installed(self, info, err) -> None:
        self.progress.setVisible(False)
        if err:
            self.status.setText(f"Installation failed: {err}")
            return
        self.changed = True
        svds = sum(1 for d in info.devices if d.svd_path)
        self.status.setText(f"Installed {info.full_name}: {len(info.devices)} device(s), {svds} with an SVD file. "
                            "They now appear in the New Project wizard and Project Options.")
        self._refresh_installed()
