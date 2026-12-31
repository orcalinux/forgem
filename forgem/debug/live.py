"""Read target memory *while the program runs* - the data behind the Logic
Analyzer and the live RTOS graphs.

GDB cannot read memory while the target runs, so ForgeM talks to the debug
server's own side door, which reads memory through the debug port without
stopping the CPU (as an IDE's "periodic window update" or logic analyzer
does):

=================  ==========================================  =================
Server             Side channel                                 Typical read
=================  ==========================================  =================
OpenOCD            TCL port: ``read_memory addr 32 n`` (0x1a     a few ms (USB)
                   terminated), falls back to ``mdw``
QEMU               QMP: ``human-monitor-command`` ``xp /nwx``   ~0.3 ms
Renode             monitor: ``sysbus ReadDoubleWord addr``      ~1.5 ms
=================  ==========================================  =================

(pyOCD has no such port; there the analyzer updates at each halt.)

A :class:`Signal` is something to plot: a variable or register address, its
size and kind (unsigned, signed, float) and optionally one bit (a digital
signal such as ``GPIOC.ODR`` bit 13).  :func:`resolve_signal` turns what you
type - ``g_ticks``, ``GPIOC.ODR``, ``0x4001100C``, ``*(uint16_t *)0x2000...`` -
into one, from the ELF's symbol table and the chip's SVD file.

:class:`Sampler` reads all signals in a loop on its own thread and keeps the
samples in ring buffers (time in seconds since start, value).
"""

from __future__ import annotations

import json
import csv
import math
import os
import re
import socket
import struct
import sys
import threading
import time
import tempfile
import uuid
import weakref
from collections import deque
from dataclasses import dataclass, field

from forgem.debug.renode_monitor import MonitorError, RenodeMonitor
from forgem.core.events import (Clock, EventSession, PayloadSchema, Producer, ProducerPolicy,
                                Provenance, Quality, Shape, Source, StreamDescriptor, StreamLimits)


class LiveError(Exception):
    pass


# =================================================================== backends
class LiveMemory:
    """Base: ``read(addr, n)`` returns ``n`` bytes; subclasses implement ``_read_words``."""

    name = "live memory"
    intrusive = False

    def read(self, addr: int, n: int) -> bytes:
        start = addr & ~3
        end = (addr + n + 3) & ~3
        words = self._read_words(start, (end - start) // 4)
        raw = b"".join(struct.pack("<I", w & 0xFFFFFFFF) for w in words)
        return raw[addr - start:addr - start + n]

    def read_u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read(addr, 4))[0]

    def _read_words(self, addr: int, count: int) -> list[int]:
        raise NotImplementedError

    def close(self) -> None:
        pass


def _connect(host: str, port: int, timeout: float) -> socket.socket:
    s = socket.create_connection((host, port), timeout=timeout)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


class QmpMemory(LiveMemory):
    """QEMU's QMP socket (``-qmp tcp:127.0.0.1:PORT,server,nowait``)."""

    name = "QEMU (QMP)"

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 3.0) -> None:
        self.sock = _connect(host, port, timeout)
        self.f = self.sock.makefile("rwb")
        greeting = json.loads(self.f.readline() or b"{}")
        if "QMP" not in greeting:
            raise LiveError("not a QMP server")
        self._call({"execute": "qmp_capabilities"})

    def _call(self, msg: dict):
        self.f.write(json.dumps(msg).encode() + b"\n")
        self.f.flush()
        while True:
            line = self.f.readline()
            if not line:
                raise LiveError("QEMU closed the connection")
            reply = json.loads(line)
            if "return" in reply:
                return reply["return"]
            if "error" in reply:
                raise LiveError(reply["error"].get("desc", "QMP error"))

    def _read_words(self, addr: int, count: int) -> list[int]:
        out = self._call({"execute": "human-monitor-command",
                          "arguments": {"command-line": f"xp /{count}wx {addr:#x}"}})
        words = []
        for line in str(out).splitlines():
            if ":" in line:
                words += [int(w, 16) for w in re.findall(r"0x([0-9a-fA-F]+)", line.split(":", 1)[1])]
        if len(words) < count:
            raise LiveError(f"QEMU could not read {count} word(s) at {addr:#x}: {out.strip()[:80]}")
        return words[:count]

    def close(self) -> None:
        # The makefile() wrapper holds its own reference to the descriptor: closing only the
        # socket would leave the connection open, and QEMU serves one QMP client at a time.
        for handle in (self.f, self.sock):
            try:
                handle.close()
            except OSError:
                pass


class RenodeMemory(LiveMemory):
    """Renode's Monitor (``renode --port PORT``) through the shared :class:`RenodeMonitor`."""

    name = "Renode monitor"

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 5.0) -> None:
        try:
            self._monitor = RenodeMonitor(port, host, timeout)
        except MonitorError as exc:
            raise LiveError(str(exc)) from None

    def _read_words(self, addr: int, count: int) -> list[int]:
        try:
            return [self._monitor.read_double_word(addr + 4 * i) for i in range(count)]
        except MonitorError as exc:
            raise LiveError(str(exc)) from None

    def close(self) -> None:
        self._monitor.close()


class OpenOcdMemory(LiveMemory):
    """OpenOCD's TCL port (``-c "tcl_port PORT"``): commands end with byte 0x1a."""

    name = "OpenOCD (TCL)"

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 3.0) -> None:
        self.sock = _connect(host, port, timeout)
        self._use_mdw = False

    def _cmd(self, cmd: str) -> str:
        self.sock.sendall(cmd.encode() + b"\x1a")
        buf = b""
        while not buf.endswith(b"\x1a"):
            chunk = self.sock.recv(65536)
            if not chunk:
                raise LiveError("OpenOCD closed the TCL connection")
            buf += chunk
        return buf[:-1].decode("latin-1")

    def _read_words(self, addr: int, count: int) -> list[int]:
        if not self._use_mdw:
            out = self._cmd(f"read_memory {addr:#x} 32 {count}")
            vals = re.findall(r"0x([0-9a-fA-F]+)", out)
            if len(vals) >= count:
                return [int(v, 16) for v in vals[:count]]
            self._use_mdw = True        # OpenOCD before 0.12: use mdw
        out = self._cmd(f"mdw {addr:#x} {count}")
        vals = []
        for line in out.splitlines():
            if ":" in line:
                vals += [int(v, 16) for v in line.split(":", 1)[1].split()]
        if len(vals) < count:
            raise LiveError(f"OpenOCD could not read {addr:#x}: {out.strip()[:80]}")
        return vals[:count]

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def connect(kind: str, port: int) -> LiveMemory:
    """Open the side channel of a debug server: ``qemu``, ``renode`` or ``openocd``."""
    cls = {"qemu": QmpMemory, "renode": RenodeMemory, "openocd": OpenOcdMemory}.get(kind)
    if cls is None:
        raise LiveError(f"no live memory access through {kind}")
    try:
        return cls(port)
    except (OSError, ValueError) as exc:
        raise LiveError(f"cannot reach the {kind} side channel on port {port}: {exc}") from None


# ==================================================================== signals
@dataclass
class Signal:
    """One plotted value."""

    label: str
    address: int
    size: int = 4                 # bytes: 1, 2, 4 or 8
    kind: str = "unsigned"        # unsigned, signed, float
    bit: int = -1                 # >= 0: a digital signal (that bit only)
    color: str = ""
    expression: str = ""
    display_label: str = ""
    enabled: bool = True
    display_format: str = "decimal"
    bit_width: int = 1

    @property
    def digital(self) -> bool:
        return self.bit >= 0 and self.bit_width == 1

    def decode(self, raw: bytes) -> float:
        if self.bit >= 0:
            return (int.from_bytes(raw[:self.size], "little") >> self.bit) & ((1 << self.bit_width) - 1)
        if self.kind == "float" and self.size in (4, 8):
            v = struct.unpack("<f" if self.size == 4 else "<d", raw[:self.size])[0]
        else:
            fmt = {1: "b", 2: "h", 4: "i", 8: "q"}[self.size]
            fmt = fmt if self.kind == "signed" else fmt.upper()
            v = struct.unpack("<" + fmt, raw[:self.size])[0]
        return v


_TYPE_SIZES = {"uint8_t": (1, "unsigned"), "int8_t": (1, "signed"), "uint16_t": (2, "unsigned"),
               "int16_t": (2, "signed"), "uint32_t": (4, "unsigned"), "int32_t": (4, "signed"),
               "uint64_t": (8, "unsigned"), "int64_t": (8, "signed"), "float": (4, "float"),
               "double": (8, "float"), "char": (1, "signed"), "short": (2, "signed"), "int": (4, "signed"),
               "unsigned": (4, "unsigned"), "long": (4, "signed")}


def resolve_signal(text: str, elf=None, svd_device=None, declarations: dict[str, str] | None = None) -> Signal:
    """Turn a typed expression into a :class:`Signal`.

    Accepted: ``name`` (a global/static variable from the ELF), ``name.3`` or
    ``name:3`` (one bit of it), ``PERIPH.REG`` or ``PERIPH->REG`` (from the SVD
    file, optionally ``.bit`` / ``:bit``), ``0x4001100C`` and
    ``*(uint16_t *)0x20000000``.  ``declarations`` maps variable names to
    their C declaration (from the code index) to know signedness and floats.
    """
    def validated(signal: Signal) -> Signal:
        if not 0 <= signal.address <= 0xFFFFFFFF - signal.size + 1:
            raise LiveError("The signal address is outside the 32-bit target address space.")
        if signal.bit >= signal.size * 8:
            raise LiveError("The requested bit is outside the signal.")
        if svd_device:
            from forgem.svd.parser import safe_register_read
            start, end = signal.address & ~3, (signal.address + signal.size + 3) & ~3
            for peripheral in svd_device.peripherals:
                for register in peripheral.registers:
                    address = peripheral.register_address(register)
                    if address < end and address + register.byte_size > start and not safe_register_read(peripheral, register):
                        raise LiveError("This address overlaps an SVD register with unsafe read side effects or access.")
        return signal

    t = text.strip()
    bit = -1
    m = re.match(r"^(.*?)(?:[.:\[](\d{1,2})\]?)$", t)
    if m and not re.fullmatch(r"0[xX][0-9a-fA-F]+|\d+", t):
        t, bit = m.group(1).strip(), int(m.group(2))
    m = re.fullmatch(r"\*\s*\(\s*(?:volatile\s+)?(\w+)\s*\*\s*\)\s*(0[xX][0-9a-fA-F]+|\d+)", t)
    if m:
        if m.group(1) not in _TYPE_SIZES:
            raise LiveError("Use a supported scalar type: uint8_t/16_t/32_t/64_t, signed variants, float or double.")
        size, kind = _TYPE_SIZES[m.group(1)]
        return validated(Signal(text.strip(), int(m.group(2), 0), size, kind, bit))
    if re.fullmatch(r"0[xX][0-9a-fA-F]+|\d+", t):
        return validated(Signal(text.strip(), int(t, 0), 4, "unsigned", bit))
    m = re.fullmatch(r"([A-Za-z_]\w*)\s*(?:\.|->)\s*([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?", t)
    if m and svd_device is not None:
        per = svd_device.peripheral(m.group(1))
        if per is not None:
            reg = next((r for r in per.registers if r.name == m.group(2)), None)
            if reg is not None:
                from forgem.svd.parser import safe_register_read
                if not safe_register_read(per, reg):
                    raise LiveError("This SVD register has read side effects, write-only access, or an unsafe "
                                    "aligned neighbor. Automatic monitoring is disabled.")
                if reg.byte_size not in (1, 2, 4, 8):
                    raise LiveError("Live sampling supports 8, 16, 32 or 64-bit registers.")
                if m.group(3):
                    field = next((entry for entry in reg.fields if entry.name == m.group(3)), None)
                    if field is None:
                        raise LiveError(f"Unknown SVD field: {m.group(3)}")
                    return validated(Signal(text.strip(), per.register_address(reg), reg.byte_size, "unsigned",
                                            field.bit_offset, bit_width=field.bit_width))
                if bit >= 8 * reg.byte_size:
                    raise LiveError("The requested bit is outside the register.")
                return validated(Signal(text.strip(), per.register_address(reg), reg.byte_size, "unsigned", bit))
    if re.fullmatch(r"[A-Za-z_]\w*", t) and elf is not None:
        sym = elf.symbols.get(t)
        if sym is not None and sym.type != 2:          # not a function
            if sym.size not in (1, 2, 4, 8):
                raise LiveError("This symbol is not a scalar 1, 2, 4 or 8-byte object. Select a supported "
                                "element using an explicit typed address.")
            size = sym.size
            if bit >= size * 8:
                raise LiveError("The requested bit is outside the variable.")
            kind = "unsigned"
            decl = (declarations or {}).get(t, "")
            if re.search(r"\b(float|double)\b", decl):
                kind = "float"
            elif re.search(r"\b(int|int8_t|int16_t|int32_t|int64_t|char|short|long|signed)\b", decl) and \
                    not re.search(r"\bunsigned\b|\buint", decl):
                kind = "signed"
            return validated(Signal(text.strip(), sym.value, size, kind, bit))
    raise LiveError(f"'{text}' is not a supported global/static scalar, SVD register/field or address. "
                    "Build the active target first; locals and arbitrary C expressions need a stable address.")


# ==================================================================== sampler
RETENTION_BYTES = 384 << 20
ROUND_BYTES = 256
SAMPLE_BYTES = 72
TASK_BYTES = 768
TICK_BYTES = 192


class _RetentionBudget:
    """Conservative retained-data reservations shared by the sampler and its RTOS readers."""

    def __init__(self, limit):
        if type(limit) is not int or limit < ROUND_BYTES:
            raise ValueError("retention_bytes must accommodate a round")
        self.limit = limit
        self._owners = weakref.WeakKeyDictionary()
        self._lock = threading.Lock()

    def reserve(self, owner, amount):
        with self._lock:
            if sum(self._owners.values()) + amount > self.limit:
                return False
            self._owners[owner] = self._owners.get(owner, 0) + amount
            return True

    def release(self, owner, amount):
        with self._lock:
            remaining = self._owners.get(owner, 0) - amount
            if remaining < 0:
                raise RuntimeError("retention accounting underflow")
            self._owners[owner] = remaining

    @property
    def used(self):
        with self._lock:
            return sum(self._owners.values())


@dataclass
class Trace:
    signal: Signal
    times: deque = field(default_factory=lambda: deque(maxlen=200_000))
    values: deque = field(default_factory=lambda: deque(maxlen=200_000))
    windows: deque = field(default_factory=lambda: deque(maxlen=200_000))
    evicted: int = 0


@dataclass(frozen=True, slots=True, init=False)
class ReadWindow:
    """One shared immutable packed window, instead of five retained Python integers."""

    _packed: bytes
    sample_count: int
    _format = struct.Struct("<5Q")

    def __init__(self, seq, epoch, request_ns, begin_ns, end_ns, sample_count=0):
        object.__setattr__(self, "_packed", self._format.pack(seq, epoch, request_ns, begin_ns, end_ns))
        object.__setattr__(self, "sample_count", sample_count)

    @property
    def seq(self):
        return struct.unpack_from("<Q", self._packed, 0)[0]

    @property
    def epoch(self):
        return struct.unpack_from("<Q", self._packed, 8)[0]

    @property
    def request_ns(self):
        return struct.unpack_from("<Q", self._packed, 16)[0]

    @property
    def begin_ns(self):
        return struct.unpack_from("<Q", self._packed, 24)[0]

    @property
    def end_ns(self):
        return struct.unpack_from("<Q", self._packed, 32)[0]

    @property
    def charge(self):
        return ROUND_BYTES + SAMPLE_BYTES * self.sample_count

    def as_dict(self):
        return dict(zip(("seq", "epoch", "request_ns", "begin_ns", "end_ns"), self._format.unpack(self._packed)))


def _sample_writer(session, stream_id, category, clock, method, provenance=None):
    descriptor = StreamDescriptor(
        stream_id, session.session_id, Source("sampler", stream_id), Producer("forgem.live", 1),
        Shape.EVENT, category, PayloadSchema(category, 1), clock,
        provenance or Provenance("sampled", method, assumptions=("reads are sequential, not simultaneous",)),
        loss_measurable=False, loss_reason="polling cannot observe changes between reads",
        limits=StreamLimits(max_item_bytes=256 * 1024))
    return session.open_stream(descriptor, ProducerPolicy.LIVE)


def _portable_value(value):
    return {"nonfinite_float": value.hex()} if isinstance(value, float) and not math.isfinite(value) else value


class Sampler:
    """Read every signal in a loop on a background thread.

    ``rate_hz`` is the wanted sampling rate; the real one (shown in the UI)
    depends on the side channel.  ``open_memory`` is called on the sampler's
    thread (sockets stay on one thread).

    Stopping never waits on the caller's thread: :meth:`request_stop` ends the
    run at once (no sample is recorded after it returns) and the worker closes
    the side channel in the background.  Each run owns its own stop token, so a
    run that is still closing cannot record into, or stop, a newer run. A new
    run waits on its worker for the side channel, because QEMU
    serves one QMP client at a time.  :meth:`stop` keeps the blocking contract
    for non-GUI callers.  ``on_finished`` is called on the worker thread after
    its connection is closed.
    """

    def __init__(self, open_memory, rate_hz: float = 200.0, on_finished=None,
                 retention_rounds: int = 200_000, retention_bytes: int = RETENTION_BYTES) -> None:
        if type(retention_rounds) is not int or not 1 <= retention_rounds <= 200_000:
            raise ValueError("retention_rounds must be in 1..200000")
        self.open_memory = open_memory
        self.rate_hz = rate_hz
        self.on_finished = on_finished
        self.traces: list[Trace] = []
        self.extra_reads: list = []         # run each round (RTOS sampler): observe/commit or callable(memory, t)
        self.error = ""
        self.backend = ""
        self.samples = 0
        self.started = 0.0
        self._lock = threading.Lock()
        self._transport_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._threads: list[threading.Thread] = []
        self._workers: set[threading.Thread] = set()
        self._generation = 0
        self._account_generation = 0
        self._active_seconds = 0.0
        self._active_since = 0.0
        self._retention = retention_rounds
        self._rounds = deque(maxlen=retention_rounds)
        self._retention_budget = _RetentionBudget(retention_bytes)
        self._trace_charges = {}
        self._budget_evicted = 0
        self._observed = self._rejected = self._aborted = self._evicted = 0
        self._sequence = 0
        self._event_rejected = 0
        self._disposed = False
        self._observation_begin = self._observation_end = None
        self.events = EventSession("live-" + uuid.uuid4().hex)
        self.clock = Clock("host-monotonic", self.events.session_id, "ns",
                           resolution=max(1, math.ceil(time.get_clock_info("monotonic").resolution * 1e9)))
        self._writer = _sample_writer(self.events, "sampler-rounds", "signal", self.clock,
                                      "sequential target memory reads")

    # ---------------------------------------------------------------- set-up
    def add(self, sig: Signal) -> Trace:
        with self._lock:
            existing = next((trace for trace in self.traces if trace.signal.label == sig.label), None)
            if existing:
                return existing
            charge = (32 << 10) + sum(sys.getsizeof(value) for value in vars(sig).values())
            while not self._retention_budget.reserve(self, charge):
                if not self._rounds:
                    raise LiveError("Sampler retention budget cannot accommodate another signal")
                self._evict_round(budget=True)
            tr = Trace(sig, deque(maxlen=self._retention), deque(maxlen=self._retention),
                       deque(maxlen=self._retention))
            self.traces.append(tr)
            self._trace_charges[id(tr)] = charge
            return tr

    def remove(self, label: str) -> None:
        with self._lock:
            for trace in self.traces:
                if trace.signal.label == label:
                    trace.times.clear()
                    trace.values.clear()
                    trace.windows.clear()
                    self._retention_budget.release(self, self._trace_charges.pop(id(trace)))
            self.traces = [t for t in self.traces if t.signal.label != label]

    def _evict_round(self, budget=False):
        window = self._rounds.popleft()
        self._retention_budget.release(self, window.charge)
        self._evicted += 1
        self._budget_evicted += int(budget)
        self._writer.report_evicted(1)
        for trace in self.traces:
            if trace.windows and trace.windows[0] is window:
                trace.times.popleft()
                trace.values.popleft()
                trace.windows.popleft()
                trace.evicted += 1

    def clear(self) -> None:
        with self._lock:
            for t in self.traces:
                t.times.clear()
                t.values.clear()
                t.windows.clear()
                t.evicted = 0
            self._retention_budget.release(self, sum(window.charge for window in self._rounds))
            self._rounds.clear()
            self._budget_evicted = 0
            self._observed = self._rejected = self._aborted = self._evicted = self._event_rejected = 0
            self._observation_begin = self._observation_end = None
            self.started = time.monotonic()
            self.samples = 0
            self._generation += 1
            self._account_generation += 1
            if not self._disposed:
                self._writer.discontinuity("sample history cleared")
            self._active_seconds = 0.0
            self._active_since = time.monotonic() if self._active_since else 0.0

    @property
    def running(self) -> bool:
        """The current run is acquiring (or connecting) and no stop was requested."""
        with self._lock:
            return self._running()

    def _running(self) -> bool:
        return self._thread in self._workers and not self._stop.is_set()

    @property
    def closing(self) -> bool:
        """A stopped run is still closing its side-channel connection in the background."""
        with self._lock:
            return len(self._workers) > int(self._running())

    def has_samples(self) -> bool:
        """True when any trace holds recorded samples (safe from the UI thread)."""
        with self._lock:
            return any(trace.times for trace in self.traces)

    @property
    def actual_rate(self) -> float:
        el = self._active_seconds + (time.monotonic() - self._active_since if self._active_since else 0.0)
        return self.samples / el if el > 0 else 0.0

    def start(self) -> None:
        with self._lock:
            if self._running() or self._disposed:
                return
            if self._sequence:
                self._writer.discontinuity("sampling restarted")
                for reader in self.extra_reads:
                    if isinstance(reader, RtosSampler):
                        reader.discontinuity("sampling restarted")
            stop = self._stop = threading.Event()
            self.error = ""
            if not self.started:
                self.started = time.monotonic()
            thread = threading.Thread(target=self._run, args=(stop,), name="forgem-live-sampler",
                                      daemon=True)
            self._thread = thread
            self._threads = [entry for entry in self._threads if entry.is_alive()] + [thread]
            self._workers.add(thread)
            try:
                thread.start()
            except RuntimeError:
                self._threads.remove(thread)
                self._workers.remove(thread)
                raise

    def request_stop(self) -> None:
        """End the current run without waiting: safe on the Qt GUI thread."""
        with self._lock:
            self._request_stop_locked()

    def _request_stop_locked(self) -> None:
        self._stop.set()
        if self._active_since:
            self._active_seconds += time.monotonic() - self._active_since
            self._active_since = 0.0

    def stop(self, wait: float = 2.0) -> None:
        """End the current run and wait up to ``wait`` seconds for every run to close (blocking)."""
        self.request_stop()
        self.wait_closed(wait)

    def dispose(self) -> None:
        """End the session without waiting for transport cleanup; retained samples remain inspectable."""
        with self._lock:
            if self._disposed:
                return
            self._disposed = True
            self._request_stop_locked()
        self.events.close(drain_timeout=0)

    def accounting(self) -> dict:
        """Round counters since Clear, independent of per-signal retention and delivery loss."""
        with self._lock:
            status = self._writer.status()
            first = self._rounds[0] if self._rounds else None
            last = self._rounds[-1] if self._rounds else None
            return {"observed": self._observed, "accepted": self.samples, "retained": len(self._rounds),
                    "evicted": self._evicted, "rejected": self._rejected, "aborted": self._aborted,
                    "in_flight": self._observed - self.samples - self._rejected - self._aborted,
                    "event_rejected": self._event_rejected, "delivery_dropped": dict(status.dropped),
                    "unrouted": status.unrouted, "source_loss": None,
                    "retention_bytes": self._retention_budget.used,
                    "retention_limit_bytes": self._retention_budget.limit,
                    "budget_evicted_rounds": self._budget_evicted,
                    "queue_limit_bytes": self.events.budget.max_bytes,
                    "observation_window_ns": (self._observation_begin, self._observation_end),
                    "retained_window_ns": (first.begin_ns, last.end_ns) if first else None}

    def discontinuity(self, reason: str) -> None:
        """Invalidate in-flight rounds across a known target reset or clock discontinuity."""
        with self._lock:
            self._generation += 1
            if not self._disposed:
                self._writer.discontinuity(reason)
            for reader in self.extra_reads:
                if isinstance(reader, RtosSampler):
                    reader.discontinuity(reason)

    def wait_closed(self, timeout: float) -> bool:
        """Join every run's worker within ``timeout`` seconds in total; True when all have closed."""
        deadline = time.monotonic() + max(0.0, timeout)
        with self._lock:
            threads = list(self._threads)
        for thread in threads:
            if thread is threading.current_thread():
                continue
            thread.join(max(0.0, deadline - time.monotonic()))
        with self._lock:
            self._threads = [thread for thread in self._threads if thread.is_alive()]
            return not self._threads

    # ------------------------------------------------------------------ loop
    def _run(self, stop: threading.Event) -> None:
        try:
            with self._transport_lock:
                if not stop.is_set():
                    self._acquire(stop)
        finally:
            with self._lock:
                self._workers.remove(threading.current_thread())
            callback = self.on_finished
            if callback is not None:
                try:
                    callback()
                except Exception:  # noqa: BLE001 - a notification must not keep a worker alive
                    pass

    def _acquire(self, stop: threading.Event) -> None:
        try:
            mem = self.open_memory()
        except Exception as exc:  # noqa: BLE001 - shown in the UI
            with self._lock:
                if not stop.is_set():
                    self.error = str(exc) or type(exc).__name__
            return
        try:
            with self._lock:
                if stop.is_set():
                    return
                self.backend = mem.name
                self._active_since = time.monotonic()
            while not stop.is_set():
                pace_start_ns = time.perf_counter_ns()
                t0 = time.monotonic()
                request_ns = time.monotonic_ns()
                with self._lock:
                    traces = [trace for trace in self.traces if trace.signal.enabled]
                    extra = list(self.extra_reads)
                    generation = self._generation
                    account_generation = self._account_generation
                    stamp = t0 - self.started
                    seq = self._sequence
                    self._sequence += 1
                    self._observed += 1
                begin_ns = time.monotonic_ns()
                readings, rtos = [], []
                try:
                    for tr in traces:
                        if stop.is_set():
                            break
                        value = tr.signal.decode(mem.read(tr.signal.address, tr.signal.size))
                        readings.append((tr, value))
                    for fn in extra:
                        if stop.is_set():
                            break
                        if isinstance(fn, RtosSampler):
                            read_start = time.monotonic_ns()
                            reader_generation = fn.generation
                            observation = fn.observe(mem)
                            rtos.append((fn, observation, read_start, time.monotonic_ns(), reader_generation))
                        else:
                            fn(mem, stamp)
                except Exception:
                    with self._lock:
                        if account_generation == self._account_generation:
                            if stop.is_set() or generation != self._generation:
                                self._aborted += 1
                            else:
                                self._rejected += 1
                            self._observation_end = time.monotonic_ns()
                            if self._observation_begin is None:
                                self._observation_begin = begin_ns
                    raise
                end_ns = time.monotonic_ns()
                with self._lock:
                    if generation != self._generation and account_generation == self._account_generation:
                        self._aborted += 1
                        if self._observation_begin is None:
                            self._observation_begin = begin_ns
                        self._observation_end = end_ns
                    if generation == self._generation:
                        if self._observation_begin is None:
                            self._observation_begin = begin_ns
                        self._observation_end = end_ns
                        if stop.is_set():
                            self._aborted += 1
                        else:
                            active = {id(trace) for trace in self.traces}
                            readings = [(tr, value) for tr, value in readings if id(tr) in active]
                            epoch = self._writer.epoch
                            window = ReadWindow(seq, epoch, request_ns, begin_ns, end_ns, len(readings))
                            charge = window.charge
                            if charge + sum(self._trace_charges.values()) <= self._retention_budget.limit:
                                if len(self._rounds) == self._retention:
                                    self._evict_round()
                                while not self._retention_budget.reserve(self, charge):
                                    if not self._rounds:
                                        if not any(isinstance(reader, RtosSampler) and
                                                   reader.release_retained_for_round(self._retention_budget)
                                                   for reader in extra):
                                            break
                                        continue
                                    self._evict_round(budget=True)
                                else:
                                    self._rounds.append(window)
                                    for tr, value in readings:
                                        tr.times.append(stamp)
                                        tr.values.append(value)
                                        tr.windows.append(window)
                            if not self._rounds or self._rounds[-1] is not window:
                                self._evicted += 1
                                self._budget_evicted += 1
                                self._writer.report_evicted(1)
                                for tr, _ in readings:
                                    tr.evicted += 1
                            self.samples += 1
                            result = self._writer.write_fields(
                                seq=seq, type="signal.round.sample", epoch=epoch,
                                t_window=(begin_ns, end_ns), payload={
                                    "request_ns": request_ns,
                                    "samples": tuple((tr.signal.label, _portable_value(value)) for tr, value in readings)},
                                quality=Quality.PARTIAL if len(readings) != len(traces) else Quality.EXACT)
                            if not result.accepted:
                                self._event_rejected += 1
                            for fn, observation, read_start, read_end, reader_generation in rtos:
                                if fn in self.extra_reads:
                                    fn.bind_events(self.events, self.clock, self._retention_budget)
                                    task, _, name = observation
                                    needed = TASK_BYTES + sys.getsizeof(name) + TICK_BYTES if task else 0
                                    while (len(self._rounds) > 1 and self._retention_budget.used + needed >
                                           self._retention_budget.limit):
                                        self._evict_round(budget=True)
                                    fn.commit(observation, fn.display_time(read_start),
                                              (read_start, read_end), reader_generation)
                    if stop.is_set():
                        return
                left = 1.0 / max(1.0, self.rate_hz) - (time.perf_counter_ns() - pace_start_ns) / 1e9
                if left > 0:
                    stop.wait(left)
        except Exception as exc:  # noqa: BLE001 - the session ended or the target went away
            with self._lock:
                if not stop.is_set():
                    self.error = str(exc) or type(exc).__name__
        finally:
            with self._lock:
                if stop is self._stop and self._active_since:
                    self._active_seconds += time.monotonic() - self._active_since
                    self._active_since = 0.0
            try:
                mem.close()
            except Exception:  # noqa: BLE001 - closing a transport that already failed
                pass

    def snapshot(self, label: str) -> tuple[list[float], list[float]]:
        with self._lock:
            tr = next((t for t in self.traces if t.signal.label == label), None)
            return (list(tr.times), list(tr.values)) if tr else ([], [])

    def export_csv(self, path: str, cancel=None) -> int:
        """Write all traces as CSV (time_s, label, value); returns the row count."""
        with self._lock:
            snapshots = [(trace.signal.display_label or trace.signal.label, list(trace.times), list(trace.values))
                         for trace in self.traces]

        def write_rows(output):
            rows = 0
            writer = csv.writer(output)
            writer.writerow(["time_s", "signal", "value"])
            for label, times, values in snapshots:
                for stamp, value in zip(times, values):
                    self._check_export_cancel(cancel)
                    writer.writerow([f"{stamp:.6f}", label, str(value)])
                    rows += 1
            return rows

        if os.path.normcase(os.fspath(path)) == os.path.normcase(os.devnull):
            with open(os.devnull, "w", encoding="utf-8", newline="") as output:
                return write_rows(output)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", delete=False,
                                             dir=os.path.dirname(os.path.abspath(path))) as output:
                temporary = output.name
                rows = write_rows(output)
                output.flush()
                os.fsync(output.fileno())
            self._check_export_cancel(cancel)
            os.replace(temporary, path)
            temporary = None
            return rows
        finally:
            if temporary is not None:
                os.unlink(temporary)

    @staticmethod
    def _check_export_cancel(cancel):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Sample export cancelled")

    def export_observations(self, path: str, cancel=None) -> int:
        """Version 1 JSON Lines export, explicitly requested by the caller.

        No record is created. A same-directory temporary file is replaced only
        after successful serialization; the old CSV contract is untouched.
        """
        with self._lock:
            snapshots = [(trace.signal.label, trace.signal.display_label or trace.signal.label, trace.evicted,
                          list(trace.windows), list(trace.values)) for trace in self.traces]
            counts = {"observed": self._observed, "accepted": self.samples, "retained": len(self._rounds),
                      "evicted": self._evicted, "rejected": self._rejected, "aborted": self._aborted,
                      "source_loss": None, "event_rejected": self._event_rejected,
                      "retention_bytes": self._retention_budget.used,
                      "retention_limit_bytes": self._retention_budget.limit,
                      "budget_evicted_rounds": self._budget_evicted,
                      "delivery_dropped": dict(self._writer.status().dropped),
                      "delivery_scope": "event-stream-lifetime",
                      "in_flight": self._observed - self.samples - self._rejected - self._aborted}
            bounds = (self._rounds[0].begin_ns, self._rounds[-1].end_ns) if self._rounds else None
            observation = (self._observation_begin, self._observation_end)
        header = {"format": "forgem.sampler.observations", "version": 1, "evt_schema": 1,
                  "session_id": self.events.session_id, "stream_id": "sampler-rounds",
                  "source": {"kind": "sampler", "instance": "sequential-memory-reads"},
                  "clock": {"domain": "host-monotonic", "scope": self.clock.scope, "unit": "ns",
                            "resolution": int(self.clock.resolution)},
                  "provenance": "sampled", "assumptions": ["sequential reads", "no exact sample instant",
                                                           "changes between reads are unknown"],
                  "shape": "event", "completeness": "retained-window-only",
                  "observation_window_ns": observation, "retained_window_ns": bounds,
                  "counts": counts, "signals": [{"id": label, "label": display, "evicted": evicted,
                                                "retained": len(windows)}
                                               for label, display, evicted, windows, _ in snapshots]}
        rows, temporary = 0, None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", delete=False,
                                             dir=os.path.dirname(os.path.abspath(path))) as output:
                temporary = output.name
                output.write(json.dumps(header, allow_nan=False) + "\n")
                for label, _, _, windows, values in snapshots:
                    for window, value in zip(windows, values):
                        self._check_export_cancel(cancel)
                        output.write(json.dumps({**window.as_dict(), "signal": label, "value": _portable_value(value)},
                                                allow_nan=False) + "\n")
                        rows += 1
                output.flush()
                os.fsync(output.fileno())
            self._check_export_cancel(cancel)
            os.replace(temporary, path)
            temporary = None
            return rows
        finally:
            if temporary is not None:
                os.unlink(temporary)


# ================================================================ RTOS sampler
class RtosSampler:
    """Which FreeRTOS task runs, sampled live: ``pxCurrentTCB`` and ``xTickCount``.

    Task names are read from the TCB once per new TCB only when ``name_offset``
    is known from debug metadata. Otherwise a TCB address is shown. Kept: a timeline of
    observed (time, task) changes, per-task sample counts, and
    (time, tick) points for the tick rate.
    """

    def __init__(self, current_tcb_addr: int, tick_addr: int, name_offset: int | None = None,
                 retention: int = 100_000, retention_bytes: int = RETENTION_BYTES) -> None:
        if type(retention) is not int or not 1 <= retention <= 100_000:
            raise ValueError("retention must be in 1..100000")
        self.current_tcb_addr = current_tcb_addr
        self.tick_addr = tick_addr
        self.name_offset = name_offset
        self.names: dict[int, str] = {}
        self.timeline: deque = deque(maxlen=retention)
        self.windows: deque = deque(maxlen=retention)
        self._changes: deque = deque(maxlen=retention)
        self._task_charges = deque()
        self._retention_budget = _RetentionBudget(retention_bytes)
        self.budget_evicted = self.tick_budget_evicted = 0
        self.counts: dict[int, int] = {}
        self.ticks: deque = deque(maxlen=20_000)         # (time, tick)
        self.tick_evicted = self.tick_discarded = 0
        self.tick_discontinuities = 0
        self._last_tick = None
        self.switches = 0
        self.observed = self.evicted = self.missing = 0
        self._first_time = self._last_time = None
        self._first_window = self._last_window = None
        self._sequence = self._change_sequence = 0
        self._writers = ()
        self._event_session = None
        self._display_origin_ns = None
        self._last = None
        self._lock = threading.Lock()
        self._generation = 0

    @property
    def generation(self):
        with self._lock:
            return self._generation

    def display_time(self, now_ns=None):
        with self._lock:
            now_ns = time.monotonic_ns() if now_ns is None else now_ns
            if self._display_origin_ns is None:
                self._display_origin_ns = now_ns
            return (now_ns - self._display_origin_ns) / 1e9

    def __call__(self, mem: LiveMemory, t: float) -> None:
        begin = time.monotonic_ns()
        observation = self.observe(mem)
        self.commit(observation, t, (begin, time.monotonic_ns()))

    def bind_events(self, session, clock, budget=None) -> None:
        with self._lock:
            if budget is not None and budget is not self._retention_budget:
                charge = sum(self._task_charges) + TICK_BYTES * len(self.ticks)
                while not budget.reserve(self, charge):
                    if self.timeline:
                        self._evict_task(budget=True)
                    elif self.ticks:
                        self._evict_tick(budget=True)
                    charge = sum(self._task_charges) + TICK_BYTES * len(self.ticks)
                self._retention_budget.release(self, charge)
                self._retention_budget = budget
            if self._event_session is session:
                return
            prefix = "rtos-" + uuid.uuid4().hex
            task = _sample_writer(session, prefix + "-task", "rtos.current-task", clock,
                                  "pxCurrentTCB read through live memory")
            tick = _sample_writer(session, prefix + "-tick", "rtos.tick", clock,
                                  "xTickCount read through live memory")
            change = _sample_writer(session, prefix + "-change", "rtos.current-task", clock,
                                    "consecutive task observations differ",
                                    Provenance("derived", "consecutive task observations differ",
                                               inputs=(task.stream_id,),
                                               assumptions=("unobserved switches are unknown",)))
            self._writers = task, tick, change
            self._event_session = session

    def _evict_task(self, budget=False):
        _, old = self.timeline.popleft()
        self.windows.popleft()
        self._changes.popleft()
        self._retention_budget.release(self, self._task_charges.popleft())
        if self._changes and self._changes[0]:
            self._changes[0] = False
            self.switches -= 1
        self.evicted += 1
        self.budget_evicted += int(budget)
        self.counts[old] -= 1
        if not self.counts[old]:
            del self.counts[old]
            self.names.pop(old, None)
        if self._writers:
            self._writers[0].report_evicted(1)

    def _evict_tick(self, budget=False):
        self.ticks.popleft()
        self._retention_budget.release(self, TICK_BYTES)
        self.tick_evicted += 1
        self.tick_budget_evicted += int(budget)
        if self._writers:
            self._writers[1].report_evicted(1)

    def _clear_ticks(self):
        self._retention_budget.release(self, TICK_BYTES * len(self.ticks))
        self.ticks.clear()

    def release_retained_for_round(self, budget):
        """Make space for the latest signal round when no older signal rounds remain."""
        with self._lock:
            if budget is not self._retention_budget:
                return False
            if self.timeline:
                self._evict_task(budget=True)
            elif self.ticks:
                self._evict_tick(budget=True)
            else:
                return False
            return True

    def discontinuity(self, reason: str) -> None:
        with self._lock:
            self._generation += 1
            self._last = None
            self.tick_discarded += len(self.ticks)
            self.tick_discontinuities += 1
            self._clear_ticks()
            self._last_tick = None
            for writer in self._writers:
                if writer.status().state == "open":
                    writer.discontinuity(reason)

    def observe(self, mem: LiveMemory) -> tuple[int, int, str | None]:
        """Read the running task, the tick and a new task's name (blocking memory reads)."""
        tcb = mem.read_u32(self.current_tcb_addr)
        tick = mem.read_u32(self.tick_addr) if self.tick_addr else 0
        name = None
        with self._lock:
            known = tcb in self.names
            name_offset = self.name_offset
        if tcb and not known:
            try:
                raw = mem.read(tcb + name_offset, 16) if name_offset is not None else b""
                text = raw.split(b"\0", 1)[0].decode("ascii", "replace")
                name = text if text.isprintable() and text else f"TCB@{tcb:#x}"
            except LiveError:
                name = f"TCB@{tcb:#x}"
        return tcb, tick, name

    def commit(self, observation: tuple[int, int, str | None], t: float,
               window: tuple[int, int] | None = None, generation: int | None = None) -> None:
        """Record one observation (no memory access): the sampler calls it only while its run is current."""
        tcb, tick, name = observation
        with self._lock:
            if generation is not None and generation != self._generation:
                return
            self.observed += 1
            seq = self._sequence
            self._sequence += 1
            if self._first_time is None:
                self._first_time = t
            self._last_time = t
            if self._first_window is None:
                self._first_window = window
            self._last_window = window
            if self.tick_addr:
                if self._last_tick is not None and tick < self._last_tick:
                    self.tick_discarded += len(self.ticks)
                    self.tick_discontinuities += 1
                    self._clear_ticks()
                    if self._writers:
                        self._writers[1].discontinuity("tick counter decreased; wrap or reset is unknown")
                self._last_tick = tick
                if tcb:
                    if len(self.ticks) == self.ticks.maxlen:
                        self._evict_tick()
                    while not self._retention_budget.reserve(self, TICK_BYTES):
                        if not self.ticks:
                            self.tick_evicted += 1
                            self.tick_budget_evicted += 1
                            if self._writers:
                                self._writers[1].report_evicted(1)
                            break
                        self._evict_tick(budget=True)
                    else:
                        self.ticks.append((t, tick))
            if not tcb:
                self.missing += 1
                self._last = None
                if self._writers:
                    task, tick_writer, _ = self._writers
                    task.write_fields(seq=seq, type="rtos.current-task.sample", epoch=task.epoch,
                                      t_window=window, payload={"tcb": None}, quality=Quality.PARTIAL)
                    if self.tick_addr:
                        tick_writer.write_fields(seq=seq, type="rtos.tick.sample", epoch=tick_writer.epoch,
                                                 t_window=window, payload={"tick": tick})
                return
            if len(self.timeline) == self.timeline.maxlen:
                self._evict_task()
            name = name if name is not None else self.names.get(tcb)
            charge = TASK_BYTES + sys.getsizeof(name)
            changed = self._last is not None and tcb != self._last
            self._last = tcb
            while not self._retention_budget.reserve(self, charge):
                if not self.timeline:
                    self.evicted += 1
                    self.budget_evicted += 1
                    if self._writers:
                        self._writers[0].report_evicted(1)
                    break
                self._evict_task(budget=True)
            else:
                if name is not None:
                    self.names[tcb] = name
                retained_change = changed and bool(self.timeline)
                self.timeline.append((t, tcb))
                self.windows.append(window)
                self._changes.append(retained_change)
                self._task_charges.append(charge)
                self.counts[tcb] = self.counts.get(tcb, 0) + 1
                self.switches += int(retained_change)
            if self._writers:
                task, tick_writer, change = self._writers
                task.write_fields(seq=seq, type="rtos.current-task.sample", epoch=task.epoch,
                                  t_window=window, payload={"tcb": tcb, "name": name})
                if self.tick_addr:
                    tick_writer.write_fields(seq=seq, type="rtos.tick.sample", epoch=tick_writer.epoch,
                                             t_window=window, payload={"tick": tick})
                if changed:
                    change.write_fields(seq=self._change_sequence, type="rtos.current-task.change-observed",
                                        epoch=change.epoch, t_window=window, payload={"tcb": tcb, "sample_seq": seq})
                    self._change_sequence += 1

    def reset(self) -> None:
        with self._lock:
            self._generation += 1
            self.timeline.clear()
            self.windows.clear()
            self._changes.clear()
            self._retention_budget.release(self, sum(self._task_charges))
            self._task_charges.clear()
            self.counts.clear()
            self.names.clear()
            self._clear_ticks()
            self.switches = 0
            self._last = None
            self.observed = self.evicted = self.missing = 0
            self.tick_evicted = self.tick_discarded = self.tick_discontinuities = 0
            self.budget_evicted = self.tick_budget_evicted = 0
            self._last_tick = None
            self._first_time = self._last_time = None
            self._first_window = self._last_window = None
            for writer in self._writers:
                if writer.status().state == "open":
                    writer.discontinuity("RTOS observation history cleared")

    def data(self):
        with self._lock:
            changes = []
            for point in self.timeline:
                if not changes or point[1] != changes[-1][1]:
                    changes.append(point)
            return changes, dict(self.counts), list(self.ticks), dict(self.names), self.switches

    def sampled_data(self):
        """Actual retained observations, never intervals inferred between them."""
        with self._lock:
            return list(self.timeline), dict(self.counts), list(self.ticks), dict(self.names), self.switches

    def retained_task_count(self):
        with self._lock:
            return len(self.counts)

    def accounting(self):
        with self._lock:
            return {"observed": self.observed, "retained": len(self.timeline), "evicted": self.evicted,
                    "missing": self.missing, "source_loss": None, "provenance": "sampled",
                    "retention_bytes": self._retention_budget.used,
                    "retention_limit_bytes": self._retention_budget.limit,
                    "budget_evicted_tasks": self.budget_evicted,
                    "budget_evicted_ticks": self.tick_budget_evicted,
                    "observation_window_s": (self._first_time, self._last_time),
                    "observation_window_ns": (self._first_window[0], self._last_window[1])
                    if self._first_window and self._last_window else None,
                    "retained_window_s": (self.timeline[0][0], self.timeline[-1][0]) if self.timeline else None,
                    "retained_window_ns": (self.windows[0][0], self.windows[-1][1])
                    if self.windows and self.windows[0] and self.windows[-1] else None,
                    "tick_window_s": (self.ticks[0][0], self.ticks[-1][0]) if self.ticks else None,
                    "tick_retained": len(self.ticks), "tick_evicted": self.tick_evicted,
                    "tick_discarded_at_discontinuity": self.tick_discarded,
                    "tick_unretained_missing_task": self.missing if self.tick_addr else 0,
                    "tick_discontinuities": self.tick_discontinuities}

    def cpu_share(self) -> dict[str, float]:
        """Task name -> share of samples (0..1) in which it was running."""
        tl, counts, _ticks, names, _sw = self.data()
        total = sum(counts.values()) or 1
        return {names.get(k, f"{k:#x}"): v / total for k, v in sorted(counts.items(), key=lambda kv: -kv[1])}

    def tick_rate(self, window: float = 1.0) -> float:
        with self._lock:
            ticks = list(self.ticks)
        if len(ticks) < 2:
            return 0.0
        t_end, k_end = ticks[-1]
        older = [p for p in ticks if p[0] >= t_end - window]
        t0, k0 = older[0]
        return (k_end - k0) / (t_end - t0) if t_end > t0 else 0.0
