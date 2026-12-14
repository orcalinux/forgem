"""Tests for recorded Renode configuration, native output and bounded promotion."""

import hashlib
import os
from pathlib import Path

import pytest

from forgem.core import fsafe, records, renode_capture
from forgem.core.recorder import RunRecording, _Source
from forgem.core.simulator import SimPlan


def _plan(tmp_path, user_config):
    engine = tmp_path / "engine" / "renode"
    engine.parent.mkdir()
    engine.touch()
    profile = tmp_path / "profile"
    profile.mkdir()
    source = profile / "config"
    source.write_text(user_config, encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    return SimPlan([str(engine), "--config", str(source), "test.resc"], "renode", "test", "test", {}, "",
                   workdir=str(work)), source


def test_owned_config_preserves_safe_settings_and_never_writes_the_source(tmp_path, monkeypatch):
    monkeypatch.setenv("STARTUP_COMMAND", "do not persist this")
    text = ("[general]\nalways-log-machine-name=true\nhistory-path=/private/history\n"
            "terminal=Termsharp\n[custom]\ncredential=private-value\n")
    plan, source = _plan(tmp_path, text)
    provenance, notice = renode_capture.prepare_config(plan, peripheral=True)
    assert source.read_text() == text
    assert plan.argv[1] == "--config"
    owned = Path(plan.argv[2]).read_text()
    assert "terminal=Termsharp" in owned
    assert "always-log-machine-name=false" in owned
    assert "log-timestamps-type=Both" in owned
    assert "use-synchronous-logging=true" in owned
    assert "collapse-repeated-log-entries=false" in owned
    assert "history-path=" + str(Path(plan.workdir) / "monitor.history") in owned
    assert plan.env["STARTUP_COMMAND"] == ""
    assert provenance["source_kind"] == "explicit"
    assert provenance["user_file_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert provenance["keys_used"] == ["general.terminal"]
    assert provenance["other_dropped_key_count"] == 1
    assert "custom.credential" in notice and "environment.STARTUP_COMMAND" in notice
    for content in (owned, str(provenance), notice):
        assert "/private/history" not in content and "private-value" not in content


def test_recorded_uart_only_keeps_the_compatible_logging_settings(tmp_path):
    plan, _source = _plan(tmp_path, "[general]\nlog-timestamps-type=Virtual\nuse-synchronous-logging=false\n")
    provenance, _notice = renode_capture.prepare_config(plan, peripheral=False)
    owned = Path(plan.argv[2]).read_text()
    assert "log-timestamps-type=Virtual" in owned
    assert "use-synchronous-logging=false" in owned
    assert provenance["keys_used"] == ["general.log-timestamps-type", "general.use-synchronous-logging"]


def test_the_provenance_hash_covers_the_exact_bytes_of_a_crlf_config(tmp_path):
    plan, source = _plan(tmp_path, "")
    raw = b"\xef\xbb\xbf[general]\r\n# \x1a\r\nterminal=Termsharp\r\n"
    source.write_bytes(raw)
    provenance, _notice = renode_capture.prepare_config(plan, peripheral=False)
    assert provenance["user_file_sha256"] == hashlib.sha256(raw).hexdigest()
    assert provenance["keys_used"] == ["general.terminal"]


def test_installation_config_is_used_before_the_profile(tmp_path, monkeypatch):
    plan, _source = _plan(tmp_path, "[general]\nterminal=Termsharp\n")
    config = Path(plan.argv[0]).parent / "renode.config"
    config.write_text("[general]\nlog-timestamps-type=Host\n", encoding="utf-8")
    del plan.argv[1:3]
    plan.argv[:0] = ["isolate", "--port", "1000", "--"]
    plan.private_ports = (1000,)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "profile"))
    provenance, _notice = renode_capture.prepare_config(plan, peripheral=False)
    assert provenance["source_kind"] == "installation"
    assert plan.argv[:4] == ["isolate", "--port", "1000", "--"]
    assert "log-timestamps-type=Host" in Path(plan.argv[6]).read_text()


@pytest.mark.parametrize("names", [["gpio; quit"], ["gpio\nquit"], ["sysbus.*"], ["sysbus.arbitrary.path"]])
def test_invalid_peripheral_names_never_enter_a_monitor_command(names):
    with pytest.raises(renode_capture.RenodeCaptureError, match="named sysbus"):
        renode_capture.peripheral_names(names)


def test_a_native_line_is_kept_byte_for_byte_and_other_logs_are_filtered(tmp_path):
    line = b"[host: 00:46:15.6539 | virt: 00:00:00.000000000]  [INFO] gpioPortC: [cpu: 0x8] ReadUInt32 from 0x4\r\n"
    noise = b"[host: 00:46:15.6539 | virt: 00:00:00.000000000]  [INFO] usart1: [cpu: 0x8] WriteUInt32 to 0x4\n"
    path = tmp_path / "raw.log"
    writer = records.RawWriter(os.open(path, os.O_CREAT | os.O_WRONLY | fsafe.O_BINARY, 0o600), 1024, lambda: 1024)
    source = _Source("test", "peripheral-log", "", "", writer=writer,
                     line_pattern=renode_capture.peripheral_line_pattern(("gpioPortC",)))
    RunRecording._peripheral_lines(source, noise + line[:14])
    RunRecording._peripheral_lines(source, line[14:])
    writer.flushed = True
    writer.close()
    assert path.read_bytes() == line
    assert writer.complete and writer.filtered == len(noise)
    assert writer.staged == writer.stored + writer.filtered


@pytest.mark.skipif(os.name == "nt", reason="session recording fails closed on Windows")
def test_unflushed_and_truncated_native_files_are_not_complete(tmp_path):
    with records.RecordStore(str(tmp_path), create=True) as store:
        active = store.begin(records.Caps(artifact=4096), 2, {})
        trace = active.add_raw("execution-trace", "renode:cpu", "instruction-order", {})
        trace.append(renode_capture.TRACE_HEADER)
        log = active.add_raw("peripheral-log", "renode:sysbus", "renode-virtual", {})
        log.append(b"line\n" * 1000)
        log.flushed = True
        info = active.finalize("engine-crashed")
        assert info.state == "finalized" and info.truncated
        assert all(not item["complete"] for item in info.manifest["artifacts"])
        assert info.manifest["artifacts"][1]["dropped_bytes"] == 5000 - 4096
        assert store.check(info.record_id).ok
