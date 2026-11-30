"""FreeRTOS awareness: read the kernel's state from a halted target via GDB.

FreeRTOS keeps everything a debugger needs in a few variables of ``tasks.c``
(names from the public FreeRTOS kernel source):

* ``xTickCount`` - ticks since the scheduler started; ``xSchedulerRunning``;
* ``pxCurrentTCB`` - the task control block (TCB) of the running task;
* ``pxReadyTasksLists[]`` (one list per priority), ``xDelayedTaskList1/2``,
  ``xPendingReadyList``, ``xSuspendedTaskList``, ``xTasksWaitingTermination``.

Each list is a ``List_t`` whose items (``ListItem_t``) point at their owner
TCB (``pvOwner``).  A TCB holds ``pcTaskName``, ``uxPriority``,
``pxStack`` (lowest stack address) and ``pxTopOfStack``; the unused part of a
stack is still filled with 0xA5, which gives the "high water mark".

The reader is written as a *generator* that yields requests and receives the
answers, so one piece of code serves both a blocking GDB connection
(:func:`run_sync`, used by tests and ``forgem check --simulate``) and the GUI's
non-blocking one (:class:`AsyncReader`)::

    ("eval", "xTickCount")            -> "1234" (GDB's value text) or None
    ("mem", 0x20000100, 256)           -> bytes or None
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Generator

STACK_FILL = 0xA5
MAX_TASKS = 64

Request = tuple


@dataclass
class RtosTask:
    name: str
    state: str                  # Running, Ready, Blocked, Suspended, Deleted
    priority: int
    tcb: int
    stack_base: int = 0         # pxStack (lowest address)
    stack_top: int = 0          # pxTopOfStack (saved SP)
    stack_size: int = 0         # bytes; 0 = unknown
    stack_size_estimated: bool = False
    stack_free_min: int = -1    # high water mark in bytes (-1 = unknown)
    base_priority: int = -1

    @property
    def stack_used_now(self) -> int:
        if not self.stack_size or not self.stack_base:
            return -1
        return max(0, self.stack_base + self.stack_size - self.stack_top)

    @property
    def stack_peak(self) -> int:
        if not self.stack_size or self.stack_free_min < 0:
            return -1
        return self.stack_size - self.stack_free_min


@dataclass
class RtosSnapshot:
    present: bool = False
    running: bool = False
    tick: int = 0
    tick_rate_hz: int = 0
    task_count: int = 0
    current: str = ""
    tasks: list[RtosTask] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def uptime_s(self) -> float:
        return self.tick / self.tick_rate_hz if self.tick_rate_hz else 0.0

    def task(self, name: str) -> RtosTask | None:
        return next((t for t in self.tasks if t.name == name), None)


# ------------------------------------------------------------- value text
_HEX = re.compile(r"0x[0-9a-fA-F]+")


def to_int(text: str | None) -> int | None:
    """GDB value text -> int: ``42``, ``0x2000 <sym>``, ``(TCB_t *) 0x20000140 <x>``, ``'\\001'``."""
    if text is None:
        return None
    t = text.strip()
    m = _HEX.search(t)
    if m:
        return int(m.group(0), 16)
    m = re.match(r"^-?\d+", t)
    if m:
        return int(m.group(0))
    return None


def to_str(text: str | None) -> str:
    """First C string in a GDB value: ``"blink", '\\000' <repeats 10 times>`` -> ``blink``."""
    if not text:
        return ""
    m = re.search(r'"((?:[^"\\]|\\.)*)"', text)
    if not m:
        return ""
    s = m.group(1).encode("latin-1", "backslashreplace").decode("unicode_escape", "replace")
    return s.split("\0", 1)[0]  # short runs of NULs are printed inside the quotes


# ---------------------------------------------------------------- reader
def read_freertos(max_stack_scan: int = 8192) -> Generator[Request, Any, RtosSnapshot]:
    snap = RtosSnapshot()
    current = to_int((yield ("eval", "(unsigned int)pxCurrentTCB")))
    if current is None:
        snap.notes.append("no FreeRTOS kernel symbols (pxCurrentTCB) in this program")
        return snap
    snap.present = True

    def ev_int(*exprs):
        """First expression GDB can evaluate, as int."""
        for e in exprs:
            v = to_int((yield ("eval", e)))
            if v is not None:
                return v
        return None

    tick = yield from ev_int("xTickCount", "'tasks.c'::xTickCount")
    snap.tick = tick or 0
    snap.running = bool((yield from ev_int("xSchedulerRunning", "'tasks.c'::xSchedulerRunning")) or 0)
    snap.task_count = (yield from ev_int("uxCurrentNumberOfTasks", "'tasks.c'::uxCurrentNumberOfTasks")) or 0
    snap.tick_rate_hz = (yield from ev_int("configTICK_RATE_HZ")) or 0
    if not snap.tick_rate_hz:
        snap.notes.append("tick rate unknown (build with -g3 so the debugger sees configTICK_RATE_HZ)")
    prios = (yield from ev_int("sizeof(pxReadyTasksLists)/sizeof(pxReadyTasksLists[0])")) or 0

    lists: list[tuple[str, str]] = [(f"pxReadyTasksLists[{i}]", "Ready") for i in range(prios)]
    lists += [("xPendingReadyList", "Ready"), ("xDelayedTaskList1", "Blocked"), ("xDelayedTaskList2", "Blocked"),
              ("xSuspendedTaskList", "Suspended"), ("xTasksWaitingTermination", "Deleted")]

    seen: set[int] = set()
    for expr, state in lists:
        count = to_int((yield ("eval", f"{expr}.uxNumberOfItems")))
        if not count:
            continue
        end = to_int((yield ("eval", f"(unsigned int)&{expr}.xListEnd")))
        item = to_int((yield ("eval", f"(unsigned int){expr}.xListEnd.pxNext")))
        for _ in range(min(count, MAX_TASKS)):
            if item is None or item == end or item == 0:
                break
            tcb = to_int((yield ("eval", f"(unsigned int)((ListItem_t *){item:#x})->pvOwner")))
            nxt = to_int((yield ("eval", f"(unsigned int)((ListItem_t *){item:#x})->pxNext")))
            if tcb and tcb not in seen:
                seen.add(tcb)
                task = yield from _read_tcb(tcb, state, max_stack_scan)
                if task.state == "Suspended":
                    waiting = to_int((yield ("eval", f"(unsigned int)((TCB_t *){tcb:#x})->xEventListItem.pvContainer")))
                    if waiting:
                        task.state = "Blocked"    # waiting forever on a queue/semaphore
                if tcb == current:
                    task.state = "Running"
                snap.tasks.append(task)
            item = nxt
        if len(snap.tasks) >= MAX_TASKS:
            break
    cur = next((t for t in snap.tasks if t.tcb == current), None)
    if cur is None and current:
        cur = yield from _read_tcb(current, "Running", max_stack_scan)
        snap.tasks.insert(0, cur)
    snap.current = cur.name if cur else ""
    order = {"Running": 0, "Ready": 1, "Blocked": 2, "Suspended": 3, "Deleted": 4}
    snap.tasks.sort(key=lambda t: (order.get(t.state, 9), -t.priority, t.name))
    return snap


def _read_tcb(tcb: int, state: str, max_scan: int):
    def f(field_):
        return f"((TCB_t *){tcb:#x})->{field_}"

    name = to_str((yield ("eval", f("pcTaskName")))) or f"TCB@{tcb:#x}"
    prio = to_int((yield ("eval", f"(unsigned int){f('uxPriority')}"))) or 0
    base = to_int((yield ("eval", f"(unsigned int){f('pxStack')}"))) or 0
    top = to_int((yield ("eval", f"(unsigned int){f('pxTopOfStack')}"))) or 0
    task = RtosTask(name, state, prio, tcb, base, top)
    bp = to_int((yield ("eval", f"(unsigned int){f('uxBasePriority')}")))
    task.base_priority = bp if bp is not None else -1
    end = to_int((yield ("eval", f"(unsigned int){f('pxEndOfStack')}")))
    if end and base and end > base:
        task.stack_size = end - base + 4
    elif base:
        # heap_4/heap_2 keep the block size just below the allocation (top bit = "in use")
        hdr = yield ("mem", base - 8, 8)
        if hdr and len(hdr) == 8:
            size = int.from_bytes(hdr[4:8], "little") & 0x7FFFFFFF
            if 16 < size <= 65536 + 8 and size % 8 == 0 and base + size - 8 > top >= base:
                task.stack_size = size - 8
                task.stack_size_estimated = True
    if base:
        scan = min(task.stack_size or max_scan, max_scan)
        if top > base:
            scan = min(scan, top - base)
        free = 0
        while free < scan:
            chunk = yield ("mem", base + free, min(256, scan - free))
            if not chunk:
                break
            n = len(chunk) - len(chunk.lstrip(bytes([STACK_FILL])))
            free += n
            if n < len(chunk):
                break
        task.stack_free_min = free
    return task


# --------------------------------------------------------------- drivers
def run_sync(gen: Generator, evaluate: Callable[[str], str | None],
             read_memory: Callable[[int, int], bytes | None]) -> RtosSnapshot:
    """Drive the reader with blocking callbacks."""
    try:
        req = next(gen)
        while True:
            ans = evaluate(req[1]) if req[0] == "eval" else read_memory(req[1], req[2])
            req = gen.send(ans)
    except StopIteration as stop:
        return stop.value


def sync_with_gdb_process(g) -> RtosSnapshot:
    """Read FreeRTOS state through a :class:`~forgem.debug.gdb_controller.GdbProcess`."""
    from forgem.debug.gdb_controller import memory_from
    from forgem.debug.mi_parser import mi_quote

    def evaluate(expr: str) -> str | None:
        rec = g.call(f"-data-evaluate-expression {mi_quote(expr)}")
        return None if rec.is_error else str(rec.results.get("value", ""))

    def read_memory(addr: int, n: int) -> bytes | None:
        rec = g.call(f"-data-read-memory-bytes {addr:#x} {n}")
        return None if rec.is_error else memory_from(rec)[1]

    return run_sync(read_freertos(), evaluate, read_memory)


class AsyncReader:
    """Drive the reader over a non-blocking :class:`GdbController` (GUI)."""

    def __init__(self, ctl, done: Callable[[RtosSnapshot], None],
                 is_current: Callable[[], bool] | None = None) -> None:
        self.ctl, self.done = ctl, done
        self.gen = read_freertos()
        self.is_current = is_current or (lambda: True)

    def start(self) -> None:
        self._advance(None, first=True)

    def _advance(self, answer, first: bool = False) -> None:
        from forgem.debug.gdb_controller import memory_from
        if not self.is_current():
            self.gen.close()
            return
        try:
            req = next(self.gen) if first else self.gen.send(answer)
        except StopIteration as stop:
            self.done(stop.value)
            return
        if req[0] == "eval":
            self.ctl.evaluate(req[1], lambda rec: self._evaluated(req[1], rec))
        else:
            self.ctl.read_memory(req[1], req[2], lambda rec: self._advance(
                None if rec.is_error else memory_from(rec)[1]))

    def _evaluated(self, expression, record) -> None:
        if not self.is_current():
            self.gen.close()
            return
        if expression == "(unsigned int)pxCurrentTCB" and record.is_error:
            if not re.search(r'No symbol ["\']pxCurrentTCB["\']', record.error_message, re.IGNORECASE):
                self.gen.close()
                self.done(RtosSnapshot(error=record.error_message))
                return
        self._advance(None if record.is_error else str(record.results.get("value", "")))
