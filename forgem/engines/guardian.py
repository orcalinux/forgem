"""POSIX engine supervision that survives ForgeM's own death (ENG-01).

A running ForgeM stops an engine's process group itself (``SimulationSession``).
If ForgeM is killed (SIGKILL, a crash, an interrupted test run) nothing would,
so the engine and its helpers kept running and holding their ports.

The guardian leads the new process group. Its standard input is a pipe whose
only writer is ForgeM. When the kernel closes that writer, the guardian sends
SIGTERM to the group, allows the child a bounded grace period, then sends
SIGKILL to the group (including itself).

The engine receives neither the owner pipe nor the private exit-status pipe.
The guardian reports engine exit over the status pipe and stays alive until
ForgeM cleans up or dies. This covers helpers that outlive the engine itself.

Unlike Linux ``PR_SET_PDEATHSIG`` this does not depend on which thread started
the process, and it works the same on Linux and macOS.  The guardian survives
SIGTERM (a no-op handler, which ``exec`` resets for the engine, whereas an
ignored signal would stay ignored there).
Windows uses the kill-on-close Job Object instead
(``forgem.engines.windows_job``).

Only the standard library is imported, and the file runs with ``python -I``.
"""

from __future__ import annotations

import os
import select
import signal
import struct
import subprocess
import sys
import threading

GRACE_S = 3.0
EXIT_USAGE = 125
EXIT_NOT_STARTED = 127
EXIT_CODE = struct.Struct("!i")


def guarded_command(command: list[str], status_fd: int) -> list[str]:
    """The argv that runs ``command`` under the guardian."""
    return [sys.executable, "-I", os.path.abspath(__file__), str(status_fd), "--", *command]


def run(command: list[str], status_fd: int) -> int:
    if os.getpgrp() != os.getpid():
        print("forgem: the guardian must lead its own process group", file=sys.stderr, flush=True)
        return EXIT_USAGE
    signal.signal(signal.SIGTERM, lambda _signum, _frame: None)
    os.set_inheritable(status_fd, False)
    child_exited = threading.Event()

    def report_exit(code: int) -> None:
        try:
            os.write(status_fd, EXIT_CODE.pack(code))
        except BrokenPipeError:
            pass
        finally:
            os.close(status_fd)
            child_exited.set()

    if select.select([0], [], [], 0)[0]:
        return EXIT_NOT_STARTED
    try:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL)
    except (OSError, ValueError) as exc:
        print(f"forgem: could not start {command[0]!r}: {exc}", file=sys.stderr, flush=True)
        report_exit(EXIT_NOT_STARTED)
        return EXIT_NOT_STARTED
    try:
        threading.Thread(target=lambda: report_exit(child.wait()), daemon=True).start()
        while os.read(0, 4096):
            pass
    finally:
        os.killpg(os.getpid(), signal.SIGTERM)
        child_exited.wait(GRACE_S)
        os.killpg(os.getpid(), signal.SIGKILL)
    return EXIT_NOT_STARTED


def main(argv: list[str]) -> int:
    if len(argv) < 3 or not argv[0].isdecimal() or int(argv[0]) < 3 or argv[1] != "--":
        print("usage: python -I guardian.py STATUS_FD -- PROGRAM [ARGS...]", file=sys.stderr)
        return EXIT_USAGE
    return run(argv[2:], int(argv[0]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
