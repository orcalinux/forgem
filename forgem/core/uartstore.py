"""Lossless UART capture: raw bytes plus a binary index (ADR 0011, Phase 03 specification).

``uart-<id>.bin`` holds the bytes exactly as the engine wrote them.  ``uart-<id>.idx`` starts
with :data:`MAGIC` and then holds one 28-byte little-endian entry per poll::

    seq u64 | offset u64 | length u32 | t_ns u64

``seq`` counts from 0, ``offset`` is where the chunk starts in the ``.bin`` (entries are
contiguous), and ``t_ns`` is when ForgeM *observed* the chunk on the host's monotonic clock
(clock domain ``host-monotonic``; it is not the simulated time).

The ``.bin`` is written before its entry.  The pair counts together against one artifact cap:
bytes that do not fit are counted in :attr:`UartWriter.dropped` and not stored, so
``dropped = staged - stored`` exactly.  Nothing is ever decoded, replaced or re-encoded here;
:func:`render_text` makes a readable view for the UI without touching the stored bytes.
"""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field

MAGIC = b"FGMUIDX1"
ENTRY = struct.Struct("<QQIQ")
assert ENTRY.size == 28


class UartWriter:
    """Append observed chunks to an open ``.bin``/``.idx`` pair under a byte cap."""

    def __init__(self, bin_fd: int, idx_fd: int, cap: int, room=None) -> None:
        """``cap`` bounds ``.bin + .idx``; ``room`` is an optional callable returning how many more
        bytes the whole record may still take (the record cap)."""
        self.bin_fd, self.idx_fd = bin_fd, idx_fd
        self.cap = cap
        self._room = room
        self.stored = 0          # bytes in .bin
        self.staged = 0          # bytes offered by the engine
        self.dropped = 0
        self.entries = 0
        self.source_available = True
        self._write(idx_fd, MAGIC)
        self.index_bytes = len(MAGIC)

    @staticmethod
    def _write(fd: int, data: bytes) -> None:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]

    @property
    def size(self) -> int:
        return self.stored + self.index_bytes

    @property
    def complete(self) -> bool:
        return self.source_available and self.dropped == 0

    def append(self, data: bytes, t_ns: int) -> int:
        """Store as much of ``data`` as fits; return the number of bytes stored."""
        if not data:
            return 0
        self.staged += len(data)
        room = self.cap - self.size - ENTRY.size
        if self._room is not None:
            room = min(room, self._room() - ENTRY.size)
        keep = max(0, min(len(data), room))
        if keep:
            self._write(self.bin_fd, data[:keep])
            self._write(self.idx_fd, ENTRY.pack(self.entries, self.stored, keep, t_ns))
            self.stored += keep
            self.index_bytes += ENTRY.size
            self.entries += 1
        self.dropped += len(data) - keep
        return keep

    def drop(self, count: int) -> None:
        """Count bytes the engine produced that were never offered (the staging guard stopped it)."""
        self.staged += count
        self.dropped += count

    def close(self) -> None:
        for fd in (self.bin_fd, self.idx_fd):
            if fd >= 0:
                os.fsync(fd)
                os.close(fd)
        self.bin_fd = self.idx_fd = -1


@dataclass(frozen=True)
class Chunk:
    seq: int
    offset: int
    length: int
    t_ns: int


@dataclass
class UartData:
    """A stored UART artifact read back and checked against its index."""

    data: bytes
    chunks: list[Chunk] = field(default_factory=list)
    #: bytes in the ``.bin`` after the last indexed chunk (an interrupted writer)
    unindexed_tail_bytes: int = 0
    #: bytes of an incomplete trailing index entry, ignored
    partial_entry_bytes: int = 0
    #: integrity failures: the index and the data disagree
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def read_uart(data: bytes, index: bytes) -> UartData:
    """Check ``index`` against ``data``.  Never raises for bad content; problems are listed."""
    result = UartData(data)
    if index[:len(MAGIC)] != MAGIC:
        result.problems.append("the index does not start with FGMUIDX1")
        return result
    body = index[len(MAGIC):]
    whole = len(body) - len(body) % ENTRY.size
    result.partial_entry_bytes = len(body) - whole
    expected = 0
    for seq, (number, offset, length, t_ns) in enumerate(ENTRY.iter_unpack(body[:whole])):
        if number != seq:
            result.problems.append(f"entry {seq} has sequence number {number}")
            break
        if offset != expected:
            result.problems.append(f"entry {seq} starts at {offset}, not {expected}: offsets are not contiguous")
            break
        if length == 0:
            result.problems.append(f"entry {seq} is empty")
            break
        if result.chunks and t_ns < result.chunks[-1].t_ns:
            result.problems.append(f"entry {seq} goes back in time")
            break
        expected = offset + length
        result.chunks.append(Chunk(number, offset, length, t_ns))
    if expected > len(data):
        result.problems.append(f"the index claims {expected} bytes but the data holds {len(data)}")
    elif not result.problems:
        result.unindexed_tail_bytes = len(data) - expected
    return result


def render_text(data: bytes) -> str:
    """A readable view: valid UTF-8 as text, every other byte as ``\\xNN``.  Display only."""
    text = data.decode("utf-8", errors="backslashreplace")
    return "".join(ch if ch in "\n\t" or ch.isprintable() else f"\\x{ord(ch):02x}" if ord(ch) < 0x100
                   else ch.encode("unicode_escape").decode("ascii") for ch in text)
