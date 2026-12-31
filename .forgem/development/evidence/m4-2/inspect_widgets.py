"""Render the production sampler widgets with test-authored observations."""

import json
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from forgem.debug import live
from forgem.ui import themes
from forgem.ui.analyzer import LiveHub, LogicAnalyzer, RtosGraphs


class Memory(live.LiveMemory):
    def __init__(self):
        self.round_index = 0

    def read(self, address, size):
        if address == 0x100:
            value = 0x2000 + (self.round_index // 20 % 3) * 0x100
        elif address == 0x104:
            value = self.round_index // 20
        else:
            value = (self.round_index // 10 % 2) if address == 2 else self.round_index % 200
        return value.to_bytes(size, "little")


def main():
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    memory = Memory()
    sampler = live.Sampler(lambda: memory, rate_hz=1e9, retention_rounds=5000)
    signals = (live.Signal("counter", 1), live.Signal("gpio", 2, bit=0))
    for signal in signals:
        sampler.add(signal)
    rt = live.RtosSampler(0x100, 0x104, retention=5000)

    def advance(mem, stamp):
        mem.round_index += 1
        if mem.round_index == 10000:
            sampler.request_stop()

    sampler.extra_reads.extend((rt, advance))
    sampler.start()
    assert sampler.wait_closed(10) and not sampler.error
    sampler.dispose()
    hub = LiveHub()
    hub.recorded = sampler
    analyzer = LogicAnalyzer(hub)
    for signal in signals:
        analyzer.add_signal(signal)
    graphs = RtosGraphs(hub)
    graphs.rt = rt
    graphs._state()
    analyzer.resize(1050, 660)
    graphs.resize(520, 700)
    for mode in ("dark", "light"):
        themes.apply_theme(app, mode)
        analyzer.retheme()
        graphs.retheme()
        analyzer.show()
        graphs.show()
        app.processEvents()
        analyzer._update_state()
        analyzer.fit_data()
        graphs._state()
        app.processEvents()
        assert analyzer.grab().save(str(output / f"fixture-analyzer-{mode}.png"))
        assert graphs.grab().save(str(output / f"fixture-rtos-{mode}.png"))
    ticks = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
    measured = {}
    original = QFileDialog.getSaveFileName
    with tempfile.TemporaryDirectory() as directory:
        try:
            for extension, selected in (("csv", "CSV (*.csv)"), ("jsonl", "Observations v1 (*.jsonl)")):
                target = Path(directory) / ("observations." + extension)
                QFileDialog.getSaveFileName = lambda *args: (str(target), selected)
                ticks.clear()
                ticks.append(time.perf_counter())
                timer.start()
                analyzer.export()
                loop = QEventLoop()
                monitor = QTimer()
                monitor.setInterval(5)
                monitor.timeout.connect(lambda: loop.quit() if not analyzer._export_loader.pending else None)
                monitor.start()
                QTimer.singleShot(10000, loop.quit)
                loop.exec()
                monitor.stop()
                timer.stop()
                ticks.append(time.perf_counter())
                assert target.is_file() and not analyzer._export_loader.pending
                measured[extension] = {"bytes": target.stat().st_size, "seconds": ticks[-1] - ticks[0],
                                       "max_event_loop_gap_s": max(b - a for a, b in zip(ticks, ticks[1:])),
                                       "timer_ticks": len(ticks) - 2}
                assert measured[extension]["max_event_loop_gap_s"] < 0.25
        finally:
            QFileDialog.getSaveFileName = original
    print(json.dumps({"fixture": "10000 rounds, two signals, three alternating task identities",
                      "sampler": sampler.accounting(), "rtos": rt.accounting(), "export": measured}, indent=2))
    analyzer.close()
    graphs.close()


if __name__ == "__main__":
    main()
