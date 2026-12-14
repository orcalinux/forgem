"""How a recorded run captures engine output (ADR 0011, Phase 03 M3.1, the staging ceiling).

QEMU writes a recorded run's serial port into a named pipe that the recorder drains, so the
staging ceiling ``min(artifact + 16 MiB, 2 × artifact)`` is a hard bound: nothing is staged on
disk and the engine is stopped once it has offered the ceiling.  A stand-in writer process plays
the engine here; the real QEMU and Renode runs are in :mod:`test_real_records`.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from forgem.core import records
from forgem.core.records import RecordStore
from forgem.core.recorder import RunRecording
from forgem.core.simulator import SimPlan
from forgem.core.templates import create_project
from forgem.core.uartstore import read_uart
from forgem.core.workspace import RecordingPermissions, save_recording_permissions

pytestmark = pytest.mark.skipif(os.name == "nt", reason="recording is disabled on Windows (ADR 0011, fails closed)")

KiB = 1024
CAPS = {"artifact": 64 * KiB, "record": 256 * KiB, "project": 1024 * KiB}
PATTERN = bytes(range(256)) * 64

WRITER = r"""
import os, sys
fd = os.open(sys.argv[1], os.O_WRONLY)
pattern = bytes(range(256)) * 64
limit = int(sys.argv[2])
sent = 0
while limit < 0 or sent < limit:
    os.write(fd, pattern)
    sent += len(pattern)
os.close(fd)
"""


@pytest.fixture
def recording(tmp_path):
    project = create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)
    save_recording_permissions(project, RecordingPermissions(recording=True, caps=CAPS))
    run = RunRecording.for_target(project, project.targets[0])
    plan = run.prepare_plan(SimPlan(["qemu-system-arm", "-serial", "stdio"], "qemu", "netduino2", "stand-in",
                                    {}, ""))
    yield project, run, plan
    run.abandon()
    shutil.rmtree(plan.workdir, ignore_errors=True)


def writer(path: str, limit: int = -1) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-I", "-c", WRITER, path, str(limit)])


def stored_uart(project, record_id):
    with RecordStore(project.directory) as store:
        info = store.info(record_id)
        integrity = store.check(record_id)
        with store.sessions.child(record_id) as folder:
            data = folder.read("uart-serial0.bin", 1 << 30)
            index = folder.read("uart-serial0.idx", 1 << 30)
    return info, integrity, data, read_uart(data, index)


def test_a_recorded_qemu_run_stages_its_serial_port_in_a_pipe(recording):
    _project, run, plan = recording
    path = plan.serial_logs["serial0"]
    assert stat.S_ISFIFO(os.lstat(path).st_mode) and stat.S_IMODE(os.lstat(path).st_mode) == 0o600
    assert f"file,id=forgem-uart0,path={path}" in plan.argv


def test_output_past_the_ceiling_stops_the_writer_and_is_never_staged_on_disk(recording):
    project, run, plan = recording
    path = plan.serial_logs["serial0"]
    caps = run.capture.caps
    proc = None
    reasons = []

    def on_limit(reason):
        reasons.append(reason)
        proc.kill()

    record_id = run.begin(SimpleNamespace(), on_limit=on_limit)
    proc = writer(path)
    try:
        proc.wait(timeout=30)
    finally:
        proc.kill()
    assert reasons and "staging limit" in reasons[0]
    assert os.lstat(path).st_size == 0                 # the pipe holds nothing on disk
    info = run.finish("engine-exited")
    assert info.run_outcome == "capture-limit" and info.truncated
    info, integrity, data, uart = stored_uart(project, record_id)
    assert integrity.ok, integrity.to_dict()
    artifact = next(a for a in info.manifest["artifacts"] if a["kind"] == "uart")
    assert artifact["complete"] is False
    assert artifact["stored_bytes"] + artifact["dropped_bytes"] == artifact["staged_bytes"]
    assert artifact["staged_bytes"] >= caps.staging_ceiling
    assert 0 < len(data) <= caps.artifact
    assert data == (PATTERN * (len(data) // len(PATTERN) + 1))[:len(data)]
    assert uart.ok and uart.unindexed_tail_bytes == 0


def test_a_writer_that_stops_below_the_cap_is_kept_whole(recording):
    project, run, plan = recording
    record_id = run.begin(SimpleNamespace())
    proc = writer(plan.serial_logs["serial0"], limit=3 * len(PATTERN))
    assert proc.wait(timeout=30) == 0
    time.sleep(0.1)
    assert run.serial_summary()["serial0"][0] > 0
    info = run.finish("engine-exited")
    assert info.run_outcome == "engine-exited" and not info.truncated
    info, integrity, data, _uart = stored_uart(project, record_id)
    assert integrity.ok and data == PATTERN * 3
    artifact = next(a for a in info.manifest["artifacts"] if a["kind"] == "uart")
    assert artifact["complete"] is True and artifact["dropped_bytes"] == 0


def test_a_failing_stop_at_the_limit_does_not_end_the_capture(recording):
    project, run, plan = recording
    calls = []

    def broken_stop(reason):
        calls.append(reason)
        raise RuntimeError("the engine would not stop")

    record_id = run.begin(SimpleNamespace(), on_limit=broken_stop)
    proc = writer(plan.serial_logs["serial0"], limit=4 * run.capture.caps.staging_ceiling)
    try:
        assert proc.wait(timeout=30) == 0          # still drained: the writer was never blocked for good
    finally:
        proc.kill()
    assert len(calls) == 1
    info = run.finish("engine-exited")
    assert info.run_outcome == "capture-limit"
    assert any("failed" in note for note in info.manifest.get("notes", []))
    info, integrity, _data, _uart = stored_uart(project, record_id)
    artifact = next(a for a in info.manifest["artifacts"] if a["kind"] == "uart")
    assert integrity.ok and artifact["staged_bytes"] == 4 * run.capture.caps.staging_ceiling


def test_an_engine_that_never_starts_leaves_its_output_unavailable(recording):
    project, run, _plan = recording
    record_id = run.begin(SimpleNamespace())
    info = run.finish("start-failed")
    artifact = next(a for a in info.manifest["artifacts"] if a["kind"] == "uart")
    assert artifact["complete"] is False and artifact["staged_bytes"] is None
    with RecordStore(project.directory) as store:
        assert store.check(record_id).ok


def test_the_pipe_must_be_the_one_forgem_made(recording):
    _project, run, plan = recording
    path = plan.serial_logs["serial0"]
    os.unlink(path)
    with open(path, "wb") as fh:
        fh.write(b"planted")
    with pytest.raises(records.RecordError, match="capture pipe"):
        run.begin(SimpleNamespace())
