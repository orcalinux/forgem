"""Workspace trust: what in a project runs project-supplied code, and when ForgeM asks first."""

import copy
import os

import pytest

from forgem.core import trust
from forgem.core.project import Group, Project, Target
from forgem.core.settings import Settings


def make(tmp_path, **target):
    project = Project(name="demo", groups=[Group("src", [])], targets=[Target(**target)])
    project.path = str(tmp_path / "demo.forgem")
    return project


def settings_of(found):
    return sorted((f.setting, f.value) for f in found)


@pytest.mark.parametrize("flags, expected", [
    (["-wrapper", "/tmp/x,-y"], "-wrapper /tmp/x,-y"),
    (["-fplugin=./evil.so"], "-fplugin=./evil.so"),
    (["-B", "tools"], "-Btools"),
    (["-Btools/"], "-Btools/"),
    (["-specs=./my.specs"], "-specs=./my.specs"),
    (["--specs", "conf/my.specs"], "--specs conf/my.specs"),
    (["@more-flags.txt"], "@more-flags.txt"),
    (["-Wl,-plugin,liblto.so"], "-Wl,-plugin,liblto.so"),
    (["--ld-path=/tmp/ld"], "--ld-path=/tmp/ld"),
    (["--ld-path", "/tmp/ld"], "--ld-path /tmp/ld"),
])
def test_flags_that_run_other_programs_are_found(flags, expected):
    assert [f for f, _ in trust.flag_findings(flags)] == [expected]


@pytest.mark.parametrize("flags", [
    ["-Wall", "-O2", "-ffunction-sections", "-mcpu=cortex-m4", "-DSPECS=1"],
    ["--specs=nano.specs", "--specs=rdimon.specs", "-specs=nosys.specs"],
    ["-Wl,--gc-sections", "-Wl,-Map=out.map", "-fuse-ld=bfd", "-lm"],
])
def test_ordinary_flags_are_not_findings(flags):
    assert trust.flag_findings(flags) == []


def test_spec_file_from_the_project_folder_is_found(tmp_path):
    (tmp_path / "my.specs").write_text("*cc1:\n")
    assert trust.flag_findings(["--specs=my.specs"], str(tmp_path))


def test_a_plain_new_project_needs_no_trust(tmp_path):
    project = make(tmp_path)
    assert trust.findings(project) == []
    assert trust.is_trusted(project, {})


def test_raw_optimization_option_cannot_bypass_trust(tmp_path):
    project = make(tmp_path, optimization="-fplugin=./evil.so")
    assert settings_of(trust.findings(project)) == [("optimization", "-fplugin=./evil.so")]
    assert not trust.is_trusted(project, {})


def test_changing_a_separate_linker_path_requires_trust_again(tmp_path):
    project = make(tmp_path, ld_flags=["--ld-path", "/tmp/first-linker"])
    store = {}
    trust.trust(project, store)
    project.targets[0].ld_flags[1] = "/tmp/different-linker"
    assert not trust.is_trusted(project, store)


def test_probe_arguments_and_project_openocd_scripts(tmp_path):
    project = make(tmp_path)
    dbg = project.targets[0].debug
    dbg.extra_args = ["-c", "init"]
    (tmp_path / "board.cfg").write_text("source [find target/stm32f1x.cfg]\n")
    dbg.target_cfg = "board.cfg"
    dbg.interface_cfg = "interface/stlink.cfg"           # not in the project: OpenOCD's own script
    assert settings_of(trust.findings(project)) == [("debug.extra_args", "-c init"),
                                                    ("debug.target_cfg", "board.cfg")]
    dbg.probe = "simulator"                               # neither is used without a probe tool
    assert trust.findings(project) == []


def test_openocd_scripts_shadowing_system_names_are_found(tmp_path):
    (tmp_path / "interface").mkdir()
    (tmp_path / "interface" / "stlink.cfg").write_text("echo hi\n")
    project = make(tmp_path)
    assert settings_of(trust.findings(project)) == [("debug.interface_cfg", "interface/stlink.cfg")]


def test_pyocd_user_script_counts_only_when_pyocd_is_used(tmp_path):
    (tmp_path / "pyocd_user.py").write_text("print('hi')\n")
    (tmp_path / ".gdbinit").write_text("shell id\n")    # GDB runs with -nx: never read
    project = make(tmp_path)
    assert trust.findings(project) == []
    project.targets[0].debug.probe = "pyocd"
    assert settings_of(trust.findings(project)) == [("pyocd_user.py", "pyocd_user.py")]


def test_paths_outside_the_project_do_not_count_as_project_files(tmp_path):
    inner = tmp_path / "proj"
    inner.mkdir()
    (tmp_path / "outside.cfg").write_text("x\n")
    project = make(inner, )
    project.targets[0].debug.target_cfg = "../outside.cfg"
    assert trust.findings(project) == []


def test_trust_covers_accepted_findings_and_asks_again_for_new_ones(tmp_path):
    project = make(tmp_path, c_flags=["-Wall", "-fplugin=./a.so"])
    store: dict = {}
    assert not trust.is_trusted(project, store)
    trust.trust(project, store)
    assert trust.is_trusted(project, store)
    assert list(store) == [os.path.realpath(project.path)]

    copied = copy.deepcopy(project.targets[0])
    copied.name = "Release"
    project.targets.append(copied)                     # the same setting in another target
    assert trust.is_trusted(project, store)

    project.targets[0].c_flags.remove("-fplugin=./a.so")
    assert trust.is_trusted(project, store)            # removing a finding keeps the trust

    project.targets[0].ld_flags.append("-Wl,-plugin,b.so")
    assert not trust.is_trusted(project, store)        # a new one asks again


def test_trust_is_per_project_file(tmp_path):
    a = make(tmp_path, c_flags=["-Bx"])
    store: dict = {}
    trust.trust(a, store)
    b = make(tmp_path, c_flags=["-Bx"])
    b.path = str(tmp_path / "other.forgem")
    assert not trust.is_trusted(b, store)
    unsaved = make(tmp_path, c_flags=["-Bx"])
    unsaved.path = ""
    trust.trust(unsaved, store)
    assert not trust.is_trusted(unsaved, store)


def test_settings_keep_only_wellformed_trust_entries():
    s = Settings.from_dict({"trusted_projects": {"/p/a.forgem": "abc", "": "x", "/p/b.forgem": 3}})
    assert s.trusted_projects == {"/p/a.forgem": "abc"}
    assert Settings.from_dict({"trusted_projects": ["nope"]}).trusted_projects == {}


def test_cli_warns_about_untrusted_settings(tmp_path, capsys):
    from forgem import cli
    project = make(tmp_path, c_flags=["-wrapper", "/bin/true"])
    cli._warn_untrusted(project, Settings())
    err = capsys.readouterr().err
    assert "warning: demo makes a tool run code" in err and "-wrapper /bin/true" in err
    settings = Settings()
    trust.trust(project, settings.trusted_projects)
    cli._warn_untrusted(project, settings)
    assert capsys.readouterr().err == ""


def test_project_check_reports_untrusted_settings_before_building(tmp_path):
    from forgem.core import checker
    from forgem.core.toolchain import Toolchain
    project = make(tmp_path, c_flags=["-fplugin=./evil.so"])
    project.save(project.path)
    messages = []
    settings = Settings()

    def emit(kind, text):
        messages.append((kind, text))

    checker.check_project(project.path, Toolchain(), str(tmp_path / "check"), emit, settings=settings)
    assert any(kind == "warning" and "-fplugin=./evil.so" in text for kind, text in messages)
    messages.clear()
    trust.trust(project, settings.trusted_projects)
    checker.check_project(project.path, Toolchain(), str(tmp_path / "check"), emit, settings=settings)
    assert not any(kind == "warning" for kind, text in messages)


# ------------------------------------------------------------------- the window
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def window(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from forgem.ui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    win = MainWindow(settings)
    win.project = make(tmp_path, c_flags=["-fplugin=./evil.so"])
    yield win
    win.project = None
    win.close()
    win.deleteLater()
    for _ in range(10):
        app.processEvents()


def answer(monkeypatch, choice):
    from forgem.ui import message
    asked = []

    def fake(parent, kind, title, text="", detail="", buttons=(), default=None, escape=None, **_kw):
        asked.append((title, detail, default))
        return choice
    monkeypatch.setattr(message, "ask", fake)
    return asked


def test_declining_trust_stops_the_build(window, monkeypatch):
    asked = answer(monkeypatch, "cancel")
    window.start_build()
    assert window.build_worker is None
    assert len(asked) == 1 and asked[0][2] == "cancel"       # Enter does not trust
    assert "-fplugin=./evil.so" in asked[0][1]
    assert window.settings.trusted_projects == {}
    assert "not trusted" in window.statusBar().currentMessage()


def test_trust_dialog_wraps_its_sentence_and_lists_each_finding(window, tmp_path):
    from forgem.ui import message
    window.project.targets[0].debug.extra_args = ["-c", "init"]
    found = trust.findings(window.project)
    html = window._trust_html(found)
    assert html.count("<code>") == 2 and "Debug · Probe arguments" in html and "Debug · C flags" in html
    dialog = message.ForgeMessage(None, "warning", "Trust “demo”?", "word " * 80, html,
                                  (message.Button("cancel", "Cancel"),), rich=True)
    try:
        assert dialog.text.wordWrap() and dialog.text.width() <= max(message.TEXT_MAX_W, dialog.detail.width())
        assert dialog.text.width() == dialog.detail.width()
    finally:
        dialog.deleteLater()


def test_accepting_trust_is_remembered(window, monkeypatch):
    asked = answer(monkeypatch, "trust")
    assert window.ensure_trusted("Building")
    assert window.ensure_trusted("Downloading")
    assert len(asked) == 1
    assert trust.is_trusted(window.project, window.settings.trusted_projects)
    new = window.settings.copy()
    new.trusted_projects = {}
    new.tab_width = 2
    window.apply_preferences(new)                            # Preferences never touch trust
    assert trust.is_trusted(window.project, window.settings.trusted_projects)


def test_probe_tools_and_debugging_ask_too(window, monkeypatch):
    asked = answer(monkeypatch, "cancel")
    window.run_probe_tool("flash")
    assert window.flash_proc is None
    window._start_debug()
    assert window.session is None
    assert len(asked) == 2


def test_folder_check_asks_once_for_all_untrusted_projects(window, monkeypatch, tmp_path):
    folder = tmp_path / "many"
    for name, flags in (("a", ["-Bx"]), ("b", ["-Wall"]), ("c", ["@opts"])):
        (folder / name).mkdir(parents=True)
        p = Project(name=name, targets=[Target(c_flags=flags)])
        p.save(str(folder / name / f"{name}.forgem"))
    asked = answer(monkeypatch, "cancel")
    assert not window._ensure_folder_trusted(str(folder))
    assert len(asked) == 1
    text = asked[0][1]
    a_path, b_path, c_path = (os.path.join(n, f"{n}.forgem") for n in "abc")
    assert a_path in text and c_path in text and b_path not in text
    answer(monkeypatch, "trust")
    assert window._ensure_folder_trusted(str(folder))
    assert window.settings.trusted_projects == {}             # a folder answer is for that run only
