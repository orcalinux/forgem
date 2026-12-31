"""The shared Renode Monitor client (Phase 03 M3.3b, REN-01 R6).

The protocol cases run against a real TCP server that answers like Renode 1.17.1 does
(telnet negotiation, echo, ``\\n\\r`` after the echo, ``(machine) `` prompt).  The last test
talks to a real Renode when one is installed.
"""

from __future__ import annotations

import glob
import os
import pathlib
import re
import socket
import subprocess
import threading
import time

import pytest

import forgem
from forgem.debug import live
from forgem.debug.renode_monitor import MonitorError, RenodeMonitor, clean

BANNER = (b"\xff\xfd\x00\xff\xfd\x1f\xff\xfb\x01\xff\xfb\x03\xff\xfc\"\x1b[33mRenode, version 1.17.1"
          b"\x1b[0m\n\r\n\r(monitor) i @/tmp/forgem-renode-x/forgem.resc\n\r(forgem) ")
RECONNECT_NEGOTIATION = b"\xff\xfd\x00\xff\xfd\x1f\xff\xfb\x01\xff\xfb\x03\xff\xfc\""


class FakeMonitor:
    """A loopback server that answers each command line the way Renode's Monitor does."""

    def __init__(self, answers=None, banner=BANNER, delay=0.0, banner_delay=0.0,
                 prompt_gap=0.0):
        self.answers = answers or {}
        self.banner = banner
        self.delay = delay
        self.banner_delay = banner_delay
        self.prompt_gap = prompt_gap
        self.received: list[bytes] = []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.conn = None
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            self.conn, _ = self.server.accept()
        except OSError:
            return
        with self.conn:
            time.sleep(self.banner_delay)
            self.conn.sendall(self.banner)
            buf = b""
            while True:
                try:
                    data = self.conn.recv(4096)
                except OSError:
                    return
                if not data:
                    return
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self.received.append(line)
                    answer = self.answers.get(line.decode())
                    if answer is None:
                        continue
                    if answer == "close":
                        return
                    time.sleep(self.delay)
                    try:
                        reply = line + b"\n\r" + answer.encode() + b"\r\n(forgem) "
                        if self.prompt_gap:
                            self.conn.sendall(reply[:-1])
                            time.sleep(self.prompt_gap)
                            reply = reply[-1:]
                        self.conn.sendall(reply)
                    except OSError:
                        return

    def close(self):
        self.server.close()
        if self.conn is not None:
            try:
                self.conn.close()
            except OSError:
                pass
        self.thread.join(2)


@pytest.fixture
def fake():
    servers = []

    def make(**kwargs):
        server = FakeMonitor(**kwargs)
        servers.append(server)
        return server

    yield make
    for server in servers:
        server.close()


def test_reads_a_word_after_the_start_up_output(fake):
    server = fake(answers={"sysbus ReadDoubleWord 0x4001100c": "0x00002000\r"})
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        assert monitor.read_double_word(0x4001100C) == 0x2000
    assert server.received == [b"sysbus ReadDoubleWord 0x4001100c"]


def test_an_answer_that_repeats_the_command_is_returned_whole(fake):
    """Renode's ``version`` answer contains the word ``version``, and ``help version`` prints
    ``version`` on a line of its own; only the echo line counts as the echo."""
    server = fake(answers={"version": "Renode, version 1.17.1 (1.17.1+20261123gite91f8232b)",
                           "help version": "version\r\r\nshows version information."})
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        answer = monitor.execute("version")
        help_answer = monitor.execute("help version")
    assert "Renode, version 1.17.1" in answer and answer.rstrip().endswith("(forgem)")
    assert help_answer.split() == ["version", "shows", "version", "information.", "(forgem)"]


def test_a_banner_that_arrives_late_is_not_taken_for_an_answer(fake):
    """Through the private-network relay the port accepts before Renode writes its banner."""
    server = fake(answers={"version": "Renode, version 1.17.1 (1.17.1+20261123gite91f8232b)"},
                  banner_delay=0.5)
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        answer = monitor.execute("version")
    assert answer.startswith("\n\rRenode, version 1.17.1"), answer
    assert "(monitor)" not in answer


def test_negotiation_only_reconnect_requires_a_version_reply_and_prompt(fake):
    server = fake(banner=RECONNECT_NEGOTIATION,
                  answers={"version": "Renode, version 1.17.1",
                           "sysbus ReadDoubleWord 0x0": "0x0000002a"})
    with RenodeMonitor(server.port, settle=0.05, startup_limit=2) as monitor:
        assert monitor.read_double_word(0) == 42
    assert server.received == [b"version", b"sysbus ReadDoubleWord 0x0"]


def test_negotiation_without_a_valid_version_reply_is_not_ready(fake):
    server = fake(banner=RECONNECT_NEGOTIATION, answers={"version": "unexpected reply"})
    with pytest.raises(MonitorError, match="version prompt"):
        RenodeMonitor(server.port, settle=0.05, startup_limit=2)
    assert server.received == [b"version"]


def test_a_prompt_space_that_arrives_late_does_not_hide_the_next_echo(fake):
    """Observed with a real GDB-attached Renode: a reply ends at ``(forgem)`` and its trailing
    space arrives in a later packet, so the next command's buffer begins ``' sysbus ...'``."""
    server = fake(answers={"sysbus ReadDoubleWord 0x20000028": "0x000001F2\r",
                           "sysbus ReadDoubleWord 0x20000134": "0x20001218\r"},
                  prompt_gap=0.2)
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        assert monitor.read_double_word(0x20000028) == 0x1F2
        assert monitor.read_double_word(0x20000134) == 0x20001218
        assert monitor.read_double_word(0x20000028) == 0x1F2


def test_telnet_and_terminal_escapes_are_removed():
    assert clean(b"\xff\xfb\x01\x1b[1;33mok\x1b[0m\xff\xf1") == b"ok"


@pytest.mark.parametrize("command", ["sysbus Read\nquit", "a\rb", "x\x00", "tab\there", "", "   ",
                                     "\u00e9t\u00e9"])
def test_a_command_must_be_one_ascii_line(fake, command):
    server = fake()
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        with pytest.raises(MonitorError):
            monitor.execute(command)
    time.sleep(0.1)
    assert server.received == []


def test_an_address_outside_the_bus_is_refused(fake):
    server = fake()
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        with pytest.raises(MonitorError, match="outside the 32-bit bus"):
            monitor.read_double_word(1 << 32)


def test_an_unparsable_read_is_an_error(fake):
    server = fake(answers={"sysbus ReadDoubleWord 0x0": "No such command or device: sysbus"})
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        with pytest.raises(MonitorError, match="could not read"):
            monitor.read_double_word(0)


def test_a_closed_connection_is_reported(fake):
    server = fake(answers={"quit": "close"})
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        with pytest.raises(MonitorError, match="closed"):
            monitor.execute("quit")


def test_a_missing_answer_times_out_within_the_bound(fake):
    server = fake()
    with RenodeMonitor(server.port, settle=0.1, timeout=0.5) as monitor:
        start = time.monotonic()
        with pytest.raises(MonitorError, match="did not answer"):
            monitor.execute("pause")
        assert time.monotonic() - start < 2.0


def test_a_monitor_that_never_shows_a_prompt_fails_within_the_bound():
    server = socket.create_server(("127.0.0.1", 0))
    stop = threading.Event()

    def chatter():
        conn, _ = server.accept()
        with conn:
            while not stop.is_set():
                try:
                    conn.sendall(b"log line\r\n")
                except OSError:
                    return
                time.sleep(0.02)

    thread = threading.Thread(target=chatter, daemon=True)
    thread.start()
    try:
        start = time.monotonic()
        with pytest.raises(MonitorError, match="prompt"):
            RenodeMonitor(server.getsockname()[1], settle=0.2, startup_limit=0.8)
        assert time.monotonic() - start < 2.0
    finally:
        stop.set()
        server.close()
        thread.join(2)


def test_an_unreachable_port_is_a_monitor_error():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with pytest.raises(MonitorError, match="cannot reach"):
        RenodeMonitor(port, timeout=0.5)


def test_concurrent_callers_each_get_their_own_answer(fake):
    answers = {f"sysbus ReadDoubleWord {0x20000000 + 4 * i:#x}": f"0x{i:08x}\r" for i in range(16)}
    server = fake(answers=answers, delay=0.002)
    results, errors = {}, []
    with RenodeMonitor(server.port, settle=0.1) as monitor:
        def worker(i):
            try:
                for _ in range(5):
                    results.setdefault(i, set()).add(monitor.read_double_word(0x20000000 + 4 * i))
            except MonitorError as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
    assert not errors
    assert results == {i: {i} for i in range(16)}


def test_closing_from_another_thread_ends_a_waiting_command(fake):
    server = fake()
    monitor = RenodeMonitor(server.port, settle=0.1, timeout=10)
    outcome = []

    def run():
        try:
            monitor.execute("pause")
        except MonitorError as exc:
            outcome.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.2)
    start = time.monotonic()
    monitor.close()
    server.close()
    thread.join(5)
    assert not thread.is_alive() and outcome
    assert time.monotonic() - start < 5
    with pytest.raises(MonitorError, match="closed"):
        monitor.execute("pause")


class _CloseDoesNotWake:
    """A Monitor socket whose ``shutdown``/``close`` do not wake a reader blocked in ``recv``,
    as seen on a hosted macOS runner (run 49208667047): only the client's own check can end it."""

    def __init__(self, real):
        self.real = real

    def sendall(self, data):
        self.real.sendall(data)

    def settimeout(self, value):
        self.real.settimeout(value)

    def recv(self, size):
        return self.real.recv(size)

    def shutdown(self, _how):
        pass

    def close(self):
        pass


def test_close_ends_a_waiting_command_even_when_the_socket_does_not_wake_it(fake):
    server = fake()
    monitor = RenodeMonitor(server.port, settle=0.1, timeout=10)
    real = monitor._sock
    monitor._sock = _CloseDoesNotWake(real)
    outcome = []

    def run():
        try:
            monitor.execute("pause")
        except MonitorError as exc:
            outcome.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.2)
    start = time.monotonic()
    monitor.close()
    thread.join(5)
    elapsed = time.monotonic() - start
    real.close()
    assert not thread.is_alive() and outcome, "the waiting command did not notice the close"
    assert "closed" in str(outcome[0]) and elapsed < 1.0, (outcome, elapsed)


def test_the_live_sampler_reads_renode_through_the_shared_client(fake):
    server = fake(answers={"sysbus ReadDoubleWord 0x20000000": "0x44332211\r",
                           "sysbus ReadDoubleWord 0x20000004": "0x88776655\r"})
    memory = live.connect("renode", server.port)
    try:
        assert isinstance(memory._monitor, RenodeMonitor)
        assert memory.read(0x20000001, 6) == bytes.fromhex("223344556677")
    finally:
        memory.close()


def test_a_failed_renode_read_is_a_live_error(fake):
    server = fake(answers={"sysbus ReadDoubleWord 0x0": "close"})
    memory = live.connect("renode", server.port)
    try:
        with pytest.raises(live.LiveError):
            memory.read(0, 4)
    finally:
        memory.close()


def test_the_monitor_protocol_has_one_handler():
    """REN-01 R6: only the shared client speaks the Monitor text protocol."""
    root = pathlib.Path(forgem.__file__).parent
    markers = re.compile(r"ReadDoubleWord \{|\\xff\[\\xfb-\\xfe\]|\\\(\(\[\\w-\]\+\)\\\)")
    owners = sorted(path.relative_to(root.parent).as_posix() for path in root.rglob("*.py")
                    if markers.search(path.read_text(encoding="utf-8")))
    assert owners == ["forgem/debug/renode_monitor.py"], owners


def _renode() -> str:
    from forgem.core.simulator import renode_complete
    home = os.path.expanduser("~/.config/forgem/tools/renode")
    for candidate in [os.environ.get("FORGEM_TEST_RENODE", ""),
                      *sorted(glob.glob(os.path.join(home, "*", "renode")), reverse=True)]:
        if candidate and renode_complete(os.path.dirname(os.path.realpath(candidate))):
            return candidate
    return ""


RENODE = _renode()


@pytest.mark.skipif(not RENODE, reason="Renode is not installed")
def test_a_real_renode_monitor_answers(tmp_path):
    from forgem.core import simulator
    script = tmp_path / "monitor.resc"
    script.write_text('mach create "forgem"\nmachine LoadPlatformDescription @platforms/cpus/stm32f103.repl\n')
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    argv = [RENODE, "--disable-gui", "--plain", "--port", str(port), str(script)]
    if not simulator.network_isolation_problem():
        argv = simulator.isolated_argv(argv, (port,))
    proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, "TMPDIR": str(tmp_path)})
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                monitor = RenodeMonitor(port)
                break
            except MonitorError:
                assert proc.poll() is None, "Renode exited before its Monitor opened"
                assert time.monotonic() < deadline, "Renode's Monitor did not open"
                time.sleep(0.3)
        with monitor:
            assert re.search(r"Renode, version \d+\.\d+\.\d+", monitor.execute("version"))
            assert "No such command" in monitor.execute("nosuchcommand")
            assert monitor.read_double_word(0x40011000) == monitor.read_double_word(0x40011000)
        for _ in range(2):
            with RenodeMonitor(port) as reconnected:
                assert reconnected.read_double_word(0x40011000) == reconnected.read_double_word(0x40011000)
    finally:
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(5)
