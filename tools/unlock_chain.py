#!/usr/bin/env python3
"""Build the NAND blocks that open the boot chain of the Nokia 235 4G (TA-1614) for unsigned code.

  boot0  (blocks 0 and 1)  HMD's boot0 code, boot1 check skipped, re-signed as a type-0 cert with YOUR key
                           (the boot ROM accepts any key for type 0 - see tools/boot0_custom.py)
  boot1  (block 2)         kernel check skipped     (0x8010249a: cbz r0 -> b)
  kernel (block 214)       MMI-app check skipped    (0x80b3efcc: cbz r0 -> b)
After this, boot1, the kernel and the MMI app can be modified freely (they are no longer verified).

Every patch checks the original bytes first; output = raw NAND blocks (2048 + 64 per page, BCH spare)
plus the original blocks from the dump, for the undo.

usage: python3 -I tools/unlock_chain.py dump/nand_raw.bin keys/boot0_rsa2048.pem OUT_DIR [--stage boot0|boot1|kernel ...]
       [--menu-key 7 --menu-block 605 --menu-count 1]     (boot0 with the boot-menu hook)
"""
import argparse, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import boot0_custom, nand_ecc  # noqa: E402

BLOCK = 0x20000
PARTS = {   # name: (NAND offset, [(file offset, original, new, description)])
    "boot1": (0x40000, [(0x249a, bytes.fromhex("d0b1"), bytes.fromhex("1ae0"),
                         "boot1 0x8010249a: skip 'verify kernel' (cbz r0 -> b)")]),
    "kernel": (0x19a0000, [(0x1391cc, bytes.fromhex("50b1"), bytes.fromhex("0ae0"),
                            "kernel 0x80b3efcc: skip 'verify user img' (cbz r0 -> b)")]),
}


def pages(block_data):
    out = bytearray()
    for p in range(0, BLOCK, 2048):
        pg = block_data[p:p + 2048]
        out += pg + nand_ecc.spare_for_page(pg)
    return bytes(out)


def boot0_pages(block_data):
    """boot0 blocks: the first 32 KiB (16 pages) are written with spare 'ff ff ff ff + BCH + ff*7' (no tag),
    the rest of the block stays erased. Checked against both stock boot0 copies."""
    out = bytearray()
    for p in range(0, BLOCK, 2048):
        pg = block_data[p:p + 2048]
        if p < 0x8000:
            out += pg + b"".join(b"\xff" * 4 + nand_ecc.parity(pg[s * 1024:(s + 1) * 1024]) + b"\xff" * 7 for s in range(2))
        else:
            out += b"\xff" * 2112
    return bytes(out)


def write_block(out_dir, name, blk, data, fmt=pages):
    fn = os.path.join(out_dir, f"{name}_block{blk}.bin")
    open(fn, "wb").write(fmt(data))
    return fn


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nand"); ap.add_argument("key"); ap.add_argument("out")
    ap.add_argument("--stage", action="append", choices=["boot0", "boot1", "kernel"])
    ap.add_argument("--menu-key", choices=sorted(boot0_custom.MENU_KEYS),
                    help="boot0 boot menu: with this key held at power-on, load the payload (tools/boot_payload.py)")
    ap.add_argument("--menu-block", type=int, default=605); ap.add_argument("--menu-count", type=int, default=1)
    a = ap.parse_args()
    stages = a.stage or ["boot0", "boot1", "kernel"]
    nand = open(a.nand, "rb").read()
    os.makedirs(a.out, exist_ok=True)
    plan = []
    if "boot0" in stages:
        from cryptography.hazmat.primitives import serialization
        key = serialization.load_pem_private_key(open(a.key, "rb").read(), password=None)
        stock = nand[:BLOCK]
        size = struct.unpack_from("<I", stock, 0x30)[0]
        total = 0x200 + size + 0x60 + 0x254          # stock image incl. its type-1 cert
        menu = (boot0_custom.MENU_KEYS[a.menu_key], a.menu_block, a.menu_count) if a.menu_key else None
        img, applied = boot0_custom.build(stock[:total], key, ["skip-boot1-verify"], menu=menu)
        ok, why = boot0_custom.brom_check(img)
        if not ok:
            raise SystemExit("custom boot0 fails the boot ROM model: " + why)
        stock_pad = stock[total:0x8000]
        for blk in (0, 1):
            new = img + stock_pad[len(img) - total:] if len(img) >= total else img + b"\xff" * (total - len(img)) + stock_pad
            new = new[:0x8000] + b"\xff" * (BLOCK - 0x8000)
            plan.append(("boot0", blk, write_block(a.out, "boot0", blk, new, boot0_pages),
                         write_block(a.out, "orig_boot0", blk, nand[blk * BLOCK:(blk + 1) * BLOCK], boot0_pages)))
        print("boot0:", "; ".join(applied), "| boot ROM model:", why)
    for name in ("boot1", "kernel"):
        if name not in stages:
            continue
        base, patches = PARTS[name]
        for off, orig, new, desc in patches:
            o = base + off
            if nand[o:o + len(orig)] != orig:
                raise SystemExit(f"{name}: unexpected bytes at {off:#x} - different firmware, refusing")
            blk = o // BLOCK
            data = bytearray(nand[blk * BLOCK:(blk + 1) * BLOCK])
            data[o - blk * BLOCK:o - blk * BLOCK + len(new)] = new
            plan.append((name, blk, write_block(a.out, name, blk, bytes(data)),
                         write_block(a.out, f"orig_{name}", blk, nand[blk * BLOCK:(blk + 1) * BLOCK])))
            print(f"{name}: {desc} -> block {blk}")
    with open(os.path.join(a.out, "plan.txt"), "w") as f:
        for name, blk, fn, orig in plan:
            f.write(f"{name} {blk} {fn} {orig}\n")
    print(f"{len(plan)} block(s) in {a.out}/ (plan.txt lists new + original files)")


if __name__ == "__main__":
    main()
