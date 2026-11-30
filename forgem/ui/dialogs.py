"""Dialogs: New Project, Project Options, Settings and the CMSIS-Pack manager."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QApplication, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QSpinBox, QTabWidget,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.ui import message
from forgem.core import toolchain as toolchain_mod
from forgem.core.devices import all_devices, core_to_gcc_cpu, fpu_for_core, get_device
from forgem.core.project import Project, Target
from forgem.core.settings import Settings
from forgem.packs import cmsis_pack

INTERFACES = ["interface/stlink.cfg", "interface/cmsis-dap.cfg", "interface/jlink.cfg",
              "interface/picoprobe.cfg", "interface/ftdi/olimex-arm-usb-ocd-h.cfg", "interface/raspberrypi-swd.cfg"]
OPT_LEVELS = ["-O0", "-Og", "-O1", "-O2", "-O3", "-Os", "-Oz", "-Ofast"]
CPUS = ["cortex-m0", "cortex-m0plus", "cortex-m1", "cortex-m3", "cortex-m4", "cortex-m7", "cortex-m23",
        "cortex-m33", "cortex-m55"]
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
        self.devices = all_devices()
        for n, d in self.devices.items():
            self.device.addItem(f"{n}   —   {d.vendor}", n)
        self.device.setCurrentIndex(max(0, self.device.findData("STM32F103C8")))
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.RichText)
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
        self.probe.currentIndexChanged.connect(lambda: self.interface.setEnabled(self.probe.currentData() == "openocd"))
        form = QFormLayout()
        form.addRow("Project name:", self.name)
        form.addRow("Create in folder:", _path_row(self.location, "Parent folder", directory=True))
        form.addRow("Device:", self.device)
        form.addRow("", self.info)
        form.addRow("Debug probe tool:", self.probe)
        form.addRow("Probe interface:", self.interface)
        form.addRow("Start from:", self.example)
        form.addRow("", self.release)
        note = QLabel("ForgeM writes a C startup file, a GNU linker script and a small main.c for the device. "
                      "Nothing is copied from vendor SDKs.")
        note.setWordWrap(True)
        note.setProperty("role", "muted")
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Create")
        _help_button(buttons, self, "first-project")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(note)
        lay.addStretch(1)
        lay.addWidget(buttons)
        self._update_info()
        _attach_help(self)

    def _update_info(self) -> None:
        d = self.devices.get(self.device.currentData())
        if not d:
            return
        fpu = {"none": "no FPU", "sp": "single-precision FPU", "dp": "double-precision FPU"}.get(d.fpu, d.fpu)
        self.info.setText(
            f"<b>{d.core}</b>, {fpu}, up to {d.clock_hz // 1_000_000 or '?'} MHz<br>"
            f"Flash {d.flash.size // 1024} KiB @ 0x{d.flash.start:08X} &nbsp; RAM {d.ram.size // 1024} KiB @ "
            f"0x{d.ram.start:08X}<br><i>{d.notes}</i>")

    @property
    def project_dir(self) -> str:
        return os.path.join(os.path.expanduser(self.location.text().strip()), self.name.text().strip())

    def accept(self) -> None:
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
        f.addRow("GDB port:", self.port)
        f.addRow("Extra tool args:", self.extra)
        f.addRow("SVD file:", _path_row(self.svd, "CMSIS-SVD file", filt="SVD (*.svd *.xml)", base=project.directory))
        f.addRow("", self.run_main)
        f.addRow("", self.erase)
        f.addRow("", self.verify)
        f.addRow("", self.reset)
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
class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("ForgeM Settings")
        self.resize(700, 620)
        s = settings
        tabs = QTabWidget()

        tools = QWidget()
        f = QFormLayout(tools)
        self.tc_dir = QLineEdit(s.toolchain_dir)
        self.tc_dir.setPlaceholderText("auto-detect (PATH and common folders)")
        self.prefix = QLineEdit(s.toolchain_prefix)
        self.gdb = QLineEdit(s.gdb_path)
        self.gdb.setPlaceholderText("auto: arm-none-eabi-gdb, gdb-multiarch")
        self.openocd = QLineEdit(s.openocd_path)
        self.openocd.setPlaceholderText("auto")
        self.ocd_scripts = QLineEdit(s.openocd_scripts_dir)
        self.pyocd = QLineEdit(s.pyocd_path)
        self.pyocd.setPlaceholderText("auto")
        self.jobs = QSpinBox()
        self.jobs.setRange(0, 128)
        self.jobs.setSpecialValueText("number of CPUs")
        self.jobs.setValue(s.parallel_jobs)
        self.save_first = QCheckBox("Save open files before building")
        self.save_first.setChecked(s.save_before_build)
        f.addRow("Toolchain folder:", _path_row(self.tc_dir, "Folder containing arm-none-eabi-gcc", directory=True))
        f.addRow("Tool prefix:", self.prefix)
        f.addRow("GDB:", _path_row(self.gdb, "GDB executable"))
        f.addRow("OpenOCD:", _path_row(self.openocd, "OpenOCD executable"))
        f.addRow("OpenOCD scripts:", _path_row(self.ocd_scripts, "OpenOCD scripts folder", directory=True))
        f.addRow("pyOCD:", _path_row(self.pyocd, "pyOCD executable"))
        self.renode = QLineEdit(s.renode_path)
        self.renode.setPlaceholderText("auto (Tools › Install Simulators)")
        self.qemu = QLineEdit(s.qemu_path)
        self.qemu.setPlaceholderText("auto (Tools › Install Simulators)")
        f.addRow("Renode:", _path_row(self.renode, "Renode program"))
        f.addRow("QEMU:", _path_row(self.qemu, "qemu-system-arm program"))
        f.addRow("Parallel jobs:", self.jobs)
        f.addRow("", self.save_first)
        detect_btn = QPushButton("Detect tools now")
        detect_btn.clicked.connect(self._detect)
        f.addRow("", detect_btn)
        from forgem.ui.widgets import flat_tree
        self.found = flat_tree(["Tool", "Found at"])
        self.found.setRootIsDecorated(False)
        self.found.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.found.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.found.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        f.addRow(self.found)
        from PySide6.QtWidgets import QFrame, QScrollArea
        tools_page = QScrollArea()
        tools_page.setObjectName("settingsScroll")
        tools_page.setWidgetResizable(True)
        tools_page.setFrameShape(QFrame.NoFrame)
        tools_page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tools_page.setWidget(tools)
        tabs.addTab(tools_page, "Toolchain")

        ui = QWidget()
        f = QFormLayout(ui)
        from forgem.ui.themes import CHOICES
        self.theme = QComboBox()
        for key, label in CHOICES:
            self.theme.addItem(label, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(s.theme)))
        self.ui_scale = QComboBox()
        for percent in sorted({100, 110, 125, 150, 175, s.ui_scale}):
            self.ui_scale.addItem(f"{percent}%", percent)
        self.ui_scale.setCurrentIndex(self.ui_scale.findData(s.ui_scale))
        self.font_family = QComboBox()
        self.font_family.setEditable(True)
        families = sorted(family for family in QFontDatabase.families()
                          if QFontDatabase.isFixedPitch(family))
        self.font_family.addItems(families)
        self.font_family.setCurrentText(s.editor_font_family)
        self.font_family.setAccessibleName("Editor font family")
        self.font_family.setToolTip("Installed fixed-pitch fonts, including Nerd Fonts. You may enter a family name.")
        self.font_size = QSpinBox()
        self.font_size.setRange(6, 40)
        self.font_size.setValue(s.editor_font_size)
        self.editor_zoom = QSpinBox()
        self.editor_zoom.setRange(60, 250)
        self.editor_zoom.setSingleStep(10)
        self.editor_zoom.setSuffix("%")
        self.editor_zoom.setValue(s.editor_zoom)
        self.tab_width = QSpinBox()
        self.tab_width.setRange(1, 16)
        self.tab_width.setValue(s.tab_width)
        self.pack_index = QLineEdit(s.pack_index_url)
        f.addRow("Theme:", self.theme)
        f.addRow("Interface size:", self.ui_scale)
        restart = QLabel("Text, icons and panels together. Takes effect the next time ForgeM starts.")
        restart.setProperty("role", "muted")
        restart.setWordWrap(True)
        f.addRow("", restart)
        f.addRow("Editor font:", self.font_family)
        f.addRow("Font size:", self.font_size)
        f.addRow("Editor zoom:", self.editor_zoom)
        f.addRow("Tab width:", self.tab_width)
        f.addRow("Pack index URL:", self.pack_index)
        tabs.addTab(ui, "Appearance")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        _help_button(buttons, self, lambda: "toolchains" if tabs.currentIndex() == 0 else "appearance")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)
        self._detect()
        self._fit_to_screen(tools)
        _attach_help(self)

    def _fit_to_screen(self, page: QWidget) -> None:
        """Open tall enough to show every detected tool, but never taller than the screen."""
        wanted = page.sizeHint().height() + 120
        screen = self.screen() or (self.parentWidget().screen() if self.parentWidget() else None)
        limit = int(screen.availableGeometry().height() * 0.9) if screen else wanted
        self.resize(max(700, page.sizeHint().width() + 48), max(480, min(wanted, limit)))

    def _collect(self) -> Settings:
        s = Settings(**{k: getattr(self.settings, k) for k in self.settings.__dataclass_fields__})
        s.toolchain_dir = self.tc_dir.text().strip()
        s.toolchain_prefix = self.prefix.text().strip() or "arm-none-eabi-"
        s.gdb_path = self.gdb.text().strip()
        s.openocd_path = self.openocd.text().strip()
        s.openocd_scripts_dir = self.ocd_scripts.text().strip()
        s.pyocd_path = self.pyocd.text().strip()
        s.renode_path = self.renode.text().strip()
        s.qemu_path = self.qemu.text().strip()
        s.parallel_jobs = self.jobs.value()
        s.save_before_build = self.save_first.isChecked()
        s.theme = self.theme.currentData()
        s.ui_scale = self.ui_scale.currentData()
        s.editor_font_family = self.font_family.currentText().strip() or "Monospace"
        s.editor_font_size = self.font_size.value()
        s.editor_zoom = self.editor_zoom.value()
        s.tab_width = self.tab_width.value()
        s.pack_index_url = self.pack_index.text().strip()
        return s

    def _detect(self) -> None:
        tc = toolchain_mod.detect(self._collect())
        self.found.clear()
        for name, path in tc.summary():
            it = QTreeWidgetItem([name, path])
            if path == "not found":
                it.setForeground(1, Qt.gray)
            it.setToolTip(1, path)
            self.found.addTopLevelItem(it)
        rows = self.found.topLevelItemCount()
        row = self.found.sizeHintForRow(0) if rows else self.found.fontMetrics().height() + 8
        frame = self.found.frameWidth() * 2
        self.found.setFixedHeight(self.found.header().sizeHint().height() + row * max(rows, 1) + frame + 2)

    def result_settings(self) -> Settings:
        return self._collect()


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
