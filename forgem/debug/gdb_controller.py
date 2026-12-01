"""A transport-agnostic GDB/MI controller.

:class:`GdbController` knows the MI protocol but not how bytes travel: give it
a ``write(line)`` function and feed it every line GDB prints with
:meth:`GdbController.feed`.  That makes it usable from

* the GUI (:mod:`forgem.ui.debug_session` wraps it with a ``QProcess``),
* plain Python (:class:`GdbProcess` below wraps it with ``subprocess`` and a
  reader thread - used by the tests against a mock GDB), and
* unit tests that feed canned lines directly.

Commands get a numeric *token*; when GDB answers ``<token>^done,...`` the
callback registered for that token runs.  Async records (``*stopped``,
``*running``, ``=breakpoint-modified``...) and stream output are delivered to
event listeners registered with :meth:`GdbController.on`.

The helpers at the bottom convert MI results into small dataclasses
(:class:`Frame`, :class:`Variable`, :class:`Breakpoint`) so the UI never has
to know MI field names.
"""

from __future__ import annotations

import queue
import subprocess
import threading
from dataclasses import dataclass
from typing import Any, Callable

from forgem.debug.mi_parser import (CONSOLE, EXEC, LOG, NOTIFY, RESULT, TARGET, MiRecord, mi_quote,
                                    parse_record)

Callback = Callable[[MiRecord], None]

#: Event names accepted by :meth:`GdbController.on`.
EVENTS = ("record", "stopped", "running", "console", "target", "log", "notify", "exit", "error")


@dataclass
class Frame:
    level: int
    address: str
    function: str
    file: str = ""
    fullname: str = ""
    line: int = 0

    @property
    def location(self) -> str:
        if self.file:
            return f"{self.file}:{self.line}"
        return self.address


@dataclass
class Variable:
    name: str
    value: str
    type: str = ""
    is_arg: bool = False


@dataclass
class Breakpoint:
    number: str
    file: str = ""
    fullname: str = ""
    line: int = 0
    address: str = ""
    enabled: bool = True
    hits: int = 0


class GdbController:
    """Speak GDB/MI over any line-based transport."""

    def __init__(self, write: Callable[[str], None]) -> None:
        self._write = write
        self._token = 0
        self._pending: dict[int, Callback] = {}
        self._listeners: dict[str, list[Callable[..., None]]] = {e: [] for e in EVENTS}
        #: "idle" (not started), "running", "stopped" or "exited".
        self.state = "idle"
        self.last_stop: dict[str, Any] = {}
        self.sent: list[str] = []

    # ------------------------------------------------------------- plumbing
    def on(self, event: str, fn: Callable[..., None]) -> None:
        """Register a listener. Signatures:

        * ``record(rec)`` - every parsed record,
        * ``stopped(results)`` - ``*stopped`` payload (reason, frame...),
        * ``running()``, ``exit()``,
        * ``console(text)`` / ``target(text)`` / ``log(text)``,
        * ``notify(cls, results)`` - ``=...`` records,
        * ``error(message)`` - any ``^error`` without a callback.
        """
        if event not in self._listeners:
            raise ValueError(f"unknown event {event!r}")
        self._listeners[event].append(fn)

    def _emit(self, event: str, *args: Any) -> None:
        for fn in list(self._listeners[event]):
            fn(*args)

    def send(self, command: str, callback: Callback | None = None) -> int:
        """Send one MI (``-...``) command; returns its token."""
        self._token += 1
        tok = self._token
        if callback:
            self._pending[tok] = callback
        line = f"{tok}{command}"
        self.sent.append(line)
        self._write(line + "\n")
        return tok

    def console(self, cli_command: str, callback: Callback | None = None) -> int:
        """Run a classic GDB CLI command (``info registers``, ``monitor reset``)."""
        return self.send(f"-interpreter-exec console {mi_quote(cli_command)}", callback)

    def feed(self, line: str) -> MiRecord:
        """Process one line of GDB output and dispatch it."""
        rec = parse_record(line)
        self._emit("record", rec)
        if rec.kind == RESULT:
            if rec.cls == "running":
                self._set_running()
            elif rec.cls == "exit":
                self.state = "exited"
                self._emit("exit")
            cb = self._pending.pop(rec.token, None) if rec.token is not None else None
            if cb:
                cb(rec)
            elif rec.is_error:
                self._emit("error", rec.error_message)
        elif rec.kind == EXEC:
            if rec.cls == "running":
                self._set_running()
            elif rec.cls == "stopped":
                self.state = "stopped"
                self.last_stop = rec.results
                reason = rec.results.get("reason", "")
                if reason in ("exited", "exited-normally", "exited-signalled"):
                    self.state = "exited"
                self._emit("stopped", rec.results)
        elif rec.kind == NOTIFY:
            self._emit("notify", rec.cls, rec.results)
        elif rec.kind == CONSOLE:
            self._emit("console", rec.text)
        elif rec.kind == TARGET:
            self._emit("target", rec.text)
        elif rec.kind == LOG:
            self._emit("log", rec.text)
        return rec

    def _set_running(self) -> None:
        if self.state != "running":
            self.state = "running"
            self._emit("running")

    # ----------------------------------------------------- high-level helpers
    def setup(self) -> None:
        """Settings every session wants.

        ``mi-async on`` lets GDB keep reading commands while the target runs;
        without it ``-exec-interrupt`` (the Halt button) waits until the
        program stops by itself.
        """
        self.send("-gdb-set mi-async on")
        self.send("-gdb-set confirm off")
        self.send("-gdb-set pagination off")
        self.send("-gdb-set print pretty off")

    def connect_remote(self, host: str, port: int, cb: Callback | None = None, extended: bool = True) -> int:
        """Connect to a GDB server (``extended-remote`` for OpenOCD/pyOCD, plain ``remote`` for QEMU)."""
        mode = "extended-remote" if extended else "remote"
        return self.send(f"-target-select {mode} {host}:{port}", cb)

    def monitor(self, text: str, cb: Callback | None = None) -> int:
        return self.console(f"monitor {text}", cb)

    def load(self, cb: Callback | None = None) -> int:
        return self.send("-target-download", cb)

    def exec_continue(self) -> int:
        return self.send("-exec-continue")

    def exec_interrupt(self) -> int:
        return self.send("-exec-interrupt")

    def exec_next(self) -> int:
        return self.send("-exec-next")

    def exec_step(self) -> int:
        return self.send("-exec-step")

    def exec_finish(self) -> int:
        return self.send("-exec-finish")

    def exec_next_instruction(self) -> int:
        return self.send("-exec-next-instruction")

    def exec_step_instruction(self) -> int:
        return self.send("-exec-step-instruction")

    def disassemble_function(self, address: int | str, cb: Callback) -> int:
        """The whole function containing ``address``, with its source lines (mode 5)."""
        addr = f"0x{address:x}" if isinstance(address, int) else str(address)
        return self.send(f"-data-disassemble -a {addr} -- 5", cb)

    def disassemble_range(self, start: int | str, length: int, cb: Callback) -> int:
        """Raw instructions from ``start`` for ``length`` bytes (code no symbol covers)."""
        addr = f"0x{start:x}" if isinstance(start, int) else str(start)
        return self.send(f"-data-disassemble -s {addr} -e {addr}+{int(length)} -- 2", cb)

    def break_insert(self, location: str, cb: Callback | None = None, temporary: bool = False) -> int:
        flag = "-t " if temporary else ""
        return self.send(f"-break-insert {flag}{mi_quote(location)}", cb)

    def break_delete(self, number: str, cb: Callback | None = None) -> int:
        return self.send(f"-break-delete {number}", cb)

    def list_frames(self, cb: Callback) -> int:
        return self.send("-stack-list-frames", cb)

    def select_frame(self, level: int, cb: Callback | None = None) -> int:
        return self.send(f"-stack-select-frame {level}", cb)

    def list_variables(self, cb: Callback) -> int:
        return self.send("-stack-list-variables --simple-values", cb)

    def evaluate(self, expr: str, cb: Callback) -> int:
        return self.send(f"-data-evaluate-expression {mi_quote(expr)}", cb)

    # ---------------------------------------------------- variable objects
    # A variable object ("varobj") lets GDB expand structures and arrays
    # lazily.  Each object must be deleted again; the inspector deletes the
    # ones it no longer shows.
    #
    # GDB/MI's FRAME token is "*" (current frame), "@" (floating), or a frame
    # address; it is not a stack level such as 0 or 1.
    # The inspector selects the frame with -stack-select-frame first and lets
    # the object follow the current frame.
    def var_create(self, expr: str, frame: str | None = None, name: str = "-",
                   cb: Callback | None = None) -> int:
        return self.send(f"-var-create {name} {frame or '*'} {mi_quote(expr)}", cb)

    def var_list_children(self, name: str, cb: Callback, from_index: int = 0, to_index: int = -1) -> int:
        span = f" {from_index} {to_index}" if to_index >= 0 else ""
        return self.send(f"-var-list-children --all-values {mi_quote(name)}{span}", cb)

    def var_path_expression(self, name: str, cb: Callback) -> int:
        return self.send(f"-var-info-path-expression {mi_quote(name)}", cb)

    def var_delete(self, name: str) -> int:
        return self.send(f"-var-delete {mi_quote(name)}")

    def register_names(self, cb: Callback) -> int:
        return self.send("-data-list-register-names", cb)

    def register_values(self, cb: Callback, fmt: str = "x") -> int:
        return self.send(f"-data-list-register-values --skip-unavailable {fmt}", cb)

    def read_memory(self, address: int | str, length: int, cb: Callback) -> int:
        addr = f"0x{address:x}" if isinstance(address, int) else mi_quote(address)
        return self.send(f"-data-read-memory-bytes {addr} {int(length)}", cb)

    def write_memory(self, address: int, data: bytes, cb: Callback | None = None) -> int:
        return self.send(f"-data-write-memory-bytes 0x{address:x} {data.hex()}", cb)

    def quit(self) -> int:
        return self.send("-gdb-exit")


# --------------------------------------------------------- result decoders
def _int(v: Any, default: int = 0) -> int:
    try:
        return int(str(v), 0)
    except (TypeError, ValueError):
        return default


def frame_from(d: dict[str, Any]) -> Frame:
    return Frame(level=_int(d.get("level", 0)), address=str(d.get("addr", "")),
                 function=str(d.get("func", "??")), file=str(d.get("file", "")),
                 fullname=str(d.get("fullname", "")), line=_int(d.get("line", 0)))


def frames_from(rec: MiRecord) -> list[Frame]:
    return [frame_from(f) for f in rec.results.get("stack", []) if isinstance(f, dict)]


def variables_from(rec: MiRecord) -> list[Variable]:
    out = []
    for v in rec.results.get("variables", []):
        if isinstance(v, dict):
            out.append(Variable(str(v.get("name", "")), str(v.get("value", "{...}")),
                                str(v.get("type", "")), v.get("arg") == "1"))
    return out


def var_object_from(d: dict[str, Any], expression: str = "", kind: str = "ok") -> "VarObject":
    from forgem.debug.variables import VarObject
    return VarObject(
        name=str(d.get("name", "")),
        expression=expression,
        type=str(d.get("type", "")),
        value=str(d.get("value", "")),
        address=str(d.get("addr", "")),
        children=_int(d.get("numchild", 0)),
        kind=kind,
    )


def var_child_records(rec: MiRecord) -> list[dict[str, Any]]:
    """Raw ``children`` entries from ``-var-list-children``."""
    return [c for c in rec.results.get("children", []) if isinstance(c, dict)]


def breakpoint_from(rec_or_dict: MiRecord | dict[str, Any]) -> Breakpoint:
    d = rec_or_dict.results.get("bkpt", {}) if isinstance(rec_or_dict, MiRecord) else rec_or_dict
    if isinstance(d, list):  # multi-location breakpoint: first entry is the parent
        d = d[0] if d else {}
    return Breakpoint(number=str(d.get("number", "")), file=str(d.get("file", "")),
                      fullname=str(d.get("fullname", "")), line=_int(d.get("line", 0)),
                      address=str(d.get("addr", "")), enabled=d.get("enabled", "y") == "y",
                      hits=_int(d.get("times", 0)))


@dataclass
class Instruction:
    address: int
    function: str
    offset: int
    opcodes: str
    text: str
    file: str = ""
    line: int = 0


def instructions_from(rec: MiRecord) -> list[Instruction]:
    """Decode ``-data-disassemble``: plain (modes 0/2) and source-interleaved (modes 4/5) shapes."""
    out: list[Instruction] = []

    def add(item: dict[str, Any], file: str = "", line: int = 0) -> None:
        if isinstance(item, dict) and "address" in item:
            out.append(Instruction(_int(item["address"]), str(item.get("func-name", "")),
                                   _int(item.get("offset", 0)), str(item.get("opcodes", "")),
                                   str(item.get("inst", "")).replace("\t", " "), file, line))

    for entry in rec.results.get("asm_insns", []) or []:
        if isinstance(entry, dict) and "line_asm_insn" in entry:
            file = str(entry.get("fullname") or entry.get("file") or "")
            for item in entry.get("line_asm_insn") or []:
                add(item, file, _int(entry.get("line", 0)))
        else:
            add(entry)
    return out


def register_names_from(rec: MiRecord) -> list[str]:
    return [str(n) for n in rec.results.get("register-names", [])]


def register_values_from(rec: MiRecord) -> dict[int, str]:
    out: dict[int, str] = {}
    for item in rec.results.get("register-values", []):
        if isinstance(item, dict) and "number" in item:
            out[_int(item["number"])] = str(item.get("value", ""))
    return out


def memory_from(rec: MiRecord) -> tuple[int, bytes]:
    """Decode ``-data-read-memory-bytes``: (start address, bytes)."""
    blocks = rec.results.get("memory", [])
    if not blocks:
        return 0, b""
    start = _int(blocks[0].get("begin", "0"))
    data = bytearray()
    for b in blocks:
        try:
            data += bytes.fromhex(str(b.get("contents", "")))
        except ValueError:
            pass
    return start, bytes(data)


# --------------------------------------------------- subprocess transport
class GdbProcess:
    """Run GDB as a child process and drive it synchronously.

    Used by the tests (against ``tests/fixtures/fake_gdb.py``) and by any
    script that wants to automate GDB without Qt::

        with GdbProcess(["arm-none-eabi-gdb", "--interpreter=mi2", "fw.elf"]) as g:
            g.call("-target-select extended-remote localhost:3333")
    """

    def __init__(self, argv: list[str], cwd: str | None = None) -> None:
        self.proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace")
        self.ctl = GdbController(self._write)
        self._lock = threading.Lock()
        self._lines: "queue.Queue[str | None]" = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _write(self, text: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(text)
        self.proc.stdin.flush()

    def _read_loop(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def pump(self, timeout: float = 0.05) -> bool:
        """Process lines that have arrived. Returns False once GDB has exited."""
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            return True
        while True:
            if line is None:
                return False
            self.ctl.feed(line)
            try:
                line = self._lines.get_nowait()
            except queue.Empty:
                return True

    def call(self, command: str, timeout: float = 10.0) -> MiRecord:
        """Send a command and wait for its result record."""
        box: list[MiRecord] = []
        self.ctl.send(command, box.append)
        return self._wait(lambda: bool(box), timeout) or box[0]

    def wait_for_stop(self, timeout: float = 10.0) -> dict[str, Any]:
        box: list[dict[str, Any]] = []
        self.ctl.on("stopped", box.append)
        self._wait(lambda: bool(box), timeout)
        return box[0]

    def _wait(self, done: Callable[[], bool], timeout: float):
        import time
        deadline = time.monotonic() + timeout
        while not done():
            if time.monotonic() > deadline:
                raise TimeoutError("GDB did not answer in time")
            if not self.pump(0.05) and not done():
                raise EOFError("GDB exited")
        return None

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.ctl.quit()
            except (OSError, ValueError):
                pass
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def __enter__(self) -> "GdbProcess":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
