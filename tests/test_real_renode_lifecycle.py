"""REN-01 lifecycle completion with the real Renode 1.17.1 (Phase 03 M3.3c, R1, R2 and R5).

* R1: two recorded Renode checks at once, from two threads with separate projects, each get
  their own GDB and Monitor ports, work folder and temporary folder, and both read their UART.
* R2: a Renode killed by a signal while the firmware runs gives a finalized record whose
  ``run_outcome`` is ``engine-crashed``, with the signal and the engine's masked last lines.
* R5: Renode's ``renode-<pid>`` folder and the .NET runtime's pipes are made inside the
  ForgeM-owned work folder and leave nothing in the system temporary folder.  Verified on
  Linux only; on macOS a long ``$TMPDIR`` keeps the system folder (``renode_temp_env``).

The firmware is test-authored and deterministic.  Skipped unless Renode, Arm GCC and GDB are
installed (as :mod:`test_real_simulation`).  The engine-free side is :mod:`test_renode_lifecycle`.
"""

from __future__ import annotations

import glob
import os
import shutil
import signal
import sys
import tempfile
import threading

import pytest
from test_real_simulation import UART_HELLO, _engine_children, needs_renode, toolchain, write_main

from forgem.core import checker, records
from forgem.core.templates import create_project
from forgem.core.workspace import RecordOverrides
from forgem.engines import session as session_module

pytestmark = [needs_renode,
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="Renode's temporary folder is verified on Linux only (REN-01 R5)")]

#: what Renode 1.17.1 and its .NET runtime put in the temporary folder (observed, M3.3c)
ENGINE_TEMP = ("renode-*", "clr-debug-pipe-*", "dotnet-diagnostic-*", "forgem-renode-*")
#: the temporary folder a Renode child would use without ForgeM's ``TMPDIR`` (what it inherits)
ENGINE_SYSTEM_TEMP = os.environ.get("TMPDIR") or "/tmp"


@pytest.fixture(autouse=True)
def short_temp_root(monkeypatch):
    """The conftest puts ``tempfile``'s folder deep in pytest's tree, where a Renode work
    folder is longer than ``RENODE_TMPDIR_MAX`` and ForgeM (rightly) leaves ``TMPDIR`` alone.
    Here ForgeM's work folders go in a short folder this test owns, as under ``/tmp`` for real."""
    root = tempfile.mkdtemp(prefix="fm-", dir=ENGINE_SYSTEM_TEMP)
    monkeypatch.setattr(tempfile, "tempdir", root)
    yield root
    shutil.rmtree(root, ignore_errors=True)


def _system_temp() -> dict[str, set[str]]:
    roots = {ENGINE_SYSTEM_TEMP, tempfile.gettempdir()}
    return {pattern: {path for root in roots for path in glob.glob(os.path.join(root, pattern))}
            for pattern in ENGINE_TEMP}


def _new_in_system_temp(before: dict[str, set[str]]) -> list[str]:
    after = _system_temp()
    return sorted(path for pattern in ENGINE_TEMP for path in after[pattern] - before[pattern])


@pytest.fixture
def launches(monkeypatch):
    """Every Renode start: its plan and what its temporary folder held once the firmware ran."""
    seen: list[dict] = []
    lock = threading.Lock()
    real_launch = session_module.SimulationSession._launch
    real_running = session_module.SimulationSession.mark_running

    def launch(self, argv, **options):
        proc = real_launch(self, argv, **options)
        with lock:
            seen.append({"session": self, "plan": self.plan, "env": None, "pid": proc.pid, "held": None})
        return proc

    def mark_running(self):
        with lock:
            for entry in seen:
                tmp = entry["plan"].env.get("TMPDIR")
                if entry["session"] is self and entry["held"] is None and tmp:
                    entry["held"] = sorted(os.listdir(tmp))
                    entry["env"] = _process_env(entry["pid"])
        return real_running(self)

    monkeypatch.setattr(session_module.SimulationSession, "_launch", launch)
    monkeypatch.setattr(session_module.SimulationSession, "mark_running", mark_running)
    return seen


def _process_env(pid: int) -> dict[str, str]:
    """Only the temporary-directory override from the running process."""
    with open(f"/proc/{pid}/environ", "rb") as handle:
        for item in handle.read().split(b"\0"):
            if item.startswith(b"TMPDIR="):
                return {"TMPDIR": os.fsdecode(item.partition(b"=")[2])}
    return {}


def _recorded_check(base, name, run_ms=600):
    project = create_project(os.path.join(str(base), name), "uart", "STM32F103C8", with_release=False)
    write_main(project, UART_HELLO)
    report = checker.check_project(project.path, toolchain(qemu=False), os.path.join(str(base), name + "-work"),
                                   simulate=True, run_ms=run_ms, engine="renode",
                                   record=RecordOverrides(record=True))
    return project, report


def _checks(report):
    return {c.name: c for c in report.targets[0].checks}


def test_renode_keeps_its_temporary_files_in_the_forgem_work_folder(tmp_path, launches):
    before = _system_temp()
    project, report = _recorded_check(tmp_path, "p")
    checks = _checks(report)
    assert "hello from ForgeM" in checks["Serial output (usart1)"].detail, checker.render_text([report])
    assert len(launches) == 1
    entry = launches[0]
    work, tmp = entry["plan"].workdir, entry["plan"].env["TMPDIR"]
    assert tmp == os.path.join(work, "tmp") and entry["env"]["TMPDIR"] == tmp
    held = entry["held"]
    assert held is not None, "the firmware never ran"
    assert any(n.startswith("renode-") for n in held), held
    assert any(n.startswith(("clr-debug-pipe-", "dotnet-diagnostic-")) for n in held), held
    assert "TMPDIR" not in os.environ or os.environ["TMPDIR"] != tmp, "only the engine gets the folder"
    assert not os.path.exists(work), "the work folder and its temporary folder are deleted"
    assert _new_in_system_temp(before) == []
    assert _engine_children() == []


def test_two_recorded_renode_sessions_at_once_do_not_collide(tmp_path, launches):
    before = _system_temp()
    results: dict[str, object] = {}

    def run(name):
        try:
            results[name] = _recorded_check(tmp_path, name, run_ms=1200)
        except BaseException as exc:          # reported below, in the test's own thread
            results[name] = exc

    threads = [threading.Thread(target=run, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(300)
    assert not any(thread.is_alive() for thread in threads)
    for name in ("a", "b"):
        assert not isinstance(results[name], BaseException), results[name]
        project, report = results[name]
        checks = _checks(report)
        assert "hello from ForgeM" in checks["Serial output (usart1)"].detail, checker.render_text([report])
        assert checks["Session record"].status == checker.PASS, checker.render_text([report])
        with records.RecordStore(project.directory) as store:
            info = store.info(report.targets[0].record_id)
            assert store.check(info.record_id).ok and info.manifest["complete"] is True
    assert len(launches) == 2
    plans = [entry["plan"] for entry in launches]
    assert plans[0].gdb_port != plans[1].gdb_port
    assert plans[0].live[1] != plans[1].live[1], "each session has its own Monitor port"
    assert len({*plans[0].private_ports, *plans[0].exposed_ports} & {*plans[1].private_ports,
                                                                     *plans[1].exposed_ports}) == 0
    assert plans[0].workdir != plans[1].workdir
    assert plans[0].env["TMPDIR"] != plans[1].env["TMPDIR"]
    assert launches[0]["pid"] != launches[1]["pid"]
    assert all(not os.path.exists(plan.workdir) for plan in plans)
    assert _new_in_system_temp(before) == []
    assert _engine_children() == []


def test_a_renode_killed_while_running_leaves_a_finalized_crash_record(tmp_path, monkeypatch):
    killed = []
    real_running = session_module.SimulationSession.mark_running

    def kill_on_first_run(self):
        real_running(self)
        if not killed and self.pid:
            killed.append(self.pid)
            os.killpg(os.getpgid(self.pid), signal.SIGKILL)

    monkeypatch.setattr(session_module.SimulationSession, "mark_running", kill_on_first_run)
    before = _system_temp()
    project, report = _recorded_check(tmp_path, "p")
    assert killed, "the engine was never seen running"
    checks = _checks(report)
    assert checks["Simulator"].status == checker.FAIL, checker.render_text([report])
    record_id = report.targets[0].record_id
    with records.RecordStore(project.directory) as store:
        info = store.info(record_id)
        integrity = store.check(record_id)
    assert info.state == "finalized" and info.manifest["complete"] is True, "a crash still finalizes the record"
    assert integrity.ok, integrity.to_dict()
    assert info.run_outcome == "engine-crashed"
    assert info.verdict == "fail", "finalized is not passed: a crashed engine's record is a fail"
    assert info.manifest["engine_exit"] == {"code": None, "signal": signal.SIGKILL}
    tail = info.manifest["engine_log_tail"]
    assert tail["masked"] is True and tail["lines"], tail
    text = "\n".join(tail["lines"])
    for host in (str(tmp_path), project.directory, tempfile.gettempdir() + os.sep, os.path.expanduser("~") + os.sep):
        assert host not in text, (host, text)
    assert records.validate_manifest(info.manifest, record_id) == []
    assert "engine-crashed" in checks["Session record"].detail
    assert _new_in_system_temp(before) == []
    assert _engine_children() == []
