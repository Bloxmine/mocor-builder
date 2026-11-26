#!/usr/bin/env python3
"""Parser for the Unisoc MOCOR 'sres0001' MMI resource container (Nokia 235 4G dump).

Layout (reverse engineered, see NOTES.md):
  sres+0x000  "sres0001", u32 0x10, u32 ver(0x10400), u32 tres_off(0x14c), u32 tres_size
  sres+0x11c  table of {char tag[4], u32 off, u32 size} relative to sres (logo, logo, lang, cscs)
  sres+0x14c  "tres0001", u32 0x10, u32 0, u32 size, u32 module_off[] (rel. to tres, 0-terminated)
              module 0 (offset 0x318) is the COMMON module (shared images, sounds, strings, colours)
  module:     8 x {u32 off, u32 count, u32 size} (rel. to module), then per-type data
"""
import struct, sys, collections

SRES_NAND_OFF = 0x37a0000


def u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


class Sres:
    def __init__(self, d, base=SRES_NAND_OFF):
        self.d, self.S = d, base
        assert d[base:base + 8] == b"sres0001", "no sres0001 magic"
        self.T = base + u32(d, base + 0x10)
        assert d[self.T:self.T + 8] == b"tres0001"
        self.tres_size = u32(d, self.T + 0x10)
        # extra tagged blobs before tres
        self.blobs = []
        o = base + 0x11c
        while o < self.T:
            tag = d[o:o + 4]
            if tag.strip(b"\0"):
                self.blobs.append((tag.decode("latin1"), base + u32(d, o + 4), u32(d, o + 8)))
            o += 12
        # module offsets run until the first zero
        self.modules = []
        o = self.T + 0x14
        while True:
            v = u32(d, o)
            if v == 0:
                break
            self.modules.append(self.T + v)
            o += 4

    def types(self, m):
        return [struct.unpack_from("<3I", self.d, m + 12 * t) for t in range(8)]


def main():
    d = open(sys.argv[1], "rb").read()
    r = Sres(d)
    print(f"tres @ {r.T:#x}, size {r.tres_size:#x}, {len(r.modules)} modules")
    for tag, off, size in r.blobs:
        print(f"  blob {tag!r} @ {off:#x} size {size:#x}")
    tot = collections.Counter()
    for i, m in enumerate(r.modules):
        ts = r.types(m)
        if not any(c for _, c, _ in ts):
            continue
        desc = " ".join(f"t{t}:{c}/{s:#x}" for t, (o, c, s) in enumerate(ts) if c)
        print(f"mod {i:2d} @ {m:#x}: {desc}")
        for t, (o, c, s) in enumerate(ts):
            tot[t] += c
    print("totals per type:", dict(tot))


if __name__ == "__main__":
    main()
