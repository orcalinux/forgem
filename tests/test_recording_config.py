"""Recording permissions, capture decisions, redaction and the ``forgem records`` command
(ADR 0011, Phase 03 M3.1): the shared project file asks, this computer allows.
"""

from __future__ import annotations

import json
import os
import shutil

import pytest

from forgem import cli
from forgem.core import fsafe, records, redact
from forgem.core.project import Project, ProjectError, RecordRequest, Target
from forgem.core.records import Caps, RecordStore
from forgem.core.recorder import RunRecording
from forgem.core.templates import create_project
from forgem.core.workspace import (RecordingPermissions, RecordOverrides, WorkspaceError, load_recording_permissions,
                                   resolve_capture, save_recording_permissions)

posix_only = pytest.mark.skipif(os.name == "nt", reason="recording is disabled on Windows (ADR 0011, fails closed)")
ALL = frozenset(records.CATEGORIES)


def project_at(tmp_path, name="p"):
    return create_project(str(tmp_path / name), "uart", "STM32F103C8", with_release=False)


# ------------------------------------------------------- shared request
def test_record_request_parses_and_an_unchanged_target_stays_unchanged():
    plain = Target(name="t")
    assert "record" not in plain.to_dict()
    data = plain.to_dict()
    data["record"] = {"trace": True, "peripheral_logs": ["gpioC"], "semihosting": True,
                      "gdb_expressions": ["g_count"], "run_limit_s": 2.5,
                      "assertions": [{"kind": "uart.contains", "text": "ok"}, {"kind": "future.kind", "x": 1}]}
    target = Target.from_dict(data)
    assert target.record.requested() == {"gdb-values": True, "trace": True, "peripheral-logs": True,
                                         "semihosting": True}
    assert Target.from_dict(target.to_dict()).record == target.record
    assert target.to_dict()["record"]["assertions"] == data["record"]["assertions"]


@pytest.mark.parametrize("record, words", [
    ("yes", "must be an object"),
    ({"trace": "on"}, "true or false"),
    ({"peripheral_logs": "gpioC"}, "list of names"),
    ({"gdb_expressions": [""]}, "list of names"),
    ({"run_limit_s": 7200}, "0 to 3600"),
    ({"run_limit_s": True}, "0 to 3600"),
    ({"assertions": ["x"]}, "list of objects"),
    ({"assertions": [{"uart.contains": "ok"}]}, "no 'kind'"),
    ({"assertions": [{"kind": "uart.contains"}]}, "exactly one of 'text' or 'hex'"),
    ({"assertions": [{"kind": "uart.count", "text": "x", "op": ">", "count": 1}]}, "'op' must be one of"),
    ({"assertions": [{"kind": "trace.reaches", "symbol": "a", "address": 4}]}, "exactly one of 'symbol'"),
    ({"assertions": [{"kind": "uart.contains", "hex": "abc"}]}, "pairs of hex digits"),
])
def test_invalid_record_requests_are_reported(record, words):
    data = Target(name="t").to_dict()
    data["record"] = record
    with pytest.raises(ProjectError, match=words):
        Target.from_dict(data)


# ------------------------------------------------------ local permissions
def test_no_permissions_means_recording_is_off(tmp_path):
    project = project_at(tmp_path)
    load = load_recording_permissions(project)
    assert load.status in ("absent", "unavailable") and not load.permissions.recording
    capture = resolve_capture(project.targets[0].record, load, supported=ALL)
    assert not capture.recording


@posix_only
def test_saved_permissions_are_bound_to_this_folder(tmp_path):
    project = project_at(tmp_path)
    path = save_recording_permissions(project, RecordingPermissions(recording=True, grants=["trace"]))
    assert path.endswith(os.path.join(".forgem", "sessions", "local.json"))
    load = load_recording_permissions(project)
    assert load.status == "loaded" and load.permissions.recording and load.permissions.grants == ["trace"]
    copy = shutil.copytree(project.directory, str(tmp_path / "copy"))
    cloned = Project.load(os.path.join(copy, os.path.basename(project.path)))
    load = load_recording_permissions(cloned)
    assert load.status == "unbound" and not load.permissions.recording
    assert not RunRecording.for_target(cloned, cloned.targets[0]).wanted
    with pytest.raises(WorkspaceError, match="another copy"):
        save_recording_permissions(cloned, RecordingPermissions(recording=True))
    save_recording_permissions(cloned, RecordingPermissions(recording=True), rebind=True)
    assert load_recording_permissions(cloned).status == "loaded"


@posix_only
def test_another_user_id_does_not_match(tmp_path, monkeypatch):
    project = project_at(tmp_path)
    save_recording_permissions(project, RecordingPermissions(recording=True))
    other = tmp_path / "other-config"
    other.mkdir()
    monkeypatch.setenv("FORGEM_CONFIG_DIR", str(other))
    assert load_recording_permissions(project).status == "unbound"


@posix_only
@pytest.mark.parametrize("text, status", [("{bad", "invalid"), ('{"schema": 9}', "newer"), ("[]", "invalid")])
def test_invalid_or_newer_local_files_are_kept_and_ignored(tmp_path, text, status):
    project = project_at(tmp_path)
    save_recording_permissions(project, RecordingPermissions(recording=False))
    local = os.path.join(project.directory, ".forgem", "sessions", "local.json")
    with open(local, "w", encoding="utf-8") as fh:
        fh.write(text)
    load = load_recording_permissions(project)
    assert load.status == status and not load.permissions.recording
    with pytest.raises(WorkspaceError, match="not saved"):
        save_recording_permissions(project, RecordingPermissions(recording=True))
    assert open(local, encoding="utf-8").read() == text


@posix_only
def test_invalid_limits_are_not_saved(tmp_path):
    project = project_at(tmp_path)
    with pytest.raises(WorkspaceError, match="limits not saved"):
        save_recording_permissions(project, RecordingPermissions(caps={"artifact": -5}))
    with pytest.raises(WorkspaceError, match="unknown capture categories"):
        save_recording_permissions(project, RecordingPermissions(grants=["everything"]))


def test_local_permissions_live_in_the_ignored_records_folder():
    assert records.GITIGNORE_TEXT.splitlines()[-1] == "*"


# ------------------------------------------------------ capture decisions
class _Load:
    def __init__(self, recording=False, grants=(), status="loaded"):
        self.permissions = RecordingPermissions(recording=recording, grants=list(grants))
        self.status, self.reason, self.notes = status, "" if status == "loaded" else "off here", []


ASK_ALL = RecordRequest(trace=True, peripheral_logs=["gpioC"], semihosting=True, gdb_expressions=["g"])


def test_the_shared_request_alone_grants_nothing():
    capture = resolve_capture(ASK_ALL, _Load(recording=True), supported=ALL)
    assert capture.recording and not any(capture.effective.values())
    assert set(capture.reasons.values()) == {"not-granted"}


def test_record_flag_alone_grants_no_sensitive_category():
    capture = resolve_capture(ASK_ALL, _Load(status="absent"), RecordOverrides(record=True), supported=ALL)
    assert capture.recording and capture.by_flag and not any(capture.effective.values())


def test_capture_flag_grants_only_what_is_requested_and_supported():
    capture = resolve_capture(RecordRequest(semihosting=True), _Load(status="absent"),
                              RecordOverrides(record=True, capture=frozenset({"semihosting", "trace"})),
                              supported=frozenset({"semihosting"}))
    assert capture.effective == {"gdb-values": False, "trace": False, "peripheral-logs": False, "semihosting": True}
    capture = resolve_capture(RecordRequest(trace=True), _Load(status="absent"),
                              RecordOverrides(record=True, capture=frozenset({"trace"})), supported=frozenset())
    assert capture.reasons == {"trace": "unsupported"}


def test_local_grants_and_switch_apply_without_flags():
    capture = resolve_capture(ASK_ALL, _Load(recording=True, grants=["trace"]), supported=ALL)
    assert capture.recording and capture.effective["trace"] and not capture.effective["gdb-values"]
    assert capture.disclosures() == ["uart-local", "trace"]


def test_no_record_and_platform_refusal_win():
    capture = resolve_capture(ASK_ALL, _Load(recording=True, grants=list(ALL)), RecordOverrides(record=False),
                              supported=ALL)
    assert not capture.recording and capture.why_off == "--no-record was given"
    capture = resolve_capture(ASK_ALL, _Load(recording=True, grants=list(ALL)), RecordOverrides(record=True),
                              supported=ALL, platform_disabled=fsafe.WINDOWS_PROBLEM)
    assert not capture.recording and set(capture.reasons.values()) == {"platform-disabled"}


def test_the_manifest_lists_requested_and_effective_capture():
    capture = resolve_capture(RecordRequest(trace=True), _Load(recording=True), supported=ALL)
    data = capture.to_dict()
    assert data["requested"] == {"uart": True, "gdb-values": False, "trace": True, "peripheral-logs": False,
                                 "semihosting": False}
    assert data["effective"]["uart"] is True and data["capture_reasons"] == {"trace": "not-granted"}


# ------------------------------------------------------------- redaction
def test_launch_metadata_is_an_allowlist_with_masked_paths(tmp_path):
    home = os.path.expanduser("~")
    facts = {"engine": "qemu", "board": "netduino2", "argv": ["qemu", "-kernel", "/secret/fw.elf"],
             "env": {"API_TOKEN": "abc"}, "description": os.path.join(str(tmp_path), "build", "fw.elf"),
             "gdb": True, "machine_flags": ["-S", os.path.join(home, "x")], "engine_version": "token=abc"}
    data = redact.launch_metadata(facts, str(tmp_path))
    assert set(data) == {"engine", "board", "description", "gdb", "machine_flags", "engine_version"}
    assert data["description"] == "$PROJECT/build/fw.elf"
    assert data["machine_flags"] == ["-S", "$HOME/x"]
    assert data["engine_version"] == "<redacted>"
    assert "secret" not in json.dumps(data) and "abc" not in json.dumps(data)
    assert redact.mask_path("/opt/elsewhere/tool", str(tmp_path)) == "<abs-path>"


# ------------------------------------------------------------ the CLI
def _record_in(project, chunks=(b"hello\n",)):
    with RecordStore(project.directory, create=True) as store:
        active = store.begin(Caps(artifact=65536, record=131072, project=1 << 20), 1, {"target": "Debug"})
        active.add_stream("usart1", "uart", "test").append(b"".join(chunks), 1)
        return active.finalize("ran-to-limit").record_id


@posix_only
def test_records_commands_and_their_exit_codes(tmp_path, capsys, monkeypatch):
    project = project_at(tmp_path)
    assert cli.main(["records", "list", project.path]) == 0
    assert "no session records" in capsys.readouterr().out
    record_id = _record_in(project)
    assert cli.main(["records", "list", project.path, "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in listed["records"]] == [record_id] and listed["records"][0]["state"] == "finalized"
    assert cli.main(["records", "show", project.path, record_id, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["integrity"]["ok"] and shown["manifest"]["record_id"] == record_id
    assert cli.main(["records", "check", project.path, record_id]) == 0
    assert "assertions: none evaluated" in capsys.readouterr().out
    assert cli.main(["records", "pin", project.path, record_id]) == 0
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["records", "delete", project.path, record_id]) == 2
    assert "needs --yes" in capsys.readouterr().err
    assert cli.main(["records", "delete", project.path, record_id, "--yes"]) == 1
    assert "pinned" in capsys.readouterr().err
    assert cli.main(["records", "unpin", project.path, record_id]) == 0
    assert cli.main(["records", "finalize", project.path, record_id]) == 1
    assert "finalized" in capsys.readouterr().err
    with open(os.path.join(project.directory, ".forgem", "sessions", record_id, "uart-usart1.bin"), "ab") as fh:
        fh.write(b"!")
    assert cli.main(["records", "check", project.path, record_id]) == 1
    assert cli.main(["records", "delete", project.path, record_id, "--yes"]) == 0
    assert cli.main(["records", "show", project.path, record_id]) == 2
    assert cli.main(["records", "show", project.path, "../../etc"]) == 2
    assert cli.main(["records", "show", project.path]) == 2
    assert cli.main(["records", "list", project.path, record_id]) == 2


@posix_only
def test_typing_the_id_confirms_a_delete(tmp_path, monkeypatch, capsys):
    project = project_at(tmp_path)
    record_id = _record_in(project)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "wrong")
    assert cli.main(["records", "delete", project.path, record_id]) == 2
    assert os.path.isdir(os.path.join(project.directory, ".forgem", "sessions", record_id))
    monkeypatch.setattr("builtins.input", lambda _prompt: record_id)
    assert cli.main(["records", "delete", project.path, record_id]) == 0
    assert not os.path.exists(os.path.join(project.directory, ".forgem", "sessions", record_id))


@posix_only
def test_an_invalid_record_makes_list_exit_1(tmp_path, capsys):
    project = project_at(tmp_path)
    record_id = _record_in(project)
    with open(os.path.join(project.directory, ".forgem", "sessions", record_id, "manifest.json"), "w") as fh:
        fh.write("{")
    assert cli.main(["records", "list", project.path]) == 1
    assert "problem:" in capsys.readouterr().out


@pytest.mark.parametrize("argv, words", [
    (["check", "--record", "P"], "add --simulate"),
    (["check", "--simulate", "--no-record", "--capture", "trace", "P"], "cannot be used with --no-record"),
    (["simulate", "P", "--record", "--capture", "everything"], "unknown capture categories"),
])
def test_record_flags_are_checked_before_anything_runs(tmp_path, capsys, argv, words):
    project = project_at(tmp_path)
    argv = [project.path if item == "P" else item for item in argv]
    assert cli.main(argv) == 2
    assert words in capsys.readouterr().err
    assert not os.path.exists(os.path.join(project.directory, ".forgem", "sessions"))


@posix_only
def test_pinned_records_over_the_budget_make_record_exit_2_and_no_record_runs(tmp_path, capsys, monkeypatch):
    """Q2 in the CLI: --record refuses with exit 2 before anything runs; --no-record still runs, records nothing."""
    from forgem.core.toolchain import Toolchain

    project = project_at(tmp_path)
    pinned = [_record_in(project, chunks=(bytes(range(256)) * 64,)) for _ in range(2)]
    with RecordStore(project.directory) as store:
        for record_id in pinned:
            store.set_pinned(record_id, True)
    save_recording_permissions(project, RecordingPermissions(
        recording=True, caps={"project": 16384, "artifact": 4096, "record": 8192, "unpinned": 1}))
    monkeypatch.setattr("forgem.core.toolchain.detect", lambda *_args, **_kwargs: Toolchain())
    sessions = os.path.join(project.directory, ".forgem", "sessions")
    before = sorted(os.listdir(sessions))
    work = str(tmp_path / "w")
    assert cli.main(["check", project.path, "--simulate", "--record", "--work", work]) == 2
    output = capsys.readouterr()
    assert "never deletes pinned records" in output.out + output.err
    assert "--no-record" in output.out + output.err
    assert sorted(os.listdir(sessions)) == before
    assert cli.main(["check", project.path, "--simulate", "--no-record", "--work", work]) != 2
    assert "toolchain was not found" in capsys.readouterr().out
    assert sorted(os.listdir(sessions)) == before
    with RecordStore(project.directory) as store:
        assert all(store.info(record_id).pinned for record_id in pinned)


def test_windows_refuses_a_requested_recording_before_running(tmp_path, monkeypatch):
    """On Windows --record refuses before anything runs; without it the check runs as before."""
    from forgem.core import checker
    from forgem.core.toolchain import Toolchain

    project = project_at(tmp_path)
    if os.name != "nt":
        monkeypatch.setattr(fsafe.os, "name", "nt")
    report = checker.check_project(project.path, Toolchain(), str(tmp_path / "w"), simulate=True,
                                   record=RecordOverrides(record=True))
    target = report.targets[0]
    assert target.record_refused and "not available on Windows" in target.checks[0].detail
    report = checker.check_project(project.path, Toolchain(), str(tmp_path / "w"), simulate=True)
    target = report.targets[0]
    assert not target.record_refused and target.checks[0].name != "Session record"
    assert not os.path.exists(os.path.join(project.directory, ".forgem", "sessions"))
