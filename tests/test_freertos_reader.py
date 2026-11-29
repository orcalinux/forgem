"""The FreeRTOS reader against a scripted kernel state (no target needed).

``FakeKernel`` answers the GDB expressions the reader asks with values laid
out like FreeRTOS's lists and TCBs: tasks in ready, delayed, suspended and
pending lists, one blocked forever on a queue, one truly suspended, stacks
partly filled with the 0xA5 pattern.
"""

import re

from forgem.debug.freertos import AsyncReader, RtosSnapshot, read_freertos, run_sync, to_int, to_str


class FakeKernel:
    def __init__(self, running=True, with_end_of_stack=True):
        self.mem = {}
        self.vals = {"xTickCount": "12345", "xSchedulerRunning": "1" if running else "0",
                     "uxCurrentNumberOfTasks": "5", "configTICK_RATE_HZ": "1000",
                     "sizeof(pxReadyTasksLists)/sizeof(pxReadyTasksLists[0])": "3"}
        self.lists = {}   # list expr -> [tcb, ...]
        self.tcbs = {}
        self.with_end = with_end_of_stack
        self.next_item = 0x20001000

    def task(self, tcb, name, prio, stack_base, size, used, waiting=0):
        self.tcbs[tcb] = dict(name=name, prio=prio, base=stack_base, top=stack_base + size - used,
                              end=stack_base + size - 4, waiting=waiting)
        free = size - used - 16  # a bit of the fill pattern overwritten above the saved context
        for a in range(stack_base, stack_base + size):
            self.mem[a] = 0xA5 if a < stack_base + free else 0x00
        # heap_4 block header just below the stack (size incl. 8-byte header, top bit = in use)
        hdr = (size + 8) | 0x80000000
        for i, b in enumerate((0).to_bytes(4, "little") + hdr.to_bytes(4, "little")):
            self.mem[stack_base - 8 + i] = b

    def put(self, list_expr, tcbs):
        self.lists[list_expr] = tcbs

    # ------------------------------------------------ answering the reader
    def evaluate(self, expr):
        if expr in ("(unsigned int)pxCurrentTCB",):
            return f"{self.current:#x}" if self.current else None
        if expr in self.vals:
            return self.vals[expr]
        m = re.match(r"^(.+)\.uxNumberOfItems$", expr)
        if m:
            return str(len(self.lists.get(m.group(1), [])))
        m = re.match(r"^\(unsigned int\)&(.+)\.xListEnd$", expr)
        if m:
            return f"{self._end(m.group(1)):#x} <{m.group(1)}+8>"
        m = re.match(r"^\(unsigned int\)(.+)\.xListEnd\.pxNext$", expr)
        if m:
            items = self._items(m.group(1))
            return f"{items[0][0] if items else self._end(m.group(1)):#x}"
        m = re.match(r"^\(unsigned int\)\(\(ListItem_t \*\)(0x[0-9a-f]+)\)->(pvOwner|pxNext)$", expr)
        if m:
            addr, field = int(m.group(1), 16), m.group(2)
            for lst in self.lists:
                items = self._items(lst)
                for i, (a, tcb) in enumerate(items):
                    if a == addr:
                        if field == "pvOwner":
                            return f"{tcb:#x}"
                        return f"{items[i + 1][0] if i + 1 < len(items) else self._end(lst):#x}"
            return None
        m = re.match(r"^(?:\(unsigned int\))?\(\(TCB_t \*\)(0x[0-9a-f]+)\)->(\w+)(?:\.(\w+))?$", expr)
        if m:
            t = self.tcbs[int(m.group(1), 16)]
            field = m.group(2)
            if field == "pcTaskName":
                pad = "\\000" * 3
                return f'"{t["name"]}{pad}", \'\\000\' <repeats 9 times>'
            return {"uxPriority": str(t["prio"]), "pxStack": f"{t['base']:#x}", "uxBasePriority": str(t["prio"]),
                    "pxTopOfStack": f"(StackType_t *) {t['top']:#x}",
                    "pxEndOfStack": f"{t['end']:#x}" if self.with_end else None,
                    "xEventListItem": f"{t['waiting']:#x}"}.get(field)
        return None

    def read_memory(self, addr, n):
        if all(a in self.mem for a in range(addr, addr + n)):
            return bytes(self.mem[a] for a in range(addr, addr + n))
        return None

    def _end(self, lst):
        return 0x30000000 + 0x100 * sorted(self.lists).index(lst) if lst in self.lists else 0x3FFFFF00

    def _items(self, lst):
        base = 0x40000000 + 0x1000 * (sorted(self.lists).index(lst) if lst in self.lists else 99)
        return [(base + 0x20 * i, tcb) for i, tcb in enumerate(self.lists.get(lst, []))]


def kernel(with_end=True, running=True):
    k = FakeKernel(running=running, with_end_of_stack=with_end)
    k.task(0x20000100, "IDLE", 0, 0x20002000, 512, 80)
    k.task(0x20000200, "Blink", 1, 0x20003000, 512, 120)
    k.task(0x20000300, "Consumer", 3, 0x20004000, 1024, 200, waiting=0x20000900)
    k.task(0x20000400, "Sleeper", 1, 0x20005000, 512, 96)
    k.task(0x20000500, "Producer", 2, 0x20006000, 1024, 990)   # almost full stack
    k.current = 0x20000100
    k.put("pxReadyTasksLists[0]", [0x20000100])
    k.put("xDelayedTaskList1", [0x20000200, 0x20000500])
    k.put("xSuspendedTaskList", [0x20000300, 0x20000400])
    return k


def snap_of(k):
    return run_sync(read_freertos(), k.evaluate, k.read_memory)


def test_value_parsing():
    assert to_int("42") == 42 and to_int("0x20000100 <ucHeap+256>") == 0x20000100
    assert to_int("(TCB_t *) 0x20000140 <ucHeap>") == 0x20000140 and to_int("-3") == -3
    assert to_int(None) is None and to_int("{...}") is None
    assert to_str('"Tmr Svc\\000\\000", \'\\000\' <repeats 8 times>') == "Tmr Svc"
    assert to_str('"IDLE", \'\\000\' <repeats 11 times>') == "IDLE"
    assert to_str("0x0") == ""


def test_full_snapshot():
    s = snap_of(kernel())
    assert s.present and s.running and s.tick == 12345 and s.tick_rate_hz == 1000
    assert abs(s.uptime_s - 12.345) < 1e-9
    assert s.current == "IDLE"
    states = {t.name: t.state for t in s.tasks}
    assert states == {"IDLE": "Running", "Blink": "Blocked", "Producer": "Blocked",
                      "Consumer": "Blocked",          # suspended list + waiting on an event list
                      "Sleeper": "Suspended"}
    assert [t.name for t in s.tasks][0] == "IDLE"      # running first
    blink = s.task("Blink")
    assert blink.priority == 1 and blink.stack_size == 512 and not blink.stack_size_estimated
    assert blink.stack_free_min == 512 - 120 - 16 and blink.stack_peak == 136
    assert s.task("Producer").stack_free_min < 64


def test_stack_size_from_heap_header_when_end_unknown():
    s = snap_of(kernel(with_end=False))
    c = s.task("Consumer")
    assert c.stack_size == 1024 and c.stack_size_estimated


def test_scheduler_not_started_and_no_kernel():
    s = snap_of(kernel(running=False))
    assert s.present and not s.running
    k = FakeKernel()
    k.current = 0
    s = snap_of(k)
    assert not s.present and "pxCurrentTCB" in s.notes[0]


def test_async_reader_over_controller():
    """The GUI driver gives the same answer through callback-style MI calls."""
    from forgem.debug.mi_parser import MiRecord
    k = kernel()

    class Ctl:
        def evaluate(self, expr, cb):
            v = k.evaluate(expr)
            cb(MiRecord("result", "error", {"msg": "x"}) if v is None else MiRecord("result", "done", {"value": v}))

        def read_memory(self, addr, n, cb):
            data = k.read_memory(addr, n)
            if data is None:
                cb(MiRecord("result", "error", {"msg": "x"}))
            else:
                cb(MiRecord("result", "done", {"memory": [{"begin": hex(addr), "contents": data.hex()}]}))

    out: list[RtosSnapshot] = []
    AsyncReader(Ctl(), out.append).start()
    assert out and out[0].task("Sleeper").state == "Suspended" and out[0].tick == 12345
