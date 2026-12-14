"""REN-01 lifecycle completion without a real engine (Phase 03 M3.3c, R2, R3 and R5).

* R2: a crashed or failed start keeps the engine's last output lines in the record, with host
  paths masked and secret-looking lines removed, within fixed bounds.
* R3: a managed install unpacks only an archive that matches its pinned SHA-256, and an
  archive kept from an attempt that did not finish is hashed again before it is reused.
* R5: Renode's ``TMPDIR`` is a folder inside its ForgeM-owned work folder, set for the engine
  only, and left at the system default when the path would be too long.

The real-engine side of R1, R2 and R5 is in :mod:`test_real_renode_lifecycle`.
"""

from __future__ import annotations

import hashlib
import io
import os
import stat
import tarfile
import tempfile
from types import SimpleNamespace

import pytest
from test_simulator import linux_x64_only

from forgem.core import records, redact, simulator
from forgem.core.recorder import LOG_TAIL_BYTES, LOG_TAIL_LINE_CHARS, LOG_TAIL_LINES, RunRecording, run_outcome
from forgem.core.records import Caps, RecordStore
from forgem.core.simulator import SimPlan

posix_only = pytest.mark.skipif(os.name == "nt", reason="recording is disabled on Windows (ADR 0011, fails closed)")


# ------------------------------------------------------------- R2: masking
@pytest.mark.parametrize(("line", "expected"), [
    ("12:59:00.312 [INFO] Starting emulation...", "Starting emulation"),
    ("[INFO] GDB server started on port 12345", "GDB server started"),
    ("Unhandled exception: /home/example/my project/secret.elf", "Unhandled exception"),
    ("[ERROR] output: arbitrary-private-value", "[ERROR] <redacted line>"),
    ("export API_KEY=abc123", "<redacted line>"),
    ("Starting emulation...\x1b]0;arbitrary-private-value", "<redacted line>"),
])
def test_engine_output_only_retains_controlled_diagnostics(line, expected):
    assert redact.diagnostic_line(line) == expected


def _masked(project_dir: str, tail):
    return RunRecording._masked(SimpleNamespace(project=SimpleNamespace(directory=project_dir)),
                                {"engine_exit": {"code": None, "signal": 9}, "engine_log_tail": tail})


def test_the_log_tail_is_bounded_in_lines_line_length_and_bytes(tmp_path):
    project = str(tmp_path / "project")
    long_line = f"{os.path.join(project, 'src', 'main.c')} " + "x" * 2000
    extra = _masked(project, (long_line + "\n") * 199 + "Starting emulation...\n")
    tail = extra["engine_log_tail"]
    assert extra["engine_exit"] == {"code": None, "signal": 9}, "other exit facts pass through unchanged"
    assert tail["masked"] is True and tail["source"]
    assert 0 < len(tail["lines"]) <= LOG_TAIL_LINES
    assert all(len(line) <= LOG_TAIL_LINE_CHARS for line in tail["lines"])
    assert len("\n".join(tail["lines"]).encode("utf-8")) <= LOG_TAIL_BYTES
    assert tail["lines"] == ["<redacted line>"] * (LOG_TAIL_LINES - 1) + ["Starting emulation"]
    assert not any(project in line for line in tail["lines"])
    assert "engine_log_tail" not in _masked(project, "  \n\n"), "an empty tail is left out"
    assert "engine_log_tail" not in _masked(project, None)


def _session(exit_code, tail="Renode crashed\n", watchdog=False):
    return SimpleNamespace(exit_code=exit_code, watchdog_fired=watchdog, tail=lambda _count: tail)


@pytest.mark.parametrize("started,ended_alone,stopped,exit_code,outcome,keeps_tail", [
    (True, True, False, -9, "engine-crashed", True),
    (True, True, False, 3, "engine-crashed", True),
    (False, False, False, 1, "start-failed", True),
    (True, True, False, 0, "engine-exited", False),
    (True, False, False, -15, "ran-to-limit", False),
    (True, False, True, -15, "stopped-by-user", False),
])
def test_only_a_crash_or_failed_start_keeps_the_engine_output(started, ended_alone, stopped, exit_code, outcome,
                                                              keeps_tail):
    got, facts = run_outcome(_session(exit_code), started, ended_alone, stopped)
    assert got == outcome
    assert ("engine_log_tail" in facts) is keeps_tail
    if exit_code < 0:
        assert facts["engine_exit"] == {"code": None, "signal": -exit_code}
    else:
        assert facts["engine_exit"] == {"code": exit_code, "signal": None}


@posix_only
def test_a_record_with_a_log_tail_validates_and_a_raw_one_does_not(tmp_path):
    caps = Caps(artifact=64 * 1024, record=128 * 1024, project=1024 * 1024, unpinned=20)
    tail = {"source": "engine output (stdout and stderr)", "masked": True, "lines": ["Renode crashed"]}
    with RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(caps, 1, {"target": "t"})
        active.add_stream("usart1", "uart", "renode:stm32f103:usart1").append(b"hi\n", 1)
        active.finalize("engine-crashed", extra={"engine_exit": {"code": None, "signal": 9},
                                                 "engine_log_tail": tail})
        info = store.info(active.record_id)
    assert info.run_outcome == "engine-crashed" and info.manifest["complete"] is True
    assert info.manifest["engine_log_tail"] == tail
    assert records.validate_manifest(info.manifest, info.record_id) == []
    for raw in ("Renode crashed at /example/x", {"lines": "one string"}, {"lines": [1, 2]},
                {"lines": ["\x1b[31m"]}):
        problems = records.validate_manifest({**info.manifest, "engine_log_tail": raw}, info.record_id)
        assert "engine_log_tail is not a list of printable lines" in problems


@posix_only
def test_records_show_prints_the_crash_signal_and_the_masked_last_lines(tmp_path, capsys):
    from forgem import cli
    from forgem.core.templates import create_project
    project = create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)
    caps = Caps(artifact=64 * 1024, record=128 * 1024, project=1024 * 1024, unpinned=20)
    tail = {"source": "engine output (stdout and stderr)", "masked": True,
            "lines": ["Starting emulation", "Unhandled exception"]}
    with RecordStore(project.directory, create=True) as store:
        active = store.begin(caps, 1, {"target": "Debug"})
        active.add_stream("usart1", "uart", "renode:stm32f103:usart1").append(b"hi\n", 1)
        record_id = active.finalize("engine-crashed", extra={"engine_exit": {"code": None, "signal": 9},
                                                             "engine_log_tail": tail}).record_id
    assert cli.main(["records", "show", project.path, record_id]) == 0
    out = capsys.readouterr().out
    assert "engine-crashed" in out and "engine ended by signal 9" in out
    assert "engine's last 2 line(s), redacted:" in out
    assert "    | Unhandled exception" in out
    assert "complete means the record was finalized, not that the run passed" in out


# ------------------------------------------------------------- R5: TMPDIR
def test_renode_gets_a_private_temporary_folder_inside_its_work_folder(tmp_path):
    work = tempfile.mkdtemp(prefix="forgem-renode-")
    try:
        env = simulator.renode_temp_env(work)
        if len(os.fsencode(os.path.join(work, "tmp"))) > simulator.RENODE_TMPDIR_MAX:
            assert env == {} and not os.path.exists(os.path.join(work, "tmp"))
        else:
            assert env == {"TMPDIR": os.path.join(work, "tmp")}
            if os.name != "nt":
                assert stat.S_IMODE(os.stat(env["TMPDIR"]).st_mode) == 0o700
    finally:
        import shutil
        shutil.rmtree(work)


def test_a_path_too_long_for_the_runtime_sockets_keeps_the_system_folder(tmp_path):
    work = tmp_path / ("w" * simulator.RENODE_TMPDIR_MAX)
    work.mkdir()
    assert simulator.renode_temp_env(str(work)) == {}
    assert not (work / "tmp").exists(), "nothing is created when the folder is not used"


def test_the_engine_environment_reaches_the_engine_only(monkeypatch, tmp_path):
    from forgem.engines import session as session_module
    seen = {}

    def fake_popen(argv, **options):
        seen.update(options, argv=argv)
        return SimpleNamespace(pid=1)

    monkeypatch.setattr(session_module.subprocess, "Popen", fake_popen)
    monkeypatch.setenv("FORGEM_PARENT_ONLY", "kept")
    before = dict(os.environ)
    run = session_module.SimulationSession("renode")
    run.plan = SimPlan(["renode"], "renode", "b", "d", {}, "", workdir=str(tmp_path),
                       env={"TMPDIR": str(tmp_path / "tmp")})
    run._launch(["renode", "--plain"])
    assert seen["env"]["TMPDIR"] == str(tmp_path / "tmp")
    assert seen["env"]["FORGEM_PARENT_ONLY"] == "kept", "the rest of the environment is inherited"
    assert dict(os.environ) == before, "ForgeM's own environment is unchanged"
    seen.clear()
    run.plan = SimPlan(["qemu"], "qemu", "b", "d", {}, "", workdir=str(tmp_path))
    run._launch(["qemu"])
    assert "env" not in seen, "a plan without its own variables inherits the environment as before"


# ------------------------------------------------------- R3: managed install
def _renode_tarball(marker: bytes = b"") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in (("renode_1.17.1-portable/renode", b"#!/bin/sh\n" + marker),
                           ("renode_1.17.1-portable/platforms/cpus/stm32f103.repl", b"// cpu\n")):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def fake_release(monkeypatch):
    from forgem.packs import cmsis_pack
    blob = _renode_tarball()
    monkeypatch.setitem(simulator.RENODE_SHA256, "1.17.1", hashlib.sha256(blob).hexdigest())
    downloads = []

    def fake_download(url, dest, progress=None, timeout=60):
        downloads.append(url)
        with open(dest + ".part", "wb") as fh:
            fh.write(blob)
        os.replace(dest + ".part", dest)
        return dest

    monkeypatch.setattr(cmsis_pack, "download", fake_download)
    return blob, downloads


def _archive() -> str:
    return os.path.join(simulator.tools_dir(), "renode-1.17.1.tar.gz")


@linux_x64_only
def test_a_finished_install_leaves_no_archive_and_is_not_downloaded_again(fake_release):
    _blob, downloads = fake_release
    exe = simulator.install_renode("1.17.1")
    assert simulator.renode_complete(os.path.dirname(exe))
    assert not os.path.exists(_archive()) and not os.path.exists(_archive() + ".part")
    assert simulator.install_renode("1.17.1") == exe and len(downloads) == 1


@linux_x64_only
def test_an_archive_kept_from_an_unfinished_install_is_checked_again_and_reused(fake_release, monkeypatch):
    _blob, downloads = fake_release
    real_unpack = simulator._unpack

    def interrupted(archive, dest_root, tar_filter):
        raise OSError("No space left on device")

    monkeypatch.setattr(simulator, "_unpack", interrupted)
    with pytest.raises(OSError, match="No space"):
        simulator.install_renode("1.17.1")
    assert os.path.isfile(_archive()), "the verified archive is kept for the next attempt"
    assert len(downloads) == 1
    monkeypatch.setattr(simulator, "_unpack", real_unpack)
    stages = []
    exe = simulator.install_renode("1.17.1", status=stages.append)
    assert simulator.renode_complete(os.path.dirname(exe))
    assert "Checking the archive kept from an earlier attempt" in stages and "Downloading" not in stages
    assert len(downloads) == 1, "a kept archive that still matches is not downloaded again"
    assert not os.path.exists(_archive())


@linux_x64_only
def test_a_kept_archive_that_changed_is_discarded_and_downloaded_again(fake_release, monkeypatch):
    blob, downloads = fake_release
    with open(_archive(), "wb") as fh:
        fh.write(_renode_tarball(b"echo tampered\n"))
    unpacked = []
    real_unpack = simulator._unpack

    def spy(archive, dest_root, tar_filter):
        with open(archive, "rb") as fh:
            unpacked.append(hashlib.sha256(fh.read()).hexdigest())
        real_unpack(archive, dest_root, tar_filter)

    monkeypatch.setattr(simulator, "_unpack", spy)
    stages = []
    exe = simulator.install_renode("1.17.1", status=stages.append)
    assert "The kept archive no longer matches its pinned SHA-256: downloading it again" in stages
    assert len(downloads) == 1 and unpacked == [hashlib.sha256(blob).hexdigest()]
    with open(exe, "rb") as fh:
        assert b"tampered" not in fh.read()


@linux_x64_only
def test_a_cancelled_download_leaves_neither_archive_nor_part_file(monkeypatch):
    from forgem.packs import cmsis_pack
    monkeypatch.setitem(simulator.RENODE_SHA256, "1.17.1", "0" * 64)

    def cancelled(url, dest, progress=None, timeout=60):
        with open(dest + ".part", "wb") as fh:
            fh.write(b"half")
        raise KeyboardInterrupt

    monkeypatch.setattr(cmsis_pack, "download", cancelled)
    with pytest.raises(KeyboardInterrupt):
        simulator.install_renode("1.17.1")
    assert not os.path.exists(_archive()) and not os.path.exists(_archive() + ".part")
