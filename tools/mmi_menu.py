#!/usr/bin/env python3
"""Main menu of the Nokia 235 4G (TA-1614): read it, and rearrange it by patching the MMI app image.

How the phone builds its main menu (see NOTES.md, "Main menu"):
  * s_mainmenu_item_data[2][50] in the MMI app (file offset 0x1aa3bc), 24-byte rows
      {u32 menu_id, u32 text_id, u32 icon, u32 icon2, u32 handler, u32 0}
    style 0 = grid (icon = 76x76, icon2 = highlight), style 1 = one big icon (icon = backdrop, icon2 = 160x160)
  * NV item 0x2a8 = {u32 count[2]; u32 menu_id[2][50]}: which menu_ids are shown, in which order.
    Each configured id is looked up in the table; an id with no matching row is silently skipped.

We never touch NV. To put app A in slot k we give A's row the menu_id of slot k; to hide a slot we
give no row that id. Rows of apps that are not shown get unused ids (0x100 + row). The patch only
changes menu_id words in both copies of the table (MMI blocks 330, 366 and 367).

Resource ids in code: 0x40000000 | module << 16 | (index + 1).

usage:
  python3 -I tools/mmi_menu.py dump/nand_raw.bin                 # print the stock menu
  python3 -I tools/mmi_menu.py dump/nand_raw.bin --layout menu.json --out OUT_DIR
"""
import json, os, struct, sys

MMI_OFF = 0x27a0000          # NAND offset of the MMI app partition (DHTB image)
MMI_SIZE = 0x1000000
TABLE = 0x1aa3bc             # file offset of s_mainmenu_item_data inside the MMI image
# The same static table is compiled into two files: the copy at TABLE is used by
# MMIMAINMENU_InitMenuIdArray (which ids are shown, in which order); the copy at TABLE2 is used by
# mmi_mainmenu_data.c to look up each shown item's text/icon/handler by menu_id. Both must match.
TABLE2 = 0x63ff58
TABLES = (TABLE, TABLE2)
# MMIMAINMENU_GetItemCount (0x8853b95c) re-reads NV 0x2a8 and returns the CONFIGURED count, even
# when some configured ids have no table row. The menu builder then asks for items that don't
# exist and asserts (boot loop, found on hardware 2026-11-25). When slots are hidden, replace its
# body with "return s_mainmenu_item_count[style]" (the count InitMenuIdArray actually matched):
#   ldr r1,=0x8175546c (literal at 0x8853ba18); ldr r0,[r1,#0x10] (style); adds r1,#8; ldrb r0,[r1,r0]; bx lr
COUNT_PATCH = (0x53b95c, bytes.fromhex("30b5e7b040f2981401a8"), bytes.fromhex("2e490869083108 5c7047".replace(" ", "")))
COUNT_LITERAL = (0x53ba18, 0x8175546c)
ROW, ROWS, STYLES = 24, 50, 2
NV_IMAGES = (0x80000, 0x1a0000)   # factory NV image and its mirror
NV_MENU = 0x2a8
BLOCK = 0x20000
STK_IDS = (0x16, 0x17)       # SIM toolkit slots: shown/hidden by the firmware itself, keep them fixed
# apps whose handler opens a cloud / web service that may not work on every firmware or region
CLOUD = {"Facebook", "Himalaya", "Alipay", "Cloud Phone"}


def res_index(rid):
    """0x40000000 | module << 16 | (index + 1)  ->  (module, index)"""
    return (rid >> 16) & 0x3fff, (rid & 0xffff) - 1


def nv_items(nand, base=NV_IMAGES[0], limit=0x40000):
    """Walk a factory NV image: 4-byte header, then {u16 id, u16 len, data} records, 4-byte aligned."""
    o, end = base + 4, base + limit
    while o + 4 <= end:
        i, n = struct.unpack_from("<HH", nand, o)
        if i == 0xffff or (i == 0 and n == 0):
            break
        yield i, o + 4, n
        o = (o + 4 + n + 3) & ~3


def nv_item(nand, item, base=NV_IMAGES[0]):
    for i, o, n in nv_items(nand, base):
        if i == item:
            return nand[o:o + n]
    return None


def menu_config(nand):
    """menu_ids shown in style 0, in order (from NV item 0x2a8)."""
    b = nv_item(nand, NV_MENU)
    if not b or len(b) != 408:
        raise ValueError("NV item 0x2a8 not found")
    n0 = struct.unpack_from("<I", b, 0)[0]
    return list(struct.unpack_from("<%dI" % n0, b, 8))


def table(mmi):
    """rows[style] = list of dicts (only rows with a menu_id)."""
    out = []
    for s in range(STYLES):
        rows = []
        for r in range(ROWS):
            mid, text, icon, icon2, handler, z = struct.unpack_from("<6I", mmi, TABLE + (s * ROWS + r) * ROW)
            if mid:
                rows.append(dict(row=r, menu_id=mid, text=res_index(text), icon=res_index(icon),
                                 icon2=res_index(icon2), handler=handler))
        out.append(rows)
    return out


def read_mmi(nand):
    return bytes(nand[MMI_OFF:MMI_OFF + MMI_SIZE])


def stock(nand, strings=None):
    """Everything the UI needs: apps (one per table row) and the stock slot list."""
    mmi = read_mmi(nand)
    t = table(mmi)
    apps = []
    big = {r["menu_id"]: r for r in t[1]}
    for r in t[0]:
        m, i = r["text"]
        label = strings(m, i) if strings else f"{m}:{i}"
        b = big.get(r["menu_id"])
        apps.append(dict(app=r["menu_id"], label=label, text=[m, i], icon=list(r["icon"]),
                         big_icon=list(b["icon2"]) if b else None, handler=hex(r["handler"]),
                         stk=r["menu_id"] in STK_IDS, cloud=label in CLOUD))
    return dict(apps=apps, slots=menu_config(nand))


def patch(mmi, layout, slots):
    """layout: list (same length as slots) of app ids (= original menu_id of the app's row) or None.
    Returns the patched MMI image (bytes) and a list of human-readable changes."""
    if len(layout) != len(slots):
        raise ValueError(f"layout needs {len(slots)} entries")
    for k, (sid, app) in enumerate(zip(slots, layout)):
        if sid in STK_IDS and app != sid:
            raise ValueError(f"slot {k} is the SIM toolkit slot and can't be changed")
    shown = [a for a in layout if a is not None]
    if len(set(shown)) != len(shown):
        raise ValueError("an app can only be in one slot")
    t = table(mmi)
    known = {r["menu_id"] for r in t[0]}
    for a in shown:
        if a not in known:
            raise ValueError(f"unknown app {a:#x}")
    # new menu_id for every original id
    new_id = {}
    for sid, app in zip(slots, layout):
        if app is not None:
            new_id[app] = sid
    if mmi[TABLE:TABLE + STYLES * ROWS * ROW] != mmi[TABLE2:TABLE2 + STYLES * ROWS * ROW]:
        raise ValueError("the two copies of the menu table differ - unknown firmware, refusing to patch")
    out = bytearray(mmi)
    changes = []
    for s in range(STYLES):
        for r in t[s]:
            nid = new_id.get(r["menu_id"], 0x100 + r["row"])
            if nid != r["menu_id"]:
                for base in TABLES:
                    struct.pack_into("<I", out, base + (s * ROWS + r["row"]) * ROW, nid)
                if s == 0:
                    changes.append((r["menu_id"], nid))
    if any(app is None for app in layout):
        off, orig, new = COUNT_PATCH
        loff, lval = COUNT_LITERAL
        if out[off:off + len(orig)] != orig or struct.unpack_from("<I", out, loff)[0] != lval:
            raise ValueError("MMIMAINMENU_GetItemCount doesn't look as expected - unknown firmware, refusing to patch")
        out[off:off + len(new)] = new
        changes.append(("GetItemCount", "returns the matched count"))
    return bytes(out), changes


def changed_blocks(old, new):
    return sorted({o // BLOCK for o in range(len(old)) if old[o] != new[o]})


def write_pages(nand, new_mmi, out_dir):
    """Write the changed erase blocks of the MMI partition as raw NAND pages (data + spare with BCH)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nand_ecc
    old = read_mmi(nand)
    blocks = changed_blocks(old, new_mmi)
    files = []
    for b in blocks:
        data = new_mmi[b * BLOCK:(b + 1) * BLOCK]
        fn = os.path.join(out_dir, f"mmi_block_{(MMI_OFF // BLOCK) + b}.bin")
        with open(fn, "wb") as f:
            for p in range(0, BLOCK, 2048):
                page = data[p:p + 2048]
                f.write(page + nand_ecc.spare_for_page(page))
        files.append(dict(file=fn, block=(MMI_OFF // BLOCK) + b, nand=MMI_OFF + b * BLOCK))
    return files


def _strings_lookup(root):
    import csv
    cache = {}

    def get(m, i):
        if m not in cache:
            p = os.path.join(root, "extracted", "resources", f"module_{m:02d}", "strings.tsv")
            rows = {}
            if os.path.exists(p):
                for r in csv.reader(open(p, encoding="utf-8"), delimiter="\t"):
                    if r and r[0].isdigit():
                        rows[int(r[0])] = r[1] if len(r) > 1 else ""
            cache[m] = rows
        return cache[m].get(i, f"{m}:{i}")
    return get


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("nand_raw")
    ap.add_argument("--layout", help="JSON: {\"slots\": [app id or null, ...]} (one entry per stock slot)")
    ap.add_argument("--out")
    a = ap.parse_args()
    nand = open(a.nand_raw, "rb").read()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    st = stock(nand, _strings_lookup(root))
    by = {x["app"]: x for x in st["apps"]}
    if not a.layout:
        print("slots (stock order):")
        for k, sid in enumerate(st["slots"]):
            print(f"  {k:2d}  {sid:#04x}  {by[sid]['label']}")
        print("apps not in the menu:", ", ".join(x["label"] for x in st["apps"] if x["app"] not in st["slots"]))
        return
    layout = json.load(open(a.layout))["slots"]
    new, changes = patch(read_mmi(nand), layout, st["slots"])
    os.makedirs(a.out, exist_ok=True)
    files = write_pages(nand, new, a.out)
    for k, (sid, app) in enumerate(zip(st["slots"], layout)):
        print(f"  slot {k:2d}: {by[app]['label'] if app is not None else '(hidden)'}")
    print(f"{len(changes)} menu_id words changed; blocks: " + ", ".join(f"{f['block']} ({f['nand']:#x})" for f in files))


if __name__ == "__main__":
    main()
