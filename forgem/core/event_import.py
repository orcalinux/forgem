"""Read-only, bounded adapters for finalized ADR 0011 artifacts.

Register on an EventSession before subscribing; run on a caller-owned worker.
The importer starts no engine, thread, persistent writer or query index.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum

from forgem.core import assertions, records
from forgem.core.events import (
    ArtifactRef, BulkBlock, Cancelled, CancelToken, Clock, Event, EventError,
    EventSession, PayloadSchema, Producer, ProducerPolicy, Provenance, Quality,
    Shape, Source, StreamDescriptor, StreamLimits, StreamStatus,
)
from forgem.core.retrace import TraceFormatError, TraceReader
from forgem.core.uartstore import ENTRY, MAGIC

MAX_ARTIFACT_BYTES = 256 << 20
MAX_LINE = 16384
MAX_RECORDS = 50_000_000
TRACE_BLOCK_RECORDS = 4096
_U64 = (1 << 64) - 1
_KINDS = {
    "uart": ("uart", "host-monotonic", "ns", "observed", None),
    "semihosting-bytes": ("semihosting", "host-monotonic", "ns", "observed", "semihosting"),
    "execution-trace": ("trace.execution", "instruction-order", "ordinal", "executed", "trace"),
    "peripheral-log": ("peripheral", "renode-virtual", "ns", "observed", "peripheral-logs"),
    "gdb-observations": ("gdb", "host-monotonic", "ns", "observed", "gdb-values"),
}


class ImportIssue(str, Enum):
    MALFORMED = "malformed"
    UNSUPPORTED = "unsupported"
    TRUNCATED = "truncated"
    INTEGRITY = "integrity"
    LIMIT = "limit"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class ImportRefused(ValueError):
    def __init__(self, issue: ImportIssue, message: str):
        super().__init__(message)
        self.issue = issue


@dataclass(frozen=True)
class ImportReport:
    status: StreamStatus
    records_read: int
    malformed_records: int
    issues: tuple[ImportIssue, ...]
    source_complete: bool
    source_dropped_bytes: int | None

    @property
    def complete(self) -> bool:
        return self.source_complete and not self.issues and self.status.reason == "completed"


def _uint(value, maximum=_U64):
    return type(value) is int and 0 <= value <= maximum


def _require(condition, message):
    if not condition:
        raise ImportRefused(ImportIssue.MALFORMED, message)


def _format(artifact):
    kind = artifact["kind"]
    provenance = artifact.get("provenance")
    if kind == "execution-trace":
        if not isinstance(provenance, dict) or type(provenance.get("format_version")) is not int or \
                provenance["format_version"] != 5 or \
                provenance.get("format") not in ("PC", "PCAndOpcode") or provenance.get("binary") is not True or \
                provenance.get("compressed") is not False:
            raise ImportRefused(ImportIssue.UNSUPPORTED, "expected uncompressed ReTrace v5 with PCs")
    if kind == "peripheral-log":
        if not isinstance(provenance, dict) or provenance.get("renode_version") != "1.17.1" or \
                provenance.get("format") != "renode-log-both":
            raise ImportRefused(ImportIssue.UNSUPPORTED, "expected the Renode 1.17.1 Both log format")


class ArtifactImporter:
    """One pausable producer. Register, subscribe, then call run once off the GUI thread."""

    def __init__(self, store: records.RecordStore, record_id: str, artifact_id: str,
                 session: EventSession, cancel: CancelToken | None = None):
        try:
            info = store.info(record_id)
        except (ValueError, OSError, records.RecordError, RecursionError, TypeError):
            raise ImportRefused(ImportIssue.INTEGRITY, "record manifest could not be safely read") from None
        if info.state != "finalized" or info.manifest is None or type(info.manifest.get("schema")) is not int or \
                info.manifest["schema"] != 1:
            raise ImportRefused(ImportIssue.INTEGRITY, "import requires a finalized schema-1 record")
        matches = [a for a in info.manifest["artifacts"] if a.get("id") == artifact_id]
        if len(matches) != 1 or matches[0]["kind"] not in _KINDS:
            raise ImportRefused(ImportIssue.UNSUPPORTED, "unsupported artifact identity")
        self.artifact = artifact = matches[0]
        _require(type(artifact.get("complete")) is bool and
                 (artifact.get("dropped_bytes") is None or _uint(artifact["dropped_bytes"])),
                 "invalid artifact completeness counters")
        effective = info.manifest.get("effective", {})
        _require(isinstance(effective, dict), "invalid manifest recording permissions")
        self._effective = effective
        self.values_authorized = effective.get("gdb-values") is True
        _format(artifact)
        self.store, self.record_id, self.artifact_id = store, record_id, artifact_id
        self.cancel = cancel if cancel is not None else CancelToken()
        self.records_read = self.malformed = 0
        self.issues: set[ImportIssue] = set()
        self._ran = False
        kind = artifact["kind"]
        category, domain, unit, semantic, privacy = _KINDS[kind]
        _require(artifact.get("clock") == domain, "artifact clock does not match its supported format")
        files = artifact["files"]
        if sum(entry["bytes"] for entry in files) > MAX_ARTIFACT_BYTES:
            raise ImportRefused(ImportIssue.LIMIT, "artifact exceeds the import byte limit")
        if kind in records.INDEXED_KINDS:
            names = {entry["path"] for entry in files}
            _require(len(files) == 2 and names == {artifact_id + ".bin", artifact_id + ".idx"},
                     "invalid indexed artifact file set")
            _require(_uint(artifact.get("unindexed_tail_bytes", 0)) and
                     ("chunks" not in artifact or _uint(artifact["chunks"])),
                     "invalid indexed artifact counters")
        try:
            refs = tuple(ArtifactRef(kind, entry["path"], entry["sha256"]) for entry in files)
            clock = Clock(domain, f"{record_id}/{artifact_id}", unit)
            descriptor = StreamDescriptor(
                artifact_id, session.session_id, Source("record", artifact["source"]),
                Producer("forgem.import.artifact", 1),
                Shape.BULK_BLOCK if kind == "execution-trace" else Shape.EVENT, category,
                PayloadSchema(category, 1), clock,
                Provenance("imported", f"ADR 0011 {kind} artifact", represents=semantic),
                privacy_category=privacy, artifact_refs=refs, loss_measurable=False,
                loss_reason="source-side omissions before the recorder observed data are not measurable",
                limits=StreamLimits(max_item_bytes=65536))
        except (KeyError, EventError, ValueError, TypeError):
            raise ImportRefused(ImportIssue.MALFORMED, "invalid artifact descriptor") from None
        self.writer = session.open_stream(descriptor, ProducerPolicy.PAUSABLE, cancel=self.cancel)

    def _check(self):
        self.cancel.raise_if_cancelled()
        if self.writer.status().state != "open":
            raise Cancelled("event stream closed")

    def _publish(self, item):
        self._check()
        result = self.writer.write(item)
        if not result.accepted:
            self._check()
            raise ImportRefused(ImportIssue.REJECTED, "event core refused an imported item")

    def run(self) -> ImportReport:
        if self._ran:
            raise RuntimeError("an artifact importer is single-use")
        self._ran = True
        artifact = self.artifact
        dropped = artifact.get("dropped_bytes")
        source_complete = artifact.get("complete") is True and dropped == 0
        if not source_complete:
            self.issues.add(ImportIssue.TRUNCATED)
            self.writer.report_truncated(0, dropped if _uint(dropped) else 0)
        try:
            with self.store.open_verified_artifact(self.record_id, self.artifact_id,
                                                   MAX_ARTIFACT_BYTES, self._check,
                                                   expected_effective=self._effective) as (verified, handles):
                if verified != artifact:
                    raise ImportRefused(ImportIssue.INTEGRITY, "artifact manifest changed before import")
                kind = artifact["kind"]
                if kind in records.INDEXED_KINDS:
                    self._indexed(handles)
                elif kind == "execution-trace":
                    self._trace(next(iter(handles.values())))
                elif kind == "peripheral-log":
                    self._peripheral(next(iter(handles.values())))
                else:
                    self._gdb(next(iter(handles.values())))
        except Cancelled:
            self.issues.add(ImportIssue.CANCELLED)
            self.writer.close("cancelled")
        except ImportRefused as error:
            self.issues.add(error.issue)
            self.writer.fail(str(error))
        except (records.RecordError, OSError):
            self.issues.add(ImportIssue.INTEGRITY)
            self.writer.fail("artifact could not be read and integrity-checked")
        except (EventError, ValueError, RecursionError, OverflowError):
            self.issues.add(ImportIssue.MALFORMED)
            self.writer.fail("artifact contains an invalid event representation")
        else:
            self.writer.close("truncated" if self.issues else "completed")
        return ImportReport(self.writer.status(), self.records_read, self.malformed,
                            tuple(sorted(self.issues, key=lambda issue: issue.value)), source_complete,
                            dropped if _uint(dropped) else None)

    def _indexed(self, handles):
        bin_name = next(name for name in handles if name.endswith(".bin"))
        index = next(handle for name, handle in handles.items() if name.endswith(".idx"))
        size = next(entry["bytes"] for entry in self.artifact["files"] if entry["path"] == bin_name)
        if index.read(len(MAGIC)) != MAGIC:
            raise ImportRefused(ImportIssue.UNSUPPORTED, "expected FGMUIDX1")
        seq, offset, previous = 0, 0, None
        category = self.writer.descriptor.category
        while True:
            self._check()
            raw = index.read(ENTRY.size)
            if not raw:
                break
            if len(raw) != ENTRY.size:
                self.issues.add(ImportIssue.TRUNCATED)
                self.writer.report_truncated(1, len(raw))
                break
            number, start, length, timestamp = ENTRY.unpack(raw)
            _require(number == seq and start == offset and length > 0 and start + length <= size,
                     "invalid indexed chunk sequence, offset or length")
            _require(previous is None or timestamp >= previous, "indexed timestamps go backwards")
            self._publish(Event(seq, category + ".chunk", {"file": bin_name, "offset": start, "length": length},
                                t=timestamp))
            seq += 1
            offset += length
            previous = timestamp
            self.records_read += 1
            if seq >= MAX_RECORDS:
                raise ImportRefused(ImportIssue.LIMIT, "import record limit reached")
        if offset < size:
            _require(self.artifact.get("unindexed_tail_bytes", 0) == size - offset,
                     "unindexed bytes disagree with manifest")
            self.issues.add(ImportIssue.TRUNCATED)
            self._publish(Event(seq, category + ".unindexed-tail",
                                {"file": bin_name, "offset": offset, "length": size - offset},
                                quality=Quality.PARTIAL))
        if "chunks" in self.artifact:
            _require(self.artifact["chunks"] == seq, "index chunk count disagrees with manifest")

    def _trace(self, stream):
        file = self.artifact["files"][0]["path"]
        seq, start, end, count = 0, None, None, 0

        def flush():
            nonlocal seq, start, count
            if count:
                self._publish(BulkBlock(seq, "trace.execution.block", file, start, end - start, count,
                                        t_first=self.records_read - count, t_last=self.records_read - 1))
                seq += 1
                start, count = None, 0

        try:
            reader = TraceReader(stream)
            _require(bool(reader.has_opcodes) == (self.artifact["provenance"]["format"] == "PCAndOpcode"),
                     "trace opcode flag disagrees with manifest")
            for instruction in reader.instructions(self.cancel.raise_if_cancelled):
                if start is None:
                    start = instruction.offset
                end = instruction.end
                count += 1
                self.records_read += 1
                if count == TRACE_BLOCK_RECORDS:
                    flush()
                if self.records_read >= MAX_RECORDS:
                    raise ImportRefused(ImportIssue.LIMIT, "trace instruction limit reached")
            flush()
        except TraceFormatError as error:
            flush()
            if error.partial_bytes:
                self.issues.add(ImportIssue.TRUNCATED)
                self.writer.report_truncated(1, error.partial_bytes)
            else:
                raise ImportRefused(ImportIssue.UNSUPPORTED if error.unsupported else ImportIssue.MALFORMED,
                                    str(error)) from None

    def _peripheral(self, stream):
        sequence = 0
        previous = None
        while True:
            self._check()
            line = stream.readline(MAX_LINE + 1)
            if not line:
                return
            if len(line) > MAX_LINE:
                raise ImportRefused(ImportIssue.LIMIT, "peripheral log line exceeds the line limit")
            try:
                timestamp, payload = parse_peripheral_line(line)
            except ImportRefused as error:
                self.issues.add(error.issue)
                self.malformed += 1
            else:
                if previous is not None and timestamp < previous:
                    self.writer.discontinuity("virtual timestamps went backwards; reset or log discontinuity")
                previous = timestamp
                self._publish(Event(sequence, "peripheral.access", payload, t=timestamp,
                                    epoch=self.writer.epoch, observed_times=((
                                        Clock("host-wallclock", self.writer.descriptor.clock.scope + "/undated-tod",
                                              "ns", 100_000), payload["host_time_of_day_ns"]),)))
                self.records_read += 1
            sequence += 1
            if sequence >= MAX_RECORDS:
                raise ImportRefused(ImportIssue.LIMIT, "peripheral log record limit reached")

    def _gdb(self, stream):
        raw = stream.read(assertions.OBSERVATIONS_LIMIT + 1)
        if len(raw) > assertions.OBSERVATIONS_LIMIT:
            raise ImportRefused(ImportIssue.LIMIT, "GDB observation document exceeds its format limit")
        def pairs(items):
            result = {}
            for key, value in items:
                _require(key not in result, "duplicate GDB JSON key")
                result[key] = value
            return result

        document = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
        if not isinstance(document, dict) or type(document.get("format")) is not int or document["format"] != 1:
            raise ImportRefused(ImportIssue.UNSUPPORTED, "expected GDB observations format 1")
        _require(document.get("clock") == "host-monotonic" and document.get("source") == "gdb",
                 "invalid GDB source or clock")
        _require(set(document) == {"format", "clock", "source", "values_recorded", "expressions",
                                   "stops", "stops_dropped"}, "unknown GDB document fields")
        stops, expressions = document.get("stops"), document.get("expressions")
        _require(isinstance(stops, list) and len(stops) <= 32 and isinstance(expressions, list) and
                 len(expressions) <= 16 and all(isinstance(expr, str) and len(expr) <= 512 for expr in expressions),
                 "GDB observations exceed format bounds")
        granted = document.get("values_recorded")
        _require(type(granted) is bool and (granted or not expressions), "invalid GDB value permission metadata")
        _require(not granted or self.values_authorized, "GDB values lack manifest authorization")
        lost = document.get("stops_dropped")
        _require(_uint(lost), "invalid GDB dropped-stop count")
        if lost:
            self.issues.add(ImportIssue.TRUNCATED)
            self.writer.report_truncated(lost)
        previous = None
        for seq, stop in enumerate(stops):
            self._check()
            _require(isinstance(stop, dict) and type(stop.get("seq")) is int and stop["seq"] == seq and
                     _uint(stop.get("t_ns")) and (previous is None or stop["t_ns"] >= previous),
                     "invalid GDB observation sequence or timestamp")
            _require(set(stop) <= {"seq", "t_ns", "reason", "function", "file", "line", "values"},
                     "unknown GDB stop fields")
            previous = stop["t_ns"]
            reason = stop.get("reason")
            _require(isinstance(reason, str) and len(reason) <= 80, "invalid GDB stop reason")
            payload = {"reason": reason}
            for name in ("function", "file"):
                value = stop.get(name)
                _require(value is None or isinstance(value, str) and len(value) <= 128,
                         "invalid GDB frame observation")
                payload[name] = value
            line = stop.get("line")
            _require(line is None or _uint(line), "invalid GDB line number")
            payload["line"] = line
            if "values" in stop:
                values = stop["values"]
                _require(granted and isinstance(values, dict) and set(values) <= set(expressions) and
                         all(v is None or isinstance(v, str) and len(v) <= 512 for v in values.values()),
                         "invalid or unauthorized GDB values")
                payload["values"] = values
            self._publish(Event(seq, "gdb.stop.observed", payload, t=previous))
            self.records_read += 1


_ACCESS = re.compile(
    r"^\[host: (?P<host>\d{2}:\d{2}:\d{2}\.\d{4}) \| virt: "
    r"(?P<hours>\d{2,6}):(?P<minutes>\d{2}):(?P<seconds>\d{2})\.(?P<fraction>\d{9})\]"
    r"\s+\[INFO\] (?P<peripheral>[A-Za-z0-9_.-]+): \[(?P<context>[^\]\r\n]{1,128})\] "
    r"(?P<direction>Read|Write)(?P<width>Byte|Word|DoubleWord|QuadWord|UInt8|UInt16|UInt32|UInt64)"
    r" (?P<preposition>from|to) (?P<offset>0x[0-9A-Fa-f]{1,16})"
    r"(?: \([^)\r\n]{1,256}\))?(?:, (?P<verb>returned|value) (?P<value>0x[0-9A-Fa-f]{1,16}))?\r?\n$"
)
_WIDTHS = {"Byte": 8, "Word": 16, "DoubleWord": 32, "QuadWord": 64,
           "UInt8": 8, "UInt16": 16, "UInt32": 32, "UInt64": 64}


def parse_peripheral_line(raw: bytes):
    """Renode 1.17.1 Both bus access line; time-of-day has no known date or zone."""
    if len(raw) > MAX_LINE:
        raise ImportRefused(ImportIssue.LIMIT, "peripheral log line exceeds the line limit")
    try:
        match = _ACCESS.fullmatch(raw.decode("utf-8"))
    except UnicodeError:
        match = None
    if match is None:
        raise ImportRefused(ImportIssue.MALFORMED, "unrecognized peripheral access line")
    fields = match.groupdict()
    host_hours, host_minutes, host_seconds = map(int, fields["host"].split(".")[0].split(":"))
    _require(host_hours < 24 and host_minutes < 60 and host_seconds < 60, "invalid host time of day")
    host_ns = ((host_hours * 60 + host_minutes) * 60 + host_seconds) * 1_000_000_000 + \
        int(fields["host"].split(".")[1]) * 100_000
    read = fields["direction"] == "Read"
    _require(fields["preposition"] == ("from" if read else "to") and
             fields["verb"] in (None, "returned" if read else "value"), "inconsistent access direction")
    hours, minutes, seconds, fraction = (int(fields[key]) for key in ("hours", "minutes", "seconds", "fraction"))
    timestamp = ((hours * 60 + minutes) * 60 + seconds) * 1_000_000_000 + fraction
    _require(minutes < 60 and seconds < 60 and _uint(timestamp), "invalid virtual timestamp")
    value = int(fields["value"], 16) if fields["value"] is not None else None
    width = _WIDTHS[fields["width"]]
    _require(value is None or value < 1 << width, "access value exceeds its declared width")
    return timestamp, {"peripheral": fields["peripheral"], "context": fields["context"],
                       "direction": fields["direction"].lower(), "width_bits": width,
                       "offset": int(fields["offset"], 16), "value": value,
                       "host_time_of_day": fields["host"], "host_date_available": False,
                       "host_time_of_day_ns": host_ns,
                       "virtual_time_text": f"{fields['hours']}:{fields['minutes']}:{fields['seconds']}.{fields['fraction']}"}
