#!/usr/bin/env python3
"""Resolve LDR-literal loads in a MOCOR image, to recover the constants the code really loads.

Scanning an image's 32-bit words for "peripheral addresses" does not work: ARM and Thumb instruction
encodings swamp the MMIO range (0x28010000 alone appears 24,219 times in the kernel, as `cmp` with
cond=CS, not as an address). This resolves the PC-relative literal pools instead, which gives the
actual loaded values.

Virtual addresses: vaddr = file_offset + BASE_KERNEL. That base comes from the one known patch site
(file 0x1391cc <-> 0x80b3efcc, see tools/unlock_chain.py) and is confirmed statistically: 21.7% of the
kernel's NUL-terminated strings have an absolute pointer to them somewhere in the image under this
base, against 1.5% for a base 4 KiB either side. Run with --check-base to reproduce that.

usage:
  python3 -I research/litpool.py IMAGE --mmio                  peripheral addresses the code loads
  python3 -I research/litpool.py IMAGE --anchor REGEX          find code for source files matching REGEX
  python3 -I research/litpool.py IMAGE --window LO HI           constants loaded in a file-offset range
  python3 -I research/litpool.py IMAGE --check-base             validate the load base
"""
import argparse, collections, re, struct, sys

BASE_KERNEL = 0x80a05e00	# extracted/partitions/10_ps_kernel.bin
MMIO_LO, MMIO_HI = 0x20000000, 0x80000000


def load(path):
    d = open(path, "rb").read()
    n = len(d) // 4
    return d, struct.unpack("<%dI" % n, d[:n * 4])


def arm_literals(d, w):
    """(file_offset, constant) for every ARM `LDR Rt, [PC, #imm]`.
    Encoding: cond 010 P U 0 W 1 Rn=1111 Rt imm12, with P=1, W=0, B=0, L=1."""
    out = []
    for i, v in enumerate(w):
        if (v >> 28) == 0xF or (v >> 25) & 7 != 2:
            continue
        if (v >> 22) & 1 or not (v >> 20) & 1 or (v >> 16) & 0xF != 0xF:
            continue
        if not (v >> 24) & 1 or (v >> 21) & 1:
            continue
        off, imm = i * 4, v & 0xFFF
        tgt = off + 8 + (imm if (v >> 23) & 1 else -imm)
        if 0 <= tgt and tgt + 4 <= len(d) and not tgt & 3:
            out.append((off, struct.unpack_from("<I", d, tgt)[0]))
    return out


def thumb_literals(d):
    """(file_offset, constant) for Thumb `LDR Rt, [PC, #imm]`: T1 0x48xx, T2 F8DF/F85F.
    Thumb is 2-byte aligned and code cannot be told from data without following flow, so callers must
    filter the constants (MMIO range, valid pointer) to drop false positives."""
    out, n = [], len(d)
    for off in range(0, n - 4, 2):
        h = struct.unpack_from("<H", d, off)[0]
        if (h & 0xF800) == 0x4800:
            tgt = ((off + 4) & ~3) + (h & 0xFF) * 4
        elif h in (0xF8DF, 0xF85F):
            imm = struct.unpack_from("<H", d, off + 2)[0] & 0xFFF
            tgt = ((off + 4) & ~3) + (imm if h == 0xF8DF else -imm)
        else:
            continue
        if 0 <= tgt and tgt + 4 <= n and not tgt & 3:
            out.append((off, struct.unpack_from("<I", d, tgt)[0]))
    return out


def all_literals(d, w):
    return sorted(arm_literals(d, w) + thumb_literals(d))


def ascii_like(v):
    """True for a constant whose four bytes are all printable or NUL: string data, not an address."""
    return all(c == 0 or 0x20 <= c <= 0x7E for c in v.to_bytes(4, "little"))


def strings(d, minlen=6):
    """(file_offset, text) for NUL-terminated printable strings at a true start (after a NUL)."""
    for m in re.finditer(rb"(?<=\x00)[ -~]{%d,}\x00" % minlen, d):
        yield m.start(), m.group()[:-1].decode()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--base", type=lambda s: int(s, 0), default=BASE_KERNEL)
    ap.add_argument("--mmio", action="store_true", help="group loaded MMIO constants by 64K page")
    ap.add_argument("--anchor", metavar="REGEX", help="locate code referencing matching source-file strings")
    ap.add_argument("--window", nargs=2, metavar=("LO", "HI"), type=lambda s: int(s, 0),
                    help="list constants loaded by code in this file-offset range")
    ap.add_argument("--check-base", action="store_true", help="validate the load base")
    a = ap.parse_args()
    d, w = load(a.image)

    if a.check_base:
        words = set(w)
        strs = list(strings(d, 12))
        for off in (0, -0x1000, 0x1000, 0x200000):
            hit = sum(1 for o, _ in strs if o + a.base + off in words)
            print("base %#x%+#x: %d/%d strings have an absolute pointer (%.1f%%)"
                  % (a.base, off, hit, len(strs), 100 * hit / len(strs)))
        return

    lits = all_literals(d, w)
    print("# %d literal loads resolved (ARM + Thumb)" % len(lits), file=sys.stderr)

    if a.mmio:
        c = collections.Counter(v >> 16 for _, v in lits
                                if MMIO_LO <= v < MMIO_HI and not ascii_like(v))
        for p, k in c.most_common(40):
            print("  %#010x  x%d" % (p << 16, k))
    if a.anchor:
        rx = re.compile(a.anchor.encode(), re.I)
        names = {o + a.base: s for o, s in strings(d)
                 if re.fullmatch(r"[A-Za-z0-9_/]+\.c", s) and rx.search(s.encode())}
        sites = collections.defaultdict(list)
        for o, v in lits:
            if v in names:
                sites[names[v]].append(o)
        for s in sorted(sites, key=lambda s: min(sites[s])):
            print("  %-60s %3d sites, file %#08x..%#08x"
                  % (s[:60], len(sites[s]), min(sites[s]), max(sites[s])))
    if a.window:
        lo, hi = a.window
        c = collections.Counter(v for o, v in lits
                                if lo <= o < hi and MMIO_LO <= v < MMIO_HI and not ascii_like(v))
        for v, k in sorted(c.items()):
            print("  %#010x  x%d" % (v, k))


if __name__ == "__main__":
    main()
