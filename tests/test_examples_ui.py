"""FreeRTOS example template, new CLI commands, the start page and the RTOS view (offscreen)."""

import os

import pytest

from forgem.cli import main
from forgem.core import templates
from forgem.core.devices import BUILTIN_DEVICES
from forgem.core.project import Project

KERNEL = ["tasks.c", "list.c", "queue.c", "timers.c", "event_groups.c"]


@pytest.fixture
def fake_freertos_pack(isolated_config):
    """A stand-in with the FreeRTOS kernel's file layout (contents are placeholders)."""
    root = isolated_config / "packs" / "ARM" / "CMSIS-FreeRTOS" / "10.5.1" / "Source"
    for f in KERNEL:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text(f"/* {f} */\n")
    (root / "include").mkdir()
    for h in ("FreeRTOS.h", "task.h", "queue.h"):
        (root / "include" / h).write_text("/* header */\n")
    for port in ("ARM_CM0", "ARM_CM3", "ARM_CM4F", "ARM_CM7/r0p1"):
        d = root / "portable" / "GCC" / port
        d.mkdir(parents=True)
        (d / "port.c").write_text(f"/* {port} */\n")
        (d / "portmacro.h").write_text("/* portmacro */\n")
    (root / "portable" / "MemMang").mkdir(parents=True)
    (root / "portable" / "MemMang" / "heap_4.c").write_text("/* heap_4 */\n")
    (root / "LICENSE.md").write_text("MIT\n")
    return root


@pytest.mark.parametrize("cpu,abi,port", [("cortex-m0plus", "soft", "ARM_CM0"), ("cortex-m3", "soft", "ARM_CM3"),
                                          ("cortex-m4", "hard", "ARM_CM4F"), ("cortex-m4", "soft", "ARM_CM3"),
                                          ("cortex-m7", "hard", "ARM_CM7/r0p1")])
def test_freertos_port_choice(cpu, abi, port):
    assert templates.freertos_port(cpu, abi) == port
    with pytest.raises(ValueError):
        templates.freertos_port("cortex-a9", "hard")


def test_freertos_config_follows_the_chip():
    f1 = templates.freertos_config_h(BUILTIN_DEVICES["STM32F103C8"])
    assert "configCPU_CLOCK_HZ                      (8000000UL)" in f1 and "configPRIO_BITS                         4" in f1
    nrf = templates.freertos_config_h(BUILTIN_DEVICES["nRF52832"])
    assert "(64000000UL)" in nrf and "configPRIO_BITS                         3" in nrf
    assert "configRECORD_STACK_HIGH_ADDRESS         1" in nrf    # exact stack sizes for the RTOS view
    assert templates.reset_clock_hz(BUILTIN_DEVICES["STM32F407VG"]) == 16_000_000
    assert "16000000u" in templates.main_c(BUILTIN_DEVICES["STM32F407VG"])   # blinky uses the reset clock


def test_create_freertos_example(tmp_path, fake_freertos_pack):
    p = templates.create_project(str(tmp_path / "rtos"), "rtos", "STM32F407VG", example="freertos")
    group = p.group("FreeRTOS").files
    assert [f for f in group if not f.startswith("freertos/port/")] == [f"freertos/{f}" for f in KERNEL] + \
        ["freertos/heap_4.c"]
    assert "freertos/port/port.c" in group
    assert (tmp_path / "rtos" / "freertos" / "port" / "port.c").read_text() == "/* ARM_CM4F */\n"
    assert (tmp_path / "rtos" / "freertos" / "LICENSE.md").is_file()
    assert (tmp_path / "rtos" / "inc" / "FreeRTOSConfig.h").is_file()
    main_c = (tmp_path / "rtos" / "src" / "main.c").read_text()
    assert "vTaskStartScheduler" in main_c and '"Consumer"' in main_c
    for t in p.targets:
        assert "freertos/include" in t.include_paths and "freertos/port" in t.include_paths
    assert Project.load(p.path).to_dict() == p.to_dict()


def test_freertos_example_needs_the_pack(tmp_path):
    with pytest.raises(ValueError, match="ARM.CMSIS-FreeRTOS"):
        templates.create_project(str(tmp_path / "x"), "x", "STM32F103C8", example="freertos")
    with pytest.raises(ValueError, match="unknown example"):
        templates.create_project(str(tmp_path / "y"), "y", "STM32F103C8", example="nope")


def test_cli_new_example_simulator_and_tools(tmp_path, fake_freertos_pack, capsys):
    assert main(["new", str(tmp_path / "d"), "--device", "nRF52832", "--example", "freertos",
                 "--probe", "simulator"]) == 0
    p = Project.load(str(tmp_path / "d" / "d.forgem"))
    assert p.target().debug.probe == "simulator" and p.group("FreeRTOS")
    assert main(["tools", "list"]) == 0
    out = capsys.readouterr().out
    assert "qemu" in out and "renode" in out and "Simulator:" in out
    assert main(["tools", "install", "nonsense"]) == 2


# ------------------------------------------------------------------ GUI
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_start_page_cards_search_and_remove(app, tmp_path):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    s = Settings()
    for name, dev in (("alpha", "STM32F103C8"), ("beta", "nRF52832")):
        s.add_recent(templates.create_project(str(tmp_path / name), name, dev).path)
    s.recent_projects.append(str(tmp_path / "gone" / "gone.forgem"))
    w = MainWindow(s)
    w.show()
    for _ in range(5):          # panels are hidden once the window is on screen
        app.processEvents()
    page = w.start_page
    page.refresh(s.recent_projects, [("GCC", True), ("Simulator", False)])
    assert w.centre.currentWidget() is page
    assert not any(d.isVisible() for d in w.docks.values())     # the start page gets the whole window
    assert len(page.cards) == 3
    gone = page.cards[2]
    # A missing project is dimmed and marked, but stays actionable: disabling the card also
    # disabled its × button, which left missing projects stuck in the list.
    assert gone.missing and gone.property("missing") is True and gone.remove_button.isEnabled()
    assert "no longer exists" in gone.toolTip()
    assert not any(c.missing or c.property("missing") for c in page.cards[:2])
    page.search.setText("nrf52")
    assert [c.isVisibleTo(page) for c in page.cards] == [True, False, False]
    page.search.clear()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QTest.mouseClick(gone.remove_button, Qt.LeftButton)          # the ×, not the card behind it
    app.processEvents()
    assert QApplication.activeModalWidget() is None             # no "Project not found" prompt
    assert len(page.cards) == 2 and str(tmp_path / "gone" / "gone.forgem") not in s.recent_projects
    page.cards[0].clicked.emit()                                 # opens the project
    for _ in range(5):
        app.processEvents()
    assert w.project is not None and w.project.name == "beta"
    assert w.docks["project"].isVisible() and w.docks["rtos"] is not None
    w.close()


def test_rtos_view_renders_snapshot(app):
    from forgem.debug.freertos import RtosSnapshot, RtosTask
    from forgem.ui.debug_views import RtosView
    v = RtosView()
    snap = RtosSnapshot(present=True, running=True, tick=12345, tick_rate_hz=1000, current="Blink", tasks=[
        RtosTask("Blink", "Running", 1, 0x20000100, 0x20001000, 0x20001100, 512, False, 300),
        RtosTask("Consumer", "Blocked", 3, 0x20000200, 0x20002000, 0x20002300, 1024, True, 20),
        RtosTask("Sleeper", "Suspended", 1, 0x20000300),
    ])
    v.show_snapshot(snap)
    assert v.tick_label.text() == "12,345" and "12.345 s" in v.uptime.text()
    assert v.tree.topLevelItemCount() == 3
    it = v.tree.topLevelItem(1)
    assert it.text(1) == "● Blocked" and it.text(4) == "20 B"
    from forgem.ui.debug_views import STACK_ROLE
    assert it.data(3, STACK_ROLE) == (1004, 1024, True) and "close to overflowing" in it.toolTip(3)
    v.tree.grab()                                   # the stack bar paints inside its cell
    assert v.tree.topLevelItem(2).text(3) == "size unknown"
    v.show_snapshot(RtosSnapshot(notes=["no FreeRTOS kernel symbols"]))
    assert "freertos kernel" in (v.status_text.text() + v.hint.text()).lower()
