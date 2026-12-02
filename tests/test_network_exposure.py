"""Which interfaces the real simulators listen on (THREAT_MODEL.md, task SEC-02).

Renode cannot bind its GDB server or monitor to localhost, so ForgeM runs it in a private
network namespace (``forgem.engines.isolate``) and relays those ports to 127.0.0.1. Where the
system does not allow that, the plan declares the ports as exposed and the session says so.
If a Renode release starts binding to localhost itself, the canary test fails: the wrapper is
then no longer needed for it. QEMU is started with ``tcp:127.0.0.1:…`` and must stay on loopback.
"""

import os
import signal
import socket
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


ISOLATION = simulator.network_isolation_problem() if sys.platform.startswith("linux") else "not Linux"
needs_isolation = pytest.mark.skipif(bool(ISOLATION), reason=f"no private network here: {ISOLATION}")


def _outside_address() -> str:
    """An address of this computer other than loopback ("" when it has none)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))                 # TEST-NET: picks a route, sends nothing
            address = s.getsockname()[0]
        except OSError:
            return ""
    return "" if address.startswith("127.") else address


def _refused_from_outside(port: int) -> bool:
    address = _outside_address()
    if not address:
        return True
    try:
        socket.create_connection((address, port), timeout=2).close()
    except OSError:
        return True
    return False


ECHO = ("import socket, sys\n"
        "s = socket.socket(); s.bind(('0.0.0.0', int(sys.argv[1]))); s.listen(1)\n"
        "print('listening', flush=True)\n"
        "c, _ = s.accept(); c.sendall(c.recv(100).upper()); c.close()\n")


@needs_isolation
def test_wrapper_keeps_an_all_interfaces_server_on_this_computer(tmp_path):
    port = simulator.free_port()
    argv = simulator.isolated_argv([sys.executable, "-c", ECHO, str(port)], (port,))
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        assert proc.stdout.readline().strip() == "listening"
        seen = listeners(proc.pid)
        assert seen == {port: "127.0.0.1"}, seen
        assert _refused_from_outside(port)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
            conn.sendall(b"ping")
            assert conn.recv(100) == b"PING"
        assert proc.wait(10) == 0
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def test_wrapper_starts_nothing_when_the_network_cannot_be_isolated(tmp_path):
    marker = tmp_path / "started"
    script = ("import importlib.util, sys\n"
              "spec = importlib.util.spec_from_file_location('isolate', sys.argv[1])\n"
              "iso = importlib.util.module_from_spec(spec); spec.loader.exec_module(iso)\n"
              "def refuse(): raise iso.IsolationError('not allowed here')\n"
              "iso.enter_namespace = refuse\n"
              "sys.exit(iso.run([int(sys.argv[2])], [sys.executable, '-c', 'open(sys.argv[1], \"w\")', sys.argv[3]]))\n")
    from forgem.engines import isolate
    run = subprocess.run([sys.executable, "-I", "-c", script, isolate.__file__, str(simulator.free_port()),
                          str(marker)], capture_output=True, text=True, timeout=30)
    assert run.returncode == isolate.EXIT_UNAVAILABLE
    assert "not starting the simulator" in run.stderr and "not allowed here" in run.stderr
    assert not marker.exists()


@pytest.mark.skipif(not RENODE, reason="Renode not installed")
@needs_isolation
def test_renode_ports_listen_on_this_computer_only(tmp_path):
    gdb = simulator.free_port()
    plan = simulator.renode_plan(RENODE, _elf(tmp_path), simulator.RENODE_PLATFORMS[0], gdb)
    ports = (gdb, plan.live[1])
    assert plan.exposed_ports == ()
    proc = subprocess.Popen(plan.argv, cwd=plan.workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        end = time.monotonic() + 60
        for line in iter(proc.stdout.readline, b""):
            if b"started on port" in line or time.monotonic() > end:
                break
        seen = listeners(proc.pid)
        assert {p: seen.get(p) for p in ports} == {p: "127.0.0.1" for p in ports}, seen
        assert all(_refused_from_outside(p) for p in ports)
        with socket.create_connection(("127.0.0.1", gdb), timeout=5) as conn:
            conn.sendall(b"+$?#3f")
            assert b"$" in conn.recv(200)                  # a real GDB stop reply, through the relay
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        simulator.discard_workdir(plan)


@pytest.mark.skipif(not RENODE, reason="Renode not installed")
def test_renode_itself_still_binds_every_interface(tmp_path):
    """Canary: Renode on its own opens its ports on all interfaces (the reason for the wrapper)."""
    gdb = simulator.free_port()
    plan = simulator.renode_plan(RENODE, _elf(tmp_path), simulator.RENODE_PLATFORMS[0], gdb, isolate=False)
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
