"""M4.2 GUI lifecycle regressions, using deterministic memory transports."""

import json
import threading
import time

import pytest

from conftest import wait_for_gui

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from forgem.debug import live
from forgem.debug.mi_parser import MiRecord, RESULT
from forgem.engines.session import SessionState as S
from forgem.ui import analyzer, debug_session


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


class Memory(live.LiveMemory):
    def read(self, address, size):
        return address.to_bytes(size, "little")


def debugger(monkeypatch):
    session = debug_session.DebugSession(None, None, None, None)
    for state in (S.CONFIGURING, S.READY, S.STARTING, S.PAUSED):
        session.machine.advance(state)
    monkeypatch.setattr(session, "live_channel", lambda: ("qemu", 1))
    return session


def test_reset_signal_invalidates_inflight_round_and_old_session(app, monkeypatch):
    hub = analyzer.LiveHub()
    first = debugger(monkeypatch)
    second = debugger(monkeypatch)
    callbacks = []

    class Catalog:
        def require(self, capability, contract):
            return self

        def reset_command(self):
            return "reset"

    monkeypatch.setattr(first, "server_capabilities", lambda: Catalog())
    monkeypatch.setattr(first.ctl, "monitor", lambda command, callback: callbacks.append(callback))
    monkeypatch.setattr(first.ctl, "list_frames", lambda callback: None)
    hub.set_session(first)
    sampler = hub.sampler
    sampler.add(live.Signal("value", 1))
    entered, release, fresh = threading.Event(), threading.Event(), threading.Event()
    calls = 0

    class GatedMemory(Memory):
        def read(self, address, size):
            nonlocal calls
            calls += 1
            if calls == 2:
                entered.set()
                assert release.wait(5)
            if calls == 4:
                fresh.set()
                sampler.request_stop()
            return super().read(address, size)

    sampler.open_memory = GatedMemory
    subscriber = sampler.events.subscribe()
    try:
        hub.acquire("analyzer")
        assert entered.wait(5)
        first.reset()
        assert sampler._writer.epoch == 1 and callbacks
        callbacks.pop()(MiRecord(RESULT, "done"))
        assert sampler._writer.epoch == 2
        release.set()
        assert fresh.wait(5) and sampler.wait_closed(5)
        from forgem.core.events import Delivery
        events = [delivery.item for delivery in subscriber.get_batch(20, timeout=0)
                  if isinstance(delivery, Delivery)]
        assert [event.epoch for event in events] == [0, 2]
        assert [event.seq for event in events] == [0, 2]
        assert sampler.accounting()["aborted"] == 2
        hub.set_session(second)
        replacement = hub.sampler
        first.samplingDiscontinuity.emit("late old session")
        assert replacement._writer.epoch == 0
        second.samplingDiscontinuity.emit("reset")
        assert replacement._writer.epoch == 1
        hub.set_session(None)
        second.samplingDiscontinuity.emit("late after termination")
        assert replacement.events.state == "closed"
    finally:
        release.set()
        sampler.dispose()
        sampler.wait_closed(5)
        subscriber.close()
        hub.set_session(None)
        hub.deleteLater()
        first.deleteLater()
        second.deleteLater()
        app.processEvents()


@pytest.fixture
def populated_analyzer(app, monkeypatch):
    hub = analyzer.LiveHub()
    session = debugger(monkeypatch)
    hub.set_session(session)
    sampler = hub.sampler
    sampler.open_memory = Memory
    sampler.rate_hz = 1e9
    sampler.add(live.Signal("value", 1))
    rounds = 0

    def finish(*args):
        nonlocal rounds
        rounds += 1
        if rounds == 101:
            sampler.request_stop()

    sampler.extra_reads.append(finish)
    sampler.start()
    assert sampler.wait_closed(5) and sampler.samples == 100
    widget = analyzer.LogicAnalyzer(hub)
    widget.add_signal(live.Signal("value", 1))
    widget.show()
    app.processEvents()
    yield widget, hub, sampler
    widget.cancel_export(closing=True)
    hub.set_session(None)
    widget.close()
    widget.deleteLater()
    hub.deleteLater()
    session.deleteLater()
    app.processEvents()


def test_export_worker_success_repeat_and_failure(app, populated_analyzer, tmp_path, monkeypatch):
    widget, hub, sampler = populated_analyzer
    expected = tmp_path / "expected.csv"
    sampler.export_csv(expected)
    errors = []
    monkeypatch.setattr(analyzer.message, "error", lambda parent, title, detail: errors.append(detail))
    for selected, path in (("CSV (*.csv)", tmp_path / "actual.csv"),
                           ("Observations v1 (*.jsonl)", tmp_path / "actual.jsonl"),
                           ("CSV (*.csv)", tmp_path / "second.csv")):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(path), selected))
        widget.export()
        wait_for_gui(app, lambda: not widget._export_loader.pending)
        assert not errors and path.is_file() and "100 samples written" in widget.status.text()
        if path.suffix == ".csv":
            assert path.read_bytes() == expected.read_bytes()
        else:
            header, *rows = map(json.loads, path.read_text().splitlines())
            assert header["version"] == 1 and len(rows) == 100
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(tmp_path), "CSV"))
    widget.export()
    wait_for_gui(app, lambda: bool(errors))
    assert not widget._export_loader.pending
    assert widget._export_loader.jobs_started == 4


@pytest.mark.parametrize("selected", ["CSV", "Observations v1"])
@pytest.mark.parametrize("closing", ["session", "widget"])
def test_cancel_export_during_write_preserves_destination(app, populated_analyzer, tmp_path,
                                                         monkeypatch, selected, closing):
    widget, hub, sampler = populated_analyzer
    path = tmp_path / "export"
    path.write_bytes(b"previous complete output")
    existing = set(tmp_path.iterdir())
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(path), selected))
    entered, gate, finished = threading.Event(), threading.Event(), threading.Event()
    original = sampler._check_export_cancel

    def checkpoint(token):
        entered.set()
        assert gate.wait(5)
        original(token)

    monkeypatch.setattr(sampler, "_check_export_cancel", checkpoint)
    method = "export_csv" if selected == "CSV" else "export_observations"
    export = getattr(sampler, method)

    def observed(*args):
        try:
            return export(*args)
        finally:
            finished.set()

    monkeypatch.setattr(sampler, method, observed)
    ticks = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()
    try:
        widget.export()
        wait_for_gui(app, entered.is_set)
        wait_for_gui(app, lambda: len(ticks) >= 8)
        began = time.monotonic()
        if closing == "session":
            hub.set_session(None)
        else:
            widget.close()
        assert time.monotonic() - began < .25
        gate.set()
        wait_for_gui(app, finished.is_set)
        wait_for_gui(app, lambda: not any(thread.name == "forgem-sample-export"
                                          for thread in threading.enumerate()))
        assert path.read_bytes() == b"previous complete output"
        assert set(tmp_path.iterdir()) == existing
        assert not widget._export_loader.pending
        assert max(b - a for a, b in zip(ticks, ticks[1:])) < .25
    finally:
        gate.set()
        timer.stop()
