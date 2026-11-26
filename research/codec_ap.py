#!/usr/bin/env python3
"""Recover the SC2720 codec's AP-side register map from sprd_codec_state_v0.c's accessors.

The codec state struct lives in the kernel's RW data (decompress it with research/scatter.py):

  0x817884e4  0x40608700, 0x40608800   analog-die (ADI) register bank bases
  0x8178850c  state-name table: OFF_S PWR_S SLP_S COMM_ON_S ON_STOP_S AD_S LIN_REC_S DA_S DA_CLK_S
              DAC_LIN_S MIX_S HP_POP_S LOUT_HP_S MUTE_S CLOSE_WAIT_S
  0x81788548  u8 enable flag
  0x8178854c  pointer to the AP-side codec register block = 0x40000000 (static, in the RW image)

46 code sites load addresses inside this struct, all in one span (0x80a35410..0x80a37108) that
brackets the sprd_codec_state_v0.c anchor, so the attribution is by construction, not by density.

Each accessor is a tiny function:
    ldr r0,=0x81788548; ldr r0,[r0,#4]        -> P = 0x40000000
    ldr r0,[r0,#off]; and r0,#mask; bx lr     -> TEST
    ... adds r1,#off; movs r2,#mask; b.w 0x80a36f80   -> SET (r0=1) / CLEAR (r0=0) helper
    str rX,[r0,#off]                          -> WRITE

The enable gate is separate: 0x80a36b36 writes 0x60000 to 0x402e1000 (enable) or 0x402e2000
(disable) - the SET / CLR aliases of AON APB register 0 - and records the flag at 0x81788548.

usage: python3 -I research/codec_ap.py [extracted/partitions/10_ps_kernel.bin]
"""
import collections, os, re, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool, codecmap  # noqa: E402

STATE = 0x81788548
SETCLR = 0x80A36F80
SPAN = (0x80A35400, 0x80A37200)
CODEC_AP = 0x40000000
NUM = r"(0x[0-9a-f]+|\d+)"


def main():
    img = sys.argv[1] if len(sys.argv) > 1 else "extracted/partitions/10_ps_kernel.bin"
    d, w = litpool.load(img)
    B = litpool.BASE_KERNEL
    lit = dict(litpool.all_literals(d, w))
    with tempfile.TemporaryDirectory() as td:
        rows = codecmap.disasm(img, SPAN[0] - B, SPAN[1] - SPAN[0], td)
    found = []
    for i, (a, ins) in enumerate(rows):
        m = re.match(r"ldr\s+(r\d+),\s*\[pc", ins)
        if not m or lit.get(a - B) != STATE:
            continue
        r = m.group(1)
        txt = [t for _, t in rows[i + 1:i + 10]]
        ptr = None					# register now holding P
        off = mask = None
        for k, t in enumerate(txt):
            if t.startswith(("push", "bx", "pop")) and k > 0 and ptr is None:
                break
            mm = re.match(r"ldr\s+(r\d+),\s*\[%s,\s*#0x4\]" % r, t)
            if mm and ptr is None:
                ptr = mm.group(1)
                continue
            if ptr is None:
                continue
            mm = re.match(r"ldr\s+r0,\s*\[%s,\s*#%s\]" % (ptr, NUM), t)
            if mm:
                nx = txt[k + 1] if k + 1 < len(txt) else ""
                m2 = re.match(r"and\s+r0,\s*r0,\s*#" + NUM, nx)
                found.append((a, "TEST", int(mm.group(1), 0), int(m2.group(1), 0) if m2 else None))
                break
            mm = re.match(r"str\s+(r\d+),\s*\[%s,\s*#%s\]" % (ptr, NUM), t)
            if mm:
                found.append((a, "WRITE", int(mm.group(2), 0), None))
            mm = re.match(r"adds\s+r1,\s*#" + NUM, t)
            if mm:
                off = int(mm.group(1), 0)
            mm = re.match(r"movs\s+r2,\s*#" + NUM, t)
            if mm:
                mask = int(mm.group(1), 0)
            if ("%x" % SETCLR) in t or ("%x" % 0x80A36B10) in t or ("%x" % 0x80A36F90) in t:
                found.append((a, "SET/CLR", off, mask))
                break
    print("SC2720 codec, AP-side block at %#x (accessors via the state struct at %#x)\n" % (CODEC_AP, STATE))
    regs = collections.defaultdict(list)
    for a, op, off, mask in found:
        if off is None:
            continue
        regs[off].append((op, mask, a))
    for off in sorted(regs):
        ops = ", ".join("%s %s" % (op, "%#x" % m if m is not None else "") for op, m, _ in regs[off])
        print("  %#010x (+%#04x)  %s" % (CODEC_AP + off, off, ops))
    print("\nenable gate: AON APB reg 0, bits 0x60000 - SET alias 0x402e1000, CLR alias 0x402e2000")


if __name__ == "__main__":
    main()
