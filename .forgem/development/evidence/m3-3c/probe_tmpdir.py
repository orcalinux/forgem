import os, sys, glob, tempfile
sys.path.insert(0, "tests")
from test_real_simulation import UART_HELLO, toolchain, write_main
from forgem.core import checker
from forgem.core.templates import create_project
from forgem.engines import session as S
seen = {}
orig = S.SimulationSession.mark_running
def spy(self):
    env = getattr(self.plan, "env", {}) or {}
    t = env.get("TMPDIR")
    if t and "listing" not in seen:
        seen["listing"] = sorted(os.listdir(t)); seen["tmpdir"] = t; seen["work"] = self.plan.workdir
    return orig(self)
S.SimulationSession.mark_running = spy
sysd = tempfile.gettempdir()
pat = ["renode-*", "clr-debug-pipe-*", "dotnet-diagnostic-*", "forgem-renode-*"]
before = {p: set(glob.glob(os.path.join(sysd, p))) for p in pat}
base = tempfile.mkdtemp(prefix="probe-")
p = create_project(os.path.join(base, "p"), "uart", "STM32F103C8", with_release=False)
write_main(p, UART_HELLO)
rep = checker.check_project(p.path, toolchain(qemu=False), os.path.join(base, "w"), simulate=True, run_ms=600)
print(checker.render_text([rep]))
print("SEEN", seen)
for p_ in pat:
    print(p_, "new:", sorted(set(glob.glob(os.path.join(sysd, p_))) - before[p_]))
print("work exists after:", os.path.exists(seen.get("work", "")))
