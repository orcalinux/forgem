"""Evidence-based target context. Unknown hardware resources stay unknown."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTreeWidgetItem, QVBoxLayout

from forgem.core.devices import get_device
from forgem.ui.widgets import flat_tree, style_button_box


class CapabilityDialog(QDialog):
    def __init__(self, project, toolchain, hub, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Target Capabilities")
        self.resize(760, 500)
        self.tree = flat_tree(["Capability", "Evidence / prerequisite"])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 190)
        rows = []
        if project:
            target = project.target()
            device = get_device(target.device)
            rows.append(("Target", f"{target.device or target.cpu} / {target.name}; probe: {target.debug.probe}"))
            rows.append(("Build", "Toolchain detected" if toolchain.can_build else "Install/configure GCC and objcopy"))
            rows.append(("Debug", "GDB detected; target connection unverified" if toolchain.gdb else "GDB not detected"))
            rows.append(("Flash", "Requires a connected supported probe and target; not physically verified"))
            if device:
                rows += [(region.name, f"0x{region.start:08X} · {region.size:,} B · {region.access}")
                         for region in [device.flash, device.ram, *device.extra_ram]]
            rows.append(("Peripheral metadata", "SVD configured" if target.debug.svd_file else "Load a matching SVD"))
            try:
                from forgem.core.simulator import plan_simulation, SimulatorError
                plan = plan_simulation(project, target, toolchain)
                rows.append(("Simulation", f"{plan.backend}: {plan.description}; requires launching to verify"))
            except (ValueError, OSError, SimulatorError) as exc:
                rows.append(("Simulation", str(exc)))
            rows.append(("Live sampled memory", f"Available through {hub.channel[0]}" if hub.available else hub.why_unavailable()))
        else:
            rows.append(("Project", "Open a project to inspect the target context"))
        rows += [
            ("Hardware breakpoints", "Probe/target resource count unknown until queried; GDB insertion can fail"),
            ("Hardware watchpoints", "No capability-aware GUI configuration in this release"),
            ("FreeRTOS", "Requires compatible kernel debug symbols; verified by snapshot reader, not target name"),
            ("SWO / ITM / DWT", "No verified ForgeM acquisition/decoder pipeline; planned"),
            ("ETM / coverage", "No instruction-trace integration; specialized hardware and validation required"),
        ]
        for name, description in rows:
            item = QTreeWidgetItem([name, description])
            item.setToolTip(1, description)
            self.tree.addTopLevelItem(item)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        style_button_box(buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Detected software and metadata are not proof of physical target support."))
        layout.addWidget(self.tree, 1)
        layout.addWidget(buttons)
