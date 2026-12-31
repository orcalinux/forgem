"""Compare the shared trace parser to the accepted Checker's exact result contract."""

import random
import subprocess
import sys
import types

from forgem.core.assertions import scan_trace


def main():
    reference = types.ModuleType("forgem.core.accepted_assertions")
    reference.__package__ = "forgem.core"
    sys.modules[reference.__name__] = reference
    source = subprocess.check_output(
        ["git", "show", "bdc12e7571859717ec32f16511a3e4266034ce6d:forgem/core/assertions.py"])
    exec(compile(source, "<accepted-checker>", "exec"), reference.__dict__)
    rng = random.Random(42017)
    addresses = {0, 0x8000000, 0x8000002, 0x8000004, 0xffffffffffffffff}
    cases = []
    for index in range(3000):
        width, opcodes = rng.choice((4, 8)), rng.randrange(2)
        trace = bytearray(b"ReTrace\x05" + bytes((width, opcodes)))
        if opcodes:
            trace.extend(b"\x01\x09cortex-m3")
        for _ in range(rng.randrange(1, 20)):
            pc = rng.choice((0, 0x8000000, 0x8000002, 0x8000004, rng.getrandbits(width * 8)))
            trace.extend(pc.to_bytes(width, "little"))
            if opcodes:
                opcode = rng.randbytes(rng.choice((0, 2, 4)))
                trace.extend(bytes((len(opcode),)) + opcode)
            trace.append(0)
        if index % 3 == 1:
            del trace[rng.randrange(len(trace)):]
        elif index % 3 == 2:
            trace[rng.randrange(len(trace))] = rng.randrange(256)
        cases.append(bytes(trace))
    multi = b"ReTrace\x05\x04\x01\x02\x01a\x01b" + b"\x01\x04\x00\x00\x00\x00\x00\x00\x00"
    multi += b"\x00\x00\x00\x08\x02\x00\xbf\x00" * 4
    cases.extend(multi[:index] for index in range(len(multi) + 1))
    while len(cases) < 3149:
        cases.append(rng.randbytes(rng.randrange(0, 64)))
    for index, data in enumerate(cases):
        expected = reference.scan_trace(data, addresses)
        actual = scan_trace(data, addresses)
        assert vars(expected) == vars(actual), (index, vars(expected), vars(actual))
    print(f"Independent deterministic hardening corpus, seed 42017: {len(cases)} matched "
          "(instruction counts, found PCs, partial bytes, problem).")


if __name__ == "__main__":
    main()
