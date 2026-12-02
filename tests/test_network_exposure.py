"""Which interfaces the real simulators listen on (THREAT_MODEL.md, task SEC-02).

Renode 1.17 cannot bind its GDB server or monitor to localhost, so ForgeM declares those
ports as exposed and says so in the session.  If a Renode release starts binding to
localhost, the first test fails: drop ``exposed_ports`` for it then.  QEMU is started with
``tcp:127.0.0.1:…`` and must stay on loopback.
"""

import os
import signal
import subprocess
import sys
import time

import pytest
from elfmaker import Sec, make_elf, vectors

from forgem.core import simulator
from forgem.core.settings import Settings
from forgem.core.toolchain import detect

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc/net/tcp")

TC = detect(Settings.load())
RENODE = TC.renode if TC.renode and simulator.renode_complete(
    os.path.dirname(os.path.realpath(TC.renode))) else ""


def listeners(pid: int) -> dict[int, str]:
    """port -> listen address of the TCP sockets ``pid`` (or a child) has open."""
    inodes = set()
    for p in [pid] + _children(pid):
        try:
            for fd in os.listdir(f"/proc/{p}/fd"):
                link = os.readlink(f"/proc/{p}/fd/{fd}")
                if link.startswith("socket:["):
                    inodes.add(link[8:-1])
        except OSError:
            continue
    out = {}
    for table, width in (("/proc/net/tcp", 8), ("/proc/net/tcp6", 32)):
        try:
            rows = open(table).read().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            cols = row.split()
            if cols[3] != "0A" or cols[9] not in inodes:          # 0A = LISTEN
                continue
            addr, port = cols[1].split(":")
            if width == 8:
                ip = ".".join(str(int(addr[i:i + 2], 16)) for i in (6, 4, 2, 0))
            else:
                ip = "::" if set(addr) == {"0"} else ("::1" if addr.endswith("01000000") else addr)
            out[int(port, 16)] = ip
    return out


def _children(pid: int) -> list[int]:
    try:
        kids = [int(x) for x in open(f"/proc/{pid}/task/{pid}/children").read().split()]
    except OSError:
        return []
    return kids + [g for k in kids for g in _children(k)]


def _run(argv, cwd, ready, ports):
    proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        end = time.monotonic() + 60
        seen = {}
        while time.monotonic() < end and not set(ports) <= set(seen):
            time.sleep(0.5)
            seen = listeners(proc.pid)
            if proc.poll() is not None:
                break
        return seen
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def _elf(tmp_path):
    elf = tmp_path / "fw.elf"
    elf.write_bytes(make_elf([Sec(".isr_vector", 0x08000000, vectors(0x20005000, 0x08000041))]))
    return str(elf)


@pytest.mark.skipif(not RENODE, reason="Renode not installed")
def test_renode_ports_are_exactly_the_declared_exposed_ones(tmp_path):
    gdb = simulator.free_port()
    plan = simulator.renode_plan(RENODE, _elf(tmp_path), simulator.RENODE_PLATFORMS[0], gdb)
    try:
        seen = _run(plan.argv, plan.workdir, plan.ready_pattern, plan.exposed_ports)
    finally:
        simulator.discard_workdir(plan)
    assert set(plan.exposed_ports) <= set(seen), seen
    for port in plan.exposed_ports:
        assert seen[port] in ("0.0.0.0", "::"), (port, seen[port])


@pytest.mark.skipif(not TC.qemu, reason="QEMU not installed")
def test_qemu_listens_on_loopback_only(tmp_path):
    gdb = simulator.free_port()
    qmp = simulator.free_port()
    argv, _machine = simulator.qemu_command(TC.qemu, _elf(tmp_path), "cortex-m3", False, gdb, qmp_port=qmp)
    seen = _run(argv, str(tmp_path), "", (gdb, qmp))
    assert {gdb, qmp} <= set(seen), seen
    assert all(seen[p] in ("127.0.0.1", "::1") for p in (gdb, qmp)), seen
