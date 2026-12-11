"""Destructive-path regressions use only pytest-owned temporary resources."""

import builtins
import importlib.util
import os
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import pytest

from forgem.core import builder
from forgem.core.simulator import SimPlan, free_port
from forgem.core.templates import create_project
from forgem.engines import isolate, ports
from forgem.engines.session import SimulationSession
from forgem.packs import cmsis_pack


def pack_file(folder, vendor="SafeVendor", name="SafePack", version="1.0", extra=None):
    path = folder / "test.pack"
    xml = (f"<package><vendor>{escape(vendor)}</vendor><name>{escape(name)}</name>"
           f"<releases><release version={quoteattr(version)}/></releases></package>")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("test.pdsc", xml)
        archive.writestr("payload.txt", "new")
        for filename, content in (extra or {}).items():
            archive.writestr(filename, content)
    return str(path)


@pytest.mark.parametrize("field", ["vendor", "name", "version"])
@pytest.mark.parametrize("value", ["..", "../outside", "/absolute", r"..\outside",
                                  r"C:\outside", "C:relative", r"\\server\share",
                                  "bad/name", "bad\\name", "CON", "name.", "a:b"])
def test_pack_identity_is_a_portable_component(tmp_path, isolated_config, field, value):
    marker = tmp_path / "keep.txt"
    marker.write_text("unrelated")
    with pytest.raises(ValueError, match="unsafe|invalid"):
        cmsis_pack.install_pack(pack_file(tmp_path, **{field: value}))
    assert marker.read_text() == "unrelated"


def test_pack_reinstall_preserves_old_installation_on_extraction_failure(tmp_path, isolated_config):
    path = pack_file(tmp_path)
    cmsis_pack.install_pack(path)
    destination = isolated_config / "packs" / "SafeVendor" / "SafePack" / "1.0"
    (destination / "payload.txt").write_text("previous")
    pack_file(tmp_path, extra={"../../escape": "bad"})
    with pytest.raises(ValueError, match="unsafe"):
        cmsis_pack.install_pack(path)
    assert (destination / "payload.txt").read_text() == "previous"


def test_pack_reinstall_and_registration_failure_roll_back(tmp_path, isolated_config, monkeypatch):
    path = pack_file(tmp_path)
    cmsis_pack.install_pack(path)
    destination = isolated_config / "packs" / "SafeVendor" / "SafePack" / "1.0"
    (destination / "payload.txt").write_text("previous")
    cmsis_pack.install_pack(path)
    assert (destination / "payload.txt").read_text() == "new"
    (destination / "payload.txt").write_text("preserve")

    def fail(*args):
        raise OSError("registration unavailable")

    monkeypatch.setattr(cmsis_pack, "save_user_devices", fail)
    with pytest.raises(OSError, match="registration"):
        cmsis_pack.install_pack(path)
    assert (destination / "payload.txt").read_text() == "preserve"


def symlink(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")


def process_state(pid):
    """The one-letter POSIX process state (``Z`` for a zombie), or None if there is no such process."""
    if sys.platform.startswith("linux"):
        try:
            status = Path(f"/proc/{pid}/status").read_text()
        except (FileNotFoundError, ProcessLookupError):
            return None
        return status.split("\nState:\t", 1)[1][:1]
    result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return result.stdout.strip()[:1] or None


def pid_exists(pid):
    return process_state(pid) is not None


def posix_running(pid):
    return process_state(pid) not in (None, "Z")


@pytest.mark.parametrize("level", ["vendor", "name", "version"])
def test_pack_refuses_linked_destinations(tmp_path, isolated_config, level):
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "keep.txt"
    marker.write_text("preserve")
    root = isolated_config / "packs"
    link = {"vendor": root / "SafeVendor", "name": root / "SafeVendor" / "SafePack",
            "version": root / "SafeVendor" / "SafePack" / "1.0"}[level]
    link.parent.mkdir(parents=True, exist_ok=True)
    symlink(link, outside)
    with pytest.raises(ValueError, match="link|unsafe"):
        cmsis_pack.install_pack(pack_file(tmp_path))
    assert marker.read_text() == "preserve"
    assert sorted(path.name for path in outside.iterdir()) == ["keep.txt"]


def test_user_linked_pack_store_is_used_and_still_confined(tmp_path, isolated_config):
    store = tmp_path / "pack-store"
    store.mkdir()
    marker = store / "keep.txt"
    marker.write_text("preserve")
    symlink(isolated_config / "packs", store)
    cmsis_pack.install_pack(pack_file(tmp_path))
    cmsis_pack.install_pack(pack_file(tmp_path))
    assert (store / "SafeVendor" / "SafePack" / "1.0" / "payload.txt").read_text() == "new"
    assert marker.read_text() == "preserve"
    assert [entry[:3] for entry in cmsis_pack.installed_packs()] == [("SafeVendor", "SafePack", "1.0")]
    with pytest.raises(ValueError, match="unsafe|component"):
        cmsis_pack.install_pack(pack_file(tmp_path, version="../escape"))
    assert sorted(path.name for path in tmp_path.iterdir() if path.name == "escape") == []


def test_pack_will_not_replace_an_unmanaged_directory(tmp_path, isolated_config):
    destination = isolated_config / "packs" / "SafeVendor" / "SafePack" / "1.0"
    destination.mkdir(parents=True)
    marker = destination / "keep.txt"
    marker.write_text("user file")
    with pytest.raises(ValueError, match="managed|ownership"):
        cmsis_pack.install_pack(pack_file(tmp_path))
    assert marker.read_text() == "user file"


@pytest.mark.parametrize("target_name", ["Debug", "Release"])
def test_clean_owns_only_generated_files(tmp_path, fake_toolchain, target_name):
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    emit = lambda *args: None
    assert builder.build(project, fake_toolchain, emit, target_name).success
    output = Path(project.output_dir(project.target(target_name)))
    marker = output / "keep.txt"
    marker.write_text("user file")
    source = Path(project.abspath("src/main.c")).read_text()
    assert builder.clean(project, target_name)
    assert marker.read_text() == "user file"
    assert Path(project.abspath("src/main.c")).read_text() == source
    assert builder.clean(project, target_name) == []
    assert builder.build(project, fake_toolchain, emit, target_name, rebuild=True).success
    assert marker.read_text() == "user file"


@pytest.mark.parametrize("location", ["intermediate", "final", "parent", "absolute", "source"])
def test_clean_refuses_unowned_or_escaping_outputs(tmp_path, location):
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "keep.txt"
    marker.write_text("preserve")
    if location == "intermediate":
        (outside / "target").mkdir()
        symlink(Path(project.directory) / "linked", outside)
        output = "linked/target"
    elif location == "final":
        symlink(Path(project.directory) / "linked", outside)
        output = "linked"
    else:
        output = {"parent": "../outside", "absolute": str(outside), "source": "src"}[location]
    project.target().output_dir = output
    with pytest.raises((ValueError, OSError), match="clean|output|link|managed"):
        builder.clean(project)
    assert marker.read_text() == "preserve"
    assert Path(project.abspath("src/main.c")).is_file()


def test_custom_owned_output_and_cleanup_permission_error(tmp_path, fake_toolchain, monkeypatch):
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    project.target().output_dir = "artifacts/custom"
    assert builder.clean(project) == []
    assert builder.build(project, fake_toolchain, lambda *args: None).success
    original = Path.unlink

    def fail(path, *args, **kwargs):
        if path.suffix == ".elf":
            raise PermissionError("test permission failure")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail)
        with pytest.raises(OSError, match="permission"):
            builder.clean(project)
    assert builder.clean(project)
    assert builder.clean(project) == []


def test_isolation_module_imports_without_fcntl(monkeypatch):
    original = builtins.__import__

    def without_fcntl(name, *args, **kwargs):
        if name == "fcntl":
            raise ModuleNotFoundError("No module named 'fcntl'")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_fcntl)
    spec = importlib.util.spec_from_file_location("isolate_without_posix", isolate.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.sys, "platform", "win32")
    with pytest.raises(module.IsolationError, match="Linux"):
        module.enter_namespace()


@pytest.mark.skipif(os.name != "posix", reason="checks real POSIX process groups")
@pytest.mark.parametrize("mode", ["early-exit", "crash", "cancel"])
def test_disposal_kills_helpers_after_leader_exit(tmp_path, mode):
    pidfile = tmp_path / "helpers"
    child_code = "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)"
    script = tmp_path / "leader.py"
    script.write_text(
        "import subprocess,sys,time\n"
        f"children=[subprocess.Popen([sys.executable,'-c',{child_code!r}]) for _ in range(2)]\n"
        f"open({str(pidfile)!r},'w').write(','.join(str(child.pid) for child in children))\n"
        "print('READY',flush=True)\n"
        + ("time.sleep(60)\n" if mode == "cancel"
           else f"time.sleep({0 if mode == 'early-exit' else 0.2})\nsys.exit(7)\n"))
    unrelated = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)"])
    session = SimulationSession("test")
    port = free_port()
    session.use_plan(SimPlan([sys.executable, str(script)], "test", "test", "test", {}, "READY", "",
                            gdb_port=port))
    helpers = []
    try:
        session.start(ready_timeout=3)
        helpers = [int(value) for value in pidfile.read_text().split(",")]
        if mode != "cancel":
            deadline = time.monotonic() + 3
            while session.alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert not session.alive()
        session.dispose()
        session.dispose()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            running = [pid for pid in helpers if posix_running(pid)]
            if not running:
                break
            time.sleep(0.02)
        assert not running, f"helpers still executing: {running}"
        assert unrelated.poll() is None
        assert not ports.is_reserved(port)
    finally:
        for pid in helpers:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        session.dispose()
        unrelated.kill()
        unrelated.wait()


def test_pack_reinstall_preserves_unrelated_files(tmp_path, isolated_config):
    path = pack_file(tmp_path)
    cmsis_pack.install_pack(path)
    destination = isolated_config / "packs" / "SafeVendor" / "SafePack" / "1.0"
    marker = destination / "my-notes.txt"
    marker.write_text("preserve")
    with pytest.raises(ValueError, match="unmanaged"):
        cmsis_pack.install_pack(path)
    assert marker.read_text() == "preserve"


@pytest.mark.parametrize("filename", ["../escape", r"..\escape", "/absolute", r"C:\escape",
                                     r"\\server\share", ".forgem-pack.json"])
def test_pack_member_paths_are_portable(tmp_path, isolated_config, filename):
    with pytest.raises(ValueError, match="unsafe"):
        cmsis_pack.install_pack(pack_file(tmp_path, extra={filename: "bad"}))


def test_pack_failed_copy_preserves_installed_content(tmp_path, isolated_config, monkeypatch):
    path = pack_file(tmp_path)
    cmsis_pack.install_pack(path)
    destination = isolated_config / "packs" / "SafeVendor" / "SafePack" / "1.0"

    def fail(*args):
        raise OSError("injected disk failure")

    monkeypatch.setattr(cmsis_pack.shutil, "copyfileobj", fail)
    with pytest.raises(OSError, match="disk failure"):
        cmsis_pack.install_pack(path)
    assert (destination / "payload.txt").read_text() == "new"
    assert not list((isolated_config / "packs").glob(".install-*"))


def test_rebuild_refuses_unsafe_cleanup_before_running_tools(tmp_path, fake_toolchain, tool_log):
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    project.target().output_dir = "src"
    result = builder.build(project, fake_toolchain, lambda *args: None, rebuild=True)
    assert not result.success and result.errors == 1
    assert "output" in result.diagnostics[0].message
    assert not tool_log.exists()


def test_external_output_is_buildable_but_never_cleaned(tmp_path, fake_toolchain):
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    project.target().output_dir = str(tmp_path / "external")
    assert builder.build(project, fake_toolchain, lambda *args: None).success
    with pytest.raises(builder.CleanupError, match="outside"):
        builder.clean(project)
    assert Path(project.elf_path()).is_file()


def test_clean_refuses_links_in_recorded_artifacts(tmp_path, fake_toolchain):
    project = create_project(str(tmp_path / "project"), "safe", "STM32F103C8")
    assert builder.build(project, fake_toolchain, lambda *args: None).success
    elf = Path(project.elf_path())
    marker = tmp_path / "keep.txt"
    marker.write_text("preserve")
    elf.unlink()
    try:
        elf.symlink_to(marker)
    except OSError as exc:
        pytest.skip(f"file symlinks unavailable: {exc}")
    with pytest.raises(builder.CleanupError, match="linked"):
        builder.clean(project)
    assert marker.read_text() == "preserve"


def test_unavailable_isolation_starts_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(isolate.sys, "platform", "win32")
    marker = tmp_path / "must-not-exist"
    command = [sys.executable, "-c", f"open({str(marker)!r},'w').write('started')"]
    assert isolate.run([], command) == isolate.EXIT_UNAVAILABLE
    assert "Linux" in capsys.readouterr().err
    assert not marker.exists()


def test_session_start_failure_releases_resources_on_disposal(tmp_path):
    session = SimulationSession("test")
    port = free_port()
    session.use_plan(SimPlan([str(tmp_path / "absent-engine")], "test", "test", "test", {}, "READY", "",
                            gdb_port=port))
    try:
        # The engine starts under a guardian (or the Windows job helper) that reports the missing
        # executable once it has itself started; give it a realistic budget, as production does.
        assert not session.start(ready_timeout=10)
        assert "could not start" in session.failure or "exited" in session.failure
    finally:
        session.dispose()
    assert not ports.is_reserved(port)


@pytest.mark.skipif(os.name != "posix", reason="delays the POSIX guardian with /bin/sh")
def test_a_slow_guardian_is_reported_as_a_timeout_and_then_as_the_real_start_failure(tmp_path, monkeypatch):
    """Hosted macOS run 48691269090: the guardian outlived a 0.1 s budget before reporting the missing engine."""
    from forgem.engines import guardian
    real = guardian.guarded_command
    monkeypatch.setattr(guardian, "guarded_command",
                        lambda argv, fd: ["/bin/sh", "-c", 'sleep 0.5; exec "$@"', "sh", *real(argv, fd)])
    for budget, expected in ((0.1, "did not start its GDB server within 0.1 s"), (10, "could not start")):
        session = SimulationSession("test")
        port = free_port()
        session.use_plan(SimPlan([str(tmp_path / "absent-engine")], "test", "test", "test", {}, "READY", "",
                                 gdb_port=port))
        try:
            assert not session.start(ready_timeout=budget)
            assert expected in session.failure
        finally:
            session.dispose()
        assert not ports.is_reserved(port)


@pytest.mark.skipif(os.name != "posix", reason="unreaped-leader ownership is POSIX")
def test_exited_leader_identity_is_held_until_cleanup(tmp_path):
    session = SimulationSession("test")
    session.use_plan(SimPlan([sys.executable, "-c", "print('READY',flush=True)"],
                            "test", "test", "test", {}, "READY", ""))
    try:
        session.start(ready_timeout=1)
        deadline = time.monotonic() + 2
        while session.alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not session.alive()
        assert pid_exists(session.pid)
        assert session._proc.returncode is None
    finally:
        session.dispose()
    assert not pid_exists(session.pid)


class FakeKqueue:
    def __init__(self, events=(), refuse=None):
        self.events, self.refuse, self.closed, self.registered = list(events), refuse, False, []

    def control(self, changes, count, timeout):
        if changes:
            if self.refuse:
                raise self.refuse
            self.registered.extend(changes)
            return []
        return [self.events.pop(0)] if self.events else []

    def close(self):
        self.closed = True


def kqueue_watch(monkeypatch, queue):
    from types import SimpleNamespace

    from forgem.engines import session as session_module
    fake_select = SimpleNamespace(
        kqueue=lambda: queue, KQ_FILTER_PROC=-5, KQ_EV_ADD=1, KQ_NOTE_EXIT=0x80000000,
        kevent=lambda ident, filter, flags, fflags: SimpleNamespace(
            ident=ident, filter=filter, flags=flags, fflags=fflags))
    monkeypatch.setattr(session_module, "_HAVE_WAITID", False)
    monkeypatch.setattr(session_module, "select", fake_select)
    monkeypatch.setattr(session_module, "_NOTE_EXITSTATUS", 0x04000000)
    return session_module.LeaderWatch


@pytest.mark.skipif(os.name != "posix", reason="wait statuses are POSIX")
def test_kqueue_leader_watch_reports_exit_without_reaping(monkeypatch):
    from types import SimpleNamespace
    queue = FakeKqueue()
    watch = kqueue_watch(monkeypatch, queue)(4242)
    assert queue.registered[0].ident == 4242
    assert queue.registered[0].fflags == 0x80000000 | 0x04000000
    assert not watch.peek()
    queue.events.append(SimpleNamespace(data=7 << 8))
    assert watch.peek() and watch.code == 7
    assert watch.peek() and watch.code == 7
    watch.close()
    assert queue.closed


def test_kqueue_leader_that_already_exited_is_reported_with_unknown_status(monkeypatch):
    watch = kqueue_watch(monkeypatch, FakeKqueue(refuse=ProcessLookupError()))(4242)
    assert watch.peek() and watch.code is None


def test_kqueue_registration_failure_closes_the_queue(monkeypatch):
    queue = FakeKqueue(refuse=PermissionError())
    with pytest.raises(PermissionError):
        kqueue_watch(monkeypatch, queue)(4242)
    assert queue.closed


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")
def test_posix_without_waitid_or_kqueue_refuses_to_start(monkeypatch):
    from types import SimpleNamespace

    from forgem.engines import session as session_module
    monkeypatch.setattr(session_module, "_HAVE_WAITID", False)
    monkeypatch.setattr(session_module, "select", SimpleNamespace())
    session = SimulationSession("test")
    session.use_plan(SimPlan([sys.executable, "-c", "print('READY')"], "test", "test", "test", {},
                             "READY", ""))
    try:
        assert not session.start(ready_timeout=1)
        assert "waitid/WNOWAIT or kqueue" in session.failure
        assert session.pid is None
    finally:
        session.dispose()


def xnu_killpg(real_killpg):
    """``os.killpg`` with macOS semantics: EPERM when no member of the group can take the
    signal because every member left is a zombie (Linux signals zombies without error)."""
    outcomes = []

    def killpg(pgid, signum):
        states = []
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            except (OSError, IndexError):
                continue
            if int(fields[2]) == pgid:
                states.append(fields[0])
        if not states:
            raise ProcessLookupError(3, "No such process")
        if all(state == "Z" for state in states):
            outcomes.append("EPERM")
            raise PermissionError(1, "Operation not permitted")
        outcomes.append("sent")
        real_killpg(pgid, signum)

    return killpg, outcomes


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="emulates macOS killpg from /proc")
@pytest.mark.parametrize("helper", [False, True])
def test_disposal_survives_macos_eperm_for_a_group_of_zombies(tmp_path, monkeypatch, helper):
    pidfile = tmp_path / "helper"
    code = ("import subprocess,sys,time\n"
            + (f"child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
               f"open({str(pidfile)!r},'w').write(str(child.pid))\n" if helper else "")
            + "print('READY',flush=True)\n"
            + ("time.sleep(60)\n" if helper else ""))
    killpg, outcomes = xnu_killpg(os.killpg)
    monkeypatch.setattr(os, "killpg", killpg)
    session = SimulationSession("test")
    session.use_plan(SimPlan([sys.executable, "-c", code], "test", "test", "test", {}, "READY", ""))
    child = None
    try:
        assert session.start(ready_timeout=3), session.failure
        if helper:
            child = int(pidfile.read_text())
        else:
            deadline = time.monotonic() + 2
            while session.alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not session.alive()
            assert session.exit_code == 0
        session.dispose()
        if helper:
            assert outcomes == ["sent", "sent"]
        else:
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                try:
                    os.killpg(session.pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.02)
            else:
                raise AssertionError("the guarded group outlived disposal")
        assert not pid_exists(session.pid)
        if child:
            deadline = time.monotonic() + 3
            while posix_running(child) and time.monotonic() < deadline:
                time.sleep(0.02)
            assert not posix_running(child)
    finally:
        monkeypatch.undo()
        if child and posix_running(child):
            os.kill(child, signal.SIGKILL)
        session.dispose()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="emulates macOS killpg from /proc")
def test_disposal_survives_macos_eperm_for_a_real_all_zombie_group(tmp_path, monkeypatch):
    """The guardian never leaves an all-zombie group; keep the macOS EPERM path covered
    with a raw group whose only member has exited."""
    killpg, outcomes = xnu_killpg(os.killpg)
    monkeypatch.setattr(os, "killpg", killpg)
    child = subprocess.Popen([sys.executable, "-c", "print('READY')"], start_new_session=True)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and process_state(child.pid) != "Z":
        time.sleep(0.01)
    assert process_state(child.pid) == "Z"
    session = SimulationSession("test")
    session._proc = child
    session._group_owned = True
    session._watch = None
    session._status_fd = None
    session._leader_reaped = False
    session._job = None
    try:
        session._kill_group(grace=0)
        assert outcomes == ["EPERM", "EPERM"]
        assert session._leader_reaped and session._proc.returncode == 0
    finally:
        session.dispose()


@pytest.mark.skipif(os.name != "nt", reason="requires native Windows Job Objects")
def test_windows_job_terminates_helpers_after_launcher_exits(tmp_path):
    import ctypes
    from ctypes import wintypes

    pidfile = tmp_path / "child.pid"
    code = ("import subprocess,sys;"
            "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
            f"open({str(pidfile)!r},'w').write(str(child.pid));print('READY',flush=True)")
    session = SimulationSession("test")
    session.use_plan(SimPlan([sys.executable, "-c", code], "test", "test", "test", {}, "READY", ""))
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    api.OpenProcess.restype = wintypes.HANDLE
    api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    api.WaitForSingleObject.restype = wintypes.DWORD
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = None
    try:
        session.start(ready_timeout=3)
        assert pidfile.exists(), session.failure
        handle = api.OpenProcess(0x100000, False, int(pidfile.read_text()))
        assert handle
        assert api.WaitForSingleObject(handle, 0) == 258
        session.dispose()
        assert api.WaitForSingleObject(handle, 3000) == 0
    finally:
        session.dispose()
        if handle:
            api.CloseHandle(handle)


@pytest.mark.skipif(os.name != "posix", reason="checks real POSIX process groups")
def test_ready_timeout_cleans_the_whole_session(tmp_path):
    pidfile = tmp_path / "helper"
    script = tmp_path / "never_ready.py"
    script.write_text(
        "import subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
        f"open({str(pidfile)!r},'w').write(str(child.pid))\n"
        "time.sleep(60)\n")
    session = SimulationSession("test")
    port = free_port()
    session.use_plan(SimPlan([sys.executable, str(script)], "test", "test", "test", {}, "READY", "",
                            gdb_port=port))
    helper = None
    try:
        assert not session.start(ready_timeout=1)
        assert "did not start" in session.failure
        helper = int(pidfile.read_text())
        session.dispose()
        deadline = time.monotonic() + 3
        while posix_running(helper) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not posix_running(helper)
        assert not pid_exists(session.pid)
        assert not ports.is_reserved(port)
    finally:
        if helper and posix_running(helper):
            os.kill(helper, signal.SIGKILL)
        session.dispose()


def test_clean_without_output_folder_is_a_no_op(tmp_path):
    project = create_project(str(tmp_path / "project"), "fresh", "STM32F103C8")
    assert not Path(project.output_dir(project.target("Debug"))).exists()
    assert builder.clean(project, "Debug") == []
    assert builder.clean(project, "Debug") == []
