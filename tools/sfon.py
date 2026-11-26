#!/usr/bin/env python3
"""Parser for Unisoc spml 'sfon' vector fonts (work in progress).

File layout (big-endian):
  +00 "sfon"  +04 u32 version(1)  +08 script tag ("latn")  +0C u16 format(3)  +0E u16 n_subfonts
  +10 u16 ?   +12 u16 unitsPerEm  +14 u32 cmap offset (0x2c)
  +18/+1C/+20/+24 u32 optional table offsets (0 = absent)
  +28 n x u32 subfont record offsets
  cmap: standard TrueType cmap (platform 3/1, format 4)
Subfont record: 0x22-byte header (+1A u16 nglyphs, +20 u16 nseg), then
  u16 seg_end[nseg], u16 seg_start[nseg], u16 seg_base[nseg], u32 glyph_off[nglyphs], u16 seg_x[nseg]
  dense index = seg_base[i] + gid - seg_start[i]
"""
import struct


class Sfon:
    def __init__(self, d):
        self.d = d
        assert d[:4] == b"sfon"
        self.upem = struct.unpack_from(">H", d, 0x12)[0]
        cm = struct.unpack_from(">I", d, 0x14)[0]
        self._cmap(cm)
        n = struct.unpack_from(">H", d, 0x0e)[0]
        self.rec = struct.unpack_from(">I", d, 0x28)[0]
        r = self.rec
        self.ng = struct.unpack_from(">H", d, r + 0x1a)[0]
        self.ns = struct.unpack_from(">H", d, r + 0x20)[0]
        p = r + 0x22
        ns, ng = self.ns, self.ng
        self.seg_end = struct.unpack_from(f">{ns}H", d, p); p += 2 * ns
        self.seg_start = struct.unpack_from(f">{ns}H", d, p); p += 2 * ns
        self.seg_base = struct.unpack_from(f">{ns}H", d, p); p += 2 * ns
        self.goff_pos = p
        self.goff = struct.unpack_from(f">{ng}I", d, p); p += 4 * ng
        self.seg_x = struct.unpack_from(f">{ns}H", d, p); p += 2 * ns
        self.rec_end = p

    def _cmap(self, t):
        d = self.d
        nt = struct.unpack_from(">H", d, t + 2)[0]
        for i in range(nt):
            pid, eid, off = struct.unpack_from(">HHI", d, t + 4 + 8 * i)
            if (pid, eid) == (3, 1):
                s = t + off
        fmt, ln, lang, segx2 = struct.unpack_from(">4H", d, s)
        n = segx2 // 2
        self.c_end = struct.unpack_from(f">{n}H", d, s + 14)
        self.c_start = struct.unpack_from(f">{n}H", d, s + 16 + segx2)
        self.c_delta = struct.unpack_from(f">{n}h", d, s + 16 + 2 * segx2)
        self.c_ro_pos = s + 16 + 3 * segx2
        self.c_ro = struct.unpack_from(f">{n}H", d, self.c_ro_pos)

    def gid(self, ch):
        c = ord(ch) if isinstance(ch, str) else ch
        for i in range(len(self.c_end)):
            if self.c_start[i] <= c <= self.c_end[i]:
                if self.c_ro[i] == 0:
                    return (c + self.c_delta[i]) & 0xffff
                a = self.c_ro_pos + 2 * i + self.c_ro[i] + 2 * (c - self.c_start[i])
                g = struct.unpack_from(">H", self.d, a)[0]
                return (g + self.c_delta[i]) & 0xffff if g else 0
        return 0

    def index(self, gid):
        for i in range(self.ns):
            if self.seg_start[i] <= gid <= self.seg_end[i]:
                return self.seg_base[i] + gid - self.seg_start[i]
        return None


def _coords(d, p, flags, short_bit, same_bit):
    v, out = 0, []
    for fl in flags:
        if fl & short_bit:
            dv = d[p]
            p += 1
            v += dv if fl & same_bit else -dv
        elif not fl & same_bit:
            v += struct.unpack_from(">h", d, p)[0]
            p += 2
        out.append(v)
    return out, p


def parse_simple(g):
    """Decode a simple glyph record. Returns dict(adv32, contours=[[(x, y, on), ...], ...])."""
    b0 = g[0]
    p = 1
    adv32 = None
    if b0 & 0x08:
        adv32 = g[p]
        p += 1
    gflags, npts, ncont = g[p], g[p + 1], g[p + 2]
    p += 3
    flags = []
    while len(flags) < npts:
        fl = g[p]
        p += 1
        flags.append(fl)
        if fl & 0x08:
            flags += [fl] * g[p]
            p += 1
    xs, p = _coords(g, p, flags, 0x02, 0x10)
    ys, p = _coords(g, p, flags, 0x04, 0x20)
    ends = list(g[p:p + ncont])
    p += ncont
    contours, s = [], 0
    for e in ends:
        contours.append([(xs[i], ys[i], flags[i] & 1) for i in range(s, e + 1)])
        s = e + 1
    return dict(b0=b0, adv32=adv32, gflags=gflags, contours=contours, used=p, size=len(g))


def parse_composite(g):
    """Composite glyph: [b0][b1?][0x00][ncomp] + TrueType component records (no transforms seen)."""
    b0 = g[0]
    p = 1
    adv32 = None
    if b0 & 0x08:
        adv32 = g[p]
        p += 1
    gflags, ncomp = g[p], g[p + 1]
    p += 2
    comps = []
    for _ in range(ncomp):
        fl, gi = struct.unpack_from(">HH", g, p)
        p += 4
        if fl & 0x0001:
            a1, a2 = struct.unpack_from(">hh", g, p)
            p += 4
        else:
            a1, a2 = struct.unpack_from(">bb", g, p)
            p += 2
        n = 1 if fl & 0x0008 else 2 if fl & 0x0040 else 4 if fl & 0x0080 else 0
        xf = list(struct.unpack_from(f">{n}h", g, p))  # F2Dot14: scale / xy-scale / 2x2
        p += 2 * n
        comps.append(dict(flags=fl, gid=gi, dx=a1, dy=a2, transform=xf))
    return dict(b0=b0, adv32=adv32, gflags=gflags, components=comps, used=p, size=len(g))


def glyph_record(font, gid):
    i = font.index(gid)
    if i is None:
        return None
    base = font.rec + 0x20
    a = base + font.goff[i]
    b = base + font.goff[i + 1] if i + 1 < font.ng else len(font.d)
    return font.d[a:b]


def decode_glyph(font, gid):
    g = glyph_record(font, gid)
    if g is None:
        return None
    return parse_composite(g) if g[0] & 1 else parse_simple(g)


def all_gids(font):
    out = []
    for s, e in zip(font.seg_start, font.seg_end):
        out += range(s, e + 1)
    return out


def default_adv32(font):
    return font.d[font.rec + 0x10]


def to_ttf(font, path, family="Nokia235 UI (Noto Sans subset)"):
    """Export to a normal TrueType font (outlines exact; advances are the stored 1/32-em values)."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
    gids = [0] + [g for g in all_gids(font) if g]
    names = {g: (".notdef" if g == 0 else f"g{g:04d}") for g in gids}
    order = [names[g] for g in gids]
    dflt = default_adv32(font)
    glyphs, metrics = {}, {}
    for g in gids:
        r = decode_glyph(font, g)
        adv = ((r["adv32"] if r and r["adv32"] is not None else dflt) << 5) if r else 500
        if r is None or ("contours" in r and not r["contours"]):
            glyphs[names[g]] = TTGlyphPen(None).glyph()
        elif "contours" in r:
            pen = TTGlyphPen(None)
            for c in r["contours"]:
                _draw_contour(pen, c)
            glyphs[names[g]] = pen.glyph()
        else:
            gl = Glyph()
            gl.numberOfContours = -1
            gl.components = []
            for c in r["components"]:
                comp = GlyphComponent()
                comp.glyphName = names.get(c["gid"], ".notdef")
                comp.x, comp.y = c["dx"], c["dy"]
                comp.flags = c["flags"] & 0x0204
                t = [v / 16384 for v in c["transform"]]
                if len(t) == 1:
                    comp.transform = [[t[0], 0], [0, t[0]]]
                elif len(t) == 2:
                    comp.transform = [[t[0], 0], [0, t[1]]]
                elif len(t) == 4:
                    comp.transform = [[t[0], t[1]], [t[2], t[3]]]
                gl.components.append(comp)
            glyphs[names[g]] = gl
        metrics[names[g]] = adv
    fb = FontBuilder(font.upem, isTTF=True)
    fb.setupGlyphOrder(order)
    cmap = {}
    for c in range(0x20, 0x10000):
        g = font.gid(c)
        if g in names and g:
            cmap[c] = names[g]
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    gt = fb.font["glyf"]
    hm = {}
    for n in order:
        gt[n].recalcBounds(gt)
        hm[n] = (metrics[n], getattr(gt[n], "xMin", 0))
    fb.setupHorizontalMetrics(hm)
    fb.setupHorizontalHeader(ascent=1069, descent=-293)
    fb.setupNameTable({"familyName": family, "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=760, sTypoDescender=-240, usWinAscent=1069, usWinDescent=293)
    fb.setupPost()
    fb.save(path)
    return len(order)


def _draw_contour(pen, pts):
    """Draw a TrueType quadratic contour (on/off-curve points) with a fontTools pen."""
    n = len(pts)
    start = next((k for k in range(n) if pts[k][2]), None)
    if start is None:  # all off-curve: implied on-curve midpoint start
        p0, p1 = pts[0], pts[1]
        pen.moveTo(((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2))
        pen.qCurveTo(*[(p[0], p[1]) for p in pts[1:] + pts[:1]], ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2))
        pen.closePath()
        return
    seq = pts[start:] + pts[:start]
    pen.moveTo(seq[0][:2])
    off = []
    for p in seq[1:] + [seq[0]]:
        if p[2]:
            if off:
                pen.qCurveTo(*off, p[:2])
                off = []
            else:
                pen.lineTo(p[:2])
        else:
            off.append(p[:2])
    if off:
        pen.qCurveTo(*off, seq[0][:2])
    pen.closePath()


def _enc_axis(deltas, short_bit, same_bit):
    flags, data = [], b""
    for dv in deltas:
        if -255 <= dv <= 255:  # the stock encoder never uses the "same" shortcut: 0 -> short byte 0
            flags.append(short_bit | (same_bit if dv >= 0 else 0))
            data += bytes([abs(dv)])
        else:
            flags.append(0)
            data += struct.pack(">h", dv)
    return flags, data


def encode_simple(contours, adv32, default32):
    pts = [p for c in contours for p in c]
    if len(pts) > 255 or len(contours) > 255:
        raise ValueError("too many points for the sfon format (max 255)")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    dx = [xs[0]] + [xs[i] - xs[i - 1] for i in range(1, len(xs))] if pts else []
    dy = [ys[0]] + [ys[i] - ys[i - 1] for i in range(1, len(ys))] if pts else []
    fx, xd = _enc_axis(dx, 0x02, 0x10)
    fy, yd = _enc_axis(dy, 0x04, 0x20)
    flags = [(p[2] & 1) | a | b for p, a, b in zip(pts, fx, fy)]
    fb, i = b"", 0
    while i < len(flags):
        j = i
        while j + 1 < len(flags) and flags[j + 1] == flags[i] and j - i < 255:
            j += 1
        if j > i:
            fb += bytes([flags[i] | 0x08, j - i])
        else:
            fb += bytes([flags[i]])
        i = j + 1
    ends, n = [], -1
    for c in contours:
        n += len(c)
        ends.append(n)
    head = _head(adv32, default32, composite=False)
    return head + bytes([0x07 if pts else 0x03, len(pts), len(contours)]) + fb + xd + yd + bytes(ends)


def _head(adv32, default32, composite):
    b0 = 0x02 | (0x01 if composite else 0)
    if adv32 is not None and adv32 != default32:
        return bytes([b0 | 0x08, adv32])
    return bytes([b0])


def encode_composite(components, adv32, default32):
    out = _head(adv32, default32, composite=True) + bytes([0x00, len(components)])
    for c in components:
        fl = c["flags"]
        out += struct.pack(">HH", fl, c["gid"])
        out += struct.pack(">hh" if fl & 1 else ">bb", c["dx"], c["dy"])
        out += struct.pack(f">{len(c.get('transform', []))}h", *c.get("transform", []))
    return out


def build_sfon(template, cmap_table, glyphs, default32=None):
    """Assemble an sfon file.
    template:   original sfon bytes (header fields and the 0x22-byte record header are copied)
    cmap_table: complete TrueType 'cmap' table bytes
    glyphs:     {gid: encoded glyph record bytes}  (gid 0 should exist)
    """
    t = Sfon(template)
    gids = sorted(glyphs)
    # segments of consecutive glyph ids
    segs = []
    for g in gids:
        if segs and g == segs[-1][1] + 1:
            segs[-1][1] = g
        else:
            segs.append([g, g])
    ends = [e for s, e in segs]
    starts = [s for s, e in segs]
    bases, n = [], 0
    for s, e in segs:
        bases.append(n)
        n += e - s + 1
    hdr = bytearray(template[:0x2c])
    struct.pack_into(">I", hdr, 0x14, 0x2c)
    cm = cmap_table + b"\0" * (-len(cmap_table) % 4)
    rec_off = 0x2c + len(cm)
    struct.pack_into(">I", hdr, 0x28, rec_off)
    rh = bytearray(template[t.rec:t.rec + 0x22])
    struct.pack_into(">H", rh, 0x1a, len(gids))
    struct.pack_into(">H", rh, 0x20, len(segs))
    if default32 is not None:
        rh[0x10] = default32
    tables = struct.pack(f">{len(segs)}H", *ends) + struct.pack(f">{len(segs)}H", *starts) + \
        struct.pack(f">{len(segs)}H", *bases)
    glyph_base = rec_off + 0x20
    data_start = rec_off + 0x22 + len(tables) + 4 * len(gids)
    offs, blob = [], b""
    for g in gids:
        offs.append(data_start - glyph_base + len(blob))
        blob += glyphs[g]
    return bytes(hdr) + cm + bytes(rh) + tables + struct.pack(f">{len(gids)}I", *offs) + blob


def cmap_bytes(font):
    """Original cmap table bytes of a parsed sfon."""
    c = struct.unpack_from(">I", font.d, 0x14)[0]
    return font.d[c:font.rec]
