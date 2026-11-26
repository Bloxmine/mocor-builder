#!/usr/bin/env python3
"""Decoder for Unisoc/Spreadtrum RLE BMPs (BITMAPINFOHEADER, compression 0x1003 = RLE + RGB565 bitfields).

Row stream: tokens [lit:u8][run:u8][lit x pixel:u16le][color:u16le]; token 00 00 = end of row.
`lit` literal pixels are followed by a run of `run` pixels of `color`.
"""
import struct


def rgb565(c):
    r, g, b = c >> 11 & 31, c >> 5 & 63, c & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def decode(b):
    """Return (w, h, rows) with rows top-down as lists of RGB565 ints, or raise ValueError."""
    if b[:2] != b"BM":
        raise ValueError("not BMP")
    off = struct.unpack_from("<I", b, 10)[0]
    w, h = struct.unpack_from("<ii", b, 18)
    bpp, comp = struct.unpack_from("<HI", b, 28)
    if bpp != 16:
        raise ValueError(f"bpp {bpp}")
    p, rows = off, []
    if comp == 3:  # plain bitfields, rows padded to 4 bytes
        stride = (w * 2 + 3) & ~3
        for y in range(abs(h)):
            rows.append(list(struct.unpack_from(f"<{w}H", b, off + y * stride)))
    elif comp == 0x1003:
        for y in range(abs(h)):
            row = []
            while True:
                lit, run = b[p], b[p + 1]
                p += 2
                if lit == 0 and run == 0:
                    break
                row += struct.unpack_from(f"<{lit}H", b, p)
                p += 2 * lit
                color = struct.unpack_from("<H", b, p)[0]
                p += 2
                row += [color] * run
            if len(row) != w:
                raise ValueError(f"row {y}: {len(row)} px, expected {w}")
            rows.append(row)
    else:
        raise ValueError(f"compression {comp:#x}")
    if h > 0:
        rows.reverse()  # BMP is bottom-up
    return w, abs(h), rows


def to_image(b):
    from PIL import Image
    w, h, rows = decode(b)
    im = Image.new("RGB", (w, h))
    im.putdata([rgb565(c) for row in rows for c in row])
    return im


def encode(rgb_rows, w, h):
    """Encode rows (top-down lists of RGB565 ints) as a Unisoc RLE BMP (compression 0x1003, bottom-up)."""
    body = bytearray()
    for row in reversed(rgb_rows):
        x = 0
        while x < w:
            # literal pixels until a run of >= 3 identical pixels starts (max 255 each)
            lit = []
            while x < w and len(lit) < 255:
                r = 1
                while x + r < w and r < 255 and row[x + r] == row[x]:
                    r += 1
                if r >= 3:
                    break
                lit.append(row[x])
                x += 1
            run, color = 0, 0
            if x < w:
                color = row[x]
                while x < w and run < 255 and row[x] == color:
                    run += 1
                    x += 1
            if run == 0 and lit:  # token needs a run colour; borrow the last literal as a run of 1
                color = lit.pop()
                run = 1
            body += bytes([len(lit), run]) + struct.pack(f"<{len(lit)}H", *lit) + struct.pack("<H", color)
        body += b"\0\0"
    off = 0x42
    hdr = b"BM" + struct.pack("<IHHI", off + len(body), 0, 0, off)
    info = struct.pack("<IiiHHIIiiII", 0x28, w, h, 1, 16, 0x1003, len(body), 0xb12, 0xb12, 0, 0)
    masks = struct.pack("<III", 0xf800, 0x07e0, 0x001f)
    return hdr + info + masks + bytes(body)


def from_image(im):
    """PIL image -> Unisoc RLE BMP bytes (RGB565)."""
    im = im.convert("RGB")
    w, h = im.size
    px = list(im.getdata())
    rows = [[(r >> 3) << 11 | (g >> 2) << 5 | (b >> 3) for r, g, b in px[y * w:(y + 1) * w]] for y in range(h)]
    return encode(rows, w, h)
