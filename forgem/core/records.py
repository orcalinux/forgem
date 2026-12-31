"""Session records: opt-in, lossless, local engineering evidence (ADR 0011, VS-01).

A record is a folder ``<project>/.forgem/sessions/<record-id>/`` with a versioned
``manifest.json`` and its artifacts.  This module is the one owner of those folders; the GUI
and the CLI both use it, and it never imports Qt.

Finalization has one definition (Phase 03 specification, *Finalization*):

* the folder is created **in place**, exclusively, and is never renamed or replaced;
* ``record.lock`` is held (``flock``) while ForgeM records; the OS releases it if ForgeM dies;
* ``manifest.json`` starts with ``complete: false``; engines stage raw output in their own
  work folder outside the project and the recorder copies it in under the caps;
* the commit point is the atomic replacement of ``manifest.json`` after every artifact was
  ``fsync``-ed.  A ForgeM crash before it leaves ``complete: false`` with a free lock: the
  record is *interrupted*, never successful.

Capture state is derived, never stored: *finalized* (``complete``), *active* (lock held) or
*interrupted* (lock free).  ``complete`` means the record was finalized, not that a run passed.

Every operation is relative to directory descriptors (:mod:`forgem.core.fsafe`), so a folder
swapped for a link cannot redirect a write or a delete.  Only files a record's manifest names,
and ForgeM's own manifest, lock and temporary files, are ever deleted; a folder that holds
anything else is left in place and reported.  Pinned, interrupted, invalid and
integrity-failed records are never deleted automatically.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass, field
from typing import Any

from forgem.core import assertions, fsafe
from forgem.core.uartstore import UartWriter, read_uart

SCHEMA = 1
STATE_DIR = ".forgem"
SESSIONS_DIR = "sessions"
MANIFEST = "manifest.json"
LOCK = "record.lock"
BUDGET_LOCK = "budget.lock"
GITIGNORE = ".gitignore"
GITIGNORE_TEXT = ("# Created by ForgeM: session records stay on this computer.\n"
                  "# To share one, pin it, then add it deliberately (git add -f).\n"
                  "# ForgeM checks this content and never replaces a different file.\n"
                  "*\n")

MiB = 1 << 20
DEFAULT_CAPS = {"artifact": 64 * MiB, "record": 256 * MiB, "project": 1024 * MiB, "unpinned": 20}
STAGING_MARGIN = 16 * MiB
#: room kept in every record for its manifest
MANIFEST_ALLOWANCE = 1 * MiB
MANIFEST_LIMIT = MANIFEST_ALLOWANCE

RUN_OUTCOMES = ("stopped-by-user", "ran-to-limit", "engine-exited", "engine-crashed", "start-failed",
                "timed-out", "capture-limit", "interrupted")
VERDICTS = ("pass", "warn", "fail", "not-evaluated", "skip")
CLOCKS = ("host-monotonic", "host-wallclock", "renode-virtual", "instruction-order")
INDEXED_KINDS = ("uart", "semihosting-bytes")
RAW_SUFFIXES = {"execution-trace": ".trace", "peripheral-log": ".log"}
#: whole documents ForgeM writes once at the end of a run: kind -> (file name, clock)
DOCUMENTS = {assertions.OBSERVATIONS_KIND: (assertions.OBSERVATIONS_FILE, "host-monotonic")}
ARTIFACT_KINDS = (*INDEXED_KINDS, *RAW_SUFFIXES, *DOCUMENTS)
CATEGORIES = ("gdb-values", "trace", "peripheral-logs", "semihosting")

_RECORD_ID = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{6}$")
_OWN_TEMP = re.compile(r"^\.manifest\.json\.[0-9a-f]{8}\.tmp$")
_OLD_MANIFEST = re.compile(r"^manifest\.v\d+\.json$")


class RecordError(Exception):
    """A record operation was refused or failed (the message says why)."""


class RecordNotFound(RecordError):
    """No record has that id (or the id is not a record id)."""


class RecordingUnavailable(RecordError):
    """Recording cannot be done safely here (platform, filesystem or a ``.gitignore`` conflict)."""


class BudgetRefused(RecordError):
    """The project budget cannot hold another record; ``pinned_over`` when pinned records alone fill it."""

    def __init__(self, message: str, pinned_over: bool = False) -> None:
        super().__init__(message)
        self.pinned_over = pinned_over


# ------------------------------------------------------------------ caps
@dataclass(frozen=True)
class Caps:
    artifact: int = DEFAULT_CAPS["artifact"]
    record: int = DEFAULT_CAPS["record"]
    project: int = DEFAULT_CAPS["project"]
    unpinned: int = DEFAULT_CAPS["unpinned"]

    @property
    def staging_ceiling(self) -> int:
        """Staged bytes at which a run stops: ``min(artifact + 16 MiB, 2 × artifact)``."""
        return min(self.artifact + STAGING_MARGIN, 2 * self.artifact)

    @property
    def manifest_allowance(self) -> int:
        """Room kept in every record for its manifest: 1 MiB, or a quarter of a smaller record cap."""
        return min(MANIFEST_ALLOWANCE, self.record // 4)

    def to_dict(self) -> dict[str, int]:
        return {"artifact": self.artifact, "record": self.record, "project": self.project,
                "unpinned": self.unpinned}

    @classmethod
    def from_dict(cls, data: Any) -> tuple["Caps", list[str]]:
        """Validated caps; each invalid value is reported and replaced by its default."""
        notes: list[str] = []
        values = dict(DEFAULT_CAPS)
        if data is not None and not isinstance(data, dict):
            return cls(), ["caps are not an object; the defaults are used"]
        for key, value in (data or {}).items():
            if key not in values:
                notes.append(f"unknown cap {key!r} ignored")
            elif type(value) is not int or value <= 0 or (key != "unpinned" and value < 4096):
                notes.append(f"cap {key}={value!r} is invalid; {values[key]} is used")
            else:
                values[key] = value
        if not values["artifact"] <= values["record"] <= values["project"]:
            notes.append("caps must satisfy artifact ≤ record ≤ project; the defaults are used")
            values = dict(DEFAULT_CAPS)
        return cls(**values), notes


# -------------------------------------------------------------- manifest
def new_record_id(now: float | None = None) -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now)) + "-" + secrets.token_hex(3)


def _next_record_id(existing: list[str]) -> str:
    """A new id that sorts after every existing id of the same second, so ids order records
    by creation (retention deletes the oldest first).  Called under the budget lock.  An id
    from a later second (a clock that went back, a copied record) cannot be ordered and is
    left as it is."""
    for _wait in range(30):
        candidate = new_record_id()
        stamp = candidate[:16]
        same = [int(other[17:], 16) for other in existing if other[:16] == stamp]
        if not same:
            return candidate
        low = max(same) + 1
        if low <= 0xFFFFFF:
            return f"{stamp}-{low + secrets.randbelow(min(0x1000, 0x1000000 - low)):06x}"
        time.sleep(0.1)
    raise RecordError("could not choose a record id later than the existing ones; is the clock right?")


def validate_manifest(data: Any, record_id: str = "") -> list[str]:
    """Problems that make ``data`` an invalid schema-1 manifest (empty when valid)."""
    if not isinstance(data, dict):
        return ["the manifest is not a JSON object"]
    problems = []

    def kind(key, types, allow_none=False):
        value = data.get(key)
        if value is None and allow_none:
            return
        if not isinstance(value, types) or (types is int and isinstance(value, bool)):
            problems.append(f"{key} is missing or has the wrong type")

    if data.get("schema") != SCHEMA:
        schema = data.get("schema")
        if isinstance(schema, int) and not isinstance(schema, bool) and 0 <= schema < SCHEMA:
            problems.append(f"schema {schema} is older than {SCHEMA}, the first record schema; ForgeM has no "
                            "migration for it and keeps the record unchanged")
        else:
            problems.append(f"schema {schema!r} is not {SCHEMA}")
    kind("record_id", str)
    if record_id and data.get("record_id") != record_id:
        problems.append("record_id does not match the folder name")
    kind("complete", bool)
    kind("pinned", bool)
    for key in ("reserved_bytes", "project_disk_bytes"):
        if key in data and (type(data[key]) is not int or data[key] < 0):
            problems.append(f"{key} is not a nonnegative integer")
    if "engine_log_tail" in data:
        tail = data["engine_log_tail"]
        if not (isinstance(tail, dict) and isinstance(tail.get("lines"), list)
                and all(isinstance(line, str) and line.isprintable() for line in tail["lines"])):
            problems.append("engine_log_tail is not a list of printable lines")
    if data.get("run_outcome") is not None and data.get("run_outcome") not in RUN_OUTCOMES:
        problems.append(f"unknown run_outcome {data.get('run_outcome')!r}")
    if data.get("complete") is True and data.get("run_outcome") is None:
        problems.append("a finalized record has no run_outcome")
    if data.get("verdict") not in VERDICTS:
        problems.append(f"unknown verdict {data.get('verdict')!r}")
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list):
        problems.append("artifacts is not a list")
        return problems
    seen: set[str] = set()
    for number, artifact in enumerate(artifacts):
        where = f"artifact {number}"
        if not isinstance(artifact, dict):
            problems.append(f"{where} is not an object")
            continue
        if artifact.get("kind") not in ARTIFACT_KINDS:
            problems.append(f"{where} has unknown kind {artifact.get('kind')!r}")
        if artifact.get("clock") not in CLOCKS:
            problems.append(f"{where} has unknown clock {artifact.get('clock')!r}")
        raw_kind = artifact.get("kind")
        files = artifact.get("files")
        if not isinstance(files, list) or not files:
            problems.append(f"{where} lists no files")
            continue
        if isinstance(raw_kind, str) and raw_kind in RAW_SUFFIXES:
            if len(files) != 1 or not isinstance(files[0], dict) or files[0].get("path") != raw_kind + RAW_SUFFIXES[raw_kind]:
                problems.append(f"{where} does not use the expected raw artifact file")
            if artifact.get("complete") is True and artifact.get("flush_confirmed") is not True:
                problems.append(f"{where} is complete without a confirmed native flush")
            expected_clock = "instruction-order" if raw_kind == "execution-trace" else "renode-virtual"
            if artifact.get("clock") != expected_clock:
                problems.append(f"{where} must use the {expected_clock} clock")
        if isinstance(raw_kind, str) and raw_kind in DOCUMENTS:
            name, clock = DOCUMENTS[raw_kind]
            if len(files) != 1 or not isinstance(files[0], dict) or files[0].get("path") != name:
                problems.append(f"{where} does not use the expected file {name}")
            if artifact.get("clock") != clock:
                problems.append(f"{where} must use the {clock} clock")
        for entry in files:
            path = entry.get("path") if isinstance(entry, dict) else None
            try:
                fsafe.portable_component(path if isinstance(path, str) else "")
            except ValueError:
                problems.append(f"{where} names an unsafe file {path!r}")
                continue
            if path in seen or path in (MANIFEST, LOCK):
                problems.append(f"{where} names {path!r} twice or names a ForgeM control file")
            seen.add(path)
            size = entry.get("bytes")
            if type(size) is not int or size < 0:
                problems.append(f"{where} file {path} has an invalid size")
    if "assertions" in data:
        problems.extend(assertions.validate_block(data["assertions"]))
    return problems


def _dump(data: dict) -> bytes:
    return (json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def _dump_with_total(data: dict, other_bytes: int) -> bytes:
    """``data`` serialized with ``totals.bytes`` = ``other_bytes`` + the manifest's own size.

    The total includes the manifest itself (the record cap counts every file), so the size is
    settled in memory: only the digit count of the total can change the text's length."""
    total = other_bytes
    for _round in range(8):
        data["totals"] = {"bytes": total}
        text = _dump(data)
        if other_bytes + len(text) == total:
            return text
        total = other_bytes + len(text)
    raise RecordError("the manifest size did not settle")


def _hash_fd(fd: int) -> tuple[int, str]:
    digest, size = hashlib.sha256(), 0
    os.lseek(fd, 0, os.SEEK_SET)
    while True:
        chunk = os.read(fd, 1 << 20)
        if not chunk:
            return size, digest.hexdigest()
        size += len(chunk)
        digest.update(chunk)


# ------------------------------------------------------------ record info
@dataclass
class RecordInfo:
    record_id: str
    #: ``finalized``, ``active``, ``interrupted``, ``invalid`` or ``newer``
    state: str
    manifest: dict | None = None
    size: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def pinned(self) -> bool:
        return bool(self.manifest and self.manifest.get("pinned") is True)

    @property
    def run_outcome(self) -> str:
        return (self.manifest or {}).get("run_outcome") or ""

    @property
    def verdict(self) -> str:
        return (self.manifest or {}).get("verdict") or ""

    @property
    def truncated(self) -> bool:
        return any(not a.get("complete", False) for a in (self.manifest or {}).get("artifacts", []))

    def summary(self) -> dict[str, Any]:
        return {"id": self.record_id, "state": self.state, "size": self.size, "pinned": self.pinned,
                "run_outcome": self.run_outcome or None, "verdict": self.verdict or None,
                "truncated": self.truncated, "problems": list(self.problems)}


@dataclass
class Evaluation:
    """Assertions evaluated offline from a record's saved evidence."""

    record_id: str
    #: ``record``: the definitions stored at finalization; ``project``: the target's current ones
    source: str
    results: list[dict]
    verdict: str
    stored: list[dict] | None
    #: for ``record``: whether every status and observation equals the stored result
    reproduced: bool | None

    def to_dict(self) -> dict[str, Any]:
        return {"record_id": self.record_id, "source": self.source, "verdict": self.verdict,
                "reproduced": self.reproduced, "results": self.results}


@dataclass
class Integrity:
    record_id: str
    ok: bool
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.record_id, "ok": self.ok, "problems": self.problems, "notes": self.notes}


# ----------------------------------------------------------------- locks
def _flock(fd: int, exclusive: bool = True, wait: float = 0.0) -> bool:
    import fcntl
    mode = (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(fd, mode)
            return True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)


def _unlock(fd: int) -> None:
    import fcntl
    fcntl.flock(fd, fcntl.LOCK_UN)


# ----------------------------------------------------------------- store
class RecordStore:
    """The records of one project.  Use as a context manager; it holds directory descriptors."""

    def __init__(self, project_dir: str, create: bool = False) -> None:
        problem = fsafe.platform_problem()
        if problem:
            raise RecordingUnavailable(problem)
        self.project_dir = os.path.abspath(project_dir)
        self.root = fsafe.SafeDir.open_root(self.project_dir)
        self.state: fsafe.SafeDir | None = None
        self.sessions: fsafe.SafeDir | None = None
        try:
            if create:
                self.state = self.root.child(STATE_DIR, create=True)
                self.sessions = self.state.child(SESSIONS_DIR, create=True)
                self._ensure_gitignore()
            else:
                try:
                    self.state = self.root.child(STATE_DIR)
                    self.sessions = self.state.child(SESSIONS_DIR)
                except FileNotFoundError:
                    self.sessions = None
        except BaseException:
            self.close()
            raise

    # -------------------------------------------------------- housekeeping
    def close(self) -> None:
        for folder in (self.sessions, self.state, self.root):
            if folder is not None:
                folder.close()

    def __enter__(self) -> "RecordStore":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    @property
    def label(self) -> str:
        return os.path.join(self.project_dir, STATE_DIR, SESSIONS_DIR)

    def _ensure_gitignore(self) -> None:
        assert self.sessions is not None
        try:
            fd = self.sessions.create(GITIGNORE, 0o644)
        except FileExistsError:
            try:
                text = self.sessions.read(GITIGNORE, 65536)
            except (OSError, fsafe.UnsafeStorage) as exc:
                raise RecordingUnavailable(f"{self.label}/{GITIGNORE} cannot be checked ({exc}); ForgeM "
                                           "replaced nothing and records nothing") from exc
            if text != GITIGNORE_TEXT.encode():
                raise RecordingUnavailable(
                    f"{self.label}/{GITIGNORE} exists with content ForgeM did not write. ForgeM replaced nothing "
                    "and records nothing until it is removed or restored, because records could otherwise "
                    "be committed by accident")
            return
        try:
            os.write(fd, GITIGNORE_TEXT.encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        self.sessions.fsync()

    def gitignore_ok(self) -> bool:
        if self.sessions is None:
            return False
        try:
            return self.sessions.read(GITIGNORE, 65536) == GITIGNORE_TEXT.encode()
        except (OSError, fsafe.UnsafeStorage):
            return False

    # ------------------------------------------------------------- reading
    def record_ids(self) -> list[str]:
        if self.sessions is None:
            return []
        return [name for name in self.sessions.names() if _RECORD_ID.match(name)]

    def _open_record(self, record_id: str) -> fsafe.SafeDir:
        if not _RECORD_ID.match(record_id or ""):
            raise RecordNotFound(f"{record_id!r} is not a record id")
        if self.sessions is None:
            raise RecordNotFound(f"no record {record_id}: this project has no session records")
        try:
            return self.sessions.child(record_id)
        except FileNotFoundError:
            raise RecordNotFound(f"no record {record_id}") from None

    @staticmethod
    def _folder_size(folder: fsafe.SafeDir) -> int:
        total = 0
        for name in folder.names():
            try:
                info = folder.lstat(name)
            except FileNotFoundError:
                continue
            total += info.st_size
        return total

    @staticmethod
    def _lock_free(folder: fsafe.SafeDir) -> bool | None:
        """True when nobody holds the record lock, False when a live process does, None without a lock."""
        try:
            fd = folder.open_regular(LOCK)
        except FileNotFoundError:
            return None
        try:
            if _flock(fd, exclusive=True):
                _unlock(fd)
                return True
            return False
        finally:
            os.close(fd)

    def info(self, record_id: str) -> RecordInfo:
        with self._open_record(record_id) as folder:
            return self._info(record_id, folder)

    @contextmanager
    def open_verified_artifact(self, record_id: str, artifact_id: str, max_bytes: int,
                               check_cancel=lambda: None, expected_effective=None):
        """Yield the finalized artifact metadata and confined, hash-checked binary handles.

        The caller owns no descriptors and must finish reading within this context.
        Interrupted or active artifacts without final hashes are refused, not guessed.
        """
        with self._open_record(record_id) as folder, ExitStack() as stack:
            info = self._info(record_id, folder)
            if info.state != "finalized" or info.manifest is None:
                raise RecordError("artifact import requires a finalized schema-1 record")
            matches = [a for a in info.manifest["artifacts"] if a["id"] == artifact_id]
            if len(matches) != 1:
                raise RecordError("artifact identity is absent or ambiguous")
            artifact = matches[0]
            effective = info.manifest.get("effective", {})
            if expected_effective is not None and effective != expected_effective:
                raise RecordError("recording permissions changed before import")
            if sum(entry["bytes"] for entry in artifact["files"]) > max_bytes:
                raise RecordError("artifact exceeds the import byte limit")
            handles, signatures = {}, {}
            for entry in artifact["files"]:
                check_cancel()
                name = entry["path"]
                fd = folder.open_regular(name, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
                handle = stack.enter_context(os.fdopen(fd, "rb"))
                stat = os.fstat(fd)
                if stat.st_size != entry["bytes"]:
                    raise RecordError("artifact size differs from its manifest")
                digest = hashlib.sha256()
                remaining = entry["bytes"]
                while remaining:
                    check_cancel()
                    chunk = handle.read(min(remaining, 65536))
                    if not chunk:
                        raise RecordError("artifact ended during integrity verification")
                    digest.update(chunk)
                    remaining -= len(chunk)
                if handle.read(1) or digest.hexdigest() != entry.get("sha256"):
                    raise RecordError("artifact hash differs from its manifest")
                handle.seek(0)
                handles[name] = handle
                signatures[name] = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

            def check_unchanged():
                check_cancel()
                for name, handle in handles.items():
                    for stat in (os.fstat(handle.fileno()), folder.lstat(name)):
                        if signatures[name] != (stat.st_dev, stat.st_ino, stat.st_size,
                                                stat.st_mtime_ns, stat.st_ctime_ns):
                            raise RecordError("artifact changed during import")
                current = self._info(record_id, folder)
                if (current.state != "finalized" or current.manifest.get("effective", {}) != effective or
                        [entry for entry in current.manifest["artifacts"] if entry["id"] == artifact_id] != matches):
                    raise RecordError("artifact metadata changed during import")

            check_unchanged()
            yield artifact, handles
            check_unchanged()

    def _info(self, record_id: str, folder: fsafe.SafeDir) -> RecordInfo:
        size = self._folder_size(folder)
        lock_free = self._lock_free(folder)
        try:
            raw = folder.read(MANIFEST, MANIFEST_LIMIT)
        except FileNotFoundError:
            state = "active" if lock_free is False else "interrupted"
            return RecordInfo(record_id, state, None, size, ["manifest.json is missing"])
        except (OSError, fsafe.UnsafeStorage) as exc:
            return RecordInfo(record_id, "invalid", None, size, [f"manifest.json cannot be read: {exc}"])
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            return RecordInfo(record_id, "invalid", None, size, [f"manifest.json is not valid JSON ({exc})"])
        if isinstance(data, dict) and isinstance(data.get("schema"), int) and data["schema"] > SCHEMA:
            return RecordInfo(record_id, "newer", data, size,
                              [f"schema {data['schema']} is newer than this ForgeM reads ({SCHEMA}); read-only"])
        problems = validate_manifest(data, record_id)
        if problems:
            return RecordInfo(record_id, "invalid", data if isinstance(data, dict) else None, size, problems)
        if data["complete"]:
            state = "finalized"
        else:
            state = "active" if lock_free is False else "interrupted"
        return RecordInfo(record_id, state, data, size)

    def list(self) -> list[RecordInfo]:
        found = []
        for record_id in self.record_ids():
            try:
                found.append(self.info(record_id))
            except (OSError, RecordError) as exc:
                found.append(RecordInfo(record_id, "invalid", None, 0, [str(exc)]))
        return found

    def check(self, record_id: str) -> Integrity:
        """Hash every listed file and check every UART index.  Reads only."""
        with self._open_record(record_id) as folder:
            info = self._info(record_id, folder)
            if info.state in ("invalid", "newer") or info.manifest is None:
                return Integrity(record_id, False, list(info.problems) or ["no readable manifest"])
            result = Integrity(record_id, True)
            if info.state == "active":
                result.notes.append("the record is still being written; checked as it is now")
            if info.state == "interrupted":
                result.notes.append("the record was interrupted and never finalized")
            listed = {MANIFEST, LOCK}
            for artifact in info.manifest["artifacts"]:
                contents: dict[str, bytes] = {}
                for entry in artifact["files"]:
                    name = entry["path"]
                    listed.add(name)
                    try:
                        fd = folder.open_regular(name)
                    except (OSError, fsafe.UnsafeStorage) as exc:
                        result.problems.append(f"{name}: {exc}")
                        continue
                    try:
                        size, digest = _hash_fd(fd)
                        if artifact["kind"] in INDEXED_KINDS and size <= info.manifest.get("caps", {}).get(
                                "artifact", DEFAULT_CAPS["artifact"]) + MANIFEST_ALLOWANCE:
                            os.lseek(fd, 0, os.SEEK_SET)
                            contents[name] = _read_all(fd)
                    finally:
                        os.close(fd)
                    if info.state == "finalized":
                        if size != entry["bytes"]:
                            result.problems.append(f"{name}: {size} bytes, the manifest says {entry['bytes']}")
                        if entry.get("sha256") != digest:
                            result.problems.append(f"{name}: SHA-256 does not match the manifest")
                bins = [n for n in contents if n.endswith(".bin")]
                idxs = [n for n in contents if n.endswith(".idx")]
                if bins and idxs:
                    uart = read_uart(contents[bins[0]], contents[idxs[0]])
                    result.problems.extend(f"{artifact['id']}: {p}" for p in uart.problems)
                    if uart.partial_entry_bytes:
                        result.notes.append(f"{artifact['id']}: {uart.partial_entry_bytes} bytes of an "
                                            "incomplete index entry were ignored")
                    if info.state == "finalized" and uart.unindexed_tail_bytes != artifact.get(
                            "unindexed_tail_bytes", 0):
                        result.problems.append(f"{artifact['id']}: {uart.unindexed_tail_bytes} unindexed bytes, "
                                               f"the manifest says {artifact.get('unindexed_tail_bytes', 0)}")
                if not artifact.get("complete", False):
                    result.notes.append(f"{artifact['id']} is truncated or incomplete; it is never shown as complete")
            for name in folder.names():
                if name not in listed and not _OWN_TEMP.match(name) and not _OLD_MANIFEST.match(name):
                    result.notes.append(f"{name} is in the record folder but not in the manifest")
            result.ok = not result.problems
            return result

    def evaluate(self, record_id: str, definitions: list[dict] | None = None) -> Evaluation:
        """Evaluate assertions offline from the saved files.  Reads only.

        ``definitions`` ``None`` means the definitions stored in the record when it was finalized;
        their results must then equal the stored ones (``reproduced``)."""
        with self._open_record(record_id) as folder:
            info = self._info(record_id, folder)
            if info.manifest is None or info.state in ("invalid", "newer"):
                raise RecordError(f"record {record_id} is {info.state}: {'; '.join(info.problems)}")
            manifest = info.manifest
            stored = manifest.get("assertions")
            if definitions is None:
                if not stored:
                    return Evaluation(record_id, "record", [], "not-evaluated", None, None)
                definitions = stored["definitions"]
                source = "record"
            else:
                source = "project"
            results = assertions.evaluate(definitions, manifest, lambda path, limit: folder.read(path, limit))
            verdict = assertions.verdict_of(results)
            reproduced = None
            if source == "record":
                reproduced = assertions.comparable(results) == assertions.comparable(stored["results"])
            return Evaluation(record_id, source, results, verdict, stored["results"] if stored else None,
                              reproduced)

    # ------------------------------------------------------------ changing
    def _budget_lock(self, wait: float = 15.0) -> int:
        assert self.sessions is not None
        try:
            fd = self.sessions.create(BUDGET_LOCK)
        except FileExistsError:
            fd = self.sessions.open_regular(BUDGET_LOCK, os.O_RDWR)
        if not _flock(fd, exclusive=True, wait=wait):
            os.close(fd)
            raise RecordError("another ForgeM process is changing this project's records; try again")
        return fd

    def _release_budget(self, fd: int) -> None:
        _unlock(fd)
        os.close(fd)

    def set_pinned(self, record_id: str, pinned: bool) -> RecordInfo:
        if self.sessions is None:
            raise RecordNotFound(f"no record {record_id}: this project has no session records")
        budget = self._budget_lock()
        try:
            with self._open_record(record_id) as folder:
                info = self._info(record_id, folder)
                if info.state not in ("finalized", "interrupted"):
                    raise RecordError(f"record {record_id} is {info.state}; it can be pinned or unpinned only "
                                      "when finalized or interrupted")
                assert info.manifest is not None
                info.manifest["pinned"] = pinned
                folder.write_atomic(MANIFEST, _dump(info.manifest))
                return self._info(record_id, folder)
        finally:
            self._release_budget(budget)

    def delete(self, record_id: str) -> list[str]:
        """Delete one unpinned, finalized or interrupted record.  Returns names left in place."""
        if self.sessions is None:
            raise RecordNotFound(f"no record {record_id}: this project has no session records")
        budget = self._budget_lock()
        try:
            return self._delete(record_id, allow_interrupted=True)
        finally:
            self._release_budget(budget)

    def _delete(self, record_id: str, allow_interrupted: bool) -> list[str]:
        assert self.sessions is not None
        with self._open_record(record_id) as folder:
            info = self._info(record_id, folder)
            if info.state == "active":
                raise RecordError(f"record {record_id} is being recorded; stop that run first")
            if info.state in ("invalid", "newer") or info.manifest is None:
                raise RecordError(f"record {record_id} has no valid manifest; ForgeM cannot tell which files are "
                                  "its own and deletes nothing")
            if info.state == "interrupted" and not allow_interrupted:
                raise RecordError(f"record {record_id} was interrupted; it is never deleted automatically")
            if info.pinned:
                raise RecordError(f"record {record_id} is pinned; unpin it first")
            lock = folder.open_regular(LOCK, os.O_RDWR) if folder.exists(LOCK) else -1
            try:
                if lock >= 0 and not _flock(lock, exclusive=True):
                    raise RecordError(f"record {record_id} is being recorded; stop that run first")
                owned = {entry["path"] for artifact in info.manifest["artifacts"] for entry in artifact["files"]}
                for name in folder.names():
                    if name in owned or _OWN_TEMP.match(name) or _OLD_MANIFEST.match(name):
                        folder.unlink(name, missing_ok=True)
                folder.unlink(MANIFEST, missing_ok=True)
                folder.unlink(LOCK, missing_ok=True)
                folder.fsync()
                left = folder.names()
            finally:
                if lock >= 0:
                    os.close(lock)
        if left:
            return left
        try:
            self.sessions.rmdir(record_id)
        except OSError as exc:
            if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
                with self.sessions.child(record_id) as folder:
                    return folder.names()
            raise
        self.sessions.fsync()
        return []

    def recover(self, record_id: str) -> RecordInfo:
        """Finalize an interrupted record from the files present, as ``by: recovery``.  Deletes nothing."""
        if self.sessions is None:
            raise RecordNotFound(f"no record {record_id}: this project has no session records")
        budget = self._budget_lock()
        try:
            with self._open_record(record_id) as folder:
                info = self._info(record_id, folder)
                if info.state != "interrupted" or info.manifest is None:
                    raise RecordError(f"record {record_id} is {info.state}; only an interrupted record with a "
                                      "readable manifest can be finalized by recovery")
                lock = folder.open_regular(LOCK, os.O_RDWR) if folder.exists(LOCK) else -1
                try:
                    if lock >= 0 and not _flock(lock, exclusive=True):
                        raise RecordError(f"record {record_id} is being recorded")
                    manifest = info.manifest
                    for artifact in manifest["artifacts"]:
                        contents = {}
                        for entry in artifact["files"]:
                            try:
                                fd = folder.open_regular(entry["path"])
                            except FileNotFoundError:
                                entry.update(bytes=0, sha256=None, missing=True)
                                continue
                            try:
                                entry["bytes"], entry["sha256"] = _hash_fd(fd)
                                if artifact["kind"] in INDEXED_KINDS:
                                    os.lseek(fd, 0, os.SEEK_SET)
                                    contents[entry["path"]] = _read_all(fd)
                            finally:
                                os.close(fd)
                        bins = [n for n in contents if n.endswith(".bin")]
                        idxs = [n for n in contents if n.endswith(".idx")]
                        if bins and idxs:
                            uart = read_uart(contents[bins[0]], contents[idxs[0]])
                            artifact["unindexed_tail_bytes"] = uart.unindexed_tail_bytes
                            artifact["stored_bytes"] = sum(c.length for c in uart.chunks)
                        artifact["complete"] = False
                        artifact["dropped_bytes"] = None
                    manifest["complete"] = True
                    manifest["run_outcome"] = manifest.get("run_outcome") or "interrupted"
                    manifest["verdict"] = "not-evaluated"
                    manifest["finalization"] = {"by": "recovery", "utc": _utc()}
                    manifest.pop("reserved_bytes", None)
                    manifest.pop("project_disk_bytes", None)
                    others = self._folder_size(folder) - folder.lstat(MANIFEST).st_size
                    folder.write_atomic(MANIFEST, _dump_with_total(manifest, others))
                    return self._info(record_id, folder)
                finally:
                    if lock >= 0:
                        os.close(lock)
        finally:
            self._release_budget(budget)

    # ---------------------------------------------------------- budget
    def _usage(self) -> tuple[int, int, list[RecordInfo]]:
        """(bytes counted against the budget, bytes of pinned records, every record)."""
        records = self.list()
        used = pinned = 0
        for record in records:
            size = record.size
            if record.state == "active" and record.manifest:
                size = max(size, int(record.manifest.get("reserved_bytes") or 0))
            used += size
            if record.pinned:
                pinned += size
        return used, pinned, records

    def _retention(self, caps: Caps, need: int = 0) -> tuple[list[str], list[str]]:
        """Delete the oldest finalized, unpinned, intact records beyond the count, and until ``need``
        more bytes fit the project budget.  Returns (deleted ids, notes)."""
        used, _pinned, records = self._usage()
        candidates = [r for r in records if r.state == "finalized" and not r.pinned]
        deleted, notes = [], []
        excess = max(0, len(candidates) - caps.unpinned)
        for record in sorted(candidates, key=lambda r: r.record_id):
            if excess <= 0 and used + need <= caps.project:
                break
            integrity = self.check(record.record_id)
            if not integrity.ok:
                notes.append(f"record {record.record_id} failed its integrity check and is kept")
                continue
            left = self._delete(record.record_id, allow_interrupted=False)
            if left:
                notes.append(f"record {record.record_id} holds files ForgeM did not create and was left in place: "
                             + ", ".join(left))
                continue
            deleted.append(record.record_id)
            used -= record.size
            excess -= 1
        return deleted, notes

    def apply_retention(self, caps: Caps) -> tuple[list[str], list[str]]:
        if self.sessions is None:
            return [], []
        budget = self._budget_lock()
        try:
            return self._retention(caps)
        finally:
            self._release_budget(budget)

    # ---------------------------------------------------------- recording
    def _check_disk_room(self, reserve: int, records: list[RecordInfo]) -> None:
        """The project disk must hold this reservation plus every active one in this project.

        Staging takes no disk (the recorder reads engine output through pipes), so only the
        project's filesystem is checked.  This is admission control for ForgeM runs of this
        project; other programs can still fill the disk, which a run then reports as an I/O error."""
        assert self.sessions is not None
        needed = reserve
        for record in records:
            if record.state != "active" or record.manifest is None:
                continue
            if "project_disk_bytes" not in record.manifest:
                raise BudgetRefused("an active recording has no disk-space reservation; wait for it to finish")
            needed += record.manifest["project_disk_bytes"]
        free = os.fstatvfs(self.sessions.fd)
        if free.f_bavail * free.f_frsize < needed:
            raise BudgetRefused("the project disk cannot hold the requested recording and active reservations")

    def begin(self, caps: Caps, artifacts: int, header: dict, document_bytes: int = 0) -> "ActiveRecord":
        """Reserve the worst case, then create the record folder, its lock and its first manifest.

        Raises :class:`BudgetRefused` when the project budget cannot hold it without deleting
        pinned, interrupted or damaged records, and :class:`RecordingUnavailable` when the storage
        is not safe for recording."""
        assert self.sessions is not None, "open the store with create=True to record"
        problem = fsafe.filesystem_problem(self.label)
        if problem:
            raise RecordingUnavailable(problem)
        reserve = min(caps.record, max(1, artifacts) * caps.artifact + caps.manifest_allowance + document_bytes)
        budget = self._budget_lock()
        try:
            used, pinned, records = self._usage()
            if pinned + reserve > caps.project:
                raise BudgetRefused(
                    f"pinned records use {pinned // MiB} MiB of the {caps.project // MiB} MiB project budget, so a new "
                    f"record (up to {reserve // MiB} MiB) does not fit. ForgeM never deletes pinned records; unpin or "
                    "delete some, or run without recording", pinned_over=True)
            if used + reserve > caps.project:
                self._retention(caps, need=reserve)
                used, _, records = self._usage()
            if used + reserve > caps.project:
                raise BudgetRefused(
                    f"records use {used // MiB} MiB of the {caps.project // MiB} MiB project budget; the rest is "
                    "pinned, interrupted, damaged or being recorded and is never deleted automatically. Delete "
                    "records with 'forgem records', or run without recording")
            project_disk_bytes = reserve + caps.manifest_allowance
            self._check_disk_room(project_disk_bytes, records)
            for _attempt in range(16):
                record_id = _next_record_id(self.record_ids())
                try:
                    folder = self.sessions.make_child(record_id)
                    break
                except FileExistsError:
                    continue
            else:
                raise RecordError("could not choose a new record id")
            self.sessions.fsync()
            lock = -1
            try:
                lock = folder.create(LOCK)
                if not _flock(lock, exclusive=True):
                    raise RecordError("the new record's lock is held by another process")
                manifest = {"schema": SCHEMA, "record_id": record_id, "created_utc": _utc(), **header,
                            "run_outcome": None, "complete": False, "finalization": None,
                            "verdict": "not-evaluated", "pinned": False, "artifacts": [],
                            "caps": caps.to_dict(), "reserved_bytes": reserve,
                            "project_disk_bytes": project_disk_bytes, "totals": {"bytes": 0}}
                folder.write_atomic(MANIFEST, _dump(manifest))
            except BaseException:
                if lock >= 0:
                    os.close(lock)
                folder.close()
                raise
            return ActiveRecord(self, folder, record_id, lock, manifest, caps)
        finally:
            self._release_budget(budget)


def _read_all(fd: int) -> bytes:
    chunks = []
    while True:
        chunk = os.read(fd, 1 << 20)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


@dataclass
class _Stream:
    artifact: dict
    writer: UartWriter | RawWriter


class RawWriter:
    """Bounded promotion of a raw, engine-native file without a ForgeM time index."""

    def __init__(self, fd: int, cap: int, room) -> None:
        self.fd, self.cap, self.room = fd, cap, room
        self.stored = self.staged = self.dropped = self.filtered = 0
        self.source_available = True
        self.flushed = False

    @property
    def size(self) -> int:
        return self.stored

    @property
    def complete(self) -> bool:
        return self.source_available and self.flushed and self.dropped == 0

    def append(self, data: bytes) -> None:
        keep = max(0, min(len(data), self.cap - self.size, self.room()))
        view = memoryview(data)[:keep]
        while view:
            view = view[os.write(self.fd, view):]
        self.stored += keep
        self.staged += len(data)
        self.dropped += len(data) - keep

    def drop(self, count: int) -> None:
        self.staged += count
        self.dropped += count

    def exclude(self, count: int) -> None:
        self.staged += count
        self.filtered += count

    def close(self) -> None:
        if self.fd >= 0:
            try:
                os.fsync(self.fd)
            finally:
                os.close(self.fd)
                self.fd = -1


class ActiveRecord:
    """A record being written.  Add artifacts before the engine starts, then :meth:`finalize`."""

    def __init__(self, store: RecordStore, folder: fsafe.SafeDir, record_id: str, lock_fd: int,
                 manifest: dict, caps: Caps) -> None:
        self.store, self.folder, self.record_id = store, folder, record_id
        self.manifest, self.caps = manifest, caps
        self._lock = lock_fd
        self.streams: dict[str, _Stream] = {}
        self.finalized = False

    def _stored(self) -> int:
        return sum(stream.writer.size for stream in self.streams.values())

    def _room(self) -> int:
        return self.caps.record - self.caps.manifest_allowance - self._stored()

    def add_stream(self, artifact_id: str, kind: str, source: str, clock: str = "host-monotonic") -> UartWriter:
        """A lossless byte stream (``uart`` or ``semihosting-bytes``) stored as ``<prefix>-<id>.bin/.idx``."""
        if kind not in INDEXED_KINDS or clock not in CLOCKS:
            raise ValueError(f"unknown artifact kind {kind!r} or clock {clock!r}")
        prefix = "uart" if kind == "uart" else "semihosting"
        name = fsafe.portable_component(f"{prefix}-{artifact_id}")
        if name in self.streams:
            raise ValueError(f"artifact {name} already exists")
        bin_fd = self.folder.create(name + ".bin")
        idx_fd = self.folder.create(name + ".idx")
        writer = UartWriter(bin_fd, idx_fd, self.caps.artifact, room=self._room)
        artifact = {"id": name, "kind": kind, "source": source, "clock": clock,
                    "files": [{"path": name + ".bin", "bytes": 0, "sha256": None},
                              {"path": name + ".idx", "bytes": 0, "sha256": None}],
                    "complete": False, "dropped_bytes": 0, "unindexed_tail_bytes": 0}
        self._register(name, artifact, writer)
        return writer

    def add_raw(self, kind: str, source: str, clock: str, provenance: dict) -> RawWriter:
        """Create a raw artifact using a fixed filename within the confined record."""
        if kind not in RAW_SUFFIXES or clock not in CLOCKS:
            raise ValueError(f"unknown raw artifact kind {kind!r} or clock {clock!r}")
        path = kind + RAW_SUFFIXES[kind]
        writer = RawWriter(self.folder.create(path), self.caps.artifact, self._room)
        artifact = {"id": kind, "kind": kind, "source": source, "clock": clock, "provenance": provenance,
                    "files": [{"path": path, "bytes": 0, "sha256": None}], "complete": False, "dropped_bytes": 0}
        self._register(kind, artifact, writer)
        return writer

    def add_document(self, kind: str, data: bytes, limit: int) -> bool:
        """Write a whole document artifact (``gdb-observations``) once; ``False`` when it did not fit.

        A document that does not fit is listed as incomplete with nothing stored; it is never cut."""
        if kind not in DOCUMENTS:
            raise ValueError(f"unknown document kind {kind!r}")
        name, clock = DOCUMENTS[kind]
        writer = RawWriter(self.folder.create(name), min(limit, self.caps.artifact), self._room)
        if len(data) <= min(writer.cap, self._room()):
            writer.append(data)
        else:
            writer.drop(len(data))
        writer.flushed = True
        artifact = {"id": kind, "kind": kind, "source": "gdb", "clock": clock,
                    "files": [{"path": name, "bytes": 0, "sha256": None}], "complete": False, "dropped_bytes": 0}
        self._register(kind, artifact, writer)
        return writer.dropped == 0

    def _register(self, name: str, artifact: dict, writer: UartWriter | RawWriter) -> None:
        self.streams[name] = _Stream(artifact, writer)
        self.manifest["artifacts"].append(artifact)
        self.folder.write_atomic(MANIFEST, _dump(self.manifest))

    def finalize(self, run_outcome: str, verdict: str = "not-evaluated", extra: dict | None = None,
                 checks: list[dict] | None = None) -> RecordInfo:
        """The commit point: ``fsync`` every artifact, then replace the manifest atomically.

        An artifact is ``complete`` only when no byte the engine produced was dropped.  With
        ``checks`` (resolved assertion definitions) the assertions are evaluated from the files
        just written, by the same code ``forgem records check`` runs later, and give the verdict."""
        if run_outcome not in RUN_OUTCOMES or verdict not in VERDICTS:
            raise ValueError(f"unknown run outcome {run_outcome!r} or verdict {verdict!r}")
        if self.finalized:
            raise RecordError("the record is already finalized")
        for stream in self.streams.values():
            writer = stream.writer
            writer.close()
            artifact = stream.artifact
            for entry in artifact["files"]:
                fd = self.folder.open_regular(entry["path"])
                try:
                    entry["bytes"], entry["sha256"] = _hash_fd(fd)
                finally:
                    os.close(fd)
            artifact.update(stored_bytes=writer.stored, staged_bytes=writer.staged if writer.source_available else None,
                            dropped_bytes=writer.dropped if writer.source_available else None,
                            complete=writer.complete)
            if isinstance(writer, RawWriter) and artifact["kind"] in RAW_SUFFIXES:
                artifact.update(filtered_bytes=writer.filtered, flush_confirmed=writer.flushed)
            elif isinstance(writer, UartWriter):
                artifact.update(chunks=writer.entries, unindexed_tail_bytes=0)
        manifest = self.manifest
        manifest.update(extra or {})
        if checks is not None:
            results = assertions.evaluate(checks, manifest, lambda path, limit: self.folder.read(path, limit))
            manifest["assertions"] = assertions.block(checks, results, "recorder")
            verdict = assertions.verdict_of(results)
        if run_outcome in ("engine-crashed", "start-failed"):
            verdict = "fail"
        elif run_outcome in ("timed-out", "capture-limit") and verdict == "pass":
            verdict = "warn"
        manifest.update(run_outcome=run_outcome, verdict=verdict, complete=True,
                        finalization={"by": "recorder", "utc": _utc()})
        manifest.pop("reserved_bytes", None)
        manifest.pop("project_disk_bytes", None)
        others = self.store._folder_size(self.folder) - self.folder.lstat(MANIFEST).st_size
        self.folder.write_atomic(MANIFEST, _dump_with_total(manifest, others))
        self.finalized = True
        info = self.store._info(self.record_id, self.folder)
        self.release()
        return info

    def release(self) -> None:
        """Drop the lock (a record not finalized is then *interrupted*)."""
        for stream in self.streams.values():
            try:
                stream.writer.close()
            except OSError:
                pass
        if self._lock >= 0:
            os.close(self._lock)
            self._lock = -1
        self.folder.close()


def describe(info: RecordInfo) -> str:
    """One line for lists: state, outcome, verdict, size, pinned, truncation."""
    parts = [info.state]
    if info.run_outcome:
        parts.append(info.run_outcome)
    if info.verdict and info.state == "finalized":
        parts.append(f"verdict {info.verdict}")
    parts.append(f"{info.size} bytes")
    if info.pinned:
        parts.append("pinned")
    if info.truncated and info.state == "finalized":
        parts.append("truncated")
    return ", ".join(parts)


__all__ = ["ActiveRecord", "BudgetRefused", "Caps", "Integrity", "RecordError", "RecordInfo", "RecordNotFound",
           "RecordStore", "RecordingUnavailable", "describe", "validate_manifest"]
