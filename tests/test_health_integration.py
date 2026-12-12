"""Installed-tool health wired into capabilities, the debugger, the GUI and the CLI (ENG-01, ADR 0007).

Every test here uses its own :class:`~forgem.core.health.HealthService` with a scripted
in-process runner (portable: no shell, no POSIX-only fixtures), patched in as the shared
service.  The real-tool test at the end runs the installed programs and skips when absent.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sys
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from forgem.core import health as hs  # noqa: E402
from forgem.core import tools  # noqa: E402
from forgem.core.health import Compat, HealthService, HealthState, ToolHealth, ToolRequest  # noqa: E402
from forgem.core.probe import ProbeOutcome, ProbeResult  # noqa: E402
from forgem.core.settings import Settings  # noqa: E402
from forgem.core.toolchain import Toolchain  # noqa: E402
from forgem.debug.gdb_controller import GdbController  # noqa: E402
from forgem.engines.capabilities import Availability, CapabilityContext  # noqa: E402
from forgem.engines.contracts import Capability as C  # noqa: E402
from forgem.engines.debugger import debugger_catalog  # noqa: E402
from forgem.engines.health_facts import NOT_CHECKED_TEXT, debugger_override, environment_fact  # noqa: E402
from forgem.engines.qemu import QemuEngine  # noqa: E402

GDB_FEATURES = ('^done,features=["pending-breakpoints","data-read-memory-bytes","python"]\n'
                'The target architecture is set to "armv7".\n')
GDB_X86 = '^done,features=["pending-breakpoints"]\nThe target architecture is set to "i386".\n'
BOARDS_PARTIAL = "Supported machines are:\nnetduino2            Netduino 2\nvirt                 virt\n"
VERSIONS = {
    "arm-none-eabi-gcc": "arm-none-eabi-gcc (Arm GNU Toolchain 14.2.Rel1) 14.2.1 20241119",
    "arm-none-eabi-objcopy": "GNU objcopy (Arm GNU Toolchain 14.2.Rel1) 2.44",
    "arm-none-eabi-gdb": "GNU gdb (Arm GNU Toolchain 14.2.Rel1) 16.3",
    "qemu-system-arm": "QEMU emulator version 9.2.4",
}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def ok(argv, output, code=0):
    return ProbeResult(tuple(argv), ProbeOutcome.OK if code == 0 else ProbeOutcome.EXIT_ERROR, code, output, 0.01)


class Runner:
    """Answers by executable name; ``delay`` holds the version probe; ``hang`` waits for cancel."""

    def __init__(self, answers=None, delay=0.0, hang=(), features=GDB_FEATURES, boards=None) -> None:
        self.answers = dict(VERSIONS, **(answers or {}))
        self.delay, self.hang, self.features, self.boards = delay, set(hang), features, boards
        self.calls: list[list[str]] = []
        self.gate = threading.Event()

    def __call__(self, argv, timeout=8, cancel=None):
        self.calls.append(list(argv))
        name = os.path.basename(argv[0])
        if name in self.hang:
            if cancel is not None and cancel.wait(timeout):
                return ProbeResult(tuple(argv), ProbeOutcome.CANCELLED, None, "", 0.0)
            return ProbeResult(tuple(argv), ProbeOutcome.TIMEOUT, None, "", timeout)
        if "--version" in argv and self.delay:
            time.sleep(self.delay)
        if "-machine" in argv:
            return ok(argv, self.boards or "Supported machines are:\nnetduino2 a\nnetduinoplus2 b\nmps2-an385 c\n"
                                           "mps2-an386 d\nmps2-an500 e\n")
        if any("list-features" in item for item in argv):
            return ok(argv, self.features)
        text = self.answers.get(name)
        return ok(argv, text) if text is not None else ok(argv, "", 1)


def fake_exe(tmp_path, name):
    path = tmp_path / name
    path.write_text("not run: the runner is scripted")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def service(monkeypatch):
    holder = {}

    def make(runner, **kw):
        svc = HealthService(runner=runner, **kw)
        holder["svc"] = svc
        monkeypatch.setattr(hs, "default_service", lambda: svc)
        return svc
    yield make
    if "svc" in holder:
        holder["svc"].shutdown(wait=True)


def answer(svc, request, force=False, timeout=10.0) -> ToolHealth:
    found = svc.request(request, force=force).wait(timeout)
    assert found is not None
    return found


# ------------------------------------------------------------------ environment facts
@pytest.mark.parametrize("state,expected", [
    (HealthState.AVAILABLE, Availability.SUPPORTED),
    (HealthState.LIMITED, Availability.SUPPORTED),
    (HealthState.MISSING, Availability.UNAVAILABLE),
    (HealthState.INCOMPATIBLE, Availability.UNAVAILABLE),
    (HealthState.UNRESPONSIVE, Availability.UNAVAILABLE),
    (HealthState.PROBE_FAILED, Availability.UNAVAILABLE),
    (HealthState.STALE, Availability.TEMPORARY),
    (HealthState.UNKNOWN, Availability.UNKNOWN),
    (HealthState.CHECKING, Availability.UNKNOWN),
    (HealthState.NOT_CHECKED, Availability.UNKNOWN),
])
def test_every_health_state_maps_to_an_environment_fact_and_only_fresh_answers_are_available(state, expected):
    fact = environment_fact(ToolHealth("qemu", state, "/x/qemu", reason="because"), "QEMU")
    assert fact.state is expected
    assert fact.reason
    if expected is not Availability.SUPPORTED:
        assert not fact.available


def test_an_answered_version_is_disclosed_as_untested_and_never_as_verification():
    found = ToolHealth("qemu", HealthState.AVAILABLE, "/x", version=hs.parse_version("10.0.0"), compat=Compat.UNKNOWN)
    fact = environment_fact(found, "QEMU")
    assert fact.available and "10.0.0" in fact.reason
    assert "untested" in fact.reason and "Not verification evidence" in fact.reason
    limited = dataclasses.replace(found, state=HealthState.LIMITED, reason="no 'mps2-an500' board")
    assert "Limitations: no 'mps2-an500' board" in environment_fact(limited, "QEMU").reason


def test_without_an_answer_presence_alone_is_reported_as_unchecked():
    assert environment_fact(None, "QEMU", found=True).reason == NOT_CHECKED_TEXT
    missing = environment_fact(None, "QEMU", found=False)
    assert missing.state is Availability.UNAVAILABLE and "Configure QEMU" in missing.reason


def test_server_catalog_takes_health_from_the_context_without_probing(service, tmp_path):
    runner = Runner()
    svc = service(runner)
    qemu = fake_exe(tmp_path, "qemu-system-arm")
    bad = ToolHealth("qemu", HealthState.UNRESPONSIVE, qemu, reason="did not answer within 8 s")
    catalog = QemuEngine().capability_catalog(CapabilityContext(toolchain=Toolchain(qemu=qemu), health=(bad,)))
    status = catalog.status(C.GDB_SERVER.value)
    assert not status.available and "did not answer" in status.environment.reason
    unchecked = QemuEngine().capability_catalog(CapabilityContext(toolchain=Toolchain(qemu=qemu)))
    assert unchecked.status(C.GDB_SERVER.value).environment.reason == NOT_CHECKED_TEXT
    assert runner.calls == [] and svc.probe_count == 0


def test_server_catalog_uses_the_shared_cached_answer_and_fails_closed_when_it_is_stale(service, tmp_path):
    now = [0.0]
    svc = service(Runner(answers={"qemu-system-arm": "something else entirely"}), monotonic=lambda: now[0])
    qemu = fake_exe(tmp_path, "qemu-system-arm")
    assert answer(svc, ToolRequest("qemu", qemu)).state is HealthState.UNKNOWN
    context = CapabilityContext(toolchain=Toolchain(qemu=qemu))
    assert QemuEngine().capability_catalog(context).status(C.GDB_SERVER.value).environment.state is Availability.UNKNOWN
    now[0] = svc.max_age + 1
    stale = QemuEngine().capability_catalog(context).status(C.GDB_SERVER.value).environment
    assert stale.state is Availability.TEMPORARY and not stale.available


def test_qemu_lists_only_the_boards_the_installed_build_offers(service, tmp_path):
    svc = service(Runner(boards=BOARDS_PARTIAL))
    qemu = fake_exe(tmp_path, "qemu-system-arm")
    tc = Toolchain(qemu=qemu)
    assert len(QemuEngine().targets(tc)) == 5
    found = answer(svc, ToolRequest("qemu", qemu))
    assert found.state is HealthState.LIMITED and found.negotiated
    assert [target.id for target in QemuEngine().targets(tc)] == ["netduino2"]


# ------------------------------------------------------------------ debugger
def gdb_health(state=HealthState.AVAILABLE, restrictions=(), reason=""):
    return ToolHealth("gdb", state, "/x/gdb", restrictions=restrictions, reason=reason, negotiated=True)


def test_a_negotiated_restriction_removes_only_its_debugger_capability():
    ready = CapabilityContext(state="PAUSED", environment=environment_fact(gdb_health(), "GDB"),
                              target_availability=environment_fact(gdb_health(), "GDB"))
    health = gdb_health(HealthState.LIMITED, (("memory", "This GDB lacks the MI command -data-read-memory-bytes."),))
    catalog = debugger_catalog(GdbController(lambda _text: None), ready, health)
    assert not catalog.status(C.MEMORY).available
    assert "data-read-memory-bytes" in catalog.status(C.MEMORY).environment.reason
    assert catalog.status(C.BREAKPOINTS).available and catalog.status(C.REGISTERS).available


def test_only_an_incompatible_gdb_overrides_a_running_session():
    assert debugger_override(gdb_health(HealthState.INCOMPATIBLE, reason="cannot debug Arm")).reason.endswith("Arm")
    for state in HealthState:
        if state is not HealthState.INCOMPATIBLE:
            assert debugger_override(gdb_health(state)) is None
    ready = CapabilityContext(state="PAUSED", environment=environment_fact(gdb_health(), "GDB"),
                              target_availability=environment_fact(gdb_health(), "GDB"))
    catalog = debugger_catalog(GdbController(lambda _text: None), ready,
                               gdb_health(HealthState.INCOMPATIBLE, reason="cannot debug Arm"))
    assert not any(status.available for status in catalog.statuses())
    stale = debugger_catalog(GdbController(lambda _text: None), ready, gdb_health(HealthState.STALE))
    assert stale.status(C.EXECUTION).available


def test_the_debug_session_refuses_a_gdb_that_cannot_debug_arm_before_starting_anything(app, service, tmp_path):
    from forgem.core.templates import create_project
    from forgem.engines.session import SessionState
    from forgem.ui.debug_session import DebugSession
    svc = service(Runner(features=GDB_X86))
    gdb = fake_exe(tmp_path, "arm-none-eabi-gdb")
    assert answer(svc, ToolRequest("gdb", gdb)).state is HealthState.INCOMPATIBLE
    project = create_project(str(tmp_path / "p"), "p", "STM32F103C8", with_release=False)
    os.makedirs(project.output_dir(), exist_ok=True)
    with open(project.elf_path(), "w") as fh:
        fh.write("fake elf")
    session = DebugSession(project, project.target(), Toolchain(gdb=gdb), Settings())
    messages = []
    session.message.connect(lambda text, kind: messages.append((kind, text)))
    assert session.start([]) is False
    assert session.server is None
    assert session.machine.state is SessionState.DISPOSED
    assert messages and messages[-1][0] == "error" and "Choose another GDB" in messages[-1][1]
    session.deleteLater()


# ------------------------------------------------------------------ cache identity
def test_companion_problems_are_part_of_the_cache_identity(service, tmp_path):
    svc = service(Runner())
    objcopy = fake_exe(tmp_path, "arm-none-eabi-objcopy")
    limited = answer(svc, ToolRequest("arm-binutils", objcopy, missing_companions=("arm-none-eabi-size",)))
    assert limited.compat is Compat.MISSING_DEPENDENCY
    complete = answer(svc, ToolRequest("arm-binutils", objcopy))
    assert complete.compat is not Compat.MISSING_DEPENDENCY and svc.probe_count == 2


def test_a_tool_without_a_negotiator_shares_one_answer_whatever_the_caller_asked(service, tmp_path):
    svc = service(Runner(answers={"renode": "Renode v1.17.1.2385 build: 1f2a"}))
    renode = fake_exe(tmp_path, "renode")
    answer(svc, ToolRequest("renode", renode, negotiate=True))
    answer(svc, ToolRequest("renode", renode, negotiate=False))
    assert svc.probe_count == 1


def test_lookup_prefers_the_negotiated_answer_over_a_newer_plain_one(service, tmp_path):
    svc = service(Runner())
    gdb = fake_exe(tmp_path, "arm-none-eabi-gdb")
    answer(svc, ToolRequest("gdb", gdb, negotiate=True))
    answer(svc, ToolRequest("gdb", gdb, negotiate=False))
    assert svc.lookup("gdb", gdb).negotiated


def test_the_cache_is_bounded_and_evicts_the_oldest_answer(service, tmp_path):
    svc = service(Runner(answers={f"tool{i}": f"tool{i} 1.{i}" for i in range(3)}), cache_limit=2)
    paths = [fake_exe(tmp_path, f"tool{i}") for i in range(3)]
    for index, path in enumerate(paths):
        answer(svc, ToolRequest(f"make{index}", path))
    assert len(svc._cache) == 2
    assert svc.lookup("make0", paths[0]) is None and svc.lookup("make2", paths[2]) is not None


def test_check_toolchain_reports_an_unfinished_check_as_unknown(service, tmp_path):
    svc = service(Runner(hang={"arm-none-eabi-gdb"}))
    tc = Toolchain(gdb=fake_exe(tmp_path, "arm-none-eabi-gdb"))
    threading.Timer(0.3, lambda: svc.invalidate("gdb")).start()
    started = time.monotonic()
    found = hs.check_toolchain(tc, ids=("gdb",))["gdb"]
    assert time.monotonic() - started < 5
    assert found.state is HealthState.UNKNOWN and "did not finish" in found.reason


def test_the_tool_list_shows_the_debugger_version_not_the_toolchain_release(service, tmp_path):
    svc = service(Runner())
    gdb = fake_exe(tmp_path, "arm-none-eabi-gdb")
    status = tools.ToolStatus(next(spec for spec in tools.TOOLS if spec.id == "gdb"), path=gdb)
    tools.apply_health(status, answer(svc, ToolRequest("gdb", gdb)))
    assert status.version == "16.3"


def test_discovery_without_probing_runs_nothing_and_uses_only_cached_answers(service, tmp_path):
    runner = Runner()
    svc = service(runner)
    gdb = fake_exe(tmp_path, "arm-none-eabi-gdb")
    tc = Toolchain(gdb=gdb)
    status = tools.discover(Settings(), toolchain=tc, ids=["gdb"], probe=False)[0]
    assert status.state is tools.ToolState.DETECTING and runner.calls == []
    answer(svc, ToolRequest("gdb", gdb))
    status = tools.discover(Settings(), toolchain=tc, ids=["gdb"], probe=False)[0]
    assert status.state is tools.ToolState.INSTALLED and status.version == "16.3"


# ------------------------------------------------------------------ GUI
class Ticks:
    """Largest gap between 10 ms timer ticks: how long the event loop was blocked."""

    def __init__(self) -> None:
        self.stamps: list[float] = []
        self.timer = QTimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(lambda: self.stamps.append(time.perf_counter()))
        self.timer.start()

    def worst(self) -> float:
        self.timer.stop()
        return max((b - a for a, b in zip(self.stamps, self.stamps[1:])), default=0.0)


def spin(app, until, timeout=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while not until():
        if time.monotonic() > deadline:
            return False
        app.processEvents()
        time.sleep(0.005)
    return True


def test_the_health_model_never_blocks_the_event_loop_while_a_probe_is_slow(app, service, tmp_path):
    from forgem.ui.health_model import HealthModel
    runner = Runner()
    version_started = threading.Event()
    release_version = threading.Event()

    def gated_probe(argv, timeout=8, cancel=None):
        if "--version" in argv:
            version_started.set()
            if not release_version.wait(timeout):
                return ProbeResult(tuple(argv), ProbeOutcome.TIMEOUT, None, "", timeout)
        return runner(argv, timeout, cancel)

    svc = service(gated_probe)
    gdb = fake_exe(tmp_path, "arm-none-eabi-gdb")
    model = HealthModel(service=svc)
    arrived = []
    model.changed.connect(arrived.append)
    ticks = Ticks()
    try:
        started = time.perf_counter()
        model.request([ToolRequest("gdb", gdb)])
        requested = time.perf_counter() - started
        assert requested < 0.05
        assert model.health("gdb").state is HealthState.CHECKING and model.pending() == 1
        assert spin(app, version_started.is_set)
        observing_since = time.perf_counter()
        starting_ticks = len(ticks.stamps)
        assert spin(app, lambda: len(ticks.stamps) - starting_ticks > 20
                    and time.perf_counter() - observing_since >= 0.8, timeout=5)
        assert arrived == [] and model.pending() == 1
        release_version.set()
        assert spin(app, lambda: arrived)
        worst = max(ticks.worst(), ticks.stamps[0] - started, time.perf_counter() - ticks.stamps[-1])
        assert worst < 0.25, f"event loop stalled {worst:.3f} s"
        assert model.health("gdb").state is HealthState.AVAILABLE and model.pending() == 0
    finally:
        release_version.set()
        ticks.timer.stop()
        model.close()


def test_a_closed_model_emits_nothing_even_when_another_caller_keeps_the_probe(app, service, tmp_path):
    from forgem.ui.health_model import HealthModel
    svc = service(Runner(delay=0.4))
    gdb = fake_exe(tmp_path, "arm-none-eabi-gdb")
    model = HealthModel(service=svc)
    arrived = []
    model.changed.connect(arrived.append)
    model.request([ToolRequest("gdb", gdb)])
    other = svc.request(ToolRequest("gdb", gdb))
    model.close()
    model.close()
    assert other.wait(5) is not None
    spin(app, lambda: False, timeout=0.2)
    assert arrived == []


@pytest.mark.parametrize("same_path", [False, True])
def test_a_queued_result_from_an_older_request_is_dropped(app, service, tmp_path, same_path):
    from forgem.ui.health_model import HealthModel
    delivered = threading.Event()
    blocked = threading.Event()
    path = fake_exe(tmp_path, "arm-none-eabi-gdb")
    replacement_path = path if same_path else fake_exe(tmp_path, "replacement-gdb")
    runner = Runner()

    def check(argv, timeout=8, cancel=None):
        if delivered.is_set():
            blocked.set()
            cancel.wait(timeout)
            return ProbeResult(tuple(argv), ProbeOutcome.CANCELLED, None, "", 0.0)
        return runner(argv, timeout, cancel)

    svc = service(check)
    model = HealthModel(service=svc)
    arrived = []
    model.changed.connect(arrived.append)
    emit = model._deliver

    def observe(*reply):
        emit(*reply)
        delivered.set()

    model._deliver = observe
    try:
        model.request([ToolRequest("gdb", path)])
        assert delivered.wait(5)
        model.request([ToolRequest("gdb", replacement_path)], force=True)
        assert blocked.wait(5)
        app.processEvents()
        assert arrived == []
        assert model.health("gdb").state is HealthState.CHECKING
        assert model.health("gdb").path == replacement_path
    finally:
        model.close()


def test_the_tool_manager_opens_at_once_and_checks_tools_in_the_background(app, service, tmp_path, monkeypatch):
    from forgem.ui.tool_manager import ToolManagerDialog
    from forgem.core import toolchain
    service(Runner())
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gdb = fake_exe(bin_dir, "arm-none-eabi-gdb")
    original_detect = toolchain.detect

    def slow_discovery(settings):
        time.sleep(0.8)
        return original_detect(settings)

    monkeypatch.setattr(toolchain, "detect", slow_discovery)
    monkeypatch.setenv("PATH", str(bin_dir))
    settings = Settings()
    settings.gdb_path = gdb

    def slow(argv, timeout):
        time.sleep(0.8)
        return (0, VERSIONS["arm-none-eabi-gdb"]) if argv[0] == gdb else (1, "")
    ticks = Ticks()
    started = time.monotonic()
    dialog = ToolManagerDialog(settings, save=lambda: None, runner=slow)
    opened = time.monotonic() - started
    assert opened < 0.6, f"the dialog took {opened:.2f} s to open"
    assert dialog.rows["gdb"].status.state is tools.ToolState.DETECTING
    assert dialog.rows["gdb"].meta.text() == "Looking for the executable…"
    assert dialog.rows["gdb"].primary.toolTip() == "Cancel tool detection"
    assert spin(app, lambda: dialog.rows["gdb"].status.state is not tools.ToolState.DETECTING)
    assert ticks.worst() < 0.3
    assert dialog.rows["gdb"].status.state is tools.ToolState.INSTALLED
    dialog.detector.wait(5000)
    dialog.deleteLater()


# ------------------------------------------------------------------ CLI
def cli_toolchain(tmp_path, gdb=True):
    return Toolchain(gcc=fake_exe(tmp_path, "arm-none-eabi-gcc"), objcopy=fake_exe(tmp_path, "arm-none-eabi-objcopy"),
                     size=fake_exe(tmp_path, "arm-none-eabi-size"), objdump=fake_exe(tmp_path, "arm-none-eabi-objdump"),
                     gdb=fake_exe(tmp_path, "arm-none-eabi-gdb") if gdb else "")


@pytest.mark.parametrize("case,code", [("healthy", 0), ("missing", 3), ("hanging", 4), ("incompatible", 4)])
def test_toolchain_check_exit_codes(case, code, service, tmp_path, monkeypatch, capsys):
    from forgem import cli
    from forgem.core import toolchain
    service(Runner(hang={"arm-none-eabi-gdb"} if case == "hanging" else (),
                   features=GDB_X86 if case == "incompatible" else GDB_FEATURES))
    monkeypatch.setattr(hs, "VERSION_TIMEOUT", 0.2)
    tc = cli_toolchain(tmp_path, gdb=case != "missing")
    monkeypatch.setattr(toolchain, "detect", lambda: tc)
    if case == "hanging":
        monkeypatch.setattr(hs, "toolchain_requests", lambda t, negotiate=True, ids=None, _real=hs.toolchain_requests: [
            dataclasses.replace(request, timeout=0.2) for request in _real(t, negotiate, ids)])
    args = SimpleNamespace(json=True, check=True, refresh=False, redact=False)
    assert cli.cmd_toolchain(args) == code
    report = json.loads(capsys.readouterr().out)
    assert report["exit_code"] == code
    states = {item["tool"]: item["state"] for item in report["tools"]}
    expected = {"healthy": "available", "missing": "missing", "hanging": "unresponsive",
                "incompatible": "incompatible"}[case]
    assert states["gdb"] == expected
    assert states["arm-gcc"] == "available"
    if code:
        assert "gdb" in report["required_missing"] + report["required_unusable"]
    args.check = False
    assert cli.cmd_toolchain(args) == 0


@pytest.mark.parametrize("tested_platforms,label", [
    ((sys.platform,), "tested version"),
    ((), "untested version"),
])
def test_toolchain_text_output_discloses_health_and_redacts_the_home_folder(
        service, tmp_path, monkeypatch, capsys, tested_platforms, label):
    from forgem import cli
    from forgem.core import toolchain
    service(Runner(), policy=dataclasses.replace(hs.DEFAULT_POLICY, tested_platforms=tested_platforms))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    tc = cli_toolchain(tmp_path)
    monkeypatch.setattr(toolchain, "detect", lambda: tc)
    assert cli.cmd_toolchain(SimpleNamespace(json=False, check=True, refresh=False, redact=True)) == 0
    text = capsys.readouterr().out
    assert "a version answer is not proof" in text
    assert f"Available 16.3; {label}; features negotiated" in text
    assert str(tmp_path) not in text and "~" in text


@pytest.mark.parametrize("case,code", [("healthy", 0), ("missing", 3), ("incompatible", 4)])
def test_doctor_shares_the_toolchain_policy_and_exit_codes(case, code, service, tmp_path, monkeypatch, capsys):
    """``forgem doctor`` reports the same tool answers and ``--check`` codes as ``toolchain``
    (one policy, CMD-01) and adds the engines and the device database without starting anything."""
    from forgem import cli
    from forgem.core import toolchain
    from forgem.core.devices import all_devices
    from forgem.engines.registry import default_registry
    runner = Runner(features=GDB_X86 if case == "incompatible" else GDB_FEATURES)
    service(runner)
    tc = cli_toolchain(tmp_path, gdb=case != "missing")
    monkeypatch.setattr(toolchain, "detect", lambda: tc)
    args = SimpleNamespace(json=True, check=True, refresh=False, redact=False)
    assert cli.cmd_toolchain(args) == code
    plain = json.loads(capsys.readouterr().out)
    assert cli.cmd_doctor(args) == code
    report = json.loads(capsys.readouterr().out)
    assert report["exit_code"] == code
    assert report["tools"] == plain["tools"]
    assert (report["required_missing"], report["required_unusable"]) == (
        plain["required_missing"], plain["required_unusable"])
    assert [row["id"] for row in report["engines"]] == [engine.id for engine in default_registry().engines()]
    assert all(row["executable"] == "" and row["state"] == "missing" for row in report["engines"])
    assert report["devices"] == len(all_devices())
    assert all(argv[0] in tc.__dict__.values() for argv in runner.calls), "only detected tools are asked"
    args.check = False
    assert cli.cmd_doctor(args) == 0


def test_doctor_text_report_redacts_the_home_folder(service, tmp_path, monkeypatch, capsys):
    from forgem import cli
    from forgem.core import toolchain
    service(Runner())
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    tc = cli_toolchain(tmp_path)
    monkeypatch.setattr(toolchain, "detect", lambda: tc)
    assert cli.main(["doctor", "--redact", "--check"]) == 0
    text = capsys.readouterr().out
    assert "a version answer is not proof" in text
    assert "simulation engines:" in text and "QEMU [qemu]: not installed" in text
    assert "devices: " in text and "result: required tools usable" in text
    assert str(tmp_path) not in text


def test_engines_prints_the_installed_build_answer(service, tmp_path, monkeypatch, capsys):
    from forgem import cli
    from forgem.core import toolchain
    service(Runner(boards=BOARDS_PARTIAL))
    qemu = fake_exe(tmp_path, "qemu-system-arm")
    monkeypatch.setattr(toolchain, "detect", lambda: Toolchain(qemu=qemu))
    assert cli.cmd_engines(SimpleNamespace(refresh=True)) == 0
    text = capsys.readouterr().out
    assert "installed build: Available with limitations 9.2.4" in text
    assert "a version answer is not runtime proof" in text
    assert "board netduino2" in text and "board mps2-an385" not in text


# ------------------------------------------------------------------ real tools
REAL = {"arm-gcc": "gcc", "gdb": "gdb", "qemu": "qemu", "renode": "renode"}


@pytest.mark.parametrize("tool_id", sorted(REAL))
def test_installed_tools_answer_with_a_parsed_version(tool_id):
    from forgem.core.toolchain import detect
    from test_real_simulation import QEMU, RENODE
    tc = detect(Settings(renode_path=RENODE or "", qemu_path=QEMU or ""))
    if not getattr(tc, REAL[tool_id]):
        pytest.skip(f"{tool_id} is not installed here")
    svc = HealthService()
    try:
        found = hs.check_toolchain(tc, svc, ids=(tool_id,))[tool_id]
    finally:
        svc.shutdown(wait=True)
    assert found.state in hs.USABLE, found
    assert found.version is not None and found.raw_version
    if tool_id in hs.NEGOTIATORS:
        assert found.negotiated and found.features
