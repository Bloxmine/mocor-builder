#!/usr/bin/env python3
"""Check a mocor recovery backup (MOCOR/NANDxxxx.BIN + .TXT from the SD card): size and CRC32, and optionally
compare it with your PC dump.

The .BIN has the same format as dump/nand_raw_oob.bin (raw pages, 2048 data + 64 spare), so it can be split
with tools/split_oob.py and used wherever the dump is used.

usage: python3 -I tools/check_backup.py NAND0001.BIN [--compare dump/nand_raw_oob.bin]
"""
import argparse, os, re, sys, zlib

PAGE = 2048 + 64
SIZE = 1024 * 64 * PAGE


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bin"); ap.add_argument("--compare")
    a = ap.parse_args()
    txt = os.path.splitext(a.bin)[0] + (".TXT" if a.bin.endswith(".BIN") else ".txt")
    want = None
    if os.path.exists(txt):
        m = re.search(r"crc32:\s*([0-9a-fA-F]{8})", open(txt, errors="replace").read())
        want = int(m.group(1), 16) if m else None
    size = os.path.getsize(a.bin)
    crc = 0
    with open(a.bin, "rb") as f:
        while chunk := f.read(1 << 20):
            crc = zlib.crc32(chunk, crc)
    ok = size == SIZE
    print(f"size  {size} ({'OK' if size == SIZE else f'expected {SIZE} - incomplete?'})")
    if want is None:
        print(f"crc32 {crc:08x} (no {os.path.basename(txt)} to compare with)")
    else:
        print(f"crc32 {crc:08x} ({'OK' if crc == want else f'MISMATCH, the phone wrote {want:08x}'})")
        ok = ok and crc == want
    if a.compare:
        diff = 0
        with open(a.bin, "rb") as f, open(a.compare, "rb") as g:
            for page in range(SIZE // PAGE):
                if f.read(PAGE) != g.read(PAGE):
                    if diff < 10:
                        print(f"  page {page} (block {page // 64}) differs")
                    diff += 1
        print(f"compared with {a.compare}: {diff} page(s) differ (expected: NV/FTL blocks 125-204 change in use,"
              " plus anything you flashed)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
