"""Code intelligence: the C scanner, the project index, #include lookup, suggestions,
and the editor features built on them (hover, Ctrl+click / F12, Alt+Left, Ctrl+Space)."""

import os
import shutil

import pytest

from forgem.core import symbols
from forgem.core.symbols import (ProjectIndex, identifier_at, include_at, number_info, resolve_include, scan_asm,
                                 scan_c, toolchain_include_dirs)
from forgem.core.templates import create_project

HEADER = '''#ifndef BOARD_H
#define BOARD_H
#include <stdint.h>
/** Pin of the user LED. */
#define LED_PIN   13   /* PC13 */
#define BIT(n)    (1u << (n))

typedef struct {
    volatile uint32_t CRL;   /* config low */
    volatile uint32_t CRH, IDR;
    void (*callback)(int);
} GPIO_Regs;

enum mode { MODE_IN, MODE_OUT = 2, MODE_AF };
typedef void (*isr_t)(void);
extern volatile uint32_t g_ticks;

/**
 * @brief Busy-wait for a number of milliseconds.
 */
void delay_ms(uint32_t ms);
#endif
'''

SOURCE = '''#include "board.h"
volatile uint32_t g_ticks = 0, g_samples[8] = {1, 2, 3};
static const char *names[] = {"a", "b"};

void delay_ms(uint32_t ms)
{
    uint32_t start = g_ticks;
    while ((g_ticks - start) < ms) { }
}

#ifdef __cplusplus
extern "C" {
#endif
int helper(int a, char *b) { return a + (b != 0); }
#ifdef __cplusplus
}
#endif
REGISTER_TEST(foo);
int main(void) { delay_ms(BIT(3)); for (;;) { } }
'''


def by(syms, name, kind=None):
    return [s for s in syms if s.name == name and (kind is None or s.kind == kind)]


def test_scan_c_header():
    syms = scan_c(HEADER, "/p/board.h")
    led = by(syms, "LED_PIN", "macro")[0]
    assert led.signature == "#define LED_PIN 13" and led.doc == "Pin of the user LED." and led.line == 5
    assert by(syms, "BIT")[0].signature == "#define BIT(n) (1u << (n))"
    assert by(syms, "GPIO_Regs", "type")
    members = {s.name: s for s in syms if s.kind == "member"}
    assert set(members) == {"CRL", "CRH", "IDR", "callback"} and members["CRH"].scope == "GPIO_Regs"
    assert {s.name for s in syms if s.kind == "enumerator"} == {"MODE_IN", "MODE_OUT", "MODE_AF"}
    assert by(syms, "MODE_OUT")[0].signature == "MODE_OUT = 2"
    assert by(syms, "isr_t", "type") and by(syms, "mode", "enum")
    assert by(syms, "g_ticks", "extern")
    proto = by(syms, "delay_ms", "prototype")[0]
    assert proto.signature == "void delay_ms(uint32_t ms)" and proto.doc == "Busy-wait for a number of milliseconds."


def test_scan_c_source():
    syms = scan_c(SOURCE, "/p/main.c")
    assert by(syms, "g_ticks", "variable") and by(syms, "g_samples", "variable") and by(syms, "names", "variable")
    d = by(syms, "delay_ms", "function")[0]
    assert d.line == 5 and d.column == 6 and d.signature == "void delay_ms(uint32_t ms)"
    assert by(syms, "helper", "function")                   # inside extern "C" { }
    assert by(syms, "main", "function")
    assert not by(syms, "start") and not by(syms, "REGISTER_TEST")   # locals and macro calls are not globals


def test_scan_asm():
    text = ".syntax unified\n.equ STACK_SIZE, 0x400\n  .global Reset_Handler\nReset_Handler:\n  b .\n.Lloop:\n"
    syms = scan_asm(text, "/p/s.S")
    assert [(s.name, s.kind) for s in syms] == [("STACK_SIZE", "macro"), ("Reset_Handler", "label")]


def test_helpers():
    assert include_at('#include "board.h"') == ("board.h", False)
    assert include_at("  #  include <stdint.h>  // types") == ("stdint.h", True)
    assert include_at("int x;") is None
    assert identifier_at("  x = delay_ms(5);", 8) == ("delay_ms", 6, 14)
    assert identifier_at("  x = 5;", 6)[0] == ""
    assert number_info("0x1F") == "31 · 0x1F · 0b11111" and number_info("10u") == "10 · 0xA · 0b1010"
    assert number_info("abc") == ""


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "p"
    (root / "inc").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "inc" / "board.h").write_text(HEADER)
    (root / "src" / "main.c").write_text(SOURCE)
    from forgem.core.project import Group, Project, Target
    p = Project(name="p", groups=[Group("Src", ["src/main.c"])], targets=[Target(include_paths=["inc"])])
    p.save(root / "p.forgem")
    return p


def test_project_index_follows_includes(proj):
    idx = ProjectIndex.for_project(proj)
    assert idx.refresh() == 2 and idx.refresh() == 0              # second pass: nothing changed
    main = proj.abspath("src/main.c")
    d = idx.definition("delay_ms", main)
    assert d.kind == "function" and d.file == main                  # body wins over the prototype
    assert idx.doc_for("delay_ms") == "Busy-wait for a number of milliseconds."
    assert idx.definition("LED_PIN").file.endswith("board.h")
    assert [s.name for s in idx.complete("MODE")][:3] == ["MODE_AF", "MODE_IN", "MODE_OUT"]  # exact case first
    assert [s.name for s in idx.complete("MODE")][3:] == ["mode"]
    assert [s.name for s in idx.complete("C", members=True)][:3] == ["CRH", "CRL", "callback"]
    os.utime(proj.abspath("inc/board.h"), (1, 1))
    assert idx.refresh() == 1                                      # only the changed file


def test_unsaved_text_is_indexed(proj):
    idx = ProjectIndex.for_project(proj)
    idx.refresh()
    idx.update_file(proj.abspath("src/main.c"), SOURCE + "\nvoid brand_new(void) { }\n")
    assert idx.definition("brand_new").kind == "function"


def test_resolve_include(proj, tmp_path):
    main = proj.abspath("src/main.c")
    inc = [proj.abspath("inc")]
    assert resolve_include("board.h", main, inc, []) == proj.abspath("inc/board.h")
    assert resolve_include("nope.h", main, inc, []) == ""
    (tmp_path / "sys").mkdir()
    (tmp_path / "sys" / "stdint.h").write_text("")
    assert resolve_include("stdint.h", main, inc, [str(tmp_path / "sys")], angle=True).endswith("stdint.h")


@pytest.mark.skipif(not shutil.which("arm-none-eabi-gcc"), reason="Arm GCC not installed")
def test_toolchain_include_dirs_and_stdint():
    dirs = toolchain_include_dirs(shutil.which("arm-none-eabi-gcc"))
    assert dirs and any(os.path.isfile(os.path.join(d, "stdint.h")) for d in dirs)


# ------------------------------------------------------------------- GUI
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _cursor_at(ed, text, offset=1):
    from PySide6.QtGui import QTextCursor
    doc = ed.document()
    for i in range(doc.blockCount()):
        b = doc.findBlockByNumber(i)
        if text in b.text():
            c = QTextCursor(b)
            c.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, b.text().index(text) + offset)
            ed.setTextCursor(c)
            return ed.cursorRect(c).center()
    raise AssertionError(text)


@pytest.fixture
def editor_env(app, proj):
    from forgem.ui.code_intel import CodeIntel
    from forgem.ui.editor import EditorTabs
    tabs = EditorTabs()
    intel = CodeIntel()
    intel.set_project(proj, "")
    intel.refresh_now()
    tabs.set_intel(intel)
    tabs.resize(900, 600)
    tabs.show()
    ed = tabs.open_file(proj.abspath("src/main.c"))
    yield tabs, ed, proj
    intel.shutdown()


def test_hover_texts(editor_env):
    tabs, ed, p = editor_env
    h = ed.hover_text(_cursor_at(ed, "delay_ms(BIT", 2))
    assert "void delay_ms(uint32_t ms)" in h and "Busy-wait" in h and "Ctrl+click" in h
    h = ed.hover_text(_cursor_at(ed, '"board.h"', 2))
    assert "#include board.h" in h and p.abspath("inc/board.h") in h
    h = ed.hover_text(_cursor_at(ed, "{1, 2, 3}", 1))
    assert "1 · 0x1 · 0b1" in h


def test_ctrl_click_target_and_f12_and_back(editor_env):
    tabs, ed, p = editor_env
    pos = _cursor_at(ed, '"board.h"', 2)
    t = ed.target_at(pos)
    assert t[0] == p.abspath("inc/board.h")
    assert ed.go_to_definition()                       # F12 on the #include line
    assert tabs.current_editor().path == p.abspath("inc/board.h")
    assert tabs.go_back()                              # Alt+Left
    assert tabs.current_editor().path == p.abspath("src/main.c")
    _cursor_at(ed, "BIT(3)", 1)
    assert ed.go_to_definition()
    cur = tabs.current_editor()
    assert cur.path.endswith("board.h") and cur.cursor_line_col()[0] == 6


def test_completion_popup_and_parameter_hint(editor_env, app):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent, QTextCursor
    tabs, ed, p = editor_env
    c = ed.textCursor()
    c.movePosition(QTextCursor.End)
    ed.setTextCursor(c)
    ed.insertPlainText("\nvoid f(void) { del")
    ed.show_completions()
    pop = ed._popup
    assert pop.isVisible() and pop.current()[0] == "delay_ms"
    ed.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    assert ed.textCursor().block().text().endswith("delay_ms()") and not pop.isVisible()
    assert ed._hint_open                                    # the parameter hint is shown
    ed.insertPlainText("); GPIO_Regs r; r.")
    ed.show_completions()
    assert [it[0] for it in pop.items][:4] == ["callback", "CRH", "CRL", "IDR"]   # members after '.'
    ed.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert not pop.isVisible()
    words = ed._document_words()
    assert "g_samples" in words


# ------------------------------------------------ install window / hover help
def test_install_dialog_progress_and_cancel(app, monkeypatch):
    from forgem.ui import install_dialog

    def fake_ok(progress=None, status=None):
        status("Downloading")
        for done in (0, 5_000_000, 10_000_000):
            progress(done, 10_000_000)
        status("Unpacking")
        return "/opt/fake/renode"

    def fake_cancelled(progress=None, status=None):
        status("Downloading")
        progress(1, 100)
        raise install_dialog.Cancelled()

    monkeypatch.setattr(install_dialog, "TOOLS", [
        ("renode", "Renode", "70 MB", "whole chip", fake_ok),
        ("qemu", "QEMU", "25 MB", "core", fake_cancelled)])
    monkeypatch.setattr(install_dialog, "detect", lambda: type("T", (), {"renode": "", "qemu": ""})())
    dlg = install_dialog.InstallDialog()
    assert dlg.start_btn.isEnabled() and dlg.rows["renode"]["check"].isChecked()
    done = []
    dlg.installed.connect(lambda: done.append(1))
    dlg.start()
    import time
    end = time.monotonic() + 10
    while not done and time.monotonic() < end:
        app.processEvents()
    assert done
    assert dlg.rows["renode"]["bar"].format() == "installed ✓" and "/opt/fake/renode" in dlg.rows["renode"]["state"].text()
    assert dlg.rows["qemu"]["bar"].format() == "cancelled"
    assert dlg.close_btn.isEnabled()


def test_every_action_and_panel_has_hover_help(app):
    from forgem.core.settings import Settings
    from forgem.ui import tips
    from forgem.ui.main_window import MainWindow
    w = MainWindow(Settings())
    for name in tips.ACTIONS:
        act = getattr(w, name)
        assert "<b>" in act.toolTip() and act.statusTip(), name
    assert "F7" in w.a_build.toolTip()                  # shortcut shown in the tooltip
    for key, dock in w.docks.items():
        assert dock.toolTip(), key
    assert w.start_page.search.minimumWidth() >= 260 and w.start_page.search.toolTip()
    w.close()


def test_dialog_fields_have_help(app, proj):
    from forgem.core.settings import Settings
    from forgem.ui.dialogs import NewProjectDialog, ProjectOptionsDialog, SettingsDialog
    for dlg in (NewProjectDialog(Settings()), ProjectOptionsDialog(proj), SettingsDialog(Settings())):
        from PySide6.QtWidgets import QFormLayout
        rows = helped = 0
        for form in dlg.findChildren(QFormLayout):
            for r in range(form.rowCount()):
                item = form.itemAt(r, QFormLayout.LabelRole)
                if item and item.widget() and item.widget().text():
                    rows += 1
                    helped += bool(item.widget().toolTip())
        assert rows and helped == rows, (type(dlg).__name__, helped, rows)


def test_project_tree_tooltips(app, proj):
    from forgem.ui.project_tree import ProjectTree
    t = ProjectTree()
    t.set_project(proj)
    root = t.tree.topLevelItem(0)
    assert "<b>p</b>" in root.toolTip(0)
    f = root.child(0).child(0)
    tip = f.toolTip(0)
    assert "main.c" in tip and "C source" in tip and "bytes" in tip and "lines" in tip and "Double-click" in tip
    assert symbols  # keep import used


LOCALS_SRC = '''#include "board.h"
static uint32_t helper(uint32_t ticks, GPIO_Regs *port)
{
    uint32_t start = g_ticks, count = 0;
    GPIO_Regs regs;
    for (int k = 0; k < 4; k++) {
        uint8_t inner = 3;
    }
    st'''


def test_locals_scope_and_types():
    from forgem.core.symbols import base_type, locals_at
    syms = {s.name: s for s in locals_at(LOCALS_SRC, len(LOCALS_SRC), "/x.c")}
    assert set(syms) == {"ticks", "port", "start", "count", "regs"}      # k and inner: their blocks closed
    assert syms["ticks"].kind == "param" and syms["count"].signature == "uint32_t count"
    assert syms["port"].scope == "helper" and syms["start"].line == 4
    assert base_type(syms["port"].signature, "port") == "GPIO_Regs"
    assert locals_at("int g; void f(void) { }", 5) == []                  # not inside a function


def test_locals_come_first_and_members_of_the_right_type(editor_env, app):
    from PySide6.QtGui import QTextCursor
    tabs, ed, p = editor_env
    ed.setPlainText(LOCALS_SRC.replace("    st", "    st"))
    c = ed.textCursor()
    c.movePosition(QTextCursor.End)
    ed.setTextCursor(c)
    ed.show_completions()
    names = [it[0] for it in ed._popup.items]
    assert names[0] == "start" and ed._popup.items[0][1] == "local"
    assert names.index("start") < names.index("static")                  # before keywords and globals
    ed.insertPlainText("art = port->")
    ed.show_completions()
    kinds = [(it[0], it[1]) for it in ed._popup.items[:4]]
    assert kinds == [("callback", "member"), ("CRH", "member"), ("CRL", "member"), ("IDR", "member")]
    # hover and F12 on a local
    ed.setPlainText(LOCALS_SRC.replace("    st", "    count = start;"))
    pos = _cursor_at(ed, "count = start", 9)
    assert "local variable" in ed.hover_text(pos) and "uint32_t start" in ed.hover_text(pos)
    got = []
    ed.definitionRequested.connect(lambda *a: got.append(a))
    assert ed.go_to_definition() and got[-1][1] == 4
    pos = _cursor_at(ed, "uint32_t ticks", 10)
    assert "parameter" in ed.hover_text(pos)
