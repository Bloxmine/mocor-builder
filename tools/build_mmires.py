#!/usr/bin/env python3
"""Build a modified MMIRes (UI resource) partition for the Nokia 235 4G (TA-1614).

usage:
  python3 -I tools/build_mmires.py dump/nand_raw.bin OUT_DIR
          [--theme THEME_DIR ...] [--font FONT.ttf] [--sound MODULE:INDEX=FILE ...] [--no-preview]

THEME_DIR mirrors the extract layout: any file
  THEME_DIR/module_NN/images/IIII_<anything>.png
replaces image IIII of module NN (resized to the original size if needed); its build/ and originals/
folders are ignored. THEME_DIR/texts.json ({"module:id": {"lang": text}}), colors.json and logo/logo.png
are applied too. --theme can be repeated: the folders are applied in order and later ones win, so an
overlay such as themes/sdk-apps (the App manager's menu icon and label) can go on top of any theme.

OUT_DIR receives:
  mmires.bin          the new partition content (sres container, padded with 0xFF to a 128 KiB block)
  mmires_pages.bin    the same as raw NAND pages (2048 data + 64 spare with BCH ECC) for writing at 0x37a0000
  report.txt          what was changed, sizes, verification
  preview/            full extract of the result, with gallery.html (unless --no-preview)
Nothing here talks to the phone.
"""
import argparse, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sprd_abm  # noqa: E402
import nand_ecc  # noqa: E402
from sres_pack import SresContainer, read_partition, PARTITION_SIZE  # noqa: E402

MMIRES_OFF = 0x37a0000
BLOCK = 0x20000
ABM_FMT_DEFAULT = 0x316


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nand_raw")
    ap.add_argument("out_dir")
    ap.add_argument("--theme", action="append", default=[],
                    help="theme folder; repeat to stack themes (later ones win, e.g. a theme plus themes/sdk-apps)")
    ap.add_argument("--font")
    ap.add_argument("--sound", action="append", default=[])
    ap.add_argument("--no-preview", action="store_true")
    a = ap.parse_args()

    nand = open(a.nand_raw, "rb").read()
    part = read_partition(nand, MMIRES_OFF)
    c = SresContainer(part)
    stock = c.build()
    assert stock == part[:len(stock)], "container does not round-trip; refusing to continue"
    report = [f"stock container: {len(stock)} bytes"]

    texts = {}  # (module, string id, language) -> text; later themes win
    for theme in a.theme:
        pat = re.compile(r"module_(\d+)[/\\]images[/\\](\d+)_[^/\\]*\.png$", re.I)
        for root, dirs, files in os.walk(theme):
            dirs[:] = sorted(d for d in dirs if d not in ("build", "originals"))
            for f in sorted(files):
                p = os.path.join(root, f)
                m = pat.search(p)
                if not m:
                    continue
                mi, idx = int(m.group(1)), int(m.group(2))
                items = c.images(mi)
                if idx >= len(items):
                    report.append(f"SKIP {p}: module {mi} has no image {idx}")
                    continue
                it = items[idx]
                data = sprd_abm.png_to_abmp(p, (it["w"], it["h"]))
                fmt = it["fmt"] if it["data"][:3] == b"ABM" else ABM_FMT_DEFAULT
                c.set_image(mi, idx, data, it["w"], it["h"], fmt)
                report.append(f"image module {mi} #{idx} ({it['w']}x{it['h']}): {len(it['data'])} -> {len(data)} bytes  <- {p}")

        import json
        tj = os.path.join(theme, "texts.json")
        if os.path.exists(tj):
            for key, langs in json.load(open(tj)).items():
                mi, sid = (int(x) for x in key.split(":"))
                for l, text in langs.items():
                    texts[(mi, sid, int(l))] = text
        cj = os.path.join(theme, "colors.json")
        if os.path.exists(cj):
            for idx, hexcol in json.load(open(cj)).items():
                v = int(hexcol.lstrip("#"), 16)
                r, g, b = v >> 16 & 255, v >> 8 & 255, v & 255
                c.set_color(int(idx), (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3))
            report.append(f"colours: {len(json.load(open(cj)))} changed  <- {cj}")
        lp = os.path.join(theme, "logo", "logo.png")
        if os.path.exists(lp):
            import sprd_bmp
            from PIL import Image
            im = Image.open(lp).convert("RGBA")
            flat = Image.new("RGBA", im.size, (0, 0, 0, 255))
            flat.alpha_composite(im)
            bmp = sprd_bmp.from_image(flat)
            c.set_logo(bmp)
            report.append(f"boot logo: {len(bmp)} bytes (RLE BMP, both copies)  <- {lp}")
    per_mod = {}
    for (mi, sid, l), text in texts.items():
        per_mod.setdefault(mi, {})[(sid, l)] = text
    for mi, edits in sorted(per_mod.items()):
        c.set_texts(mi, edits)
        report.append(f"texts module {mi}: {len(edits)} string(s) changed")

    if a.font:
        import ttf2sfon
        fm = c.font_modules()[0]
        cnt, blk, old = c.modules[fm].types[4]
        import struct
        tbl = struct.unpack_from("<I", blk, 4)[0] - old
        size, off = struct.unpack_from("<2I", blk, tbl)
        stock_font = os.path.join(a.out_dir, "_stock_font.sfon")
        os.makedirs(a.out_dir, exist_ok=True)
        open(stock_font, "wb").write(blk[off - old:off - old + size])
        new_font = os.path.join(a.out_dir, "ui_font.sfon")
        res = ttf2sfon.convert(a.font, stock_font, new_font)
        os.remove(stock_font)
        c.set_font(fm, open(new_font, "rb").read())
        report.append(f"font <- {a.font}: {size} -> {res['size']} bytes, {res['chars']} characters, "
                      f"{len(res['missing'])} taken from the stock font")

    for spec in a.sound:
        m = re.match(r"(\d+):(\d+)=(.+)$", spec)
        if not m:
            sys.exit(f"bad --sound {spec!r}, expected MODULE:INDEX=FILE")
        mi, idx, path = int(m.group(1)), int(m.group(2)), m.group(3)
        ext = path.rsplit(".", 1)[-1].lower()
        kind = {"mid": 0, "midi": 0, "wav": 5, "mp3": 6}.get(ext)
        if kind is None:
            sys.exit(f"{path}: use .mid, .wav or .mp3")
        items = c.sounds(mi)
        old = len(items[idx]["data"])
        items[idx] = dict(kind=kind, data=open(path, "rb").read())
        c.set_sounds(mi, items)
        report.append(f"sound module {mi} #{idx}: {old} -> {len(items[idx]['data'])} bytes <- {path}")

    new = c.build()
    used_blocks = (len(new) + BLOCK - 1) // BLOCK
    image = new + b"\xff" * (used_blocks * BLOCK - len(new))
    report.append(f"new container: {len(new)} bytes ({used_blocks} of {PARTITION_SIZE // BLOCK} blocks)")
    # MMIRes = blocks 445..636; blocks 605..636 hold the boot-menu payload (tools/boot_payload.py)
    if used_blocks > 605 - 445:
        sys.exit(f"theme too big: {used_blocks} blocks reaches block {445 + used_blocks - 1}; blocks 605..636 "
                 f"are reserved for the boot-menu payload (max {605 - 445} blocks)")

    # verification: parse the result again and decode every image
    c2 = SresContainer(image + b"\xff" * (PARTITION_SIZE - len(image)))
    nimg = bad = 0
    for mi in range(len(c2.modules)):
        for it in c2.images(mi):
            nimg += 1
            try:
                if it["data"][:3] == b"ABM" or it["data"][:4] == b"sabm":
                    sprd_abm.any_to_image(it["data"])
            except Exception:
                bad += 1
    report.append(f"verify: {len(c2.modules)} modules, {nimg} images re-parsed, {bad} failed to decode")

    os.makedirs(a.out_dir, exist_ok=True)
    open(os.path.join(a.out_dir, "mmires.bin"), "wb").write(image)
    with open(os.path.join(a.out_dir, "mmires_pages.bin"), "wb") as f:
        for p in range(0, len(image), 2048):
            page = image[p:p + 2048]
            f.write(page + nand_ecc.spare_for_page(page))
    report.append("wrote mmires.bin and mmires_pages.bin (data+spare, write at NAND 0x37a0000)")

    if not a.no_preview:
        full = os.path.join(a.out_dir, "_preview_nand.bin")
        with open(full, "wb") as f:
            f.write(nand[:MMIRES_OFF] + image + nand[MMIRES_OFF + len(image):])
        subprocess.run([sys.executable, "-I", os.path.join(HERE, "extract.py"), full,
                        os.path.join(a.out_dir, "preview")], check=True, stdout=subprocess.DEVNULL)
        os.remove(full)
        report.append("preview: " + os.path.join(a.out_dir, "preview", "gallery.html"))

    open(os.path.join(a.out_dir, "report.txt"), "w").write("\n".join(report) + "\n")
    print("\n".join(report))


if __name__ == "__main__":
    main()
