"""Variables inspector: value classification, formatting, the symbol catalogue,
the grouped UI and stale-response protection - plus one end-to-end run with the
real Arm GCC/GDB/QEMU when they are installed."""

from __future__ import annotations

import os
import shutil
import time

import pytest
from conftest import checked_mi
from forgem.debug.mi_parser import parse_record
from forgem.debug.variables import (ERROR, OK, OPTIMIZED, OUT_OF_SCOPE, UNAVAILABLE, catalogue,
                                    classify, display, filter_entries, format_value, frame_line,
                                    locals_reason)


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------- value states
def test_var_create_uses_the_current_frame_token():
    """GDB rejects ``-var-create NAME 0 * expr`` ("Usage: NAME FRAME EXPRESSION").

    The inspector selects the frame with -stack-select-frame and lets the
    variable object follow it; this guards the exact command text.
    """
    from forgem.debug.gdb_controller import GdbController
    sent = []
    ctl = GdbController(sent.append)
    ctl.var_create("g_ticks", None, "v1")
    ctl.var_create("local", "*", "v2")
    assert sent[0] == '1-var-create v1 * "g_ticks"\n'
    assert sent[1] == '2-var-create v2 * "local"\n'
    assert " 0 * " not in sent[0]


@pytest.mark.parametrize("text,kind", [
    ("5", OK), ("0x20000000 <counter_bias>", OK), ("{...}", OK), ("<optimized out>", OPTIMIZED),
    ('No symbol "buf" in current context.', OUT_OF_SCOPE), ("", UNAVAILABLE),
    ("Cannot access memory at address 0x0", UNAVAILABLE), ("Cannot convert value", ERROR),
])
def test_value_classification(text, kind):
    assert classify(text) == kind


def test_error_records_are_errors_whatever_the_text():
    assert classify("5", error=True) == ERROR


def test_display_never_shows_a_fake_value():
    assert display("<optimized out>") == "optimized out"
    assert display("") == "unavailable"
    assert display("42") == "42"


# --------------------------------------------------------------- formatting
@pytest.mark.parametrize("value,type_name,mode,expected", [
    ("5", "int", "natural", "5"),
    ("5", "uint8_t", "binary", "0b00000101"),
    ("-1", "int", "hex", "0xFFFFFFFF"),
    ("-1", "int32_t", "hex", "0xFFFFFFFF"),
    ("255", "uint8_t", "hex", "0xFF"),
    ("0x20000000", "uint32_t *", "hex", "0x20000000"),
    ("15", "int", "decimal", "15"),
    ("3 '\\003'", "uint8_t", "hex", "0x03"),
    ("{...}", "sample_t", "hex", "{...}"),
    ("<optimized out>", "int", "hex", "optimized out"),
])
def test_format_value(value, type_name, mode, expected):
    assert format_value(value, type_name, mode) == expected


def test_signed_negative_widths_use_the_declared_type():
    assert format_value("200", "int8_t", "decimal") == "-56"
    assert format_value("0b11111111", "uint8_t", "decimal") == "255"


def test_qualified_integer_types_and_pointer_labels_keep_their_width():
    assert format_value("3", "const volatile uint32_t", "hex") == "0x00000003"
    assert format_value("18446744073709551615", "int64_t", "decimal") == "-1"
    assert format_value("0x20000000 <counter>", "int *", "decimal") == str(0x20000000)


@pytest.mark.parametrize("expression", [
    "counter++", "buf[i--]", "g_ticks = 0", "g_ticks += 1", "reset_target()", "(*callback)()", "new Widget",
])
def test_automatic_watches_reject_explicit_side_effects(expression):
    from forgem.debug.variables import expression_issue
    assert expression_issue(expression)


@pytest.mark.parametrize("expression", [
    "g_ticks", "buf[3]", "*ptr", "state & MASK", "sizeof(buf)", "'main.c'::counter", "(uint32_t)state",
])
def test_read_only_watch_expressions_remain_supported(expression):
    from forgem.debug.variables import expression_issue
    assert not expression_issue(expression)


def test_unsafe_watch_is_not_sent_to_gdb(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.set_frame({"level": 0, "file": "main.c", "func": "work"})
    view.set_watches(["counter++"])
    assert not any(command[0] == "var_create" and command[1] == "counter++" for command in ctl.sent)
    assert "read-only" in view.watch_item.child(0).toolTip(1)
    view.deleteLater()


# ----------------------------------------------------------------- catalogue
def test_catalogue_marks_file_statics_and_needs_file_scope():
    from forgem.core.elfinfo import ElfImage, Symbol
    elf = ElfImage(machine=40, entry=0, flags=0)
    elf.objects = [Symbol("g_ticks", 0x20000000, 4, 1, 1, "src/main.c"),
                   Symbol("g_seconds", 0x20000004, 4, 1, 0, "src/main.c"),
                   Symbol("calls.0", 0x20000008, 4, 1, 0, "src/main.c")]
    entries = {e.name: e for e in catalogue(elf)}
    assert entries["g_ticks"].scope == "global" and entries["g_ticks"].expression == "g_ticks"
    assert entries["g_seconds"].scope == "static"
    assert entries["g_seconds"].expression == "'main.c'::g_seconds"
    assert entries["calls.0"].expression == ""
    assert entries["calls.0"].scope == "function static"
    assert [e.name for e in filter_entries(list(entries.values()), "SEC")] == ["g_seconds"]


def test_catalogue_without_symbols_is_empty():
    assert catalogue(None) == []


def test_same_named_statics_from_different_files_are_not_dropped():
    from forgem.core.elfinfo import ElfImage, Symbol
    elf = ElfImage(machine=40, entry=0, flags=0)
    elf.objects = [Symbol("counter", 0x20000000, 4, 1, 0, "first.c"),
                   Symbol("counter", 0x20000004, 4, 1, 0, "second.c")]
    assert {entry.expression for entry in catalogue(elf)} == {"'first.c'::counter", "'second.c'::counter"}


def test_rtos_reader_stops_sending_requests_when_its_context_expires():
    from forgem.debug.freertos import AsyncReader
    current = True
    replies, sent, completed = [], [], []

    class HeldController:
        def evaluate(self, expression, callback):
            sent.append(expression)
            replies.append(callback)

    reader = AsyncReader(HeldController(), completed.append, is_current=lambda: current)
    reader.start()
    assert len(sent) == 1
    current = False
    replies[0](_record('^done,value="0x20000000"'))
    assert len(sent) == 1 and completed == []


@pytest.mark.parametrize("reply,expected_error", [
    ('^error,msg="Remote connection closed"', "Remote connection closed"),
    ('^error,msg="No symbol \\"pxCurrentTCB\\" in current context."', ""),
])
def test_rtos_connection_errors_are_not_reported_as_bare_metal(reply, expected_error):
    from forgem.debug.freertos import AsyncReader
    completed = []

    class Controller:
        def evaluate(self, expression, callback):
            callback(_record(reply))

    AsyncReader(Controller(), completed.append).start()
    assert len(completed) == 1
    assert not completed[0].present
    assert completed[0].error == expected_error


def test_memory_read_action_follows_actual_target_state(app):
    from forgem.ui.debug_views import MemoryView
    view = MemoryView()
    assert not view.read_button.isEnabled()
    session = ScriptedSession(ScriptedCtl(), state="running")
    view.set_session(session)
    assert not view.read_button.isEnabled()
    session.state = "stopped"
    view.execution_state_changed("stopped")
    assert view.read_button.isEnabled()
    view.set_session(None)
    assert not view.read_button.isEnabled()
    view.deleteLater()


# ------------------------------------------------------------- empty states
def test_locals_reason_distinguishes_every_situation():
    assert locals_reason(None, 0, True, False) == "not debugging"
    assert locals_reason({"file": "main.c"}, 0, False, True) == "read when halted"
    assert locals_reason(None, 0, True, True) == "no stack frame selected"
    assert locals_reason({"addr": "0x8000000"}, 0, True, True) == "no debug information for this frame"
    assert locals_reason({"file": "main.c"}, 0, True, True) == "none in this function"
    assert locals_reason({"file": "main.c"}, 2, True, True) == ""


def test_frame_line():
    assert frame_line({"level": 2, "func": "main", "fullname": "/x/src/main.c", "line": 31}) \
        == "#2 main() at main.c:31"


# ------------------------------------------------------ grouped UI (scripted)
def _record(line: str):
    return parse_record(line)


class ScriptedCtl:
    """Answers MI commands immediately, like a fast local GDB."""

    def __init__(self) -> None:
        self.sent: list[tuple] = []
        self.variables = ('^done,variables=[{name="n",arg="1",type="int",value="5"},'
                          '{name="buf",type="int [4]"},{name="tmp",type="int",value="<optimized out>"}]')
        self.frames = ('^done,stack=[frame={level="0",func="work",fullname="/p/main.c",line="9"},'
                       'frame={level="1",func="main",fullname="/p/main.c",line="20"}]')
        self.objects: dict[str, str] = {}
        self.children: dict[str, str] = {}
        self.hold: list = []          # callbacks withheld until released, for stale-response tests

    def _answer(self, cb, line):
        if self.hold:
            self.hold.append((cb, line))
        elif cb is not None:
            cb(_record(line))

    def list_frames(self, cb):
        self.sent.append(("list_frames",))
        self._answer(cb, self.frames)

    def list_variables(self, cb):
        self.sent.append(("list_variables",))
        self._answer(cb, self.variables)

    def select_frame(self, level, cb=None):
        self.sent.append(("select_frame", level))
        self._answer(cb, "^done")

    def evaluate(self, expr, cb):
        self.sent.append(("evaluate", expr))
        self._answer(cb, '^done,value="7"')

    def var_create(self, expr, frame=None, name="-", cb=None):
        assert frame is None, "the inspector must use the current frame ('*'), not a bare integer"
        if isinstance(frame, str):           # tolerate the (expr, name, cb) shorthand
            expr, frame, name, cb = expr, None, frame, name if callable(name) else cb
        self.sent.append(("var_create", expr, frame))
        body = {"buf": ('^done,name="v1",numchild="4",value="[4]",type="int [4]"'),
                "n": '^done,name="v2",numchild="0",value="5",type="int"'}.get(expr)
        if body is None:
            self._answer(cb, '^error,msg="No symbol \\"%s\\" in current context."' % expr)
        else:
            self.objects[name] = expr
            self._answer(cb, body)

    def var_list_children(self, name, cb, from_index=0, to_index=-1):
        self.sent.append(("var_list_children", self.objects.get(name)))
        self._answer(cb, '^done,children=[{name="0",exp="0",value="10"},{name="1",exp="1",value="20"},'
                     '{name="2",exp="2",value="30"},{name="3",exp="3",value="40"}]')

    def var_delete(self, name):
        self.sent.append(("var_delete", name))

    def var_path_expression(self, name, cb):
        self.sent.append(("var_path_expression", name))
        self._answer(cb, f'^done,path_expr="buf[{name}]"')


class ScriptedSession:
    def __init__(self, ctl, state="stopped"):
        self.ctl = ctl
        self.mi = checked_mi(ctl)
        self.state = state


def test_autos_reuse_frame_and_watch_reads_and_never_send_source_expressions(app, tmp_path):
    from forgem.ui.debug_views import WatchView
    source = tmp_path / "main.c"
    source.write_text("function(n++, buf[0]);")
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.set_watches(["n"])
    ctl.sent.clear()
    view.set_frame({"fullname": str(source), "func": "work", "level": 0, "line": 1})
    rows = [view.autos_item.child(index) for index in range(view.autos_item.childCount())]
    assert {row.text(0) for row in rows} == {"n", "buf"}
    assert {row.text(3) for row in rows} == {"argument", "local"}
    assert [call for call in ctl.sent if call[:2] == ("var_create", "n")] == [("var_create", "n", None)]
    assert [call for call in ctl.sent if call[:2] == ("var_create", "buf")] == [("var_create", "buf", None)]
    assert all(call[1] in ("n", "buf", "tmp") for call in ctl.sent if call[0] == "var_create")
    session = view.session
    session.state = "running"
    view.execution_state_changed("running")
    assert "cached" in view.autos_item.text(1)
    view.set_session(None)
    assert view.autos_item.childCount() == 0
    assert view.autos_item.text(1) == "not debugging"
    view.deleteLater()


def test_inflight_variable_reads_are_coalesced_and_invalidated_when_frame_changes(app):
    from forgem.ui.debug_views import WatchView
    pending, sent = [], []

    class Held(ScriptedCtl):
        def var_create(self, expr, frame=None, name="-", cb=None):
            sent.append(expr)
            pending.append(cb)

    view = WatchView()
    view.set_session(ScriptedSession(Held()))
    answers = []
    view._varobj("n", "n", lambda *args: answers.append(args))
    view._varobj("n", "n", lambda *args: answers.append(args))
    assert sent == ["n"]
    pending[0](_record('^done,name="n",value="7",type="int",numchild="0"'))
    assert len(answers) == 2
    view._varobj("n", "n", lambda *args: answers.append(args))
    assert sent == ["n"] and len(answers) == 3
    view.execution_state_changed("running")
    view.session.state = "running"
    pending[0](_record('^done,name="n",value="99",type="int",numchild="0"'))
    assert len(answers) == 3
    view.deleteLater()


def test_failed_or_unsent_reads_are_not_cached_so_a_retry_asks_gdb_again(app):
    from forgem.ui.debug_views import WatchView
    sent = []

    class Flaky(ScriptedCtl):
        def var_create(self, expr, frame=None, name="-", cb=None):
            sent.append(expr)
            if len(sent) == 1:
                cb(_record('^error,msg="Cannot access memory at address 0x20000000"'))
            else:
                cb(_record('^done,name="n",value="7",type="int",numchild="0"'))

    view = WatchView()
    view.set_session(ScriptedSession(Flaky()))
    answers = []
    view._varobj("n", "n", lambda record, obj, rows: answers.append(obj))
    assert answers == [None] and sent == ["n"]
    view._varobj("n", "n", lambda record, obj, rows: answers.append(obj))
    assert sent == ["n", "n"], "a failed read must not be replayed from the cache"
    assert answers[-1] is not None and answers[-1].value == "7"

    view._frame_pending = True
    view._varobj("g", "g", lambda *args: answers.append("never"))
    assert "g" not in sent
    view._frame_pending = False
    view._varobj("g", "g", lambda *args: answers.append("g"))
    assert sent[-1] == "g", "a read skipped while the frame was pending must not block a later one"
    view.deleteLater()


def test_watch_view_sends_real_mi_for_globals(app):
    """Regression for the bug that made Watch/Globals say "not in scope":
    the production controller must receive ``-var-create NAME * expr``, never
    an explicit integer frame that GDB rejects."""
    from forgem.debug.gdb_controller import GdbController
    from forgem.ui.debug_views import WatchView
    sent: list[str] = []
    ctl = GdbController(sent.append)
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.frame_info = {"level": "0", "func": "main"}
    view.watches = ["g_ticks"]
    view._varobj("g_ticks", "g_ticks", lambda *a: None)
    assert sent and "-var-create forgem_1 * " in sent[0]
    assert " 0 * " not in sent[0]
    view.deleteLater()


def test_grouped_inspector_shows_arguments_locals_and_watch(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.set_watches(["g_ticks"])
    view.refresh()
    assert view.args_item.childCount() == 1
    assert view.args_item.child(0).text(0) == "n"
    assert view.locals_item.childCount() == 2
    names = [view.locals_item.child(i).text(0) for i in range(view.locals_item.childCount())]
    assert names == ["buf", "tmp"]
    assert "optimized out" in view.locals_item.child(1).text(1)
    assert "none in this function" not in view.locals_item.text(1)
    # struct/array rows get an expand arrow
    from PySide6.QtWidgets import QTreeWidgetItem
    array = view.locals_item.child(0)
    assert array.childIndicatorPolicy() == QTreeWidgetItem.ShowIndicator
    assert array.childCount() == 0
    array.setExpanded(True)
    assert array.childCount() == 4
    view.deleteLater()


def test_display_format_is_applied_per_row(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.set_watches(["n"])
    view.refresh()
    item = view.watch_item.child(0)
    view._set_format(item, "hex")
    assert item.text(1) == "0x00000005"
    view.deleteLater()


def test_stale_answers_do_not_fill_the_new_frame(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.set_frame({"level": 0, "func": "work", "fullname": "/p/main.c", "line": 9})
    held = []
    ctl.hold.append("pending")
    view.refresh()                      # the frame-0 answers are withheld
    held, ctl.hold = ctl.hold[1:], []
    view.set_frame({"level": 1, "func": "main", "fullname": "/p/main.c", "line": 20})
    view.locals_item.takeChildren()     # show what the frame-1 answer must provide
    for cb, line in held:               # now deliver the old frame's answers
        cb(_record(line))
    assert view.locals_item.childCount() == 0, "a stale frame answer repopulated Locals"
    view.deleteLater()


def test_globals_catalogue_is_lazy_and_has_a_honest_empty_state(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.elf_provider = lambda: None
    view._show_globals()
    assert "no symbol table" in view.globals_item.text(1)
    view.deleteLater()


def test_running_target_keeps_cached_values_but_says_so(app):
    from forgem.ui.debug_views import WatchView
    view = WatchView()
    view.set_session(ScriptedSession(ScriptedCtl(), "running"))
    view.execution_state_changed("running")
    assert "running" in view.locals_item.text(1)
    assert "running" in view.frame_label.text().lower()
    view.deleteLater()


def test_rtos_header_keeps_text_out_of_the_action_row(app):
    from forgem.ui.debug_views import RtosView
    view = RtosView()
    assert not view.refresh_btn.isEnabled()
    assert view.status_text.wordWrap()
    assert view.refresh_btn.parent() is not view.status_text.parent()
    view.show_snapshot(type("Snap", (), {"present": False, "notes": []})())
    assert "no FreeRTOS" in view.status_text.text()
    assert not view.refresh_btn.isEnabled()
    view.deleteLater()


def test_frame_selection_finishes_before_any_variable_request(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    pending = []
    ctl.select_frame = lambda level, cb: pending.append((level, cb))
    view.set_frame({"level": 1, "func": "main", "file": "main.c"})
    view.refresh()
    assert view._frame_pending
    assert ctl.sent == []
    assert pending[0][0] == 1
    pending[0][1](_record("^done"))
    assert not view._frame_pending
    assert ctl.sent[0] == ("list_variables",)
    view.deleteLater()


def test_old_frame_selection_cannot_start_a_new_read(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    pending = []
    ctl.select_frame = lambda level, cb: pending.append(cb)
    view.set_frame({"level": 1, "func": "one", "file": "main.c"})
    view.set_frame({"level": 2, "func": "two", "file": "main.c"})
    pending[0](_record("^done"))
    assert ctl.sent == []
    pending[1](_record("^done"))
    assert ctl.sent[0] == ("list_variables",)
    view.deleteLater()


@pytest.mark.parametrize("answer,reason", [
    ("^done,stack=[]", "no stack frame selected"),
    ('^error,msg="Cannot unwind stack"', "frame request failed"),
])
def test_empty_or_failed_stack_does_not_retry_forever(app, answer, reason):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    ctl.frames = answer
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.refresh()
    assert ctl.sent == [("list_frames",)]
    assert reason in view.locals_item.text(1)
    view.deleteLater()


def test_variable_read_failure_is_never_called_an_empty_scope(app):
    from forgem.ui.debug_views import WatchView
    ctl = ScriptedCtl()
    ctl.variables = '^error,msg="Remote connection closed"'
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.set_frame({"level": 0, "func": "work", "file": "main.c"})
    assert view.locals_item.text(1) == "could not read variables"
    assert "Remote connection closed" in view.locals_item.toolTip(1)
    assert not view.locals_item.childCount()
    view.deleteLater()


def test_call_stack_emits_one_selection_per_frame(app):
    from forgem.ui.debug_views import CallStackView
    from PySide6.QtTest import QSignalSpy
    view = CallStackView()
    spy = QSignalSpy(view.frameSelected)
    view._got(_record(ScriptedCtl().frames))
    assert spy.count() == 1
    view.tree.setCurrentItem(view.tree.topLevelItem(1))
    assert spy.count() == 2
    view.deleteLater()


def test_expanding_globals_lists_symbols_without_reading_every_one(app):
    from forgem.core.elfinfo import ElfImage, Symbol
    from forgem.ui.debug_views import WatchView
    elf = ElfImage(machine=40, entry=0, flags=0)
    elf.objects = [Symbol(f"counter_{index}", 0x20000000 + 4 * index, 4, 1) for index in range(300)]
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.elf_provider = lambda: elf
    view.globals_item.setExpanded(True)
    assert view.globals_item.childCount() == 300
    assert not any(command[0] == "var_create" for command in ctl.sent)
    view.tree.setCurrentItem(view.globals_item.child(0))
    assert len([command for command in ctl.sent if command[0] == "var_create"]) == 1
    view.deleteLater()


def test_global_placeholders_fit_the_value_column(app):
    from PySide6.QtGui import QFont
    from forgem.core.elfinfo import ElfImage, Symbol
    from forgem.ui.debug_views import WatchView
    elf = ElfImage(machine=40, entry=0, flags=0)
    elf.objects = [Symbol("g_ticks", 0x20000000, 4, 1)]
    view = WatchView()
    view.set_session(ScriptedSession(ScriptedCtl()))
    view.elf_provider = lambda: elf
    view.globals_item.setExpanded(True)
    for size in (10, 13, 18):
        font = QFont(view.font())
        font.setPointSize(size)
        view.setFont(font)
        app.processEvents()
        row = view.globals_item.child(0)
        needed = view.tree.fontMetrics().horizontalAdvance(row.text(1))
        assert view.tree.columnWidth(1) >= needed + 12, f"'{row.text(1)}' is clipped at {size}pt"
        assert row.toolTip(1), "a placeholder explains itself"
    view.deleteLater()


def test_session_end_removes_stale_values_but_keeps_watch_expressions(app):
    from forgem.ui.debug_views import WatchView
    view = WatchView()
    view.set_session(ScriptedSession(ScriptedCtl()))
    view.set_watches(["n"])
    assert view.watch_item.child(0).text(1) == "5"
    view.set_session(None)
    assert view.watches == ["n"]
    assert view.watch_item.child(0).text(1) == "not debugging"
    assert not view.locals_item.childCount()
    view.deleteLater()


def test_varobj_commands_have_valid_frame_and_range_order():
    from forgem.debug.gdb_controller import GdbController
    sent = []
    ctl = GdbController(sent.append)
    ctl.var_create("box", "*", "obj")
    ctl.var_list_children("obj", lambda record: None, 0, 100)
    ctl.var_path_expression("obj.id", lambda record: None)
    assert sent == ['1-var-create obj * "box"\n',
                    '2-var-list-children --all-values "obj" 0 100\n',
                    '3-var-info-path-expression "obj.id"\n']


def test_rtos_read_interrupted_by_resume_can_be_retried(app, monkeypatch):
    from forgem.ui.debug_views import RtosView
    from forgem.debug.freertos import AsyncReader
    pending = []
    monkeypatch.setattr(AsyncReader, "start", lambda reader: pending.append(reader.done))
    session = ScriptedSession(ScriptedCtl())
    view = RtosView()
    view.set_session(session)
    view.refresh()
    assert view._reading and not view.refresh_btn.isEnabled()
    session.state = "running"
    view.execution_state_changed("running")
    assert not view._reading and not view.refresh_btn.isEnabled()
    session.state = "stopped"
    view.execution_state_changed("stopped")
    view.refresh()
    assert len(pending) == 2
    pending[0](type("OldSnapshot", (), {"present": False, "notes": []})())
    assert view._reading
    assert view.status_text.text() == "Reading…"
    pending[1](type("Snapshot", (), {"present": False, "notes": []})())
    assert not view._reading
    assert "no FreeRTOS" in view.status_text.text()
    view.deleteLater()


# ---------------------------------------------- real GCC + GDB + QEMU session
REAL_FIRMWARE = r"""
#include <stdint.h>
volatile uint32_t g_ticks;
static uint32_t g_seconds;
int g_table[4] = {10, 20, 30, 40};
int counter_bias = 7;
static int *s_queue;
typedef struct { int8_t id; uint16_t flags; uint32_t counter; } sample_t;
sample_t g_samples[2] = {{1, 2, 3}, {4, 5, 6}};

static int work(int value, uint8_t scale)
{
    static uint32_t calls;
    uint32_t acc = 0;
    calls++;
    for (int i = 0; i < value; i++) acc += (uint32_t)i * scale;
    sample_t box = { (int8_t)value, 0xBEEF, acc };
    int *alias = &counter_bias;
    return (int)box.counter + *alias + (int)calls;
}

int main(void)
{
    s_queue = &counter_bias;
    for (;;) {
        g_ticks += (uint32_t)work(5, 3);
        g_seconds = g_ticks / 1000u;
        g_table[g_ticks & 3u]++;
        g_samples[g_ticks & 1u].counter++;
    }
}
"""


def _find_qemu() -> str:
    env = os.environ.get("FORGEM_TEST_QEMU", "")
    if env and os.access(env, os.X_OK):
        return env
    on_path = shutil.which("qemu-system-arm")
    if on_path:
        return on_path
    import glob
    cfg = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                       "forgem", "tools", "qemu-arm")
    found = sorted(glob.glob(os.path.join(cfg, "*", "bin", "qemu-system-arm")))
    return found[-1] if found else ""


def test_real_gdb_fills_the_inspector(tmp_path):
    from forgem.core import builder
    from forgem.core.settings import Settings
    from forgem.core.templates import create_project
    from forgem.core.toolchain import detect

    tc = detect(Settings())
    qemu = _find_qemu()
    gdb = tc.gdb or shutil.which("gdb-multiarch")
    if not (tc.can_build and gdb and qemu):
        pytest.skip("real Arm GCC, GDB and QEMU are needed for this end-to-end check")
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from forgem.debug.gdb_controller import GdbProcess
    from forgem.core.elfinfo import read_elf
    from forgem.ui.debug_views import WatchView

    project = create_project(str(tmp_path / "vars"), "vars", "STM32F103C8", probe="simulator",
                             with_release=False)
    project.target().optimization = "-O0"
    source = os.path.join(project.directory, "src", "main.c")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(REAL_FIRMWARE)
    result = builder.build(project, tc, lambda kind, text: None)
    assert result.success, getattr(result, "errors", "")
    elf_path = project.elf_path()
    assert os.path.isfile(elf_path)

    app = QApplication.instance() or QApplication([])
    import subprocess
    import socket
    from forgem.core.simulator import free_port
    # A system-chosen port: a fixed one let two test runs at once attach GDB to the
    # other run's QEMU, and the breakpoint stop never came.
    port = free_port()
    qproc = subprocess.Popen([qemu, "-machine", "netduino2", "-display", "none", "-monitor", "none",
                              "-serial", "null", "-S", "-gdb", f"tcp:127.0.0.1:{port}", "-kernel", elf_path],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    g = None
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                assert qproc.poll() is None and time.monotonic() < deadline, "QEMU did not open its GDB port"
                time.sleep(0.05)
        g = GdbProcess([gdb, "-q", "-nx", "--interpreter=mi2", elf_path])
        for _ in range(100):
            g.pump(0.02)
        assert g.call(f"-target-select extended-remote 127.0.0.1:{port}").cls == "connected"

        class MainThreadCtl:
            """Runs each controller call on the Qt thread, as DebugSession does."""

            def __init__(self, inner):
                self.inner = inner

            def _call(self, fn, *args):
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0, lambda: fn(*args))

            def list_variables(self, cb):
                self._call(self.inner.list_variables, cb)

            def list_frames(self, cb):
                self._call(self.inner.list_frames, cb)

            def var_create(self, expr, frame=None, name="-", cb=None):
                self._call(self.inner.var_create, expr, frame, name, cb)

            def var_list_children(self, name, cb, from_index=0, to_index=-1):
                self._call(self.inner.var_list_children, name, cb, from_index, to_index)

            def var_delete(self, name):
                self._call(self.inner.var_delete, name)

            def var_path_expression(self, name, cb):
                self._call(self.inner.var_path_expression, name, cb)

            def select_frame(self, level, cb=None):
                self._call(self.inner.select_frame, level, cb)

        session = ScriptedSession(MainThreadCtl(g.ctl))
        view = WatchView()
        view.elf_provider = lambda: read_elf(elf_path)
        view.set_session(session)
        view.set_watches(["g_ticks", "counter_bias"])
        queue_line = next(index for index, text in enumerate(REAL_FIRMWARE.splitlines(), 1)
                          if "s_queue = &counter_bias" in text)
        queue_break = g.call(f'-break-insert "{source}:{queue_line}"')
        assert queue_break.cls == "done"
        g.call("-exec-continue")
        queue_stop = g.wait_for_stop(15)
        assert queue_stop.get("reason") == "breakpoint-hit"
        view.set_frame(queue_stop["frame"], force=True)

        def wait_inspector(predicate):
            deadline = time.monotonic() + 15
            while not predicate() and time.monotonic() < deadline:
                g.pump(0.01)
                app.processEvents()
            assert predicate()

        wait_inspector(lambda: view.autos_item.childCount() > 0)
        queue = next(view.autos_item.child(index) for index in range(view.autos_item.childCount())
                     if view.autos_item.child(index).text(0) == "s_queue")
        wait_inspector(lambda: queue.text(2) == "int *")
        assert queue.text(3) == "static"
        assert queue.text(1) == "0x0"
        assert view.locals_item.childCount() == 0
        view.filter_edit.setText("s_queue")
        assert view.globals_item.isExpanded()
        assert view.globals_item.child(0).text(0) == "s_queue"
        assert view.globals_item.child(0).text(3) == "static"
        g.call("-break-delete " + queue_break.results["bkpt"]["number"])
        line = next(index for index, text in enumerate(REAL_FIRMWARE.splitlines(), 1)
                    if "return (int)box.counter" in text)
        assert g.call(f'-break-insert "{source}:{line}"').cls == "done"
        g.call("-exec-continue")
        work_stop = g.wait_for_stop(15)
        assert work_stop.get("reason") == "breakpoint-hit"
        view.set_frame(work_stop["frame"], force=True)

        def spin(cond, secs=15):
            end = time.monotonic() + secs
            while not cond() and time.monotonic() < end:
                g.pump(0.01)
                app.processEvents()
                time.sleep(0.01)
            return cond()

        assert spin(lambda: view.locals_item.childCount() >= 2), \
            [view.locals_item.child(i).text(0) for i in range(view.locals_item.childCount())]
        assert spin(lambda: view.args_item.childCount() >= 2)
        arg_names = [view.args_item.child(i).text(0) for i in range(view.args_item.childCount())]
        assert "value" in arg_names and "scale" in arg_names
        local_names = [view.locals_item.child(i).text(0) for i in range(view.locals_item.childCount())]
        assert "box" in local_names and "alias" in local_names
        wait_inspector(lambda: any(view.autos_item.child(index).text(0) == "box"
                                  for index in range(view.autos_item.childCount())))
        auto_box = next(view.autos_item.child(index) for index in range(view.autos_item.childCount())
                        if view.autos_item.child(index).text(0) == "box")
        wait_inspector(lambda: auto_box.text(2) == "sample_t")
        assert auto_box.text(3) == "local"
        assert spin(lambda: any(view.watch_item.child(i).text(1).startswith("0x") is False
                                and view.watch_item.child(i).text(1) not in ("—", "unavailable")
                                for i in range(view.watch_item.childCount())))
        box = next(view.locals_item.child(i) for i in range(view.locals_item.childCount())
                   if view.locals_item.child(i).text(0) == "box")
        assert spin(lambda: box.text(2) == "sample_t")
        box.setExpanded(True)
        assert spin(lambda: box.childCount() == 3), (box.childCount(), box.toolTip(1), g.ctl.sent[-10:])
        assert {box.child(i).text(0) for i in range(box.childCount())} == {"id", "flags", "counter"}
        from forgem.ui.debug_views import EXPR_ROLE
        assert all("box" in box.child(i).data(0, EXPR_ROLE) for i in range(box.childCount()))
        view.set_watches(["g_samples", "'main.c'::g_seconds", "alias"])
        assert spin(lambda: view.watch_item.child(1).text(1) == "0")
        samples = view.watch_item.child(0)
        samples.setExpanded(True)
        assert spin(lambda: samples.childCount() == 2)
        sample = samples.child(1)
        sample.setExpanded(True)
        assert spin(lambda: sample.childCount() == 3)
        assert sample.child(2).text(0) == "counter" and sample.child(2).text(1) == "6"
        pointer = view.watch_item.child(2)
        pointer.setExpanded(True)
        assert spin(lambda: pointer.childCount() == 1)
        assert pointer.child(0).text(1) == "7"
        view.set_frame({"level": 1, "func": "main", "fullname": source, "line": 1})
        assert spin(lambda: not view._frame_pending and "none in this function" in view.locals_item.text(1))
        assert view.locals_item.childCount() == 0
        view.deleteLater()
    finally:
        if g is not None:
            g.close()
        qproc.terminate()
        qproc.wait(timeout=5)


def test_a_global_read_once_stays_selected_and_read_across_frame_changes(app):
    """Regression: refreshing the globals rebuilt every row, so the selected global
    went back to "select to read" after each frame change."""
    from forgem.core.elfinfo import ElfImage, Symbol
    from forgem.ui.debug_views import WatchView
    elf = ElfImage(machine=40, entry=0, flags=0)
    elf.objects = [Symbol("n", 0x20000000, 4, 1), Symbol("other", 0x20000004, 4, 1)]
    ctl = ScriptedCtl()
    view = WatchView()
    view.set_session(ScriptedSession(ctl))
    view.elf_provider = lambda: elf
    view.globals_item.setExpanded(True)
    row = next(view.globals_item.child(i) for i in range(view.globals_item.childCount())
               if view.globals_item.child(i).text(0) == "n")
    view.tree.setCurrentItem(row)
    assert row.text(1) == "5"
    view.set_frame({"level": "1", "func": "main"}, force=True)
    rebuilt = view.tree.currentItem()
    assert rebuilt is not None and rebuilt.parent() is view.globals_item and rebuilt.text(0) == "n"
    assert rebuilt.text(1) == "5"
    other = next(view.globals_item.child(i) for i in range(view.globals_item.childCount())
                 if view.globals_item.child(i).text(0) == "other")
    assert other.text(1) == "select to read", "only globals the user read are re-read"
    view.deleteLater()


def test_section_notes_span_the_row_instead_of_the_value_column(app):
    """Regression: group notes lived in the 150 px Value column and were elided
    ("no arguments in thi…"); header rows now span every column."""
    from PySide6.QtGui import QFontMetrics
    from forgem.ui.debug_views import WatchView
    from forgem.ui.widgets import SECTION_HINT_ROLE, SectionRowDelegate
    view = WatchView()
    view.resize(420, 400)
    view.show()
    app.processEvents()
    assert isinstance(view.tree.itemDelegate(), SectionRowDelegate)
    view._hint_group(view.args_item, "no arguments in this frame")
    view._hint_group(view.locals_item, "no values · target running")
    fm = QFontMetrics(view.tree.font())
    groups = (view.args_item, view.locals_item, view.watch_item, view.globals_item)

    def needed_for(group):
        return (fm.horizontalAdvance(group.text(0)) * 1.2
                + fm.horizontalAdvance(group.data(0, SECTION_HINT_ROLE)) * 1.1 + 40)
    # Font widths differ by platform (Windows is wider): size the panel so the notes can
    # fit, then check that the header row really uses the whole row to show them.
    view.resize(max(420, int(max(needed_for(g) for g in groups)) + 40), 400)
    app.processEvents()
    for group in groups:
        assert group.isFirstColumnSpanned()
        rect = view.tree.visualItemRect(group)
        needed = needed_for(group)
        assert rect.width() >= needed, f"{group.text(0)} note would be cut at {rect.width()} px"
        assert view.tree.columnWidth(1) < needed, "the old Value-column placement would have elided it"
    view.close()
    view.deleteLater()


def test_rtos_panel_does_not_widen_the_dock_and_leaves_room_for_tasks(app):
    """Regression: a one-line uptime fact forced the dock 35 px wider, and the
    four-line tick card plus header left room for two task rows."""
    from forgem.debug.freertos import RtosSnapshot, RtosTask
    from forgem.ui import themes
    from forgem.ui.debug_views import RtosView
    themes.apply_theme(app, "dark")            # measured with the real style sheet, whatever ran before
    view = RtosView()
    assert not view.card.isVisibleTo(view), "no kernel snapshot: no dashes-only tick card"
    snap = RtosSnapshot(present=True, running=True, tick=19413, tick_rate_hz=1000, current="IDLE", tasks=[
        RtosTask(name, "Blocked", 2, 0x20000100 + index * 0x100) for index, name in
        enumerate(("IDLE", "Tmr Svc", "Consumer", "Producer", "Blink", "Sleeper"))])
    view.show_snapshot(snap)
    assert view.card.isVisibleTo(view)
    assert view.minimumSizeHint().width() <= 360
    view.resize(400, 420)
    view.show()
    app.processEvents()
    header = view.tree.geometry().top()
    assert header <= 0.5 * view.height(), f"header uses {header} of {view.height()} px"
    row = view.tree.visualItemRect(view.tree.topLevelItem(0)).height()
    assert view.tree.viewport().height() >= 4 * row
    widths = sum(view.tree.columnWidth(column) for column in range(5))
    assert widths <= view.tree.viewport().width() + view.tree.columnWidth(4), "only Free min / TCB may scroll"
    view.close()
    view.deleteLater()


def test_rtos_facts_wrap_onto_extra_lines_instead_of_being_cut(app):
    from forgem.debug.freertos import RtosSnapshot, RtosTask
    from forgem.ui.debug_views import RtosView
    view = RtosView()
    view.show_snapshot(RtosSnapshot(present=True, running=True, tick=19535, tick_rate_hz=1000, current="IDLE",
                                    tasks=[RtosTask("IDLE", "Running", 0, 0x20000100)]))
    view.resize(380, 600)
    view.show()
    app.processEvents()
    for fact in (view.sched, view.current, view.count, view.uptime, view.tick_rate):
        top_left = fact.mapTo(view.card, fact.rect().topLeft())
        bottom_right = fact.mapTo(view.card, fact.rect().bottomRight())
        assert view.card.rect().contains(top_left) and view.card.rect().contains(bottom_right), fact.text()
        assert fact.width() >= fact.sizeHint().width(), f"{fact.text()} is clipped"
    view.close()
    view.deleteLater()
