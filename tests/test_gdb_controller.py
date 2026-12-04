"""GdbController with canned lines, and GdbProcess against the mock GDB."""

from pathlib import Path
import sys

import pytest

from forgem.debug.gdb_controller import (GdbController, GdbProcess, breakpoint_from, frames_from, memory_from,
                                         register_names_from, register_values_from, variables_from)
from forgem.debug.mi_parser import parse_record

FAKE_MI_PROGRAM = [sys.executable, str(Path(__file__).parent / "fixtures" / "fake_gdb.py")]


def make():
    sent = []
    ctl = GdbController(sent.append)
    return ctl, sent


def test_tokens_and_callbacks():
    ctl, sent = make()
    got = []
    tok = ctl.evaluate("g_ticks", got.append)
    assert sent == [f'{tok}-data-evaluate-expression "g_ticks"\n']
    ctl.feed(f'{tok}^done,value="12"')
    assert got[0].results["value"] == "12"
    ctl.feed(f'{tok}^done,value="13"')  # a second answer with the same token is not re-delivered
    assert len(got) == 1


def test_events_and_state():
    ctl, _ = make()
    events = []
    ctl.on("running", lambda: events.append("running"))
    ctl.on("stopped", lambda r: events.append(("stopped", r["reason"])))
    ctl.on("console", lambda t: events.append(("console", t)))
    ctl.on("notify", lambda c, r: events.append(("notify", c)))
    ctl.on("error", lambda m: events.append(("error", m)))
    assert ctl.state == "idle"
    ctl.exec_continue()
    ctl.feed("1^running")
    ctl.feed('*running,thread-id="all"')
    assert ctl.state == "running"
    ctl.feed('*stopped,reason="end-stepping-range",frame={func="main",line="3"}')
    assert ctl.state == "stopped" and ctl.last_stop["frame"]["func"] == "main"
    ctl.feed('~"hi\\n"')
    ctl.feed('=breakpoint-modified,bkpt={number="1"}')
    ctl.feed('99^error,msg="boom"')
    assert events == ["running", ("stopped", "end-stepping-range"), ("console", "hi\n"),
                      ("notify", "breakpoint-modified"), ("error", "boom")]
    ctl.feed('*stopped,reason="exited-normally"')
    assert ctl.state == "exited"
    with pytest.raises(ValueError):
        ctl.on("nope", print)


def test_command_spelling():
    ctl, sent = make()
    ctl.connect_remote("localhost", 3333)
    ctl.monitor("reset halt")
    ctl.break_insert("main.c:42", temporary=True)
    ctl.read_memory(0x20000000, 16, lambda r: None)
    ctl.write_memory(0x20000000, b"\x01\xff")
    ctl.register_values(lambda r: None)
    assert sent == [
        "1-target-select extended-remote localhost:3333\n",
        '2-interpreter-exec console "monitor reset halt"\n',
        '3-break-insert -t "main.c:42"\n',
        "4-data-read-memory-bytes 0x20000000 16\n",
        "5-data-write-memory-bytes 0x20000000 01ff\n",
        "6-data-list-register-values --skip-unavailable x\n",
    ]


def test_decoders():
    frames = frames_from(parse_record('^done,stack=[frame={level="0",addr="0x8000150",func="main",file="main.c",'
                                      'fullname="/w/main.c",line="42"},frame={level="1",addr="0x80000f0",func="??"}]'))
    assert frames[0].location == "main.c:42" and frames[1].location == "0x80000f0" and frames[1].level == 1
    vs = variables_from(parse_record('^done,variables=[{name="i",type="int",value="3"},{name="p",arg="1",type="char *"}]'))
    assert (vs[0].name, vs[0].value, vs[0].is_arg) == ("i", "3", False)
    assert vs[1].is_arg and vs[1].value == "{...}"
    bp = breakpoint_from(parse_record('^done,bkpt={number="2",enabled="n",file="a.c",line="7",times="3",addr="0x10"}'))
    assert (bp.number, bp.enabled, bp.line, bp.hits) == ("2", False, 7, 3)
    assert register_names_from(parse_record('^done,register-names=["r0","r1"]')) == ["r0", "r1"]
    vals = register_values_from(parse_record('^done,register-values=[{number="0",value="0x1"},{number="15",value="0x8"}]'))
    assert vals == {0: "0x1", 15: "0x8"}
    start, data = memory_from(parse_record('^done,memory=[{begin="0x20000000",offset="0x0",end="0x20000004",'
                                           'contents="deadbeef"}]'))
    assert start == 0x20000000 and data == bytes.fromhex("deadbeef")
    assert memory_from(parse_record("^done")) == (0, b"")


# ---------------------------------------------------- against the mock GDB
@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_session_against_mock_gdb(host):
    with GdbProcess([*FAKE_MI_PROGRAM, "--interpreter=mi2"]) as g:
        g.ctl.setup()
        rec = g.call(f"-target-select extended-remote {host}:3333")
        assert rec.cls == "connected" and rec.results["frame"]["func"] == "main"
        assert g.call("-target-download").results["load-size"] == "1234"

        box = []
        g.ctl.break_insert("/work/src/main.c:42", box.append)
        g._wait(lambda: bool(box), 5)
        bp = breakpoint_from(box[0])
        assert bp.number == "1" and bp.line == 42

        g.ctl.exec_continue()
        stop = g.wait_for_stop()
        assert stop["reason"] == "breakpoint-hit" and g.ctl.state == "stopped"

        frames = frames_from(g.call("-stack-list-frames"))
        assert [f.function for f in frames] == ["main", "Reset_Handler"]
        assert [v.name for v in variables_from(g.call("-stack-list-variables --simple-values"))] == ["start", "ms"]
        assert g.call('-data-evaluate-expression "g_ticks"').results["value"] == "5021"
        assert "No symbol" in g.call('-data-evaluate-expression "nope"').error_message
        names = register_names_from(g.call("-data-list-register-names"))
        values = register_values_from(g.call("-data-list-register-values --skip-unavailable x"))
        assert names[5] == "pc" and values[5] == "0x08000150"
        start, data = memory_from(g.call("-data-read-memory-bytes 0x20000000 8"))
        assert start == 0x20000000 and data == bytes(range(8))
        assert g.call("-break-delete 1").cls == "done"
        assert g.call("-break-delete 1").is_error


@pytest.mark.parametrize("endpoint", ["localhost:9", "127.0.0.1:9", "example.invalid:3333"])
def test_connection_refused_is_reported(endpoint):
    with GdbProcess(FAKE_MI_PROGRAM) as g:
        rec = g.call(f"-target-select extended-remote {endpoint}")
        assert rec.is_error and "refused" in rec.error_message
