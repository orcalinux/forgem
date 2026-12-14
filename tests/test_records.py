"""Session record storage on the real filesystem (ADR 0011, Phase 03 M3.1).

No mocks of the filesystem: records are written, damaged, raced, killed and recovered in real
folders.  Windows refuses recording (fails closed), so the POSIX-only cases skip there and
:func:`test_windows_refuses_recording` checks the refusal natively on the hosted Windows job.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from types import SimpleNamespace

import pytest

from forgem.core import fsafe, records
from forgem.core.records import Caps, RecordStore
from forgem.core.uartstore import ENTRY, MAGIC, UartWriter, read_uart, render_text

posix_only = pytest.mark.skipif(os.name == "nt", reason="recording is disabled on Windows (ADR 0011, fails closed)")
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KiB = 1024
SMALL = Caps(artifact=64 * KiB, record=128 * KiB, project=1024 * KiB, unpinned=20)


def make_record(folder, chunks=(b"hello\n",), caps=SMALL, outcome="ran-to-limit", finalize=True):
    with RecordStore(str(folder), create=True) as store:
        active = store.begin(caps, 1, {"target": "t"})
        writer = active.add_stream("usart1", "uart", "renode:stm32f103:usart1")
        for number, chunk in enumerate(chunks):
            writer.append(chunk, 1000 + number)
        if not finalize:
            active.release()
            return active.record_id
        active.finalize(outcome)
        return active.record_id


def record_dir(project, record_id):
    return os.path.join(str(project), ".forgem", "sessions", record_id)


# ------------------------------------------------------------------ caps
def test_default_caps_and_staging_ceiling():
    caps = Caps()
    assert (caps.artifact, caps.record, caps.project, caps.unpinned) == (64 << 20, 256 << 20, 1 << 30, 20)
    assert caps.staging_ceiling == (64 << 20) + (16 << 20)
    assert Caps(artifact=8 << 20, record=8 << 20, project=8 << 20).staging_ceiling == 16 << 20
    assert caps.manifest_allowance == 1 << 20
    assert SMALL.manifest_allowance == 32 * KiB


def test_invalid_caps_are_reported_and_replaced():
    caps, notes = Caps.from_dict({"artifact": -1, "record": "big", "unpinned": True, "colour": 1})
    assert caps == Caps() and len(notes) == 4
    caps, notes = Caps.from_dict({"artifact": 1 << 30, "record": 1 << 20})
    assert caps == Caps() and "artifact ≤ record ≤ project" in notes[-1]
    caps, notes = Caps.from_dict({"artifact": 4096, "record": 8192, "project": 16384, "unpinned": 1})
    assert notes == [] and caps.unpinned == 1


# ------------------------------------------------------- write and read
@posix_only
def test_a_finalized_record_round_trips_and_validates(tmp_path):
    root_ignore = tmp_path / ".gitignore"
    root_ignore.write_text("build/\n")
    payload = [bytes(range(256)), b"\xc3\x28\xff\x00\x00", b"x" * 1000]
    record_id = make_record(tmp_path, payload)
    assert root_ignore.read_text() == "build/\n", "the user's own .gitignore is never touched"
    assert (tmp_path / ".forgem" / "sessions" / ".gitignore").read_text() == records.GITIGNORE_TEXT
    with RecordStore(str(tmp_path)) as store:
        info = store.info(record_id)
        assert info.state == "finalized" and info.run_outcome == "ran-to-limit"
        assert info.verdict == "not-evaluated" and not info.truncated and not info.pinned
        assert records.validate_manifest(info.manifest, record_id) == []
        assert store.check(record_id).ok
        assert info.manifest["totals"]["bytes"] == info.size
    data = open(os.path.join(record_dir(tmp_path, record_id), "uart-usart1.bin"), "rb").read()
    index = open(os.path.join(record_dir(tmp_path, record_id), "uart-usart1.idx"), "rb").read()
    assert data == b"".join(payload)
    uart = read_uart(data, index)
    assert uart.ok and [c.length for c in uart.chunks] == [256, 5, 1000]
    assert [c.t_ns for c in uart.chunks] == [1000, 1001, 1002]
    assert oct(os.stat(record_dir(tmp_path, record_id)).st_mode & 0o777) == "0o700"


@posix_only
def test_complete_means_finalized_not_passed(tmp_path):
    record_id = make_record(tmp_path, outcome="engine-crashed")
    with RecordStore(str(tmp_path)) as store:
        info = store.info(record_id)
    assert info.state == "finalized" and info.manifest["complete"] is True
    assert info.run_outcome == "engine-crashed" and info.verdict == "fail"


@posix_only
def test_a_changed_artifact_fails_the_integrity_check(tmp_path):
    record_id = make_record(tmp_path, [b"abcdef"])
    with open(os.path.join(record_dir(tmp_path, record_id), "uart-usart1.bin"), "r+b") as fh:
        fh.write(b"X")
    with RecordStore(str(tmp_path)) as store:
        integrity = store.check(record_id)
    assert not integrity.ok and any("SHA-256" in p for p in integrity.problems)


@posix_only
def test_an_index_that_claims_more_than_the_data_fails(tmp_path):
    record_id = make_record(tmp_path, [b"abcdef"])
    path = os.path.join(record_dir(tmp_path, record_id), "uart-usart1.bin")
    os.truncate(path, 3)
    with RecordStore(str(tmp_path)) as store:
        integrity = store.check(record_id)
    assert not integrity.ok
    assert any("claims 6 bytes but the data holds 3" in p for p in integrity.problems)


# ------------------------------------------------------- schema and damage
def _write_manifest(project, record_id, data):
    folder = record_dir(project, record_id)
    with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as fh:
        fh.write(data if isinstance(data, str) else json.dumps(data))


@posix_only
@pytest.mark.parametrize("change, state, words", [
    ({"schema": 0}, "invalid", "older than 1"),
    ({"schema": 2}, "newer", "newer than this ForgeM reads"),
    ({"verdict": "great"}, "invalid", "unknown verdict"),
    ({"artifacts": [{"kind": "uart", "clock": "host-monotonic", "files": [{"path": "../x", "bytes": 1}]}]},
     "invalid", "unsafe file"),
])
def test_invalid_and_newer_manifests_are_kept_and_never_deleted(tmp_path, change, state, words):
    record_id = make_record(tmp_path)
    manifest = json.load(open(os.path.join(record_dir(tmp_path, record_id), "manifest.json")))
    manifest.update(change)
    _write_manifest(tmp_path, record_id, manifest)
    before = sorted(os.listdir(record_dir(tmp_path, record_id)))
    with RecordStore(str(tmp_path)) as store:
        info = store.info(record_id)
        assert info.state == state and any(words in p for p in info.problems), info.problems
        assert not store.check(record_id).ok
        with pytest.raises(records.RecordError):
            store.delete(record_id)
        assert store.apply_retention(Caps(artifact=4096, record=8192, project=16384, unpinned=1)) == ([], [])
    assert sorted(os.listdir(record_dir(tmp_path, record_id))) == before


@posix_only
def test_a_manifest_that_is_not_json_is_kept(tmp_path):
    record_id = make_record(tmp_path)
    _write_manifest(tmp_path, record_id, "{not json")
    with RecordStore(str(tmp_path)) as store:
        assert store.info(record_id).state == "invalid"
        assert [i.state for i in store.list()] == ["invalid"]
    assert open(os.path.join(record_dir(tmp_path, record_id), "manifest.json")).read() == "{not json"


@posix_only
def test_unknown_ids_are_not_found(tmp_path):
    with RecordStore(str(tmp_path)) as store:
        with pytest.raises(records.RecordNotFound):
            store.info("20261213T000000Z-abcdef")
    make_record(tmp_path)
    with RecordStore(str(tmp_path)) as store:
        for bad in ("../x", "nope", "20261213T000000Z-abcdef"):
            with pytest.raises(records.RecordNotFound):
                store.info(bad)


# ------------------------------------------------------------- deletion
@posix_only
def test_delete_removes_only_forgem_files(tmp_path):
    record_id = make_record(tmp_path)
    folder = record_dir(tmp_path, record_id)
    with open(os.path.join(folder, "my-notes.txt"), "w") as fh:
        fh.write("mine")
    with RecordStore(str(tmp_path)) as store:
        left = store.delete(record_id)
    assert left == ["my-notes.txt"]
    assert os.listdir(folder) == ["my-notes.txt"]
    assert open(os.path.join(folder, "my-notes.txt")).read() == "mine"


@posix_only
def test_delete_of_a_clean_record_removes_its_folder(tmp_path):
    record_id = make_record(tmp_path)
    with RecordStore(str(tmp_path)) as store:
        assert store.delete(record_id) == []
        assert store.record_ids() == []
    assert sorted(os.listdir(tmp_path / ".forgem" / "sessions")) == [".gitignore", "budget.lock"]


@posix_only
def test_pinned_records_are_never_deleted(tmp_path):
    record_id = make_record(tmp_path)
    with RecordStore(str(tmp_path)) as store:
        assert store.set_pinned(record_id, True).pinned
        with pytest.raises(records.RecordError, match="pinned"):
            store.delete(record_id)
        assert not store.set_pinned(record_id, False).pinned
        assert store.delete(record_id) == []


@posix_only
def test_a_linked_file_in_a_record_is_removed_not_followed(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me")
    project = tmp_path / "p"
    project.mkdir()
    record_id = make_record(project)
    bin_path = os.path.join(record_dir(project, record_id), "uart-usart1.bin")
    os.unlink(bin_path)
    os.symlink(outside, bin_path)
    with RecordStore(str(project)) as store:
        assert not store.check(record_id).ok
        assert store.delete(record_id) == []
    assert outside.read_text() == "keep me"


# ------------------------------------------------------- crash and recovery
_WRITER = textwrap.dedent("""
    import sys, time
    from forgem.core.records import Caps, RecordStore
    store = RecordStore(sys.argv[1], create=True)
    active = store.begin(Caps(artifact=65536, record=131072, project=int(sys.argv[2]), unpinned=20), 1, {})
    writer = active.add_stream("usart1", "uart", "test")
    writer.append(b"before the crash", 5)
    import os
    os.write(writer.bin_fd, b"tail")             # bytes whose index entry never got written
    os.write(writer.idx_fd, b"\\x01\\x02\\x03")  # a torn index entry
    print(active.record_id, flush=True)
    time.sleep(60)
""")


def _start_writer(project, budget=1 << 20):
    env = dict(os.environ, PYTHONPATH=APP + os.pathsep + os.environ.get("PYTHONPATH", ""))
    proc = subprocess.Popen([sys.executable, "-c", _WRITER, str(project), str(budget)], stdout=subprocess.PIPE,
                            text=True, env=env)
    record_id = proc.stdout.readline().strip()
    assert record_id, "the writer did not start"
    return proc, record_id


@posix_only
def test_a_killed_recorder_leaves_an_interrupted_record_that_recovery_closes(tmp_path):
    proc, record_id = _start_writer(tmp_path)
    try:
        with RecordStore(str(tmp_path)) as store:
            assert store.info(record_id).state == "active"
            with pytest.raises(records.RecordError, match="being recorded"):
                store.delete(record_id)
            with pytest.raises(records.RecordError):
                store.recover(record_id)
    finally:
        proc.send_signal(signal.SIGKILL)
        proc.wait(10)
        proc.stdout.close()
    with RecordStore(str(tmp_path)) as store:
        info = store.info(record_id)
        assert info.state == "interrupted" and info.manifest["complete"] is False
        assert store.apply_retention(Caps(artifact=4096, record=8192, project=16384, unpinned=0)) == ([], [])
        integrity = store.check(record_id)
        assert integrity.ok and any("incomplete index entry" in n for n in integrity.notes)
        info = store.recover(record_id)
        assert info.state == "finalized" and info.run_outcome == "interrupted"
        assert info.verdict == "not-evaluated" and info.truncated
        assert info.manifest["finalization"]["by"] == "recovery"
        artifact = info.manifest["artifacts"][0]
        assert artifact["unindexed_tail_bytes"] == 4 and artifact["stored_bytes"] == len(b"before the crash")
        assert artifact["dropped_bytes"] is None and artifact["complete"] is False
        assert store.check(record_id).ok
    data = open(os.path.join(record_dir(tmp_path, record_id), "uart-usart1.bin"), "rb").read()
    assert data == b"before the crashtail", "recovery keeps every byte that reached the record"


# ------------------------------------------------------------- the budget
@posix_only
def test_concurrent_processes_share_one_budget(tmp_path):
    """An active record in another process holds its reservation; a second one that does not
    fit beside it is refused, and the active record is never deleted to make room."""
    budget = 150 * KiB          # one reservation (64 KiB + 32 KiB) fits, two do not
    proc, record_id = _start_writer(tmp_path, budget)
    try:
        with RecordStore(str(tmp_path), create=True) as store:
            with pytest.raises(records.BudgetRefused) as refused:
                store.begin(Caps(artifact=64 * KiB, record=128 * KiB, project=budget), 1, {})
            assert not refused.value.pinned_over
            assert store.record_ids() == [record_id]
    finally:
        proc.send_signal(signal.SIGKILL)
        proc.wait(10)
        proc.stdout.close()


@posix_only
def test_concurrent_records_reserve_room_on_the_project_disk(tmp_path, monkeypatch):
    reserve = SMALL.artifact + SMALL.manifest_allowance
    disk_room = reserve + SMALL.manifest_allowance
    with RecordStore(str(tmp_path), create=True) as first_store, RecordStore(str(tmp_path)) as second_store:
        first = first_store.begin(SMALL, 1, {})
        try:
            monkeypatch.setattr(os, "fstatvfs", lambda _fd: SimpleNamespace(
                f_bavail=2 * disk_room - 1, f_frsize=1))
            with pytest.raises(records.BudgetRefused, match="active reservations"):
                second_store.begin(SMALL, 1, {})
        finally:
            first.release()
        second = second_store.begin(SMALL, 1, {})
        second.release()


@posix_only
def test_pinned_records_over_the_budget_refuse_and_are_kept(tmp_path):
    caps = Caps(artifact=16 * KiB, record=32 * KiB, project=40 * KiB, unpinned=20)
    first = make_record(tmp_path, [b"a" * 15000], caps=caps)
    second = make_record(tmp_path, [b"b" * 15000], caps=caps)
    with RecordStore(str(tmp_path), create=True) as store:
        store.set_pinned(first, True)
        store.set_pinned(second, True)
        with pytest.raises(records.BudgetRefused) as refused:
            store.begin(caps, 1, {})
        assert refused.value.pinned_over
        assert sorted(store.record_ids()) == sorted([first, second])


@posix_only
def test_retention_deletes_the_oldest_unpinned_finalized_records(tmp_path):
    caps = Caps(artifact=16 * KiB, record=32 * KiB, project=1024 * KiB, unpinned=2)
    made = [make_record(tmp_path, [bytes([n]) * 100], caps=caps) for n in range(3)]
    interrupted = make_record(tmp_path, [b"i"], caps=caps, finalize=False)
    with RecordStore(str(tmp_path), create=True) as store:
        store.set_pinned(made[0], True)
        deleted, notes = store.apply_retention(Caps(artifact=16 * KiB, record=32 * KiB, project=1024 * KiB,
                                                    unpinned=1))
        assert len(deleted) == 1 and deleted[0] in made[1:] and notes == []
        left = set(store.record_ids())
    assert made[0] in left and interrupted in left and len(left) == 3


@posix_only
def test_retention_keeps_a_damaged_record(tmp_path):
    caps = Caps(artifact=16 * KiB, record=32 * KiB, project=1024 * KiB, unpinned=0)
    record_id = make_record(tmp_path, [b"abc"], caps=caps)
    with open(os.path.join(record_dir(tmp_path, record_id), "uart-usart1.bin"), "r+b") as fh:
        fh.write(b"X")
    with RecordStore(str(tmp_path), create=True) as store:
        deleted, notes = store.apply_retention(caps)
    assert deleted == [] and "failed its integrity check" in notes[0]


@posix_only
def test_a_new_record_makes_room_by_retention_within_the_budget(tmp_path):
    """The project holds one reservation (16 KiB + 5.5 KiB) but not one beside a finished
    record of about 2 KiB, so the second run deletes the first, oldest, record to fit."""
    caps = Caps(artifact=16 * KiB, record=22 * KiB, project=23 * KiB, unpinned=20)
    first = make_record(tmp_path, [b"a" * 1000], caps=caps)
    second = make_record(tmp_path, [b"b" * 1000], caps=caps)
    assert first not in os.listdir(tmp_path / ".forgem" / "sessions")
    assert second in os.listdir(tmp_path / ".forgem" / "sessions")


@posix_only
def test_record_ids_order_records_made_in_the_same_second(tmp_path):
    made = [make_record(tmp_path) for _ in range(12)]
    assert made == sorted(made) and len(set(made)) == 12


# ------------------------------------------------------ filesystem safety
@posix_only
def test_an_existing_different_gitignore_is_kept_and_recording_refused(tmp_path):
    sessions = tmp_path / ".forgem" / "sessions"
    sessions.mkdir(parents=True)
    (sessions / ".gitignore").write_text("!*\n")
    with pytest.raises(records.RecordingUnavailable, match="replaced nothing"):
        RecordStore(str(tmp_path), create=True)
    assert (sessions / ".gitignore").read_text() == "!*\n"
    assert sorted(os.listdir(sessions)) == [".gitignore"]


@posix_only
@pytest.mark.parametrize("link", [".forgem", ".forgem/sessions"])
def test_linked_forgem_folders_are_refused(tmp_path, link):
    outside = tmp_path / "outside"
    outside.mkdir()
    project = tmp_path / "p"
    (project / ".forgem").mkdir(parents=True)
    if link == ".forgem":
        os.rmdir(project / ".forgem")
    os.symlink(outside, project / link)
    with pytest.raises(fsafe.UnsafeStorage, match="does not follow"):
        RecordStore(str(project), create=True)
    assert os.listdir(outside) == []


@posix_only
def test_a_record_folder_swapped_for_a_link_receives_nothing_outside(tmp_path):
    """The folder is replaced by a link after the record was opened: every later write still
    reaches the original folder through its descriptor, and nothing appears outside."""
    outside = tmp_path / "outside"
    outside.mkdir()
    project = tmp_path / "p"
    project.mkdir()
    with RecordStore(str(project), create=True) as store:
        active = store.begin(SMALL, 1, {})
        writer = active.add_stream("usart1", "uart", "test")
        folder = record_dir(project, active.record_id)
        moved = str(tmp_path / "moved")
        os.rename(folder, moved)
        os.symlink(outside, folder)
        writer.append(b"after the swap", 1)
        active.finalize("ran-to-limit")
    assert os.listdir(outside) == []
    assert open(os.path.join(moved, "uart-usart1.bin"), "rb").read() == b"after the swap"


_ADVERSARY = textwrap.dedent("""
    import os, sys, time
    real, spares, outside = sys.argv[1:4]
    os.write(1, b"g")
    cycle = 0
    while True:
        cycle += 1
        spare = os.path.join(spares, str(cycle))
        try:
            os.rename(real, spare)
        except OSError:
            spare = ""
        try:
            os.symlink(outside, real)
        except OSError:
            continue
        os.write(1, b"s")
        time.sleep(0.0005)
        try:
            os.unlink(real)
        except OSError:
            continue
        if spare:
            try:
                os.rename(spare, real)
            except OSError:
                pass
        time.sleep(0.002)
""")


def _drain(fd: int) -> int:
    """Bytes waiting on a non-blocking pipe (the adversary writes one per swap)."""
    total = 0
    while True:
        try:
            chunk = os.read(fd, 65536)
        except BlockingIOError:
            return total
        if not chunk:
            return total
        total += len(chunk)


@posix_only
def test_racing_link_swaps_never_write_outside_the_project(tmp_path):
    """Another process keeps replacing ``.forgem/sessions`` with a link to an outside folder
    while records are created: each attempt is refused or lands inside, never outside.  The link
    stays in place for half a millisecond per swap, so code that followed it would be caught.  The
    adversary moves whatever folder it finds to a new spare name inside the project, so a folder
    ForgeM re-creates meanwhile never stalls it.  The attempts go on until there were at least 300
    of them, at least 20 recorded and 20 refused, and the adversary had swapped the folder at
    least 50 times while they ran, so a slow runner cannot end the race early."""
    outside = tmp_path / "outside"
    outside.mkdir()
    project = tmp_path / "p"
    (project / ".forgem" / "sessions").mkdir(parents=True)
    real = project / ".forgem" / "sessions"
    spares = project / ".forgem" / "spares"
    spares.mkdir()
    adversary = subprocess.Popen([sys.executable, "-c", _ADVERSARY, str(real), str(spares), str(outside)],
                                 stdout=subprocess.PIPE)
    fd = adversary.stdout.fileno()
    assert os.read(fd, 1) == b"g"
    os.set_blocking(fd, False)
    outcomes = {"recorded": 0, "refused": 0}
    caps = Caps(artifact=16 * KiB, record=32 * KiB, project=1 << 30, unpinned=5)
    swaps = 0
    deadline = time.monotonic() + 120
    try:
        while (sum(outcomes.values()) < 300 or min(outcomes.values()) < 20 or swaps < 50) \
                and time.monotonic() < deadline and not os.listdir(outside):
            try:
                make_record(project, [b"x"], caps=caps)
                outcomes["recorded"] += 1
            except (OSError, records.RecordError):
                outcomes["refused"] += 1
            swaps += _drain(fd)
    finally:
        adversary.kill()
        adversary.wait(10)
        adversary.stdout.close()
    if os.path.islink(real):
        os.unlink(real)
    assert os.listdir(outside) == [], outcomes
    assert sum(outcomes.values()) >= 300 and min(outcomes.values()) >= 20, \
        f"the race did not exercise both outcomes: {outcomes}"
    assert swaps >= 50, f"the folder was swapped only {swaps} times while records were made: {outcomes}"


def test_windows_refuses_recording(tmp_path, monkeypatch):
    if os.name != "nt":
        monkeypatch.setattr(fsafe.os, "name", "nt")
    assert fsafe.platform_problem() == fsafe.WINDOWS_PROBLEM
    with pytest.raises(records.RecordingUnavailable, match="not available on Windows"):
        RecordStore(str(tmp_path), create=True)
    assert not (tmp_path / ".forgem").exists()


@posix_only
def test_network_filesystems_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(fsafe, "filesystem_problem", lambda path: f"{path} is on a network filesystem (nfs4)")
    with RecordStore(str(tmp_path), create=True) as store:
        with pytest.raises(records.RecordingUnavailable, match="network filesystem"):
            store.begin(SMALL, 1, {})
        assert store.record_ids() == []


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc/self/mountinfo")
def test_the_local_filesystem_is_accepted(tmp_path):
    assert fsafe.filesystem_problem(str(tmp_path)) == ""


# ------------------------------------------------------------ UART store
def _pair(tmp_path, cap, room=None):
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | fsafe.O_BINARY
    bin_fd = os.open(tmp_path / "u.bin", flags, 0o600)
    idx_fd = os.open(tmp_path / "u.idx", flags, 0o600)
    return UartWriter(bin_fd, idx_fd, cap, room=room)


def _read_pair(tmp_path):
    return (tmp_path / "u.bin").read_bytes(), (tmp_path / "u.idx").read_bytes()


def test_every_byte_value_and_invalid_utf8_are_kept(tmp_path):
    payload = bytes(range(256)) + b"\xc3\x28\xa0\xa1\xed\xa0\x80\xf8\x88\x80\x80\x80" + b"\x00" * 9
    writer = _pair(tmp_path, 1 << 20)
    for start in range(0, len(payload), 7):
        writer.append(payload[start:start + 7], start)
    writer.close()
    data, index = _read_pair(tmp_path)
    assert data == payload
    uart = read_uart(data, index)
    assert uart.ok and sum(c.length for c in uart.chunks) == len(payload)
    assert writer.complete and writer.dropped == 0
    text = render_text(data)
    assert "\\x00" in text and "\\xff" in text and "\\xc3(" in text
    assert data == payload, "rendering never changes the stored bytes"


def test_many_tiny_chunks_keep_a_contiguous_index_within_the_cap(tmp_path):
    cap = 64 * KiB
    writer = _pair(tmp_path, cap)
    offered = 0
    for number in range(20000):
        writer.append(bytes([number & 0xFF]), number)
        offered += 1
    writer.close()
    data, index = _read_pair(tmp_path)
    assert len(data) + len(index) <= cap, "the index counts against the artifact cap"
    assert writer.stored == len(data) and writer.entries == (len(index) - len(MAGIC)) // ENTRY.size
    assert writer.dropped == offered - writer.stored > 0 and not writer.complete
    uart = read_uart(data, index)
    assert uart.ok and uart.unindexed_tail_bytes == 0
    assert [c.offset for c in uart.chunks] == list(range(len(data)))
    assert data == bytes(n & 0xFF for n in range(len(data)))


def test_a_large_chunk_is_kept_up_to_the_cap_and_the_rest_counted(tmp_path):
    writer = _pair(tmp_path, 4096)
    assert writer.append(b"z" * 10000, 1) == 4096 - len(MAGIC) - ENTRY.size
    assert writer.append(b"more", 2) == 0
    assert writer.staged == 10004 and writer.dropped == 10004 - writer.stored
    writer.drop(100)
    assert writer.dropped == 10104 - writer.stored


def test_the_record_room_also_limits_an_artifact(tmp_path):
    writer = _pair(tmp_path, 1 << 20, room=lambda: 1000)
    assert writer.append(b"r" * 5000, 1) == 1000 - ENTRY.size


@pytest.mark.parametrize("index, words", [
    (b"NOTMAGIC", "FGMUIDX1"),
    (MAGIC + ENTRY.pack(0, 0, 2, 5) + ENTRY.pack(1, 3, 1, 6), "not contiguous"),
    (MAGIC + ENTRY.pack(0, 0, 2, 5) + ENTRY.pack(5, 2, 1, 6), "sequence number"),
    (MAGIC + ENTRY.pack(0, 0, 2, 5) + ENTRY.pack(1, 2, 1, 4), "back in time"),
    (MAGIC + ENTRY.pack(0, 0, 0, 5), "empty"),
    (MAGIC + ENTRY.pack(0, 0, 9, 5), "claims 9 bytes"),
])
def test_damaged_indexes_are_reported(index, words):
    uart = read_uart(b"abcd", index)
    assert not uart.ok and any(words in p for p in uart.problems), uart.problems


def test_a_torn_last_entry_and_an_unindexed_tail_are_counted():
    uart = read_uart(b"abcdef", MAGIC + ENTRY.pack(0, 0, 4, 1) + b"\x00" * 5)
    assert uart.ok and uart.partial_entry_bytes == 5 and uart.unindexed_tail_bytes == 2
