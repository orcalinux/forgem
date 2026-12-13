"""Per-project workspace state and session artifacts, shared by the GUI and the CLI (CORE-02).

A project keeps its working state next to the project file, in
``<project folder>/.forgem/session.json``: open files, breakpoints, watches, the memory
address and the Logic Analyzer profile.  This module owns that file:

* **Versioned.** Files carry ``"schema": 1``.  A file without a schema (written before
  CORE-02) is read without loss and written back as schema 1.  A newer schema is never
  overwritten.
* **Confined and atomic.** The file must sit below the project folder with no symbolic
  link on the way (:func:`forgem.core.paths.confined_path`), so a project cannot point it
  at another file.  Writes go to a temporary file in the same folder, then ``os.replace``.
* **Honest.** A file that cannot be parsed is kept as ``session.json.corrupt-<time>`` and
  reported, never silently replaced.  Write failures raise :class:`WorkspaceError`.
  Saved files and artifacts that no longer exist are reported as diagnostics.

Values owned by other components (``breakpoint_config``, ``visualization``) are kept as
opaque JSON; unknown keys are carried through unchanged.  Build artifacts are read from the
builder's ownership record (``forgem.core.builder``); nothing here deletes a file.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from forgem.core.paths import confined_path
from forgem.core.project import Project, ProjectError

SESSION_SCHEMA = 1
STATE_DIR = ".forgem"
SESSION_FILE = "session.json"

_KNOWN = ("open_files", "current", "breakpoints", "breakpoint_config", "watches",
          "memory_address", "visualization")


class WorkspaceError(Exception):
    """The workspace state could not be written (the message says why)."""


@dataclass(frozen=True)
class Diagnostic:
    level: str      # "info", "warning" or "error"
    subject: str    # what it is about: "session", a project-relative path, "firmware", "svd"
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"level": self.level, "subject": self.subject, "message": self.message}


@dataclass
class WorkspaceState:
    """What ``session.json`` holds.  Paths are project-relative with forward slashes."""

    open_files: list[str] = field(default_factory=list)
    current: str = ""
    #: Line breakpoints as ``[path, line]`` from files written before ``breakpoint_config``.
    breakpoints: list[list] = field(default_factory=list)
    breakpoint_config: dict | None = None
    watches: list[str] = field(default_factory=list)
    memory_address: str = ""
    visualization: dict | None = None
    #: Keys this version does not know, written back unchanged.
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = dict(self.extra)
        data.update({"schema": SESSION_SCHEMA, "open_files": list(self.open_files), "current": self.current,
                     "breakpoints": [list(row) for row in self.breakpoints],
                     "breakpoint_config": self.breakpoint_config, "watches": list(self.watches),
                     "memory_address": self.memory_address, "visualization": self.visualization})
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> tuple["WorkspaceState", list[Diagnostic]]:
        """Read a schema-0 or schema-1 mapping; each dropped value is reported."""
        notes: list[Diagnostic] = []

        def dropped(key: str, why: str) -> None:
            notes.append(Diagnostic("warning", "session", f"ignored saved {key}: {why}"))

        def strings(key: str) -> list[str]:
            value = data.get(key)
            if value is None:
                return []
            if not isinstance(value, list):
                dropped(key, "not a list")
                return []
            kept = [item for item in value if isinstance(item, str)]
            if len(kept) != len(value):
                dropped(key, f"{len(value) - len(kept)} entr{'y is' if len(value) - len(kept) == 1 else 'ies are'} "
                        "not text")
            return kept

        def text(key: str) -> str:
            value = data.get(key)
            if value is None:
                return ""
            if not isinstance(value, str):
                dropped(key, "not text")
                return ""
            return value

        def mapping(key: str) -> dict | None:
            value = data.get(key)
            if value is None or isinstance(value, dict):
                return value
            dropped(key, "not an object")
            return None

        rows = data.get("breakpoints") or []
        breakpoints = []
        if not isinstance(rows, list):
            dropped("breakpoints", "not a list")
            rows = []
        for row in rows:
            if (isinstance(row, list) and len(row) == 2 and isinstance(row[0], str)
                    and isinstance(row[1], int) and not isinstance(row[1], bool)):
                breakpoints.append([row[0], row[1]])
        if len(breakpoints) != len(rows):
            dropped("breakpoints", f"{len(rows) - len(breakpoints)} malformed row(s)")
        state = cls(open_files=strings("open_files"), current=text("current"), breakpoints=breakpoints,
                    breakpoint_config=mapping("breakpoint_config"), watches=strings("watches"),
                    memory_address=text("memory_address"), visualization=mapping("visualization"),
                    extra={k: v for k, v in data.items() if k not in _KNOWN and k != "schema"})
        return state, notes


@dataclass
class SessionLoad:
    """The result of reading ``session.json``.

    ``status`` is ``absent`` (no file), ``loaded``, ``migrated`` (schema 0 read; the next save
    writes schema 1), ``recovered`` (unreadable content kept at ``preserved``; the next save
    starts fresh), ``corrupt`` (unreadable content, left in place because ``recover`` was
    off), ``newer`` (a later schema: read nothing, never overwritten) or ``unreadable`` (the
    file or its folder could not be read safely: never overwritten).
    """

    state: WorkspaceState
    status: str
    path: str
    diagnostics: list[Diagnostic] = field(default_factory=list)
    preserved: str = ""

    @property
    def writable(self) -> bool:
        return self.status in ("absent", "loaded", "migrated", "recovered")


def session_path(project: Project) -> Path:
    return Path(project.directory) / STATE_DIR / SESSION_FILE


def _confined(project: Project, path: Path) -> Path:
    return confined_path(Path(project.directory), path)


def find_project(path: str) -> str:
    """A ``.forgem`` file, or the only one in a folder (``ProjectError`` otherwise).

    The ``.forgem`` state folder next to a project is not a project file."""
    if os.path.isdir(path):
        found = sorted(f for f in os.listdir(path)
                       if f.endswith(".forgem") and f != STATE_DIR and os.path.isfile(os.path.join(path, f)))
        if len(found) != 1:
            raise ProjectError(f"{path} contains {len(found)} .forgem files; name one explicitly")
        return os.path.join(path, found[0])
    return path


def load_session(project: Project, recover: bool = True) -> SessionLoad:
    """Read the project's workspace state.  Never raises for a bad or missing file."""
    path = session_path(project)
    try:
        _confined(project, path)
    except (OSError, ValueError) as exc:
        return SessionLoad(WorkspaceState(), "unreadable", str(path), [Diagnostic(
            "error", "session", f"workspace state not read and not written: {exc}")])
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return SessionLoad(WorkspaceState(), "absent", str(path))
    except (OSError, UnicodeDecodeError) as exc:
        if isinstance(exc, UnicodeDecodeError):
            return _corrupt(project, path, f"not UTF-8 text ({exc.reason})", recover)
        return SessionLoad(WorkspaceState(), "unreadable", str(path), [Diagnostic(
            "error", "session", f"workspace state not read and not written: {exc}")])
    try:
        data = json.loads(raw)
    except ValueError as exc:
        return _corrupt(project, path, f"not valid JSON ({exc})", recover)
    if not isinstance(data, dict):
        return _corrupt(project, path, "not a JSON object", recover)
    schema = data.get("schema", 0)
    if not isinstance(schema, int) or isinstance(schema, bool) or schema < 0:
        return _corrupt(project, path, f"invalid schema {schema!r}", recover)
    if schema > SESSION_SCHEMA:
        return SessionLoad(WorkspaceState(), "newer", str(path), [Diagnostic(
            "warning", "session", f"workspace state schema {schema} is newer than this ForgeM supports "
            f"({SESSION_SCHEMA}); it is left unchanged and this session is not saved")])
    state, notes = WorkspaceState.from_dict(data)
    if schema == 0:
        notes.insert(0, Diagnostic("info", "session", "workspace state from an earlier ForgeM; "
                                   f"it is saved as schema {SESSION_SCHEMA} next time"))
        return SessionLoad(state, "migrated", str(path), notes)
    return SessionLoad(state, "loaded", str(path), notes)


def _corrupt(project: Project, path: Path, why: str, recover: bool) -> SessionLoad:
    if not recover:
        return SessionLoad(WorkspaceState(), "corrupt", str(path), [Diagnostic(
            "warning", "session", f"workspace state cannot be read: {why}")])
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for attempt in range(100):
        name = f"{SESSION_FILE}.corrupt-{stamp}" + (f"-{attempt}" if attempt else "")
        kept = path.with_name(name)
        try:
            _confined(project, kept)
            if kept.exists():
                continue
            os.replace(path, kept)
        except (OSError, ValueError) as exc:
            return SessionLoad(WorkspaceState(), "unreadable", str(path), [Diagnostic(
                "error", "session", f"workspace state cannot be read ({why}) and could not be set aside "
                f"({exc}); it is left unchanged and this session is not saved")])
        return SessionLoad(WorkspaceState(), "recovered", str(path), [Diagnostic(
            "warning", "session", f"workspace state could not be read ({why}); kept as {name} and "
            "started fresh")], preserved=str(kept))
    return SessionLoad(WorkspaceState(), "unreadable", str(path), [Diagnostic(
        "error", "session", f"workspace state cannot be read ({why}); too many preserved copies")])


def write_json_atomic(path: Path, data: Any, indent: int | None = 1) -> None:
    """Write JSON through a temporary file in the same folder, then replace ``path``."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=indent)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def save_session(project: Project, state: WorkspaceState) -> str:
    """Write ``state`` atomically below the project folder and return the path."""
    path = session_path(project)
    try:
        folder = _confined(project, path.parent)
        folder.mkdir(exist_ok=True)
        _confined(project, path)
        if path.exists() and not path.is_file():
            raise WorkspaceError(f"workspace state not saved: {path} is not a file")
        write_json_atomic(path, state.to_dict())
    except WorkspaceError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise WorkspaceError(f"workspace state not saved: {exc}") from exc
    return str(path)


def missing_files(project: Project, state: WorkspaceState) -> list[Diagnostic]:
    """Saved open files and breakpoint files that no longer exist."""
    from forgem.debug.breakpoints import deserialize

    found: dict[str, str] = {}
    for rel in [*state.open_files, state.current]:
        if rel and not os.path.isfile(project.abspath(rel)):
            found.setdefault(rel, "was open; the file no longer exists")
    files = [row[0] for row in state.breakpoints]
    files += [project.relpath(spec.file) for spec in deserialize(state.breakpoint_config, project.directory)
              if spec.file]
    for rel in files:
        if rel and not os.path.isfile(project.abspath(rel)):
            found.setdefault(rel, "has saved breakpoints; the file no longer exists")
    return [Diagnostic("warning", rel, why) for rel, why in found.items()]


@dataclass(frozen=True)
class Artifact:
    """A file a session uses: the target's firmware images, map and SVD."""

    kind: str       # "firmware", "hex", "bin", "map" or "svd"
    path: str
    exists: bool
    #: Recorded as generated by ForgeM in the build output's ownership record.
    owned: bool
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "path": self.path, "exists": self.exists, "owned": self.owned,
                "note": self.note}


def session_artifacts(project: Project, target_name: str | None = None,
                      validate_svd: bool = False) -> tuple[list[Artifact], list[Diagnostic]]:
    """The target's artifacts and what is missing.  Reads only; never deletes or builds."""
    from forgem.core import builder

    target = project.target(target_name)
    notes: list[Diagnostic] = []
    try:
        owned = builder.owned_artifacts(project, target.name)
    except builder.CleanupError as exc:
        owned = set()
        notes.append(Diagnostic("warning", "build output", str(exc)))
    base = project.output_base(target)
    wanted = [("firmware", ".elf"), ("map", ".map")]
    wanted += [("hex", ".hex")] if target.make_hex else []
    wanted += [("bin", ".bin")] if target.make_bin else []
    artifacts = []
    for kind, suffix in wanted:
        path = base + suffix
        exists = os.path.isfile(path)
        artifacts.append(Artifact(kind, path, exists, os.path.basename(path) in owned))
    if not artifacts[0].exists:
        notes.append(Diagnostic("info", "firmware", f"{target.name} is not built yet: "
                                f"{os.path.basename(artifacts[0].path)} does not exist"))
    elif artifacts[0].path and os.path.basename(artifacts[0].path) not in owned:
        notes.append(Diagnostic("info", "firmware", "the firmware is not recorded as built by ForgeM; "
                                "Clean leaves it alone"))
    svd = target.debug.svd_file
    if svd:
        path = project.abspath(svd)
        exists = os.path.isfile(path)
        note = ""
        if not exists:
            notes.append(Diagnostic("warning", "svd", f"the target's SVD file {svd} does not exist; "
                                    "Peripherals cannot show registers"))
        elif validate_svd:
            from forgem.svd.parser import SvdError, parse_svd_file
            try:
                device = parse_svd_file(path)
                note = f"{device.name}: {len(device.peripherals)} peripherals"
            except (OSError, SvdError) as exc:
                note = str(exc)
                notes.append(Diagnostic("warning", "svd", f"the target's SVD file cannot be read: {exc}"))
        artifacts.append(Artifact("svd", path, exists, False, note))
    return artifacts, notes


# ------------------------------------------------------ recording permissions
#
# Session records (ADR 0011) are opt-in.  What a target *asks* to capture is shared in the
# project file (``Target.record``); what this computer *allows* lives here, in
# ``.forgem/sessions/local.json``, inside the folder ForgeM's own ``.gitignore`` ignores.

LOCAL_SCHEMA = 1
LOCAL_FILE = "local.json"
LOCAL_LIMIT = 64 * 1024
USER_ID_FILE = "recording-id"
DISCLOSURES = ("uart-local", "gdb-values", "trace", "peripheral-logs", "semihosting")


@dataclass
class RecordingPermissions:
    """This computer's recording switch, grants, limits and acknowledged notices for one project."""

    recording: bool = False
    grants: list[str] = field(default_factory=list)
    caps: dict[str, int] = field(default_factory=dict)
    acknowledged: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, binding: str) -> dict[str, Any]:
        data = dict(self.extra)
        data.update({"schema": LOCAL_SCHEMA, "binding": binding, "recording": self.recording,
                     "grants": sorted(set(self.grants)), "caps": dict(self.caps),
                     "acknowledged": sorted(set(self.acknowledged))})
        return data


@dataclass
class PermissionsLoad:
    """The result of reading ``local.json``.

    ``status``: ``absent``, ``loaded``, ``unbound`` (made for another checkout or user: ignored),
    ``invalid`` (kept, ignored), ``newer`` (kept, ignored) or ``unavailable`` (recording cannot be
    done safely here).  Anything but ``loaded`` means recording is off unless ``--record``."""

    permissions: RecordingPermissions
    status: str
    reason: str = ""
    notes: list[str] = field(default_factory=list)


def user_recording_id(create: bool = True) -> str:
    """A random id for this user, kept in ForgeM's configuration folder ("" when unavailable)."""
    import re
    import secrets

    from forgem.core.settings import config_dir
    path = os.path.join(config_dir(), USER_ID_FILE)
    try:
        with open(path, encoding="ascii") as stream:
            value = stream.read(65).strip()
        if re.fullmatch(r"[0-9a-f]{32}", value):
            return value
    except (OSError, UnicodeDecodeError):
        pass
    if not create:
        return ""
    value = secrets.token_hex(16)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(value + "\n")
    except OSError:
        return ""
    return value


def project_binding(project: Project, user_id: str | None = None) -> str:
    """SHA-256 of the canonical project folder and this user's id: a copied, moved or force-added
    ``local.json``, or one written by another user, does not match."""
    import hashlib
    user = user_recording_id() if user_id is None else user_id
    if not user:
        return ""
    folder = os.path.normcase(os.path.realpath(project.directory))
    return hashlib.sha256(f"forgem-recording-binding\n{folder}\n{user}".encode("utf-8")).hexdigest()


def load_recording_permissions(project: Project) -> PermissionsLoad:
    """Read this computer's recording permissions.  Never raises; never writes."""
    import json

    from forgem.core import fsafe, records
    off = RecordingPermissions()
    try:
        store = records.RecordStore(project.directory)
    except records.RecordingUnavailable as exc:
        return PermissionsLoad(off, "unavailable", str(exc))
    except OSError as exc:
        return PermissionsLoad(off, "unavailable", f"the project folder cannot be opened: {exc}")
    with store:
        if store.sessions is None:
            return PermissionsLoad(off, "absent", "recording was never turned on for this project here")
        try:
            raw = store.sessions.read(LOCAL_FILE, LOCAL_LIMIT)
        except FileNotFoundError:
            return PermissionsLoad(off, "absent", "recording was never turned on for this project here")
        except (OSError, fsafe.UnsafeStorage) as exc:
            return PermissionsLoad(off, "invalid", f"{LOCAL_FILE} cannot be read ({exc}); it is kept and ignored")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return PermissionsLoad(off, "invalid", f"{LOCAL_FILE} is not valid JSON ({exc}); it is kept and ignored")
    if not isinstance(data, dict):
        return PermissionsLoad(off, "invalid", f"{LOCAL_FILE} is not a JSON object; it is kept and ignored")
    schema = data.get("schema")
    if isinstance(schema, int) and not isinstance(schema, bool) and schema > LOCAL_SCHEMA:
        return PermissionsLoad(off, "newer", f"{LOCAL_FILE} schema {schema} is newer than this ForgeM reads "
                               f"({LOCAL_SCHEMA}); it is kept and ignored")
    if schema != LOCAL_SCHEMA:
        return PermissionsLoad(off, "invalid", f"{LOCAL_FILE} has schema {schema!r}; it is kept and ignored")
    expected = project_binding(project, user_recording_id(create=False))
    if not expected or not isinstance(data.get("binding"), str) or data["binding"] != expected:
        return PermissionsLoad(off, "unbound", f"{LOCAL_FILE} was made for another copy of this project, another "
                               "folder or another user, so recording stays off here until you turn it on")
    notes = []
    recording = data.get("recording")
    if not isinstance(recording, bool):
        notes.append("'recording' is not true or false; recording stays off")
        recording = False
    grants = data.get("grants", [])
    if not isinstance(grants, list):
        notes.append("'grants' is not a list; nothing is granted")
        grants = []
    unknown = [g for g in grants if g not in records.CATEGORIES]
    if unknown:
        notes.append(f"unknown grants ignored: {', '.join(map(str, unknown))}")
    acknowledged = data.get("acknowledged", [])
    if not isinstance(acknowledged, list):
        acknowledged = []
    caps = data.get("caps", {})
    if not isinstance(caps, dict):
        notes.append("'caps' is not an object; the defaults are used")
        caps = {}
    known = {"schema", "binding", "recording", "grants", "caps", "acknowledged"}
    permissions = RecordingPermissions(recording, [g for g in grants if g in records.CATEGORIES], dict(caps),
                                       [a for a in acknowledged if a in DISCLOSURES],
                                       {k: v for k, v in data.items() if k not in known})
    return PermissionsLoad(permissions, "loaded", "", notes)


def save_recording_permissions(project: Project, permissions: RecordingPermissions, rebind: bool = False) -> str:
    """Write ``local.json`` atomically, bound to this checkout and user, and return its path.

    Creates ``.forgem/sessions/`` and its ``.gitignore`` first; if that ``.gitignore`` conflicts
    nothing is written.  A file made for another copy or user is replaced only with ``rebind``;
    an invalid or newer file is never replaced."""
    import json

    from forgem.core import records
    current = load_recording_permissions(project)
    if current.status == "unavailable":
        raise WorkspaceError(current.reason)
    if current.status in ("invalid", "newer"):
        raise WorkspaceError(f"recording settings not saved: {current.reason}. Move it away first.")
    if current.status == "unbound" and not rebind:
        raise WorkspaceError(f"recording settings not saved: {current.reason}")
    binding = project_binding(project)
    if not binding:
        raise WorkspaceError("recording settings not saved: ForgeM could not keep a user id in its configuration "
                             "folder")
    unknown = [g for g in permissions.grants if g not in records.CATEGORIES]
    if unknown:
        raise WorkspaceError(f"unknown capture categories: {', '.join(unknown)}")
    caps, problems = records.Caps.from_dict(permissions.caps)
    if problems:
        raise WorkspaceError("recording limits not saved: " + "; ".join(problems))
    try:
        with records.RecordStore(project.directory, create=True) as store:
            assert store.sessions is not None
            text = json.dumps(permissions.to_dict(binding), indent=1) + "\n"
            store.sessions.write_atomic(LOCAL_FILE, text.encode("utf-8"))
            return os.path.join(store.label, LOCAL_FILE)
    except records.RecordingUnavailable as exc:
        raise WorkspaceError(f"recording settings not saved: {exc}") from exc
    except OSError as exc:
        raise WorkspaceError(f"recording settings not saved: {exc}") from exc


@dataclass(frozen=True)
class RecordOverrides:
    """``--record`` (True), ``--no-record`` (False) or neither (None), and ``--capture`` grants.
    They act for one invocation and are never saved."""

    record: bool | None = None
    capture: frozenset[str] = frozenset()


@dataclass
class EffectiveCapture:
    """What one run records: recording on or off (and why), and each category requested vs captured."""

    recording: bool
    why_off: str
    requested: dict[str, bool]
    effective: dict[str, bool]
    #: category -> ``not-granted``, ``unsupported`` or ``platform-disabled`` where requested != effective
    reasons: dict[str, str]
    caps: Any
    notes: list[str] = field(default_factory=list)
    #: the recording switch came from ``--record`` rather than this computer's setting
    by_flag: bool = False

    def disclosures(self) -> list[str]:
        return ["uart-local", *[c for c, on in self.effective.items() if on]] if self.recording else []

    def to_dict(self) -> dict[str, Any]:
        return {"requested": {"uart": True, **self.requested},
                "effective": {"uart": self.recording, **self.effective}, "capture_reasons": dict(self.reasons)}


def resolve_capture(request, load: PermissionsLoad, overrides: RecordOverrides = RecordOverrides(),
                    supported: frozenset[str] | set[str] = frozenset(), platform_disabled: str = "") -> EffectiveCapture:
    """requested ∧ granted (here or ``--capture``) ∧ recording on ∧ supported, per category.

    ``request`` is the target's :class:`~forgem.core.project.RecordRequest`.  The shared request
    never grants anything; ``--record`` alone grants no sensitive category."""
    from forgem.core import records
    requested = request.requested()
    loaded = load.status == "loaded"
    caps, cap_notes = records.Caps.from_dict(load.permissions.caps if loaded else None)
    if overrides.record is False:
        recording, why = False, "--no-record was given"
    elif platform_disabled:
        recording, why = False, platform_disabled
    elif overrides.record is True:
        recording, why = True, ""
    elif loaded and load.permissions.recording:
        recording, why = True, ""
    else:
        recording, why = False, load.reason or "recording is off for this project on this computer"
    granted = set(load.permissions.grants if loaded else ()) | set(overrides.capture)
    effective, reasons = {}, {}
    for category, wanted in requested.items():
        on = False
        if wanted and recording:
            if category not in granted:
                reasons[category] = "not-granted"
            elif category not in supported:
                reasons[category] = "unsupported"
            else:
                on = True
        elif wanted and platform_disabled:
            reasons[category] = "platform-disabled"
        effective[category] = on
    return EffectiveCapture(recording, why, requested, effective, reasons, caps, [*load.notes, *cap_notes],
                            by_flag=overrides.record is True and not (loaded and load.permissions.recording))
