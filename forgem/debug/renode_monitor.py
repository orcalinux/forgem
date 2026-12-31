"""The one client for Renode's Monitor (``renode --port PORT``).

The Monitor is a telnet-style text protocol: Renode echoes each command line and prints its
answer followed by a prompt such as ``(forgem) ``.  A new client first gets a banner and the
replayed start script, ending with a prompt.  This module is the only handler of that protocol
in ForgeM (Phase 03 REN-01 R6); the live sampler and later Renode features use it.

It knows nothing about debuggers, simulators or processes.  It only connects to a loopback
port that a Renode ForgeM started is listening on (Renode itself runs in a private network
namespace where available, see :func:`forgem.core.simulator.isolated_argv`).

One command runs at a time; :meth:`RenodeMonitor.execute` is safe to call from several
threads.  A command is one line: line breaks and other control characters are refused, so
a value can never smuggle in a second command.
"""

from __future__ import annotations

import re
import socket
import threading
import time

DEFAULT_HOST = "127.0.0.1"
#: longest a waiting command goes without checking whether :meth:`RenodeMonitor.close` ran:
#: closing a socket from another thread does not reliably wake a blocked reader on every system
CLOSE_CHECK_S = 0.1

_TELNET_NEGOTIATION = re.compile(rb"\xff[\xfb-\xfe].")
_TELNET_COMMAND = re.compile(rb"\xff.")
_ANSI_ESCAPE = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")
_PROMPT = re.compile(rb"\(([\w-]+)\)\s*$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_WORD = re.compile(r"^\s*0x([0-9A-Fa-f]+)\s*$", re.M)
_VERSION_REPLY = re.compile(r"^[\r \t]*Renode, version \d+\.\d+\.\d+", re.M)


class MonitorError(Exception):
    """The Monitor could not be reached, closed the connection, refused or did not answer."""


def clean(data: bytes) -> bytes:
    """Remove telnet negotiation and ANSI terminal escapes from Monitor output."""
    data = _TELNET_NEGOTIATION.sub(b"", data)
    data = _TELNET_COMMAND.sub(b"", data)
    return _ANSI_ESCAPE.sub(b"", data)


class RenodeMonitor:
    """A connection to one Renode Monitor.

    The connection is ready once the start-up output ends with a prompt and stays quiet for
    ``settle`` seconds; without a prompt within ``startup_limit`` it fails.  (Through the
    private-network relay the port accepts before Renode has written anything, so quiet alone
    does not mean the banner is over.)  ``timeout`` bounds each command.
    """

    def __init__(self, port: int, host: str = DEFAULT_HOST, timeout: float = 5.0, *,
                 settle: float = 0.4, startup_limit: float = 10.0) -> None:
        self.timeout = timeout
        self._lock = threading.Lock()
        try:
            self._sock = socket.create_connection((host, port), timeout=timeout)
        except OSError as exc:
            raise MonitorError(f"cannot reach the Renode Monitor on port {port}: {exc}") from None
        try:
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._drain_startup(settle, startup_limit)
        except BaseException:
            self.close()
            raise

    def _drain_startup(self, settle: float, limit: float) -> None:
        began = time.monotonic()
        end = began + limit
        tail = b""
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise MonitorError("the Renode Monitor did not show its prompt")
            self._sock.settimeout(min(settle, left))
            try:
                chunk = self._sock.recv(65536)
            except socket.timeout:
                if _PROMPT.search(clean(tail)):
                    return
                if (_TELNET_NEGOTIATION.search(tail) and not clean(tail) and
                        time.monotonic() - began >= min(1.0, limit / 2)):
                    remaining = end - time.monotonic()
                    if remaining > 0:
                        reply = self.execute("version", timeout=remaining)
                        if _VERSION_REPLY.search(reply):
                            return
                        raise MonitorError("the Renode Monitor did not confirm its version prompt")
                continue
            except OSError as exc:
                raise MonitorError(f"the Renode Monitor connection failed: {exc}") from None
            if not chunk:
                raise MonitorError("Renode closed the Monitor connection")
            tail = (tail + chunk)[-4096:]

    def execute(self, command: str, timeout: float | None = None) -> str:
        """Run one Monitor command; return what it printed between its echo and the next prompt."""
        if not isinstance(command, str) or not command.strip():
            raise MonitorError("a Monitor command must be non-empty text")
        if _CONTROL.search(command):
            raise MonitorError("a Monitor command must be a single line without control characters")
        try:
            echo = command.encode("ascii")
        except UnicodeEncodeError:
            raise MonitorError("a Monitor command must be ASCII") from None
        echoed = re.compile(rb"(?:^|[\r\n]|\))[ \t]*(" + re.escape(echo) + rb")[\r\n]")
        limit = self.timeout if timeout is None else timeout
        with self._lock:
            sock = self._sock
            if sock is None:
                raise MonitorError("the Monitor connection is closed")
            try:
                sock.sendall(echo + b"\n")
                buf = b""
                end = time.monotonic() + limit
                while True:
                    if self._sock is not sock:
                        raise MonitorError("the Monitor connection is closed")
                    left = end - time.monotonic()
                    if left <= 0:
                        break
                    sock.settimeout(min(left, CLOSE_CHECK_S))
                    try:
                        chunk = sock.recv(65536)
                    except socket.timeout:
                        continue
                    if not chunk:
                        raise MonitorError("Renode closed the Monitor connection")
                    buf += chunk
                    text = clean(buf)
                    match = echoed.search(text)
                    if match and _PROMPT.search(text[match.end(1):]):
                        return text[match.end(1):].decode("latin-1")
            except OSError as exc:
                raise MonitorError(f"the Renode Monitor connection failed: {exc}") from None
        raise MonitorError(f"Renode did not answer '{command}'")

    def read_double_word(self, address: int) -> int:
        """``sysbus ReadDoubleWord``: one 32-bit word, read without stopping the CPU."""
        if not 0 <= address <= 0xFFFFFFFF:
            raise MonitorError(f"address {address:#x} is outside the 32-bit bus")
        out = self.execute(f"sysbus ReadDoubleWord {address:#x}")
        values = _WORD.findall(out)
        if not values:
            raise MonitorError(f"Renode could not read {address:#x}: {out.strip()[-80:]}")
        return int(values[-1], 16)

    def close(self) -> None:
        """Close the connection; a command waiting on another thread ends with an error."""
        sock, self._sock = getattr(self, "_sock", None), None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def __enter__(self) -> "RenodeMonitor":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
