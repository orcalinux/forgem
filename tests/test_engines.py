"""Engine adapter framework: state machine, adapter contract, real-process session lifecycle.

The session tests run a small Python program as the "simulator" (a real process
with a real child), so process-group cleanup, timeouts and exits are exercised
for real.  Real Renode and QEMU sessions are covered in test_real_simulation.py.
"""

import os
import sys
import tempfile
import textwrap
import time

import pytest
from elfmaker import Sec, make_elf, vectors

from forgem.core import simulator
from forgem.core.project import DebugSettings, Project, Target
from forgem.core.simulator import SimPlan, SimulatorError
from forgem.core.toolchain import Toolchain
from forgem.engines import ports
from forgem.engines.contracts import CAPABILITY_LABELS, Capability, SimulationEngine
from forgem.engines.registry import EngineRegistry, default_registry
from forgem.engines.session import (ACTIVE, TRANSITIONS, InvalidTransition, SessionState as S,
                                    SessionStateMachine, SimulationSession)


# ------------------------------------------------------------ state machine
def test_every_listed_transition_is_allowed_and_nothing_else():
    for start, allowed in TRANSITIONS.items():
        for new in S:
            m = SessionStateMachine()
            m._state = start
            if new in allowed:
                m.advance(new)
                assert m.state is new
            else:
                with pytest.raises(InvalidTransition):
                    m.advance(new)
                assert m.state is start


def test_disposed_is_final_and_every_state_can_reach_it():
    assert TRANSITIONS[S.DISPOSED] == frozenset()
    for start in S:
        seen, todo = {start}, [start]
        while todo:
            for nxt in TRANSITIONS[todo.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        assert S.DISPOSED in seen, start


def test_listeners_and_history():
    m = SessionStateMachine()
    events = []
    m.subscribe(lambda old, new, why: events.append((old, new, why)))
    m.advance(S.CONFIGURING)
    m.advance(S.READY, "board")
    assert not m.advance_if(S.RUNNING)          # READY cannot run before STARTING
    assert events == [(S.CREATED, S.CONFIGURING, ""), (S.CONFIGURING, S.READY, "board")]
    assert [s for s, _ in m.history] == [S.CREATED, S.CONFIGURING, S.READY]


# ---------------------------------------------------------- adapter contract
@pytest.fixture
def fake_renode(tmp_path):
    root = tmp_path / "renode"
    (root / "platforms" / "cpus").mkdir(parents=True)
    for f in ("stm32f103.repl", "stm32f4.repl", "nrf52840.repl"):
        (root / "platforms" / "cpus" / f).write_text("// stock platform\n")
    exe = root / "renode"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    return str(exe)


def _project(folder, device="STM32F103C8", machine="", build=True):
    t = Target(name="Debug", device=device, cpu="cortex-m3", debug=DebugSettings(probe="simulator",
                                                                                 sim_machine=machine))
    p = Project(name="fw", targets=[t])
    p.path = str(folder / "fw.forgem")
    os.makedirs(p.output_dir(t), exist_ok=True)
    if build:
        with open(p.elf_path(t), "wb") as fh:
            fh.write(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    return p, t


ENGINES = default_registry().engines()


def test_registry_holds_both_engines_in_preference_order():
    assert [e.id for e in ENGINES] == ["renode", "qemu"]


@pytest.mark.parametrize("engine", ENGINES, ids=lambda e: e.id)
class TestEngineContract:
    """What every adapter must satisfy; a new engine is added to the registry and passes these."""

    def test_identity_and_capabilities(self, engine):
        assert isinstance(engine, SimulationEngine)
        assert engine.id.isidentifier() and engine.id == engine.id.lower() and engine.display_name
        caps = engine.capabilities()
        assert caps and all(isinstance(c, Capability) for c in caps)
        assert Capability.GDB_SERVER in caps          # stepping and breakpoints go through GDB
        assert all(c in CAPABILITY_LABELS for c in caps)

    def test_not_installed(self, engine, tmp_path):
        p, t = _project(tmp_path)
        tc = Toolchain()
        assert engine.executable(tc) == "" and engine.targets(tc) == [] and engine.version("") == ""
        verdict = engine.suitability(p, t, tc)
        assert not verdict and "not found" in verdict.reason
        with pytest.raises(SimulatorError, match="not found"):
            EngineRegistry([engine]).plan(p, t, tc, engine_id=engine.id)

    def test_targets_round_trip_through_the_saved_choice(self, engine, tmp_path, fake_renode):
        tc = Toolchain(qemu="/bin/qemu", renode=fake_renode)
        targets = engine.targets(tc)
        assert targets and all(x.engine == engine.id and x.description for x in targets)
        for x in targets:
            assert engine.claims(x.id)
            assert all(not other.claims(x.id) for other in ENGINES if other is not engine)

    def test_unbuilt_firmware_is_explained(self, engine, tmp_path, fake_renode):
        p, t = _project(tmp_path, build=False)
        verdict = engine.suitability(p, t, Toolchain(qemu="/bin/qemu", renode=fake_renode))
        assert not verdict and "build the project first" in verdict.reason

    def test_plan(self, engine, tmp_path, fake_renode):
        p, t = _project(tmp_path)
        tc = Toolchain(qemu="/bin/qemu", renode=fake_renode)
        assert engine.suitability(p, t, tc)
        plan = engine.plan(p, t, tc, 4555)
        assert isinstance(plan, SimPlan) and plan.backend == engine.id
        assert engine.executable(tc) in plan.argv and plan.gdb_port == 4555
        assert any("4555" in a for a in plan.argv) or "4555" in open(
            os.path.join(plan.workdir, "forgem.resc")).read()
        assert plan.live and plan.live[0] == engine.id and plan.live[1] != 4555
        assert engine.claims(plan.board)
        simulator.discard_workdir(plan)


def test_selection_rules(tmp_path, fake_renode):
    reg = default_registry()
    p, t = _project(tmp_path)
    both = Toolchain(qemu="/bin/qemu", renode=fake_renode)
    assert reg.select(p, t, both).id == "renode"                     # models the chip's peripherals
    assert reg.select(p, t, Toolchain(qemu="/bin/qemu")).id == "qemu"
    assert reg.select(p, t, both, engine_id="qemu").id == "qemu"     # forgem simulate --engine qemu
    (tmp_path / "b").mkdir()
    p2, t2 = _project(tmp_path / "b", device="LPC1768")
    assert reg.select(p2, t2, both).id == "qemu"                     # no Renode model for the chip
    with pytest.raises(SimulatorError, match="Renode has no model for LPC1768"):
        reg.select(p2, t2, both, engine_id="renode")
    t.debug.sim_machine = "netduino2"
    assert reg.select(p, t, both).id == "qemu"
    t.debug.sim_machine = "foo:bar"
    with pytest.raises(SimulatorError, match="unknown simulated board"):
        reg.select(p, t, both)
    with pytest.raises(SimulatorError, match="No simulator is installed"):
        reg.select(p2, t2, Toolchain())
    with pytest.raises(SimulatorError, match="unknown simulator 'gem5'"):
        reg.get("gem5")


def test_registry_refuses_bad_engines():
    reg = EngineRegistry()
    with pytest.raises(TypeError):
        reg.register(object())
    engine = default_registry().get("qemu")
    reg.register(engine)
    with pytest.raises(ValueError):
        reg.register(engine)


# ------------------------------------------------------- session lifecycle
FAKE_ENGINE = textwrap.dedent("""
    import os, signal, subprocess, sys, time
    mode, pidfile = sys.argv[1], sys.argv[2]
    child = subprocess.Popen([sys.executable, "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(120)"])
    open(pidfile, "w").write(str(child.pid))
    if mode == "exit":
        sys.exit(3)
    if mode != "silent":
        print("Renode-like log line", flush=True)
        print("GDB server with all CPUs started on port 3333", flush=True)
    if mode == "die-later":
        time.sleep(0.5)
        sys.exit(7)
    signal.signal(signal.SIGTERM, signal.SIG_IGN) if mode == "stubborn" else None
    time.sleep(120)
""")


def _gone(pid: int, wait: float = 5.0) -> bool:
    from conftest import process_gone
    return process_gone(pid, wait)


@pytest.fixture
def fake_plan(tmp_path):
    script = tmp_path / "fake_engine.py"
    script.write_text(FAKE_ENGINE)

    def make(mode="ok", ready=r"GDB server.*started on port", owned=False, gdb_port=0):
        work = tempfile.mkdtemp(prefix="forgem-renode-") if owned else ""
        live = simulator.free_port()
        return SimPlan([sys.executable, str(script), mode, str(tmp_path / "child.pid")], "renode",
                       "renode:fake", "fake engine", {}, ready, work, live=("renode", live),
                       gdb_port=gdb_port or simulator.free_port(), owns_workdir=owned)
    return make


posix_only = pytest.mark.skipif(os.name != "posix", reason="process groups")


@posix_only
def test_session_full_lifecycle_cleans_up_process_group_ports_and_workdir(fake_plan, tmp_path):
    lines = []
    plan = fake_plan(owned=True)
    session = SimulationSession("renode", on_line=lines.append)
    session.use_plan(plan)
    assert session.state is S.READY
    assert ports.is_reserved(plan.gdb_port) and ports.is_reserved(plan.live[1])
    assert simulator.free_port(plan.gdb_port) != plan.gdb_port      # a second session gets another port
    assert session.start(ready_timeout=20)
    assert session.state is S.PAUSED and session.alive()
    session.mark_running()
    assert session.state is S.RUNNING
    session.mark_halted("breakpoint")
    assert session.state is S.PAUSED
    child = int((tmp_path / "child.pid").read_text())
    leader = session.pid
    session.dispose()
    assert session.state is S.DISPOSED
    assert [s for s, _ in session.machine.history] == [S.CREATED, S.CONFIGURING, S.READY, S.STARTING, S.PAUSED,
                                                       S.RUNNING, S.PAUSED, S.STOPPING, S.STOPPED, S.DISPOSED]
    assert _gone(leader) and _gone(child)              # the child ignored SIGTERM: the group got SIGKILL
    assert not ports.is_reserved(plan.gdb_port) and not ports.is_reserved(plan.live[1])
    assert not os.path.exists(plan.workdir)
    assert any("Renode-like" in ln for ln in lines) and "GDB server" in session.output()
    assert session.serial() == {"serial": session.output().encode()}
    session.dispose()                                  # idempotent


@posix_only
def test_stubborn_engine_is_killed(fake_plan, tmp_path):
    with SimulationSession("renode") as session:
        session.use_plan(fake_plan("stubborn"))
        assert session.start(ready_timeout=20)
        started = time.monotonic()
        session.stop(grace=0.5)
        assert session.state is S.STOPPED and time.monotonic() - started < 8
        assert not session.alive()


@posix_only
def test_ready_timeout_fails_and_kills(fake_plan, tmp_path):
    with SimulationSession("renode") as session:
        session.use_plan(fake_plan("silent"))
        started = time.monotonic()
        assert not session.start(ready_timeout=1.0)
        assert 0.9 < time.monotonic() - started < 10
        assert session.state is S.FAILED and "did not start its GDB server within 1 s" in session.failure
        assert not session.alive()
    assert _gone(int((tmp_path / "child.pid").read_text()))
    assert session.state is S.DISPOSED and session.failure


@posix_only
def test_early_exit_is_reported_without_waiting_for_the_timeout(fake_plan):
    with SimulationSession("renode") as session:
        session.use_plan(fake_plan("exit"))
        started = time.monotonic()
        assert not session.start(ready_timeout=30)
        assert time.monotonic() - started < 5
        assert session.state is S.FAILED and "exited" in session.failure


@posix_only
def test_an_engine_that_cannot_be_executed_reports_why_even_when_its_output_lags(fake_plan, tmp_path):
    """Hosted run 49198134722 (macOS, Python 3.10) reported only 'exited with code 127': the
    guardian's 'could not start' line had not been read when the failure was recorded."""
    plan = fake_plan()
    plan.argv = [str(tmp_path / "no-such-engine")]
    with SimulationSession("renode") as session:
        drain = session._drain_output

        def lagging_drain():
            time.sleep(1.3)
            drain()

        session._drain_output = lagging_drain
        session.use_plan(plan)
        assert not session.start(ready_timeout=30)
        assert session.state is S.FAILED
        assert "could not start" in session.failure and "no-such-engine" in session.failure, session.failure


@posix_only
def test_exit_after_ready_moves_to_failed(fake_plan):
    with SimulationSession("renode") as session:
        session.use_plan(fake_plan("die-later"))
        assert session.start(ready_timeout=20)
        end = time.monotonic() + 10
        while session.state is not S.FAILED and time.monotonic() < end:
            time.sleep(0.05)
        assert session.state is S.FAILED and "exited with code 7" in session.failure
        assert session.exit_code == 7


@posix_only
def test_wall_clock_limit(fake_plan):
    with SimulationSession("renode") as session:
        session.use_plan(fake_plan())
        assert session.start(ready_timeout=20, wall_clock_limit=0.8)
        end = time.monotonic() + 10
        while session.state is not S.FAILED and time.monotonic() < end:
            time.sleep(0.05)
        assert session.watchdog_fired and "wall-clock limit" in session.failure


def test_engine_without_ready_pattern_is_ready_when_alive(fake_plan):
    with SimulationSession("qemu") as session:
        session.use_plan(fake_plan(ready=""))
        assert session.start() and session.state is S.PAUSED


def test_stop_while_configuring_is_a_cancellation_not_a_failure():
    m = SessionStateMachine()
    m.advance(S.CONFIGURING)
    m.advance(S.STOPPING, "stop requested while planning")
    m.advance(S.STOPPED)
    m.advance(S.DISPOSED)
    assert S.FAILED not in [s for s, _ in m.history]


def test_cancel_before_start_creates_no_process(fake_plan, tmp_path):
    plan = fake_plan()
    session = SimulationSession("renode")
    session.use_plan(plan)
    session.cancel()
    assert not session.start(ready_timeout=20)
    assert session.state is S.READY and session.pid is None and session.cancelled
    assert not (tmp_path / "child.pid").exists()
    session.dispose()
    assert session.state is S.DISPOSED and not ports.is_reserved(plan.gdb_port)


@posix_only
def test_cancel_during_the_ready_wait_stops_the_group_quickly(fake_plan, tmp_path):
    import threading
    session = SimulationSession("renode")
    session.use_plan(fake_plan("silent"))
    threading.Timer(0.5, session.cancel).start()
    started = time.monotonic()
    assert not session.start(ready_timeout=60)
    assert time.monotonic() - started < 5                 # not the 60 s ready timeout
    assert session.state is S.STOPPED and not session.failure
    assert [s for s, _ in session.machine.history][-2:] == [S.STOPPING, S.STOPPED]
    assert _gone(int((tmp_path / "child.pid").read_text()))
    session.dispose()
    assert session.state is S.DISPOSED


@posix_only
def test_cancel_interrupts_the_no_pattern_grace(fake_plan):
    session = SimulationSession("qemu")
    session.use_plan(fake_plan(ready=""))
    session.cancel()
    assert not session.start() and session.state is S.READY
    session.dispose()


@posix_only
def test_require_ready_false_accepts_a_live_server_that_never_said_so(fake_plan, tmp_path):
    with SimulationSession("openocd") as session:
        session.use_plan(fake_plan("silent"))
        started = time.monotonic()
        assert session.start(ready_timeout=0.5, require_ready=False)
        assert time.monotonic() - started < 5
        assert session.state is S.PAUSED and session.alive() and not session.ready_seen
    assert _gone(int((tmp_path / "child.pid").read_text()))


@posix_only
def test_require_ready_false_still_fails_when_the_server_exits(fake_plan):
    with SimulationSession("openocd") as session:
        session.use_plan(fake_plan("exit"))
        assert not session.start(ready_timeout=5, require_ready=False)
        assert session.state is S.FAILED and "exited" in session.failure


@posix_only
def test_dispose_grace_bounds_a_stubborn_engine(fake_plan):
    session = SimulationSession("renode")
    session.use_plan(fake_plan("stubborn"))
    assert session.start(ready_timeout=20)
    started = time.monotonic()
    session.dispose(grace=0.3)
    assert session.state is S.DISPOSED and time.monotonic() - started < 3


def test_configure_failure_and_consumer_errors(fake_plan):
    session = SimulationSession("renode")
    with pytest.raises(SimulatorError):
        session.configure(lambda: (_ for _ in ()).throw(SimulatorError("no board")))
    assert session.state is S.FAILED and session.failure == "no board"
    session.dispose()
    assert session.state is S.DISPOSED

    def broken(_line):
        raise RuntimeError("consumer bug")
    with SimulationSession("renode", on_line=broken) as s2:
        s2.use_plan(fake_plan())
        assert s2.start(ready_timeout=20)                 # the drain survives a failing consumer


def test_serial_reads_log_files(tmp_path, fake_plan):
    log = tmp_path / "usart1.txt"
    log.write_bytes(b"hello\r\n")
    plan = fake_plan()
    plan.serial_logs = {"usart1": str(log), "usart2": str(tmp_path / "missing.txt")}
    session = SimulationSession("renode")
    session.use_plan(plan)
    assert session.serial() == {"usart1": b"hello\r\n"}
    session.dispose()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="named pipes are POSIX only")
def test_serial_never_opens_a_recorded_runs_capture_pipe(tmp_path, fake_plan):
    pipe = tmp_path / "serial0.bin"
    os.mkfifo(pipe, 0o600)
    plan = fake_plan()
    plan.serial_logs = {"serial0": str(pipe)}
    session = SimulationSession("qemu")
    session.use_plan(plan)
    started = time.monotonic()
    assert session.serial() == {}
    assert time.monotonic() - started < 1.0
    session.dispose()


def test_discard_workdir_only_removes_its_own_temp_folder(tmp_path):
    mine = tempfile.mkdtemp(prefix="forgem-renode-")
    other = tempfile.mkdtemp(prefix="other-")
    user = tmp_path / "forgem-renode-user"
    user.mkdir()
    plan = lambda folder, owned=True: SimPlan([], "renode", "b", "d", {}, "", folder, owns_workdir=owned)  # noqa: E731
    assert not simulator.discard_workdir(plan(mine, owned=False)) and os.path.isdir(mine)
    assert not simulator.discard_workdir(plan(other)) and os.path.isdir(other)
    assert not simulator.discard_workdir(plan(str(user))) and user.is_dir()     # not in the temp folder
    assert simulator.discard_workdir(plan(mine)) and not os.path.exists(mine)


def test_renode_plans_own_their_workdir(tmp_path, fake_renode):
    p, t = _project(tmp_path)
    plan = simulator.plan_simulation(p, t, Toolchain(renode=fake_renode))
    assert plan.owns_workdir and os.path.basename(plan.workdir).startswith("forgem-renode-")
    session = SimulationSession("renode")
    session.use_plan(plan)
    session.dispose()
    assert not os.path.exists(plan.workdir)
    assert not simulator.plan_simulation(p, t, Toolchain(qemu="/bin/qemu")).owns_workdir


def test_active_states_are_the_ones_with_a_process():
    assert ACTIVE == {S.STARTING, S.PAUSED, S.RUNNING}
