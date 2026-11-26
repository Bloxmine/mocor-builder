#!/usr/bin/env python3
"""Decode the SC2720 PMIC regulator table from the kernel's decompressed RW data.

15 descriptors of 92 bytes at RAM 0x8177bab0.. (RW+0x2bab0), each holding a name pointer, then
(word index after the name):
  [2] power-down register  [3] power-down bit      (bit set = regulator off)
  [6] sleep-control reg    [7] sleep bit
  [8] step_uV << 16 | min_mV
  [9] voltage register     [10] voltage mask       V = min_mV + field * step_uV / 1000
  [11] trim register       [12] trim bits
  [13] default mV

Self-check: every default must be reachable, i.e. min <= default <= min + mask*step.

usage: python3 -I research/regulators.py [IMAGE]
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool, scatter  # noqa: E402

RW_BASE = 0x81750000
FIRST, STRIDE = 0x2BAB0, 92


def main():
    img = sys.argv[1] if len(sys.argv) > 1 else "extracted/partitions/10_ps_kernel.bin"
    d = open(img, "rb").read()
    B = litpool.BASE_KERNEL
    ld, ex, sz, h = scatter.table(d)[0]
    rw, _ = scatter.decompress(d, ld - B, sz)

    def cstr(va):
        for base, buf in ((B, d), (RW_BASE, rw)):
            o = va - base
            if 0 <= o < len(buf):
                t = buf[o:buf.find(b"\0", o)]
                if 2 <= len(t) < 32 and all(32 <= c < 127 for c in t):
                    return t.decode()
        return None

    print("%-12s %-20s %-20s %-17s %-11s %s" % ("regulator", "power-down", "voltage reg/mask", "range (mV)",
                                               "default", "check"))
    bad = 0
    off = FIRST
    while True:
        r = struct.unpack_from("<16I", rw, off)
        name = cstr(r[0])
        if not name:
            break
        pd, pdb, vreg, vmask, dflt = r[2], r[3], r[9], r[10], r[13]
        step, lo = r[8] >> 16, r[8] & 0xFFFF
        hi = lo + vmask * step / 1000
        ok = lo <= dflt <= hi
        bad += not ok
        print("%-12s %#010x bit %#-5x %#010x/%#-6x %4d..%-4d x%-5.2f %4d mV     %s"
              % (name, pd, pdb, vreg, vmask, lo, hi, step / 1000, dflt, "ok" if ok else "OUT OF RANGE"))
        off += STRIDE
    print("\n%s" % ("all defaults in range" if not bad else "%d out of range" % bad))


if __name__ == "__main__":
    main()
