"""Live sampler stop never waits on the caller's (Qt GUI) thread (ENG-01).

The transports here are in-process fakes whose reads and connects block on a
gate the test controls, so a side channel that is slow to answer or close is
reproduced deterministically.  The Qt tests measure that the event loop keeps
dispatching timer events while a stopped run is still closing, and that the
closed notification arrives on the GUI thread afterwards.
"""

from __future__ import annotations

import struct
import threading
import time

import pytest

from forgem.debug import live

GATE_S = 1.5          # how long a blocked read/connect would hold a blocking stop
FAST_S = 0.25         # a non-blocking call must return well inside this
NEVER = 1_000_000_000


class GatedMemory(live.LiveMemory):
    """Reads return ``value``; after ``free_reads`` reads, each read blocks until ``gate`` opens."""

    name = "gated"

    def __init__(self, gate, entered, value=7, free_reads=0, log=None, tag=""):
        self.gate, self.entered, self.value, self.free_reads = gate, entered, value, free_reads
        self.reads = 0
        self.closed_on = None
        self.log = log if log is not None else []
        self.tag = tag
        self.log.append(("open", tag))

    def read(self, addr, n):
        self.reads += 1
        if self.reads > self.free_reads:
            self.entered.set()
            self.gate.wait(10)
        return struct.pack("<I", self.value)[:n]

    def close(self):
        self.closed_on = threading.current_thread()
        self.log.append(("close", self.tag))


def _wait(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


def _blocked_sampler(**kwargs):
    gate, entered = threading.Event(), threading.Event()
    made = []

    def open_memory():
        made.append(GatedMemory(gate, entered, **kwargs))
        return made[-1]

    sampler = live.Sampler(open_memory, rate_hz=500)
    sampler.add(live.Signal("g", 0x20000000))
    return sampler, gate, entered, made


# ------------------------------------------------------------- sampler only
def test_request_stop_returns_while_a_read_is_blocked_and_records_nothing_late():
    sampler, gate, entered, made = _blocked_sampler(free_reads=3)
    try:
        sampler.start()
        assert entered.wait(5)
        recorded = len(sampler.snapshot("g")[0])
        samples = sampler.samples
        began = time.monotonic()
        sampler.request_stop()
        assert time.monotonic() - began < FAST_S
        assert not sampler.running and sampler.closing
        gate.set()
        assert sampler.wait_closed(5)
        assert len(sampler.snapshot("g")[0]) == recorded and sampler.samples == samples
        assert not sampler.closing and not sampler.error
        assert made[0].closed_on is not None and made[0].closed_on is not threading.current_thread()
    finally:
        gate.set()
        sampler.stop()


def test_request_stop_during_connect_closes_the_late_connection_without_an_error():
    gate, opened = threading.Event(), []
    connecting = threading.Event()

    def slow_open():
        connecting.set()
        gate.wait(10)
        opened.append(GatedMemory(threading.Event(), threading.Event(), free_reads=NEVER))
        return opened[-1]

    sampler = live.Sampler(slow_open)
    sampler.add(live.Signal("g", 0x20000000))
    sampler.start()
    assert connecting.wait(5)
    began = time.monotonic()
    sampler.request_stop()
    assert time.monotonic() - began < FAST_S and not sampler.running
    gate.set()
    assert sampler.wait_closed(5)
    assert opened and opened[0].closed_on is not None and opened[0].reads == 0
    assert not sampler.error and not sampler.backend and sampler.samples == 0


def test_a_connection_failure_after_stop_is_not_reported_but_one_before_stop_is():
    gate = threading.Event()

    def refused():
        gate.wait(10)
        raise live.LiveError("connection refused")

    sampler = live.Sampler(refused)
    sampler.start()
    sampler.request_stop()
    gate.set()
    assert sampler.wait_closed(5) and sampler.error == ""

    def refused_now():
        raise live.LiveError("connection refused")

    failing = live.Sampler(refused_now)
    failing.start()
    assert failing.wait_closed(5) and failing.error == "connection refused" and not failing.running


def test_restart_while_closing_waits_for_the_old_connection_and_only_the_new_run_records():
    log = []
    gates = [threading.Event(), threading.Event()]
    entered = [threading.Event(), threading.Event()]
    runs = []

    def open_memory():
        index = len(runs)
        runs.append(GatedMemory(gates[index], entered[index], value=10 + index,
                                free_reads=2 if index == 0 else NEVER, log=log, tag=str(index)))
        return runs[-1]

    sampler = live.Sampler(open_memory, rate_hz=500)
    sampler.add(live.Signal("g", 0x20000000))
    try:
        sampler.start()
        assert entered[0].wait(5)
        sampler.request_stop()
        began = time.monotonic()
        sampler.start()                              # Start again at once: the first run is still blocked
        assert time.monotonic() - began < FAST_S
        assert sampler.running and sampler.closing
        time.sleep(0.1)
        assert len(runs) == 1                        # the new run has not connected beside the old one
        gates[0].set()
        assert _wait(lambda: len(sampler.snapshot("g")[1]) > 5)
        assert log[:3] == [("open", "0"), ("close", "0"), ("open", "1")]
        values = sampler.snapshot("g")[1]
        assert values.count(10) == 2                 # the old run's late read never landed after its stop
        assert all(value == 11 for value in values[2:])
        assert sampler.running and not sampler.closing
    finally:
        gates[0].set()
        sampler.stop()
    assert sampler.wait_closed(5) and runs[1].closed_on is not None


def test_late_rtos_observation_is_not_committed_after_stop():
    gate, entered = threading.Event(), threading.Event()
    memory = GatedMemory(gate, entered, value=0x2000, free_reads=NEVER)
    rtos = live.RtosSampler(0x100, 0)
    calls = []
    original = rtos.observe

    def blocking_observe(mem):
        calls.append(1)
        if len(calls) > 2:
            entered.set()
            gate.wait(10)
        return original(mem)

    rtos.observe = blocking_observe
    sampler = live.Sampler(lambda: memory, rate_hz=500)
    sampler.extra_reads = [rtos]
    try:
        sampler.start()
        assert entered.wait(5)
        counted = sum(rtos.data()[1].values())
        sampler.request_stop()
        gate.set()
        assert sampler.wait_closed(5)
        assert counted == 2 and sum(rtos.data()[1].values()) == counted
    finally:
        gate.set()
        sampler.stop()


def test_cancelled_restart_does_not_bypass_a_connection_that_is_still_closing():
    old_gate, old_entered = threading.Event(), threading.Event()
    new_opened = threading.Event()
    opened = []

    def open_memory():
        if not opened:
            memory = GatedMemory(old_gate, old_entered)
        else:
            memory = GatedMemory(threading.Event(), threading.Event(), free_reads=NEVER)
            new_opened.set()
        opened.append(memory)
        return memory

    sampler = live.Sampler(open_memory)
    sampler.add(live.Signal("counter", 0x20000000))
    try:
        sampler.start()
        assert old_entered.wait(5)
        sampler.request_stop()
        sampler.start()
        sampler.request_stop()
        sampler.start()
        assert not new_opened.wait(0.15)
        old_gate.set()
        assert new_opened.wait(5)
        assert opened[0].closed_on is not None
        assert _wait(lambda: len(sampler.snapshot("counter")[0]) > 0)
    finally:
        old_gate.set()
        sampler.stop()
    assert len(opened) == 2 and all(memory.closed_on is not None for memory in opened)


def test_blocking_stop_contract_is_kept_for_non_gui_callers():
    sampler, gate, entered, made = _blocked_sampler(free_reads=1)
    sampler.start()
    assert entered.wait(5)
    threading.Timer(0.2, gate.set).start()
    sampler.stop(wait=5)
    assert not sampler.running and not sampler.closing and made[0].closed_on is not None


def test_on_finished_runs_on_the_worker_after_the_transport_is_closed():
    sampler, gate, entered, made = _blocked_sampler(free_reads=0)
    seen = []
    sampler.on_finished = lambda: seen.append((threading.current_thread(), made[0].closed_on))
    sampler.start()
    assert entered.wait(5)
    sampler.request_stop()
    gate.set()
    assert sampler.wait_closed(5)
    assert seen and seen[0][0] is seen[0][1] and seen[0][0] is not threading.current_thread()


# ------------------------------------------------------------------ Qt hub
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class _Session:
    state = "running"

    def __init__(self, channel=("renode", 1)):
        self._channel = channel

    def live_channel(self):
        return self._channel


def _hub_with_gated_sampler(app):
    from forgem.ui.analyzer import LiveHub
    hub = LiveHub()
    hub.set_session(_Session())
    gate, entered = threading.Event(), threading.Event()
    made = []

    def open_memory():
        made.append(GatedMemory(gate, entered, free_reads=2))
        return made[-1]

    hub.sampler.open_memory = open_memory
    hub.sampler.add(live.Signal("g", 0x20000000))
    return hub, gate, entered, made


def _pump_while(seconds, ticks):
    """Run the real Qt event loop for ``seconds`` with a 10 ms timer recording when it fires."""
    from PySide6.QtCore import QEventLoop, QTimer
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    loop = QEventLoop()
    timer.start()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()
    timer.stop()


@pytest.mark.parametrize("how", ["release", "stop_all", "session_end"])
def test_hub_stop_keeps_the_event_loop_running_while_the_side_channel_closes(app, how):
    hub, gate, entered, made = _hub_with_gated_sampler(app)
    changes = []
    hub.stateChanged.connect(lambda: changes.append((threading.current_thread(), hub.closing)))
    sampler = hub.sampler
    try:
        hub.acquire("analyzer")
        assert entered.wait(5)
        began = time.monotonic()
        if how == "release":
            hub.release("analyzer")
        elif how == "stop_all":
            hub.stop_all()
        else:
            hub.set_session(None)
            assert hub.recorded is sampler          # disconnecting keeps the waveform
        returned = time.monotonic() - began
        assert returned < FAST_S, f"{how} blocked the GUI thread for {returned:.3f} s"
        assert not hub.running and hub.closing
        threading.Timer(GATE_S, gate.set).start()   # the transport answers only after GATE_S
        ticks = []
        _pump_while(GATE_S + 0.6, ticks)
        gaps = [later - earlier for earlier, later in zip(ticks, ticks[1:])]
        assert len(ticks) > GATE_S / 0.05 and max(gaps) < 0.25, (len(ticks), max(gaps or [0]))
        assert sampler.wait_closed(2) and made[0].closed_on is not None
        assert not hub.closing
        # the worker's completion reached the GUI thread through the queued signal
        assert changes[-1] == (threading.main_thread(), False)
    finally:
        gate.set()
        sampler.stop()


def test_analyzer_shows_closing_then_ready_and_start_stays_available(app):
    from forgem.ui.analyzer import LogicAnalyzer
    from forgem.ui.analyzer_state import CLOSING_STATUS
    hub, gate, entered, made = _hub_with_gated_sampler(app)
    analyzer = LogicAnalyzer(hub)
    analyzer.add_signal(live.Signal("g", 0x20000000))
    sampler = hub.sampler
    try:
        hub.acquire("analyzer")
        assert entered.wait(5)
        analyzer._update_state()
        assert analyzer.run_btn.text() == "Stop"
        hub.release("analyzer")
        assert analyzer.run_btn.text() == "Start" and analyzer.run_btn.isEnabled()
        assert analyzer._controls.status == CLOSING_STATUS
        gate.set()
        assert sampler.wait_closed(5)
        _pump_while(0.1, [])
        assert analyzer._controls.status.startswith("Ready")
    finally:
        gate.set()
        sampler.stop()
        analyzer.deleteLater()


def test_closing_status_never_hides_that_the_debug_session_ended():
    from forgem.ui.analyzer_state import (CLOSING_STATUS, Acquisition, AnalyzerState, Link,
                                          Target, derive)
    ended = derive(AnalyzerState(link=Link.DISCONNECTED, acquisition=Acquisition.IDLE,
                                 recorded=True, closing=True, signals=1, enabled_signals=1))
    assert ended.status == "Debug session ended · showing the last recording"
    assert not ended.start_enabled
    no_channel = derive(AnalyzerState(link=Link.NO_CHANNEL, closing=True, signals=1, enabled_signals=1))
    assert no_channel.status != CLOSING_STATUS
    live_session = derive(AnalyzerState(link=Link.CONNECTED, target=Target.RUNNING, closing=True,
                                        recorded=True, signals=1, enabled_signals=1, channel="renode"))
    assert live_session.status == CLOSING_STATUS and live_session.start_enabled


def test_session_end_while_the_old_channel_is_closing_reports_the_ended_session(app):
    from forgem.ui.analyzer import LogicAnalyzer
    hub, gate, entered, made = _hub_with_gated_sampler(app)
    analyzer = LogicAnalyzer(hub)
    analyzer.add_signal(live.Signal("g", 0x20000000))
    sampler = hub.sampler
    try:
        hub.acquire("analyzer")
        assert entered.wait(5)
        assert _wait(lambda: len(sampler.snapshot("g")[0]) > 0)
        hub.release("analyzer")
        hub.set_session(None)
        assert hub.closing
        analyzer._update_state()
        assert analyzer._controls.status == "Debug session ended · showing the last recording"
        assert not analyzer.run_btn.isEnabled()
    finally:
        gate.set()
        assert sampler.wait_closed(5)
        sampler.stop()
        _pump_while(0.05, [])
        analyzer.deleteLater()


def test_late_worker_completion_after_the_hub_is_destroyed_is_harmless(app):
    from PySide6.QtCore import QCoreApplication, QEvent
    hub, gate, entered, made = _hub_with_gated_sampler(app)
    sampler = hub.sampler
    hub.acquire("analyzer")
    assert entered.wait(5)
    hub.stop_all()
    hub.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gate.set()
    assert sampler.wait_closed(5) and made[0].closed_on is not None
    _pump_while(0.05, [])


def test_a_previous_sessions_late_read_cannot_touch_the_new_sessions_sampler(app):
    hub, gate, entered, made = _hub_with_gated_sampler(app)
    old = hub.sampler
    try:
        hub.acquire("analyzer")
        assert entered.wait(5)
        before = len(old.snapshot("g")[0])
        hub.set_session(_Session(("renode", 2)))
        new = hub.sampler
        assert new is not old and hub.recorded is None and not new.running
        gate.set()
        assert old.wait_closed(5)
        assert len(old.snapshot("g")[0]) == before and new.snapshot("g") == ([], []) and new.samples == 0
        assert new.open_memory.args == ("renode", 2)        # bound to its own endpoint
    finally:
        gate.set()
        old.stop()
