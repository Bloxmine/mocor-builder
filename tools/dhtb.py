#!/usr/bin/env python3
"""Check DHTB images in a raw NAND dump: size, signature header, SHA-256 integrity.
Port of verify_image() from spreadtrum_flash/fphelper_t117/fwcrypto.c (hash part only)."""
import hashlib, struct, sys

def u32(d, o):
    return struct.unpack_from("<I", d, o)[0]

def check(d, off):
    if d[off:off + 4] != b"DHTB" or u32(d, off + 4) != 1:
        return None
    size = u32(d, off + 0x30)
    if size == 0 or size > 0x2000000 or size & 3:
        return f"{off:#09x}: DHTB, implausible size {size:#x}"
    sh = off + 0x200 + size
    sign_size, sign_offs = u32(d, sh + 0x20), u32(d, sh + 0x28)
    sd = off + sign_offs
    if sign_offs != 0x200 + size + 0x60:
        return f"{off:#09x}: DHTB size {size:#x}, no/odd signature header (offs {sign_offs:#x})"
    sign_type, key_bits = u32(d, sd), u32(d, sd + 4)
    h = hashlib.sha256(d[off + 0x200:off + 0x200 + size]).digest()
    ok = h == d[sd + 0x10c:sd + 0x10c + 32]
    return (f"{off:#09x}: DHTB size {size:#x} ({size/1048576:.1f} MiB), sign_type {sign_type}, "
            f"key {key_bits} bits, hash {'OK' if ok else 'MISMATCH'}")

def main():
    d = open(sys.argv[1], "rb").read()
    o = d.find(b"DHTB")
    while o >= 0:
        r = check(d, o)
        if r:
            print(r)
        o = d.find(b"DHTB", o + 4)

if __name__ == "__main__":
    main()
