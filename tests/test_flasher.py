"""OpenOCD / pyOCD command lines for download, erase, reset and the GDB server."""

import pytest

from conftest import read_log

from forgem.core import flasher
from forgem.core.project import DebugSettings, Project, Target
from forgem.core.settings import Settings
from forgem.core.toolchain import Toolchain

TC = Toolchain(openocd="/usr/bin/openocd", pyocd="/usr/bin/pyocd")


def project(tmp_path, **dbg) -> Project:
    t = Target(name="Debug", debug=DebugSettings(interface_cfg="interface/cmsis-dap.cfg",
                                                 target_cfg="target/stm32f4x.cfg", **dbg))
    p = Project(name="fw", targets=[t])
    p.path = str(tmp_path / "fw.forgem")
    return p


def test_openocd_program_verify_reset(tmp_path):
    p = project(tmp_path)
    argv = flasher.flash_command(p, TC)
    assert argv[:5] == ["/usr/bin/openocd", "-f", "interface/cmsis-dap.cfg", "-f", "target/stm32f4x.cfg"]
    # OpenOCD reads the path as Tcl: one with backslashes (Windows) or spaces is braced
    assert argv[-2:] == ["-c", f"program {flasher._tcl_quote(p.elf_path())} verify reset exit"]


def test_openocd_options(tmp_path):
    p = project(tmp_path, adapter_speed_khz=4000, erase_chip=True, extra_args=["-d2"])
    s = Settings(openocd_scripts_dir="/opt/ocd/scripts")
    argv = flasher.flash_command(p, TC, settings=s, image="/my dir/fw.hex", verify=False, reset=False)
    assert argv[1:3] == ["-s", "/opt/ocd/scripts"]
    assert "adapter speed 4000" in argv and "-d2" in argv
    assert "flash erase_sector 0 0 last" in argv
    assert argv[-1] == "program {/my dir/fw.hex} exit"  # Tcl-quoted, no verify/reset


def test_pyocd_commands(tmp_path):
    p = project(tmp_path, probe="pyocd", pyocd_target="stm32f407vgtx", gdb_port=4444)
    assert flasher.flash_command(p, TC) == ["/usr/bin/pyocd", "flash", "-t", "stm32f407vgtx",
                                            "--erase", "sector", p.elf_path()]
    assert flasher.flash_command(p, TC, erase_chip=True, reset=False)[-3:] == ["chip", "--no-reset", p.elf_path()]
    assert flasher.erase_command(p, TC) == ["/usr/bin/pyocd", "erase", "-t", "stm32f407vgtx", "--chip"]
    assert flasher.reset_command(p, TC) == ["/usr/bin/pyocd", "reset", "-t", "stm32f407vgtx"]
    assert flasher.gdbserver_command(p, TC)[-3:] == ["--port", "4444", "--persist"]


def test_openocd_erase_reset_gdbserver(tmp_path):
    p = project(tmp_path, gdb_port=3335)
    assert flasher.erase_command(p, TC)[-2:] == ["-c", "shutdown"]
    assert "reset run" in flasher.reset_command(p, TC)
    assert "gdb_port 3335" in flasher.gdbserver_command(p, TC)


def test_missing_tool_gives_clear_error(tmp_path):
    with pytest.raises(flasher.FlashError, match="OpenOCD was not found"):
        flasher.flash_command(project(tmp_path), Toolchain())
    with pytest.raises(flasher.FlashError, match="pyOCD was not found"):
        flasher.flash_command(project(tmp_path, probe="pyocd"), Toolchain())


def test_run_command_streams_output_from_fake_openocd(tmp_path, fake_toolchain, tool_log):
    p = project(tmp_path)
    argv = flasher.flash_command(p, fake_toolchain)
    lines = []
    assert flasher.run_command(argv, lines.append) == 0
    assert lines[0].startswith("$ ")
    assert any("program" in line for line in lines[1:])
    assert read_log(tool_log)[0][0] == "openocd"
    assert flasher.run_command(["/no/such/tool"], lines.append) == 127
