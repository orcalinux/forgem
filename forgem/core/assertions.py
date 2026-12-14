"""Checker assertions evaluated over a session record's saved evidence (ADR 0011, M3.5).

Qt-free and read-only. One evaluator serves both the recorder, which runs it just before a
record's manifest is committed, and ``forgem records check``, which runs it again later. The
offline result is therefore reproducible from the saved files and the definitions stored in the
record.

The evidence rules come from the Phase 03 specification:

* Missing evidence gives ``skip``, never ``pass``.
* An artifact that is not ``complete`` (truncated, unflushed or interrupted) can only prove what
  it contains. ``contains`` and ``reaches`` can pass. ``absent`` can fail. Anything else is
  ``skip``, and a count from incomplete data is reported as a lower bound.
* Nothing is converted between clock domains.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any, Callable

from forgem.core.elfinfo import STT_FUNC, STT_OBJECT
from forgem.core.uartstore import read_uart

FORMAT = 1
UART_KINDS = ("uart.contains", "uart.absent", "uart.count")
TRACE_KINDS = ("trace.reaches", "trace.absent")
KINDS = (*UART_KINDS, *TRACE_KINDS, "fault.none")
STATUSES = ("pass", "fail", "skip")
COUNT_OPS = (">=", "<=", "==")
ASSERTION_LIMIT = 64
PATTERN_LIMIT = 4096
LABEL_LIMIT = 120
#: functions a stop must never be in for ``fault.none`` (shared with the Checker's own fault check)
FAULT_FUNCTIONS = ("HardFault_Handler", "Default_Handler", "MemManage_Handler", "BusFault_Handler",
                   "UsageFault_Handler", "NMI_Handler", "vApplicationStackOverflowHook",
                   "vApplicationMallocFailedHook")

OBSERVATIONS_KIND = "gdb-observations"
OBSERVATIONS_FILE = "gdb-observations.json"
OBSERVATIONS_LIMIT = 256 * 1024

TRACE_SIGNATURE = b"ReTrace"
TRACE_VERSION = 5

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SYMBOL = re.compile(r"[A-Za-z_.$][A-Za-z0-9_.$]{0,127}")
_HEX = re.compile(r"(?:[0-9a-fA-F]{2})+")

Reader = Callable[[str, int], bytes]


class AssertionDefinitionError(ValueError):
    """A known assertion kind is written wrongly in the project file."""


# ----------------------------------------------------------------- definitions
def _address(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value < 1 << 64 else None
    if isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", value.strip()):
        return int(value.strip(), 16)
    return None


def validate(definitions: Any) -> list[dict]:
    """Normalized copies of ``definitions``. Raises :class:`AssertionDefinitionError`.

    A kind this ForgeM does not know is kept as written, so a project from a newer ForgeM
    still opens. It evaluates to ``skip`` and never to ``pass``."""
    if not isinstance(definitions, list) or not all(isinstance(item, dict) for item in definitions):
        raise AssertionDefinitionError("record option 'assertions' must be a list of objects")
    if len(definitions) > ASSERTION_LIMIT:
        raise AssertionDefinitionError(f"record option 'assertions' holds at most {ASSERTION_LIMIT} assertions")
    out = []
    for number, item in enumerate(definitions, 1):
        where = f"assertion {number}"
        kind = item.get("kind")
        if not isinstance(kind, str) or not kind:
            raise AssertionDefinitionError(f"{where} has no 'kind'")
        label = item.get("name", "")
        if not isinstance(label, str) or len(label) > LABEL_LIMIT or not label.isprintable():
            raise AssertionDefinitionError(f"{where}: 'name' must be printable text of at most {LABEL_LIMIT} characters")
        if kind not in KINDS:
            out.append(copy.deepcopy(item))
            continue
        clean: dict[str, Any] = {"kind": kind, **({"name": label} if label else {})}
        if kind in UART_KINDS:
            uart = item.get("uart")
            if uart is not None:
                if not isinstance(uart, str) or not _NAME.fullmatch(uart):
                    raise AssertionDefinitionError(f"{where}: 'uart' must be a UART name such as usart1")
                clean["uart"] = uart
            has_text, has_hex = "text" in item, "hex" in item
            if has_text == has_hex:
                raise AssertionDefinitionError(f"{where}: give exactly one of 'text' or 'hex'")
            if has_text:
                text = item["text"]
                if not isinstance(text, str) or not text or len(text.encode("utf-8")) > PATTERN_LIMIT:
                    raise AssertionDefinitionError(f"{where}: 'text' must be 1 to {PATTERN_LIMIT} bytes of text")
                clean["text"] = text
            else:
                value = item["hex"]
                if not isinstance(value, str) or not _HEX.fullmatch(value) or len(value) // 2 > PATTERN_LIMIT:
                    raise AssertionDefinitionError(f"{where}: 'hex' must be pairs of hex digits, at most "
                                                   f"{PATTERN_LIMIT} bytes")
                clean["hex"] = value.lower()
            if kind == "uart.count":
                op, count = item.get("op"), item.get("count")
                if op not in COUNT_OPS:
                    raise AssertionDefinitionError(f"{where}: 'op' must be one of {', '.join(COUNT_OPS)}")
                if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= 1 << 32:
                    raise AssertionDefinitionError(f"{where}: 'count' must be a whole number from 0")
                clean.update(op=op, count=count)
        elif kind in TRACE_KINDS:
            has_symbol, has_address = "symbol" in item, "address" in item
            if has_symbol == has_address:
                raise AssertionDefinitionError(f"{where}: give exactly one of 'symbol' or 'address'")
            if has_symbol:
                if not isinstance(item["symbol"], str) or not _SYMBOL.fullmatch(item["symbol"]):
                    raise AssertionDefinitionError(f"{where}: 'symbol' must be a symbol name")
                clean["symbol"] = item["symbol"]
            else:
                address = _address(item["address"])
                if address is None:
                    raise AssertionDefinitionError(f"{where}: 'address' must be a number or a 0x hex string")
                clean["address"] = f"0x{address:08x}"
        out.append(clean)
    return out


def resolve(definitions: list[dict], symbols: dict[str, int] | None) -> list[dict]:
    """The snapshot stored in a record: ``symbol`` trace assertions gain the address they had in
    the ELF that ran, so a later check does not depend on the current build.

    ``symbols`` maps names to addresses (the Thumb bit already cleared), or is ``None`` when
    the ELF could not be read. An unresolved symbol stays unresolved and evaluates to ``skip``."""
    snapshot = []
    for item in definitions:
        item = copy.deepcopy(item)
        if item.get("kind") in TRACE_KINDS and "symbol" in item and "address" not in item:
            address = (symbols or {}).get(item["symbol"])
            if address is None:
                item["unresolved"] = ("the ELF could not be read" if symbols is None
                                      else "the symbol is not in the ELF that ran")
            else:
                item["address"] = f"0x{address:08x}"
        snapshot.append(item)
    return snapshot


def elf_symbols(image) -> dict[str, int]:
    """Function and object addresses of a parsed ELF (:mod:`forgem.core.elfinfo`), Thumb bit cleared."""
    out = {}
    for name, symbol in image.symbols.items():
        if symbol.type in (STT_OBJECT, STT_FUNC) and symbol.value:
            out[name] = symbol.value & ~1 if symbol.type == STT_FUNC else symbol.value
    return out


def label(item: dict) -> str:
    if item.get("name"):
        return item["name"]
    kind = item.get("kind", "?")
    if kind in UART_KINDS:
        what = repr(item["text"]) if "text" in item else f"hex {item.get('hex', '')[:32]}"
        where = f" on {item['uart']}" if item.get("uart") else ""
        if kind == "uart.count":
            return f"UART{where}: count of {what} {item.get('op')} {item.get('count')}"
        return f"UART{where} {'contains' if kind == 'uart.contains' else 'never shows'} {what}"
    if kind in TRACE_KINDS:
        target = item.get("symbol") or item.get("address")
        return f"execution {'reaches' if kind == 'trace.reaches' else 'never reaches'} {target}"
    if kind == "fault.none":
        return "no stop in a fault handler"
    return kind


# ----------------------------------------------------------------------- trace
class TraceScan:
    """What a raw Renode ``PCAndOpcode`` trace shows about some addresses."""

    def __init__(self) -> None:
        self.found: set[int] = set()
        self.instructions = 0
        self.partial_bytes = 0
        self.problem = ""


def scan_trace(data: bytes, addresses: set[int]) -> TraceScan:
    """Read a Renode execution trace (format version 5) and note which ``addresses`` ran.

    Only what ForgeM asks Renode to write is accepted: program counters, optional opcodes and no
    additional per-instruction data. Anything else is reported as a problem rather than guessed at.
    A trailing entry cut short is counted in ``partial_bytes``."""
    scan = TraceScan()
    if data[:len(TRACE_SIGNATURE)] != TRACE_SIGNATURE or len(data) < 10:
        scan.problem = "the file is not a Renode execution trace"
        return scan
    if data[7] != TRACE_VERSION:
        scan.problem = f"trace format version {data[7]} is not {TRACE_VERSION}"
        return scan
    pc_length, has_opcodes = data[8], data[9]
    if pc_length not in (4, 8) or has_opcodes not in (0, 1):
        scan.problem = "the trace header does not describe program counters ForgeM can read"
        return scan
    pos, models = 10, 0
    if has_opcodes:
        if len(data) < 11:
            scan.problem = "the trace header is cut short"
            return scan
        models, pos = data[10], 11
        for _ in range(models):
            if pos >= len(data) or pos + 1 + data[pos] > len(data):
                scan.problem = "the trace header is cut short"
                return scan
            pos += 1 + data[pos]
    multiple = models > 1
    left = 0
    end = len(data)
    from_bytes = int.from_bytes
    while pos < end:
        start = pos
        if multiple and left == 0:
            if pos + 9 > end:
                scan.partial_bytes = end - start
                break
            if data[pos] >= models:
                scan.problem = f"a trace block names model {data[pos]} of {models}"
                return scan
            left = from_bytes(data[pos + 1:pos + 9], "little")
            pos += 9
            if left == 0:
                continue
        if pos + pc_length + has_opcodes > end:
            scan.partial_bytes = end - start
            break
        pc = from_bytes(data[pos:pos + pc_length], "little")
        pos += pc_length
        if has_opcodes:
            pos += 1 + data[pos]
        if pos >= end:
            scan.partial_bytes = end - start
            break
        if data[pos] != 0:
            scan.problem = "the trace holds per-instruction data ForgeM does not read"
            return scan
        pos += 1
        if multiple:
            left -= 1
        scan.instructions += 1
        if pc in addresses:
            scan.found.add(pc)
    return scan


# -------------------------------------------------------------------- evaluate
def _result(index: int, item: dict, status: str, detail: str, observed: dict | None = None) -> dict:
    result = {"index": index, "kind": item.get("kind", "?"), "label": label(item), "status": status,
              "detail": detail}
    if observed is not None:
        result["observed"] = observed
    return result


def _why_missing(manifest: dict, category: str) -> str:
    if not manifest.get("requested", {}).get(category):
        return "it was not requested for this target"
    reason = manifest.get("capture_reasons", {}).get(category)
    return {"not-granted": "it was not granted on this computer",
            "unsupported": "this engine cannot capture it",
            "platform-disabled": "it is disabled on this platform"}.get(reason, "it was not captured")


class _Evidence:
    """Each artifact is read at most once, through the record folder's confined reader."""

    def __init__(self, manifest: dict, read: Reader) -> None:
        self.manifest, self.read = manifest, read
        self.artifact_cap = int(manifest.get("caps", {}).get("artifact", 64 * 1024 * 1024))
        self.trace_addresses: set[int] = set()
        self._uart: dict[str, tuple[bytes, bool, str]] = {}
        self._trace: dict[str, Any] = {}

    def artifacts(self, kind: str) -> list[dict]:
        return [a for a in self.manifest.get("artifacts", []) if isinstance(a, dict) and a.get("kind") == kind]

    def uart(self, artifact: dict) -> tuple[bytes, bool, str]:
        key = artifact.get("id", "")
        if key not in self._uart:
            paths = [entry.get("path", "") for entry in artifact.get("files", [])]
            bins = [p for p in paths if p.endswith(".bin")]
            idxs = [p for p in paths if p.endswith(".idx")]
            try:
                data = self.read(bins[0], self.artifact_cap)
                index = self.read(idxs[0], self.artifact_cap)
            except (IndexError, OSError, ValueError) as exc:
                self._uart[key] = (b"", False, f"its files could not be read ({exc})")
            else:
                checked = read_uart(data, index)
                problem = "; ".join(checked.problems)
                complete = (artifact.get("complete") is True and not checked.unindexed_tail_bytes
                            and not checked.partial_entry_bytes)
                self._uart[key] = (data, complete, problem)
        return self._uart[key]


def _uart_artifact(evidence: _Evidence, item: dict) -> tuple[dict | None, str]:
    uarts = evidence.artifacts("uart")
    name = item.get("uart")
    if name:
        match = [a for a in uarts if a.get("id") == f"uart-{name}"
                 or str(a.get("source", "")).rsplit(":", 1)[-1] == name]
        return (match[0], "") if match else (None, f"no output of UART {name} was recorded")
    if len(uarts) == 1:
        return uarts[0], ""
    if not uarts:
        return None, "no UART output was recorded"
    names = ", ".join(str(a.get("id", "?")).removeprefix("uart-") for a in uarts)
    return None, f"this record has several UARTs ({names}); name one with 'uart'"


def _evaluate_uart(index: int, item: dict, evidence: _Evidence) -> dict:
    artifact, why = _uart_artifact(evidence, item)
    if artifact is None:
        return _result(index, item, "skip", why)
    data, complete, problem = evidence.uart(artifact)
    if problem:
        return _result(index, item, "skip", f"{artifact.get('id')} failed its integrity check: {problem}")
    pattern = item["text"].encode("utf-8") if "text" in item else bytes.fromhex(item["hex"])
    kind = item["kind"]
    truncated = "" if complete else f" ({artifact.get('id')} is truncated or incomplete)"
    if kind == "uart.contains":
        if pattern in data:
            return _result(index, item, "pass", f"found at byte {data.find(pattern)}")
        if complete:
            return _result(index, item, "fail", f"not in the {len(data)} recorded byte(s)")
        return _result(index, item, "skip", "not in the recorded bytes, which are incomplete" + truncated)
    if kind == "uart.absent":
        if pattern in data:
            return _result(index, item, "fail", f"found at byte {data.find(pattern)}")
        if complete:
            return _result(index, item, "pass", f"not in the {len(data)} recorded byte(s)")
        return _result(index, item, "skip", "not in the recorded bytes, which are incomplete" + truncated)
    observed = data.count(pattern)
    op, wanted = item["op"], item["count"]
    if complete:
        ok = {">=": observed >= wanted, "<=": observed <= wanted, "==": observed == wanted}[op]
        return _result(index, item, "pass" if ok else "fail", f"{observed} occurrence(s)",
                       {"count": observed, "bound": "exact"})
    seen = {"count": observed, "bound": "lower"}
    if op == ">=" and observed >= wanted:
        return _result(index, item, "pass", f"at least {observed} occurrence(s)", seen)
    if op in ("<=", "==") and observed > wanted:
        return _result(index, item, "fail", f"at least {observed} occurrence(s)", seen)
    return _result(index, item, "skip", f"at least {observed} occurrence(s); the exact count is unknown"
                   + truncated, seen)


def _evaluate_trace(index: int, item: dict, evidence: _Evidence) -> dict:
    if item.get("unresolved") or not item.get("address"):
        why = item.get("unresolved") or "its address was never resolved from the ELF that ran"
        return _result(index, item, "skip", f"{item.get('symbol')}: {why}")
    traces = evidence.artifacts("execution-trace")
    if not traces:
        return _result(index, item, "skip", "no execution trace in this record: "
                       + _why_missing(evidence.manifest, "trace"))
    artifact = traces[0]
    address = int(item["address"], 16)
    key = artifact.get("id", "")
    if key not in evidence._trace:
        wanted = evidence.trace_addresses | {address}
        try:
            path = artifact["files"][0]["path"]
            data = evidence.read(path, evidence.artifact_cap)
        except (IndexError, KeyError, OSError, ValueError) as exc:
            evidence._trace[key] = exc
        else:
            evidence._trace[key] = scan_trace(data, wanted)
    scan = evidence._trace[key]
    if isinstance(scan, Exception):
        return _result(index, item, "skip", f"the trace could not be read ({scan})")
    if scan.problem:
        return _result(index, item, "skip", f"the trace could not be read: {scan.problem}")
    complete = artifact.get("complete") is True and not scan.partial_bytes
    found = address in scan.found
    observed = {"instructions": scan.instructions, "bound": "exact" if complete else "lower"}
    where = item.get("symbol") or item["address"]
    if item["kind"] == "trace.reaches":
        if found:
            return _result(index, item, "pass", f"{where} ran", observed)
        if complete:
            return _result(index, item, "fail", f"{where} never ran in {scan.instructions} instruction(s)", observed)
        return _result(index, item, "skip", f"{where} is not in the incomplete trace", observed)
    if found:
        return _result(index, item, "fail", f"{where} ran", observed)
    if complete:
        return _result(index, item, "pass", f"{where} never ran in {scan.instructions} instruction(s)", observed)
    return _result(index, item, "skip", f"{where} is not in the incomplete trace", observed)


def read_observations(evidence_read: Reader, artifact: dict) -> tuple[dict | None, str]:
    try:
        raw = evidence_read(artifact["files"][0]["path"], OBSERVATIONS_LIMIT)
        data = json.loads(raw.decode("utf-8"))
    except (IndexError, KeyError, OSError, ValueError) as exc:
        return None, f"the GDB observations could not be read ({exc})"
    if not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("stops"), list):
        return None, "the GDB observations are not in a format this ForgeM reads"
    return data, ""


def _evaluate_fault(index: int, item: dict, evidence: _Evidence) -> dict:
    found = evidence.artifacts(OBSERVATIONS_KIND)
    if not found:
        return _result(index, item, "skip", "this record has no GDB stop observations")
    data, problem = read_observations(evidence.read, found[0])
    if data is None:
        return _result(index, item, "skip", problem)
    stops = [s for s in data["stops"] if isinstance(s, dict)]
    for stop in stops:
        if stop.get("function") in FAULT_FUNCTIONS:
            return _result(index, item, "fail", f"stopped in {stop['function']} ({stop.get('reason', '?')})",
                           {"stops": len(stops)})
    if not stops:
        return _result(index, item, "skip", "GDB never stopped the target, so nothing was observed")
    if found[0].get("complete") is not True or data.get("stops_dropped"):
        return _result(index, item, "skip", "the GDB observations are incomplete", {"stops": len(stops)})
    return _result(index, item, "pass", f"{len(stops)} stop(s), none in a fault handler", {"stops": len(stops)})


def evaluate(definitions: list[dict], manifest: dict, read: Reader) -> list[dict]:
    """One result per definition. ``read(path, limit)`` returns a record file's bytes."""
    evidence = _Evidence(manifest, read)
    evidence.trace_addresses = {int(d["address"], 16) for d in definitions
                                if d.get("kind") in TRACE_KINDS and d.get("address") and not d.get("unresolved")}
    results = []
    for index, item in enumerate(definitions):
        kind = item.get("kind")
        if kind in UART_KINDS:
            results.append(_evaluate_uart(index, item, evidence))
        elif kind in TRACE_KINDS:
            results.append(_evaluate_trace(index, item, evidence))
        elif kind == "fault.none":
            results.append(_evaluate_fault(index, item, evidence))
        else:
            results.append(_result(index, item, "skip", f"unknown assertion kind {kind!r} (from a newer ForgeM?)"))
    return results


def verdict_of(results: list[dict]) -> str:
    """``fail`` beats ``skip`` beats ``pass``. No assertions: ``not-evaluated``.

    The run outcome limits this further when the record is finalized (a crash is ``fail``)."""
    statuses = {r.get("status") for r in results}
    if not results:
        return "not-evaluated"
    if "fail" in statuses:
        return "fail"
    if statuses - {"pass"}:
        return "skip"
    return "pass"


def block(definitions: list[dict], results: list[dict], by: str) -> dict:
    """The manifest's ``assertions`` object."""
    return {"format": FORMAT, "evaluated_by": by, "definitions": definitions, "results": results}


def validate_block(data: Any) -> list[str]:
    """Problems with a manifest ``assertions`` object (empty when valid)."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return ["assertions is not a format-1 object"]
    definitions, results = data.get("definitions"), data.get("results")
    if not isinstance(definitions, list) or not all(isinstance(d, dict) for d in definitions):
        return ["assertions.definitions is not a list of objects"]
    if not isinstance(results, list) or len(results) != len(definitions):
        return ["assertions.results does not have one result per definition"]
    for number, result in enumerate(results):
        if not isinstance(result, dict) or result.get("status") not in STATUSES or result.get("index") != number:
            return [f"assertions.results[{number}] is not a valid result"]
    return []


def comparable(results: list[dict]) -> list[tuple]:
    """What must match between the recorded and an offline evaluation."""
    return [(r.get("index"), r.get("kind"), r.get("status"), json.dumps(r.get("observed"), sort_keys=True))
            for r in results]
