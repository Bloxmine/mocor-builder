#!/usr/bin/env python3
"""Spare-area (OOB) generator/checker for the Nokia 235 4G SPI-NAND (UMS9117 NAND controller).

Layout per 2048-byte page: 2 sectors of 1024 bytes, each with 32 spare bytes:
  [0]      0xff (bad-block marker)
  [1:4]    tag: d4 40 ff for static partitions (boot1, kernel, MMI app, MMIRes)
  [4:25]   BCH parity: GF(2^14), primitive poly 0x6111 (x^14+x^13+x^8+x^4+1), t=12, 168 bits.
           Input = the 1024 data bytes in reverse order, MSB-first; parity stored MSB-first.
           The parity covers the 1024 data bytes only, for static and FTL sectors alike
           (checked on all 4469 FTL sectors of the dump, 2026-11-26).
  FTL (VSM) sectors: [1:3] = 16-bit check over the ext bytes (linear, see research/vsm_linear.py),
           ext = [3],[25],[26],[27] = SN (7 bits) | slot (11 bits) << 7 | vBlk (13 bits) << 18 | 1 << 31.
  [25:32]  0xff
Found by tools/bch_find.py and checked against all 78,305 programmed sectors of the dump (0 mismatches).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bch_find import generator, rem  # noqa: E402

G = generator(0x6111)
STATIC_TAG = bytes.fromhex("d440ff")


def parity(sector: bytes) -> bytes:
    assert len(sector) == 1024
    return rem(int.from_bytes(sector[::-1], "big") << 168, G, 168).to_bytes(21, "big")


def spare_for_page(page: bytes, tag: bytes = STATIC_TAG) -> bytes:
    assert len(page) == 2048
    out = b""
    for s in range(2):
        out += b"\xff" + tag + parity(page[s * 1024:(s + 1) * 1024]) + b"\xff" * 7
    return out


def main():
    """Self-test: regenerate the spare of every page in a range and compare with the dump."""
    main_, oob = open(sys.argv[1], "rb").read(), open(sys.argv[2], "rb").read()
    start, end = int(sys.argv[3], 0), int(sys.argv[4], 0)
    bad = 0
    for p in range(start // 2048, end // 2048):
        if spare_for_page(main_[p * 2048:(p + 1) * 2048]) != oob[p * 64:(p + 1) * 64]:
            bad += 1
    print(f"pages {start:#x}-{end:#x}: {(end - start) // 2048} checked, {bad} differ")


if __name__ == "__main__":
    main()
