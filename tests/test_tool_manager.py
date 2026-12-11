"""Tool Manager: discovery, ownership, the install lifecycle and the rows that show it.

Nothing here downloads, runs apt or asks for a password: installers, the package
manager and discovery are replaced by fakes, and every path lives in ``tmp_path``."""

from __future__ import annotations

import io
import os
import tarfile

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.core import simulator, tools  # noqa: E402
from forgem.core.settings import Settings  # noqa: E402
from forgem.core.tools import Ownership, Requirement, ToolState, ToolStatus  # noqa: E402
from forgem.ui import themes  # noqa: E402

LINUX = ("linux", "x86_64")


def which_all(name):
    return f"/usr/bin/{name}"


def which_none(_name):
    return None


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    yield application
    application.processEvents()


def status(tool_id, state=ToolState.NOT_DETECTED, path="", ownership=Ownership.NONE, version=""):
    return ToolStatus(tools.SPEC[tool_id], path=path, version=version, ownership=ownership, state=state)


# ---------------------------------------------------------------- registry and lifecycle
def test_registry_is_consistent_and_names_what_is_not_integrated():
    ids = [spec.id for spec in tools.TOOLS]
    assert len(ids) == len(set(ids))
    for spec in tools.TOOLS:
        assert spec.category in tools.CATEGORIES and spec.description and spec.methods
        for method in spec.methods:
            assert all(tools._PKG_NAME.match(p) for p in method.packages)
    assert {s.id for s in tools.TOOLS if s.requirement is Requirement.REQUIRED} == {"arm-gcc", "arm-binutils", "gdb"}
    assert {name for name, _ in tools.NOT_INTEGRATED} == {"CMake", "Ninja", "clangd"}


def test_lifecycle_allows_only_real_steps():
    t = tools.transition
    assert t(ToolState.NOT_DETECTED, "start") is ToolState.DOWNLOADING
    with pytest.raises(tools.TransitionError):
        t(ToolState.INSTALLED, "start")                  # an installed tool is never "installed" again
    assert t(ToolState.INSTALLED, "reinstall") is ToolState.DOWNLOADING
    assert t(ToolState.DOWNLOADING, "stage_verify") is ToolState.VERIFYING
    assert t(ToolState.EXTRACTING, "cancel") is ToolState.CANCELLING
    assert t(ToolState.CANCELLING, "cancelled") is ToolState.CANCELLED
    assert t(ToolState.INSTALLING, "fail") is ToolState.FAILED
    assert t(ToolState.DETECTING, "detected", ToolState.INSTALLED) is ToolState.INSTALLED
    with pytest.raises(tools.TransitionError):
        t(ToolState.INSTALLED, "detected", ToolState.INSTALLED)
    with pytest.raises(tools.TransitionError):
        t(ToolState.NOT_DETECTED, "remove")


@pytest.mark.parametrize("state, ownership, installable, expected", [
    (ToolState.NOT_DETECTED, Ownership.NONE, True, "install"),
    (ToolState.NOT_DETECTED, Ownership.NONE, False, "browse"),
    (ToolState.INSTALLED, Ownership.SYSTEM, True, "verify"),
    (ToolState.UPDATE_AVAILABLE, Ownership.MANAGED, True, "update"),
    (ToolState.DOWNLOADING, Ownership.NONE, True, "cancel"),
    (ToolState.REPAIR_REQUIRED, Ownership.MANAGED, True, "repair"),
    (ToolState.REPAIR_REQUIRED, Ownership.CUSTOM, True, "browse"),
    (ToolState.FAILED, Ownership.NONE, True, "install"),
])
def test_primary_action_follows_state_and_ownership(state, ownership, installable, expected):
    assert tools.primary_action(status("openocd", state, "/x", ownership), installable)[0] == expected


def test_reinstall_is_offered_only_for_system_packages():
    sysgdb = status("gdb", ToolState.INSTALLED, "/usr/bin/gdb-multiarch", Ownership.SYSTEM)
    assert tools.can_reinstall(sysgdb, LINUX, which_all)
    assert not tools.can_reinstall(sysgdb, LINUX, which_none)           # no apt on this system
    mine = status("gdb", ToolState.INSTALLED, "/opt/gdb", Ownership.USER)
    assert not tools.can_reinstall(mine, LINUX, which_all)
    managed = status("renode", ToolState.INSTALLED, "/x/renode", Ownership.MANAGED)
    assert not tools.can_reinstall(managed, LINUX, which_all)
    assert not tools.can_reinstall(status("gdb"), LINUX, which_all)


# ---------------------------------------------------------------- discovery
def test_ownership_tells_system_managed_custom_and_user_apart(tmp_path):
    managed = os.path.join(tools.managed_root(), "renode", "1.17.1", "renode")
    assert tools.ownership_of(managed) is Ownership.MANAGED
    assert tools.ownership_of("/usr/bin/openocd") is Ownership.SYSTEM
    assert tools.ownership_of(str(tmp_path / "gdb"), explicit=str(tmp_path / "gdb")) is Ownership.CUSTOM
    assert tools.ownership_of(str(tmp_path / "gdb")) is Ownership.USER
    assert tools.ownership_of("") is Ownership.NONE


def test_system_ownership_normalizes_prefixes_and_keeps_directory_boundaries(tmp_path):
    prefix = tmp_path / "system" / "bin"
    executable = str(prefix / "openocd")
    prefixes = (str(prefix) + os.sep,)
    assert tools.ownership_of(executable, system_prefixes=prefixes) is Ownership.SYSTEM
    sibling = str(tmp_path / "system" / "bin-custom" / "openocd")
    assert tools.ownership_of(sibling, system_prefixes=prefixes) is Ownership.USER
    assert tools.ownership_of(executable, explicit=executable, system_prefixes=prefixes) is Ownership.CUSTOM


def test_a_path_that_does_not_run_is_never_installed():
    st = status("openocd", path="/usr/bin/openocd", ownership=Ownership.SYSTEM)
    tools.verify(st, runner=lambda argv, timeout: (0, "Open On-Chip Debugger 0.12.0\n"))
    assert st.state is ToolState.INSTALLED and st.version == "0.12.0"
    st = status("openocd", path="/usr/bin/openocd", ownership=Ownership.SYSTEM)
    tools.verify(st, runner=lambda argv, timeout: (127, "error while loading shared libraries"))
    assert st.state is ToolState.REPAIR_REQUIRED and "shared libraries" in st.detail

    def broken(argv, timeout):
        raise OSError("Exec format error")
    st = status("openocd", path="/usr/bin/openocd", ownership=Ownership.SYSTEM)
    tools.verify(st, runner=broken)
    assert st.state is ToolState.REPAIR_REQUIRED and "does not start" in st.detail


def test_an_older_managed_copy_offers_an_update():
    old = os.path.join(tools.managed_root(), "renode", "1.15.0", "renode")
    st = status("renode", path=old, ownership=Ownership.MANAGED)
    tools.verify(st, runner=lambda argv, timeout: (0, "Renode v1.15.0.1234"))
    assert st.state is ToolState.UPDATE_AVAILABLE and "1.17.1" in st.detail


def test_discover_finds_missing_companions(fake_toolchain):
    st = tools.discover(Settings(), runner=lambda argv, timeout: (0, "arm-none-eabi-gcc (GNU) 13.2.1"),
                        ids=["arm-gcc"], toolchain=fake_toolchain)[0]
    assert st.path == fake_toolchain.gcc
    assert st.state in (ToolState.INSTALLED, ToolState.MISSING_DEPENDENCY)
    if st.state is ToolState.MISSING_DEPENDENCY:
        assert st.detail.startswith("Missing: arm-none-eabi-")


# ---------------------------------------------------------------- planning
def test_plan_installs_shared_packages_once_and_says_what_it_needs():
    plan = tools.plan_install(["arm-gcc", "arm-gxx", "gdb", "renode"], which=which_all, info=LINUX)
    apt = plan.steps[0]
    assert apt.method.kind == "apt" and apt.privileges.startswith("administrator")
    assert apt.method.packages.count("gcc-arm-none-eabi") == 1
    assert apt.command[:4] == ["pkexec", "apt-get", "install", "--yes"] and "--" in apt.command
    assert set(apt.tools) == {"arm-gcc", "arm-gxx", "gdb"}
    managed = plan.steps[1]
    assert managed.method.kind == "managed" and managed.privileges == "none"
    assert managed.location.startswith(tools.managed_root())
    assert plan.needs_admin and not plan.unavailable


def test_plan_on_a_system_without_apt_or_x86_64():
    plan = tools.plan_install(["gdb", "renode", "qemu"], which=which_none, info=("linux", "aarch64"))
    assert set(plan.unavailable) == {"gdb", "renode", "qemu"}
    assert "no apt" in plan.unavailable["gdb"] and "aarch64" in plan.unavailable["renode"]
    plan = tools.plan_install(["qemu"], which=which_none, info=LINUX)
    assert plan.steps[0].method.kind == "managed" and not plan.needs_admin


def test_apt_command_accepts_only_package_names_and_reinstall_is_explicit():
    assert "--reinstall" in tools.apt_command(["openocd"], which_all, reinstall=True)
    assert "--reinstall" not in tools.apt_command(["openocd"], which_all)
    assert tools.apt_command(["make"], which_none)[0] == "apt-get"
    for bad in ("openocd; rm x", "-y", "../x", "Make"):
        with pytest.raises(ValueError):
            tools.apt_command([bad], which_all)


def test_run_step_reports_cancelled_authorization_and_apt_errors():
    step = tools.plan_install(["make"], which=which_all, info=LINUX).steps[0]
    with pytest.raises(PermissionError):
        tools.run_step(step, run=lambda argv: (126, ""))
    with pytest.raises(RuntimeError, match="status 100"):
        tools.run_step(step, run=lambda argv: (100, "E: Unable to locate package make"))
    assert tools.run_step(step, run=lambda argv: (0, "")) == "make"


# ---------------------------------------------------------------- removal and archives
def test_remove_refuses_anything_forgem_did_not_install(tmp_path):
    with pytest.raises(PermissionError):
        tools.remove_managed(status("openocd", ToolState.INSTALLED, "/usr/bin/openocd", Ownership.SYSTEM))
    folder = os.path.join(tools.managed_root(), "renode", "1.17.1")
    os.makedirs(folder)
    exe = os.path.join(folder, "renode")
    open(exe, "w").close()
    removed = tools.remove_managed(status("renode", ToolState.INSTALLED, exe, Ownership.MANAGED))
    assert removed == os.path.realpath(folder) and not os.path.exists(folder)
    assert os.path.isdir(os.path.join(tools.managed_root(), "renode"))
    with pytest.raises(PermissionError):
        tools.remove_managed(status("renode", ToolState.INSTALLED, tools.managed_root(), Ownership.MANAGED))


def test_archives_with_unsafe_paths_are_refused(tmp_path):
    archive = tmp_path / "evil.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        data = b"x"
        info = tarfile.TarInfo("top/../../escape")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    dest = tmp_path / "dest"
    with pytest.raises(simulator.SimulatorError, match="unsafe path"):
        simulator._unpack(str(archive), str(dest), "data")
    assert not (tmp_path / "escape").exists() and not dest.exists()


def test_a_download_that_fails_its_checksum_is_not_installed(monkeypatch, tmp_path):
    from forgem.packs import cmsis_pack

    def fake_download(url, dest, progress=None, timeout=0):
        with open(dest, "w") as fh:
            fh.write("0" * 64 + "  file\n" if url.endswith(".sha") else "tampered")
    monkeypatch.setattr(cmsis_pack, "download", fake_download)
    monkeypatch.setattr(simulator, "_require_linux_x64", lambda name: None)
    with pytest.raises(simulator.SimulatorError, match="SHA-256"):
        simulator.install_qemu("9.9.9")
    assert not os.path.exists(os.path.join(simulator.tools_dir(), "qemu-arm", "9.9.9"))
    assert [n for n in os.listdir(simulator.tools_dir()) if n.endswith((".gz", ".sha", ".part"))] == []


# ---------------------------------------------------------------- the dialog
def _discover_from(table):
    def discover(ids=None):
        out = []
        for spec in tools.TOOLS:
            if ids is None or spec.id in ids:
                state, path, owner = table.get(spec.id, (ToolState.NOT_DETECTED, "", Ownership.NONE))
                out.append(ToolStatus(spec, path=path, ownership=owner, state=state,
                                      version="1.0" if path else ""))
        return out
    return discover


def _dialog(table, **kwargs):
    from forgem.ui.tool_manager import ToolManagerDialog
    dlg = ToolManagerDialog(Settings(), discover=_discover_from(table), info=LINUX, which=which_all,
                            save=lambda: None, **kwargs)
    dlg.wait_for_detection(10000)
    return dlg


def test_rows_offer_one_action_that_matches_their_state(app):
    table = {"arm-gcc": (ToolState.INSTALLED, "/usr/bin/arm-none-eabi-gcc", Ownership.SYSTEM),
             "openocd": (ToolState.REPAIR_REQUIRED, "/opt/openocd", Ownership.CUSTOM)}
    dlg = _dialog(table)
    assert set(dlg.rows) == {s.id for s in tools.TOOLS}
    gcc, ocd, gdb = dlg.rows["arm-gcc"], dlg.rows["openocd"], dlg.rows["gdb"]
    assert gcc.primary.text() == "Verify" and gcc.chip.text() == "Installed"
    assert "System package" in gcc.meta.text()
    assert ocd.primary.text() == "Browse…"
    assert gdb.primary.text() == "Install"
    assert "apt" in gdb.meta.text() or "package" in gdb.meta.text().lower()     # how it would be installed
    assert "Required" in dlg.summary.text() or "required" in dlg.summary.text()
    assert dlg.install_button.text().startswith("Install Required (")
    dlg.deleteLater()


def test_header_offers_recommended_once_required_tools_work(app):
    present = {t: (ToolState.INSTALLED, f"/usr/bin/{t}", Ownership.SYSTEM) for t in ("arm-gcc", "arm-binutils", "gdb")}
    dlg = _dialog(present)
    assert dlg.install_button.text() == "Install Recommended (1)"
    present["openocd"] = (ToolState.INSTALLED, "/usr/bin/openocd", Ownership.SYSTEM)
    dlg2 = _dialog(present)
    assert not dlg2.install_button.isVisibleTo(dlg2)                 # optional tools are never pushed
    dlg.deleteLater()
    dlg2.deleteLater()


def test_busy_row_swaps_detail_for_progress_without_moving(app):
    dlg = _dialog({})
    dlg.resize(820, 600)
    dlg.show()
    app.processEvents()
    row = dlg.rows["pyocd"]
    before = row.height(), row.slot.height(), row.primary.width()
    assert row.move("start")
    row.show_progress(0, 0)
    app.processEvents()
    assert row.slot.currentIndex() == 1 and row.primary.text() == "Cancel"
    assert row.bar.maximum() == 0                                   # unknown size: indeterminate
    row.show_progress(5_000_000, 10_000_000)
    assert row.bar.value() == 5_000_000 and "of" in row.amount.text()
    assert (row.height(), row.slot.height()) == before[:2]
    assert not row.more.isEnabled()
    dlg.close()
    dlg.deleteLater()


def test_a_failed_install_ends_in_failed_with_the_reason(app, monkeypatch):
    def boom(progress=None, status=None):
        status("Downloading")
        raise OSError("network unreachable")
    monkeypatch.setattr(tools, "MANAGED_INSTALLERS", {"renode": boom, "qemu": boom})
    from forgem.ui.tool_manager import simulator_manager
    dlg = simulator_manager(Settings(), discover=_discover_from({}), info=LINUX, which=which_none,
                            save=lambda: None)
    dlg.wait_for_detection(10000)
    assert dlg.install(["renode"], confirm=False)
    dlg.wait_for_install(10000)
    for _ in range(10):
        app.processEvents()
        dlg.wait_for_detection(2000)
    row = dlg.rows["renode"]
    assert row.status.state is ToolState.FAILED
    assert "network unreachable" in row.detail.text()
    assert row.primary.text() == "Install"
    dlg.deleteLater()


def test_install_without_a_usable_method_explains_instead_of_starting(app, monkeypatch):
    from forgem.ui import message
    shown = []
    monkeypatch.setattr(message, "info", lambda *a, **k: shown.append(a[1]))
    from forgem.ui.tool_manager import ToolManagerDialog
    dlg = ToolManagerDialog(Settings(), discover=_discover_from({}), info=("linux", "aarch64"),
                            which=which_none, save=lambda: None)
    dlg.wait_for_detection(10000)
    assert dlg.install(["gdb"], confirm=False) is False
    assert shown == ["Nothing ForgeM can install here"]
    assert "Cannot install here" in dlg.rows["gdb"].detail.text()
    assert dlg.rows["gdb"].status.state is ToolState.NOT_DETECTED
    dlg.deleteLater()


def test_simulator_rows_state_their_real_capabilities(app):
    from forgem.ui.tool_manager import simulator_manager
    dlg = simulator_manager(Settings(), discover=_discover_from({}), info=LINUX, save=lambda: None)
    dlg.wait_for_detection(10000)
    assert "not modelled" in dlg.rows["qemu"].capabilities.text()
    assert "peripherals" in dlg.rows["renode"].capabilities.text()
    assert dlg.install_button.text() == "Install All (2)"
    dlg.deleteLater()


def test_debian_package_relations_follow_the_tool_registry():
    """apt installs Recommends by default, so the tools the default workflow needs (required)
    and probe support (recommended) come with ForgeM; optional tools ForgeM uses are
    Suggests.  GNU Make is only detected for people's own scripts and is not suggested."""
    control = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "packaging", "debian", "control")
    fields = {}
    with open(control, encoding="utf-8") as fh:
        for line in fh:
            key, _, value = line.partition(":")
            if key in ("Recommends", "Suggests"):
                fields[key] = {name.strip().split(" ")[0] for name in value.split(",")}
    for spec in tools.TOOLS:
        for method in spec.methods:
            if method.kind != "apt":
                continue
            for package in method.packages:
                if spec.requirement in (Requirement.REQUIRED, Requirement.RECOMMENDED):
                    assert package in fields["Recommends"], (spec.id, package)
                elif spec.id != "make":
                    assert package in fields["Recommends"] | fields["Suggests"], (spec.id, package)


def test_closing_the_window_during_detection_neither_waits_nor_aborts(app):
    """Detection used to be a child of its window: Close blocked until every probe ended,
    and a window destroyed mid-probe took the running QThread with it (Qt aborts)."""
    import gc
    import threading
    import time

    from PySide6.QtCore import QEvent

    from forgem.ui.tool_manager import ToolManagerDialog

    release = threading.Event()
    base = _discover_from({})

    def slow(ids=None):
        release.wait(10)
        return base(ids)

    dlg = ToolManagerDialog(Settings(), discover=slow, info=LINUX, which=which_none, save=lambda: None)
    dlg.detect()
    worker = dlg.detector
    assert worker.isRunning() and worker.parent() is None
    started = time.monotonic()
    dlg.reject()
    assert time.monotonic() - started < 1.0
    dlg.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    del dlg
    gc.collect()
    assert worker.isRunning()
    release.set()
    assert worker.wait(5000)
    app.processEvents()


def test_opening_tool_manager_looks_up_the_package_manager_off_the_gui_thread(app, monkeypatch):
    """Install offers depend on apt-get/dpkg/pkexec being on PATH.  A PATH lookup can hang on
    an unreachable folder, so the production dialog (no ``which`` given) asks the detection
    worker and offers no apt install until the worker answers."""
    import shutil
    import threading
    from forgem.ui.tool_manager import ToolManagerDialog

    gui_thread = threading.current_thread()
    lookups = []
    release = threading.Event()

    def slow_which(name, *_args, **_kwargs):
        lookups.append((name, threading.current_thread() is gui_thread))
        release.wait(10)
        return f"/usr/bin/{name}"

    monkeypatch.setattr(shutil, "which", slow_which)
    fake = _discover_from({})
    monkeypatch.setattr(tools, "discover", lambda settings, runner=None, ids=None, force=False: fake(ids))
    dlg = ToolManagerDialog(Settings(), info=LINUX, save=lambda: None)
    try:
        assert not any(on_gui for _, on_gui in lookups)
        gdb = dlg.rows["gdb"]
        assert not gdb.installable                         # apt not known yet: nothing offered
        release.set()
        dlg.wait_for_detection(10000)
        assert {name for name, _ in lookups} == set(tools.PACKAGE_COMMANDS)
        assert not any(on_gui for _, on_gui in lookups)
        assert gdb.installable and "gdb-multiarch" in gdb.meta.text()
        assert dlg._which("pkexec") == "/usr/bin/pkexec"
    finally:
        release.set()
        dlg.wait_for_detection(10000)
        dlg.deleteLater()
