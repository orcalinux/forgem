"""Tools › Session Records (ADR 0011, Phase 03 M3.5) on real project folders.

Records are written by :class:`~forgem.core.records.RecordStore` exactly as a recorded run
writes them, then damaged, truncated, interrupted, pinned and deleted through the real dialog.
Only the person's answers to confirmations are stubbed.  Slow-loader cases hold the worker with
a controlled delay and check that the event loop keeps ticking and older answers are dropped.
"""

from __future__ import annotations

import os
import threading
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox  # noqa: E402

from forgem.core import fsafe, records  # noqa: E402
from forgem.core.assertions import validate  # noqa: E402
from forgem.core.project import Project  # noqa: E402
from forgem.core.records import Caps, RecordStore  # noqa: E402
from forgem.core.templates import create_project  # noqa: E402
from forgem.core.workspace import load_recording_permissions  # noqa: E402
from forgem.ui import message, records_view  # noqa: E402
from forgem.ui.records_view import RecordingSettingsDialog, RecordsDialog  # noqa: E402

posix_only = pytest.mark.skipif(os.name == "nt", reason="recording is disabled on Windows (ADR 0011, fails closed)")
KiB = 1024
UART = b"boot\nhello\n"


@pytest.fixture(scope="module")
def app():
    from forgem.ui import themes
    application = QApplication.instance() or QApplication([])
    themes.apply_theme(application, "dark")
    return application


def spin(app, until, timeout=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while not until():
        if time.monotonic() > deadline:
            return False
        app.processEvents()
        time.sleep(0.005)
    return True


def project_at(tmp_path):
    return create_project(str(tmp_path / "p"), "uart", "STM32F103C8", with_release=False)


def record(project, uart=UART, artifact=64 * KiB, checks=None, finalize=True, outcome="ran-to-limit"):
    caps = Caps(artifact=artifact, record=1024 * KiB, project=8192 * KiB)
    with RecordStore(project.directory, create=True) as store:
        active = store.begin(caps, 1, {"target": project.targets[0].name})
        active.add_stream("usart1", "uart", "renode:stm32f103:usart1").append(uart, 1000)
        if not finalize:
            active.release()
            return active.record_id
        return active.finalize(outcome, checks=checks).record_id


def open_dialog(app, project, select=""):
    dialog = RecordsDialog(project.path, select=select)
    assert spin(app, lambda: dialog.overview is not None), "the listing never arrived"
    return dialog


def reviewed(app, dialog, record_id):
    assert spin(app, lambda: dialog.review is not None and dialog.review.info.record_id == record_id), \
        f"record {record_id} was never reopened"
    return dialog.review


def close(dialog):
    dialog.done(0)
    dialog.deleteLater()


def detail_text(dialog) -> str:
    tree = dialog.detail
    lines = []
    for index in range(tree.topLevelItemCount()):
        section = tree.topLevelItem(index)
        lines.append(section.text(0))
        lines += [f"{section.child(n).text(0)}: {section.child(n).text(1)}" for n in range(section.childCount())]
    return "\n".join(lines)


def chip_text(chip) -> str:
    return chip.label.text()


# ------------------------------------------------------------------ listing and reopening
@posix_only
def test_records_are_listed_and_reopened_with_an_offline_verdict(app, tmp_path):
    project = project_at(tmp_path)
    older = record(project, checks=validate([{"kind": "uart.contains", "text": "hello"}]))
    newer = record(project, checks=validate([{"kind": "uart.contains", "text": "absent"}]))
    dialog = open_dialog(app, project)
    try:
        ids = [dialog.list.topLevelItem(n).text(0) for n in range(dialog.list.topLevelItemCount())]
        assert ids == [newer, older], "newest first"
        assert not dialog.list_empty.isVisible()
        assert "2 records" in dialog.usage.text()
        review = reviewed(app, dialog, newer)
        assert review.evaluation.verdict == "fail" and review.integrity.ok
        assert dialog.verdict_chip.isVisibleTo(dialog) and "failed" in chip_text(dialog.verdict_chip).lower()
        assert dialog.state_chip.isVisibleTo(dialog), "Finalized is shown as its own state"
        assert dialog.complete_note.isVisibleTo(dialog), "complete is explained as not passed"
        assert "Reproduced: the offline results equal those recorded at finalization" in detail_text(dialog)
        dialog.list.setCurrentItem(dialog.list.topLevelItem(1))
        review = reviewed(app, dialog, older)
        assert review.evaluation.verdict == "pass"
        assert "passed" in chip_text(dialog.verdict_chip).lower()
        assert "Files intact" in chip_text(dialog.integrity_chip)
    finally:
        close(dialog)


def test_a_project_without_records_explains_how_to_record(app, tmp_path):
    project = project_at(tmp_path)
    dialog = open_dialog(app, project)
    try:
        assert dialog.list.topLevelItemCount() == 0
        assert dialog.list_empty.isVisibleTo(dialog)
        if not fsafe.platform_problem():
            assert "Recording off" in chip_text(dialog.recording_chip)
        assert not dialog.pin_button.isEnabled() and not dialog.delete_button.isEnabled()
        assert not os.path.exists(os.path.join(project.directory, ".forgem", "sessions")), "listing never writes"
    finally:
        close(dialog)


@posix_only
def test_a_changed_artifact_shows_an_integrity_failure_and_no_verdict(app, tmp_path):
    project = project_at(tmp_path)
    record_id = record(project, checks=validate([{"kind": "uart.contains", "text": "hello"}]))
    folder = os.path.join(project.directory, ".forgem", "sessions", record_id)
    data = next(name for name in os.listdir(folder) if name.endswith(".bin") and "index" not in name)
    with open(os.path.join(folder, data), "r+b") as handle:
        handle.write(b"X")
    dialog = open_dialog(app, project)
    try:
        review = reviewed(app, dialog, record_id)
        assert not review.integrity.ok and review.evaluation is None
        assert "Integrity failed" in chip_text(dialog.integrity_chip)
        assert "passed" not in chip_text(dialog.verdict_chip).lower(), "damaged evidence never passes"
        assert "the check FAILED" in detail_text(dialog)
    finally:
        close(dialog)


@posix_only
def test_a_truncated_record_is_never_shown_as_complete(app, tmp_path):
    project = project_at(tmp_path)
    from forgem.core import uartstore
    cap = len(UART) + len(uartstore.MAGIC) + uartstore.ENTRY.size
    record_id = record(project, uart=UART + b"x" * 64, artifact=cap)
    dialog = open_dialog(app, project)
    try:
        reviewed(app, dialog, record_id)
        assert "truncated" in dialog.list.topLevelItem(0).text(2)
        assert dialog.truncated_chip.isVisibleTo(dialog)
        assert "truncated, 64 byte(s) dropped" in detail_text(dialog)
    finally:
        close(dialog)


# ------------------------------------------------------------------------- actions
@posix_only
def test_an_interrupted_record_is_finalized_only_after_confirmation(app, tmp_path, monkeypatch):
    project = project_at(tmp_path)
    record_id = record(project, finalize=False)
    dialog = open_dialog(app, project)
    try:
        reviewed(app, dialog, record_id)
        assert "Interrupted" in chip_text(dialog.state_chip)
        assert dialog.finalize_button.isVisibleTo(dialog) and dialog.finalize_button.isEnabled()
        assert not dialog.complete_note.isVisibleTo(dialog)
        monkeypatch.setattr(message, "confirm", lambda *a, **k: False)
        dialog.finalize_button.click()
        with RecordStore(project.directory) as store:
            assert store.info(record_id).state == "interrupted", "declining changes nothing"
        monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
        dialog.finalize_button.click()
        assert spin(app, lambda: dialog.review is not None and dialog.review.info.state == "finalized")
        info = dialog.review.info
        assert info.run_outcome == "interrupted" and info.verdict == "not-evaluated"
        assert "passed" not in chip_text(dialog.verdict_chip).lower()
        assert not dialog.finalize_button.isVisibleTo(dialog)
        assert "nothing was deleted" in dialog.status.text()
    finally:
        close(dialog)


@posix_only
def test_pinned_records_cannot_be_deleted_and_delete_asks_first(app, tmp_path, monkeypatch):
    project = project_at(tmp_path)
    record_id = record(project)
    folder = os.path.join(project.directory, ".forgem", "sessions", record_id)
    dialog = open_dialog(app, project)
    try:
        reviewed(app, dialog, record_id)
        dialog.pin_button.click()
        assert spin(app, lambda: dialog.review is not None and dialog.review.info.pinned)
        assert dialog.pin_button.text() == "Unpin"
        assert not dialog.delete_button.isEnabled()
        assert "Unpin it first" in dialog.delete_button.toolTip()
        assert dialog.pinned_chip.isVisibleTo(dialog)
        dialog.delete_selected()
        assert os.path.isdir(folder), "a pinned record is never deleted"
        dialog.pin_button.click()
        assert spin(app, lambda: dialog.review is not None and not dialog.review.info.pinned)
        asked = []
        monkeypatch.setattr(message, "confirm", lambda *a, **k: asked.append(k) or False)
        dialog.delete_button.click()
        assert asked and asked[0].get("destructive") is True
        assert os.path.isdir(folder), "declining keeps the record"
        monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
        dialog.delete_button.click()
        assert spin(app, lambda: not os.path.exists(folder) and not dialog.actor.pending
                    and dialog.list.topLevelItemCount() == 0)
        assert dialog.list_empty.isVisibleTo(dialog)
    finally:
        close(dialog)


@posix_only
def test_files_forgem_did_not_create_survive_a_delete(app, tmp_path, monkeypatch):
    project = project_at(tmp_path)
    record_id = record(project)
    folder = os.path.join(project.directory, ".forgem", "sessions", record_id)
    with open(os.path.join(folder, "notes.txt"), "w") as handle:
        handle.write("mine")
    dialog = open_dialog(app, project)
    try:
        reviewed(app, dialog, record_id)
        monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
        dialog.delete_button.click()
        assert spin(app, lambda: "left in place" in dialog.status.text())
        assert os.listdir(folder) == ["notes.txt"]
    finally:
        close(dialog)


# -------------------------------------------------------------- recording settings
@posix_only
def test_turning_recording_on_needs_the_privacy_acknowledgement(app, tmp_path, monkeypatch):
    project = project_at(tmp_path)
    target = project.targets[0]
    target.record.trace = True
    project.save()
    with open(project.path, "rb") as handle:
        shared = handle.read()
    dialog = open_dialog(app, project)
    try:
        settings = RecordingSettingsDialog(dialog.overview, dialog)
        save = settings.buttons.button(QDialogButtonBox.Save)
        assert not settings.record.isChecked() and save.isEnabled()
        settings.record.setChecked(True)
        assert settings.ack.isVisibleTo(settings) and not save.isEnabled(), "consent comes first"
        settings.grants["trace"].setChecked(True)
        assert settings.disclosures_needed() == ["uart-local", "trace"]
        settings.ack.setChecked(True)
        assert save.isEnabled()
        chosen = settings.permissions()
        settings.deleteLater()

        def accept(self):
            self.record.setChecked(True)
            self.grants["trace"].setChecked(True)
            self.ack.setChecked(True)
            return QDialog.Accepted

        monkeypatch.setattr(RecordingSettingsDialog, "exec", accept)
        dialog.settings_button.click()
        assert spin(app, lambda: "Recording on" in chip_text(dialog.recording_chip))
        load = load_recording_permissions(Project.load(project.path))
        assert load.status == "loaded" and load.permissions.recording
        assert load.permissions.grants == ["trace"] == chosen.grants
        assert set(load.permissions.acknowledged) == {"uart-local", "trace"}
        assert "execution trace" in dialog.recording_text.text()
        with open(project.path, "rb") as handle:
            assert handle.read() == shared, "the permission stays on this computer, never in the project file"
    finally:
        close(dialog)


def test_recording_is_unavailable_where_it_cannot_be_kept_safely(app, tmp_path, monkeypatch):
    project = project_at(tmp_path)
    monkeypatch.setattr(fsafe, "platform_problem", lambda: fsafe.WINDOWS_PROBLEM)
    dialog = open_dialog(app, project)
    try:
        assert "unavailable" in chip_text(dialog.recording_chip).lower()
        assert fsafe.WINDOWS_PROBLEM in dialog.recording_text.text()
        settings = RecordingSettingsDialog(dialog.overview, dialog)
        assert not settings.record.isEnabled()
        assert not any(box.isEnabled() for box in settings.grants.values())
        assert not settings.buttons.button(QDialogButtonBox.Save).isEnabled()
        assert "cannot be turned on here" in settings.note.text()
        settings.deleteLater()
    finally:
        close(dialog)


# ------------------------------------------------------------ responsiveness and staleness
@posix_only
def test_a_slow_review_never_stalls_the_window_and_stale_answers_are_dropped(app, tmp_path, monkeypatch):
    project = project_at(tmp_path)
    first = record(project)
    second = record(project)
    gate = threading.Event()
    seen = []
    real = records_view.load_review

    def slow(request):
        seen.append(request[1])
        if request[1] == second:
            gate.wait(10)
        return real(request)

    monkeypatch.setattr(records_view, "load_review", slow)
    dialog = RecordsDialog(project.path)
    stamps: list[float] = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: stamps.append(time.perf_counter()))
    try:
        assert spin(app, lambda: dialog.overview is not None and seen == [second])
        timer.start()
        started = time.perf_counter()
        dialog.list.setCurrentItem(dialog.list.topLevelItem(1))
        while time.perf_counter() - started < 0.6:
            app.processEvents()
            time.sleep(0.005)
        timer.stop()
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        assert len(stamps) > 5 and max(gaps) < 0.25, f"the event loop stalled: worst gap {max(gaps):.3f} s"
        assert dialog.review is None, "nothing is shown until the selected record's answer arrives"
        assert "Checking files" in chip_text(dialog.integrity_chip)
        gate.set()
        review = reviewed(app, dialog, first)
        assert spin(app, lambda: not dialog.reviewer.pending)
        assert dialog.review is review and review.info.record_id == first, "the older answer was dropped"
        assert dialog.selected_id() == first
    finally:
        gate.set()
        close(dialog)


# ------------------------------------------------------------------ main window wiring
def test_the_main_window_registers_records_and_simulated_checks(app):
    from forgem.core.commands import cli_equivalent
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    settings.save = lambda: None
    window = MainWindow(settings)
    try:
        registry = window.action_registry
        identifiers = {command.identifier for command in registry.search("")}
        assert {"tools.records", "tools.check_sim"} <= identifiers
        assert cli_equivalent("tools.records") == "forgem records list PROJECT"
        assert cli_equivalent("tools.check_sim") == "forgem check PROJECT --simulate"
        assert not window.a_records.isEnabled() and not window.a_check_sim.isEnabled(), "no project, no records"
        assert window.records_dialog is None
    finally:
        window.editors.close_all = lambda: True
        window.intel.shutdown()
        window.close()
        window.deleteLater()


def test_a_refused_recording_offers_run_without_recording(app, monkeypatch):
    """Q2: when pinned records fill the budget the check does not run; the window offers a run without a record."""
    from forgem.core.checker import FAIL, ProjectReport, TargetReport
    from forgem.core.settings import Settings
    from forgem.ui.main_window import MainWindow
    settings = Settings()
    settings.save = lambda: None
    window = MainWindow(settings)
    try:
        refused = TargetReport("Debug", record_refused=True)
        refused.add("Session record", FAIL, "pinned records alone exceed this project's budget")
        report = ProjectReport("project", "forgem", targets=[refused])
        asked, runs = [], []

        def answer(choice):
            def ask(parent, kind, title, text="", detail="", buttons=(), **options):
                asked.append((title, text, [button.key for button in buttons], options.get("default")))
                return choice
            return ask

        monkeypatch.setattr(window, "check_project", lambda *args, **kw: runs.append((args, kw)))
        monkeypatch.setattr(message, "ask", answer("run"))
        window._after_simulated_check([report], None)
        title, text, keys, default = asked[-1]
        assert "refused" in title and "budget" in text
        assert keys == ["records", "cancel", "run"] and default == "run"
        assert runs == [((False,), {"simulate": True, "record": False})]

        monkeypatch.setattr(message, "ask", answer("cancel"))
        window._after_simulated_check([report], None)
        assert len(runs) == 1, "Cancel runs nothing"

        asked.clear()
        window._after_simulated_check([report], False)
        assert not asked, "a run already made without recording is never asked about"
    finally:
        window.editors.close_all = lambda: True
        window.intel.shutdown()
        window.close()
        window.deleteLater()
