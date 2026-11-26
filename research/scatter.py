#!/usr/bin/env python3
"""Decode the MOCOR kernel's scatter-load region table and decompress its RW data.

The kernel (ARM toolchain, armlink) carries a Region$$Table of {load, exec, size, handler} records -
the same format as boot0's table at 0xd29c. In 10_ps_kernel.bin it sits at file 0xb7fc14..0xb7fcc4
(referenced from __scatterload at file 0x317dae / 0x317f26). Three handlers:

  0x81451d88  decompress   (armlink LZ77 variant, translated below from its Thumb-2 code)
  0x81451dec  copy
  0x81451e08  zero-init

Record 1 is the RW data: 0x31d04 bytes in the image at file 0xba9470 expand to 0x7edf8 bytes at RAM
0x81750000. Pointers held in RW data are invisible to literal-pool scans of the image until it is
decompressed - which is why some read-only tables look unreferenced.

usage:
  python3 -I research/scatter.py [IMAGE]                 print the region table, verify decompression
  python3 -I research/scatter.py [IMAGE] --dump-rw OUT   write the decompressed RW (runs at 0x81750000)
"""
import argparse, struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool  # noqa: E402

TABLE_FILE = 0xB7FC14
TABLE_END = 0xB7FCC4
H_DECOMPRESS, H_COPY, H_ZERO = 0x81451D88, 0x81451DEC, 0x81451E08
KIND = {H_DECOMPRESS: "decompress", H_COPY: "copy", H_ZERO: "zero"}


def decompress(src, pos, size):
    """Exact translation of the handler at 0x81451d88. Returns (output bytes, input bytes consumed).

    token = byte; lit = token & 3 (0 -> next byte); mlen = token >> 4 (0 -> next byte)
    copy lit-1 literal bytes; then if mlen: off = byte, and with (token & 0xc) == 0xc a second byte
    gives off += b << 8, else off += (token & 0xc) << 6; copy mlen+2 bytes from dst-off.
    """
    out = bytearray()
    start = pos
    tok = src[pos]; pos += 1
    while True:
        lit = tok & 3
        if lit == 0:
            lit = src[pos]; pos += 1
        mlen = tok >> 4
        if mlen == 0:
            mlen = src[pos]; pos += 1
        for _ in range(lit - 1):
            out.append(src[pos]); pos += 1
        if mlen:
            off = src[pos]; pos += 1
            hi = tok & 0xC
            if hi == 0xC:
                off += src[pos] << 8; pos += 1
            else:
                off += hi << 6
            p = len(out) - off
            for _ in range(mlen + 2):
                out.append(out[p]); p += 1
        if len(out) >= size:
            break
        tok = src[pos]; pos += 1
    return bytes(out), pos - start


def table(d):
    recs = []
    for o in range(TABLE_FILE, TABLE_END, 16):
        recs.append(struct.unpack_from("<4I", d, o))
    return recs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", nargs="?", default="extracted/partitions/10_ps_kernel.bin")
    ap.add_argument("--dump-rw", metavar="OUT")
    a = ap.parse_args()
    d = open(a.image, "rb").read()
    B = litpool.BASE_KERNEL
    recs = table(d)
    loads = sorted({r[0] for r in recs})
    for ld, ex, sz, h in recs:
        print("load %#010x (file %#08x)  exec %#010x..%#010x  size %#08x  %s"
              % (ld, ld - B, ex, ex + sz, sz, KIND.get(h, "?%#x" % h)))
    ld, ex, sz, h = recs[0]
    assert h == H_DECOMPRESS
    out, used = decompress(d, ld - B, sz)
    nxt = min(x for x in loads if x > ld)
    print("\nRW: %d bytes in -> %d bytes out (want %d); input ends at %#010x, next region at %#010x -> %s"
          % (used, len(out), sz, ld + used, nxt,
             "OK" if len(out) == sz and nxt - 4 <= ld + used <= nxt else "MISMATCH"))
    if a.dump_rw:
        open(a.dump_rw, "wb").write(out[:sz])
        print("wrote %s (load it at %#010x)" % (a.dump_rw, ex))


if __name__ == "__main__":
    main()
