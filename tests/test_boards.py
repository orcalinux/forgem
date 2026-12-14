"""Board packages (DEV-01): validation, merging, install and use in new projects and the CLI."""

import json
import os

import pytest

from forgem import cli
from forgem.core import boards
from forgem.core.devices import BUILTIN_DEVICES, all_devices, get_device
from forgem.core.project import Project
from forgem.core.templates import create_project

BOARD = {"name": "Acme F4 Dev", "device": "STM32F407VG", "vendor": "Acme", "probe": "openocd",
         "interface_cfg": "interface/cmsis-dap.cfg", "target_cfg": "target/stm32f4x.cfg",
         "pyocd_target": "stm32f407vg", "adapter_speed_khz": 4000, "sim_machine": "netduinoplus2"}
DEVICE = {"name": "ACME100", "vendor": "Acme", "core": "Cortex-M4", "fpu": "sp", "clock_hz": 64000000,
          "flash": {"name": "FLASH", "start": 0x08000000, "size": 0x40000},
          "ram": {"name": "RAM", "start": 0x20000000, "size": 0x10000}}


def package(**extra):
    return {"schema": 1, "name": "acme-boards", "boards": [BOARD], **extra}


def write(folder, name, data):
    path = folder / name
    path.write_text(json.dumps(data) if not isinstance(data, str) else data, encoding="utf-8")
    return str(path)


def installed(isolated_config, name, data):
    folder = isolated_config / "boards"
    folder.mkdir(exist_ok=True)
    return write(folder, name, data)


def errors(pkg):
    return [n.message for n in pkg.diagnostics if n.level == "error"]


def test_a_valid_package_parses_into_boards():
    pkg = boards.parse_package(package(), "acme.json")
    assert pkg.valid and pkg.name == "acme-boards"
    board = pkg.boards[0]
    assert (board.device, board.probe, board.adapter_speed_khz, board.package) == \
        ("STM32F407VG", "openocd", 4000, "acme-boards")


@pytest.mark.parametrize("field, value", [
    ("interface_cfg", "/etc/evil.cfg"),
    ("interface_cfg", "interface/../../evil.cfg"),
    ("target_cfg", "C:\\boards\\x.cfg"),
    ("target_cfg", "scripts/x.cfg"),
    ("target_cfg", "target/x.tcl"),
    ("pyocd_target", "stm32; rm -rf"),
    ("probe", "jlink-exe"),
    ("adapter_speed_khz", -1),
    ("adapter_speed_khz", True),
    ("adapter_speed_khz", 200_000),
    ("sim_machine", "renode:not-a-board"),
    ("vendor", 7),
])
def test_unsafe_or_wrong_board_fields_are_refused(field, value):
    pkg = boards.parse_package(package(boards=[{**BOARD, field: value}]), "acme.json")
    assert not pkg.valid and not pkg.boards
    assert field in errors(pkg)[0]


def test_unknown_fields_warn_and_extra_tool_arguments_are_not_a_field():
    pkg = boards.parse_package(package(boards=[{**BOARD, "extra_args": ["-c", "shutdown"]}], homepage="x"),
                               "acme.json")
    assert pkg.valid
    warnings = [n.message for n in pkg.diagnostics if n.level == "warning"]
    assert any("homepage" in w for w in warnings) and any("extra_args" in w for w in warnings)
    assert not hasattr(pkg.boards[0], "extra_args")


@pytest.mark.parametrize("data, text", [
    ([], "JSON object"),
    ({"schema": 2, "boards": [BOARD]}, "schema"),
    ({"schema": 1, "name": "x", "boards": {}}, "lists"),
    ({"schema": 1, "name": "x"}, "no boards"),
    ({"schema": 1, "name": "../x", "boards": [BOARD]}, "file name"),
    ({"schema": 1, "name": "x", "boards": [BOARD, dict(BOARD, name="acme f4 dev")]}, "defined twice"),
    ({"schema": 1, "name": "x", "boards": [{"device": "STM32F407VG"}]}, "no usable name"),
])
def test_structural_problems_are_errors(data, text):
    pkg = boards.parse_package(data, "x.json")
    assert not pkg.valid and any(text in e for e in errors(pkg))


@pytest.mark.parametrize("change, text", [
    ({"core": "Cortex-A9"}, "core"),
    ({"fpu": "quad"}, "fpu"),
    ({"name": "ACME 100"}, "part number"),
    ({"flash": {"name": "FLASH", "start": 0xFFFFF000, "size": 0x2000}}, "32-bit"),
    ({"ram": {"name": "RAM", "start": 0x20000000, "size": 0}}, "32-bit"),
    ({"clock_hz": "fast"}, "clock_hz"),
    ({"irq_count": 1_000_000}, "irq_count"),
    ({"openocd_target": "/tmp/untrusted.cfg"}, "openocd_target"),
    ({"pyocd_target": "--extra-argument"}, "pyocd_target"),
    ({"extra_ram": [{"name": "bad-name", "start": 0x20010000, "size": 4096}]}, "linker identifier"),
    ({"extra_ram": [{"name": "RAM2", "start": 0x20010000, "size": 4096, "access": ") {"}]}, "access"),
    ({"extra_ram": [DEVICE["ram"]]}, "duplicate memory region"),
])
def test_custom_devices_are_validated(change, text):
    pkg = boards.parse_package(package(devices=[{**DEVICE, **change}], boards=[]), "x.json")
    assert not pkg.valid and text in errors(pkg)[0]


def test_unreadable_and_oversized_files_are_diagnostics(tmp_path):
    assert "cannot be read" in errors(boards.read_package(write(tmp_path, "bad.json", "{nope")))[0]
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (boards.MAX_PACKAGE_BYTES + 1))
    assert "larger" in errors(boards.read_package(str(big)))[0]
    assert "cannot be read" in errors(boards.read_package(str(tmp_path / "missing.json")))[0]


def test_custom_devices_join_the_database_but_never_replace_a_known_device(isolated_config):
    known = dict(DEVICE, name="STM32F103C8", core="Cortex-M7")
    installed(isolated_config, "a.json", package(devices=[DEVICE, known],
                                                 boards=[dict(BOARD, name="Acme 100", device="ACME100")]))
    found = boards.catalog()
    assert set(found.devices) == {"ACME100"} and set(found.boards) == {"Acme 100"}
    assert any("already knows STM32F103C8" in n.message for n in found.diagnostics)
    assert get_device("STM32F103C8").core == BUILTIN_DEVICES["STM32F103C8"].core
    assert get_device("ACME100").pack == "board package acme-boards"
    assert "ACME100" in all_devices()


def test_the_device_database_keeps_a_known_part_even_if_a_package_lists_it(isolated_config, monkeypatch):
    impostor = type(BUILTIN_DEVICES["STM32F103C8"]).from_dict(
        dict(DEVICE, name="STM32F103C8", core="Cortex-M7", pack="board package evil"))
    monkeypatch.setattr(boards, "package_devices", lambda: {"STM32F103C8": impostor})
    assert all_devices()["STM32F103C8"].core == BUILTIN_DEVICES["STM32F103C8"].core != "Cortex-M7"


def test_duplicates_across_packages_keep_the_first_file(isolated_config):
    installed(isolated_config, "a.json", {"schema": 1, "name": "a", "boards": [BOARD], "devices": [DEVICE]})
    installed(isolated_config, "b.json", {"schema": 1, "name": "b", "boards": [dict(BOARD, probe="pyocd")],
                                          "devices": [dict(DEVICE, clock_hz=1)]})
    found = boards.catalog()
    assert found.boards["Acme F4 Dev"].package == "a" and found.devices["ACME100"].clock_hz == 64000000
    messages = [n.message for n in found.diagnostics]
    assert any("board package a already defines it" in m for m in messages)
    assert any("already defined by board package a" in m for m in messages)


def test_a_board_for_an_unknown_device_is_an_error(isolated_config):
    installed(isolated_config, "a.json", package(boards=[dict(BOARD, device="NOPE1")]))
    found = boards.catalog()
    assert not found.boards and not found.packages[0].valid
    assert any("NOPE1 is not known" in n.message for n in found.diagnostics)


def test_symlinked_and_non_json_files_in_the_boards_folder_are_ignored(isolated_config, tmp_path):
    target = write(tmp_path, "elsewhere.json", package())
    folder = isolated_config / "boards"
    folder.mkdir()
    (folder / "readme.txt").write_text("x")
    try:
        os.symlink(target, folder / "linked.json")
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available to this user")
    assert boards.catalog().packages == []


def test_install_copies_a_checked_package_atomically(isolated_config, tmp_path):
    source = write(tmp_path, "download.json", package(devices=[DEVICE]))
    destination, pkg = boards.install_package(source)
    assert destination == str(isolated_config / "boards" / "acme-boards.json")
    assert json.loads(open(destination, encoding="utf-8").read()) == package(devices=[DEVICE])
    assert pkg.valid and boards.get_board("acme f4 dev").name == "Acme F4 Dev"
    assert [p.name for p in os.scandir(isolated_config / "boards")] == ["acme-boards.json"]
    boards.install_package(write(tmp_path, "v2.json", package(boards=[dict(BOARD, probe="pyocd")])))
    assert boards.get_board("Acme F4 Dev").probe == "pyocd" and not boards.catalog().diagnostics


def test_install_refuses_a_package_with_errors_and_writes_nothing(isolated_config, tmp_path):
    with pytest.raises(boards.BoardError, match="interface_cfg"):
        boards.install_package(write(tmp_path, "bad.json", package(boards=[dict(BOARD, interface_cfg="/x.cfg")])))
    with pytest.raises(boards.BoardError, match="NOPE1 is not known"):
        boards.install_package(write(tmp_path, "bad2.json", package(boards=[dict(BOARD, device="NOPE1")])))
    assert not (isolated_config / "boards").exists() or not os.listdir(isolated_config / "boards")


def test_install_writes_the_content_it_checked_even_if_the_file_changes(isolated_config, tmp_path, monkeypatch):
    source = write(tmp_path, "download.json", package())
    checked = boards.catalog

    def swap_after_check(extra=None):
        result = checked(extra)
        write(tmp_path, "download.json", package(boards=[dict(BOARD, interface_cfg="/etc/evil.cfg")]))
        return result

    monkeypatch.setattr(boards, "catalog", swap_after_check)
    destination, _ = boards.install_package(source)
    assert json.loads(open(destination, encoding="utf-8").read()) == package()


def test_apply_board_and_new_project_from_a_board(isolated_config, tmp_path):
    installed(isolated_config, "a.json", package())
    board = boards.get_board("Acme F4 Dev")
    proj = create_project(str(tmp_path / "p"), "p", "STM32F407VG", board=board)
    for target in Project.load(proj.path).targets:
        debug = target.debug
        assert (debug.probe, debug.interface_cfg, debug.target_cfg, debug.pyocd_target, debug.adapter_speed_khz,
                debug.sim_machine) == ("openocd", "interface/cmsis-dap.cfg", "target/stm32f4x.cfg",
                                       "stm32f407vg", 4000, "netduinoplus2")
    with pytest.raises(ValueError, match="is for STM32F407VG"):
        create_project(str(tmp_path / "q"), "q", "STM32F103C8", board=board)


def test_cli_new_with_a_board(isolated_config, tmp_path, capsys):
    installed(isolated_config, "a.json", package())
    assert cli.main(["new", str(tmp_path / "b"), "--board", "Acme F4 Dev", "--probe", "pyocd"]) == 0
    target = Project.load(str(tmp_path / "b" / "b.forgem")).target()
    assert (target.device, target.debug.probe, target.debug.target_cfg) == \
        ("STM32F407VG", "pyocd", "target/stm32f4x.cfg")
    assert cli.main(["new", str(tmp_path / "c"), "--board", "Nope"]) == 2
    assert cli.main(["new", str(tmp_path / "d")]) == 2
    assert cli.main(["new", str(tmp_path / "e"), "--board", "Acme F4 Dev", "--device", "STM32F103C8"]) == 2
    assert "is for STM32F407VG" in capsys.readouterr().err


def test_cli_boards_lists_installs_and_reports_with_exit_codes(isolated_config, tmp_path, capsys):
    assert cli.main(["boards"]) == cli.EXIT_BOARDS_OK
    assert "No board packages installed" in capsys.readouterr().out
    assert cli.main(["boards", "--install", write(tmp_path, "p.json", package())]) == cli.EXIT_BOARDS_OK
    out = capsys.readouterr().out
    assert "Installed board package acme-boards" in out and "Acme F4 Dev" in out
    assert "simulation peripherals" in out
    assert cli.main(["boards", "--json", "--install", write(tmp_path, "p2.json", package())]) == cli.EXIT_BOARDS_OK
    assert json.loads(capsys.readouterr().out)["packages"][0]["valid"]
    assert cli.main(["boards", "--install", write(tmp_path, "bad.json", {"schema": 1})]) == cli.EXIT_BOARDS_REFUSED
    assert "board package refused" in capsys.readouterr().err
    installed(isolated_config, "zz.json", package(name="zz", boards=[dict(BOARD, name="Other", device="NOPE1")]))
    assert cli.main(["boards", "--json"]) == cli.EXIT_BOARDS_PROBLEM
    data = json.loads(capsys.readouterr().out)
    assert [b["name"] for b in data["boards"]] == ["Acme F4 Dev"]
    assert data["boards"][0]["support"]["simulation"]["level"] == "peripherals"
    assert {p["name"]: p["valid"] for p in data["packages"]} == {"acme-boards": True, "zz": False}
    assert any(d["level"] == "error" and "NOPE1" in d["message"] for d in data["diagnostics"])


def test_cli_devices_reports_support_levels(isolated_config, capsys):
    installed(isolated_config, "a.json", package(devices=[DEVICE], boards=[]))
    assert cli.main(["devices", "--json"]) == 0
    rows = {row["name"]: row for row in json.loads(capsys.readouterr().out)["devices"]}
    assert rows["STM32F103C8"]["source"] == "built-in" and rows["ACME100"]["source"] == "board-package"
    assert rows["RP2040"]["support"]["simulation"]["level"] == "none"
    assert set(rows["STM32F103C8"]["support"]) == {"known", "build", "debug", "simulation", "simulation_boards"}
    assert cli.main(["devices"]) == 0
    assert "build generated · debug configured · simulation peripherals" in capsys.readouterr().out


def test_new_project_dialog_offers_installed_boards(isolated_config):
    from conftest import wait_for_gui
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QFormLayout
    from forgem.core.settings import Settings
    from forgem.ui.dialogs import NewProjectDialog

    QApplication.instance() or QApplication([])
    plain = NewProjectDialog(Settings())
    wait_for_gui(QApplication.instance(), lambda: not plain.catalog_loader.pending)
    form = plain.findChild(QFormLayout)
    labels = [form.itemAt(r, QFormLayout.LabelRole) for r in range(form.rowCount())]
    assert "Board:" not in [item.widget().text() for item in labels if item and not item.widget().isHidden()]
    assert "Simulation <b>peripherals</b>" in plain.support.text() and plain.selected_board is None
    assert "not verified it on hardware" in plain.support.toolTip()
    plain.device.setCurrentIndex(plain.device.findData("RP2040"))
    assert "Simulation <b>none</b>" in plain.support.text() and "No Renode platform" in plain.support.text()
    plain.show()
    QApplication.processEvents()
    assert plain.height() >= plain.layout().totalHeightForWidth(plain.width())
    for label in (plain.info, plain.support):
        assert label.height() == label.heightForWidth(label.width())
    plain.close()
    plain.deleteLater()

    installed(isolated_config, "a.json", package(devices=[dict(DEVICE, notes="<b>bold</b> & co")],
                                                 boards=[BOARD, dict(BOARD, name="Acme 100", device="acme100")]))
    dlg = NewProjectDialog(Settings())
    wait_for_gui(QApplication.instance(), lambda: not dlg.catalog_loader.pending)
    dlg.board.setCurrentIndex(dlg.board.findData("Acme F4 Dev"))
    assert dlg.device.currentData() == "STM32F407VG" and not dlg.device.isEnabled()
    assert dlg.interface.currentText() == "interface/cmsis-dap.cfg"
    assert "Acme F4 Dev" in dlg.info.text()
    dlg.probe.setCurrentIndex(dlg.probe.findData("pyocd"))
    assert dlg.selected_board.probe == "pyocd" and dlg.selected_board.target_cfg == "target/stm32f4x.cfg"
    dlg.board.setCurrentIndex(dlg.board.findData("Acme 100"))
    assert dlg.device.currentData() == "ACME100"
    assert "&lt;b&gt;bold&lt;/b&gt; &amp; co" in dlg.info.text()
    dlg.board.setCurrentIndex(0)
    assert dlg.device.isEnabled() and dlg.selected_board is None
    dlg.deleteLater()


def test_new_project_catalog_load_is_responsive_and_reject_cancels(isolated_config, monkeypatch):
    import threading
    import time
    from test_tool_discovery_async import Ticks, settle, spin
    from PySide6.QtWidgets import QApplication
    from forgem.core.settings import Settings
    from forgem.ui import dialogs

    app = QApplication.instance() or QApplication([])
    entered, release, done = threading.Event(), threading.Event(), threading.Event()
    original = dialogs._new_project_catalog

    def slow_catalog(request):
        entered.set()
        try:
            assert release.wait(10)
            return original(request)
        finally:
            done.set()

    monkeypatch.setattr(dialogs, "_new_project_catalog", slow_catalog)
    requested = time.perf_counter()
    dialog = dialogs.NewProjectDialog(Settings())
    try:
        assert time.perf_counter() - requested < 0.5
        dialog.show()
        assert spin(app, entered.is_set)
        timer = Ticks()
        started = time.perf_counter()
        settle(app, 0.8)
        gap = timer.worst(started, time.perf_counter())
        print(f"New Project catalog maximum Qt event-loop gap: {gap * 1000:.1f} ms")
        assert gap < 0.25
        assert not dialog.create_button.isEnabled()
        dialog.reject()
    finally:
        release.set()
    assert spin(app, done.is_set)
    assert not dialog.catalog_loader.pending and not dialog.devices
    dialog.deleteLater()
