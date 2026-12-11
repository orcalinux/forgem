"""Disassembly: the MI decoder, the production view (requests, marker, fallbacks, stale
answers) and one end-to-end run with the real Arm GCC, GDB and QEMU when installed."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time

import pytest
from conftest import checked_mi

from forgem.debug.gdb_controller import GdbController, instructions_from
from forgem.debug.mi_parser import parse_record

# Captured from GDB 16.3 (-data-disassemble -a $pc -- 5) on QEMU netduino2, trimmed.
MIXED = ('^done,asm_insns=[src_and_asm_line={line="4",file="main.c",fullname="/src/main.c",line_asm_insn=['
         '{address="0x080002ac",func-name="main",offset="0",opcodes="80 b5",inst="push\\t{r7, lr}"},'
         '{address="0x080002ae",func-name="main",offset="2",opcodes="00 af",inst="add\\tr7, sp, #0"}]},'
         'src_and_asm_line={line="5",file="main.c",fullname="/src/main.c",line_asm_insn=[]},'
         'src_and_asm_line={line="6",file="main.c",fullname="/src/main.c",line_asm_insn=['
         '{address="0x080002b0",func-name="main",offset="4",opcodes="04 4b",inst="ldr\\tr3, [pc, #16]"},'
         '{address="0x080002b2",func-name="main",offset="6",opcodes="1b 68",inst="ldr\\tr3, [r3, #0]"},'
         '{address="0x080002b8",func-name="main",offset="12",opcodes="ff f7 ea ff",inst="bl\\t0x8000290 <add>"}]}]')
RAW = ('^done,asm_insns=[{address="0x00000100",func-name="",offset="0",opcodes="00 bf",inst="nop"},'
       '{address="0x00000102",func-name="",offset="0",opcodes="fe e7",inst="b.n\\t0x102"}]')


def record(text, token=""):
    return parse_record(token + text)


def test_mixed_and_raw_records_decode_to_instructions():
    mixed = instructions_from(record(MIXED))
    assert [hex(insn.address) for insn in mixed] == ["0x80002ac", "0x80002ae", "0x80002b0", "0x80002b2",
                                                     "0x80002b8"]
    assert mixed[0].text == "push {r7, lr}" and mixed[0].opcodes == "80 b5"
    assert (mixed[2].file, mixed[2].line, mixed[2].function, mixed[2].offset) == ("/src/main.c", 6, "main", 4)
    raw = instructions_from(record(RAW))
    assert [insn.address for insn in raw] == [0x100, 0x102] and raw[0].file == "" and raw[0].line == 0


def test_controller_command_text():
    sent = []
    ctl = GdbController(sent.append)
    ctl.disassemble_function(0x80002B0, lambda r: None)
    ctl.disassemble_range(0x100, 64, lambda r: None)
    ctl.exec_step_instruction()
    ctl.exec_next_instruction()
    assert sent == ["1-data-disassemble -a 0x80002b0 -- 5\n", "2-data-disassemble -s 0x100 -e 0x100+64 -- 2\n",
                    "3-exec-step-instruction\n", "4-exec-next-instruction\n"]


# ------------------------------------------------------------------ the view
@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class Ctl:
    """Answers disassembly requests from a script; ``hold`` keeps callbacks for later."""

    def __init__(self):
        self.calls, self.held, self.hold = [], [], False
        self.answers = {"disassemble_function": MIXED, "disassemble_range": RAW}

    def _answer(self, method, argument, cb):
        self.calls.append((method, argument))
        rec = record(self.answers[method])
        if self.hold:
            self.held.append((cb, rec))
        else:
            cb(rec)

    def disassemble_function(self, address, cb):
        self._answer("disassemble_function", address, cb)

    def disassemble_range(self, start, length, cb):
        self._answer("disassemble_range", start, cb)


class Session:
    def __init__(self, ctl, state="stopped"):
        self.ctl, self.mi, self.state = ctl, checked_mi(ctl), state


@pytest.fixture
def view(app):
    from forgem.ui.disassembly_view import DisassemblyView
    widget = DisassemblyView()
    widget.resize(520, 400)
    widget.show()
    yield widget
    widget.close()
    widget.deleteLater()


def rows(view):
    return [view.tree.topLevelItem(i) for i in range(view.tree.topLevelItemCount())]


def test_without_a_session_the_view_explains_itself(view):
    assert view.empty.isVisible() and "Start debugging" in view.empty.text.text()
    assert not view.step_into.isEnabled()


def test_a_halt_shows_the_function_with_source_lines_and_marks_the_pc(view):
    ctl = Ctl()
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0x080002b0"}, 0)
    assert ctl.calls == [("disassemble_function", 0x80002B0)]
    texts = [row.text(0) for row in rows(view)]
    assert texts[0].startswith("main.c:4") and "0x080002ac" in texts
    assert not any(text.startswith("main.c:5") for text in texts), "a source line with no code is skipped"
    assert view.pc_row().text(2) == "ldr r3, [pc, #16]"
    assert view.tree.currentItem() is view.pc_row()
    assert "main · main.c" in view.location.text()
    assert view.step_into.isEnabled() and view.step_over.isEnabled()
    view.show_source.setChecked(False)
    assert all(row.text(0).startswith("0x") for row in rows(view))


def test_stepping_inside_the_function_only_moves_the_marker(view):
    ctl = Ctl()
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0x080002b0"}, 0)
    view.set_frame({"addr": "0x080002b2"}, 0)
    assert len(ctl.calls) == 1
    assert view.pc_row().text(0) == "0x080002b2"
    view.set_frame({"addr": "0x08000290"}, 0)            # stepped into add(): a new function
    assert ctl.calls[-1] == ("disassemble_function", 0x8000290)


def test_code_without_a_function_falls_back_to_raw_instructions(view):
    ctl = Ctl()
    ctl.answers["disassemble_function"] = '^error,msg="-data-disassemble: No function contains specified address"'
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0x100"}, 0)
    assert [call[0] for call in ctl.calls] == ["disassemble_function", "disassemble_range"]
    assert view.pc_row().text(0) == "0x00000100"
    assert "Raw instructions" in view.location.text() and "No function contains" in view.location.text()


def test_a_failure_says_why_and_shows_no_instructions(view):
    ctl = Ctl()
    ctl.answers["disassemble_function"] = '^error,msg="No function contains specified address"'
    ctl.answers["disassemble_range"] = '^error,msg="Cannot access memory at address 0xfffffff0"'
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0xfffffff0"}, 0)
    assert not rows(view) and view.empty.isVisible()
    assert "Cannot access memory" in view.empty.text.text()


def test_running_clears_the_marker_and_labels_the_listing_as_last_halt(view):
    ctl = Ctl()
    session = Session(ctl)
    view.set_session(session)
    view.set_frame({"addr": "0x080002b0"}, 0)
    session.state = "running"
    view.execution_state_changed("running")
    assert view.pc_row() is None and "last halt" in view.location.text()
    assert not view.step_into.isEnabled()


def test_an_answer_for_an_ended_session_is_dropped(view):
    ctl = Ctl()
    ctl.hold = True
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0x080002b0"}, 0)
    view.set_session(None)
    for cb, rec in ctl.held:
        cb(rec)
    assert not rows(view) and "Start debugging" in view.empty.text.text()


def test_an_outer_frame_marks_its_return_address_and_cannot_step(view):
    ctl = Ctl()
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0x080002b8", "level": "1"}, 1)
    assert view.pc_row().text(0) == "0x080002b8"
    assert "Return address in frame #1" in view.pc_row().toolTip(0)
    assert "Frame #1" in view.location.text()
    assert not view.step_into.isEnabled()


def test_a_hidden_panel_waits_until_it_is_shown(view):
    ctl = Ctl()
    view.hide()
    view.set_session(Session(ctl))
    view.set_frame({"addr": "0x080002b0"}, 0)
    assert ctl.calls == []
    view.show()
    assert ctl.calls == [("disassemble_function", 0x80002B0)]


def test_window_offers_the_panel_and_instruction_steps(app):
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    window = MainWindow(Settings())
    try:
        assert "disassembly" in window.docks
        assert window.action_registry.commands["view.panel.disassembly"]
        for key in ("debug.step_insn", "debug.next_insn", "debug.disassembly"):
            assert key in window.action_registry.commands
        assert not window.a_step_insn.isEnabled() and not window.a_next_insn.isEnabled()
        debug = [a for a in window.menuBar().actions() if a.text() == "&Debug"][0].menu()
        assert {window.a_step_insn, window.a_next_insn, window.a_disassembly} <= set(debug.actions())
    finally:
        window.close()
        window.deleteLater()


# ------------------------------------------------------------- real tools
FIRMWARE = """#include <stdint.h>
volatile uint32_t g_ticks;
static uint32_t add(uint32_t a, uint32_t b)
{
    return a + b;
}
int main(void)
{
    for (;;) {
        g_ticks = add(g_ticks, 3u);
    }
}
"""


def test_real_gdb_disassembles_steps_instructions_and_follows_calls(app, tmp_path):
    from forgem.core import builder
    from forgem.core.settings import Settings
    from forgem.core.simulator import free_port
    from forgem.core.templates import create_project
    from forgem.core.toolchain import detect
    from test_debugger_variables import _find_qemu

    tc = detect(Settings())
    qemu = _find_qemu()
    gdb = tc.gdb or shutil.which("gdb-multiarch")
    if not (tc.can_build and gdb and qemu):
        pytest.skip("real Arm GCC, GDB and QEMU are needed for this end-to-end check")
    from forgem.debug.gdb_controller import GdbProcess
    from forgem.ui.disassembly_view import DisassemblyView

    project = create_project(str(tmp_path / "dis"), "dis", "STM32F103C8", probe="simulator", with_release=False)
    project.target().optimization = "-O0"
    source = os.path.join(project.directory, "src", "main.c")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(FIRMWARE)
    assert builder.build(project, tc, lambda kind, text: None).success
    port = free_port()
    qproc = subprocess.Popen([qemu, "-machine", "netduino2", "-display", "none", "-monitor", "none",
                              "-serial", "null", "-S", "-gdb", f"tcp:127.0.0.1:{port}", "-kernel",
                              project.elf_path()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    g = None
    view = DisassemblyView()
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                assert qproc.poll() is None and time.monotonic() < deadline, "QEMU did not open its GDB port"
                time.sleep(0.05)
        g = GdbProcess([gdb, "-q", "-nx", "--interpreter=mi2", project.elf_path()])
        for _ in range(100):
            g.pump(0.02)
        assert g.call(f"-target-select extended-remote 127.0.0.1:{port}").cls == "connected"
        calls = []

        class Counting:
            def disassemble_function(self, address, cb):
                calls.append(address)
                g.ctl.disassemble_function(address, cb)

            def disassemble_range(self, start, length, cb):
                calls.append(("raw", start))
                g.ctl.disassemble_range(start, length, cb)

        view.show()
        view.set_session(Session(Counting()))

        def spin(cond, secs=15):
            end = time.monotonic() + secs
            while not cond() and time.monotonic() < end:
                g.pump(0.01)
                app.processEvents()
            return cond()

        line = FIRMWARE.splitlines().index("        g_ticks = add(g_ticks, 3u);") + 1
        assert g.call(f'-break-insert "{source}:{line}"').cls == "done"
        g.call("-exec-continue")
        stop = g.wait_for_stop(15)
        assert stop.get("reason") == "breakpoint-hit"
        view.set_frame(stop["frame"], 0)
        assert spin(lambda: view.pc_row() is not None)
        pc = int(stop["frame"]["addr"], 16)
        assert view.pc_row().text(0) == f"0x{pc:08x}"
        assert view.instructions[0].function == "main"
        assert any(row.text(0).startswith(f"main.c:{line}") for row in rows(view))
        assert any(insn.text.startswith("bl ") and "<add>" in insn.text for insn in view.instructions)

        g.call("-exec-step-instruction")
        step = g.wait_for_stop(15)
        view.set_frame(step["frame"], 0)
        assert len(calls) == 1, "a step inside the function reuses the listing"
        assert int(view.pc_row().text(0), 16) == int(step["frame"]["addr"], 16) > pc

        g.call('-break-insert "add"')
        g.call("-exec-continue")
        inside = g.wait_for_stop(15)
        view.set_frame(inside["frame"], 0)
        assert spin(lambda: view.instructions and view.instructions[0].function == "add")
        assert len(calls) == 2 and view.pc_row() is not None
    finally:
        view.close()
        if g is not None:
            g.close()
        qproc.kill()
        qproc.wait(5)
