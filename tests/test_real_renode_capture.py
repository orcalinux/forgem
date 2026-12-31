"""M3.4 real Renode capture using the test-authored GPIO firmware."""

import json
import os
import signal
import sys
from pathlib import Path

import pytest
from test_real_simulation import GPIO_BLINK, needs_renode, toolchain, write_main

from forgem.core import assertions, checker, records, renode_capture
from forgem.core.templates import create_project
from forgem.core.workspace import RecordOverrides, RecordingPermissions, save_recording_permissions
from forgem.engines.session import SimulationSession

pytestmark = [
    needs_renode,
    pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pinned real Renode capture runs on Linux"),
]

GPIO_BOUNDED = GPIO_BLINK.replace("for (;;) {", "for (unsigned pulse = 0; pulse < 8; pulse++) {", 1).replace(
    "for (volatile int i = 0; i < 20000; i++) { }", "for (volatile int i = 0; i < 32; i++) { }")
GPIO_BOUNDED = GPIO_BOUNDED[:GPIO_BOUNDED.rindex("}")] + '    for (;;) { __asm__ volatile("wfi"); }\n}\n'


def _run(tmp_path, monkeypatch, grants, caps=None):
    profile = tmp_path / "xdg" / "renode"
    profile.mkdir(parents=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(profile.parent))
    settings = profile / "config"
    original = "[general]\nterminal=Termsharp\nhistory-path=/private/history\n[example]\nprivate=firmware-test\n"
    settings.write_text(original)
    project = create_project(str(tmp_path / "project"), "trace", "STM32F103C8", with_release=False)
    write_main(project, GPIO_BLINK if caps else GPIO_BOUNDED)
    project.target().record.trace = True
    project.target().record.peripheral_logs = ["gpioPortC"]
    project.save()
    if caps:
        save_recording_permissions(project, RecordingPermissions(caps=caps))
    tools = toolchain(qemu=False)
    messages = []
    report = checker.check_project(project.path, tools, str(tmp_path / "build"),
                                   emit=lambda kind, text: messages.append((kind, text)),
                                   simulate=True, run_ms=30, engine="renode",
                                   record=RecordOverrides(record=True, capture=frozenset(grants)))
    target = report.targets[0]
    assert target.record_id, checker.render_text([report])
    with records.RecordStore(project.directory) as store:
        info = store.info(target.record_id)
        assert store.check(target.record_id).ok
    assert settings.read_text() == original
    assert "/private/history" not in str(info.manifest)
    assert "firmware-test" not in str(info.manifest)
    if info.manifest["config_provenance"]["source_kind"] == "user":
        notice = next(index for index, event in enumerate(messages)
                      if event[0] == "notice" and "general.history-path" in event[1])
        launch = next(index for index, event in enumerate(messages)
                      if event[0] == "cmd" and "recorded-renode.config" in event[1])
        assert notice < launch
    folder = Path(project.directory) / ".forgem" / "sessions" / target.record_id
    return tools, info, folder


def test_project_request_alone_does_not_grant_the_native_outputs(tmp_path, monkeypatch):
    _tools, info, folder = _run(tmp_path, monkeypatch, ())
    # GDB stop locations are always kept (specification, "GDB observations"); values are not.
    assert {item["kind"] for item in info.manifest["artifacts"]} <= {"uart", assertions.OBSERVATIONS_KIND}
    assert "uart" in {item["kind"] for item in info.manifest["artifacts"]}
    if (folder / assertions.OBSERVATIONS_FILE).exists():
        observations = json.loads((folder / assertions.OBSERVATIONS_FILE).read_text())
        assert observations["values_recorded"] is False and observations["expressions"] == []
        assert all("values" not in stop for stop in observations["stops"])
    assert info.manifest["capture_reasons"]["trace"] == "not-granted"
    assert info.manifest["capture_reasons"]["peripheral-logs"] == "not-granted"
    assert info.manifest["config_provenance"]["source_kind"]


def test_raw_trace_and_named_peripheral_log_keep_their_clocks(tmp_path, monkeypatch):
    pytest.importorskip("elftools", reason="the official Renode trace reader's test dependency is absent")
    tools, info, folder = _run(tmp_path, monkeypatch, ("trace", "peripheral-logs"))
    artifacts = {item["kind"]: item for item in info.manifest["artifacts"]}
    trace, log = artifacts["execution-trace"], artifacts["peripheral-log"]
    assert info.run_outcome == "ran-to-limit", info.manifest
    assert trace["complete"] and log["complete"], info.manifest
    assert trace["clock"] == "instruction-order"
    assert log["provenance"]["clock_domains"] == ["renode-virtual", "host-wallclock"]
    assert log["clock"] == "renode-virtual"
    lines = (folder / "peripheral-log.log").read_bytes().splitlines()
    assert any(b"WriteUInt32" in line for line in lines)
    assert all(b" | virt: " in line and b"gpioPortC: " in line for line in lines)
    reader_path = Path(os.path.realpath(tools.renode)).parent / "tools" / "execution_tracer"
    monkeypatch.syspath_prepend(str(reader_path))
    from execution_tracer.execution_tracer_reader import read_file
    with (folder / "execution-trace.trace").open("rb") as stream:
        assert stream.read(8) == renode_capture.TRACE_HEADER
        stream.seek(0)
        count = sum(1 for _instruction in read_file(stream, disassemble=False, llvm_disas_path=None))
        assert count > 0
        assert count == assertions.scan_trace((folder / "execution-trace.trace").read_bytes(), set()).instructions


def test_real_renode_event_imports_without_optional_reader_dependencies(tmp_path, monkeypatch):
    from event_import_checks import import_and_collect
    tools, info, folder = _run(tmp_path, monkeypatch, ("trace", "peripheral-logs"))
    by_kind = {item["kind"]: item for item in info.manifest["artifacts"]}
    with records.RecordStore(str(folder.parents[2])) as store:
        trace, blocks = import_and_collect(store, info, by_kind["execution-trace"])
        scan = assertions.scan_trace((folder / "execution-trace.trace").read_bytes(), set())
        assert trace.complete and not scan.problem and scan.instructions > 0
        assert sum(block.item_count for block in blocks) == scan.instructions
        log, events = import_and_collect(store, info, by_kind["peripheral-log"])
        lines = (folder / "peripheral-log.log").read_bytes().splitlines()
        assert log.complete and len(events) == len(lines) > 0
        assert any(event.payload["direction"] == "write" and event.payload["value"] == 0x2000 for event in events)
        observations, stops = import_and_collect(store, info, by_kind["gdb-observations"])
        raw = json.loads((folder / assertions.OBSERVATIONS_FILE).read_bytes())
        assert observations.complete and len(stops) == len(raw["stops"]) > 0
        assert [event.payload["reason"] for event in stops] == [stop["reason"] for stop in raw["stops"]]
        assert store.check(info.record_id).ok


def test_native_trace_that_hits_the_staging_ceiling_is_incomplete(tmp_path, monkeypatch):
    caps = {"artifact": 4096, "record": 256 * 1024, "project": 1024 * 1024}
    _tools, info, _folder = _run(tmp_path, monkeypatch, ("trace",), caps)
    trace = next(item for item in info.manifest["artifacts"] if item["kind"] == "execution-trace")
    assert info.run_outcome == "capture-limit", info.manifest
    assert info.state == "finalized" and not trace["complete"] and trace["dropped_bytes"] > 0
    assert trace["stored_bytes"] == caps["artifact"]
    assert trace["staged_bytes"] >= records.Caps.from_dict(caps)[0].staging_ceiling


def test_a_crash_finalizes_without_claiming_a_complete_trace(tmp_path, monkeypatch):
    mark_running = SimulationSession.mark_running

    def crash(session, *args, **kwargs):
        mark_running(session, *args, **kwargs)
        os.killpg(os.getpgid(session.pid), signal.SIGKILL)

    monkeypatch.setattr(SimulationSession, "mark_running", crash)
    _tools, info, _folder = _run(tmp_path, monkeypatch, ("trace",))
    assert info.run_outcome == "engine-crashed" and info.state == "finalized"
    trace = next(item for item in info.manifest["artifacts"] if item["kind"] == "execution-trace")
    assert not trace["complete"] and not trace["flush_confirmed"]
