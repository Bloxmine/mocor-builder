#!/usr/bin/env python3
"""Follow one concrete path through the codec driver and list the register writes it makes.

codecseq.py / codecstates.py read code linearly, so both sides of an `if (on)` appear. This follows
only the path that is taken for known arguments: cbz/cbnz, cmp + b<cond> and IT blocks are resolved
when the registers involved are known, calls into the codec span are entered (depth-limited), and the
write helpers are recorded with their resolved arguments. When a branch depends on an unknown value
(runtime state), the walk stops there and says so - it never guesses a side.

usage: python3 -I research/codecpath.py FUNC[=ARG0[,ARG1,...]] ...
   e.g. python3 -I research/codecpath.py 0x80a34472=1        # __sprd_codec2720_ap_en(1)
"""
import os, re, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool, codecmap, scatter  # noqa: E402
from codecseq import bl_sites, SETCLR, UPDATE, ADI_WRITE, DELAY, RW_BASE  # noqa: E402

ADI_READ = 0x80C82AE4
SPAN = (0x80A30000, 0x80A38000)
# Register state measured on hardware by mocor recovery (2026-11-27). The codec banks are gated by the
# codec power bit (0x40608c08 bit 0x10): with it off they read all 0 (Analog codec dump); with it on they
# read the values below (Codec power probe, 21 non-zero). PWR_S sets that bit before analog_power()
# runs, so read-change-writes in the power-up are simulated from the powered values.
_BANK700 = [0x2004, 0x842A, 0x1206, 0xE871, 0x4800, 0x0400, 0x0400, 0x0000,
            0x5240, 0x0000, 0x0000, 0x1244, 0x0000, 0xC815, 0x0020, 0x0025,
            0x0000, 0x0000, 0x0000, 0xFFFF, 0xF800, 0x00C0, 0x2860, 0x92A0,
            0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0204]
_BANK800 = [0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
            0x0013, 0x241A, 0x0000, 0x0000, 0x0002, 0x0000, 0x0000, 0x0000]
COLD = {**{0x40608700 + 4 * i: v for i, v in enumerate(_BANK700)},
        **{0x40608800 + 4 * i: v for i, v in enumerate(_BANK800)},
        0x40608C00: 0xA003, 0x40608C04: 0x2720, 0x40608C08: 0x4316, 0x40608C0C: 0,
        0x40608C10: 0x88C7, 0x40608C14: 0}
assert sum(1 for i in range(32) if _BANK700[i]) + sum(1 for v in _BANK800 if v) == 21	# as the phone counted
IGNORE = {0x8109AAB4, 0x8109D52A, 0x8109D654, 0x81094092, 0x81094042, 0x81098506}  # assert, log, locks
NUM = r"#(-?0x[0-9a-f]+|-?\d+)"
COND = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "hs": lambda a, b: a >= b,
        "cs": lambda a, b: a >= b, "lo": lambda a, b: a < b, "cc": lambda a, b: a < b,
        "hi": lambda a, b: a > b, "ls": lambda a, b: a <= b,
        "ge": lambda a, b: s32(a) >= s32(b), "lt": lambda a, b: s32(a) < s32(b),
        "gt": lambda a, b: s32(a) > s32(b), "le": lambda a, b: s32(a) <= s32(b),
        "mi": lambda a, b: s32((a - b) & 0xFFFFFFFF) < 0, "pl": lambda a, b: s32((a - b) & 0xFFFFFFFF) >= 0}


def s32(v):
    return v - (1 << 32) if v & 0x80000000 else v


class Walker:
    def __init__(self, img):
        self.img = img
        d, w = litpool.load(img)
        self.d, self.B = d, litpool.BASE_KERNEL
        self.lit = dict(litpool.all_literals(d, w))
        ld, ex, sz, _ = scatter.table(d)[0]
        self.rw, _ = scatter.decompress(d, ld - self.B, sz)
        self.bl = dict(bl_sites(d, self.B))
        self.td = tempfile.mkdtemp()
        self.cache = {}
        self.sim = dict(COLD)
        self.touched = []

    def mem(self, a):
        for base, buf in ((self.B, self.d), (RW_BASE, self.rw)):
            o = a - base
            if 0 <= o <= len(buf) - 4 and not o & 3:
                return struct.unpack_from("<I", buf, o)[0]
        return None

    def rows(self, va):
        key = va & ~0xFFF
        if key not in self.cache:
            rows = codecmap.disasm(self.img, key - self.B, 0x1400, self.td)
            self.cache[key] = {a: ins for a, ins in rows}
        return self.cache[key]

    def ins_at(self, a):
        return self.rows(a).get(a)

    def next_addr(self, a):
        r = self.rows(a)
        for k in range(2, 6, 2):
            if a + k in r:
                return a + k
        return self.rows(a + 0x10).get(a + 2) and a + 2

    def step(self, R, a, ins):
        """Apply one data instruction to the register file (unknown results are removed)."""
        m = re.match(r"(\S+)\s+(.*)", ins)
        if not m:
            return
        op, args = m.group(1), m.group(2)
        ops = [x.strip() for x in re.split(r",(?![^\[]*\])", args)]
        base = re.sub(r"(s|\.w|\.n)+$", "", op)
        if base == "pop":
            for r in re.findall(r"r\d+|lr", args):
                R.pop(r, None)
            return
        if not ops or not re.fullmatch(r"r\d+|lr|r12", ops[0]) or base in ("str", "strb", "strh", "cmp",
                                                                       "cmn", "tst", "teq", "push", "strd"):
            return
        rd, val = ops[0], None
        if base in ("mov", "movw") and len(ops) == 2:
            mm = re.fullmatch(NUM, ops[1])
            val = int(mm.group(1), 0) & 0xFFFFFFFF if mm else R.get(ops[1])
        elif base == "movt" and rd in R:
            mm = re.fullmatch(NUM, ops[1])
            val = (R[rd] & 0xFFFF) | (int(mm.group(1), 0) << 16) if mm else None
        elif base == "ldr" and "[pc" in args:
            val = self.lit.get(a - self.B)
        elif base in ("ldr", "ldrb", "ldrh") and len(ops) >= 2:
            mm = re.fullmatch(r"\[(r\d+)(?:,\s*#(-?0x[0-9a-f]+|-?\d+))?\]", ops[1])
            if mm and mm.group(1) in R:
                addr = R[mm.group(1)] + (int(mm.group(2), 0) if mm.group(2) else 0)
                v = self.mem(addr & ~3)
                if v is not None:
                    v >>= 8 * (addr & 3)
                    val = v & {"ldr": 0xFFFFFFFF, "ldrb": 0xFF, "ldrh": 0xFFFF}[base]
        elif base in ("add", "sub", "orr", "lsl", "lsr", "bic", "and", "eor", "uxth", "uxtb"):
            if base in ("uxth", "uxtb"):
                x = R.get(ops[1]) if len(ops) > 1 else None
                val = None if x is None else x & (0xFFFF if base == "uxth" else 0xFF)
            else:
                srcs = ops[1:] if len(ops) == 3 else [rd] + ops[1:]
                x = R.get(srcs[0])
                mm = re.fullmatch(NUM, srcs[1]) if len(srcs) > 1 else None
                y = int(mm.group(1), 0) if mm else R.get(srcs[1]) if len(srcs) > 1 else None
                if x is not None and y is not None:
                    val = {"add": x + y, "sub": x - y, "orr": x | y, "lsl": x << y, "lsr": x >> y,
                           "bic": x & ~y, "and": x & y, "eor": x ^ y}[base] & 0xFFFFFFFF
        if val is None:
            R.pop(rd, None)
        else:
            R[rd] = val

    def run(self, fn, args, depth=4, out=None, indent=""):
        """Walk fn with known args; append (indent, text) records to out. Returns r0 if known."""
        out = [] if out is None else out
        R = {"r%d" % i: v for i, v in enumerate(args) if v is not None}
        flags = None				# (a, b) of the last compare, if both known
        it = []					# pending IT conditions: list of (cond, then?)
        a = fn
        for _ in range(400):
            ins = self.ins_at(a)
            if ins is None:
                out.append((indent, "?? no instruction at %#x" % a))
                return None
            cond_ok = True
            if it:
                c, then = it.pop(0)
                if flags is None:
                    out.append((indent, "?? IT on unknown flags at %#x - stopped" % a))
                    return None
                cond_ok = COND[c](*flags) == then
            nxt = self.next_addr(a)
            m = re.match(r"(\S+)\s*(.*)", ins)
            op, rest = m.group(1), m.group(2)
            if not cond_ok:
                a = nxt
                continue
            if re.fullmatch(r"it[te]{0,3}", op):
                c = rest.strip()
                inv = {"eq": "ne", "ne": "eq", "hs": "lo", "lo": "hs", "hi": "ls", "ls": "hi", "ge": "lt",
                       "lt": "ge", "gt": "le", "le": "gt", "mi": "pl", "pl": "mi", "cs": "cc", "cc": "cs"}
                it = [(c, True)] + [(c, ch == "t") for ch in op[2:]]
                it = [(cc, t) for cc, t in it]
                a = nxt
                continue
            if op in ("bx",) and rest.startswith("lr") or (op.startswith("pop") and "pc" in rest):
                return R.get("r0")
            if op in ("cmp", "cmp.w", "cmn"):
                ops = [x.strip() for x in rest.split(",")]
                x = R.get(ops[0])
                mm = re.fullmatch(NUM, ops[1])
                y = int(mm.group(1), 0) & 0xFFFFFFFF if mm else R.get(ops[1])
                flags = (x, y) if x is not None and y is not None else None
                a = nxt
                continue
            if op in ("cbz", "cbnz"):
                r, t = [x.strip() for x in rest.split(",")]
                if r not in R:
                    out.append((indent, "?? %s %s on unknown value at %#x - stopped" % (op, r, a)))
                    return None
                take = (R[r] == 0) == (op == "cbz")
                a = int(re.search(r"0x[0-9a-f]+", t).group(0), 16) if take else nxt
                continue
            mb = re.fullmatch(r"b(eq|ne|hs|cs|lo|cc|hi|ls|ge|lt|gt|le|mi|pl)?(\.w)?", op)
            if mb and op not in ("bl", "blx"):
                t = int(re.search(r"0x[0-9a-f]+", rest).group(0), 16)
                cnd = mb.group(1)
                if cnd:
                    if flags is None:
                        out.append((indent, "?? b%s on unknown flags at %#x - stopped" % (cnd, a)))
                        return None
                    a = t if COND[cnd](*flags) else nxt
                    continue
                if fn <= t <= a + 0x80 and t != fn:	# local jump
                    a = t
                    continue
                return self.call(t, R, depth, out, indent, tail=True)	# tail call
            if op in ("bl", "blx"):
                t = self.bl.get(a)
                reg = R.get("r0")
                self.call(t, R, depth, out, indent)
                for r in ("r0", "r1", "r2", "r3", "r12", "lr"):
                    R.pop(r, None)
                if t == ADI_READ and reg in self.sim:		# simulated register file
                    R["r0"] = self.sim[reg]
                a = nxt
                continue
            if op.startswith(("subs", "adds", "ands", "lsls", "movs")) and False:
                pass
            self.step(R, a, ins)
            if op in ("subs", "adds", "ands") :		# flag-setting arithmetic vs 0
                d0 = rest.split(",")[0].strip()
                flags = (R[d0], 0) if d0 in R else None
            a = nxt
        out.append((indent, "?? step limit in %#x" % fn))
        return None

    def call(self, t, R, depth, out, indent, tail=False):
        h = lambda v: "?" if v is None else "%#x" % v
        r0, r1, r2 = R.get("r0"), R.get("r1"), R.get("r2")
        def apply(reg, new):
            if reg is None:
                return ""
            if new is None:
                self.sim.pop(reg, None)
                return "  -> ?"
            self.sim[reg] = new & 0xFFFF if 0x40600000 <= reg < 0x40610000 else new
            if reg not in self.touched:
                self.touched.append(reg)
            return "  -> %#06x" % self.sim[reg]
        old = self.sim.get(r1 if t == SETCLR else r0)
        if t == SETCLR:
            new = None if old is None or r0 not in (0, 1) or r2 is None else (old | r2 if r0 else old & ~r2)
            out.append((indent, "%s %s bits %s%s" % ({1: "SET  ", 0: "CLEAR"}.get(r0, "SET? "), h(r1), h(r2),
                                                      apply(r1, new))))
        elif t == UPDATE:
            new = None if None in (old, r1, r2) else (old & ~r2) | (r1 & r2)
            out.append((indent, "UPD   %s = %s mask %s%s" % (h(r0), h(r1), h(r2), apply(r0, new))))
        elif t == ADI_WRITE:
            out.append((indent, "WRITE %s = %s%s" % (h(r0), h(r1), apply(r0, r1))))
        elif t == DELAY:
            out.append((indent, "sleep(%s)" % h(r0)))
        elif t in IGNORE or t == ADI_READ or t is None:
            pass
        elif SPAN[0] <= t < SPAN[1] and depth > 0:
            out.append((indent, "%#010x(%s, %s, %s)" % (t, h(r0), h(r1), h(r2))))
            return self.run(t, (r0, r1, r2), depth - 1, out, indent + "    ")
        else:
            out.append((indent, "call %#010x(%s) - not followed" % (t, h(r0))))
        return None


def main():
    w = Walker("extracted/partitions/10_ps_kernel.bin")
    for spec in sys.argv[1:]:
        fn, _, a = spec.partition("=")
        args = [int(x, 0) for x in a.split(",")] if a else []
        out = []
        print("=== %s ===" % spec)
        w.run(int(fn, 0), args + [None] * (3 - len(args)), 4, out)
        for ind, t in out:
            print("  " + ind + t)
    if w.touched:
        print("\nresulting state (simulated from the state measured on hardware, codec powered):")
        for reg in sorted(w.touched):
            print("  %#010x  %#06x   (powered default %#06x)" % (reg, w.sim.get(reg, -1), COLD.get(reg, -1)))


if __name__ == "__main__":
    main()
