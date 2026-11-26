#!/usr/bin/env python3
"""Recover the SC2720 codec driver's register writes, call site by call site.

sprd_codec_state_v0.c writes registers through two helpers (both read-modify-write, both through
adi_phy.c's ADI_read 0x80c82ae4 / ADI_write 0x80c82b10 for the analog bank):

  0x80a327dc  setclr(set, reg, bits)       set ? reg |= bits : reg &= ~bits
  0x80a32806  update(reg, val, mask)       reg = (reg & ~mask) | (val & mask)
              (reg - 0x40608700 <= 0xff -> analog bank over ADI, else a plain MMIO write)

For every call, the arguments are recovered by evaluating the straight-line instructions before it
(mov/movw/movt, literal loads, add/orr/lsl, register moves; a call clobbers r0-r3). A value that cannot
be resolved statically - an argument passed in by the caller, or one that depends on a branch - is
shown as '?'. Results are grouped by enclosing function (approximated by BL targets).

usage: python3 -I research/codecseq.py [extracted/partitions/10_ps_kernel.bin]
"""
import bisect, collections, os, re, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool, codecmap, scatter  # noqa: E402

RW_BASE = 0x81750000

SETCLR, UPDATE = 0x80A327DC, 0x80A32806
DELAY = 0x81096D2E			# threadx_os.c: OS sleep (SCI_Sleep-style), units likely ms
ADI_READ, ADI_WRITE = 0x80C82AE4, 0x80C82B10
SPAN = (0x80A30000, 0x80A38000)
NUM = r"#(-?0x[0-9a-f]+|-?\d+)"
NOWRITE = ("str", "cmp", "cmn", "tst", "teq", "push", "b", "it", "bl", "bx", "cb", "nop", "dsb", "dmb")


def bl_sites(d, B):
    """(site vaddr, target vaddr) for every Thumb-2 BL / B.W-to-function."""
    out = []
    for off in range(0, len(d) - 3, 2):
        h1, h2 = struct.unpack_from("<HH", d, off)
        if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) not in (0xD000, 0x9000):
            continue
        S = (h1 >> 10) & 1
        I1, I2 = 1 - (((h2 >> 13) & 1) ^ S), 1 - (((h2 >> 11) & 1) ^ S)
        imm = (S << 24) | (I1 << 23) | (I2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if S:
            imm -= 1 << 25
        out.append((off + B, off + 4 + imm + B))
    return out


def evaluate(rows, lit, B, mem, init=None):
    """Forward constant propagation over a straight-line window; returns r0..r3.
    `init` seeds registers that are set once at function entry; `mem(addr)` reads the static image
    (RO from the kernel image, RW from its decompressed initializer)."""
    R = dict(init or {})
    for a, ins in rows:
        m = re.match(r"(\S+)\s+(.*)", ins)
        if not m:
            continue
        op, args = m.group(1), m.group(2)
        ops = [x.strip() for x in re.split(r",(?![^\[]*\])", args)]
        base = re.sub(r"(s|\.w|\.n)+$", "", op)
        if base in ("bl", "blx"):
            for r in ("r0", "r1", "r2", "r3", "r12", "lr"):
                R.pop(r, None)
            continue
        if base == "pop":				# epilogue before a tail call: popped regs change
            for r in re.findall(r"r\d+|lr", args):
                R.pop(r, None)
            continue
        if not ops or not re.fullmatch(r"r\d+|lr|r12", ops[0]) or op.startswith(NOWRITE):
            continue
        rd = ops[0]
        val = None
        if base in ("mov", "movw") and len(ops) == 2:
            mm = re.fullmatch(NUM, ops[1])
            val = int(mm.group(1), 0) & 0xFFFFFFFF if mm else R.get(ops[1])
        elif base == "movt" and rd in R:
            mm = re.fullmatch(NUM, ops[1])
            val = (R[rd] & 0xFFFF) | (int(mm.group(1), 0) << 16) if mm else None
        elif base == "ldr" and "[pc" in args:
            val = lit.get(a - B)
        elif base == "ldr" and len(ops) >= 2:
            mm = re.fullmatch(r"\[(r\d+)(?:,\s*#(-?0x[0-9a-f]+|-?\d+))?\]", ops[1])
            if mm and mm.group(1) in R:
                val = mem(R[mm.group(1)] + (int(mm.group(2), 0) if mm.group(2) else 0))
        elif base in ("add", "sub", "orr", "lsl", "bic", "and", "eor"):
            srcs = ops[1:] if len(ops) == 3 else [rd] + ops[1:]
            x = R.get(srcs[0])
            mm = re.fullmatch(NUM, srcs[1]) if len(srcs) > 1 else None
            y = int(mm.group(1), 0) if mm else R.get(srcs[1]) if len(srcs) > 1 else None
            if x is not None and y is not None:
                val = {"add": x + y, "sub": x - y, "orr": x | y, "lsl": x << y, "bic": x & ~y,
                       "and": x & y, "eor": x ^ y}[base] & 0xFFFFFFFF
        if val is None:
            R.pop(rd, None)
        else:
            R[rd] = val
    return [R.get("r%d" % i) for i in range(4)]


def invariants(fn, rows, idx, lit, B, mem):
    """Registers assigned exactly once in the function, by a literal or mov immediate, before any
    call: those hold the same value at every later call site (e.g. the codec state struct pointer)."""
    if fn not in idx:
        return {}
    count, val = collections.Counter(), {}
    for a, ins in rows[idx[fn]:idx[fn] + 200]:
        if a > fn and ins.startswith("push"):
            break
        m = re.match(r"(ldr|movw?|mov\.w)\s+(r\d+),\s*(\[pc.*|#.*)$", ins)
        if m:
            count[m.group(2)] += 1
            v = lit.get(a - B) if m.group(1) == "ldr" else int(m.group(3)[1:], 0)
            val[m.group(2)] = v
        else:
            m = re.match(r"\S+\s+(r\d+),", ins)
            if m and not ins.startswith(("str", "cmp", "tst", "cmn")):
                count[m.group(1)] += 1
    return {r: v for r, v in val.items() if count[r] == 1 and v is not None and r not in ("r0", "r1", "r2", "r3")}


def main():
    img = sys.argv[1] if len(sys.argv) > 1 else "extracted/partitions/10_ps_kernel.bin"
    d, w = litpool.load(img)
    B = litpool.BASE_KERNEL
    lit = dict(litpool.all_literals(d, w))
    ld, ex, sz, _ = scatter.table(d)[0]
    rw, _ = scatter.decompress(d, ld - B, sz)

    def mem(a):
        for base, buf in ((B, d), (RW_BASE, rw)):
            o = a - base
            if 0 <= o <= len(buf) - 4 and not o & 3:
                return struct.unpack_from("<I", buf, o)[0]
        return None
    bls = bl_sites(d, B)
    entries = sorted({t for _, t in bls})
    with tempfile.TemporaryDirectory() as td:
        rows = codecmap.disasm(img, SPAN[0] - B, SPAN[1] - SPAN[0], td)
    idx = {a: i for i, (a, _) in enumerate(rows)}
    calls = collections.defaultdict(list)
    for site, tgt in bls:
        if tgt not in (SETCLR, UPDATE, ADI_WRITE, DELAY) or not SPAN[0] <= site < SPAN[1] or site not in idx:
            continue
        i = idx[site]
        fn = entries[bisect.bisect_right(entries, site) - 1]
        init = invariants(fn, rows, idx, lit, B, mem)
        j = i
        while j > 0 and i - j < 16:			# back to the start of this straight line
            t = rows[j - 1][1]
            if re.match(r"(b|bx|cb|b\.w|beq|bne|bhi|bls|bpl|bmi|bge|blt|bgt|ble|bhs|blo)\b", t) \
                    or t.startswith("push") or (t.startswith("pop") and "pc" in t):
                break
            j -= 1
        r0, r1, r2, _ = evaluate(rows[j:i], lit, B, mem, init)
        h = lambda v: "?" if v is None else "%#x" % v
        if tgt == SETCLR:
            desc = "%s %s bits %s" % ({1: "SET  ", 0: "CLEAR"}.get(r0, "SET? "), h(r1), h(r2))
        elif tgt == UPDATE:
            desc = "UPD   %s = %s mask %s" % (h(r0), h(r1), h(r2))
        elif tgt == DELAY:
            desc = "sleep(%s)" % h(r0)
        else:
            desc = "WRITE %s = %s" % (h(r0), h(r1))
        calls[fn].append((site, desc))
    known = sum(1 for v in calls.values() for _, s in v if "?" not in s)
    total = sum(len(v) for v in calls.values())
    print("%d register-write calls in %d functions; %d fully resolved\n" % (total, len(calls), known))
    for fn in sorted(calls):
        print("fn %#010x" % fn)
        for site, desc in calls[fn]:
            print("   @%#010x  %s" % (site, desc))


if __name__ == "__main__":
    main()
