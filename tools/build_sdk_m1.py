#!/usr/bin/env python3
"""App SDK milestone M1: build the hello app and the menu patch from what is on the phone now.

Inputs (read off the phone by flashtest/stepA1_read_mmi.sh, raw 2112-byte pages):
  flashtest/sdk/cur_330.bin cur_366.bin cur_367.bin   MMI app blocks holding the main-menu tables
  flashtest/sdk/cur_413.bin                           where the app goes (must be erased)
Outputs (flashtest/sdk/):
  new_413.bin                     the app (sdk/m1/hello.c) at 0x88c00000
  new_330.bin new_367.bin         blocks 330 and 367 with Air Strike's menu handler pointing at it
                                  (block 366 is read and checked but holds no Air Strike row)
  src_330.bin src_367.bin         the exact blocks the patch was built from (stepA0 writes these back)
  src_413.bin                     the factory-blank block (stepA0 writes it back)

Safety:
  * A raw read can contain a bit-flip, and rebuilding a block from it would bake the flip into fresh ECC.
    So each read-back only *identifies* which known-good version the phone holds (stock original, or the
    boot-chain test's block 330); the new block is built from that known file. A read-back matching
    neither stops the build.
  * Every word changed must hold the expected old value (Air Strike's handler 0x880f6db9 in a row whose
    menu_id is 0x1c). Pages are rebuilt with nand_ecc; unchanged pages must regenerate the exact spare.
  * Unused space in the MMI partition is *factory-blank*: the factory flashed the whole 16 MiB partition,
    so every empty page holds 0xff data **with its BCH spare** (blocks 409-444 in the dump; block 413 on
    the phone, 2026-11-27). The stock flash reader may not accept truly erased pages, and paging in our
    code reads a 4 KiB unit (our page + an empty neighbour), so the app block's empty pages use the same
    factory format, and the undo writes the factory-blank block back exactly.

usage: python3 -I tools/build_sdk_m1.py [--check]      (--check: verify inputs, write nothing)
       python3 -I tools/build_sdk_m1.py --app-only     (just the app block, after stepA2 has run once)
"""
import os, struct, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import nand_ecc  # noqa: E402

FT = os.path.join(ROOT, "flashtest")
SDK = os.environ.get("SDK_M1_DIR") or os.path.join(FT, "sdk")	# override only for offline tests
SRC = os.path.join(ROOT, "sdk", "loader")	# M2: the SDK loader (M1's hello is kept in sdk/m1)
ENTRY_SYM = "menu_entry"
RAW, PAGE, PAGES = 2112, 2048, 64
BLOCK = PAGE * PAGES
MMI_FIRST = 317				# NAND block of MMI partition offset 0
APP_BLOCK = 413				# partition offset 0xc00000 -> 0x88c00000
APP_ADDR = 0x88000000 + (APP_BLOCK - MMI_FIRST) * BLOCK
TABLES = (0x1aa3bc, 0x63ff58)		# s_mainmenu_item_data[2][50] and its copy (tools/mmi_menu.py)
ROW, ROWS, STYLES = 24, 50, 2
AIR_STRIKE_ID, AIR_STRIKE_HANDLER = 0x1c, 0x880f6db9
KNOWN = {				# block -> {name: raw file}
    330: {"original": os.path.join(FT, "orig_mmi_block330.bin"),
          "boot-chain test 3": os.path.join(FT, "boot", "mmitest_block330.bin")},
    366: {"original": os.path.join(FT, "orig_mmi_block366.bin")},
    367: {"original": os.path.join(FT, "orig_mmi_block367.bin")},
}


def data_of(raw):
    return b"".join(raw[p * RAW:p * RAW + PAGE] for p in range(PAGES))


def build_app(extra=()):
    cf = list(extra) + ["-std=c11", "--target=armv7a-none-eabi", "-mcpu=cortex-a7", "-mthumb", "-mfloat-abi=soft", "-Os", "-ffreestanding",
          "-fno-builtin", "-nostdlib", "-fno-pic", "-mno-unaligned-access", "-Wall", "-Wextra", "-Werror"]
    with tempfile.TemporaryDirectory() as td:
        o, elf, b = (os.path.join(td, x) for x in ("loader.o", "loader.elf", "loader.bin"))
        subprocess.run(["clang"] + cf + ["-I", os.path.join(ROOT, "sdk", "include"),
                                         "-c", os.path.join(SRC, "loader.c"), "-o", o], check=True)
        subprocess.run(["ld.lld", "-T", os.path.join(SRC, "loader.ld"), "-o", elf, o], check=True)
        subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", elf, b], check=True)
        syms = {}
        for line in subprocess.run(["llvm-nm", elf], check=True, capture_output=True, text=True).stdout.splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        sizes = subprocess.run(["llvm-size", "-A", elf], check=True, capture_output=True, text=True).stdout
        img = open(b, "rb").read()
    if syms.get(ENTRY_SYM) != APP_ADDR:
        raise SystemExit("%s is not at %#x" % (ENTRY_SYM, APP_ADDR))
    if any(l.split()[0] == ".data" and int(l.split()[1]) for l in sizes.splitlines() if l.startswith(".data")):
        raise SystemExit("the app has writable data; it must be read-only (it is paged in from flash)")
    return img, syms[ENTRY_SYM] | 1


FF_PAGE = b"\xff" * PAGE
FACTORY_BLANK = (FF_PAGE + nand_ecc.spare_for_page(FF_PAGE)) * PAGES	# an unused block as the factory wrote it


def app_block(img):
    """The app's pages, then factory-blank pages (0xff data with its spare) like the rest of the partition."""
    out = bytearray()
    for p in range(PAGES):
        page = img[p * PAGE:(p + 1) * PAGE].ljust(PAGE, b"\xff")
        out += page + nand_ecc.spare_for_page(page)
    return bytes(out)


def identify(block):
    cur = open(os.path.join(SDK, "cur_%d.bin" % block), "rb").read()
    if len(cur) != PAGES * RAW:
        raise SystemExit("cur_%d.bin: wrong size %d" % (block, len(cur)))
    for name, path in KNOWN[block].items():
        known = open(path, "rb").read()
        if data_of(cur) == data_of(known):
            return name, path, known
    raise SystemExit("block %d on the phone matches no known version - not building from it "
                     "(re-read it; if it persists, the phone holds an MMI patch this tool doesn't know)" % block)


def main():
    check = "--check" in sys.argv
    os.makedirs(SDK, exist_ok=True)
    img, entry = build_app()
    print("app: %d bytes at %#x, menu handler -> %#x" % (len(img), APP_ADDR, entry))
    if "--app-only" in sys.argv:
        # the menu already points at APP_ADDR (stepA2); only the app's own block changes. The entry must
        # stay where the menu points, which build_app() asserts. If mods were built (Theme Studio's Mods
        # tab), keep their launchers: menu rows may point at them.
        plan = os.path.join(SDK, "mods", "plan.json")
        if os.path.exists(plan):
            import json
            apps = json.load(open(plan)).get("apps") or []
            with tempfile.TemporaryDirectory() as td:
                lf = os.path.join(td, "launchers.h")
                rows = ",\n\t".join("u\"%s\"" % a for a in apps) or "{ 0 }"
                open(lf, "w").write("#define LAUNCHERS 8\nstatic const u16 launch_names[LAUNCHERS][13] = {\n\t%s\n};\n" % rows)
                img, entry = build_app(["-DLAUNCHERS_FILE=\"%s\"" % lf])
            print("launchers from the mods plan: %s" % (", ".join(apps) or "none"))
        open(os.path.join(SDK, "new_413.bin"), "wb").write(app_block(img))
        print("wrote %s/new_413.bin (app only; the menu patch is unchanged)" % SDK)
        return

    cur413 = open(os.path.join(SDK, "cur_413.bin"), "rb").read()
    if cur413 == FACTORY_BLANK:
        print("block 413: factory-blank (0xff data with its ECC, as in the dump), OK")
    elif cur413 == b"\xff" * (PAGES * RAW):
        print("block 413: erased, OK")
    else:
        raise SystemExit("block 413 on the phone holds data - refusing to place the app there")

    blocks = {}
    for b in (330, 366, 367):
        name, path, known = identify(b)
        blocks[b] = bytearray(known)
        print("block %d: phone holds the %s (%s)" % (b, name, os.path.relpath(path, ROOT)))
    src = {b: bytes(v) for b, v in blocks.items()}

    changed = []
    for t in TABLES:
        for s in range(STYLES):
            for r in range(ROWS):
                off = t + (s * ROWS + r) * ROW
                blk, inb = MMI_FIRST + off // BLOCK, off % BLOCK
                raw_of = lambda o: (o // PAGE) * RAW + o % PAGE
                def word(o):
                    b2, i2 = MMI_FIRST + o // BLOCK, o % BLOCK
                    return struct.unpack_from("<I", blocks[b2], raw_of(i2))[0]
                if word(off) != AIR_STRIKE_ID:
                    continue
                h = off + 16
                if word(h) != AIR_STRIKE_HANDLER:
                    raise SystemExit("row at %#x has menu_id 0x1c but handler %#x, expected %#x"
                                     % (off, word(h), AIR_STRIKE_HANDLER))
                hb, hi = MMI_FIRST + h // BLOCK, h % BLOCK
                struct.pack_into("<I", blocks[hb], raw_of(hi), entry)
                changed.append((t, s, r, h, hb))
    if len(changed) != 4:
        raise SystemExit("expected Air Strike in 4 places (2 tables x 2 styles), found %d" % len(changed))
    for t, s, r, h, hb in changed:
        print("  table %#x style %d row %2d: handler at file %#x (block %d) %#x -> %#x"
              % (t, s, r, h, hb, AIR_STRIKE_HANDLER, entry))

    # rebuild spares; unchanged pages must reproduce what is on flash exactly
    for b, raw in blocks.items():
        for p in range(PAGES):
            page = bytes(raw[p * RAW:p * RAW + PAGE])
            if page == b"\xff" * PAGE and raw[p * RAW + PAGE:(p + 1) * RAW] == b"\xff" * 64:
                continue
            spare = nand_ecc.spare_for_page(page)
            if page == src[b][p * RAW:p * RAW + PAGE] and spare != src[b][p * RAW + PAGE:(p + 1) * RAW]:
                raise SystemExit("block %d page %d: regenerated spare differs from the source - stopping" % (b, p))
            raw[p * RAW + PAGE:(p + 1) * RAW] = spare
    n_pages = {b: sum(1 for p in range(PAGES) if blocks[b][p * RAW:(p + 1) * RAW] != src[b][p * RAW:(p + 1) * RAW])
               for b in blocks}
    print("pages changed: " + ", ".join("block %d: %d" % kv for kv in n_pages.items()))
    if check:
        print("--check: inputs OK, nothing written")
        return
    write = [b for b in blocks if n_pages[b]]		# only blocks that actually change (330, 367)
    if write != [330, 367]:
        raise SystemExit("expected exactly blocks 330 and 367 to change, got %s" % write)
    open(os.path.join(SDK, "new_413.bin"), "wb").write(app_block(img))
    open(os.path.join(SDK, "src_413.bin"), "wb").write(FACTORY_BLANK)	# the undo: built, not read back
    for b in write:
        open(os.path.join(SDK, "new_%d.bin" % b), "wb").write(blocks[b])
        open(os.path.join(SDK, "src_%d.bin" % b), "wb").write(src[b])
    print("wrote %s: new_413.bin, new_330.bin, new_367.bin, src_413.bin, src_330.bin, src_367.bin" % SDK)


if __name__ == "__main__":
    main()
