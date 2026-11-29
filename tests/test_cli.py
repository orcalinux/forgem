"""The ``forgem`` command line (new / build / flash / import / devices)."""

import os
import shutil

from conftest import FIXTURES, read_log

from forgem.cli import main
from forgem.core.project import Project
from forgem.core.settings import Settings


def use_fake_tools(fake_bin):
    """Point the saved settings at the fake toolchain (as the Settings dialog would)."""
    s = Settings(toolchain_dir=str(fake_bin), openocd_path=str(fake_bin / "openocd"),
                 pyocd_path=str(fake_bin / "pyocd"), gdb_path=str(fake_bin / "arm-none-eabi-gdb"))
    s.save()


def test_new_build_flash_round_trip(tmp_path, fake_bin, tool_log, capsys):
    use_fake_tools(fake_bin)
    folder = tmp_path / "blinky"
    assert main(["new", str(folder), "--device", "STM32F103C8"]) == 0
    proj = folder / "blinky.forgem"
    assert proj.is_file()

    assert main(["build", str(folder), "-j", "2"]) == 0  # a folder with one project works too
    out = capsys.readouterr().out
    assert "Build finished" in out and "Flash:" in out
    elf = Project.load(str(proj)).elf_path()
    assert os.path.isfile(elf)

    assert main(["build", str(proj)]) == 0
    assert "up to date" in capsys.readouterr().out

    assert main(["flash", str(proj)]) == 0
    calls = read_log(tool_log)
    assert calls[-1][0] == "openocd" and calls[-1][-1].startswith("program ")
    assert main(["flash", str(proj), "--probe", "pyocd", "--erase"]) == 0
    assert read_log(tool_log)[-1][:2] == ["pyocd", "flash"]

    mk = tmp_path / "Makefile"
    assert main(["build", str(proj), "--makefile", str(mk)]) == 0
    assert "OBJS :=" in mk.read_text()
    assert main(["build", str(proj), "--clean"]) == 0
    assert not os.path.exists(elf)


def test_build_failure_exit_code(tmp_path, fake_bin, tool_log, capsys):
    use_fake_tools(fake_bin)
    folder = tmp_path / "p"
    main(["new", str(folder), "--device", "RP2040"])
    (folder / "src" / "main.c").write_text("#error broken\n")
    assert main(["build", str(folder / "p.forgem")]) == 1
    assert "Build FAILED" in capsys.readouterr().err


def test_flash_without_build_and_missing_project(tmp_path, fake_bin, capsys):
    use_fake_tools(fake_bin)
    main(["new", str(tmp_path / "q"), "--device", "LPC1768"])
    assert main(["flash", str(tmp_path / "q" / "q.forgem")]) == 1
    assert "build the project first" in capsys.readouterr().err
    assert main(["build", str(tmp_path / "missing.forgem")]) == 2


def test_import_command(tmp_path, capsys):
    work = tmp_path / "keil"
    shutil.copytree(os.path.join(FIXTURES, "keil_demo"), work)
    assert main(["import", str(work / "Demo.uvprojx")]) == 0
    out = capsys.readouterr().out
    assert "2 target(s)" in out and "warning:" in out
    assert (work / "Demo.forgem").is_file()
    assert main(["import", str(tmp_path / "nope.uvprojx")]) == 1


def test_devices_and_unknown_device(tmp_path, capsys):
    assert main(["devices"]) == 0
    out = capsys.readouterr().out
    for name in ("STM32F103C8", "STM32F401RE", "STM32F407VG", "nRF52832", "RP2040", "LPC1768"):
        assert name in out
    assert main(["new", str(tmp_path / "x"), "--device", "NOPE"]) == 2
    assert main(["toolchain"]) == 0
