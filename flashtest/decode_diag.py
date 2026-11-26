#!/usr/bin/env python3
"""Print the loader's NAND diagnostics (read_flash 0xf4000000 / 0xf4000001)."""
import struct, sys

RC = {0: "ok", -1: "controller timeout/error", -2: "block not allowed", -3: "bad-block marker",
      -4: "E_FAIL (chip refused erase)", -5: "P_FAIL (chip refused program)"}


def s(x):
    return x - (1 << 32) if x & 0x80000000 else x


def st(x):
    x = s(x)
    if x < 0:
        return f"{x} (timeout)"
    flags = [n for b, n in ((1, "busy"), (2, "WEL"), (4, "E_FAIL"), (8, "P_FAIL")) if x & b]
    return f"{x:#04x} {' '.join(flags) or 'ready, no errors'}"


for fn in sys.argv[1:]:
    raw = open(fn, "rb").read()
    if len(raw) < 256:
        print(f"== {fn}: only {len(raw)} bytes (no answer)")
        continue
    w = struct.unpack("<64I", raw[:256])
    print(f"== {fn}  (magic {w[0]:08x})")
    print(f"  chip ID (9f): result {w[20]:08x} / {w[21]:08x}   (0xCD.. = FORESEE)")
    for k, name in enumerate(("A0 block lock", "B0 config", "C0 status", "D0", "F0")):
        v = s(w[28 + k])
        print(f"  feature {name:14s}: {v if v < 0 else f'{v:#04x}'}")
    if w[1] or s(w[3]):
        print(f"  last erase: block {w[1]}, bad-marker {w[2]:#x}, rc {s(w[3])} ({RC.get(s(w[3]), '?')})")
        print(f"     unlock rc {s(w[4])}, A0 after {s(w[5])}, B0 after {s(w[6])}, status after erase {st(w[8])}")
    if w[12] or s(w[13]):
        print(f"  last program: page {w[12]}, rc {s(w[13])} ({RC.get(s(w[13]), '?')}), status {st(w[14])}")
    print(f"  last INT status: {w[48]:08x}")
