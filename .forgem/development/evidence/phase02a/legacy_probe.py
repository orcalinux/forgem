"""Measure GUI-thread stalls of DebugSession using only the API that HEAD and the working tree share.

usage: python legacy_probe.py <app root to import forgem from> <fixtures dir with fake_gdb.py> <work dir>
Prints one JSON object.
"""
import json, os, shutil, stat, sys, textwrap, time

root, fixtures, work = sys.argv[1:4]
sys.path.insert(0, root)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FORGEM_CONFIG_DIR"] = os.path.join(work, "config")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from forgem.core import flasher
from forgem.core.settings import Settings
from forgem.core.templates import create_project
from forgem.core.toolchain import Toolchain
from forgem.ui.debug_session import DebugSession

app = QApplication.instance() or QApplication([])
os.makedirs(work, exist_ok=True)
SERVER = textwrap.dedent("""
    import os, signal, subprocess, sys, time
    pidfile = sys.argv[1]
    helper = subprocess.Popen([sys.executable, "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(300)"])
    open(pidfile, "w").write(f"{os.getpid()} {helper.pid}")
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    print("Info : Listening on port 3333 for gdb connections", flush=True)
    time.sleep(300)
""")

def wrap(src, dest):
    impl = dest + ".py"
    shutil.copyfile(src, impl)
    with open(dest, "w") as fh:
        fh.write(f"#!/bin/sh\nexec '{sys.executable}' '{impl}' \"$@\"\n")
    os.chmod(dest, os.stat(dest).st_mode | stat.S_IXUSR)

open(os.path.join(work, "server_src.py"), "w").write(SERVER)
wrap(os.path.join(work, "server_src.py"), os.path.join(work, "fake-server"))
wrap(os.path.join(fixtures, "fake_gdb.py"), os.path.join(work, "arm-none-eabi-gdb"))
pidfile = os.path.join(work, "pids")
plan_delay = [0.0]
def gdbserver_command(*_a, **_k):
    time.sleep(plan_delay[0])
    return [os.path.join(work, "fake-server"), pidfile]
flasher.gdbserver_command = gdbserver_command

p = create_project(os.path.join(work, "proj"), "dbg", "STM32F103C8", with_release=False)
os.makedirs(p.output_dir(), exist_ok=True)
open(p.elf_path(), "w").write("fake elf")

def spin(cond, t=20):
    end = time.monotonic() + t
    while not cond() and time.monotonic() < end:
        app.processEvents(); time.sleep(0.005)
    return cond()

def alive(pid):
    try:
        return "\nState:\tZ" not in open(f"/proc/{pid}/status").read()
    except OSError:
        return False

result = {}
# 1. start() with a planning step that takes 1 s (Renode's isolation probe can take up to 15 s)
plan_delay[0] = 1.0
s = DebugSession(p, p.target(), Toolchain(gdb=os.path.join(work, "arm-none-eabi-gdb")), Settings())
t = time.monotonic(); ok = s.start([]); result["start_call_seconds"] = round(time.monotonic() - t, 3)
spin(lambda: s.state == "stopped")
plan_delay[0] = 0.0
# 2. stop() while halted: GDB needs 1 s to exit, the server ignores SIGTERM
os.environ["FAKE_GDB_ON_EXIT"] = "delay:1.0"
s.stop(); spin(lambda: s.state == "ended")
os.remove(pidfile)
s = DebugSession(p, p.target(), Toolchain(gdb=os.path.join(work, "arm-none-eabi-gdb")), Settings())
s.start([]); spin(lambda: s.state == "stopped")
leader, helper = map(int, open(pidfile).read().split())
ticks = []
timer = QTimer(); timer.timeout.connect(lambda: ticks.append(time.monotonic())); timer.start(20)
t = time.monotonic(); s.stop(); result["stop_call_seconds"] = round(time.monotonic() - t, 3)
spin(lambda: s.state == "ended")
result["stop_total_seconds"] = round(time.monotonic() - t, 3)
timer.stop()
gaps = [b - a for a, b in zip([t] + ticks, ticks)]
result["longest_gui_stall_seconds"] = round(max(gaps) if gaps else time.monotonic() - t, 3)
spin(lambda: not alive(leader) and not alive(helper), 5)
result["server_group_gone"] = not alive(leader) and not alive(helper)
print(json.dumps(result))
