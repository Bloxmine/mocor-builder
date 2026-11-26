#!/usr/bin/env python3
"""Extract a Nokia 235 4G (UMS9117 / MOCOR) raw NAND dump into a browsable folder tree.

usage: python3 -I tools/extract.py dump/nand_raw.bin extracted/

Input must be the main-area dump read with on-die ECC OFF (see README).
"""
import collections, csv, hashlib, io, os, re, shutil, struct, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sres import Sres, u32  # noqa: E402
import sprd_bmp  # noqa: E402
import sprd_abm  # noqa: E402
import sres_strings  # noqa: E402
import sfon  # noqa: E402
import sjpg  # noqa: E402

try:
    from PIL import Image
except ImportError:
    Image = None

BLOCK = 0x20000
TYPE_NAMES = {0: "images", 1: "animations", 2: "type2", 3: "strings", 4: "fonts",
              5: "type5", 6: "type6", 7: "type7"}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def dhtb_len(d, off):
    """Total length of a DHTB image incl. signature, or None."""
    if d[off:off + 4] != b"DHTB":
        return None
    size = u32(d, off + 0x30)
    sh = off + 0x200 + size
    sign_size, sign_offs = u32(d, sh + 0x20), u32(d, sh + 0x28)
    if sign_offs == 0x200 + size + 0x60 and sign_size < 0x1000:
        return sign_offs + sign_size
    return 0x200 + size


def cstr(b):
    return b.split(b"\0", 1)[0].decode("latin1")


def extract_partitions(d, out, sres_end):
    known = [
        (0x0000000, "00_boot0.bin"),
        (0x0020000, "01_boot0_backup.bin"),
        (0x0040000, "02_boot1.bin"),
        (0x19a0000, "10_ps_kernel.bin"),
        (0x27a0000, "11_mmi_app.bin"),
    ]
    rows, covered = [], []
    for off, name in known:
        n = dhtb_len(d, off)
        write(f"{out}/partitions/{name}", d[off:off + n])
        rows.append((name, off, n, "DHTB signed image"))
        covered.append((off, off + n))
    s = 0x37a0000
    write(f"{out}/partitions/12_mmi_resources_sres.bin", d[s:sres_end])
    rows.append(("12_mmi_resources_sres.bin", s, sres_end - s, "sres0001 resource container"))
    covered.append((s, sres_end))

    # remaining non-erased areas, grouped into contiguous runs of non-FF blocks
    def is_covered(o):
        return any(a <= o < b for a, b in covered)
    run = None
    for o in range(0, len(d) + BLOCK, BLOCK):
        used = o < len(d) and d[o:o + BLOCK] != b"\xff" * BLOCK and not is_covered(o) \
            and not is_covered(o + BLOCK - 1)
        if used and run is None:
            run = o
        elif not used and run is not None:
            name = f"region_{run:#09x}.bin"
            write(f"{out}/partitions/other/{name}", d[run:o])
            rows.append(("other/" + name, run, o - run, "unidentified (NV / file system / config?)"))
            run = None
    with open(f"{out}/partitions/INDEX.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "nand_offset", "size", "description"])
        for name, off, n, desc in rows:
            w.writerow([name, hex(off), hex(n), desc])
    return rows


def image_ext(blob):
    mg = blob[:4]
    if mg[:2] == b"BM":
        return "bmp", blob
    if mg == b"SGIF":
        return "gif", blob[12:]
    return {b"ABMP": "abmp", b"ABMR": "abmr", b"sabm": "sabm", b"SJPG": "sjpg"}.get(
        mg, "bin"), blob


def extract_resources(d, out):
    r = Sres(d)
    base = f"{out}/resources"
    index = []
    stats = collections.Counter()

    # tagged blobs (boot logo, language list, customisable-image names)
    for i, (tag, off, size) in enumerate(r.blobs):
        blob = d[off:off + size]
        if blob[:2] == b"BM":
            write(f"{base}/_global/{tag}_{i}.bmp", blob)
            to_png(blob, f"{base}/_global/{tag}_{i}.png")
        else:
            write(f"{base}/_global/{tag}.bin", blob)
        if tag in ("lang", "cscs"):
            # variable-length records: [u32 id][u32 0 (cscs only)][NUL-terminated name]
            lines = []
            for mt in re.finditer(rb"[A-Za-z][A-Za-z0-9_ ()-]{2,}\0", blob):
                s = mt.start()
                if s >= 4 and (s == 0 or blob[s - 1] == 0):
                    rid = u32(blob, s - (8 if tag == "cscs" else 4))
                    lines.append(f"{rid:#06x}  {mt.group()[:-1].decode('latin1')}")
            fn = "lang.txt" if tag == "lang" else "cscs_image_names.txt"
            write(f"{base}/_global/{fn}", "\n".join(lines).encode() + b"\n")

    langs = [l.split(None, 1)[1] for l in
             open(f"{base}/_global/lang.txt").read().splitlines() if l.strip()]
    # cscs names are indexes into the COMMON module (module 0) image table
    img_names = {}
    if os.path.exists(f"{base}/_global/cscs_image_names.txt"):
        for l in open(f"{base}/_global/cscs_image_names.txt"):
            if l.strip():
                k, n = l.split(None, 1)
                img_names.setdefault(int(k, 16), n.strip())
    all_strings, labels = [], {}
    end = r.T
    sounds, anims = [], []
    for mi, m in enumerate(r.modules):
        types = r.types(m)
        if not any(c for _, c, _ in types):
            continue
        mdir = f"{base}/module_{mi:02d}"
        for t, (o, c, s) in enumerate(types):
            if not c or not s:
                continue
            o &= 0xffffff
            write(f"{mdir}/raw_type{t}_{TYPE_NAMES[t]}.bin", d[m + o:m + o + s])
            end = max(end, m + o + s)
        # strings (one row per string id, one column per language)
        rows = sres_strings.module_strings(d, m, types[3], len(langs))
        if rows:
            with open(f"{mdir}/strings.tsv", "w", encoding="utf-8") as f:
                f.write("id\t" + "\t".join(langs) + "\n")
                for sid, row in enumerate(rows):
                    cells = [x.replace("\t", " ").replace("\n", "\\n") for x in row]
                    f.write(f"{sid}\t" + "\t".join(cells) + "\n")
            all_strings += [[mi, sid] + row for sid, row in enumerate(rows)]
            labels[mi] = " · ".join(dict.fromkeys(x[0] for x in rows if 2 < len(x[0]) < 30))
        # fonts (type 4): u32 0, u32 table_off, then per language {u32 size, u32 offset}
        o, c, s = types[4]
        if c and s:
            tbl = u32(d, m + (o & 0xffffff) + 4)
            seen = {}
            for l in range(len(langs)):
                size, off = struct.unpack_from("<2I", d, m + tbl + 8 * l)
                seen.setdefault((off, size), []).append(langs[l])
            for k, ((off, size), used_by) in enumerate(seen.items()):
                write_font(d[m + off:m + off + size], f"{out}/fonts", f"ui_font{k}", used_by)
        # sounds (type 2): count x {u32 kind, u32 size, u32 offset}; kind 0=MIDI 5=WAV 6=MP3
        o, c, s = types[2]
        for i in range(c):
            kind, size, off = struct.unpack_from("<3I", d, m + (o & 0xffffff) + 12 * i)
            blob = d[m + off:m + off + size]
            ext = {0: "mid", 5: "wav", 6: "mp3"}.get(kind, "bin")
            fn = f"sounds/module_{mi:02d}_{i:03d}.{ext}"
            write(f"{out}/{fn}", blob)
            sounds.append((fn, kind, size, ext))
        # animations (type 1): like images, saved as animated PNG
        o, c, s = types[1]
        if c and s:
            o &= 0xffffff
            tbl, dat = u32(d, m + o), u32(d, m + o + 4)
            for i in range(c):
                size = u32(d, m + tbl + 12 * i + 8)
                off = u32(d, m + dat + 4 * i)
                blob = d[m + off:m + off + size]
                write(f"{mdir}/animations/{i:03d}.bin", blob)
                try:
                    fr = sprd_abm.decode_smov(blob)
                    fr[0].save(f"{mdir}/animations/{i:03d}.png", save_all=True, append_images=fr[1:],
                               duration=120, loop=0, disposal=1)
                    anims.append((f"resources/module_{mi:02d}/animations/{i:03d}.png", mi, i, fr[0].width,
                                  fr[0].height, len(fr)))
                except Exception as e:
                    print(f"animation module {mi} #{i}: {e}")
        # binary data items (type 5): count x {u32 kind, u32 size, u32 offset}
        o, c, s = types[5]
        for i in range(c):
            kind, size, off = struct.unpack_from("<3I", d, m + (o & 0xffffff) + 12 * i)
            write(f"{mdir}/data/{i:04d}.bin", d[m + off:m + off + size])
        # images
        o, c, s = types[0]
        if c and s:
            tbl, dat = u32(d, m + o), u32(d, m + o + 4)
            for i in range(c):
                wh, fmt, size = struct.unpack_from("<3I", d, m + tbl + 12 * i)
                off = u32(d, m + dat + 4 * i)
                w, h = wh & 0xffff, wh >> 16
                blob = d[m + off:m + off + size]
                ext, payload = image_ext(blob)
                fn = f"{i:04d}_{w}x{h}.{ext}"
                write(f"{mdir}/images/{fn}", payload)
                png = ""
                if ext in ("bmp", "gif", "abmp", "abmr", "sabm", "sjpg") and to_png(payload, f"{mdir}/images/{i:04d}_{w}x{h}.png"):
                    png = "yes"
                stats[ext] += 1
                index.append([f"module_{mi:02d}/images/{fn}", mi, i, w, h, hex(fmt),
                              ext, size, hex(m + off), png, img_names.get(i, "") if mi == 0 else ""])
    with open(f"{base}/INDEX.csv", "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["file", "module", "index", "width", "height", "format_code", "kind",
                     "bytes", "nand_offset", "png_preview", "name"])
        wr.writerows(index)
    with open(f"{base}/strings_all.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["module", "id"] + langs)
        wr.writerows(all_strings)
    print("strings:", len(all_strings), "x", len(langs), "languages")
    print("sounds:", len(sounds))
    print("animations:", len(anims))
    write_gallery(out, index, labels, sounds, anims)
    return r, stats, end


def write_font(blob, fdir, name, used_by):
    os.makedirs(fdir, exist_ok=True)
    write(f"{fdir}/{name}.sfon", blob)
    try:
        f = sfon.Sfon(blob)
        n = sfon.to_ttf(f, f"{fdir}/{name}.ttf")
        if Image:
            from PIL import ImageDraw, ImageFont
            big = ImageFont.truetype(f"{fdir}/{name}.ttf", 30)
            small = ImageFont.truetype(f"{fdir}/{name}.ttf", 16)
            im = Image.new("RGB", (880, 250), "white")
            dr = ImageDraw.Draw(im)
            rows = ["ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789", "abcdefghijklmnopqrstuvwxyz !?@&%€$()",
                    "ÀÁÄÅÇÉÑÖÜ àáäåçéñöüß ğışĞİŞ ðþæø", "Send someone a message and say Hi!"]
            for i, t in enumerate(rows):
                dr.text((12, 8 + i * 46), t, font=big, fill="black")
            dr.text((12, 200), f"16 px: Shutter sound · Effect · Myndavélarhljóð · Deklanşör sesi   ({n - 1} glyphs, used by: "
                    + ", ".join(used_by) + ")", font=small, fill="black")
            im.save(f"{fdir}/{name}_specimen.png")
        print(f"font {name}: {n - 1} glyphs, {len(blob)} bytes")
    except Exception as e:  # keep extracting even if a font variant is unknown
        print(f"font {name}: could not convert ({e})")


def write_gallery(out, index, labels=None, sounds=(), anims=()):
    """Static HTML page showing every image, grouped by module (Symbian S60 look, see s60page.py)."""
    import html
    import s60page
    E = html.escape
    I = s60page.icon
    s60page.install_assets(out)
    by_mod = collections.defaultdict(list)
    for row in index:
        by_mod[row[1]].append(row)
    nimg = sum(1 for r in index if r[9])
    parts = [f"""<section class="panel" id="overview"><div class="panel-head">{I("information")}<h2>Overview</h2></div>
<div class="panel-body"><p class="lead">Everything extracted from the phone's <code>sres0001</code> resource container.
All image formats are decoded. Checkerboard = transparency; images are shown at 2&times;.</p>
<div class="stats">
<div class="stat">{I("images", 32)}<div><b>{len(index):,}</b><span>images ({nimg:,} previews)</span></div></div>
<div class="stat">{I("folder_image", 32)}<div><b>{len(by_mod)}</b><span>modules with images</span></div></div>
<div class="stat">{I("sound", 32)}<div><b>{len(sounds)}</b><span>sounds</span></div></div>
<div class="stat">{I("application_view_icons", 32)}<div><b>{len(anims)}</b><span>animations</span></div></div>
<div class="stat">{I("magnifier", 32)}<div><a href="discoveries.html"><b>What's inside</b></a><span>apps, menus, codes</span></div></div>
</div>
<p style="margin-top:14px">Boot logo: <img src="resources/_global/logo_0.png" width="60" style="border-radius:4px;border:1px solid #9fb6d6"></p>
</div></section>
<section class="panel" id="font"><div class="panel-head">{I("font")}<h2>UI font</h2><span class="hint">fonts/ui_font0.ttf: Noto Sans subset, converted from the phone's sfon format</span></div>
<div class="panel-body"><img class="specimen" src="fonts/ui_font0_specimen.png" width="880" alt="UI font specimen"></div></section>
<section class="panel" id="modules"><div class="panel-head">{I("folder")}<h2>Modules</h2><span class="hint">jump to a module</span></div>
<div class="panel-body"><div class="chips">""" + "".join(
        f'<a class="chip" href="#module_{m:02d}">{I("folder_image" if m == 0 else "images")} module {m:02d} &middot; {len(by_mod[m])}</a>'
        for m in sorted(by_mod)) + "</div></div></section>"]
    if anims:
        parts.append(f'<section class="panel" id="animations"><div class="panel-head">{I("application_view_icons")}<h2>Animations</h2>'
                     f'<span class="right">{len(anims)}</span></div><div class="panel-body"><div class="tiles">')
        for fn, mi, i, w, h, nf in anims:
            parts.append(f'<figure class="tile"><img src="{fn}" width="{w*2}" height="{h*2}" alt=""><figcaption>'
                         f'module {mi} #{i} &middot; {nf} frames</figcaption></figure>')
        parts.append("</div></div></section>")
    if sounds:
        parts.append(f'<section class="panel" id="sounds"><div class="panel-head">{I("sound")}<h2>Sounds</h2>'
                     f'<span class="hint">ringtones, alarms, message and system tones (MIDI doesn\'t play in browsers: download it)</span>'
                     f'<span class="right">{len(sounds)}</span></div><div class="panel-body"><div class="tiles">')
        for fn, kind, size, ext in sounds:
            name = E(fn.split("/")[-1])
            if ext in ("wav", "mp3"):
                ctl = f'<audio controls preload="none" src="{fn}"></audio>'
            elif ext == "mid":
                ctl = f'{I("music", 32)}<br><a href="{fn}" download>download MIDI</a>'
            else:
                ctl = f'{I("cross", 32)}<br><span class="muted small">empty slot</span>'
            parts.append(f"<figure class='tile' style='min-width:250px'>{ctl}<figcaption>{name} &middot; {size // 1024} KB</figcaption></figure>")
        parts.append("</div></div></section>")
    for mod in sorted(by_mod):
        rows = by_mod[mod]
        hint = (labels or {}).get(mod, "")
        hint = f'<span class="hint">{E(hint[:120])}</span>' if hint else ""
        parts.append(f'<section class="panel" id="module_{mod:02d}"><div class="panel-head">'
                     f'{I("folder_image" if mod == 0 else "images")}<h2>Module {mod:02d}</h2>{hint}'
                     f'<span class="right">{len(rows)} images</span></div><div class="panel-body"><div class="tiles">')
        for fn, _m, i, w, h, fmt, kind, size, noff, png, name in rows:
            cap = E(f"#{i} {w}x{h} {kind}") + (f"<br><b>{E(name.replace('IMAGE_', '').lower())}</b>" if name else "")
            if png:
                src = "resources/" + fn.rsplit(".", 1)[0] + ".png"
                parts.append(f'<figure class="tile"><img src="{src}" width="{w*2}" height="{h*2}" loading="lazy" alt="" '
                             f'title="{E(fn)}"><figcaption>{cap}</figcaption></figure>')
            else:
                parts.append(f'<figure class="tile" title="{E(fn)}"><div class="raw">{kind}</div><figcaption>{cap}</figcaption></figure>')
        parts.append("</div></div></section>")
    tabs = [("#overview", "Overview", "information"), ("#font", "Font", "font"), ("#modules", "Modules", "folder"),
            ("#animations", "Animations", "application_view_icons"), ("#sounds", "Sounds", "sound"),
            ("#module_00", "Common module", "folder_image"), ("discoveries.html", "What's inside", "magnifier")]
    with open(f"{out}/gallery.html", "w") as f:
        f.write(s60page.page("Resource gallery", "Nokia 235 4G · MMIRes resources", "images", "\n".join(parts),
                             tabs=tabs, right=("Inside", "discoveries.html")))


def to_png(data, path):
    if not Image:
        return False
    try:
        if data[:2] == b"BM":
            im = sprd_bmp.to_image(data)  # Unisoc RLE BMPs; PIL can't read those
        elif data[:4] == b"SJPG":
            w, h = struct.unpack_from(">HH", data, 4)
            im = Image.open(io.BytesIO(sjpg.wrap(data, min(w, h), max(w, h))))  # phone's own quant tables
        elif data[:3] == b"ABM" or data[:4] == b"sabm":
            im = sprd_abm.any_to_image(data)  # Unisoc alpha bitmaps
        else:
            im = Image.open(io.BytesIO(data))
        im.load()
        im.save(path)
        return True
    except Exception:
        return False


def main():
    src, out = sys.argv[1], sys.argv[2]
    if os.path.isdir(out) and os.listdir(out):
        # only wipe a folder this tool created before
        if not os.path.exists(os.path.join(out, "resources", "INDEX.csv")):
            sys.exit(f"{out} exists and is not an earlier extract; refusing to overwrite")
        shutil.rmtree(out)
    d = open(src, "rb").read()
    print("input sha256", hashlib.sha256(d).hexdigest())
    r, stats, sres_end = extract_resources(d, out)
    for tag, off, size in r.blobs:
        sres_end = max(sres_end, off + size)
    sres_end = (sres_end + BLOCK - 1) // BLOCK * BLOCK
    rows = extract_partitions(d, out, sres_end)
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "EXTRACTED_README.md"),
                os.path.join(out, "README.md"))
    print("partitions:", len(rows))
    subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "discoveries.py"), out],
                   check=False)
    print("images by kind:", dict(stats))


if __name__ == "__main__":
    main()
