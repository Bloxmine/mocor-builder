#!/usr/bin/env python3
"""Change the main menu of the Nokia 235 4G through its own NV settings, without touching code.

Two NV items decide the main menu (see NOTES.md, "Main menu"):
  0x2a8  {u32 count[2]; u32 menu_id[2][50]}  - the count is read at every menu build
  0xca0  {u32 menu_id[2][50]}                - the saved menu-id list (MMI user-NV 0x1e); InitMenuIdArray loads
                                               this one and only rebuilds it from 0x2a8 when it is missing
The phone shows the first count(0x2a8) entries of 0xca0 (SIM-toolkit entries are skipped without a SIM).
Writing both makes any layout possible: hide, reorder, and add the built-in apps that aren't on the menu.

Runtime NV lives in the FTL area (NAND 0xfa0000..0x19a0000, blocks 125..204), managed by Spreadtrum's VSM:
  * an NV item is a 1 KiB logical sector: {u32 check, u16 id, u16 len, u32 version, data}, padded with 0xff;
    check = (~onesum16(data) << 16 | ~(id + len + version)) & 0xffffffff  (high half 0 -> 0xffff)
  * sector spare (32 bytes): ff | c0 c1 | e0 | 21-byte BCH parity of the data | e1 e2 e3 | ff ff ff ff
      ext  = e0 | e1 << 8 | e2 << 16 | e3 << 24 = SN (7 bits) | slot (11) << 7 | vBlk (13) << 18 | 1 << 31
      c0c1 = a 16-bit check of the ext, linear over GF(2); learned from the sectors of the same dump
             (research/vsm_linear.py: cross-validated 2234/2234)
  * each virtual block (vBlk) has a full base block (SN 0) and log blocks with higher SNs; the partly written
    block with the highest SN is the active one. New writes start on the next blank page of the active block.
    The newest copy of a sector = highest block SN, then highest page.
We append one page per item exactly like VSM does; nothing is erased, and the loader refuses non-blank pages.

usage:
  python3 -I tools/nv_menu.py FTL_DUMP --show
  python3 -I tools/nv_menu.py FTL_DUMP --layout themes/X/menu.json --out DIR
  python3 -I tools/nv_menu.py FTL_DUMP --stock --out DIR          # stock menu (undo)
  python3 -I tools/nv_menu.py FTL_DUMP --add 0x1c --out DIR       # the current menu plus one entry
  python3 -I tools/nv_menu.py FTL_DUMP --remove 0x1c --out DIR    # the current menu minus one entry
FTL_DUMP = raw pages (2112 bytes) of blocks 125..204, as read by flashtest/stepN1_read_nv.sh.
"""
import json, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nand_ecc  # noqa: E402

FIRST_BLOCK, NBLOCKS, PPB, RAW = 125, 80, 64, 2112
MENU_CFG, MENU_CFG_LEN = 0x2a8, 0x198      # {count[2]; ids[2][50]}
SAVED_ITEM, SAVED_LEN = 0xca0, 0x190      # {ids[2][50]}
STK_IDS = (0x16, 0x17)
STOCK = [1, 2, 3, 4, 5, 6, 12, 29, 8, 18, 9, 13, 14, 24, 31, 25, 30, 11, 26, 27, 28, 22, 23]
APPS = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 18, 20, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31,
        32, 33, 34, 35, 36}   # menu_ids that have a row in the MMI menu table (tools/mmi_menu.py)


# ---------- NV records ----------
def onesum16(b):
    b = b + b"\0" * (len(b) % 2)
    s = sum(struct.unpack_from("<%dH" % (len(b) // 2), b))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return s


def check_word(data, iid, ln, ver):
    hi = (~onesum16(data)) & 0xffff or 0xffff
    lo = (~(iid + ln + ver)) & 0xffff
    return hi << 16 | lo


def record(iid, data, ver):
    return struct.pack("<IHHI", check_word(data, iid, len(data), ver), iid, len(data), ver) + data


def parse_record(sec):
    """-> (id, ver, data) if sec holds a valid NV record, else None"""
    chk, iid, ln, ver = struct.unpack_from("<IHHI", sec, 0)
    if not 0 < ln <= 1024 - 12 or iid in (0, 0xffff):
        return None
    data = sec[12:12 + ln]
    return (iid, ver, data) if check_word(data, iid, ln, ver) == chk else None


def ids50(ids):
    return struct.pack("<50I", *(list(ids) + [0] * (50 - len(ids))))


def menu_cfg_data(ids):
    return struct.pack("<2I", len(ids), len(ids)) + ids50(ids) + ids50(ids)


def saved_data(ids):
    return ids50(ids) + ids50(ids)


def ids_of(iid, data):
    if iid == MENU_CFG:
        n = struct.unpack_from("<I", data, 0)[0]
        return list(struct.unpack_from("<%dI" % min(n, 50), data, 8))
    ids = list(struct.unpack_from("<50I", data, 0))
    return ids[:ids.index(0)] if 0 in ids else ids


# ---------- GF(2) linear model for the ext check bytes ----------
def _solve(rows, nin):
    basis = []
    for x, y in rows:
        x |= 1 << nin
        for bx, by in basis:
            if x ^ bx < x:
                x ^= bx
                y ^= by
        if x:
            basis.append((x, y))
            basis.sort(key=lambda t: -t[0])
        elif y:
            raise ValueError("ext check bytes are not linear on this dump - unknown firmware, stopping")
    return basis


def _predict(basis, x, nin):
    x |= 1 << nin
    y = 0
    for bx, by in basis:
        if x ^ bx < x:
            x ^= bx
            y ^= by
    return y if x == 0 else None


def ext_of(sp):
    return sp[3] | sp[25] << 8 | sp[26] << 16 | sp[27] << 24


def decode_ext(v):
    return v & 0x7f, (v >> 7) & 0x7ff, (v >> 18) & 0x1fff     # SN, slot, vBlk


def encode_ext(sn, slot, vblk):
    return sn | slot << 7 | vblk << 18 | 1 << 31


# ---------- the VSM view of an FTL dump ----------
class Vsm:
    def __init__(self, raw):
        if len(raw) != NBLOCKS * PPB * RAW:
            raise ValueError(f"expected {NBLOCKS * PPB * RAW} bytes (blocks {FIRST_BLOCK}..{FIRST_BLOCK + NBLOCKS - 1})")
        self.raw = raw
        self.secs = []          # (blk, pg, sc, data, spare32)
        for blk in range(FIRST_BLOCK, FIRST_BLOCK + NBLOCKS):
            for pg in range(1, PPB):
                d, s = self.page(blk, pg)
                for sc in range(2):
                    sp = s[sc * 32:(sc + 1) * 32]
                    if sp[1:4] != b"\xff\xff\xff":
                        self.secs.append((blk, pg, sc, d[sc * 1024:(sc + 1) * 1024], sp))
        self.check_model = _solve([(ext_of(sp), sp[1] | sp[2] << 8) for *_, sp in self.secs], 32)
        self.blocks = {}
        for blk, pg, sc, _, sp in self.secs:
            sn, slot, vblk = decode_ext(ext_of(sp))
            b = self.blocks.setdefault(blk, dict(vblk=vblk, sn=sn, last=0))
            if (vblk, sn) != (b["vblk"], b["sn"]):
                raise ValueError(f"block {blk} mixes virtual blocks / SNs - unexpected, stopping")
            b["last"] = max(b["last"], pg)

    def page(self, blk, pg):
        o = ((blk - FIRST_BLOCK) * PPB + pg) * RAW
        return self.raw[o:o + 2048], self.raw[o + 2048:o + RAW]

    def blank(self, blk, pg):
        d, s = self.page(blk, pg)
        return d.count(0xff) == 2048 and s.count(0xff) == 64

    def check_bytes(self, ext):
        c = _predict(self.check_model, ext, 32)
        if c is None:
            raise ValueError("can't predict the ext check bytes for this sector (outside the learned span)")
        return c

    def active_block(self, vblk):
        bl = {b: v for b, v in self.blocks.items() if v["vblk"] == vblk}
        partial = [b for b, v in bl.items() if v["last"] < PPB - 1]
        if len(partial) != 1:
            raise ValueError(f"virtual block {vblk}: {len(partial)} partly written blocks {partial} - expected exactly 1")
        b = partial[0]
        if bl[b]["sn"] != max(v["sn"] for v in bl.values()):
            raise ValueError(f"virtual block {vblk}: the partly written block {b} doesn't have the highest SN")
        nxt = bl[b]["last"] + 1
        if not all(self.blank(b, pg) for pg in range(nxt, PPB)):
            raise ValueError(f"block {b}: pages after {nxt - 1} aren't all blank")
        return b, nxt

    def item(self, iid, ln):
        """the newest copy of an NV item: dict(blk, pg, sc, vblk, slot, sn, ver, data)"""
        cands = []
        for blk, pg, sc, d, sp in self.secs:
            r = parse_record(d)
            if r and r[0] == iid and len(r[2]) == ln:
                sn, slot, vblk = decode_ext(ext_of(sp))
                cands.append(dict(blk=blk, pg=pg, sc=sc, vblk=vblk, slot=slot, sn=sn, ver=r[1], data=r[2]))
        if not cands:
            raise ValueError(f"NV item {iid:#x} not found")
        if len({(c["vblk"], c["slot"]) for c in cands}) != 1:
            raise ValueError(f"NV item {iid:#x} found in different logical sectors - unexpected, stopping")
        return max(cands, key=lambda c: (c["sn"], c["pg"], c["sc"])), len(cands)

    def build_append(self, iid, data, reserved=()):
        """-> (absolute page, 2112-byte page) appending a new copy of item iid with the given data"""
        cur, _ = self.item(iid, len(data))
        blk, nxt = self.active_block(cur["vblk"])
        while (blk, nxt) in reserved:
            nxt += 1
        if nxt >= PPB:
            raise ValueError(f"block {blk} is full")
        sn = self.blocks[blk]["sn"]
        if sn < cur["sn"]:
            raise ValueError("the active block is older than the current copy - unexpected, stopping")
        sec = record(iid, data, cur["ver"])
        sec += b"\xff" * (1024 - len(sec))
        ext = encode_ext(sn, cur["slot"], cur["vblk"])
        chk = self.check_bytes(ext)
        e = ext.to_bytes(4, "little")
        spare0 = bytes([0xff, chk & 0xff, chk >> 8, e[0]]) + nand_ecc.parity(sec) + e[1:4] + b"\xff" * 4
        assert len(spare0) == 32 and decode_ext(ext_of(spare0)) == (sn, cur["slot"], cur["vblk"])
        assert parse_record(sec) == (iid, cur["ver"], data)
        return blk * PPB + nxt, (blk, nxt), sec + b"\xff" * 1024 + spare0 + b"\xff" * 32, cur


# ---------- Theme Studio helpers ----------
def saved_list_from_main(nand):
    """The saved menu list (item 0xca0) from a main-area-only dump (dump/nand_raw.bin); first valid copy."""
    for pg in range(FIRST_BLOCK * PPB, (FIRST_BLOCK + NBLOCKS) * PPB):
        for sc in range(2):
            r = parse_record(nand[pg * 2048 + sc * 1024:pg * 2048 + (sc + 1) * 1024])
            if r and r[0] == SAVED_ITEM and len(r[2]) == SAVED_LEN:
                return ids_of(SAVED_ITEM, r[2])
    return None


def check_layout(slots, saved=None):
    """slots (menu.json) -> list of menu ids to write, in order; SIM-toolkit ids are kept (skipped without a SIM)."""
    ids = [x for x in slots if x is not None]
    if not [x for x in ids if x not in STK_IDS]:
        raise ValueError("at least one item must stay")
    if len(set(ids)) != len(ids):
        raise ValueError("an app can only appear once")
    if any(x not in APPS for x in ids):
        raise ValueError("unknown menu item")
    if len(ids) > 50:
        raise ValueError("at most 50 items")
    return ids


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ftl")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--layout")
    ap.add_argument("--stock", action="store_true")
    ap.add_argument("--add", type=lambda x: int(x, 0), metavar="ID",
                    help="the current menu plus this entry (appended after the shown ones)")
    ap.add_argument("--remove", type=lambda x: int(x, 0), metavar="ID", help="the current menu minus this entry")
    ap.add_argument("--out")
    a = ap.parse_args()
    v = Vsm(open(a.ftl, "rb").read())
    current = None
    for iid, ln in ((MENU_CFG, MENU_CFG_LEN), (SAVED_ITEM, SAVED_LEN)):
        cur, n = v.item(iid, ln)
        blk, nxt = v.active_block(cur["vblk"])
        print(f"item {iid:#x}: {n} cop{'y' if n == 1 else 'ies'}, newest in block {cur['blk']} page {cur['pg']} "
              f"(vBlk {cur['vblk']} slot {cur['slot']} SN {cur['sn']}); active block {blk} (SN {v.blocks[blk]['sn']}), "
              f"next blank page {nxt}")
        print(f"   list: {ids_of(iid, cur['data'])}")
        if iid == MENU_CFG:
            current = ids_of(iid, cur["data"])		# what the phone shows now
    if a.show:
        return
    if a.stock:
        ids = STOCK
    elif a.add is not None or a.remove is not None:
        # start from what the phone shows now (item 0x2a8 of this fresh read), change one entry only
        shown = [i for i in current if i not in STK_IDS]
        stk = [i for i in current if i in STK_IDS]
        if a.add is not None:
            if a.add in shown:
                raise SystemExit(f"menu id {a.add:#x} is already shown")
            shown.append(a.add)
        else:
            if a.remove not in shown:
                raise SystemExit(f"menu id {a.remove:#x} is not shown")
            shown.remove(a.remove)
        try:
            ids = check_layout(shown + stk)
        except ValueError as e:
            raise SystemExit(str(e))
    else:
        try:
            ids = check_layout(json.load(open(a.layout))["slots"])
        except ValueError as e:
            raise SystemExit(str(e))
    print(f"new menu ({len(ids)}): {ids}   (SIM-toolkit {list(STK_IDS)} only shows with a SIM)")
    os.makedirs(a.out, exist_ok=True)
    pages, reserved = [], set()
    for iid, data in ((SAVED_ITEM, saved_data(ids)), (MENU_CFG, menu_cfg_data(ids))):
        absp, pos, page, cur = v.build_append(iid, data, reserved)
        reserved.add(pos)
        fn = os.path.join(a.out, f"nv_{iid:04x}_page{absp}.bin")
        open(fn, "wb").write(page)
        pages.append(dict(item=hex(iid), file=fn, page=absp, block=pos[0], page_in_block=pos[1],
                          raw_offset=absp * RAW, write_addr=0xf5000000 | absp))
        print(f"item {iid:#x}: append at block {pos[0]} page {pos[1]} (write_data {0xf5000000 | absp:#x}) -> {fn}")
    json.dump(dict(ids=ids, pages=pages), open(os.path.join(a.out, "nv_append.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
