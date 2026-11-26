#!/usr/bin/env python3
"""Build the boot-menu payload: the NAND block(s) that the custom boot0 loads instead of boot1 when the
menu key is held at power-on (see tools/bootmenu/hook.S and boot0_custom.py --menu-key).

boot0 loads the blocks to 0x80100000 and jumps to 0x80100200 (ARM, MMU/caches off, DRAM initialised).

  --iram IMAGE   a boot-ROM style image (DHTB header + code, linked for IRAM 0x6200, entry 0x6400), such as
                 fpdoom's sdboot_t117.bin. A small relocator (bootmenu/reloc.S) copies it to 0x6200 and
                 starts it there, as the boot ROM would.
                 For sdboot_t117.bin the DRAM init call is skipped (boot0 already did it; running the LPDDR
                 bring-up twice could hang) unless --keep-sdram-init.
  --blink N      diagnostic: flash the LCD backlight N times before starting the IRAM image.
  --dram IMAGE   an image linked for 0x80100000 with a DHTB header, entry at +0x200 (like boot1). Used as is.

Output: raw NAND block files (2048 + 64 per page, static-partition spare with BCH), one per block, plus
payload.bin (the plain image).

usage: python3 -I tools/boot_payload.py (--iram IMAGE | --dram IMAGE) OUT_DIR [--block 605] [--max-blocks 32]
"""
import argparse, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import armasm, unlock_chain  # noqa: E402

BLOCK = 0x20000
FIRST, LAST = 605, 636          # end of MMIRes (blocks 445..636), unused by the stock resources and by themes
IRAM_MAX = 0x8000               # 0x6200..0xe200, below the boot ROM-style stack at 0x12000
# fpdoom sdboot_t117.bin (prebuilt_fix19): 'bl sdram_init; cbz r0, +0; b .' at file 0x878
SDBOOT_SDRAM = (0x878, bytes.fromhex("00f078fd00b1fee7"), bytes.fromhex("002000bf"))


def dhtb(body):
    hdr = bytearray(0x200)
    hdr[0:8] = b"DHTB\x01\x00\x00\x00"
    struct.pack_into("<I", hdr, 0x30, len(body))
    return bytes(hdr) + body


def iram_payload(img, keep_sdram=False, blink=0):
    if img[:4] != b"DHTB":
        raise SystemExit("IRAM image has no DHTB header")
    if len(img) > IRAM_MAX:
        raise SystemExit(f"IRAM image too big ({len(img):#x} > {IRAM_MAX:#x})")
    img = bytearray(img)
    notes = []
    off, orig, new = SDBOOT_SDRAM
    if not keep_sdram and img[off:off + len(orig)] == orig:
        img[off:off + len(new)] = new
        notes.append(f"sdboot: DRAM init call at {0x6200 + off:#x} skipped (boot0 already initialised DRAM)")
    img += b"\0" * (-len(img) % 4)
    code, syms = armasm.assemble(os.path.join(HERE, "bootmenu", "reloc.S"))
    if syms["length"] != 0x1fc or syms["blinks"] != 0x1f8 or len(code) != 0x200:
        raise SystemExit("reloc.S layout changed")
    code = bytearray(code)
    struct.pack_into("<II", code, 0x1f8, blink, len(img))
    if blink:
        notes.append(f"diagnostic: the backlight flashes {blink} times before the image starts")
    notes.append(f"relocator: {len(img):#x} bytes -> 0x6200, entry 0x6400")
    return dhtb(bytes(code) + bytes(img)), notes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--iram"); g.add_argument("--dram")
    ap.add_argument("out"); ap.add_argument("--block", type=int, default=FIRST)
    ap.add_argument("--max-blocks", type=int, default=LAST - FIRST + 1)
    ap.add_argument("--keep-sdram-init", action="store_true")
    ap.add_argument("--blink", type=int, default=0, help="diagnostic: flash the backlight N times first (--iram)")
    a = ap.parse_args()
    if a.iram:
        payload, notes = iram_payload(open(a.iram, "rb").read(), a.keep_sdram_init, a.blink)
    else:
        payload = open(a.dram, "rb").read()
        if payload[:4] != b"DHTB":
            raise SystemExit("DRAM image has no DHTB header")
        notes = ["DRAM image used as is (entry 0x80100200)"]
    n = -(-len(payload) // BLOCK)
    if a.block < FIRST or a.block + n - 1 > LAST or n > a.max_blocks:
        raise SystemExit(f"payload needs {n} block(s) from {a.block}: outside {FIRST}..{LAST}")
    os.makedirs(a.out, exist_ok=True)
    open(os.path.join(a.out, "payload.bin"), "wb").write(payload)
    padded = payload + b"\xff" * (n * BLOCK - len(payload))
    files = []
    for i in range(n):
        fn = os.path.join(a.out, f"payload_block{a.block + i}.bin")
        open(fn, "wb").write(unlock_chain.pages(padded[i * BLOCK:(i + 1) * BLOCK]))
        files.append(fn)
    for s in notes:
        print(s)
    print(f"payload {len(payload):#x} bytes -> {n} block(s) {a.block}..{a.block + n - 1}: " + ", ".join(files))
    print(f"boot0 must be built with --menu-block {a.block} --menu-count {n}")


if __name__ == "__main__":
    main()
