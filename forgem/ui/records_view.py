"""Tools › Session Records: reopen, check and manage a project's session records (ADR 0011).

The view shares :mod:`forgem.core.recorder`'s review functions with ``forgem records``, so both
report the same states, integrity problems and offline verdicts.  Everything that touches the
project folder (listing, hashing artifacts, evaluating assertions, pinning, deleting and saving
this computer's recording settings) runs on :class:`~forgem.ui.health_model.LatestLoad`
workers.  A large record or a slow disk never stalls the window, and an answer for an older
selection or listing is dropped.

A finalized record is *complete*; whether the run *passed* is the assertion verdict, shown
separately.  Missing evidence is ``skip``, never ``pass``.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton,
                               QSplitter, QTreeWidgetItem, QVBoxLayout, QWidget)

from forgem.core import records
from forgem.core.workspace import DISCLOSURES, RecordingPermissions
from forgem.ui import message
from forgem.ui.design import SPACE
from forgem.ui.health_model import LatestLoad
from forgem.ui.icons import icon
from forgem.ui.widgets import (SECTION_ROLE, EmptyState, SectionRowDelegate, StatusChip, WrapLabel, flat_tree,
                              set_state, style_button_box)

#: the sensitive categories a person can allow here, in display order, with what each keeps
CATEGORIES = (
    ("gdb-values", "GDB values", "the values of the target's listed GDB expressions at each stop"),
    ("trace", "Execution trace", "every executed instruction's address and opcode (Renode)"),
    ("peripheral-logs", "Peripheral access logs", "reads and writes of the named peripherals (Renode)"),
    ("semihosting", "Semihosting output", "what the firmware prints through semihosting (QEMU)"),
)
PRIVACY = ("A record can hold anything your firmware handles: UART output and the captures allowed "
           "above can contain keys, serial numbers, sensor readings or customer data. Records stay in "
           "this project folder on this computer. ForgeM never uploads them, and Git ignores them "
           "unless you add one yourself.")
COMPLETE_NOTE = ("Finalized means ForgeM completed the record. Whether the run passed is the "
                 "assertion verdict, which is evaluated again from the saved files.")

STATE_CHIPS = {"finalized": ("available", "Finalized"), "active": ("busy", "Recording now"),
               "interrupted": ("warning", "Interrupted"), "invalid": ("failed", "Invalid manifest"),
               "newer": ("unsupported", "Newer format")}
VERDICT_CHIPS = {"pass": ("succeeded", "Assertions passed"), "fail": ("failed", "Assertions failed"),
                 "skip": ("unavailable", "Assertions skipped"), "not-evaluated": ("missing", "Not evaluated")}
OUTCOME_TEXT = {"ran-to-limit": "Ran to its time limit", "engine-exited": "Engine exited",
                "engine-crashed": "Engine crashed", "start-failed": "Engine failed to start",
                "timed-out": "Timed out", "stopped-by-user": "Stopped by you",
                "capture-limit": "Stopped at the capture limit", "interrupted": "Interrupted"}
STATUS_ICONS = {"pass": "ok", "fail": "error", "skip": "minus", "ok": "ok", "problem": "error",
                "note": "info", "warning": "warning", "": ""}


def human_size(count: int) -> str:
    size = float(count)
    for unit in ("bytes", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{int(size)} bytes" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{count} bytes"


# ------------------------------------------------------------ worker functions (no widgets)
def _load_project(path: str):
    from forgem.core.project import Project
    return Project.load(path)


def load_overview(project_path: str):
    from forgem.core import recorder
    return recorder.records_overview(_load_project(project_path))


def load_review(request: tuple[str, str]):
    from forgem.core import recorder
    project_path, record_id = request
    return record_id, recorder.review_record(_load_project(project_path), record_id)


def run_action(request: tuple[str, str, str, object]):
    """``(project, action, record id, payload)`` -> ``(action, record id, message)``.  Raises on failure."""
    from forgem.core import workspace
    project_path, action, record_id, payload = request
    project = _load_project(project_path)
    if action == "settings":
        permissions, rebind = payload
        workspace.save_recording_permissions(project, permissions, rebind=rebind)
        return action, record_id, "Recording settings saved on this computer"
    with records.RecordStore(project.directory) as store:
        if action in ("pin", "unpin"):
            store.set_pinned(record_id, action == "pin")
            return action, record_id, f"Record {record_id} {action}ned"
        if action == "finalize":
            store.recover(record_id)
            return action, record_id, f"Record {record_id} finalized as interrupted; nothing was deleted"
        if action == "delete":
            left = store.delete(record_id)
            if left:
                return action, record_id, (f"ForgeM's files of {record_id} were deleted; files it did not "
                                           "create were left in place: " + ", ".join(left))
            return action, record_id, f"Record {record_id} deleted"
    raise ValueError(f"unknown action {action!r}")


# ------------------------------------------------------------------- presentation
@dataclass
class Row:
    label: str
    value: str
    #: an icon key of STATUS_ICONS ("" for none)
    status: str = ""


def recording_summary(overview) -> tuple[str, str, str]:
    """(chip kind, chip text, explanation) for this computer's recording switch."""
    load = overview.permissions
    if overview.unavailable:
        return "unavailable", "Recording unavailable", overview.unavailable
    if overview.gitignore_conflict:
        return "warning", "Recording blocked", (".forgem/sessions/.gitignore is not ForgeM's, so nothing is "
                                                 "recorded until it is removed or restored.")
    if load.status in ("invalid", "newer"):
        return "warning", "Settings ignored", load.reason
    if load.status == "loaded" and load.permissions.recording:
        allowed = [name for key, name, _ in CATEGORIES if key in load.permissions.grants]
        text = "Simulated runs of this project are recorded on this computer: UART output"
        text += (", plus " + ", ".join(a.lower() for a in allowed) + " when a target asks.") if allowed else "."
        if overview.pinned_full:
            return "warning", "Budget full", (text + " Pinned records fill the project budget, so recorded runs "
                                              "are refused until you unpin or delete some.")
        return "running", "Recording on", text
    why = load.reason if load.status == "unbound" else "Nothing is recorded until you turn recording on here."
    return "stopped", "Recording off", why


def usage_text(overview) -> str:
    count = len(overview.records)
    pinned = sum(1 for info in overview.records if info.pinned)
    text = (f"{human_size(overview.used_bytes)} of {human_size(overview.caps.project)} used · "
            f"{count} record{'s' if count != 1 else ''}")
    return text + (f" · {pinned} pinned" if pinned else "")


def list_columns(info: records.RecordInfo) -> list[str]:
    state = STATE_CHIPS.get(info.state, ("", info.state))[1]
    if info.pinned:
        state += " · pinned"
    run = OUTCOME_TEXT.get(info.run_outcome, info.run_outcome) if info.run_outcome else "—"
    if info.state == "finalized" and info.truncated:
        run += " · truncated"
    return [info.record_id, state, run, human_size(info.size)]


def detail_sections(review) -> list[tuple[str, list[Row]]]:
    """The facts ``forgem records check`` prints, as sections of label/value rows."""
    info = review.info
    manifest = info.manifest or {}
    sections: list[tuple[str, list[Row]]] = []
    rows = [Row("Record", info.record_id), Row("State", STATE_CHIPS.get(info.state, ("", info.state))[1])]
    if manifest:
        engine = manifest.get("engine") or {}
        rows.append(Row("Target", str(manifest.get("target") or "not recorded")))
        rows.append(Row("Engine", f"{engine.get('kind') or 'not recorded'} {engine.get('version') or ''}".strip()))
        rows.append(Row("Created (UTC)", str(manifest.get("created_utc") or "not recorded")))
        finalization = manifest.get("finalization") or {}
        if finalization:
            rows.append(Row("Finalized by", f"{finalization.get('by')} at {finalization.get('utc')}"))
        if info.run_outcome:
            crashed = info.run_outcome in ("engine-crashed", "start-failed")
            rows.append(Row("Run outcome", OUTCOME_TEXT.get(info.run_outcome, info.run_outcome),
                            "fail" if crashed else ""))
        engine_exit = manifest.get("engine_exit")
        if isinstance(engine_exit, dict):
            if type(engine_exit.get("signal")) is int:
                rows.append(Row("Engine exit", f"ended by signal {engine_exit['signal']}"))
            elif type(engine_exit.get("code")) is int:
                rows.append(Row("Engine exit", f"exit code {engine_exit['code']}"))
        rows.append(Row("Pinned", "yes: retention never deletes it" if info.pinned else "no"))
    for problem in info.problems:
        rows.append(Row("Problem", problem, "problem"))
    sections.append(("Record", rows))
    if manifest:
        effective = manifest.get("effective") or {}
        captured = [name for name, on in effective.items() if on]
        rows = [Row("Captured", ", ".join(captured) or "nothing")]
        for category, reason in sorted((manifest.get("capture_reasons") or {}).items()):
            rows.append(Row("Not captured", f"{category} ({reason})"))
        for artifact in manifest.get("artifacts", []):
            dropped = artifact.get("dropped_bytes")
            complete = bool(artifact.get("complete"))
            state = "complete" if complete else (f"truncated, {dropped} byte(s) dropped" if dropped
                                                 else "incomplete")
            rows.append(Row(str(artifact.get("id")),
                            f"{artifact.get('kind')} · clock {artifact.get('clock')} · "
                            f"{artifact.get('stored_bytes', 0)} byte(s) stored · {state}",
                            "" if complete else "warning"))
        sections.append(("Evidence", rows))
    rows = []
    evaluation = review.evaluation
    if evaluation is None:
        rows.append(Row("Verdict", review.why or "not evaluated"))
    elif not evaluation.results:
        rows.append(Row("Verdict", "not evaluated: no assertions are defined for this record's target"))
    else:
        source = ("definitions stored in the record" if evaluation.source == "record"
                  else "the target's current definitions (the record stores none)")
        rows.append(Row("Verdict", f"{evaluation.verdict}, evaluated offline from the saved files using {source}",
                        evaluation.verdict if evaluation.verdict in ("pass", "fail", "skip") else ""))
        for result in evaluation.results:
            rows.append(Row(str(result.get("label", "?")), f"{result.get('status')}: {result.get('detail', '')}",
                            result.get("status", "")))
        if evaluation.reproduced is True:
            rows.append(Row("Reproduced", "the offline results equal those recorded at finalization", "ok"))
        elif evaluation.reproduced is False:
            rows.append(Row("Reproduced", "MISMATCH: the offline results differ from those recorded at "
                                          "finalization", "problem"))
    sections.append(("Assertions", rows))
    integrity = review.integrity
    if integrity is not None:
        rows = [Row("Files", "every file matches the manifest" if integrity.ok else "the check FAILED",
                    "ok" if integrity.ok else "problem")]
        rows += [Row("Problem", problem, "problem") for problem in integrity.problems]
        rows += [Row("Note", note, "note") for note in integrity.notes]
        sections.append(("Integrity", rows))
    tail = manifest.get("engine_log_tail")
    if info.state == "finalized" and isinstance(tail, dict) and tail.get("lines"):
        sections.append((f"Engine's last {len(tail['lines'])} lines (redacted)",
                         [Row(str(number), line) for number, line in enumerate(tail["lines"], 1)]))
    return sections


def _fill(tree, sections) -> None:
    tree.clear()
    for title, rows in sections:
        section = QTreeWidgetItem([title, ""])
        font = section.font(0)
        font.setBold(True)
        section.setFont(0, font)
        section.setData(0, SECTION_ROLE, True)
        section.setFlags(Qt.ItemIsEnabled)
        tree.addTopLevelItem(section)
        section.setFirstColumnSpanned(True)
        for row in rows:
            item = QTreeWidgetItem([row.label, row.value])
            item.setToolTip(0, row.label)
            item.setToolTip(1, row.value)
            if STATUS_ICONS.get(row.status):
                item.setIcon(1, icon(STATUS_ICONS[row.status]))
            section.addChild(item)
        section.setExpanded(True)


# ------------------------------------------------------------- recording settings
class RecordingSettingsDialog(QDialog):
    """This computer's recording switch and sensitive-capture grants for one project.

    Turning on anything not yet acknowledged needs the privacy checkbox, which is recorded
    in ``local.json`` as acknowledged.  The shared project file never grants anything."""

    def __init__(self, overview, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Recording Settings")
        load = overview.permissions
        current = load.permissions if load.status == "loaded" else RecordingPermissions()
        self.current = current
        self.rebind = load.status == "unbound"
        editable = not overview.unavailable and load.status not in ("invalid", "newer")
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACE["md"])
        intro = WrapLabel("These settings apply on this computer only. They are kept in "
                          ".forgem/sessions/local.json, which Git ignores. A project file can ask "
                          "for captures; it never allows them.")
        intro.setProperty("role", "secondary")
        layout.addWidget(intro)
        self.record = QCheckBox("Record simulated runs of this project")
        self.record.setChecked(current.recording)
        layout.addWidget(self.record)
        heading = QLabel("Also allow, when a target asks for it")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)
        self.grants: dict[str, QCheckBox] = {}
        asked_by: dict[str, list[str]] = {}
        for target, categories in overview.requests.items():
            for category in categories:
                asked_by.setdefault(category, []).append(target)
        for key, name, what in CATEGORIES:
            box = QCheckBox(name)
            box.setChecked(key in current.grants)
            box.setToolTip(f"{name}: {what}")
            box.setAccessibleDescription(what)
            targets = asked_by.get(key)
            hint = WrapLabel(what[:1].upper() + what[1:] + ". "
                             + (f"Asked for by: {', '.join(targets)}." if targets else "No target asks for it."))
            hint.setProperty("role", "muted")
            hint.setContentsMargins(SPACE["xxl"], 0, 0, 0)
            layout.addWidget(box)
            layout.addWidget(hint)
            self.grants[key] = box
        privacy = WrapLabel(PRIVACY)
        privacy.setProperty("role", "secondary")
        layout.addWidget(privacy)
        self.ack = QCheckBox("I understand that records can contain sensitive data")
        layout.addWidget(self.ack)
        caps = overview.caps
        limits = WrapLabel(f"Limits: {human_size(caps.artifact)} per artifact · {human_size(caps.record)} per record "
                           f"· {human_size(caps.project)} per project · {caps.unpinned} unpinned records kept")
        limits.setProperty("role", "muted")
        layout.addWidget(limits)
        self.note = WrapLabel("")
        self.note.setProperty("role", "secondary")
        if overview.unavailable:
            self.note.setText(f"Recording cannot be turned on here: {overview.unavailable}")
        elif load.status in ("invalid", "newer"):
            self.note.setText(f"{load.reason}. Move the file away to change these settings in ForgeM.")
        elif self.rebind:
            self.note.setText("The saved settings were made for another copy of this project or another user. "
                              "Saving makes these settings this copy's own.")
        self.note.setVisible(bool(self.note.text()))
        layout.addWidget(self.note)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        style_button_box(self.buttons)
        layout.addWidget(self.buttons)
        for box in (self.record, *self.grants.values()):
            box.setEnabled(editable)
            box.toggled.connect(self._sync)
        self.ack.toggled.connect(self._sync)
        self._editable = editable
        self._sync()

    def disclosures_needed(self) -> list[str]:
        """Notices the new choice would rely on that were never acknowledged here."""
        if not self.record.isChecked():
            return []
        wanted = ["uart-local", *[key for key, box in self.grants.items() if box.isChecked()]]
        return [key for key in wanted if key in DISCLOSURES and key not in self.current.acknowledged]

    def _sync(self) -> None:
        needed = bool(self.disclosures_needed())
        self.ack.setVisible(needed)
        self.ack.setEnabled(self._editable)
        self.buttons.button(QDialogButtonBox.Save).setEnabled(self._editable and (not needed or self.ack.isChecked()))

    def permissions(self) -> RecordingPermissions:
        acknowledged = set(self.current.acknowledged) | set(self.disclosures_needed())
        return RecordingPermissions(self.record.isChecked(),
                                    [key for key, box in self.grants.items() if box.isChecked()],
                                    dict(self.current.caps), sorted(acknowledged), dict(self.current.extra))


# --------------------------------------------------------------------- the view
class RecordsDialog(QDialog):
    """Lists the open project's records; reopens the selected one with its integrity and verdict."""

    #: emitted after a listing arrives (tests and the main window wait on it)
    listed = Signal()
    #: emitted after the selected record's review arrives
    reviewed = Signal()

    def __init__(self, project_path: str, parent=None, select: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Session Records")
        self.resize(1180, 640)
        self.project_path = project_path
        self.overview = None
        self.review = None
        self._select = select
        self._busy = ""
        self.lister = LatestLoad(self, load_overview, "forgem-records-list")
        self.lister.found.connect(self._listed)
        self.lister.failed.connect(self._list_failed)
        self.reviewer = LatestLoad(self, load_review, "forgem-record-review")
        self.reviewer.found.connect(self._reviewed)
        self.reviewer.failed.connect(self._review_failed)
        self.actor = LatestLoad(self, run_action, "forgem-record-action")
        self.actor.found.connect(self._acted)
        self.actor.failed.connect(self._action_failed)

        layout = QVBoxLayout(self)
        layout.setSpacing(SPACE["md"])
        top = QHBoxLayout()
        top.setSpacing(SPACE["md"])
        self.recording_chip = StatusChip("busy", "Reading…")
        self.recording_text = WrapLabel("")
        self.recording_text.setProperty("role", "secondary")
        self.settings_button = QPushButton("Recording Settings…")
        self.settings_button.setToolTip("Turn recording on or off for this project on this computer, and choose "
                                        "which sensitive captures are allowed")
        self.settings_button.clicked.connect(self.edit_settings)
        top.addWidget(self.recording_chip, 0, Qt.AlignTop)
        top.addWidget(self.recording_text, 1)
        top.addWidget(self.settings_button, 0, Qt.AlignTop)
        layout.addLayout(top)
        self.usage = QLabel("")
        self.usage.setProperty("role", "muted")
        layout.addWidget(self.usage)

        split = self.split = QSplitter(Qt.Horizontal)
        self._fitted = False
        self.list = flat_tree(["Record", "State", "Run", "Size"])
        self.list.setRootIsDecorated(False)
        self.list.setAccessibleName("Session records")
        self.list.currentItemChanged.connect(lambda *_: self._selection_changed())
        self.list_empty = EmptyState(self.list, "Reading records…")
        self.list_empty.actionTriggered.connect(self.edit_settings)
        split.addWidget(self.list)

        detail = QWidget()
        side = QVBoxLayout(detail)
        side.setContentsMargins(SPACE["md"], 0, 0, 0)
        side.setSpacing(SPACE["sm"])
        chips = QHBoxLayout()
        chips.setSpacing(SPACE["sm"])
        self.state_chip = StatusChip("available", "Finalized")
        self.outcome_chip = StatusChip("failed", "Engine crashed")
        self.verdict_chip = StatusChip("missing", "Not evaluated")
        self.integrity_chip = StatusChip("busy", "Checking files…")
        self.truncated_chip = StatusChip("warning", "Truncated")
        self.pinned_chip = StatusChip("available", "Pinned")
        for chip in (self.state_chip, self.outcome_chip, self.verdict_chip, self.integrity_chip,
                     self.truncated_chip, self.pinned_chip):
            chips.addWidget(chip)
        chips.addStretch(1)
        side.addLayout(chips)
        self.complete_note = WrapLabel(COMPLETE_NOTE)
        self.complete_note.setProperty("role", "muted")
        side.addWidget(self.complete_note)
        self.detail = flat_tree(["Item", "Value"])
        self.detail.setAccessibleName("Selected record")
        self.detail.setItemDelegate(SectionRowDelegate(self.detail))
        self.detail_empty = EmptyState(self.detail, "No record selected",
                                       "Select a record to reopen it, check its files and evaluate its "
                                       "assertions again from the saved evidence.")
        side.addWidget(self.detail, 1)
        actions = QHBoxLayout()
        actions.setSpacing(SPACE["sm"])
        self.check_button = QPushButton("Check Again")
        self.check_button.setToolTip("Hash every file again and evaluate the assertions from the saved evidence")
        self.check_button.clicked.connect(self.check_selected)
        self.pin_button = QPushButton("Pin")
        self.pin_button.clicked.connect(self.toggle_pin)
        self.finalize_button = QPushButton("Finalize…")
        self.finalize_button.setToolTip("Close an interrupted record so it can be kept or deleted. Its bytes are "
                                        "kept, every artifact is marked incomplete and its verdict stays "
                                        "not-evaluated")
        self.finalize_button.clicked.connect(self.finalize_selected)
        self.delete_button = QPushButton("Delete…")
        set_state(self.delete_button, "variant", "danger")
        self.delete_button.clicked.connect(self.delete_selected)
        for button in (self.check_button, self.pin_button, self.finalize_button):
            actions.addWidget(button)
        actions.addStretch(1)
        actions.addWidget(self.delete_button)
        side.addLayout(actions)
        split.addWidget(detail)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 6)
        layout.addWidget(split, 1)

        self.status = QLabel("")
        self.status.setProperty("role", "secondary")
        self.status.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        style_button_box(buttons)
        bottom = QHBoxLayout()
        bottom.addWidget(self.status, 1)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)
        self._show_review(None)
        self.refresh()

    # ------------------------------------------------------------ loading
    def refresh(self) -> None:
        self.list_empty.set_message("Reading records…")
        self.list_empty.setVisible(self.list.topLevelItemCount() == 0)
        self.lister.request(self.project_path)

    def _listed(self, overview) -> None:
        self.overview = overview
        kind, chip, text = recording_summary(overview)
        self.recording_chip.set_status(kind, chip)
        self.recording_text.setText(text)
        self.usage.setText(usage_text(overview))
        self.usage.setVisible(not overview.unavailable or bool(overview.records))
        self.settings_button.setEnabled(not self._busy)
        wanted = self._select or self.selected_id()
        self._select = ""
        self.list.blockSignals(True)
        self.list.clear()
        current = None
        for info in sorted(overview.records, key=lambda r: r.record_id, reverse=True):
            item = QTreeWidgetItem(list_columns(info))
            item.setData(0, Qt.UserRole, info.record_id)
            for column in range(4):
                item.setToolTip(column, records.describe(info))
            if info.state in ("invalid", "interrupted"):
                item.setIcon(1, icon("warning" if info.state == "interrupted" else "error"))
            self.list.addTopLevelItem(item)
            if info.record_id == wanted:
                current = item
        self.list.blockSignals(False)
        for column in range(self.list.columnCount()):
            self.list.resizeColumnToContents(column)
        self._fit_list()
        if not overview.records:
            if overview.unavailable:
                self.list_empty.set_message("No session records", overview.unavailable)
            else:
                on = overview.permissions.status == "loaded" and overview.permissions.permissions.recording
                self.list_empty.set_message(
                    "No session records yet",
                    "Run Tools › Check Project in Simulator to record a run." if on else
                    "Turn recording on, then run Tools › Check Project in Simulator, or use "
                    "'forgem simulate PROJECT --record'.", "" if on else "Recording Settings…")
        self.list_empty.setVisible(not overview.records)
        if current is None and self.list.topLevelItemCount():
            current = self.list.topLevelItem(0)
        if current is not None:
            self.list.setCurrentItem(current)
        self._selection_changed()
        self.listed.emit()

    def _fit_list(self) -> None:
        """Give the list its content width once (at most three fifths); a dragged splitter is kept."""
        total = sum(self.split.sizes())
        if self._fitted or not total or not self.list.topLevelItemCount():
            return
        self._fitted = True
        want = (sum(self.list.columnWidth(c) for c in range(self.list.columnCount()))
                + 2 * self.list.frameWidth() + self.list.verticalScrollBar().sizeHint().width())
        left = min(want, total * 3 // 5)
        self.split.setSizes([left, total - left])

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        self._fit_list()

    def _list_failed(self, error) -> None:
        self.recording_chip.set_status("failed", "Cannot read")
        self.recording_text.setText(f"The project or its records cannot be read: {error}")
        self.list_empty.set_message("Records cannot be read", str(error))
        self.list_empty.setVisible(True)
        self.listed.emit()

    def selected_id(self) -> str:
        item = self.list.currentItem()
        return item.data(0, Qt.UserRole) if item is not None else ""

    def selected_info(self):
        record_id = self.selected_id()
        if not record_id or self.overview is None:
            return None
        return next((info for info in self.overview.records if info.record_id == record_id), None)

    def _selection_changed(self) -> None:
        record_id = self.selected_id()
        if self.review is not None and self.review.info.record_id == record_id:
            self._sync_actions()
            return
        self.review = None
        self._show_review(None)
        if record_id:
            self.check_selected()

    def check_selected(self) -> None:
        record_id = self.selected_id()
        if not record_id:
            return
        self.integrity_chip.set_status("busy", "Checking files…")
        self.integrity_chip.setVisible(True)
        self.detail_empty.set_message("Reopening record…", "Hashing its files and evaluating its assertions "
                                                           "from the saved evidence.")
        self.detail_empty.setVisible(self.review is None)
        self.reviewer.request((self.project_path, record_id))
        self._sync_actions()

    def _reviewed(self, answer) -> None:
        record_id, review = answer
        if record_id != self.selected_id():
            return
        self.review = review
        self._show_review(review)
        self.reviewed.emit()

    def _review_failed(self, error) -> None:
        self.review = None
        self._show_review(None)
        self.detail_empty.set_message("This record cannot be reopened", str(error))
        self.detail_empty.setVisible(True)
        self.reviewed.emit()

    def _show_review(self, review) -> None:
        chips = (self.state_chip, self.outcome_chip, self.verdict_chip, self.integrity_chip, self.truncated_chip,
                 self.pinned_chip)
        if review is None:
            for chip in chips:
                chip.setVisible(False)
            self.complete_note.setVisible(False)
            self.detail.clear()
            self.detail_empty.set_message("No record selected" if not self.selected_id() else "Reopening record…",
                                          "Select a record to reopen it, check its files and evaluate its "
                                          "assertions again from the saved evidence." if not self.selected_id()
                                          else "Hashing its files and evaluating its assertions from the saved "
                                               "evidence.")
            self.detail_empty.setVisible(True)
            self._sync_actions()
            return
        info = review.info
        kind, text = STATE_CHIPS.get(info.state, ("unavailable", info.state))
        self.state_chip.set_status(kind, text)
        self.state_chip.setVisible(True)
        crashed = info.run_outcome in ("engine-crashed", "start-failed")
        self.outcome_chip.set_status("failed", OUTCOME_TEXT.get(info.run_outcome, info.run_outcome))
        self.outcome_chip.setVisible(crashed)
        if review.evaluation is not None and review.evaluation.results:
            verdict = review.evaluation.verdict
        else:
            verdict = "not-evaluated"
        if review.evaluation is not None and review.evaluation.reproduced is False:
            self.verdict_chip.set_status("failed", "Verdict mismatch")
        else:
            self.verdict_chip.set_status(*VERDICT_CHIPS.get(verdict, ("missing", verdict)))
        self.verdict_chip.setVisible(info.state == "finalized")
        if review.integrity is not None:
            self.integrity_chip.set_status("succeeded" if review.integrity.ok else "failed",
                                           "Files intact" if review.integrity.ok else "Integrity failed")
        self.integrity_chip.setVisible(review.integrity is not None)
        self.truncated_chip.setVisible(info.state == "finalized" and info.truncated)
        self.pinned_chip.setVisible(info.pinned)
        self.complete_note.setVisible(info.state == "finalized")
        _fill(self.detail, detail_sections(review))
        self.detail_empty.setVisible(False)
        self._sync_actions()

    def _sync_actions(self) -> None:
        info = self.selected_info()
        idle = not self._busy and not (self.overview is not None and self.overview.unavailable)
        state = info.state if info is not None else ""
        self.check_button.setEnabled(idle and state in ("finalized", "interrupted", "invalid", "newer"))
        self.pin_button.setText("Unpin" if info is not None and info.pinned else "Pin")
        self.pin_button.setToolTip("Allow retention to delete it again" if info is not None and info.pinned
                                   else "Protect this record from automatic retention")
        self.pin_button.setEnabled(idle and state in ("finalized", "interrupted"))
        self.finalize_button.setVisible(state == "interrupted")
        self.finalize_button.setEnabled(idle and state == "interrupted")
        deletable = idle and state in ("finalized", "interrupted") and not (info is not None and info.pinned)
        self.delete_button.setEnabled(deletable)
        self.delete_button.setToolTip("Unpin it first: pinned records are never deleted" if info is not None
                                      and info.pinned else "Delete this record's files from the project")
        self.settings_button.setEnabled(not self._busy and self.overview is not None)

    # ------------------------------------------------------------ actions
    def _start(self, action: str, record_id: str = "", payload=None, busy: str = "") -> None:
        self._busy = busy or action
        self.status.setText(busy)
        self._sync_actions()
        self.actor.request((self.project_path, action, record_id, payload))

    def _acted(self, answer) -> None:
        action, record_id, text = answer
        self._busy = ""
        self.status.setText(text)
        if action != "delete":
            self._select = record_id
        if action != "settings" and record_id == self.selected_id():
            self.review = None
        self.refresh()

    def _action_failed(self, error) -> None:
        self._busy = ""
        self.status.setText("")
        self._sync_actions()
        message.error(self, "The record was not changed", str(error), window_title="Session Records")

    def toggle_pin(self) -> None:
        info = self.selected_info()
        if info is not None:
            self._start("unpin" if info.pinned else "pin", info.record_id, busy="Saving…")

    def finalize_selected(self) -> None:
        info = self.selected_info()
        if info is None or info.state != "interrupted":
            return
        if message.confirm(self, "Finalize this interrupted record?",
                           f"Record {info.record_id} stopped before ForgeM finished it.",
                           "ForgeM keeps the bytes that reached it, marks every artifact incomplete and leaves "
                           "its verdict not-evaluated. Nothing is deleted, and the run is never shown as "
                           "successful.", action="Finalize", window_title="Session Records"):
            self._start("finalize", info.record_id, busy="Finalizing…")

    def delete_selected(self) -> None:
        info = self.selected_info()
        if info is None or info.pinned:
            return
        if message.confirm(self, "Delete this session record?",
                           f"Record {info.record_id} ({human_size(info.size)}) will be removed from the project.",
                           "Only the files its manifest names, and ForgeM's own manifest and lock, are deleted. "
                           "Anything else in its folder is left in place. This cannot be undone.",
                           action="Delete", destructive=True, window_title="Session Records"):
            self._start("delete", info.record_id, busy="Deleting…")

    def edit_settings(self) -> None:
        if self.overview is None or self._busy:
            return
        dialog = RecordingSettingsDialog(self.overview, self)
        try:
            if dialog.exec() != QDialog.Accepted:
                return
            payload = (dialog.permissions(), dialog.rebind)
        finally:
            dialog.deleteLater()
        self._start("settings", "", payload, busy="Saving recording settings…")

    def done(self, result: int) -> None:  # noqa: D401 - Qt override
        for loader in (self.lister, self.reviewer, self.actor):
            loader.close()
        super().done(result)
