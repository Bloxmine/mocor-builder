#!/usr/bin/env python3
"""Convert a TrueType/OpenType font into the phone's 'sfon' UI font format.

usage: python3 -I tools/ttf2sfon.py MyFont.ttf stock_font.sfon out.sfon [--preview out.png]

- Keeps the stock font's character set (all 12 UI languages), so nothing goes missing.
- Glyphs are decomposed, converted to quadratic curves, scaled to 1000 units/em and rounded.
- Advance widths are stored the way the phone does: floor(advance / 32).
Characters the source font lacks are reported and fall back to the stock glyph.
"""
import argparse, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfon  # noqa: E402

from fontTools.ttLib import TTFont  # noqa: E402
from fontTools.ttLib.tables._c_m_a_p import cmap_format_4, table__c_m_a_p  # noqa: E402
from fontTools.pens.recordingPen import DecomposingRecordingPen  # noqa: E402
from fontTools.pens.cu2quPen import Cu2QuPen  # noqa: E402
from fontTools.pens.pointPen import SegmentToPointPen  # noqa: E402
from fontTools.pens.transformPen import TransformPen  # noqa: E402


class _Collect:
    """PointPen that collects contours as [(x, y, on_curve), ...]."""
    def __init__(self):
        self.contours, self.cur = [], None

    def beginPath(self, **kw):
        self.cur = []

    def addPoint(self, pt, segmentType=None, smooth=False, name=None, **kw):
        self.cur.append((round(pt[0]), round(pt[1]), 1 if segmentType else 0))

    def endPath(self):
        if self.cur:
            # TrueType contours must not repeat the start point at the end
            if len(self.cur) > 1 and self.cur[-1] == self.cur[0]:
                self.cur.pop()
            self.contours.append(self.cur)
        self.cur = None

    def addComponent(self, *a, **k):
        raise ValueError("components should have been decomposed")


def outline(src, gname, scale):
    gs = src.getGlyphSet()
    rec = DecomposingRecordingPen(gs)
    gs[gname].draw(rec)
    col = _Collect()
    pen = TransformPen(Cu2QuPen(SegmentToPointPen(col), max_err=1.0 / scale, reverse_direction=False),
                       (scale, 0, 0, scale, 0, 0))
    rec.replay(pen)
    return col.contours


def make_cmap(mapping):
    sub = cmap_format_4(4)
    sub.platformID, sub.platEncID, sub.language = 3, 1, 0
    sub.cmap = mapping
    t = table__c_m_a_p()
    t.tableVersion = 0
    t.tables = [sub]
    return t.compile(None)


def convert(src_path, stock_path, out_path):
    stock_bytes = open(stock_path, "rb").read()
    stock = sfon.Sfon(stock_bytes)
    src = TTFont(src_path)
    scmap = src.getBestCmap()
    scale = stock.upem / src["head"].unitsPerEm
    hmtx = src["hmtx"]
    chars = [c for c in range(0x20, 0x10000) if stock.gid(c)]
    glyphs, mapping, missing, too_big = {}, {}, [], []
    adv_hist = {}
    # gid 0 = .notdef from the stock font
    glyphs[0] = sfon.glyph_record(stock, 0) or b"\x02\x03\x00\x00"
    D = sfon.default_adv32(stock)
    new_gid = 1
    for c in chars:
        g = None
        if c in scmap:
            name = scmap[c]
            try:
                cont = outline(src, name, scale)
                adv32 = int(hmtx[name][0] * scale) >> 5
                g = sfon.encode_simple(cont, adv32, D)
                adv_hist[adv32] = adv_hist.get(adv32, 0) + 1
            except ValueError:
                too_big.append(c)
        else:
            missing.append(c)
        if g is None:  # fall back to the stock glyph, decomposed
            r = sfon.decode_glyph(stock, stock.gid(c))
            if "components" in r:
                g = _decompose_stock(stock, r, D)
            else:
                g = sfon.encode_simple(r["contours"], r["adv32"] if r["adv32"] is not None else D, D)
        glyphs[new_gid] = g
        mapping[c] = f"g{new_gid}"
        new_gid += 1
    # glyph names for the cmap compiler -> glyph ids
    order = [".notdef"] + [f"g{i}" for i in range(1, new_gid)]

    class _F:  # minimal stand-in for TTFont.getGlyphID used by cmap compile
        def getGlyphID(self, n):
            return order.index(n)

        def getReverseGlyphMap(self):
            return {n: i for i, n in enumerate(order)}
    sub = cmap_format_4(4)
    sub.platformID, sub.platEncID, sub.language = 3, 1, 0
    sub.cmap = mapping
    t = table__c_m_a_p()
    t.tableVersion = 0
    t.tables = [sub]
    cm = t.compile(_F())
    out = sfon.build_sfon(stock_bytes, cm, glyphs)
    open(out_path, "wb").write(out)
    return dict(size=len(out), stock_size=len(stock_bytes), chars=len(chars), glyphs=len(glyphs),
                missing=missing, too_big=too_big)


def _decompose_stock(stock, r, D):
    pts = []
    for c in r["components"]:
        sub = sfon.decode_glyph(stock, c["gid"])
        if "components" in sub:
            raise ValueError("nested composite")
        for cont in sub["contours"]:
            pts.append([(x + c["dx"], y + c["dy"], on) for x, y, on in cont])
    return sfon.encode_simple(pts, r["adv32"] if r["adv32"] is not None else D, D)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("stock_sfon")
    ap.add_argument("out")
    a = ap.parse_args()
    res = convert(a.source, a.stock_sfon, a.out)
    print(f"wrote {a.out}: {res['size']} bytes (stock {res['stock_size']}), "
          f"{res['chars']} characters, {res['glyphs']} glyphs")
    if res["missing"]:
        print(f"{len(res['missing'])} characters not in source font, stock glyph used:",
              "".join(chr(c) for c in res["missing"][:60]))
    if res["too_big"]:
        print(f"{len(res['too_big'])} glyphs exceed 255 points, stock glyph used:",
              "".join(chr(c) for c in res["too_big"][:60]))


if __name__ == "__main__":
    main()
