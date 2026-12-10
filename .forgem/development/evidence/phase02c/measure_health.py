"""Reproducible Phase 02C measurements (sanitized JSON on stdout).

Usage: ``QT_QPA_PLATFORM=offscreen python measure_health.py --source <tree> --mode {before,after}``.
``--source`` is the code to measure: an exported copy of the parent revision (``before``) or the
working tree (``after``).  Settings point at the installed Renode/QEMU found the same way as
``tests/test_real_simulation.py``; ForgeM's config folder is a throwaway folder.
"""

import argparse
import glob
import json
import os
import sys
import tempfile
import time


def installed(pattern):
    found = sorted(glob.glob(os.path.expanduser(pattern)), reverse=True)
    return found[0] if found else ""


def sanitize(text):
    return text.replace(os.path.expanduser("~"), "<home>")


class Ticks:
    def __init__(self, qtimer):
        self.stamps = [time.monotonic()]
        self.timer = qtimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(lambda: self.stamps.append(time.monotonic()))
        self.timer.start()

    def worst(self):
        self.timer.stop()
        return max((b - a for a, b in zip(self.stamps, self.stamps[1:])), default=0.0)


def spin(app, until, timeout=60.0):
    deadline = time.monotonic() + timeout
    while not until() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    return until()


def tool_manager(app, settings, qtimer, mode):
    from forgem.core import tools
    from forgem.ui.tool_manager import ToolManagerDialog
    ticks = Ticks(qtimer)
    app.processEvents()
    started = time.monotonic()
    dialog = ToolManagerDialog(settings, save=lambda: None)
    opened = time.monotonic() - started
    settled = spin(app, lambda: not any(row.status.state is tools.ToolState.DETECTING for row in dialog.rows.values()))
    complete = time.monotonic() - started
    spin(app, lambda: False, 0.05)
    worst = ticks.worst()
    if getattr(dialog, "detector", None) is not None:
        dialog.detector.wait(20000)
    result = {"constructor_seconds": round(opened, 4), "all_rows_answered_seconds": round(complete, 4),
              "rows_settled": settled, "max_event_loop_gap_seconds": round(worst, 4),
              "rows": {tid: [row.status.state.value, row.status.version] for tid, row in dialog.rows.items()}}
    dialog.deleteLater()
    return result


def after_only(app, settings, qtimer):
    from forgem.core import health as hs
    from forgem.core.probe import ProbeOutcome, ProbeResult
    from forgem.core.toolchain import detect
    from forgem.ui.health_model import HealthModel
    started = time.perf_counter()
    tc = detect(settings)
    detect_seconds = time.perf_counter() - started
    svc = hs.HealthService()
    started = time.perf_counter()
    first = hs.check_toolchain(tc, svc)
    initial = time.perf_counter() - started
    counts = {"probes": svc.probe_count, "processes": svc.process_count}
    started = time.perf_counter()
    hs.check_toolchain(tc, svc)
    cached = time.perf_counter() - started
    cached_counts = {"probes": svc.probe_count - counts["probes"], "processes": svc.process_count - counts["processes"]}
    started = time.perf_counter()
    svc.lookup("gdb", tc.gdb)
    lookup = time.perf_counter() - started
    svc.shutdown(wait=True)

    def slow(argv, timeout=8, cancel=None):
        time.sleep(1.0)
        return ProbeResult(tuple(argv), ProbeOutcome.OK, 0, "GNU gdb 16.3", 1.0)
    delayed = hs.HealthService(runner=slow)
    model = HealthModel(service=delayed)
    ticks = Ticks(qtimer)
    model.request([hs.ToolRequest("gdb", tc.gdb or sys.executable, negotiate=False)])
    arrived = spin(app, lambda: model.health("gdb").state is hs.HealthState.AVAILABLE, 10)
    gap = ticks.worst()
    model.close()
    delayed.shutdown(wait=True)

    folder = tempfile.mkdtemp()
    hang = os.path.join(folder, "hang.py")
    pidfile = os.path.join(folder, "pid")
    with open(hang, "w") as fh:
        fh.write("import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(60)\n")

    def alive(pid):
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        try:
            with open(f"/proc/{pid}/status") as fh:
                return "\nState:\tZ" not in fh.read()
        except OSError:
            return True

    def hung(argv, timeout=8, cancel=None):
        from forgem.core.probe import run_probe
        return run_probe([sys.executable, hang, pidfile], timeout, cancel=cancel)
    svc = hs.HealthService(runner=hung)
    started = time.monotonic()
    timed = svc.request(hs.ToolRequest("make", sys.executable, negotiate=False, timeout=0.5)).wait(10)
    timeout_seconds = time.monotonic() - started
    timeout_pid = int(open(pidfile).read())
    os.remove(pidfile)
    ticket = svc.request(hs.ToolRequest("openocd", sys.executable, negotiate=False, timeout=30))
    deadline = time.monotonic() + 5
    while not os.path.exists(pidfile) and time.monotonic() < deadline:
        time.sleep(0.01)
    cancel_pid = int(open(pidfile).read())
    started = time.monotonic()
    svc.invalidate("openocd")
    ticket.done.wait(5)
    cancel_seconds = time.monotonic() - started
    time.sleep(0.2)
    svc.shutdown(wait=True)
    return {
        "detect_seconds_filesystem_only": round(detect_seconds, 4),
        "initial_check_seconds": round(initial, 4), "initial_counts": counts,
        "cached_check_seconds": round(cached, 4), "cached_counts": cached_counts,
        "cached_lookup_seconds": round(lookup, 6),
        "health": {tid: [h.state.value, h.version_text, h.compat.value, h.negotiated] for tid, h in first.items()},
        "delayed_probe_1s": {"delivered": arrived, "max_event_loop_gap_seconds": round(gap, 4),
                             "timer_ticks": len(ticks.stamps)},
        "timeout_0_5s": {"state": timed.state.value if timed else None, "seconds": round(timeout_seconds, 3),
                         "probe_process_alive_after": alive(timeout_pid)},
        "cancel": {"result_discarded": ticket.result is None, "seconds": round(cancel_seconds, 3),
                   "probe_process_alive_after": alive(cancel_pid)},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--mode", choices=["before", "after"], required=True)
    args = parser.parse_args()
    os.environ["FORGEM_CONFIG_DIR"] = tempfile.mkdtemp()
    sys.path.insert(0, os.path.abspath(args.source))
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from forgem.core.settings import Settings
    app = QApplication.instance() or QApplication([])
    settings = Settings(renode_path=installed("~/.config/forgem/tools/renode/*/renode"),
                        qemu_path=installed("~/.config/forgem/tools/qemu-arm/*/bin/qemu-system-arm"))
    report = {"mode": args.mode, "platform": sys.platform, "python": sys.version.split()[0],
              "tool_manager_open": tool_manager(app, settings, QTimer, args.mode)}
    if args.mode == "after":
        report.update(after_only(app, settings, QTimer))
    print(sanitize(json.dumps(report, indent=1)))


if __name__ == "__main__":
    main()
