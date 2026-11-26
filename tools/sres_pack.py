#!/usr/bin/env python3
"""Rebuild ('repack') the MMIRes sres0001 container, allowing resources to change size.

Container layout (little-endian unless noted):
  sres header (0x14c bytes): "sres0001", 0x10, version, u32 tres_off (0x14c), u32 tres_size,
                              tagged blob table @0x11c: {tag[4], u32 off (sres-rel), u32 size}
  tres: "tres0001", 0x10, 0, u32 size, u32 module_off[] (tres-rel, 0-terminated), version
        strings; module 0 = COMMON module
  module: 8 x {u32 off, u32 count, u32 size} (module-rel), then the 8 type blocks back to back
          (4-byte aligned). All offsets *inside* blocks are module-relative too.
  after tres: logo/lang/cscs blobs (with small logo descriptors in between)
Partition: MMIRes = NAND 0x37a0000..0x4fa0000 (24 MiB, boot1 partition table id 0x10000007).
"""
import struct

PARTITION_SIZE = 0x1800000
NTYPES = 8
PAD = b"\xad"  # padding byte the stock resource tool uses for images
PAD_SOUND = b"\xcd"  # ... for sounds
PAD_FONT = b"\xdd"  # ... for fonts


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _add(buf, pos, delta):
    struct.pack_into("<I", buf, pos, u32(buf, pos) + delta)


class Module:
    def __init__(self, d, m):
        self.types = []  # [count, block bytes, old_offset]
        for t in range(NTYPES):
            o, c, s = struct.unpack_from("<3I", d, m + 12 * t)
            self.types.append([c, bytes(d[m + o:m + o + s]), o])


class SresContainer:
    def __init__(self, part, nlang=12):
        self.nlang = nlang
        assert part[:8] == b"sres0001"
        self.hdr = bytearray(part[:u32(part, 0x10)])
        T = u32(part, 0x10)
        tsize = u32(part, T + 0x10)
        offs = []
        p = T + 0x14
        while u32(part, p):
            offs.append(u32(part, p))
            p += 4
        self.thdr = bytearray(part[T:T + offs[0]])
        self.modules = [Module(part, T + o) for o in offs]
        # blob region after tres (logos, lang, cscs)
        bstart = T + tsize
        self.blobs = []
        o = 0x11c
        while o + 12 <= len(self.hdr) and self.hdr[o:o + 4].strip(b"\0"):
            self.blobs.append(o)
            o += 12
        bend = max(u32(self.hdr, b + 4) + u32(self.hdr, b + 8) for b in self.blobs)
        self.blob_region = bytes(part[bstart:bend])
        self.blob_rel = {b: u32(self.hdr, b + 4) - bstart for b in self.blobs}

    # ---------- relocation of module-relative offsets inside a block ----------
    def _relocate(self, t, count, blk, old, delta):
        if delta == 0 or not count:
            return blk
        b = bytearray(blk)
        if t in (0, 1):  # images / animations: tbl_off, data_off, ..., data_off list
            tbl, dat = u32(b, 0), u32(b, 4)
            _add(b, 0, delta)
            _add(b, 4, delta)
            for i in range(count):
                _add(b, dat - old + 4 * i, delta)
        elif t == 2 or t == 5:  # {u32 kind, u32 size, u32 off}
            for i in range(count):
                _add(b, 12 * i + 8, delta)
        elif t == 3:  # strings: nlang x {tbl, ?}; each table count x string offset
            for l in range(self.nlang):
                tbl = u32(b, 8 * l)
                _add(b, 8 * l, delta)
                for i in range(count):
                    _add(b, tbl - old + 4 * i, delta)
        elif t == 4:  # fonts: {0, tbl}; nlang x {size, off}
            tbl = u32(b, 4)
            _add(b, 4, delta)
            for l in range(self.nlang):
                _add(b, tbl - old + 8 * l + 4, delta)
        return bytes(b)

    # ---------- serialisation ----------
    def build(self):
        mods = []
        for mod in self.modules:
            hdr, body, pos = b"", b"", 0x60
            for t, (c, blk, old) in enumerate(mod.types):
                blk = self._relocate(t, c, blk, old, pos - old)
                hdr += struct.pack("<3I", pos, c, len(blk))
                body += blk
                pos += len(blk)
            mods.append(hdr + body)
        th = bytearray(self.thdr)
        o = len(th)
        for i, m in enumerate(mods):
            struct.pack_into("<I", th, 0x14 + 4 * i, o)
            o += len(m)
        tres = bytes(th) + b"".join(mods)
        struct.pack_into("<I", th, 0x10, len(tres))
        tres = bytes(th) + b"".join(mods)
        h = bytearray(self.hdr)
        struct.pack_into("<I", h, 0x14, len(tres))
        bstart = len(h) + len(tres)
        for b in self.blobs:
            struct.pack_into("<I", h, b + 4, bstart + self.blob_rel[b])
        out = bytes(h) + tres + self.blob_region
        if len(out) > PARTITION_SIZE:
            raise ValueError(f"container {len(out)} bytes exceeds the 24 MiB MMIRes partition")
        return out

    # ---------- editors ----------
    def images(self, mi):
        c, blk, old = self.modules[mi].types[0]
        if not c:
            return []
        tbl, dat = u32(blk, 0) - old, u32(blk, 4) - old
        out = []
        for i in range(c):
            wh, fmt, size = struct.unpack_from("<3I", blk, tbl + 12 * i)
            off = u32(blk, dat + 4 * i) - old
            out.append(dict(w=wh & 0xffff, h=wh >> 16, fmt=fmt, data=blk[off:off + size]))
        return out

    def set_images(self, mi, items):
        """Rebuild the image block: header, table, offset list, 4-byte aligned data in order."""
        old = self.modules[mi].types[0][2]
        n = len(items)
        tbl = old + 8
        dat = tbl + 12 * n
        data_start = dat + 4 * n
        table, offs, blob = b"", b"", b""
        for it in items:
            table += struct.pack("<3I", it["w"] | it["h"] << 16, it["fmt"], len(it["data"]))
            offs += struct.pack("<I", data_start + len(blob))
            blob += it["data"] + PAD * (-len(it["data"]) % 4)
        self.modules[mi].types[0] = [n, struct.pack("<2I", tbl, dat) + table + offs + blob, old]

    def set_image(self, mi, idx, data, w=None, h=None, fmt=None):
        items = self.images(mi)
        it = items[idx]
        it["data"] = data
        if w is not None:
            it["w"], it["h"] = w, h
        if fmt is not None:
            it["fmt"] = fmt
        self.set_images(mi, items)

    def font_modules(self):
        return [i for i, m in enumerate(self.modules) if m.types[4][0]]

    def set_font(self, mi, data):
        c, blk, old = self.modules[mi].types[4]
        tbl = old + 8
        fo = tbl + 8 * self.nlang
        b = struct.pack("<2I", 0, tbl) + b"".join(struct.pack("<2I", len(data), fo)
                                                   for _ in range(self.nlang))
        self.modules[mi].types[4] = [c, b + data + PAD_FONT * (-len(data) % 4), old]

    def sounds(self, mi):
        c, blk, old = self.modules[mi].types[2]
        out = []
        for i in range(c):
            kind, size, off = struct.unpack_from("<3I", blk, 12 * i)
            out.append(dict(kind=kind, data=blk[off - old:off - old + size]))
        return out

    def set_sounds(self, mi, items):
        old = self.modules[mi].types[2][2]
        n = len(items)
        start = old + 12 * n
        table, blob = b"", b""
        for it in items:
            table += struct.pack("<3I", it["kind"], len(it["data"]), start + len(blob))
            blob += it["data"] + PAD_SOUND * (-len(it["data"]) % 4)
        self.modules[mi].types[2] = [n, table + blob, old]


def read_partition(nand_main, base=0x37a0000):
    return nand_main[base:base + PARTITION_SIZE]


# ---------- texts, colours, boot logo (added for Theme Studio) ----------
def _texts(self, mi):
    """[[lang0, lang1, ...] per string id] decoded from the module's type-3 block."""
    import sres_strings
    cnt, blk, old = self.modules[mi].types[3]
    out = []
    tbls = [u32(blk, 8 * l) - old for l in range(self.nlang)]
    for i in range(cnt):
        out.append([sres_strings.decode_string(blk, u32(blk, t + 4 * i) - old) for t in tbls])
    return out


def _set_texts(self, mi, edits):
    """edits: {(string_id, lang): text}. Edited strings are appended to their language's pool;
    pools stay contiguous and in language order, pool sizes (in words) and offsets are updated."""
    import sres_strings
    cnt, blk, old = self.modules[mi].types[3]
    if not edits:
        return
    n = self.nlang
    hdr = [struct.unpack_from("<2I", blk, 8 * l) for l in range(n)]
    tbl = [h[0] - old for h in hdr]
    offs = [[u32(blk, tbl[l] + 4 * i) - old for i in range(cnt)] for l in range(n)]
    starts = [min(o) for o in offs]
    pools = [bytearray(blk[starts[l]:starts[l] + hdr[l][1] * 4]) for l in range(n)]
    for (sid, l), text in sorted(edits.items()):
        if not (0 <= sid < cnt and 0 <= l < n):
            raise ValueError(f"no string {sid} / language {l} in module {mi}")
        offs[l][sid] = starts[l] + len(pools[l])  # relative to the original pool start, fixed below
        pools[l] += sres_strings.encode_string(text)
    out = bytearray(blk[:starts[0]])
    pos = starts[0]
    for l in range(n):
        shift = pos - starts[l]
        struct.pack_into("<2I", out, 8 * l, tbl[l] + old, len(pools[l]) // 4)
        for i in range(cnt):
            struct.pack_into("<I", out, tbl[l] + 4 * i, offs[l][i] + shift + old)
        out += pools[l]
        pos += len(pools[l])
    self.modules[mi].types[3] = [cnt, bytes(out), old]


def _colors(self, mi=0):
    cnt, blk, old = self.modules[mi].types[6]
    return [u32(blk, 8 * i) for i in range(cnt)]


def _set_color(self, idx, rgb565, mi=0):
    cnt, blk, old = self.modules[mi].types[6]
    if not 0 <= idx < cnt:
        raise ValueError(f"no colour {idx}")
    b = bytearray(blk)
    struct.pack_into("<I", b, 8 * idx, rgb565 & 0xffff)
    self.modules[mi].types[6] = [cnt, bytes(b), old]


def _set_logo(self, bmp):
    """Replace both boot-logo copies (RLE BMP). Rebuilds the blob region after tres: each logo is followed
    by a 12-byte descriptor {u16 w, u16 h, u32 1, u32 size}; other blobs and gaps are kept."""
    w, h = struct.unpack_from("<ii", bmp, 18)
    ents = sorted((self.blob_rel[b], b) for b in self.blobs)
    region, rel = bytearray(), {}
    for k, (start, b) in enumerate(ents):
        size = u32(self.hdr, b + 8)
        tag = bytes(self.hdr[b:b + 4])
        nxt = ents[k + 1][0] if k + 1 < len(ents) else start + size
        gap = self.blob_region[start + size:nxt]
        rel[b] = len(region)
        if tag == b"logo":
            data = bmp + b"\0" * (-len(bmp) % 4)
            struct.pack_into("<I", self.hdr, b + 8, len(bmp))
            region += data
            if len(gap) == 12:
                gap = struct.pack("<HHII", abs(w), abs(h), 1, len(bmp))
        else:
            region += self.blob_region[start:start + size]
        region += gap
    self.blob_region, self.blob_rel = bytes(region), rel


def _logo(self):
    b = next(b for b in self.blobs if bytes(self.hdr[b:b + 4]) == b"logo")
    return self.blob_region[self.blob_rel[b]:self.blob_rel[b] + u32(self.hdr, b + 8)]


SresContainer.texts = _texts
SresContainer.set_texts = _set_texts
SresContainer.colors = _colors
SresContainer.set_color = _set_color
SresContainer.set_logo = _set_logo
SresContainer.logo = _logo
