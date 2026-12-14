"""One owner for saved breakpoint intentions and their current GDB installations.

Every request is checked against the session's debugger catalog when it is sent, like the
panels' :class:`~forgem.engines.debugger.CheckedDebugger`; a refused request is never sent and its
callback receives the refusal as an MI error.  Installing the saved breakpoints during startup is
the session's own step after connection, before it publishes a halted target.
"""

from __future__ import annotations

import os
from dataclasses import replace

from PySide6.QtCore import QObject, QTimer, Signal

from forgem.debug.breakpoints import (BreakpointSpec, Installation, deserialize, insert_command,
                                      serialize, update_commands)
from forgem.debug.mi_parser import mi_quote
from forgem.engines.contracts import Capability
from forgem.engines.debugger import refusal_record


class BreakpointManager(QObject):
    changed = Signal()
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.specs: dict[str, BreakpointSpec] = {}
        self.installed: dict[str, Installation] = {}
        self._applied: dict[str, BreakpointSpec] = {}
        self._controller = None
        self._session = None
        self._generation = 0
        self._busy = False
        self._ready = False
        self._halted = False
        self._failed: set[str] = set()
        self._startup_done = None
        self._run_to = ""

    def at(self, path: str, line: int) -> BreakpointSpec | None:
        path = os.path.normpath(os.path.abspath(path))
        return next((s for s in self.specs.values() if s.kind == "line"
                     and os.path.normpath(s.file) == path and s.line == line), None)

    @property
    def can_run_to(self) -> bool:
        return bool(self._ready and self._halted and self._controller and not self._busy and not self._run_to)

    def add(self, spec: BreakpointSpec) -> None:
        spec.validate()
        self.specs[spec.id] = spec
        self._failed.discard(spec.id)
        self.changed.emit()
        self.sync()

    def toggle(self, path: str, line: int) -> None:
        previous = self.at(path, line)
        if previous:
            self.remove(previous.id)
        else:
            self.add(BreakpointSpec(file=os.path.abspath(path), line=line))

    def set_source_lines(self, path: str, lines: set[int]) -> None:
        path = os.path.normpath(os.path.abspath(path))
        if any(type(line) is not int or line < 1 for line in lines):
            raise ValueError("Source breakpoints need positive line numbers.")
        current = {spec.line: spec for spec in self.specs.values()
                   if spec.kind == "line" and os.path.normpath(spec.file) == path}
        for line, spec in current.items():
            if line not in lines:
                self.specs.pop(spec.id)
                self._failed.discard(spec.id)
        for line in lines - current.keys():
            spec = BreakpointSpec(file=path, line=line)
            self.specs[spec.id] = spec
        self.changed.emit()
        self.sync()

    def edit(self, identifier: str, **values) -> None:
        old = self.specs[identifier]
        new = replace(old, **values)
        new.validate()
        if identifier in self._applied:
            update_commands(self.installed[identifier].number, self._applied[identifier], new)
        self.specs[identifier] = new
        self._failed.discard(identifier)
        self.changed.emit()
        self.sync()

    def remove(self, identifier: str) -> None:
        self.specs.pop(identifier, None)
        self._failed.discard(identifier)
        self.changed.emit()
        self.sync()

    def set_all_enabled(self, enabled: bool) -> None:
        for identifier, spec in list(self.specs.items()):
            self.specs[identifier] = replace(spec, enabled=enabled)
        self._failed.clear()
        self.changed.emit()
        self.sync()

    def clear(self) -> None:
        self.specs.clear()
        self._failed.clear()
        self.changed.emit()
        self.sync()

    def restore(self, data, root: str, legacy=(), *, keep_current: bool = False) -> None:
        self.detach()
        rows = deserialize(data, root)
        if not isinstance(data, dict):
            for path, line in legacy:
                try:
                    spec = BreakpointSpec(file=os.path.normpath(os.path.join(root, path)), line=int(line))
                    spec.validate()
                    rows.append(spec)
                except (ValueError, TypeError):
                    continue
        restored = {spec.id: spec for spec in rows if not (
            keep_current and spec.kind == "line" and self.at(spec.file, spec.line))}
        if keep_current:
            restored.update(self.specs)
        self.specs = restored
        self.changed.emit()

    def save(self, root: str) -> dict:
        return serialize(list(self.specs.values()), root)

    def summary(self) -> dict[str, int]:
        return {
            "total": len(self.specs),
            "enabled": sum(s.enabled for s in self.specs.values()),
            "disabled": sum(not s.enabled for s in self.specs.values()),
            "pending": sum(self.status(s.id) in ("pending", "queued", "source changed") for s in self.specs.values()),
            "installed": sum(self.status(s.id) == "installed" for s in self.specs.values()),
        }

    def status(self, identifier: str) -> str:
        installation = self.installed.get(identifier)
        if installation and installation.status == "source changed":
            return installation.status
        if self._controller and self._applied.get(identifier) != self.specs.get(identifier):
            if identifier not in self._failed:
                return "queued"
        return installation.status if installation else "saved"

    def remap(self, path: str, mapping: dict) -> None:
        for identifier, spec in list(self.specs.items()):
            if spec.kind != "line" or os.path.normpath(spec.file) != os.path.normpath(path):
                continue
            line = mapping.get(spec.line, spec.line)
            if line:
                self.specs[identifier] = replace(spec, line=line)
            else:
                self.specs[identifier] = replace(spec, enabled=False)
            if self._controller:
                installation = self.installed.setdefault(identifier, Installation())
                installation.status = "source changed"
                installation.error = "Source changed after loading the image. Stop, rebuild and restart debugging."
                self._failed.add(identifier)
        self.changed.emit()

    def attach(self, session) -> None:
        pending_temporary = {key: spec for key, spec in self.specs.items()
                             if spec.temporary and self._controller is None}
        self.detach()
        self.specs.update(pending_temporary)
        self._controller = session.ctl
        self._session = session
        generation = self._generation
        session.breakpoint_manager = self
        session.stateChanged.connect(lambda state: self.execution_state(state) if generation == self._generation else None)
        session.stopped.connect(lambda results: self.stopped(results) if generation == self._generation else None)
        self._controller.on("notify", lambda kind, data: self._notify(kind, data)
                            if generation == self._generation else None)

    def install_startup(self, done) -> None:
        self._ready = self._halted = True
        self._startup_done = done
        self.sync()

    def detach(self) -> None:
        self._generation += 1
        self._controller = None
        self._session = None
        self._ready = self._halted = self._busy = False
        self._startup_done = None
        self._applied.clear()
        self.installed.clear()
        self._failed.clear()
        self._run_to = ""
        self.specs = {key: spec for key, spec in self.specs.items() if not spec.temporary}
        self.changed.emit()

    def execution_state(self, state: str) -> None:
        if state == "ended":
            self.detach()
            return
        self._halted = state == "stopped"
        if self._halted:
            self.sync()
        self.changed.emit()

    def _refusal(self, capability: Capability) -> str:
        status = self._session.capability_status(capability)
        if (capability is Capability.BREAKPOINTS and self._startup_done is not None
                and self._session.state == "starting"):
            facts = (status.descriptor.engine, status.descriptor.adapter, status.environment)
            reasons = "; ".join(dict.fromkeys(fact.reason for fact in facts if not fact.available))
            return f"{status.descriptor.label}: {reasons}" if reasons else ""
        return "" if status.available else f"{status.descriptor.label}: {status.reason}"

    def _send(self, command: str, callback, capability: Capability = Capability.BREAKPOINTS) -> None:
        generation = self._generation
        if not self._controller:
            return
        reason = self._refusal(capability)
        if reason:
            record = refusal_record(reason)
            QTimer.singleShot(0, self, lambda: callback(record) if generation == self._generation else None)
            return
        self._controller.send(command, lambda record: callback(record)
                              if generation == self._generation else None)

    def sync(self) -> None:
        if not self._ready or not self._halted or self._busy or not self._controller:
            return
        for identifier, actual in list(self._applied.items()):
            if identifier not in self.specs and identifier not in self._failed:
                self._busy = True
                self.changed.emit()

                def removed(record, identifier=identifier, actual=actual):
                    self._busy = False
                    if record.is_error:
                        self.specs[identifier] = actual
                        self._fail(identifier, record.error_message)
                    else:
                        self._applied.pop(identifier, None)
                        self.installed.pop(identifier, None)
                    self.changed.emit()
                    self.sync()
                self._send(f"-break-delete {self.installed[identifier].number}", removed)
                return
        for identifier, spec in list(self.specs.items()):
            if identifier in self._failed or self._applied.get(identifier) == spec:
                continue
            self._busy = True
            self.changed.emit()
            if identifier not in self._applied:
                self._insert(spec)
            else:
                self._update(spec)
            return
        self.changed.emit()
        if self._startup_done:
            callback, self._startup_done = self._startup_done, None
            callback()

    def _fail(self, identifier: str, text: str) -> None:
        installation = self.installed.setdefault(identifier, Installation())
        installation.error = text
        installation.status = "error"
        self._failed.add(identifier)
        self.error.emit(text)

    def _insert(self, spec: BreakpointSpec) -> None:
        def inserted(record):
            if record.is_error:
                self._fail(spec.id, record.error_message)
                self._busy = False
                self.sync()
                return
            raw = next((record.results[name] for name in ("bkpt", "wpt", "hw-rwpt", "hw-awpt")
                        if name in record.results), {})
            if isinstance(raw, list):
                raw = raw[0] if raw else {}
            installation = self.installed.setdefault(spec.id, Installation())
            installation.update(raw)
            if not installation.number:
                self._fail(spec.id, "GDB did not return a breakpoint identifier.")
                self._busy = False
                self.sync()
                return
            self._applied[spec.id] = spec
            if spec.kind == "watch":
                initial = replace(spec, enabled=True, condition="", ignore_count=0)
                self._applied[spec.id] = initial
            self._busy = False
            self.sync()
        self._send(insert_command(spec), inserted)

    def _update(self, spec: BreakpointSpec) -> None:
        old = self._applied[spec.id]
        installation = self.installed[spec.id]
        try:
            commands = update_commands(installation.number, old, spec)
        except ValueError as exc:
            self._fail(spec.id, str(exc))
            self._busy = False
            self.sync()
            return
        completed = []

        def advance():
            if not commands:
                self._applied[spec.id] = spec
                installation.error = ""
                installation.status = "pending" if installation.address == "<PENDING>" else "installed"
                self._busy = False
                self.sync()
                return
            forward, rollback = commands.pop(0)

            def answered(record):
                if not record.is_error:
                    completed.append(rollback)
                    advance()
                    return
                error = record.error_message

                def revert():
                    if completed:
                        command = completed.pop()

                        def reverted(reply):
                            nonlocal error
                            if reply.is_error:
                                error += " Rollback failed: " + reply.error_message
                            revert()
                        self._send(command, reverted)
                    else:
                        if self.specs.get(spec.id) == spec:
                            self.specs[spec.id] = old
                        self._fail(spec.id, error)
                        self._busy = False
                        self.sync()
                revert()
            self._send(forward, answered)
        advance()

    def _notify(self, kind: str, data: dict) -> None:
        if kind in ("breakpoint-created", "breakpoint-modified"):
            raw = data.get("bkpt", {})
            if not isinstance(raw, dict):
                return
            for identifier, installation in self.installed.items():
                if installation.number == str(raw.get("number", "")):
                    installation.update(raw)
                    break
        elif kind == "breakpoint-deleted":
            for identifier, installation in list(self.installed.items()):
                if installation.number == str(data.get("id", "")):
                    self._applied.pop(identifier, None)
                    self.installed.pop(identifier, None)
                    self.specs.pop(identifier, None)
                    break
        self.changed.emit()

    def stopped(self, results: dict) -> None:
        if not self._ready or not self._controller:
            return
        if self._run_to:
            identifier, self._run_to = self._run_to, ""
            self.remove(identifier)

        def listed(record):
            if not record.is_error:
                rows = record.results.get("BreakpointTable", {}).get("body", [])
                for raw in rows:
                    if isinstance(raw, dict):
                        self._notify("breakpoint-modified", {"bkpt": raw})
        self._send("-break-list", listed)
        self.sync()

    def run_to(self, path: str, line: int) -> None:
        if not self.can_run_to:
            self.error.emit("Run to Cursor needs a halted target and completed breakpoint changes.")
            return
        spec = BreakpointSpec(file=os.path.abspath(path), line=line, temporary=True)
        self._run_to = spec.id
        self.specs[spec.id] = spec
        generation = self._generation

        def ready():
            if generation != self._generation:
                return
            if spec.id in self._failed or self.status(spec.id) != "installed":
                self._run_to = ""
                self.error.emit("Run to Cursor did not resolve to an executable location.")
                self.remove(spec.id)
                return

            def continued(record):
                if record.is_error:
                    self.error.emit(record.error_message)
                    self.remove(spec.id)
                    self._run_to = ""
            self._send("-exec-continue", continued, Capability.EXECUTION)
        self._startup_done = ready
        self.sync()
