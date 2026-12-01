"""Logical breakpoints and MI commands, independent of Qt and debugger sessions."""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from uuid import uuid4

from forgem.debug.mi_parser import mi_quote


@dataclass(frozen=True)
class BreakpointSpec:
    id: str = field(default_factory=lambda: uuid4().hex)
    kind: str = "line"
    file: str = ""
    line: int = 0
    expression: str = ""
    enabled: bool = True
    condition: str = ""
    ignore_count: int = 0
    temporary: bool = False
    hardware: bool = False
    access: str = "write"

    @property
    def location(self) -> str:
        return f"{self.file}:{self.line}" if self.kind == "line" else self.expression

    @property
    def label(self) -> str:
        return f"{os.path.basename(self.file)}:{self.line}" if self.kind == "line" else self.expression

    @property
    def type_label(self) -> str:
        if self.kind == "watch":
            return f"{self.access.title()} watchpoint"
        return " · ".join(part for part in (
            "Hardware" if self.hardware else "", "Temporary" if self.temporary else "",
            {"line": "Source", "function": "Function", "address": "Address"}[self.kind]) if part)

    def validate(self) -> None:
        if (not isinstance(self.id, str) or not self.id
                or any(not isinstance(value, str) for value in
                       (self.file, self.expression, self.condition, self.access))
                or type(self.enabled) is not bool or type(self.temporary) is not bool
                or type(self.hardware) is not bool or type(self.line) is not int
                or type(self.ignore_count) is not int):
            raise ValueError("Breakpoint configuration has invalid field types.")
        if self.kind not in ("line", "function", "address", "watch"):
            raise ValueError("Choose a supported breakpoint type.")
        if self.kind == "line" and (not self.file or self.line < 1):
            raise ValueError("Choose a source file and a positive line number.")
        if self.kind != "line" and not self.expression.strip():
            raise ValueError("Enter a function, address or watch expression.")
        if self.kind == "address" and not re.fullmatch(r"\*?0[xX][0-9a-fA-F]+", self.expression):
            raise ValueError("Use a hexadecimal instruction address, for example 0x08000100.")
        if self.ignore_count < 0 or self.ignore_count > 2147483647:
            raise ValueError("Ignore count must be between 0 and 2147483647.")
        if self.access not in ("read", "write", "access"):
            raise ValueError("Choose read, write or access for a watchpoint.")
        if self.kind == "watch" and self.temporary:
            raise ValueError("Temporary watchpoints are not supported.")
        if any(char in self.location + self.condition for char in ("\n", "\r", "\0")):
            raise ValueError("Breakpoint fields must contain a single line.")
        if self.kind == "watch":
            from forgem.debug.variables import expression_issue
            if expression_issue(self.expression):
                raise ValueError("Watchpoints require an inspection expression without calls or writes.")


@dataclass
class Installation:
    number: str = ""
    status: str = "saved"
    address: str = ""
    hits: int = 0
    error: str = ""
    locations: list[dict] = field(default_factory=list)

    def update(self, record: dict) -> None:
        self.number = str(record.get("number", self.number))
        self.address = str(record.get("addr", self.address))
        self.status = "pending" if "pending" in record or self.address == "<PENDING>" else "installed"
        self.hits = int(record.get("times", self.hits) or 0)
        self.locations = [row for row in record.get("locations", []) if isinstance(row, dict)]
        self.error = ""


def insert_command(spec: BreakpointSpec) -> str:
    spec.validate()
    if spec.kind == "watch":
        flag = {"write": "", "read": "-r ", "access": "-a "}[spec.access]
        return f"-break-watch {flag}{mi_quote(spec.expression)}"
    flags = ["-f"]
    if spec.temporary:
        flags.append("-t")
    if spec.hardware:
        flags.append("-h")
    if not spec.enabled:
        flags.append("-d")
    if spec.condition:
        flags.extend(("-c", mi_quote(spec.condition)))
    if spec.ignore_count:
        flags.extend(("-i", str(spec.ignore_count)))
    location = "*" + spec.expression.lstrip("*") if spec.kind == "address" else spec.location
    return f"-break-insert {' '.join(flags)} {mi_quote(location)}"


def update_commands(number: str, old: BreakpointSpec, new: BreakpointSpec) -> list[tuple[str, str]]:
    """Forward and rollback commands; configuration commits only after acknowledgement."""
    new.validate()
    if any(getattr(old, name) != getattr(new, name)
           for name in ("kind", "file", "line", "expression", "temporary", "hardware", "access")):
        raise ValueError("Location and type cannot change while installed. Remove it and add a new breakpoint.")
    commands = []
    if new.condition != old.condition:
        commands.append((f"-break-condition {number} {mi_quote(new.condition)}",
                         f"-break-condition {number} {mi_quote(old.condition)}"))
    if new.ignore_count != old.ignore_count:
        commands.append((f"-break-after {number} {new.ignore_count}",
                         f"-break-after {number} {old.ignore_count}"))
    if new.enabled != old.enabled:
        commands.append((f"-break-{'enable' if new.enabled else 'disable'} {number}",
                         f"-break-{'enable' if old.enabled else 'disable'} {number}"))
    return commands


def serialize(specs: list[BreakpointSpec], root: str) -> dict:
    rows = []
    for spec in specs:
        if spec.temporary:
            continue
        row = asdict(spec)
        if row["file"]:
            row["file"] = os.path.relpath(row["file"], root).replace(os.sep, "/")   # portable project files
        rows.append(row)
    return {"version": 1, "items": rows}


def deserialize(data, root: str) -> list[BreakpointSpec]:
    if not isinstance(data, dict) or data.get("version") != 1:
        return []
    rows = data.get("items", [])
    if not isinstance(rows, list):
        return []
    result, identifiers = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            values = {name: row[name] for name in BreakpointSpec.__dataclass_fields__ if name in row}
            if values.get("file"):
                values["file"] = os.path.normpath(os.path.join(root, values["file"]))
            spec = BreakpointSpec(**values)
            spec.validate()
            if spec.id in identifiers:
                continue
            identifiers.add(spec.id)
            result.append(spec)
        except (TypeError, ValueError, AttributeError):
            continue
    return result
