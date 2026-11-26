#!/usr/bin/env python3
"""Text resources (type 3) of the sres0001 container.

Per module, type-3 data starts with one {u32 table_off, u32 ?} pair per UI language
(12 on the Nokia 235 4G). table_off (relative to the module) points at `count` u32 string offsets.
A string is either
  - Latin-1, NUL-terminated (padded to 4 bytes), or
  - 0x80 0x00 <u16le byte length> <UTF-16LE text>   (used when characters outside Latin-1 are needed).
"""
import struct


def decode_string(b, p):
    if b[p] == 0x80:
        n = struct.unpack_from("<H", b, p + 2)[0]
        return b[p + 4:p + 4 + n].decode("utf-16-le", "replace")
    e = b.index(b"\0", p)
    return b[p:e].decode("latin-1")


def module_strings(d, module_off, type_entry, nlang):
    """Return list of lists: strings[id][lang]."""
    o, c, s = type_entry
    o &= 0xffffff
    if not c or not s:
        return []
    base = module_off + o
    tables = [struct.unpack_from("<I", d, base + 8 * l)[0] for l in range(nlang)]
    out = []
    for i in range(c):
        row = []
        for t in tables:
            p = module_off + struct.unpack_from("<I", d, module_off + t + 4 * i)[0]
            row.append(decode_string(d, p))
        out.append(row)
    return out


def encode_string(text):
    """Encode like the stock tool: Latin-1 + NUL (padded to 4), or 80 00 <u16le len> UTF-16LE (padded to 4)."""
    try:
        b = text.encode("latin-1") + b"\0"
        if b[:1] == b"\x80":
            raise UnicodeEncodeError("latin-1", text, 0, 1, "0x80 marker")
    except UnicodeEncodeError:
        u = text.encode("utf-16-le")
        b = b"\x80\x00" + struct.pack("<H", len(u)) + u + b"\0\0"
    return b + b"\0" * (-len(b) % 4)
