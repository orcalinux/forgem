"""Arm GCC → QEMU Cortex-M → real GDB/MI → production breakpoint owner."""

import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

import pytest


FIRMWARE = """
#include <stdint.h>
volatile uint32_t counter;
__attribute__((noinline)) static void work(uint32_t value) {
    counter = value;
}
int main(void) {
    for (uint32_t value = 1;; ++value) {
        work(value);
    }
}
"""


def test_real_gdb_synchronizes_breakpoint_configuration(tmp_path):
    from test_debugger_variables import _find_qemu
    from forgem.core import builder
    from forgem.core.settings import Settings
    from forgem.core.templates import create_project
    from forgem.core.toolchain import detect
    from forgem.debug.breakpoints import BreakpointSpec
    from forgem.debug.gdb_controller import GdbProcess
    from forgem.ui.breakpoint_manager import BreakpointManager
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    tools = detect(Settings())
    qemu = _find_qemu()
    gdb = tools.gdb or shutil.which("gdb-multiarch")
    if not (tools.can_build and qemu and gdb):
        pytest.skip("Arm GCC, real GDB and QEMU are required")
    app = QApplication.instance() or QApplication([])
    project = create_project(str(tmp_path / "breakpoint-fw"), "breakpoint-fw", "STM32F407VG",
                             probe="simulator", with_release=False)
    project.target().optimization = "-O0"
    source = Path(project.abspath("src/main.c"))
    source.write_text(FIRMWARE)
    build = builder.build(project, tools, lambda *_args: None)
    assert build.success
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    process = subprocess.Popen([qemu, "-machine", "netduino2", "-display", "none", "-monitor", "none",
                                "-serial", "null", "-S", "-gdb", f"tcp:127.0.0.1:{port}",
                                "-kernel", project.elf_path()],
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    debugger = None
    manager = BreakpointManager()
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                assert process.poll() is None, process.stderr.read().decode()
                assert time.monotonic() < deadline
                time.sleep(0.02)
        debugger = GdbProcess([gdb, "-q", "-nx", "--interpreter=mi2", project.elf_path()])
        assert debugger.call(f"-target-select extended-remote 127.0.0.1:{port}").cls == "connected"

        class Session(QObject):
            stateChanged = Signal(str)
            stopped = Signal(dict)

        session = Session()
        session.ctl = debugger.ctl
        from conftest import available_capability
        session.state = "stopped"                       # halted after -target-select
        session.capability_status = available_capability
        stops = []

        def stopped(results):
            stops.append(results)
            session.state = "stopped"
            session.stateChanged.emit("stopped")
            session.stopped.emit(results)

        def running():
            session.state = "running"
            session.stateChanged.emit("running")

        session.ctl.on("running", running)
        session.ctl.on("stopped", stopped)
        main = BreakpointSpec(kind="function", expression="main", temporary=True)
        work = BreakpointSpec(kind="function", expression="work", enabled=False, condition="value == 3")
        manager.add(main)
        manager.add(work)
        manager.attach(session)
        ready = []
        manager.install_startup(lambda: ready.append(True))

        def wait(predicate, seconds=10):
            deadline = time.monotonic() + seconds
            while not predicate() and time.monotonic() < deadline:
                debugger.pump(0.01)
                app.processEvents()
            assert predicate(), (session.ctl.sent[-12:], manager.summary())

        wait(lambda: bool(ready))
        assert manager.summary()["installed"] == 2
        debugger.call("-exec-continue")
        wait(lambda: len(stops) == 1)
        wait(lambda: main.id not in manager.specs)
        number = manager.installed[work.id].number
        manager.edit(work.id, enabled=True)
        wait(lambda: not manager._busy)
        assert debugger.call("-break-list").results["BreakpointTable"]["body"][0]["enabled"] == "y"
        debugger.call("-exec-continue")
        wait(lambda: len(stops) == 2)
        assert debugger.call("-data-evaluate-expression value").results["value"] == "3"
        wait(lambda: manager.installed[work.id].hits >= 1)
        manager.edit(work.id, condition="value == 6", ignore_count=1)
        wait(lambda: not manager._busy)
        row = debugger.call("-break-info " + number).results["BreakpointTable"]["body"][0]
        assert row["cond"] == "value == 6" and row["ignore"] == "1"
        manager.edit(work.id, condition="this_is_not_declared")
        wait(lambda: not manager._busy)
        assert manager.specs[work.id].condition == "value == 6"
        assert manager.status(work.id) == "error"
        manager.edit(work.id, condition="", ignore_count=0, enabled=False)
        wait(lambda: not manager._busy)
        address = manager.installed[work.id].address
        hardware = BreakpointSpec(kind="address", expression=address, hardware=True)
        manager.add(hardware)
        wait(lambda: not manager._busy)
        assert manager.status(hardware.id) == "installed", manager.installed[hardware.id].error
        manager.remove(hardware.id)
        wait(lambda: hardware.id not in manager.installed)
        watch = BreakpointSpec(kind="watch", expression="counter")
        manager.add(watch)
        wait(lambda: not manager._busy)
        assert manager.status(watch.id) == "installed", manager.installed[watch.id].error
        debugger.call("-exec-continue")
        wait(lambda: len(stops) == 3)
        assert stops[-1]["reason"] == "watchpoint-trigger"
        manager.remove(watch.id)
        wait(lambda: watch.id not in manager.installed)
        missing = BreakpointSpec(kind="function", expression="function_not_linked")
        manager.add(missing)
        wait(lambda: not manager._busy)
        assert manager.status(missing.id) == "pending"
        line = next(index for index, text in enumerate(FIRMWARE.splitlines(), 1) if "work(value)" in text)
        manager.run_to(str(source), line)
        wait(lambda: len(stops) == 4)
        wait(lambda: not manager._run_to and not manager._busy)
        assert not any(spec.temporary for spec in manager.specs.values())
        saved = manager.save(project.directory)
        manager.detach()
        manager.restore(saved, project.directory)
        assert not manager.installed and manager.summary()["total"] == 2
        assert not manager.specs[work.id].enabled
    finally:
        manager.detach()
        manager.deleteLater()
        if debugger is not None:
            debugger.close()
        process.terminate()
        process.wait(timeout=5)
