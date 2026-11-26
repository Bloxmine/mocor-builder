#!/usr/bin/env python3
"""Turn the SC2720 codec's 15 state handlers into concrete register writes.

The state machine in sprd_codec_state_v0.c dispatches through a table of 15 Thumb function pointers
at 0x814e02f8 (image), in the same order as the 15 state names at 0x8178850c (RW). For each handler,
every call is listed in address order with its arguments resolved as far as static evaluation allows,
and calls to small field setters are followed one level down to the register write they make
(setclr / update / ADI_write / sleep, see research/codecseq.py).

Limits: a handler's conditional branches are not resolved, so the list is every call in address
order - a superset of any one path. '?' is a value that depends on runtime state.

usage: python3 -I research/codecstates.py [IMAGE] [STATE ...]
"""
import bisect, os, re, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool, codecmap, scatter  # noqa: E402
from codecseq import evaluate, bl_sites, SETCLR, UPDATE, ADI_WRITE, DELAY, RW_BASE  # noqa: E402

TABLE = 0x814E02F8
SET_STATE = 0x80A35410		# set_state(st): asserts st<MAX_S, logs "[AUDTICK] set st=%s %d"
SPAN_LO, SPAN_HI = 0x80A30000, 0x80A38000
NAMES = ["OFF_S", "PWR_S", "SLP_S", "COMM_ON_S", "ON_STOP_S", "AD_S", "LIN_REC_S", "DA_S", "DA_CLK_S",
         "DAC_LIN_S", "MIX_S", "HP_POP_S", "LOUT_HP_S", "MUTE_S", "CLOSE_WAIT_S"]
STRUCT_NAMES = 0x8178850C


def h(v):
    return "?" if v is None else "%#x" % v


def main():
    img = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].endswith("_S") else \
        "extracted/partitions/10_ps_kernel.bin"
    want = [a for a in sys.argv[1:] if a.endswith("_S")]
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

    # sanity: the names table in RW must be the 15 names, in order
    def cstr(va):
        for base, buf in ((B, d), (RW_BASE, rw)):
            o = va - base
            if 0 <= o < len(buf):
                return buf[o:buf.index(b"\0", o)].decode("latin1")
        return None
    for i, n in enumerate(NAMES):			# the pointer table is RW, the strings RO
        assert cstr(mem(STRUCT_NAMES + 4 * i)) == n, "state name table mismatch at %d" % i
    handlers = [mem(TABLE + 4 * i) & ~1 for i in range(15)]
    bls = dict(bl_sites(d, B))
    td = tempfile.mkdtemp()

    def rows_of(va, n):
        return codecmap.disasm(img, va - B, n, td)

    def body(va, limit=0x400):
        """Instructions of the function at va, up to its end. Small accessors end in a tail call
        (b.w helper) rather than bx lr, so an unconditional branch that leaves the function - backwards
        past its start, or far forwards - also ends it; otherwise the walk would run into the next
        function and attribute its writes to this one."""
        out = []
        for a, ins in rows_of(va, limit):
            out.append((a, ins))
            if a > va and (ins.startswith("bx\tlr") or re.match(r"pop(\.w)?\s+\{[^}]*pc", ins)):
                break
            m = re.match(r"b(\.w)?\s+(0x[0-9a-f]+)", ins)
            if m:
                t = int(m.group(2), 16)
                if t < va or t > a + 0x40:
                    break
        return out

    def window(rows, i):
        j = i
        while j > 0 and i - j < 16:
            t = rows[j - 1][1]
            if re.match(r"(b|bx|cb\w*|b\.w|b(eq|ne|hi|ls|pl|mi|ge|lt|gt|le|hs|lo|cs|cc))\b", t) \
                    or t.startswith("push") or (t.startswith("pop") and "pc" in t):
                break
            j -= 1
        return rows[j:i]

    def describe(tgt, r0, r1, r2):
        if tgt == SETCLR:
            return "%s %s bits %s" % ({1: "SET  ", 0: "CLEAR"}.get(r0, "SET? "), h(r1), h(r2))
        if tgt == UPDATE:
            return "UPD   %s = %s mask %s" % (h(r0), h(r1), h(r2))
        if tgt == ADI_WRITE:
            return "WRITE %s = %s" % (h(r0), h(r1))
        if tgt == DELAY:
            return "sleep(%s)" % h(r0)
        return None

    SKIP = {0x80A366F6, 0x8109AAB4, 0x8109D52A, 0x8109D654, 0x81094092, 0x81094042, 0x81098506,
            SET_STATE, 0x80A354B6, 0x80A355E0}		# compares, asserts, logging, locks, state code
    seen_cache = {}

    def follow(tgt, args, depth=2):
        """Register writes and sleeps a callee makes with these arguments, recursing `depth` levels.
        Arguments are propagated only into the callee's first straight-line block."""
        key = (tgt, tuple(args), depth)
        if key in seen_cache:
            return seen_cache[key]
        seen_cache[key] = []
        rows = body(tgt, 0x100)
        out = []
        init = {"r%d" % k: v for k, v in enumerate(args) if v is not None}
        straight = True
        for i, (a, ins) in enumerate(rows):
            if re.match(r"(b(eq|ne|hi|ls|pl|mi|ge|lt|gt|le|hs|lo)|cbn?z)\b", ins):
                straight = False
            t2 = bls.get(a)
            if t2 is None or t2 in SKIP:
                continue
            win = rows[:i] if straight else window(rows, i)
            r = evaluate(win, lit, B, mem, init if straight else None)
            dsc = describe(t2, *r[:3])
            if dsc:
                out.append(dsc)
            elif depth > 0 and SPAN_LO <= t2 < SPAN_HI:
                out += follow(t2, r[:3], depth - 1)
        seen_cache[key] = out
        return out

    for k, (name, va) in enumerate(zip(NAMES, handlers)):
        if want and name not in want:
            continue
        nxt = min([x for x in handlers if x > va] + [va + 0x300])
        rows = rows_of(va, nxt - va)
        print("=== %2d %-13s handler %#010x (%d bytes) ===" % (k, name, va, nxt - va))
        for i, (a, ins) in enumerate(rows):
            tgt = bls.get(a)
            if tgt is None:
                continue
            r0, r1, r2, _ = evaluate(window(rows, i), lit, B, mem)
            if tgt == SET_STATE:
                print("   @%#010x  -> %s" % (a, NAMES[r0] if r0 is not None and r0 < 15 else h(r0)))
                continue
            if tgt == 0x80A366F6:
                if r0 is not None and 0x81B43CAC <= r0 < 0x81B43DAC:
                    print("   @%#010x     if req[+%#x] == %s" % (a, r0 - 0x81B43CAC, h(r1)))
                continue
            if tgt in SKIP:
                continue
            dsc = describe(tgt, r0, r1, r2)
            if dsc:
                print("   @%#010x  %s" % (a, dsc))
                continue
            sub = follow(tgt, (r0, r1, r2)) if SPAN_LO <= tgt < SPAN_HI else []
            if sub:
                print("   @%#010x  %#010x(%s):" % (a, tgt, h(r0)))
                for x in sub:
                    print("                   %s" % x)
        print()


if __name__ == "__main__":
    main()
