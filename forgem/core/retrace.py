"""Bounded reader for the Renode 1.17.1 ReTrace v5 PC/PCAndOpcode subset."""

from dataclasses import dataclass
from typing import BinaryIO, Iterator

TRACE_SIGNATURE = b"ReTrace"
TRACE_VERSION = 5


class TraceFormatError(ValueError):
    def __init__(self, message: str, partial_bytes: int = 0, unsupported: bool = False):
        super().__init__(message)
        self.partial_bytes = partial_bytes
        self.unsupported = unsupported


@dataclass(frozen=True)
class Instruction:
    offset: int
    end: int
    pc: int
    opcode: bytes | None
    model: str | None


class TraceReader:
    """Read at most one bounded record at a time from a seekable binary stream."""

    def __init__(self, stream: BinaryIO, *, checker_compat: bool = False):
        self.stream = stream
        self.checker_compat = checker_compat
        header = stream.read(10)
        if len(header) < 10 or header[:7] != TRACE_SIGNATURE:
            raise TraceFormatError("the file is not a Renode execution trace")
        if header[7] != TRACE_VERSION:
            raise TraceFormatError(f"trace format version {header[7]} is not {TRACE_VERSION}", unsupported=True)
        self.pc_length, self.has_opcodes = header[8:10]
        if self.pc_length not in (4, 8) or self.has_opcodes not in (0, 1):
            raise TraceFormatError("the trace header does not describe program counters ForgeM can read",
                                   unsupported=True)
        self.models = []
        if self.has_opcodes:
            def header_read(count):
                value = stream.read(count)
                if len(value) != count:
                    raise TraceFormatError("the trace header is cut short")
                return value

            count = header_read(1)[0]
            if count == 0 and not checker_compat:
                raise TraceFormatError("the trace header has no CPU models")
            for _ in range(count):
                raw_model = header_read(header_read(1)[0])
                if checker_compat:
                    self.models.append(raw_model.decode("utf-8", errors="replace"))
                    continue
                try:
                    model = raw_model.decode("utf-8")
                except UnicodeError:
                    raise TraceFormatError("the trace header has an invalid CPU model") from None
                if not model:
                    raise TraceFormatError("the trace header has an empty CPU model")
                self.models.append(model)

    def instructions(self, check_cancel=lambda: None) -> Iterator[Instruction]:
        stream = self.stream
        multiple = len(self.models) > 1
        remaining = 0
        model_index = 0
        while True:
            check_cancel()
            start = stream.tell()

            def required(count):
                value = stream.read(count)
                if len(value) != count:
                    raise TraceFormatError("trace record is cut short", stream.tell() - start)
                return value

            first = stream.read(1)
            if not first:
                if multiple and remaining and not self.checker_compat:
                    raise TraceFormatError("trace block ended before its declared instruction count")
                return
            if multiple and remaining == 0:
                model_index = first[0]
                remaining = int.from_bytes(required(8), "little")
                if model_index >= len(self.models):
                    raise TraceFormatError(f"a trace block names model {model_index} of {len(self.models)}")
                if remaining == 0:
                    continue
                pc_raw = required(self.pc_length)
            else:
                pc_raw = first + required(self.pc_length - 1)
            opcode = required(required(1)[0]) if self.has_opcodes else None
            if required(1) != b"\0":
                raise TraceFormatError("the trace holds per-instruction data ForgeM does not read", unsupported=True)
            if multiple:
                remaining -= 1
            yield Instruction(start, stream.tell(), int.from_bytes(pc_raw, "little"), opcode,
                              self.models[model_index] if self.models else None)
