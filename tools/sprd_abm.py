#!/usr/bin/env python3
"""Decoder for Unisoc 'ABM?' alpha bitmaps (reverse engineered from the ps_kernel image,
alpha_res_decoder.c: header parser @0x80caa8ce, palette @0x80caa314, raw path @0x80caa4b4).

Header (big-endian):
  +0  "ABM" + type   P/R: RGB565 colours + 8-bit alpha   S/T: RGB565 + 4-bit alpha   Q/U: 24-bit colours
  +4  u16 width, +6 u16 height
  +8  u16 A  (opaque palette entries, incl. implicit transparent index 0)
  +A  u16 B  (semi-transparent palette entries)
  +C  u8 top, left, bottom, right   transparent margins around the content rectangle
  +10 (A+B-1) colours, then B alphas (u8, or u4 for S/T), padded to 2 bytes, then pixel data
Palette: [0] = transparent, [1..A-1] opaque, [A..A+B-1] colour with alpha.
bpp = smallest n with 2**n >= A+B.
Pixel data (P/S/Q): content rectangle, row-major, bpp-bit indices, LSB-first in big-endian u16 words.
"""
import struct


def rgb565(c):
    r, g, b = c >> 11 & 31, c >> 5 & 63, c & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def parse(b):
    if b[:3] != b"ABM":
        raise ValueError("not ABM")
    t = chr(b[3])
    w, h, A, B = struct.unpack_from(">4H", b, 4)
    top, left, bottom, right = b[12:16]
    n = A + B
    bpp = 1
    while (1 << bpp) < n:
        bpp += 1
    p = 16
    pal = [(0, 0, 0, 0)]
    if t in "PRST":
        cols = struct.unpack_from(f">{n - 1}H", b, p)
        p += 2 * (n - 1)
        cols = [rgb565(c) for c in cols]
    elif t in "QU":
        cols = [tuple(b[p + 3 * i:p + 3 * i + 3]) for i in range(n - 1)]
        p += 3 * (n - 1)
    else:
        raise ValueError(f"type {t}")
    if t in "ST":
        alphas = [(b[p + i // 2] >> (0 if i & 1 else 4) & 15) * 17 for i in range(B)]
        p += (B + 1) // 2
    else:
        alphas = list(b[p:p + B])
        p += B
    p += p & 1
    for i in range(1, n):
        a = 255 if i < A else alphas[i - A]
        pal.append(cols[i - 1] + (a,))
    return dict(type=t, w=w, h=h, A=A, B=B, bpp=bpp, x0=left, y0=top,
                x1=w - right - 1, y1=h - bottom - 1, pal=pal, data=p)


class Bits:
    """LSB-first reader over 16-bit words (big-endian words for raw data, little-endian for RLE)."""
    def __init__(self, b, p, little=False):
        self.b, self.p, self.acc, self.n, self.le = b, p, 0, 0, little

    def get(self, k):
        while self.n < k:
            lo, hi = (self.b[self.p], self.b[self.p + 1]) if self.le else (self.b[self.p + 1], self.b[self.p])
            self.acc |= (hi << 8 | lo) << self.n
            self.p += 2
            self.n += 16
        v = self.acc & ((1 << k) - 1)
        self.acc >>= k
        self.n -= k
        return v


def decode(b):
    """Return (w, h, rgba bytes)."""
    hd = parse(b)
    b = bytes(b) + b"\0\0"  # the last 16-bit word may be half outside the resource
    w, h, pal = hd["w"], hd["h"], hd["pal"]
    out = bytearray(w * h * 4)
    if hd["type"] in "PSQ":
        bits = Bits(b, hd["data"])
        for y in range(hd["y0"], hd["y1"] + 1):
            for x in range(hd["x0"], hd["x1"] + 1):
                i = bits.get(hd["bpp"])
                o = (y * w + x) * 4
                out[o:o + 4] = bytes(pal[i] if i < len(pal) else (255, 0, 255, 255))
    else:
        # RLE (R/T/U): u32le token-stream length, tokens [lit u8][run u8] (00 00 = end of row),
        # then the index bitstream: per token `lit` indices followed by one index for the run.
        tlen = struct.unpack_from("<I", b, hd["data"])[0]
        tp = hd["data"] + 4
        bp = tp + tlen
        bp += bp & 1
        bits = Bits(b, bp, little=True)
        bpp = hd["bpp"]
        cw = hd["x1"] - hd["x0"] + 1
        for y in range(hd["y0"], hd["y1"] + 1):
            x = hd["x0"]
            while True:
                lit, run = b[tp], b[tp + 1]
                tp += 2
                if lit == 0 and run == 0:
                    break
                idx = [bits.get(bpp) for _ in range(lit)]
                if run:
                    idx += [bits.get(bpp)] * run
                for i in idx:
                    o = (y * w + x) * 4
                    out[o:o + 4] = bytes(pal[i] if i < len(pal) else (255, 0, 255, 255))
                    x += 1
            if x - hd["x0"] != cw:
                raise ValueError(f"row {y}: {x - hd['x0']} px, expected {cw}")
    return w, h, bytes(out)


def to_image(b):
    from PIL import Image
    w, h, px = decode(b)
    return Image.frombytes("RGBA", (w, h), px)


def decode_sabm(b):
    """'sabm' container: "sabm", u8 type, u8 flag, u16 0, u16be w, u16be h, then either
    w*h*4 bytes of raw BGRA (premultiplication not applied), or an embedded ABMP/ABMR."""
    if b[:4] != b"sabm":
        raise ValueError("not sabm")
    w, h = struct.unpack_from(">HH", b, 8)
    if len(b) >= 12 + w * h * 4:
        px = bytearray(b[12:12 + w * h * 4])
        px[0::4], px[2::4] = px[2::4], px[0::4]  # BGRA -> RGBA
        return w, h, bytes(px)
    if b[12:15] == b"ABM":
        return decode(b[12:])
    raise ValueError(f"unknown sabm payload {b[12:16]!r}")


def any_to_image(b):
    """PIL image for ABM?/sabm data."""
    from PIL import Image
    w, h, px = decode_sabm(b) if b[:4] == b"sabm" else decode(b)
    return Image.frombytes("RGBA", (w, h), px)


def _to565(r, g, b):
    return (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)


def encode_abmp(rgba, w, h, max_entries=4096):
    """Encode RGBA pixels (bytes, w*h*4) as a raw 'ABMP' (RGB565 palette + 8-bit alpha).
    Exact palette; if there are too many colours, alpha and then colour precision is reduced."""
    px = [tuple(rgba[i:i + 4]) for i in range(0, w * h * 4, 4)]
    for alpha_step, col_shift in ((1, 0), (8, 0), (16, 0), (16, 1), (32, 2), (32, 3)):
        def key(p):
            r, g, b, a = p
            if a == 0:
                return None
            if col_shift:
                r, g, b = (r >> col_shift) << col_shift, (g >> col_shift) << col_shift, (b >> col_shift) << col_shift
            c = _to565(r, g, b)
            a = 255 if a == 255 else max(1, min(254, round(a / alpha_step) * alpha_step))
            return (c, a)
        keys = [key(p) for p in px]
        opaque = sorted({k[0] for k in keys if k and k[1] == 255})
        semi = sorted({k for k in keys if k and k[1] < 255})
        if 1 + len(opaque) + len(semi) <= max_entries:
            break
    else:
        raise ValueError("too many colours")
    # content rectangle (transparent margins)
    xs = [i % w for i, k in enumerate(keys) if k]
    ys = [i // w for i, k in enumerate(keys) if k]
    if not xs:
        xs, ys = [0], [0]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    top, left, bottom, right = y0, x0, h - 1 - y1, w - 1 - x1
    if max(top, left, bottom, right) > 255:
        top, left, bottom, right = min(top, 255), min(left, 255), min(bottom, 255), min(right, 255)
        x0, y0, x1, y1 = left, top, w - 1 - right, h - 1 - bottom
    A, B = 1 + len(opaque), len(semi)
    n = A + B
    bpp = 1
    while (1 << bpp) < n:
        bpp += 1
    index = {None: 0}
    for i, c in enumerate(opaque):
        index[(c, 255)] = 1 + i
    for i, k in enumerate(semi):
        index[k] = A + i
    out = bytearray(b"ABMP" + struct.pack(">4H", w, h, A, B) + bytes([top, left, bottom, right]))
    out += struct.pack(f">{len(opaque)}H", *opaque) + struct.pack(f">{len(semi)}H", *[k[0] for k in semi])
    out += bytes(k[1] for k in semi)
    if len(out) & 1:
        out += b"\0"
    acc = nbits = 0
    words = bytearray()
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            acc |= index[keys[y * w + x]] << nbits
            nbits += bpp
            while nbits >= 16:
                words += struct.pack(">H", acc & 0xffff)
                acc >>= 16
                nbits -= 16
    if nbits:
        words += struct.pack(">H", acc & 0xffff)
    return bytes(out + words)


def png_to_abmp(path, size=None):
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    if size and im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return encode_abmp(im.tobytes(), im.width, im.height)


def decode_smov(b):
    """'SMOV'+'ARGB' animation: u16 ?, u16 nframes @+0x0A, BE u32 frame offsets @+0x10, frames are ABM? images.
    'VM' = single-frame Unisoc RLE BMP with the 'B' replaced by 'V'. Returns list of PIL RGBA frames."""
    from PIL import Image
    if b[:2] == b"VM":
        import sprd_bmp
        return [sprd_bmp.to_image(b"B" + b[1:]).convert("RGBA")]
    if b[:8] != b"SMOV" + b"ARGB":
        raise ValueError(f"unknown animation {b[:8]!r}")
    n = struct.unpack_from(">H", b, 0x0a)[0]
    offs = list(struct.unpack_from(f">{n}I", b, 0x10)) + [len(b)]
    frames = []
    for i in range(n):
        w, h, px = decode(b[offs[i]:offs[i + 1]])
        frames.append(Image.frombytes("RGBA", (w, h), px))
    return frames
