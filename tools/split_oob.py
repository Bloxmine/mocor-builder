#!/usr/bin/env python3
"""Split a raw NAND dump with spare (2112-byte pages, from spd_dump read_flash 0xf0000001)
into the main area (2048 bytes per page) and the spare area (64 bytes per page).

usage: python3 -I tools/split_oob.py dump/nand_raw_oob.bin dump/nand_raw.bin dump/nand_raw.oob
"""
import sys

PAGE, OOB = 2048, 64


def main():
    src, main_out, oob_out = sys.argv[1:4]
    with open(src, "rb") as f, open(main_out, "wb") as fm, open(oob_out, "wb") as fo:
        n = 0
        while True:
            p = f.read(PAGE + OOB)
            if not p:
                break
            if len(p) != PAGE + OOB:
                sys.exit(f"truncated page {n}: {len(p)} bytes")
            fm.write(p[:PAGE])
            fo.write(p[PAGE:])
            n += 1
    print(f"{n} pages -> {main_out} ({n * PAGE} bytes) + {oob_out} ({n * OOB} bytes)")


if __name__ == "__main__":
    main()
