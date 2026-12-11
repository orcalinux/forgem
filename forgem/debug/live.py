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
import re
import socket
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass, field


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
    """Renode's monitor (``renode --port PORT``), telnet-style text protocol."""

    name = "Renode monitor"
    _PROMPT = re.compile(rb"\(([\w-]+)\)\s*$")

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 5.0) -> None:
        self.sock = _connect(host, port, timeout)
        # the monitor first replays the start-up script; wait until it goes quiet
        self.sock.settimeout(0.4)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            try:
                if not self.sock.recv(65536):
                    raise LiveError("Renode closed the monitor connection")
            except socket.timeout:
                break
        self.sock.settimeout(timeout)

    @staticmethod
    def _clean(b: bytes) -> bytes:
        b = re.sub(rb"\xff[\xfb-\xfe].", b"", b)
        b = re.sub(rb"\xff.", b"", b)
        return re.sub(rb"\x1b\[[0-9;?]*[A-Za-z]", b"", b)

    def _answer(self, cmd: str) -> str:
        """Send one command; return what it printed (up to the next prompt after the echo)."""
        self.sock.sendall(cmd.encode() + b"\n")
        buf = b""
        end = time.monotonic() + 5
        echo = cmd.encode()
        while time.monotonic() < end:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                raise LiveError("Renode closed the monitor connection")
            buf += chunk
            text = self._clean(buf)
            at = text.rfind(echo)
            if at >= 0 and self._PROMPT.search(text[at + len(echo):]):
                return text[at + len(echo):].decode("latin-1")
        raise LiveError(f"Renode did not answer '{cmd}'")

    def _read_words(self, addr: int, count: int) -> list[int]:
        words = []
        for i in range(count):
            out = self._answer(f"sysbus ReadDoubleWord {addr + 4 * i:#x}")
            vals = re.findall(r"^\s*0x([0-9A-Fa-f]+)\s*$", out, re.M)
            if not vals:
                raise LiveError(f"Renode could not read {addr + 4 * i:#x}: {out.strip()[-80:]}")
            words.append(int(vals[-1], 16))
        return words

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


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
@dataclass
class Trace:
    signal: Signal
    times: deque = field(default_factory=lambda: deque(maxlen=200_000))
    values: deque = field(default_factory=lambda: deque(maxlen=200_000))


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

    def __init__(self, open_memory, rate_hz: float = 200.0, on_finished=None) -> None:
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
        self._active_seconds = 0.0
        self._active_since = 0.0

    # ---------------------------------------------------------------- set-up
    def add(self, sig: Signal) -> Trace:
        with self._lock:
            existing = next((trace for trace in self.traces if trace.signal.label == sig.label), None)
            if existing:
                return existing
            tr = Trace(sig)
            self.traces.append(tr)
            return tr

    def remove(self, label: str) -> None:
        with self._lock:
            self.traces = [t for t in self.traces if t.signal.label != label]

    def clear(self) -> None:
        with self._lock:
            for t in self.traces:
                t.times.clear()
                t.values.clear()
            self.started = time.monotonic()
            self.samples = 0
            self._generation += 1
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
            if self._running():
                return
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
            self._stop.set()
            if self._active_since:
                self._active_seconds += time.monotonic() - self._active_since
                self._active_since = 0.0

    def stop(self, wait: float = 2.0) -> None:
        """End the current run and wait up to ``wait`` seconds for every run to close (blocking)."""
        self.request_stop()
        self.wait_closed(wait)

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
                t0 = time.monotonic()
                with self._lock:
                    traces = [trace for trace in self.traces if trace.signal.enabled]
                    extra = list(self.extra_reads)
                    generation = self._generation
                stamp = t0 - self.started
                readings = [(tr, tr.signal.decode(mem.read(tr.signal.address, tr.signal.size)))
                            for tr in traces if not stop.is_set()]
                with self._lock:
                    if stop.is_set():
                        return
                    if generation == self._generation:
                        for tr, value in readings:
                            if tr in self.traces:
                                tr.times.append(stamp)
                                tr.values.append(value)
                for fn in extra:
                    if stop.is_set():
                        return
                    if isinstance(fn, RtosSampler):
                        observation = fn.observe(mem)
                        with self._lock:
                            if stop.is_set():
                                return
                            fn.commit(observation, stamp)
                    else:
                        fn(mem, stamp)
                with self._lock:
                    if stop.is_set():
                        return
                    self.samples += 1
                left = 1.0 / max(1.0, self.rate_hz) - (time.monotonic() - t0)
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

    def export_csv(self, path: str) -> int:
        """Write all traces as CSV (time_s, label, value); returns the row count."""
        rows = 0
        with self._lock:
            snapshots = [(trace.signal.display_label or trace.signal.label, list(trace.times), list(trace.values))
                         for trace in self.traces]
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["time_s", "signal", "value"])
            for label, times, values in snapshots:
                for stamp, value in zip(times, values):
                    writer.writerow([f"{stamp:.6f}", label, str(value)])
                    rows += 1
        return rows


# ================================================================ RTOS sampler
class RtosSampler:
    """Which FreeRTOS task runs, sampled live: ``pxCurrentTCB`` and ``xTickCount``.

    Task names are read from the TCB once per new TCB only when ``name_offset``
    is known from debug metadata. Otherwise a TCB address is shown. Kept: a timeline of
    observed (time, task) changes, per-task sample counts, and
    (time, tick) points for the tick rate.
    """

    def __init__(self, current_tcb_addr: int, tick_addr: int, name_offset: int | None = None) -> None:
        self.current_tcb_addr = current_tcb_addr
        self.tick_addr = tick_addr
        self.name_offset = name_offset
        self.names: dict[int, str] = {}
        self.timeline: deque = deque(maxlen=100_000)     # (time, tcb) when the running task changes
        self.counts: dict[int, int] = {}
        self.ticks: deque = deque(maxlen=20_000)         # (time, tick)
        self.switches = 0
        self._last = None
        self._lock = threading.Lock()

    def __call__(self, mem: LiveMemory, t: float) -> None:
        self.commit(self.observe(mem), t)

    def observe(self, mem: LiveMemory) -> tuple[int, int, str | None]:
        """Read the running task, the tick and a new task's name (blocking memory reads)."""
        tcb = mem.read_u32(self.current_tcb_addr)
        tick = mem.read_u32(self.tick_addr) if self.tick_addr else 0
        name = None
        if tcb and tcb not in self.names:
            try:
                raw = mem.read(tcb + self.name_offset, 16) if self.name_offset is not None else b""
                text = raw.split(b"\0", 1)[0].decode("ascii", "replace")
                name = text if text.isprintable() and text else f"TCB@{tcb:#x}"
            except LiveError:
                name = f"TCB@{tcb:#x}"
        return tcb, tick, name

    def commit(self, observation: tuple[int, int, str | None], t: float) -> None:
        """Record one observation (no memory access): the sampler calls it only while its run is current."""
        tcb, tick, name = observation
        if not tcb:                 # no task created yet / scheduler not started: nothing to count
            return
        with self._lock:
            if name is not None and tcb not in self.names:
                self.names[tcb] = name
            if tcb != self._last:
                self.timeline.append((t, tcb))
                if self._last is not None:
                    self.switches += 1
                self._last = tcb
            self.counts[tcb] = self.counts.get(tcb, 0) + 1
            if self.tick_addr:
                self.ticks.append((t, tick))

    def reset(self) -> None:
        with self._lock:
            self.timeline.clear()
            self.counts.clear()
            self.ticks.clear()
            self.switches = 0
            self._last = None

    def data(self):
        with self._lock:
            return list(self.timeline), dict(self.counts), list(self.ticks), dict(self.names), self.switches

    def cpu_share(self) -> dict[str, float]:
        """Task name -> share of samples (0..1) in which it was running."""
        tl, counts, _ticks, names, _sw = self.data()
        total = sum(counts.values()) or 1
        return {names.get(k, f"{k:#x}"): v / total for k, v in sorted(counts.items(), key=lambda kv: -kv[1])}

    def tick_rate(self, window: float = 1.0) -> float:
        _tl, _c, ticks, _n, _sw = self.data()
        if len(ticks) < 2:
            return 0.0
        t_end, k_end = ticks[-1]
        older = [p for p in ticks if p[0] >= t_end - window]
        t0, k0 = older[0]
        return (k_end - k0) / (t_end - t0) if t_end > t0 else 0.0
