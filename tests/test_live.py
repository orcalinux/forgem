"""Live memory reading (Logic Analyzer / RTOS graphs) against fake debug servers.

Each fake speaks the real protocol: QEMU's QMP (JSON lines), Renode's monitor
(text with a prompt and command echo, telnet bytes) and OpenOCD's TCL port
(commands and answers ending with 0x1a).  Memory is a dict the test changes
while sampling runs.
"""

import json
import os
import socket
import struct
import threading
import time

import pytest
from elfmaker import SHF_ALLOC, SHF_WRITE, Sec, make_elf

from forgem.core.elfinfo import parse_elf
from forgem.debug import live


class FakeTarget:
    def __init__(self):
        self.words = {}

    def word(self, addr):
        return self.words.get(addr & ~3, 0)


class _Server(threading.Thread):
    def __init__(self, target: FakeTarget):
        super().__init__(daemon=True)
        self.target = target
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.start()

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                try:
                    self.serve(conn)
                except OSError:
                    pass

    def close(self):
        self.sock.close()


class FakeQmp(_Server):
    def serve(self, conn):
        f = conn.makefile("rwb")
        f.write(b'{"QMP": {"version": {"qemu": {"major": 9}}, "capabilities": []}}\n')
        f.flush()
        for line in f:
            msg = json.loads(line)
            if msg["execute"] == "qmp_capabilities":
                reply = {"return": {}}
            else:
                cmd = msg["arguments"]["command-line"]          # xp /Nwx 0xADDR
                n = int(cmd.split("/")[1].split("w")[0])
                addr = int(cmd.split()[-1], 16)
                words = " ".join(f"0x{self.target.word(addr + 4 * i):08x}" for i in range(n))
                reply = {"return": f"{addr:016x}: {words}\r\n"}
            f.write(json.dumps(reply).encode() + b"\n")
            f.flush()


class FakeRenode(_Server):
    def serve(self, conn):
        conn.sendall(b"\xff\xfb\x01Renode, version 1.17.1\n\r(monitor) i $CWD/x.resc\n\r(forgem) ")
        buf = b""
        while True:
            data = conn.recv(4096)
            if not data:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                cmd = line.decode().strip()
                addr = int(cmd.split()[-1], 16)
                conn.sendall(cmd.encode() + b"\n\r" + f"0x{self.target.word(addr):08X}".encode() + b"\r\r\n(forgem) ")


class FakeOpenOcd(_Server):
    old = False      # True: no read_memory command (OpenOCD < 0.12), only mdw

    def serve(self, conn):
        buf = b""
        while True:
            data = conn.recv(4096)
            if not data:
                return
            buf += data
            while b"\x1a" in buf:
                cmd, buf = buf.split(b"\x1a", 1)
                parts = cmd.decode().split()
                if parts[0] == "read_memory" and not self.old:
                    addr, n = int(parts[1], 16), int(parts[3])
                    out = " ".join(f"0x{self.target.word(addr + 4 * i):x}" for i in range(n))
                elif parts[0] == "mdw":
                    addr, n = int(parts[1], 16), int(parts[2])
                    out = f"0x{addr:08x}: " + " ".join(f"{self.target.word(addr + 4 * i):08x}" for i in range(n))
                else:
                    out = 'invalid command name "read_memory"'
                conn.sendall(out.encode() + b"\x1a")


@pytest.fixture
def target():
    t = FakeTarget()
    t.words[0x20000000] = 0x12345678
    t.words[0x20000004] = 0xFFFFFFFE
    t.words[0x20000008] = struct.unpack("<I", struct.pack("<f", 3.5))[0]
    return t


@pytest.mark.parametrize("kind,cls", [("qemu", FakeQmp), ("renode", FakeRenode), ("openocd", FakeOpenOcd)])
def test_backends_read_words_and_bytes(target, kind, cls):
    srv = cls(target)
    try:
        mem = live.connect(kind, srv.port)
        assert mem.read_u32(0x20000000) == 0x12345678
        assert mem.read(0x20000001, 2) == bytes([0x56, 0x34])           # unaligned, inside one word
        assert mem.read(0x20000002, 4) == bytes([0x34, 0x12, 0xFE, 0xFF])  # across two words
        target.words[0x20000000] = 7                                       # memory changes while connected
        assert mem.read_u32(0x20000000) == 7
        mem.close()
    finally:
        srv.close()


def test_openocd_falls_back_to_mdw(target):
    srv = FakeOpenOcd(target)
    srv.old = True
    try:
        mem = live.connect("openocd", srv.port)
        assert mem.read_u32(0x20000004) == 0xFFFFFFFE and mem._use_mdw
    finally:
        srv.close()


def test_connect_errors():
    with pytest.raises(live.LiveError, match="no live memory"):
        live.connect("pyocd", 1)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(live.LiveError, match="cannot reach"):
        live.connect("qemu", port)


def test_signal_decoding():
    raw = struct.pack("<i", -5)
    assert live.Signal("a", 0, 4, "signed").decode(raw) == -5
    assert live.Signal("a", 0, 4, "unsigned").decode(raw) == 0xFFFFFFFB
    assert live.Signal("a", 0, 2, "signed").decode(struct.pack("<h", -2)) == -2
    assert live.Signal("a", 0, 4, "float").decode(struct.pack("<f", 1.25)) == 1.25
    assert live.Signal("a", 0, 4, "unsigned", bit=3).decode(struct.pack("<I", 0b1000)) == 1.0
    assert live.Signal("a", 0, 4, "unsigned", bit=2).decode(struct.pack("<I", 0b1000)) == 0.0


def _elf():
    return parse_elf(make_elf([Sec(".bss", 0x20000000, nobits_size=0x40, flags=SHF_ALLOC | SHF_WRITE)],
                              {"g_count": (0x20000000, 4), "g_temp": (0x20000008, 4)}))


def test_resolve_signal_forms():
    elf = _elf()
    s = live.resolve_signal("g_count", elf)
    assert (s.address, s.size, s.kind, s.bit) == (0x20000000, 4, "unsigned", -1)
    assert live.resolve_signal("g_count.3", elf).bit == 3
    assert live.resolve_signal("g_count:15", elf).bit == 15
    assert live.resolve_signal("g_temp", elf, declarations={"g_temp": "volatile float g_temp"}).kind == "float"
    assert live.resolve_signal("g_temp", elf, declarations={"g_temp": "int32_t g_temp"}).kind == "signed"
    a = live.resolve_signal("0x4001100C.13")
    assert (a.address, a.bit) == (0x4001100C, 13)
    p = live.resolve_signal("*(uint16_t *)0x40012C24")
    assert (p.address, p.size) == (0x40012C24, 2)
    from forgem.svd.parser import parse_svd_file
    svd = parse_svd_file(os.path.join(os.path.dirname(os.path.dirname(__file__)), "forgem", "data",
                                      "demo_device.svd"))
    r = live.resolve_signal("GPIOA.ODR.5", svd_device=svd)
    assert (r.address, r.bit) == (0x40020014, 5)
    assert live.resolve_signal("TIMER0->CTRL", svd_device=svd).size == 2
    with pytest.raises(live.LiveError):
        live.resolve_signal("no_such_name", elf)


def test_sampler_records_changing_values(target, tmp_path):
    srv = FakeQmp(target)
    try:
        smp = live.Sampler(lambda: live.connect("qemu", srv.port), rate_hz=500)
        smp.add(live.Signal("counter", 0x20000000))
        smp.add(live.Signal("flag", 0x20000000, bit=0))
        smp.start()
        for i in range(30):
            target.words[0x20000000] = i
            time.sleep(0.01)
        smp.stop()
        times, values = smp.snapshot("counter")
        assert len(values) > 10 and times == sorted(times)
        assert values[0] < values[-1] and set(smp.snapshot("flag")[1]) == {0.0, 1.0}
        assert smp.actual_rate > 20 and smp.backend == "QEMU (QMP)" and not smp.error
        n = smp.export_csv(str(tmp_path / "x.csv"))
        assert n == len(values) * 2 and (tmp_path / "x.csv").read_text().startswith("time_s,signal,value")
        smp.remove("flag")
        smp.clear()
        assert smp.snapshot("counter") == ([], []) and smp.snapshot("flag") == ([], [])
    finally:
        srv.close()


def test_sampler_reports_connection_errors():
    smp = live.Sampler(lambda: live.connect("qemu", 1))
    smp.start()
    smp._thread.join(3)
    assert "cannot reach" in smp.error


class _Mem(live.LiveMemory):
    name = "fake"

    def __init__(self, words):
        self.words = words

    def _read_words(self, addr, count):
        return [self.words.get(addr + 4 * i, 0) for i in range(count)]


def _name_words(base, name):
    raw = name.encode().ljust(16, b"\0")
    return {base + i: struct.unpack("<I", raw[i:i + 4])[0] for i in range(0, 16, 4)}


def test_a_stop_between_traces_never_records_half_a_sample():
    """Every trace keeps the same sample count when a stop lands mid-tick."""
    class StopsMidTick(_Mem):
        reads = 0

        def _read_words(self, addr, count):
            if addr == 0x20000004:
                StopsMidTick.reads += 1
                if StopsMidTick.reads == 5:
                    smp.request_stop()
            return super()._read_words(addr, count)

    mem = StopsMidTick({0x20000000: 7, 0x20000004: 9})
    smp = live.Sampler(lambda: mem, rate_hz=1000)
    smp.add(live.Signal("first", 0x20000000))
    smp.add(live.Signal("second", 0x20000004))
    smp.start()
    assert smp.wait_closed(3)
    first, second = smp.snapshot("first")[1], smp.snapshot("second")[1]
    assert len(first) == len(second) == smp.samples == 4
    assert smp.export_csv(os.devnull) == 8


def test_rtos_sampler_timeline_share_and_tick_rate():
    words = {0x100: 0, 0x104: 0}
    words.update(_name_words(0x2000 + 52, "IDLE"))
    words.update(_name_words(0x3000 + 52, "Blink"))
    mem = _Mem(words)
    rt = live.RtosSampler(0x100, 0x104, name_offset=52)
    rt(mem, 0.0)                         # no task yet: ignored
    seq = [0x2000] * 6 + [0x3000] * 2 + [0x2000] * 2
    for i, tcb in enumerate(seq):
        words[0x100] = tcb
        words[0x104] = 10 * i
        rt(mem, 0.1 * (i + 1))
    share = rt.cpu_share()
    assert share == {"IDLE": 0.8, "Blink": 0.2}
    timeline, counts, ticks, names, switches = rt.data()
    assert [names[t] for _, t in timeline] == ["IDLE", "Blink", "IDLE"] and switches == 2
    assert abs(rt.tick_rate(window=10) - 100.0) < 1e-6
    rt.reset()
    assert rt.cpu_share() == {} and rt.switches == 0


def test_rtos_names_are_not_read_at_a_guessed_offset():
    class KnownMemory(_Mem):
        def _read_words(self, addr, count):
            assert addr in (0x100, 0x104)
            return super()._read_words(addr, count)

    rt = live.RtosSampler(0x100, 0x104)
    rt(KnownMemory({0x100: 0x2000, 0x104: 42}), 0.1)
    assert rt.data()[3] == {0x2000: "TCB@0x2000"}


# --------------------------------------------------------------- GUI
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_logic_analyzer_with_fake_session(app, target, tmp_path):
    from forgem.core.project import Project, Target
    from forgem.ui.analyzer import LiveHub, LogicAnalyzer
    srv = FakeQmp(target)
    p = Project(name="fw", targets=[Target()])
    p.path = str(tmp_path / "fw.forgem")
    os.makedirs(p.output_dir(), exist_ok=True)
    with open(p.elf_path(), "wb") as fh:
        fh.write(make_elf([Sec(".bss", 0x20000000, nobits_size=0x40, flags=SHF_ALLOC | SHF_WRITE)],
                          {"g_count": (0x20000000, 4)}))

    class Session:
        state = "running"

        def live_channel(self):
            return ("qemu", srv.port)

    try:
        hub = LiveHub()
        la = LogicAnalyzer(hub)
        la.resize(1000, 400)
        la.show()
        hub.set_session(Session(), p, p.target())
        assert hub.available
        la.entry.setText("g_count")
        la.add_from_entry()
        la.entry.setText("g_count.0")
        la.add_from_entry()
        assert la.list.topLevelItemCount() == 2
        la.toggle_run()
        assert la.run_btn.text() == "Stop"
        end = time.monotonic() + 3
        i = 0
        while time.monotonic() < end and len(la.scope.lanes[0]["values"] if la.scope.lanes else []) < 30:
            target.words[0x20000000] = i
            i += 1
            app.processEvents()
            time.sleep(0.01)
        lanes = la.scope.lanes
        assert [x["label"] for x in lanes] == ["g_count", "g_count.0"] and lanes[1]["digital"]
        assert len(lanes[0]["values"]) >= 30 and "Live via QEMU" in la.status.text()
        la.scope.grab()                      # paints analog and digital lanes without errors
        la.scope.hover_x = 500
        la.scope.grab()
        la.toggle_run()
        assert not hub.running
        la.remove_signal("g_count.0")
        assert la.list.topLevelItemCount() == 1
        hub.set_session(None)
        # the recording survives the session: still drawn, exportable, clearly labelled
        assert not hub.available and hub.data is not None and hub.data.has_samples()
        assert la.scope.lanes and la.export_btn.isEnabled() and la.clear_btn.isEnabled()
        assert not la.run_btn.isEnabled() and not la.pause_btn.isEnabled()
        assert "Debug session ended" in la.status.text()
        la.clear()
        assert hub.data is None and not la.export_btn.isEnabled()
        assert la.scope.empty_title == "Not connected" and "Start debugging" in la.scope.empty_text
        assert not la.footer.isVisibleTo(la)
    finally:
        srv.close()
        la.close()
        la.deleteLater()
        hub.deleteLater()
        app.processEvents()


def test_modern_tabs(app, tmp_path):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QTabBar
    from forgem.ui.editor import EditorTabs
    from forgem.ui.tabs import TabCloseButton
    tabs = EditorTabs()
    tabs.resize(800, 300)
    tabs.show()
    for n in ("a.c", "b.c"):
        (tmp_path / n).write_text("int x;\n")
        tabs.open_file(str(tmp_path / n))
    bar = tabs.tabs.tabBar()
    assert all(isinstance(bar.tabButton(i, QTabBar.RightSide), TabCloseButton) for i in range(bar.count()))
    ed = tabs.editors()[0]
    ed.insertPlainText("// changed\n")
    app.processEvents()
    assert bar.tabButton(0, QTabBar.RightSide).modified and bar.tabText(0) == "a.c"   # dot, not "a.c ●"
    assert "unsaved" in bar.tabToolTip(0)
    tabs.close_all = lambda: True
    closed = []
    bar.tabCloseRequested.connect(closed.append)
    pos = QPointF(bar.tabRect(1).center())
    bar.mouseReleaseEvent(QMouseEvent(QMouseEvent.MouseButtonRelease, pos, pos, Qt.MiddleButton, Qt.MiddleButton,
                                      Qt.NoModifier))
    assert closed == [1] and bar.count() == 1           # middle-click closed b.c
    tabs.open_file(str(tmp_path / "b.c"))
    bar.tabButton(1, QTabBar.RightSide).click()          # the × closes it again
    assert closed == [1, 1] and bar.count() == 1
    bar.grab()
