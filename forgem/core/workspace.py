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
