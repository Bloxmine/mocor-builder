#!/usr/bin/env python3
"""Follow one concrete path through the codec driver and list the register writes it makes.

codecseq.py / codecstates.py read code linearly, so both sides of an `if (on)` appear. This follows
only the path that is taken for known arguments: cbz/cbnz, cmp + b<cond> and IT blocks are resolved
when the registers involved are known, calls into the codec span are entered (depth-limited), and the
write helpers are recorded with their resolved arguments. When a branch depends on an unknown value
(runtime state), the walk stops there and says so - it never guesses a side.

usage: python3 -I research/codecpath.py FUNC[=ARG0[,ARG1,...]] ...
   e.g. python3 -I research/codecpath.py 0x80a34472=1        # __sprd_codec2720_ap_en(1)
       python3 -I research/codecpath.py --machine OFF_S 0xc=1   # tick the state machine with a
                                                                # playback request (req+0x0c = 1)
Memory starts in its boot state (RO image, RW initializer, zero-init BSS) and the walk's own stores
are kept, so step counters and flags persist from tick to tick.
"""
import os, re, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool, codecmap, scatter  # noqa: E402
from codecseq import bl_sites, SETCLR, UPDATE, ADI_WRITE, DELAY, RW_BASE  # noqa: E402

ADI_READ = 0x80C82AE4
SET_STATE = 0x80A35410		# set_state(st)
SCHEDULE = 0x80A354E4		# re-arm the AUDTICK timer: run again in N ticks
HANDLERS = 0x814E02F8		# 15 Thumb function pointers, one per state
STACK = 0x8F000000		# a modelled stack (outside every real region)
REQ = 0x81B43CAC		# request struct (zero-init BSS): +0x0c playback, +0x2c record, +0x54 state
STATES = ["OFF_S", "PWR_S", "SLP_S", "COMM_ON_S", "ON_STOP_S", "AD_S", "LIN_REC_S", "DA_S", "DA_CLK_S",
          "DAC_LIN_S", "MIX_S", "HP_POP_S", "LOUT_HP_S", "MUTE_S", "CLOSE_WAIT_S"]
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
        0x40608C00: 0xA003, 0x40608C04: 0x2720, 0x40608C08: 0x4306, 0x40608C0C: 0,   # c08: cold, power bit off
        0x40608C10: 0x88C7, 0x40608C14: 0}
assert sum(1 for i in range(32) if _BANK700[i]) + sum(1 for v in _BANK800 if v) == 21	# as the phone counted
# Plain MMIO measured on hardware: the codec's AP-side block with the gate on (Audio gate probe) and AON
# APB register 0. AON registers have SET (+0x1000) and CLR (+0x2000) aliases - confirmed on hardware.
_AP = [0, 0, 0x780, 0x83F0, 0x100, 0x8, 0, 0x120, 0, 0, 0, 0x3, 0, 0x18, 0, 0]
MMIO = {**{0x40000000 + 4 * i: v for i, v in enumerate(_AP)}, 0x402E0000: 0xF411E500}
AON = 0x402E0000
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
    def __init__(self, img, base=None):
        """img: the kernel image (default) or, with base=0x88000000, the MMI app image. Only the kernel has
        the scatter table this tool understands, so for another image RW/BSS memory is simply unknown."""
        self.img = img
        d, w = litpool.load(img)
        self.d, self.B = d, base if base is not None else litpool.BASE_KERNEL
        self.lit = dict(litpool.all_literals(d, w))
        self.kernel = self.B == litpool.BASE_KERNEL
        if self.kernel:
            ld, ex, sz, _ = scatter.table(d)[0]
            self.rw, _ = scatter.decompress(d, ld - self.B, sz)
        else:
            self.rw = b""
        self.bl = dict(bl_sites(d, self.B))
        # function entries = targets of genuine BL (h2 & 0xD000 == 0xD000), not of B.W: an unconditional
        # branch to one of these is a tail call, any other is a jump inside the current function
        self.entries = set()
        for off in range(0, len(d) - 3, 2):
            h1, h2 = struct.unpack_from("<HH", d, off)
            if (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) == 0xD000:
                S = (h1 >> 10) & 1
                I1, I2 = 1 - (((h2 >> 13) & 1) ^ S), 1 - (((h2 >> 11) & 1) ^ S)
                imm = (S << 24) | (I1 << 23) | (I2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
                self.entries.add(off + 4 + (imm - (1 << 25) if S else imm) + self.B)
        self.td = tempfile.mkdtemp()
        self.cache = {}
        self.sim = dict(COLD)
        self.sim.update(MMIO)
        self.touched = []
        self.over = {}				# byte-granular memory written by the walked code
        self.zero = [(ex, ex + sz) for ld_, ex, sz, h in scatter.table(d) if h == scatter.H_ZERO] \
            if self.kernel else []
        self.next_state = None
        self.wait = None

    def mem(self, a):
        """Word at a: bytes the walk stored (self.over), else the kernel image (RO), the decompressed RW
        initializer, or 0 inside a zero-init (BSS) region - i.e. the state at boot."""
        base_word = None
        for base, buf in ((self.B, self.d), (RW_BASE, self.rw)):
            o = a - base
            if 0 <= o <= len(buf) - 4 and not o & 3:
                base_word = struct.unpack_from("<I", buf, o)[0]
                break
        if base_word is None and any(lo <= a < hi for lo, hi in self.zero):
            base_word = 0
        bs = [self.over.get(a + i, None) for i in range(4)]
        if base_word is None and None in bs:
            return None
        bw = base_word or 0
        return sum(((bs[i] if bs[i] is not None else (bw >> 8 * i) & 0xFF) << 8 * i) for i in range(4))

    def store(self, addr, val, n):
        for i in range(n):
            if val is None:
                self.over.pop(addr + i, None)
            else:
                self.over[addr + i] = (val >> 8 * i) & 0xFF

    def rows(self, va):
        key = va & ~0xFFF
        if key not in self.cache:
            rows = codecmap.disasm(self.img, key - self.B, 0x1400, self.td, self.B)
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

    def mmio_store(self, addr, val):
        """A plain MMIO store: simulate it (AON SET/CLR aliases included) and return a log line."""
        h = lambda v: "?" if v is None else "%#x" % v
        tgt, new = addr, val
        if AON + 0x1000 <= addr < AON + 0x3000:			# SET / CLR alias of an AON register
            tgt = addr - (0x1000 if addr < AON + 0x2000 else 0x2000)
            old = self.sim.get(tgt)
            new = None if old is None or val is None else (old | val if addr < AON + 0x2000 else old & ~val)
        if new is None:
            self.sim.pop(tgt, None)
        else:
            self.sim[tgt] = new
        if tgt not in self.touched:
            self.touched.append(tgt)
        kind = "SET-alias" if tgt != addr and addr < AON + 0x2000 else "CLR-alias" if tgt != addr else "MMIO"
        return "%-9s %#010x = %s%s" % (kind, addr, h(val), "  -> %#x" % new if new is not None and tgt != addr
                                       else ("  -> ?" if new is None else ""))

    def step(self, R, a, ins):
        """Apply one data instruction to the register file (unknown results are removed)."""
        m = re.match(r"(\S+)\s+(.*)", ins)
        if not m:
            return
        op, args = m.group(1), m.group(2)
        ops = [x.strip() for x in re.split(r",(?![^\[]*\])", args)]
        base = re.sub(r"(s|\.w|\.n)+$", "", op)
        if base in ("push", "pop"):
            regs = re.findall(r"r\d+|lr|pc", args)
            if "sp" in R:
                R["sp"] = R["sp"] + (4 * len(regs) if base == "pop" else -4 * len(regs))
            if base == "pop":
                for r in regs:
                    R.pop(r, None)
            return
        if base in ("stm", "stmia", "stmea"):			# stm rn(!), {regs}
            mm = re.match(r"(r\d+|sp)(!?),\s*\{([^}]*)\}", args)
            if mm and mm.group(1) in R:
                regs = [x.strip() for x in mm.group(3).split(",")]
                for k, r in enumerate(regs):
                    self.store(R[mm.group(1)] + 4 * k, R.get(r), 4)
                if mm.group(2):
                    R[mm.group(1)] += 4 * len(regs)
            return
        if base in ("ldm", "ldmia", "ldmfd"):
            mm = re.match(r"(r\d+|sp)(!?),\s*\{([^}]*)\}", args)
            regs = [x.strip() for x in mm.group(3).split(",")] if mm else []
            for k, r in enumerate(regs):
                v = self.mem(R[mm.group(1)] + 4 * k) if mm.group(1) in R else None
                if v is None:
                    R.pop(r, None)
                else:
                    R[r] = v
            if mm and mm.group(2) and mm.group(1) in R:
                R[mm.group(1)] += 4 * len(regs)
            return
        if base == "ldrd" and len(ops) == 3:
            mm = re.fullmatch(r"\[(r\d+|sp)(?:,\s*#(-?0x[0-9a-f]+|-?\d+))?\]", ops[2])
            for k, r in enumerate(ops[:2]):
                v = None
                if mm and mm.group(1) in R:
                    v = self.mem(R[mm.group(1)] + (int(mm.group(2), 0) if mm.group(2) else 0) + 4 * k)
                if v is None:
                    R.pop(r, None)
                else:
                    R[r] = v
            return
        if base in ("str", "strb", "strh", "strd"):
            mm = re.fullmatch(r"\[(r\d+|sp)(?:,\s*#(-?0x[0-9a-f]+|-?\d+))?\]", ops[-1]) if ops else None
            if mm and mm.group(1) in R:
                addr = R[mm.group(1)] + (int(mm.group(2), 0) if mm.group(2) else 0)
                if 0x40000000 <= addr < 0x80000000 and base == "str":	# MMIO
                    return self.mmio_store(addr, R.get(ops[0]))
                if base == "strd":
                    self.store(addr, R.get(ops[0]), 4)
                    self.store(addr + 4, R.get(ops[1]), 4)
                else:
                    self.store(addr, R.get(ops[0]), {"str": 4, "strh": 2, "strb": 1}[base])
            return
        if not ops or not re.fullmatch(r"r\d+|lr|r12|sp", ops[0]) or base in ("cmp", "cmn", "tst", "teq"):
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
            mi = re.fullmatch(r"\[(r\d+),\s*(r\d+)(?:,\s*lsl\s*#(\d+))?\]", ops[1])
            if mi and mi.group(1) in R and mi.group(2) in R:
                ops = [ops[0], "[%s, #%d]" % (mi.group(1), R[mi.group(2)] << int(mi.group(3) or 0))]
            mm = re.fullmatch(r"\[(r\d+|sp)(?:,\s*#(-?0x[0-9a-f]+|-?\d+))?\]", ops[1])
            if mm and mm.group(1) in R:
                addr = R[mm.group(1)] + (int(mm.group(2), 0) if mm.group(2) else 0)
                v = self.sim.get(addr & ~3) if 0x40000000 <= addr < 0x80000000 else self.mem(addr & ~3)
                if v is not None:
                    v >>= 8 * (addr & 3)
                    val = v & {"ldr": 0xFFFFFFFF, "ldrb": 0xFF, "ldrh": 0xFFFF}[base]
        elif base in ("ubfx", "sbfx") and len(ops) == 4:
            x = R.get(ops[1])
            lsb, wid = int(ops[2][1:], 0), int(ops[3][1:], 0)
            if x is not None:
                val = (x >> lsb) & ((1 << wid) - 1)
                if base == "sbfx" and val >> (wid - 1):
                    val = (val - (1 << wid)) & 0xFFFFFFFF
        elif base in ("add", "sub", "orr", "lsl", "lsr", "asr", "bic", "and", "eor", "uxth", "uxtb"):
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
                           "asr": (s32(x) >> y),
                           "bic": x & ~y, "and": x & y, "eor": x ^ y}[base] & 0xFFFFFFFF
        if val is None:
            R.pop(rd, None)
        else:
            R[rd] = val

    def run(self, fn, args, depth=4, out=None, indent="", sp=STACK):
        """Walk fn with known args; append (indent, text) records to out. Returns r0 if known."""
        out = [] if out is None else out
        R = {"r%d" % i: v for i, v in enumerate(args) if v is not None}
        R["sp"] = sp				# a callee sees the caller's sp: stack arguments live at [sp]
        flags = None				# (a, b) of the last compare, if both known
        it = []					# pending IT conditions: list of (cond, then?)
        a = fn
        for _ in range(3000):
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
                if t in self.entries and t != fn:	# tail call into another function
                    return self.call(t, R, depth, out, indent, tail=True)
                a = t					# jump inside this function: registers kept
                continue
            if op in ("bl", "blx"):
                t = self.bl.get(a)
                reg = R.get("r0")
                ret = self.call(t, R, depth, out, indent)
                for r in ("r0", "r1", "r2", "r3", "r12", "lr"):
                    R.pop(r, None)
                if t == ADI_READ and reg in self.sim:		# simulated register file
                    R["r0"] = self.sim[reg]
                elif ret is not None:				# a walked callee's return value
                    R["r0"] = ret
                a = nxt
                continue
            if op.startswith(("subs", "adds", "ands", "lsls", "movs")) and False:
                pass
            line = self.step(R, a, ins)
            if line:
                out.append((indent, line))
            if op in ("subs", "adds", "ands", "movs", "lsls", "lsrs", "asrs", "orrs", "bics", "eors",
                      "subs.w", "adds.w", "ands.w", "lsls.w", "lsrs.w", "orrs.w"):	# set N/Z from result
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
        elif t == SET_STATE:
            self.next_state = r0
            out.append((indent, "-> %s" % (STATES[r0] if r0 is not None and r0 < 15 else "state %s" % h(r0))))
        elif t == SCHEDULE:
            self.wait = r0
            out.append((indent, "wait %s ticks" % h(r0)))
        elif t in IGNORE or t == ADI_READ or t is None:
            pass
        elif SPAN[0] <= t < SPAN[1] and depth > 0:
            out.append((indent, "%#010x(%s, %s, %s)" % (t, h(r0), h(r1), h(r2))))
            return self.run(t, (r0, r1, r2, R.get("r3")), depth - 1, out, indent + "    ", R.get("sp", STACK))
        else:
            out.append((indent, "call %#010x(%s) - not followed" % (t, h(r0))))
        return None


def machine(w, start, req, ticks):
    """Tick the codec state machine: run the current state's handler, follow set_state()."""
    for off, v in req.items():
        w.store(REQ + off, v, 4)
    st = STATES.index(start)
    w.store(REQ + 0x54, st, 4)
    for n in range(ticks):
        fn = w.mem(HANDLERS + 4 * st) & ~1
        w.next_state, w.wait, out = None, None, []
        print("--- tick %d: %s (handler %#010x) ---" % (n, STATES[st], fn))
        w.run(fn, [None, None, None], 5, out)
        for ind, t in out:
            print("    " + ind + t)
        if any(t.startswith("??") for _, t in out):
            print("    (stopped: a branch depends on a value the walker doesn't know)")
            return
        if w.next_state is None:
            # The AUDTICK timer keeps firing, so a handler that only advanced its own step counter runs
            # again next tick. The machine has settled when a tick changes nothing at all.
            snap = (dict(w.over), dict(w.sim))
            if snap == getattr(w, "_snap", None):
                print("    (nothing changed this tick: settled in %s)" % STATES[st])
                return
            w._snap = snap
            continue
        w._snap = None
        st = w.next_state
        w.store(REQ + 0x54, st, 4)


def summary(w):
    if not w.touched:
        return
    print("\nresulting state (simulated from the state measured on hardware, codec powered):")
    for reg in sorted(w.touched):
        v, m = w.sim.get(reg), {**COLD, **MMIO}.get(reg)
        print("  %#010x  %-8s (measured %s)%s" % (reg, "?" if v is None else "%#06x" % v,
                                                  "?" if m is None else "%#06x" % m,
                                                  "" if v == m else "   changed"))


def main():
    w = Walker("extracted/partitions/10_ps_kernel.bin")
    if sys.argv[1:2] == ["--machine"]:
        start = sys.argv[2]
        req = {int(k, 0): int(v, 0) for k, v in (a.split("=") for a in sys.argv[3:])}
        machine(w, start, req, 40)
        summary(w)
        return
    for spec in sys.argv[1:]:
        fn, _, a = spec.partition("=")
        args = [int(x, 0) for x in a.split(",")] if a else []
        out = []
        print("=== %s ===" % spec)
        w.run(int(fn, 0), args + [None] * (3 - len(args)), 4, out)
        for ind, t in out:
            print("  " + ind + t)
    summary(w)


if __name__ == "__main__":
    main()
