#!/usr/bin/env python3
"""Stand-in for arm-none-eabi-gcc / objcopy / size / openocd used by the tests.

Behaviour depends on the name it is called by (via a symlink/wrapper):

* ``*gcc`` / ``*g++``: writes the file after ``-o`` (and the ``-MF`` dep file),
  prints a GCC-style error when the source contains ``#error``;
* ``*objcopy``: copies the input to the output;
* ``*size``: prints Berkeley-format sizes;
* ``openocd`` / ``pyocd``: prints its arguments and succeeds.

Every call is appended to ``$FAKE_TOOL_LOG`` (one JSON list per line) so tests
can check exactly which commands ran.
"""

import json
import os
import sys

name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
log = os.environ.get("FAKE_TOOL_LOG")
if log:
    with open(log, "a", encoding="utf-8") as fh:
        fh.write(json.dumps([name] + args) + "\n")


def arg_after(flag: str) -> str:
    return args[args.index(flag) + 1] if flag in args else ""


if name.endswith(("gcc", "g++")):
    out = arg_after("-o")
    src = args[-1]
    if "-c" in args:
        with open(src, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        for i, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("#error"):
                print(f"{src}:{i}:2: error: {line.strip()[7:]}", file=sys.stderr)
                sys.exit(1)
            if "warn_me" in line:
                print(f"{src}:{i}:5: warning: unused variable 'warn_me' [-Wunused-variable]", file=sys.stderr)
        dep = arg_after("-MF")
        if dep:
            with open(dep, "w", encoding="utf-8") as fh:
                fh.write(f"{out}: {src}\n")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    if out.endswith(".elf") and os.environ.get("FAKE_ELF"):
        # "link" by copying a prepared, valid ELF so firmware checks have something real to read
        with open(os.environ["FAKE_ELF"], "rb") as src, open(out, "wb") as dst:
            dst.write(src.read())
    else:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("fake object\n")
elif name.endswith("objcopy"):
    fmt = arg_after("-O")
    prepared = os.environ.get({"ihex": "FAKE_HEX", "binary": "FAKE_BIN"}.get(fmt, ""), "")
    with open(prepared or args[-2], "rb") as src, open(args[-1], "wb") as dst:
        dst.write(src.read())
elif name.endswith("size"):
    print("   text\t   data\t    bss\t    dec\t    hex\tfilename")
    print(f"   1024\t     16\t    512\t   1552\t    610\t{args[-1]}")
else:  # openocd / pyocd
    print("fake " + name + " " + " ".join(args), flush=True)
    if any("gdb_port" in a for a in args) or "gdbserver" in args:
        # Behave like a GDB server: announce the port, then stay alive until killed.
        import time
        print("Info : Listening on port 3333 for gdb connections", flush=True)
        while True:
            time.sleep(0.2)
sys.exit(0)
