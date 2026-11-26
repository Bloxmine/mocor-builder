#!/usr/bin/env python3
"""Compare a raw read-back (2112-byte pages: 2048 data + 64 spare) with what we expected.

usage: python3 -I verify.py READBACK EXPECTED      # exact compare
       python3 -I verify.py READBACK --erased      # every byte must be 0xFF
Exit code 0 = OK.
"""
import sys

RAW = 2112


def main():
    import os
    if not os.path.exists(sys.argv[1]):
        print("nothing was read back (the spd_dump session failed before that) - NOT OK")
        sys.exit(1)
    rb = open(sys.argv[1], "rb").read()
    if sys.argv[2] == "--erased":
        bad = [p for p in range(len(rb) // RAW) if rb[p * RAW:(p + 1) * RAW].count(0xff) != RAW]
        print(f"{len(rb) // RAW} pages read, {len(bad)} not erased" + (f": {bad[:10]}" if bad else ""))
        print("ERASED OK" if not bad and rb else "NOT OK")
        sys.exit(1 if bad or not rb else 0)
    exp = open(sys.argv[2], "rb").read()
    if len(rb) != len(exp):
        print(f"size differs: read back {len(rb)} bytes, expected {len(exp)}")
        print("NOT OK")
        sys.exit(1)
    bad = []
    for p in range(len(exp) // RAW):
        a, b = rb[p * RAW:(p + 1) * RAW], exp[p * RAW:(p + 1) * RAW]
        if a != b:
            bits = sum(bin(x ^ y).count("1") for x, y in zip(a, b))
            bad.append((p, bits))
    print(f"{len(exp) // RAW} pages compared, {len(bad)} differ" + (f": (page, bits) {bad[:10]}" if bad else ""))
    print("VERIFIED OK" if not bad else "NOT OK")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
