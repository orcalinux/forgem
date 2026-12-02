"""Run a simulator in its own network namespace and offer its ports on loopback only (SEC-02).

Renode binds its GDB server and Monitor to every network interface and has no option to
change that. This wrapper keeps those ports private to this computer:

1. it listens on ``127.0.0.1:<port>`` for each port, in this computer's network namespace;
2. it moves itself into a new user and network namespace (no privileges needed), whose only
   interface is a loopback interface it brings up;
3. it starts the simulator there, so "every interface" means that private loopback;
4. it relays each connection from step 1 to the same port inside the namespace.

A socket stays in the namespace it was created in, so the listeners of step 1 keep serving
this computer's loopback after step 2. The wrapper fails closed: if the namespace cannot be
created it does not start the simulator.

Usage::

    python -m forgem.engines.isolate --port 3333 --port 3334 -- renode ARGS...
    python -m forgem.engines.isolate --probe

Only the standard library is imported: the namespace change needs a single-threaded process.
"""

from __future__ import annotations

import ctypes
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

CLONE_NEWUSER = 0x10000000
CLONE_NEWNET = 0x40000000
SIOCGIFFLAGS = 0x8913
SIOCSIFFLAGS = 0x8914
IFF_UP = 0x1
PR_SET_PDEATHSIG = 1

EXIT_UNAVAILABLE = 3       # the namespace could not be created; nothing was started
EXIT_PORT_IN_USE = 4
CONNECT_WAIT = 60.0        # how long a relayed connection waits for the simulator to listen


class IsolationError(Exception):
    pass


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="ascii") as fh:
        fh.write(text)


def _loopback_up() -> None:
    if not sys.platform.startswith("linux"):
        raise IsolationError("network namespaces need Linux")
    import fcntl

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        ifreq = struct.pack("16sH22x", b"lo", 0)
        flags = struct.unpack_from("16sH", fcntl.ioctl(s, SIOCGIFFLAGS, ifreq))[1]
        fcntl.ioctl(s, SIOCSIFFLAGS, struct.pack("16sH22x", b"lo", flags | IFF_UP))


def enter_namespace() -> None:
    """Move this (single-threaded) process into a new user and network namespace with
    loopback up. User and group IDs map to themselves, so files look the same."""
    if not sys.platform.startswith("linux"):
        raise IsolationError("network namespaces need Linux")
    uid, gid = os.getuid(), os.getgid()
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.unshare(CLONE_NEWUSER | CLONE_NEWNET) != 0:
        err = ctypes.get_errno()
        raise IsolationError(f"this system does not allow unprivileged network namespaces "
                             f"({os.strerror(err)})")
    try:
        _write("/proc/self/setgroups", "deny")
        _write("/proc/self/uid_map", f"{uid} {uid} 1")
        _write("/proc/self/gid_map", f"{gid} {gid} 1")
        _loopback_up()
    except OSError as exc:
        raise IsolationError(f"the private network could not be set up ({exc.strerror or exc})") from exc


def probe() -> None:
    """Raise :class:`IsolationError` unless a namespace with a working loopback can be made."""
    enter_namespace()
    try:
        with socket.socket() as server:
            server.bind(("0.0.0.0", 0))
            server.listen(1)
            with socket.create_connection(("127.0.0.1", server.getsockname()[1]), timeout=5):
                pass
    except OSError as exc:
        raise IsolationError(f"the private loopback does not accept connections ({exc})") from exc


def _pump(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    for sock, how in ((dst, socket.SHUT_WR), (src, socket.SHUT_RD)):
        try:
            sock.shutdown(how)
        except OSError:
            pass


def _connect_inside(port: int, alive) -> socket.socket | None:
    end = time.monotonic() + CONNECT_WAIT
    while alive() and time.monotonic() < end:
        try:
            return socket.create_connection(("127.0.0.1", port), timeout=5)
        except OSError:
            time.sleep(0.1)
    return None


def _bridge(client: socket.socket, port: int, alive) -> None:
    inner = _connect_inside(port, alive)
    if inner is None:
        client.close()
        return
    for sock in (client, inner):
        sock.settimeout(None)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    back = threading.Thread(target=_pump, args=(inner, client), daemon=True)
    back.start()
    _pump(client, inner)
    back.join()
    client.close()
    inner.close()


def _serve(listener: socket.socket, port: int, alive) -> None:
    while True:
        try:
            client, _addr = listener.accept()
        except OSError:
            return
        threading.Thread(target=_bridge, args=(client, port, alive), daemon=True).start()


def _die_with_parent() -> None:
    ctypes.CDLL(None).prctl(PR_SET_PDEATHSIG, signal.SIGKILL)


def run(ports: list[int], command: list[str]) -> int:
    if not sys.platform.startswith("linux"):
        print("forgem: not starting the simulator: network namespaces need Linux", file=sys.stderr)
        return EXIT_UNAVAILABLE
    listeners = []
    for port in ports:
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            print(f"forgem: port {port} is already in use on this computer ({exc.strerror})",
                  file=sys.stderr, flush=True)
            return EXIT_PORT_IN_USE
        sock.listen(8)
        listeners.append((sock, port))
    try:
        enter_namespace()
    except IsolationError as exc:
        print(f"forgem: not starting the simulator: its network could not be isolated: {exc}",
              file=sys.stderr, flush=True)
        return EXIT_UNAVAILABLE
    child = subprocess.Popen(command, preexec_fn=_die_with_parent)
    forwarded = set()

    def forward(signum, _frame):
        if signum not in forwarded:            # a process-group signal already reached the child
            forwarded.add(signum)
            try:
                child.send_signal(signum)
            except OSError:
                pass

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, forward)
    for sock, port in listeners:
        threading.Thread(target=_serve, args=(sock, port, lambda: child.poll() is None), daemon=True).start()
    while True:
        try:
            code = child.wait()
            break
        except InterruptedError:
            continue
    for sock, _port in listeners:
        sock.close()
    return code if code >= 0 else 128 - code


def main(argv: list[str]) -> int:
    if argv == ["--probe"]:
        try:
            probe()
        except IsolationError as exc:
            print(exc, flush=True)
            return EXIT_UNAVAILABLE
        return 0
    ports: list[int] = []
    rest = list(argv)
    while rest and rest[0] == "--port" and len(rest) > 1 and rest[1].isdigit():
        ports.append(int(rest[1]))
        rest = rest[2:]
    if not rest or rest[0] != "--" or len(rest) < 2:
        print("usage: python -m forgem.engines.isolate [--port N]... -- PROGRAM [ARGS...]", file=sys.stderr)
        return 2
    return run(ports, rest[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
