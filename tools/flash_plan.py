#!/usr/bin/env python3
"""Print (never run) the spd_dump commands to write a built MMIRes, to restore it from the backup,
and to verify by read-back. Needs the write-capable loader (t117_fdl with WITH_NAND_WRITE=1), which
refuses anything outside the MMI app + MMIRes partitions (blocks 317..636).

usage: python3 -I tools/flash_plan.py build/mmires_pages.bin [backup/nand_raw_oob.bin]
"""
import os, sys

PAGE_RAW = 2048 + 64
FIRST_BLOCK = 445          # MMIRes partition = blocks 445..636 (24 MiB) at NAND 0x37a0000
PART_BLOCKS = 192
PAGES_PER_BLOCK = 64


def plan(pages_file, backup=None, loader="../loaders/t117_fdl1_write.bin"):
    size = os.path.getsize(pages_file)
    assert size % (PAGE_RAW * PAGES_PER_BLOCK) == 0, "pages file must be whole blocks"
    blocks = size // (PAGE_RAW * PAGES_PER_BLOCK)
    assert blocks <= PART_BLOCKS
    first_page = FIRST_BLOCK * PAGES_PER_BLOCK
    raw_off = first_page * PAGE_RAW
    pf = os.path.abspath(pages_file)
    head = (f"./spd_dump --verbose 1 --wait 300 \\\n  fdl {loader} 0x6200 \\\n")
    out = []
    out.append("# 1) WRITE the built MMIRes "
               f"({blocks} blocks = {blocks * 128} KiB, blocks {FIRST_BLOCK}..{FIRST_BLOCK + blocks - 1})")
    out.append(head +
               f"  blk_size {PAGE_RAW:#x} write_data {0xf2000000 | first_page:#x} 0 {size:#x} {pf} \\\n"
               f"  blk_size {PAGE_RAW:#x} read_flash 0xf0000001 {raw_off:#x} {size:#x} readback.bin")
    out.append(f"# then compare:  cmp readback.bin {pf} && echo VERIFIED")
    if backup:
        bsize = PART_BLOCKS * PAGES_PER_BLOCK * PAGE_RAW
        out.append("\n# 2) RESTORE the original MMIRes partition from the backup (all 192 blocks)")
        out.append(f"#    first extract it:  dd if={os.path.abspath(backup)} of=mmires_orig_pages.bin "
                   f"bs={PAGE_RAW} skip={first_page} count={PART_BLOCKS * PAGES_PER_BLOCK}")
        out.append(head +
                   f"  blk_size {PAGE_RAW:#x} write_data {0xf2000000 | first_page:#x} 0 {bsize:#x} "
                   f"mmires_orig_pages.bin \\\n"
                   f"  blk_size {PAGE_RAW:#x} read_flash 0xf0000001 {raw_off:#x} {bsize:#x} readback_orig.bin")
        out.append("# then compare:  cmp readback_orig.bin mmires_orig_pages.bin && echo RESTORED")
    out.append("\n# Run from spreadtrum_flash_ilya/. The loader erases each block right before writing it.\n"
               "# Battery IN (take it out and back in first so the phone is off), hold * and plug in USB.\n"
               "# With the battery out the phone resets on the first erase. The scripts in flashtest/ do all this.")
    return "\n".join(out)


def plan_blocks(files, backup=None, loader="../loaders/t117_fdl1_write.bin"):
    """Commands for single erase blocks (e.g. the MMI app block with the main-menu table).
    Each file is one block of raw pages named ..._block_<N>.bin."""
    import re
    head = f"./spd_dump --verbose 1 --wait 300 \\\n  fdl {loader} 0x6200 \\\n"
    blk = PAGE_RAW * PAGES_PER_BLOCK
    out = ["# WRITE main-menu patch: MMI app block(s) " + ", ".join(re.search(r"(\d+)\.bin$", f).group(1) for f in files)]
    for f in files:
        b = int(re.search(r"(\d+)\.bin$", f).group(1))
        assert 317 <= b <= 444 and os.path.getsize(f) == blk, f
        page = b * PAGES_PER_BLOCK
        out.append(head + f"  blk_size {PAGE_RAW:#x} write_data {0xf2000000 | page:#x} 0 {blk:#x} {os.path.abspath(f)} \\\n"
                   f"  blk_size {PAGE_RAW:#x} read_flash 0xf0000001 {page * PAGE_RAW:#x} {blk:#x} readback_{b}.bin")
        out.append(f"# then compare:  cmp readback_{b}.bin {os.path.abspath(f)} && echo VERIFIED")
        if backup:
            out.append(f"# restore block {b}:  dd if={os.path.abspath(backup)} of=mmi_orig_{b}.bin bs={PAGE_RAW} "
                       f"skip={page} count={PAGES_PER_BLOCK}\n" + head +
                       f"  blk_size {PAGE_RAW:#x} write_data {0xf2000000 | page:#x} 0 {blk:#x} mmi_orig_{b}.bin")
    return "\n".join(out)


if __name__ == "__main__":
    print(plan(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
