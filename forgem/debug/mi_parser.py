"""Parser for GDB's machine interface (GDB/MI) output.

GDB started with ``--interpreter=mi2`` prints one record per line.  Grammar
(from the GDB manual, "GDB/MI Output Syntax"), simplified::

    output        := record* "(gdb)"
    result-record := [token] "^" class ("," result)*
    async-record  := [token] ("*" | "+" | "=") class ("," result)*
    stream-record := ("~" | "@" | "&") c-string
    result        := variable "=" value
    value         := c-string | tuple | list
    tuple         := "{}" | "{" result ("," result)* "}"
    list          := "[]" | "[" value ("," value)* "]" | "[" result ("," result)* "]"

Values become Python objects: c-strings -> ``str``, tuples -> ``dict``,
lists -> ``list``.  A list of *results* (``[frame={...},frame={...}]``)
becomes a list of their values, which is what every caller wants.  If a
tuple repeats a key (old GDBs do that for breakpoint locations) the values
are collected into a list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Record type names used in :class:`MiRecord.kind`.
RESULT = "result"        # ^done, ^running, ^connected, ^error, ^exit
EXEC = "exec"            # *running, *stopped
STATUS = "status"        # +download progress
NOTIFY = "notify"        # =breakpoint-modified, =thread-group-started ...
CONSOLE = "console"      # ~"text"  (CLI output)
TARGET = "target"        # @"text"  (program output)
LOG = "log"              # &"text"  (GDB's own log/echo)
PROMPT = "prompt"        # (gdb)
UNKNOWN = "unknown"      # anything else (e.g. stray program output)

_ASYNC_KINDS = {"*": EXEC, "+": STATUS, "=": NOTIFY}
_STREAM_KINDS = {"~": CONSOLE, "@": TARGET, "&": LOG}


class MiParseError(ValueError):
    pass


@dataclass
class MiRecord:
    kind: str
    #: Result/async class (``done``, ``stopped``...) - empty for streams.
    cls: str = ""
    #: Parsed ``name=value`` pairs.
    results: dict[str, Any] = field(default_factory=dict)
    token: int | None = None
    #: Text of stream records (already unescaped).
    text: str = ""
    raw: str = ""

    @property
    def is_error(self) -> bool:
        return self.kind == RESULT and self.cls == "error"

    @property
    def error_message(self) -> str:
        return str(self.results.get("msg", "")) if self.is_error else ""


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "a": "\a",
            "b": "\b", "f": "\f", "v": "\v", "e": "\x1b"}


class _Reader:
    """Tiny recursive-descent reader over one line."""

    def __init__(self, text: str, pos: int = 0) -> None:
        self.s = text
        self.i = pos

    def peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def expect(self, ch: str) -> None:
        if self.peek() != ch:
            raise MiParseError(f"expected {ch!r} at {self.i} in {self.s!r}")
        self.i += 1

    def cstring(self) -> str:
        self.expect('"')
        out: list[str] = []
        raw_bytes = bytearray()  # octal escapes form UTF-8 byte sequences

        def flush() -> None:
            if raw_bytes:
                out.append(raw_bytes.decode("utf-8", errors="replace"))
                raw_bytes.clear()

        while True:
            if self.i >= len(self.s):
                raise MiParseError(f"unterminated string in {self.s!r}")
            ch = self.s[self.i]
            self.i += 1
            if ch == '"':
                flush()
                return "".join(out)
            if ch == "\\":
                esc = self.s[self.i:self.i + 1]
                self.i += 1
                if esc and esc in "01234567":
                    j = self.i
                    while j < len(self.s) and j - self.i < 2 and self.s[j] in "01234567":
                        j += 1
                    raw_bytes.append(int(esc + self.s[self.i:j], 8) & 0xFF)
                    self.i = j
                    continue
                flush()
                out.append(_ESCAPES.get(esc, esc))
            else:
                flush()
                out.append(ch)

    def name(self) -> str:
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in "=,{}[]\"":
            self.i += 1
        return self.s[start:self.i]

    def value(self) -> Any:
        ch = self.peek()
        if ch == '"':
            return self.cstring()
        if ch == "{":
            return self.tuple_()
        if ch == "[":
            return self.list_()
        raise MiParseError(f"unexpected {ch!r} at {self.i} in {self.s!r}")

    def result(self) -> tuple[str, Any]:
        key = self.name()
        self.expect("=")
        return key, self.value()

    def results_into(self, target: dict[str, Any], closer: str = "") -> None:
        while self.peek() and self.peek() != closer:
            if self.peek() in '{["':
                # Real GDB prints some records with a bare value, e.g.
                # ``+download,{section=".text",total-size="9880"}``: merge a
                # bare tuple's fields, keep any other bare value as "value".
                val = self.value()
                if isinstance(val, dict):
                    target.update(val)
                else:
                    target["value"] = val
                if self.peek() == ",":
                    self.i += 1
                continue
            key, val = self.result()
            if key in target:  # repeated key -> collect into a list
                prev = target[key]
                if isinstance(prev, list) and getattr(prev, "_mi_dups", False):
                    prev.append(val)
                else:
                    dup = _DupList([prev, val])
                    target[key] = dup
            else:
                target[key] = val
            if self.peek() == ",":
                self.i += 1

    def tuple_(self) -> dict[str, Any]:
        self.expect("{")
        d: dict[str, Any] = {}
        self.results_into(d, "}")
        self.expect("}")
        return d

    def list_(self) -> list[Any]:
        self.expect("[")
        items: list[Any] = []
        while self.peek() and self.peek() != "]":
            if self.peek() in '"{[':
                items.append(self.value())
            else:  # list of results: keep the values only
                _, val = self.result()
                items.append(val)
            if self.peek() == ",":
                self.i += 1
        self.expect("]")
        return items


class _DupList(list):
    _mi_dups = True


def parse_record(line: str) -> MiRecord:
    """Parse one line of GDB/MI output into an :class:`MiRecord`."""
    raw = line.rstrip("\r\n")
    s = raw.strip()
    if not s:
        return MiRecord(UNKNOWN, raw=raw)
    if s == "(gdb)":
        return MiRecord(PROMPT, raw=raw)
    i = 0
    while i < len(s) and s[i].isdigit():
        i += 1
    token = int(s[:i]) if i else None
    if i >= len(s):
        return MiRecord(UNKNOWN, raw=raw, text=raw)
    marker = s[i]
    try:
        if marker in _STREAM_KINDS and token is None:
            r = _Reader(s, i + 1)
            return MiRecord(_STREAM_KINDS[marker], text=r.cstring(), raw=raw)
        if marker == "^" or marker in _ASYNC_KINDS:
            kind = RESULT if marker == "^" else _ASYNC_KINDS[marker]
            rest = s[i + 1:]
            cls, _, tail = rest.partition(",")
            results: dict[str, Any] = {}
            if tail:
                _Reader(tail).results_into(results)
            return MiRecord(kind, cls=cls, results=results, token=token, raw=raw)
    except MiParseError:
        return MiRecord(UNKNOWN, raw=raw, text=raw)
    return MiRecord(UNKNOWN, raw=raw, text=raw)


def parse_value(text: str) -> Any:
    """Parse a bare MI value (handy in tests): ``{a="1"}`` -> ``{'a': '1'}``."""
    return _Reader(text).value()


def mi_quote(text: str) -> str:
    """Quote a string as an MI c-string argument."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def unescape_console(records: list[MiRecord]) -> str:
    """Join the text of console stream records."""
    return "".join(r.text for r in records if r.kind == CONSOLE)
