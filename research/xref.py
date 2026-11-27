#!/usr/bin/env python3
"""Cross-references in the MMI app image: which instructions refer to an address range.

usage:
  python3 -I research/xref.py DIS LO [HI]        instructions referring to [LO, HI) (hex)
  python3 -I research/xref.py --make-dis DIS     write DIS: the whole MMI image disassembled as Thumb

DIS is a cache file (~200 MB, ~5 M lines; keep it out of the repo). References are found through
  adr                    PC-relative address (computed with the Align(PC, 4) rule)
  ldr rX, [pc, #imm]     the literal's value
  movw/movt pairs        the combined value (within 16 bytes)
The MMI image is extracted/partitions/11_mmi_app.bin, loaded at 0x88000000.
"""
import os, re, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMAGE = os.path.join(ROOT, "extracted", "partitions", "11_mmi_app.bin")
BASE = 0x88000000


def make_dis(out):
    with tempfile.TemporaryDirectory() as td:
        o = os.path.join(td, "mmi.o")
        subprocess.run(["llvm-objcopy", "-I", "binary", "-O", "elf32-littlearm", IMAGE, o], check=True)
        with open(out, "w") as f:
            subprocess.run(["llvm-objdump", "-D", "--triple=thumbv7a-none-eabi", "--no-show-raw-insn",
                            "--section=.data", "--adjust-vma=%d" % BASE, o], check=True, stdout=f)


def xrefs(dis, lo, hi):
    img = open(IMAGE, "rb").read()
    rx = re.compile(r"^([0-9a-f]{8}):\s+(\S+)\s+(.*)$")
    movw = {}
    for line in open(dis):
        m = rx.match(line.strip())
        if not m:
            continue
        a, op, args = int(m.group(1), 16), m.group(2), m.group(3)
        t = None
        if op.startswith("adr"):
            mm = re.search(r"#(-?\d+)", args)
            if mm:
                t = ((a + 4) & ~3) + int(mm.group(1))
        elif op.startswith("ldr") and "[pc" in args:
            mm = re.search(r"\[pc, #(-?0x[0-9a-f]+|-?\d+)\]", args)
            if mm:
                la = ((a + 4) & ~3) + int(mm.group(1), 0)
                if BASE <= la < BASE + len(img) - 4:
                    t = struct.unpack_from("<I", img, la - BASE)[0]
        elif op.startswith("movw"):
            mm = re.match(r"(r\d+|lr|ip), #(0x[0-9a-f]+|\d+)", args)
            if mm:
                movw[mm.group(1)] = (a, int(mm.group(2), 0))
        elif op.startswith("movt"):
            mm = re.match(r"(r\d+|lr|ip), #(0x[0-9a-f]+|\d+)", args)
            if mm and mm.group(1) in movw and a - movw[mm.group(1)][0] < 16:
                t = int(mm.group(2), 0) << 16 | movw[mm.group(1)][1]
        if t is not None and lo <= (t & ~1) < hi:
            yield a, "%s %s" % (op, args.split(" @")[0]), t


def main():
    if sys.argv[1] == "--make-dis":
        return make_dis(sys.argv[2])
    dis, lo = sys.argv[1], int(sys.argv[2], 16)
    hi = int(sys.argv[3], 16) if len(sys.argv) > 3 else lo + 1
    for a, ins, t in xrefs(dis, lo, hi):
        print("%08x  %-40s -> %08x" % (a, ins, t))


if __name__ == "__main__":
    main()
