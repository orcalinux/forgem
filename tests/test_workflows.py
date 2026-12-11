"""Start-page workflow launcher: readiness against the installed tools, and the cards that show it."""

import dataclasses
import os
import time

import pytest

from forgem.core import workflows


@dataclasses.dataclass(frozen=True)
class FakeToolchain:
    gcc: str = "/usr/bin/arm-none-eabi-gcc"
    gdb: str = "/usr/bin/gdb-multiarch"
    openocd: str = ""
    pyocd: str = ""
    renode: str = "/opt/renode/renode"
    qemu: str = ""


def by_id(tc):
    return {r.workflow.id: r for r in workflows.readiness(tc)}


def test_every_workflow_is_in_a_known_group_and_ids_are_unique():
    ids = [w.id for w in workflows.WORKFLOWS]
    assert len(ids) == len(set(ids))
    assert {w.group for w in workflows.WORKFLOWS} == set(workflows.GROUPS)
    for w in workflows.WORKFLOWS:
        for key in w.requires + tuple(k for k, _ in w.follow_up):
            assert key in workflows.TOOLS


def test_full_toolchain_blocks_nothing_and_needs_no_notes():
    r = by_id(FakeToolchain())
    assert all(x.ready for x in r.values())
    assert all(x.chip == "" for x in r.values())


def test_missing_gcc_blocks_check_and_notes_the_build_step_elsewhere():
    r = by_id(FakeToolchain(gcc=""))
    assert not r["check"].ready
    assert r["check"].chip == "Needs Arm GCC"
    assert r["new"].ready and r["new"].chip == "Building needs Arm GCC"
    assert r["import"].ready
    assert r["open"].chip == "" and r["docs"].chip == ""


def test_either_simulator_satisfies_the_freertos_example():
    assert by_id(FakeToolchain(renode="", qemu="/usr/bin/qemu-system-arm"))["freertos"].chip == ""
    r = by_id(FakeToolchain(renode="", qemu=""))["freertos"]
    assert r.ready and r.chip == "Running it needs a simulator"


def test_probe_counts_openocd_or_pyocd():
    assert not workflows.present(FakeToolchain(), "probe")
    assert workflows.present(FakeToolchain(openocd="/usr/bin/openocd"), "probe")
    assert workflows.present(FakeToolchain(pyocd="/usr/bin/pyocd"), "probe")


def test_environment_reports_paths_or_why_a_tool_matters():
    rows = {row.key: row for row in workflows.environment(FakeToolchain())}
    assert list(rows) == list(workflows.ENVIRONMENT)
    assert rows["gcc"].found and rows["gcc"].detail == "/usr/bin/arm-none-eabi-gcc"
    assert not rows["qemu"].found and rows["qemu"].detail == workflows.TOOLS["qemu"][1]


def test_workflows_module_does_not_import_qt():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(workflows))
    names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    names += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not any(name.startswith("PySide6") or name.startswith("forgem.ui") for name in names)


# ----------------------------------------------------------------- the start page
qt = pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def window(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from forgem.core.settings import Settings
    from forgem.ui import themes
    from forgem.ui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    themes.apply_theme(app, "dark")
    settings = Settings()
    monkeypatch.setattr(settings, "save", lambda: None)
    win = MainWindow(settings)
    deadline = time.monotonic() + 15
    while not win.tools_known and time.monotonic() < deadline:     # tools are found off the GUI thread
        app.processEvents()
        time.sleep(0.005)
    assert win.tools_known
    yield win
    win.close()
    win.deleteLater()
    for _ in range(10):
        app.processEvents()


def test_every_workflow_icon_has_a_painter():
    from forgem.ui import icons
    for w in workflows.WORKFLOWS:
        assert w.icon in icons._PAINTERS, w.id


def test_start_page_has_a_card_per_workflow(window):
    cards = window.start_page.workflow_cards
    assert list(cards) == [w.id for w in workflows.WORKFLOWS]


def test_blocked_card_shows_its_note_and_opens_the_tool_manager(window, monkeypatch):
    page = window.start_page
    calls = []
    monkeypatch.setitem(page._slots, "tools", lambda: calls.append("tools"))
    monkeypatch.setitem(page._slots, "check", lambda: calls.append("check"))
    monkeypatch.setitem(page._slots, "new", lambda: calls.append("new"))
    window.tc = dataclasses.replace(window.tc, gcc="")
    page.apply_readiness()
    check = page.workflow_cards["check"]
    assert check.property("blocked") is True
    assert check.note.text() == "Needs Arm GCC" and not check.note.isHidden()
    assert "Tool Manager" in check.toolTip()
    assert check.accessibleDescription() == "Needs Arm GCC"
    page._launch("check")
    page._launch("new")
    assert calls == ["tools", "new"]
    assert page.workflow_cards["new"].property("blocked") is False
    assert page.workflow_cards["new"].note.text() == "Building needs Arm GCC"


def test_ready_card_hides_its_note(window):
    page = window.start_page
    window.tc = dataclasses.replace(window.tc, gcc="/usr/bin/arm-none-eabi-gcc")
    page.apply_readiness()
    check = page.workflow_cards["check"]
    assert check.property("blocked") is False
    assert check.note.isHidden()
    assert check.toolTip() == check.base_tip


@pytest.mark.parametrize("width", [1000, 1400])
def test_workflow_groups_share_their_columns(window, width):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication
    window.resize(width, 900)
    window.show()
    for _ in range(20):
        QApplication.processEvents()
    page = window.start_page
    columns: dict[int, set[tuple[int, int]]] = {0: set(), 1: set()}
    for group in workflows.GROUPS:
        for i, wf in enumerate(w for w in workflows.WORKFLOWS if w.group == group):
            card = page.workflow_cards[wf.id]
            columns[i % 2].add((card.mapTo(page, QPoint(0, 0)).x(), card.width()))
    assert len(columns[0]) == 1 and len(columns[1]) == 1, columns
