"""Record a simulation run as a session record (ADR 0011, Phase 03 M3.1).

One run is recorded like this:

1. :meth:`RunRecording.prepare_plan` decides what is captured (the target's shared request,
   this computer's permissions, the command-line overrides and what the engine supports) and
   points the engine's serial output at files in its ForgeM-owned work folder: Renode already
   writes its UART file backends there; QEMU gets ``-chardev file``
   (:func:`forgem.core.simulator.qemu_recorded_plan`).
2. :meth:`RunRecording.begin` reserves the worst case in the project budget and creates the
   record (:class:`forgem.core.records.RecordStore`).  Nothing has started yet, so a refusal
   costs nothing.
3. A poll thread copies new bytes from the staging files into the record every 20 ms, losslessly,
   with a ``host-monotonic`` observation time per chunk.  A staging file that grows past the
   staging ceiling stops the engine (``capture-limit``).
4. :meth:`RunRecording.finish` drains what is left after the engine stopped, finalizes the
   record with the run outcome, and applies retention.

The verdict stays ``not-evaluated`` (assertions arrive in M3.5) except where the run outcome
decides it (``engine-crashed`` and ``start-failed`` give ``fail``).  Qt-free.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from dataclasses import dataclass, field

from forgem.core import fsafe, records, redact
from forgem.core.workspace import (EffectiveCapture, PermissionsLoad, RecordOverrides, load_recording_permissions,
                                   resolve_capture)

POLL_SECONDS = 0.02
READ_CHUNK = 1 << 20
#: capture categories each engine can record in this version (beyond UART, which both record)
SUPPORTED: dict[str, frozenset[str]] = {"qemu": frozenset({"semihosting"}), "renode": frozenset()}

_BINARY_HASHES: dict[tuple[str, int, int], str] = {}


class RecordRefused(records.RecordError):
    """Recording was asked for but cannot be done; the run must not start (CLI exit 2)."""

    def __init__(self, message: str, pinned_over: bool = False) -> None:
        super().__init__(message)
        self.pinned_over = pinned_over


def file_sha256(path: str) -> str:
    """SHA-256 of a file ("" when unreadable); tool binaries are cached by size and time."""
    try:
        info = os.stat(path)
    except OSError:
        return ""
    key = (os.path.realpath(path), info.st_size, info.st_mtime_ns)
    if key in _BINARY_HASHES:
        return _BINARY_HASHES[key]
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as stream:
            for chunk in iter(lambda: stream.read(READ_CHUNK), b""):
                digest.update(chunk)
    except OSError:
        return ""
    _BINARY_HASHES[key] = digest.hexdigest()
    return _BINARY_HASHES[key]


def recording_problem(project) -> str:
    """Why this project cannot keep records at all ("" when it can)."""
    if not getattr(project, "path", "") or not project.path.endswith(".forgem"):
        return "only ForgeM projects (.forgem) keep session records; save the imported project first"
    return ""


@dataclass
class _Source:
    name: str
    kind: str
    path: str
    source: str
    writer: object = None
    fd: int = -1
    consumed: int = 0
    over_ceiling: bool = False


@dataclass
class RunRecording:
    """One recorded run of one target.  Create with :meth:`for_target`."""

    project: object
    target: object
    load: PermissionsLoad
    overrides: RecordOverrides = RecordOverrides()
    capture: EffectiveCapture | None = None
    plan: object = None
    active: records.ActiveRecord | None = None
    record_id: str = ""
    limit_hit: bool = False
    notes: list[str] = field(default_factory=list)
    _store: records.RecordStore | None = None
    _sources: list[_Source] = field(default_factory=list)
    _thread: threading.Thread | None = None
    _stop: threading.Event = field(default_factory=threading.Event)
    _io: threading.Lock = field(default_factory=threading.Lock)
    _on_limit: object = None

    # ------------------------------------------------------------ deciding
    @classmethod
    def for_target(cls, project, target, overrides: RecordOverrides = RecordOverrides()) -> "RunRecording":
        """The recording decision for one run of ``target``; :attr:`wanted` says whether it records."""
        return cls(project, target, load_recording_permissions(project), overrides)

    def resolve(self, engine_kind: str = "") -> EffectiveCapture:
        from forgem.core import fsafe
        disabled = fsafe.platform_problem() or recording_problem(self.project)
        self.capture = resolve_capture(self.target.record, self.load, self.overrides,
                                       SUPPORTED.get(engine_kind, frozenset()), disabled)
        return self.capture

    @property
    def wanted(self) -> bool:
        """Recording was asked for (by this computer's switch or ``--record``)."""
        return self.overrides.record is True or (
            self.overrides.record is None and self.load.status == "loaded" and self.load.permissions.recording)

    def preflight(self) -> None:
        """Refuse before anything runs when recording is asked for but impossible (Q2 included)."""
        capture = self.resolve()
        if not self.wanted:
            return
        if not capture.recording:
            raise RecordRefused(f"recording was asked for but is not possible: {capture.why_off}")
        try:
            with records.RecordStore(self.project.directory, create=True) as store:
                used, pinned, _records = store._usage()
                reserve = min(capture.caps.record, capture.caps.artifact + capture.caps.manifest_allowance)
                if pinned + reserve > capture.caps.project:
                    raise RecordRefused(
                        f"pinned records use {pinned // records.MiB} MiB of the {capture.caps.project // records.MiB} "
                        "MiB project budget, so no new record fits. ForgeM never deletes pinned records: unpin or "
                        "delete some ('forgem records'), or run with --no-record", pinned_over=True)
        except records.RecordingUnavailable as exc:
            raise RecordRefused(str(exc)) from exc
        except OSError as exc:
            raise RecordRefused(f"the project's records cannot be opened: {exc}") from exc

    # ------------------------------------------------------------ planning
    def prepare_plan(self, plan):
        """Point the plan's serial output (and opted-in channels) at staging files."""
        from forgem.core.simulator import SimulatorError, qemu_recorded_plan
        capture = self.resolve(plan.backend)
        self.plan = plan
        if not capture.recording:
            return plan
        if plan.backend == "qemu":
            plan = qemu_recorded_plan(plan, semihosting=capture.effective.get("semihosting", False))
        elif plan.backend == "renode":
            if not (plan.owns_workdir and plan.serial_logs):
                raise SimulatorError("this Renode plan has no UART files in its own work folder to record")
        else:
            raise SimulatorError(f"recording is not supported for {plan.backend}")
        self.plan = plan
        self._sources = [_Source(name, "uart", path, f"{plan.backend}:{plan.board}:{name}")
                         for name, path in sorted(plan.serial_logs.items())]
        if getattr(plan, "semihosting_log", ""):
            self._sources.append(_Source("0", "semihosting-bytes", plan.semihosting_log,
                                         f"{plan.backend}:{plan.board}:semihosting"))
        return plan

    def _header(self, tc) -> dict:
        from forgem.core.health import installed_version
        plan, project, target = self.plan, self.project, self.target
        executable = getattr(tc, plan.backend, "") or ""
        version = installed_version(plan.backend, executable) if executable else ""
        from forgem.core.settings import config_dir
        tools_root = os.path.join(config_dir(), "tools")
        flags = [flag for flag in redact.MACHINE_FLAGS if flag in " ".join(plan.argv)]
        launch = redact.launch_metadata({
            "engine": plan.backend, "engine_version": version, "board": plan.board,
            "description": plan.description, "machine_flags": flags,
            "network": "private" if plan.private_ports else ("exposed" if plan.exposed_ports else "loopback"),
            "gdb": True, "isolation": bool(plan.private_ports)}, project.directory, tools_root)
        elf = project.elf_path(target)
        gcc_version = installed_version("gcc", tc.gcc) if getattr(tc, "gcc", "") else ""
        return {"project_format": 1, "target": target.name,
                "engine": {"kind": plan.backend, "version": version or None,
                           "binary_sha256": file_sha256(executable) or None, "launch": launch},
                "build": {"toolchain": f"arm-none-eabi-gcc {gcc_version}".strip(), "elf_sha256": file_sha256(elf)
                          or None},
                **(self.capture.to_dict() if self.capture else {}),
                "disclosures": self.capture.disclosures() if self.capture else []}

    # ------------------------------------------------------------ recording
    def begin(self, tc, on_limit=None) -> str:
        """Create the record before the engine starts; returns its id.  Raises :class:`RecordRefused`."""
        if self.capture is None or not self.capture.recording or not self._sources:
            raise RecordRefused("nothing to record: prepare_plan did not enable recording")
        self._on_limit = on_limit
        try:
            self._store = records.RecordStore(self.project.directory, create=True)
            self.active = self._store.begin(self.capture.caps, len(self._sources), self._header(tc))
        except records.BudgetRefused as exc:
            self._close_store()
            raise RecordRefused(str(exc), pinned_over=exc.pinned_over) from exc
        except (records.RecordError, OSError) as exc:
            self._close_store()
            raise RecordRefused(str(exc)) from exc
        for src in self._sources:
            src.writer = self.active.add_stream(src.name, src.kind, src.source, "host-monotonic")
        self.record_id = self.active.record_id
        self._thread = threading.Thread(target=self._poll, name=f"forgem-record-{self.record_id}", daemon=True)
        self._thread.start()
        return self.record_id

    def _pump(self, src: _Source, final: bool) -> None:
        if src.fd < 0:
            try:
                src.fd = os.open(src.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
                                 | fsafe.O_BINARY)
            except FileNotFoundError:
                return
        ceiling = self.capture.caps.staging_ceiling
        size = os.fstat(src.fd).st_size
        while src.consumed < min(size, ceiling):
            data = os.pread(src.fd, min(READ_CHUNK, min(size, ceiling) - src.consumed), src.consumed)
            if not data:
                break
            src.writer.append(data, time.monotonic_ns())
            src.consumed += len(data)
        if size > ceiling and not src.over_ceiling:
            src.over_ceiling = True
            self.limit_hit = True
            if self._on_limit is not None and not final:
                try:
                    self._on_limit(f"{src.name} output passed the staging limit of "
                                   f"{ceiling // records.MiB} MiB")
                except Exception:              # a failed stop must not end the capture
                    pass
        if final and size > src.consumed:
            src.writer.drop(size - src.consumed)
            src.consumed = size

    def _poll(self) -> None:
        while not self._stop.wait(POLL_SECONDS):
            with self._io:
                for src in self._sources:
                    try:
                        self._pump(src, final=False)
                    except OSError as exc:
                        self.notes.append(f"{src.name}: {exc}")

    def finish(self, run_outcome: str, extra: dict | None = None) -> records.RecordInfo | None:
        """Drain the staging files (the engine has stopped), finalize, apply retention."""
        if self.active is None:
            return None
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)
        try:
            with self._io:
                for src in self._sources:
                    try:
                        self._pump(src, final=True)
                    except OSError as exc:
                        self.notes.append(f"{src.name}: {exc}")
                    finally:
                        if src.fd >= 0:
                            os.close(src.fd)
                            src.fd = -1
            if self.limit_hit:
                run_outcome = "capture-limit"
            info = self.active.finalize(run_outcome, extra={**(extra or {}),
                                                            **({"notes": self.notes} if self.notes else {})})
            deleted, notes = self._store.apply_retention(self.capture.caps)
            self.notes.extend(notes)
            if deleted:
                self.notes.append(f"retention removed {len(deleted)} older record(s): {', '.join(deleted)}")
            return info
        finally:
            if not self.active.finalized:
                self.active.release()
            self._close_store()

    def abandon(self) -> None:
        """Stop copying and release the record without finalizing it (it reads as interrupted)."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)
        for src in self._sources:
            if src.fd >= 0:
                os.close(src.fd)
                src.fd = -1
        if self.active is not None and not self.active.finalized:
            self.active.release()
        self._close_store()

    def _close_store(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None


def run_outcome(session, started: bool, ended_alone: bool, user_stopped: bool) -> tuple[str, dict]:
    """The manifest's ``run_outcome`` for a finished session, and its exit facts."""
    facts: dict = {}
    if session.exit_code is not None:
        facts = {"engine_exit": {"code": session.exit_code if session.exit_code >= 0 else None,
                                 "signal": -session.exit_code if session.exit_code < 0 else None}}
    if user_stopped:
        return "stopped-by-user", facts
    if not started:
        return "start-failed", facts
    if session.watchdog_fired:
        return "timed-out", facts
    if ended_alone:
        return ("engine-exited" if session.exit_code == 0 else "engine-crashed"), facts
    return "ran-to-limit", facts
