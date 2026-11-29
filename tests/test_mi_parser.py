"""GDB/MI output parsing (record shapes follow the GDB manual's MI chapter)."""

from forgem.debug.mi_parser import (CONSOLE, EXEC, LOG, NOTIFY, PROMPT, RESULT, STATUS, TARGET, UNKNOWN, mi_quote,
                                    parse_record, parse_value, unescape_console)


def test_prompt_and_blank():
    assert parse_record("(gdb)").kind == PROMPT
    assert parse_record("(gdb) \n").kind == PROMPT
    assert parse_record("").kind == UNKNOWN


def test_result_record_with_token():
    r = parse_record('12^done,value="42"')
    assert (r.kind, r.cls, r.token, r.results) == (RESULT, "done", 12, {"value": "42"})
    assert not r.is_error


def test_error_record():
    r = parse_record('7^error,msg="No symbol \\"foo\\" in current context."')
    assert r.is_error
    assert r.error_message == 'No symbol "foo" in current context.'


def test_stopped_record_with_nested_frame():
    line = ('*stopped,reason="breakpoint-hit",disp="keep",bkptno="1",frame={addr="0x08000150",func="main",'
            'args=[{name="argc",value="1"}],file="main.c",fullname="/w/main.c",line="42"},thread-id="1",'
            'stopped-threads="all"')
    r = parse_record(line)
    assert r.kind == EXEC and r.cls == "stopped" and r.token is None
    assert r.results["reason"] == "breakpoint-hit"
    assert r.results["frame"]["line"] == "42"
    assert r.results["frame"]["args"] == [{"name": "argc", "value": "1"}]


def test_list_of_results_keeps_values():
    r = parse_record('^done,stack=[frame={level="0",func="main"},frame={level="1",func="Reset_Handler"}]')
    assert [f["func"] for f in r.results["stack"]] == ["main", "Reset_Handler"]


def test_list_of_strings_and_empty_containers():
    r = parse_record('^done,register-names=["r0","r1","","pc"],groups=[],t={}')
    assert r.results["register-names"] == ["r0", "r1", "", "pc"]
    assert r.results["groups"] == [] and r.results["t"] == {}


def test_repeated_keys_in_tuple_become_list():
    v = parse_value('{number="1",locations="a",locations="b",locations="c"}')
    assert v["locations"] == ["a", "b", "c"]


def test_async_kinds():
    assert parse_record('*running,thread-id="all"').kind == EXEC
    # GDB really prints download progress with a bare tuple
    dl = parse_record('+download,{section=".text",section-size="100",total-size="9880"}')
    assert dl.kind == STATUS and dl.cls == "download" and dl.results["section"] == ".text"
    assert parse_record('=thread-group-added,id="i1"').kind == NOTIFY
    st = parse_record('+download,section=".text",total-size="5000"')
    assert st.kind == STATUS and st.results["total-size"] == "5000"


def test_stream_records_and_escapes():
    c = parse_record('~"Breakpoint 1 at 0x8000150: file main.c, line 42.\\n"')
    assert c.kind == CONSOLE and c.text.endswith("line 42.\n")
    assert parse_record('@"hello from target\\r\\n"').text == "hello from target\r\n"
    log = parse_record('&"monitor reset halt\\n"')
    assert log.kind == LOG and log.text == "monitor reset halt\n"
    tab = parse_record('~"a\\tb\\\\c\\"d"')
    assert tab.text == 'a\tb\\c"d'
    assert unescape_console([c, log, parse_record('~"more"')]).endswith("more")


def test_octal_escapes_decode_as_utf8():
    r = parse_record('~"\\302\\265s and \\342\\234\\223"')  # "µs and ✓"
    assert r.text == "\u00b5s and \u2713"


def test_target_stream_kind():
    assert parse_record('@"x"').kind == TARGET


def test_garbage_does_not_raise():
    for line in ['^done,value="unterminated', "random program output", "123", '^done,=bad', "~notquoted"]:
        rec = parse_record(line)
        assert rec.kind in (UNKNOWN, RESULT, CONSOLE)


def test_mi_quote():
    assert mi_quote('a "b"\\c\n') == '"a \\"b\\"\\\\c\\n"'
    assert parse_value(mi_quote('x "y" \\z')) == 'x "y" \\z'
