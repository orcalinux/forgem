#!/usr/bin/env python3
"""A tiny stand-in for ``arm-none-eabi-gdb --interpreter=mi2`` used by the tests.

It understands just enough MI commands to exercise ForgeM's controller:
it answers with realistic records (copied in *shape* from the GDB manual's
examples) and pretends to run a target that halts at ``main``.

Optional behaviour for lifecycle tests (environment variables):

* ``FAKE_GDB_ON_EXIT=ignore`` answers ``-gdb-exit`` but keeps running (it must
  be killed); ``FAKE_GDB_ON_EXIT=delay:<seconds>`` exits only after that delay;
* ``FAKE_GDB_CONTINUE=run``: ``-exec-continue`` leaves the target running until
  ``-exec-interrupt``.
* ``FAKE_GDB_CONNECT=tcp``: ``-target-select`` really opens a TCP connection to
  the given ``host:port`` (refused -> MI error) and ``-target-disconnect`` closes
  it, so a test-owned server can observe what GDB did to it.
"""

import os
import re
import socket
import sys
import time


def out(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


FRAME_MAIN = ('frame={level="0",addr="0x08000150",func="main",args=[],file="main.c",'
              'fullname="/work/src/main.c",line="42",arch="armv7e-m"}')
breakpoints: dict[str, str] = {}
next_bp = 1

out('=thread-group-added,id="i1"')
out('~"GNU gdb (fake) 13.2\\n"')
out("(gdb)")
ON_EXIT = os.environ.get("FAKE_GDB_ON_EXIT", "")
KEEP_RUNNING = os.environ.get("FAKE_GDB_CONTINUE", "") == "run"
REAL_CONNECT = os.environ.get("FAKE_GDB_CONNECT", "") == "tcp"
remote = None

for raw in sys.stdin:
    raw = raw.strip()
    m = re.match(r"^(\d*)(-[\w-]+)\s*(.*)$", raw)
    if not m:
        out('^error,msg="unrecognised input"')
        out("(gdb)")
        continue
    tok, cmd, args = m.groups()
    if cmd == "-gdb-exit":
        if ON_EXIT == "ignore":
            out(f"{tok}^done")
            out("(gdb)")
            continue
        if ON_EXIT.startswith("delay:"):
            time.sleep(float(ON_EXIT[6:]))
        out(f"{tok}^exit")
        break
    if cmd == "-target-disconnect" and remote is not None:
        remote.close()
        remote = None
        out(f"{tok}^done")
    elif cmd in ("-gdb-set", "-stack-select-frame", "-target-disconnect", "-data-write-memory-bytes"):
        out(f"{tok}^done")
    elif cmd == "-target-select" and REAL_CONNECT:
        host, _, port = args.split()[-1].rpartition(":")
        try:
            remote = socket.create_connection((host, int(port)), timeout=5)
            out(f"{tok}^connected,{FRAME_MAIN}")
        except OSError as exc:
            out(f'{tok}^error,msg="{host}:{port}: {exc.strerror or exc}."')
    elif cmd == "-target-select":
        if args.split()[-1] in ("localhost:3333", "127.0.0.1:3333"):
            out(f"{tok}^connected,{FRAME_MAIN}")
        else:
            out(f'{tok}^error,msg="localhost:9: Connection refused."')
    elif cmd == "-target-download":
        out('+download,{section=".isr_vector",section-size="392",total-size="5000"}')
        out(f'{tok}^done,address="0x08000000",load-size="1234",transfer-rate="10000",write-rate="512"')
    elif cmd == "-interpreter-exec":
        out('~"Resetting target\\n"')
        out(f"{tok}^done")
    elif cmd == "-break-insert":
        loc = args.replace("-t ", "").strip('"')
        num = str(next_bp)
        next_bp += 1
        breakpoints[num] = loc
        file, _, line = loc.rpartition(":")
        out(f'{tok}^done,bkpt={{number="{num}",type="breakpoint",disp="keep",enabled="y",addr="0x08000156",'
            f'func="main",file="{file.split("/")[-1] or "main.c"}",fullname="{file or "/work/src/main.c"}",'
            f'line="{line or 42}",thread-groups=["i1"],times="0"}}')
    elif cmd == "-break-delete":
        if args in breakpoints:
            del breakpoints[args]
            out(f"{tok}^done")
        else:
            out(f'{tok}^error,msg="No breakpoint number {args}."')
    elif cmd == "-exec-continue" and KEEP_RUNNING:
        out(f"{tok}^running")
        out('*running,thread-id="all"')
    elif cmd in ("-exec-continue", "-exec-next", "-exec-step", "-exec-finish", "-exec-next-instruction"):
        out(f"{tok}^running")
        out('*running,thread-id="all"')
        out("(gdb)")
        reason = "breakpoint-hit" if cmd == "-exec-continue" else "end-stepping-range"
        out(f'*stopped,reason="{reason}",disp="keep",bkptno="1",{FRAME_MAIN},thread-id="1",stopped-threads="all"')
    elif cmd == "-exec-interrupt":
        out(f"{tok}^done")
        out(f'*stopped,reason="signal-received",signal-name="SIGINT",{FRAME_MAIN},thread-id="1"')
    elif cmd == "-stack-list-frames":
        out(f'{tok}^done,stack=[frame={{level="0",addr="0x08000150",func="main",file="main.c",'
            f'fullname="/work/src/main.c",line="42"}},frame={{level="1",addr="0x080000f0",'
            f'func="Reset_Handler",file="startup.c",fullname="/work/startup/startup.c",line="88"}}]')
    elif cmd == "-stack-list-variables":
        out(f'{tok}^done,variables=[{{name="start",type="uint32_t",value="1000"}},'
            f'{{name="ms",arg="1",type="uint32_t",value="1000"}}]')
    elif cmd == "-data-evaluate-expression":
        expr = args.strip('"')
        if expr == "g_ticks":
            out(f'{tok}^done,value="5021"')
        else:
            out(f'{tok}^error,msg="No symbol \\"{expr}\\" in current context."')
    elif cmd == "-data-list-register-names":
        names = ",".join(f'"{n}"' for n in ["r0", "r1", "r2", "sp", "lr", "pc", "xpsr"])
        out(f"{tok}^done,register-names=[{names}]")
    elif cmd == "-data-list-register-values":
        vals = ["0x0", "0x1", "0x20000000", "0x2001fff0", "0x080000f5", "0x08000150", "0x61000000"]
        body = ",".join(f'{{number="{i}",value="{v}"}}' for i, v in enumerate(vals))
        out(f"{tok}^done,register-values=[{body}]")
    elif cmd == "-data-read-memory-bytes":
        addr, length = args.split()
        addr = addr.strip('"')                        # the memory panel quotes its address expression
        n = int(length)
        contents = "".join(f"{i & 0xFF:02x}" for i in range(n))
        out(f'{tok}^done,memory=[{{begin="{addr}",offset="0x00000000",end="0x{int(addr, 0) + n:08x}",'
            f'contents="{contents}"}}]')
    else:
        out(f'{tok}^error,msg="Undefined MI command: {cmd[1:]}"')
    out("(gdb)")
