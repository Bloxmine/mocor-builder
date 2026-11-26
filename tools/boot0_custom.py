#!/usr/bin/env python3
"""Custom boot0 for the Nokia 235 4G (UMS9117), using a weakness in the boot ROM's signature check.

Boot ROM check (0xffff2788 -> 0xffff2648, used for FDL1 in download mode AND for boot0 from NAND):
  image  = DHTB header (0x200) + data (size at hdr+0x30) + sign header (0x60) + certificate
  sign header +0x28 = certificate offset (from the image start), +0x20 = certificate size
  cert type 1 ("key cert"):     [0]=1 [4]=bits [8]=e [0xc]=n  [0x10c]=sha256(data) [0x12c]=next key hash
                                [0x14c]=1 [0x150]=version [0x154]=signature
      -> sha256(cert[4:0x10c]) must equal the eFuse key hash (blocks 3..10, bit 31 of each word ignored)
  cert type 0 ("content cert"): [0]=0 [4]=bits [8]=e [0xc]=n  [0x10c]=sha256(data) [0x12c]=1 [0x130]=version
                                [0x134]=signature
      -> the key hash is computed but NEVER compared: any key is accepted.
  signature: RSA, big-endian, PKCS#1 v1.5 type 1 (00 01 ff.. 00) around the payload cert[0x10c:0x134] (type 0)
  or cert[0x10c:0x154] (type 1).
The custom T117 FDL1 uses exactly this (a type-0 cert with its own key over a zero-size image).
boot0 and later stages DO compare the key hash (boot0 0x7c02: against its own cert +0x12c), so the chain
is broken by patching boot0's code, not by re-signing the next stages.

usage:
  python3 -I tools/boot0_custom.py check IMAGE [--efuse-hash HEX]      # run the boot ROM check model
  python3 -I tools/boot0_custom.py build STOCK_BOOT0 KEY.pem OUT.bin [--patch skip-boot1-verify]
        [--menu-key 0 [--menu-block 605 --menu-count 1]]   # boot menu hook, see tools/bootmenu/hook.S
"""
import argparse, hashlib, struct, sys

HDR = 0x200
LOAD_LIMIT = 0x8000          # the boot ROM reads 32 KiB of boot0 from NAND
BASE = 0x6200                # boot0 / FDL1 load address

# boot0 patches: name -> (file offset, original bytes, new bytes, description)
PATCHES = {
    "skip-boot1-verify": (0x80b2 - BASE, bytes.fromhex("88b1"), bytes.fromhex("11e0"),
                          "boot0 0x80b2: 'cbz r0, run_boot1' after the secure-boot fuse test -> 'b run_boot1'"),
}


def rsa_public(sig, e, n, nb):
    return pow(int.from_bytes(sig, "big"), e, n).to_bytes(nb, "big")


def pkcs1_payload(m):
    """strip PKCS#1 v1.5 type-1 padding; None if malformed"""
    if m[:2] != b"\x00\x01":
        return None
    i = 2
    while i < len(m) and m[i] == 0xff:
        i += 1
    if i < 10 or i >= len(m) or m[i] != 0:
        return None
    return m[i + 1:]


def brom_check(img, efuse_hash=None, min_version=0):
    """Model of the boot ROM's image check. Returns (ok, reason)."""
    if img[:4] != b"DHTB" or struct.unpack_from("<I", img, 4)[0] != 1:
        return False, "no DHTB v1 header"
    size = struct.unpack_from("<I", img, 0x30)[0]
    sh = HDR + size
    cert_size, cert_off = struct.unpack_from("<QQ", img, sh + 0x20)
    if cert_size == 0 and cert_off == 0:
        return False, "cert empty"
    c = img[cert_off:]
    ctype, bits = c[0], struct.unpack_from("<I", c, 4)[0]
    nb = bits // 8
    e = int.from_bytes(c[8:12], "big")
    n = int.from_bytes(c[0xc:0xc + nb], "big")
    data_hash = hashlib.sha256(img[HDR:HDR + size]).digest()
    key_hash = hashlib.sha256(c[4:0xc + nb]).digest()
    if c[0x10c:0x12c] != data_hash:
        return False, "image hash mismatch"
    if ctype == 1:
        flag, ver = struct.unpack_from("<II", c, 0x14c)
        if flag != 1 or ver < min_version:
            return False, "rollback/flag check failed"
        if efuse_hash is None:
            return False, "type 1 needs the eFuse key hash"
        strip = lambda h: struct.pack("<8I", *(w & 0x7fffffff for w in struct.unpack("<8I", h)))
        if strip(key_hash) != strip(efuse_hash):
            return False, "key hash != eFuse hash (not HMD's key)"
        payload, sig = c[0x10c:0x154], c[0x154:0x154 + nb]
    elif ctype == 0:
        flag, ver = struct.unpack_from("<II", c, 0x12c)
        if flag != 1 or ver < min_version:
            return False, "rollback/flag check failed"
        # (the key hash is computed but not compared - the weakness)
        payload, sig = c[0x10c:0x134], c[0x134:0x134 + nb]
    else:
        return False, "cert type invalid"
    if pkcs1_payload(rsa_public(sig, e, n, nb)) != payload:
        return False, "signature check failed"
    return True, f"accepted (cert type {ctype}, {bits}-bit key, image {size:#x} bytes)"


def sign_type0(data_hash, version, key):
    pn = key.private_numbers()
    n, d = pn.public_numbers.n, pn.d
    nb = (n.bit_length() + 7) // 8
    payload = data_hash + struct.pack("<II", 1, version)
    m = b"\x00\x01" + b"\xff" * (nb - 3 - len(payload)) + b"\x00" + payload
    sig = pow(int.from_bytes(m, "big"), d, n).to_bytes(nb, "big")
    e = pn.public_numbers.e
    cert = struct.pack("<II", 0, nb * 8) + e.to_bytes(4, "big") + n.to_bytes(nb, "big") + payload + sig
    assert len(cert) == 0x134 + nb
    return cert


def thumb_bl(src, dst):
    """encode a Thumb-2 'bl dst' placed at src"""
    imm = dst - (src + 4)
    if not -(1 << 24) <= imm < (1 << 24) or imm & 1:
        raise ValueError("bl out of range")
    s = (imm >> 24) & 1
    i1, i2 = (imm >> 23) & 1, (imm >> 22) & 1
    j1, j2 = (1 - i1) ^ s, (1 - i2) ^ s
    hw1 = 0xF000 | s << 10 | (imm >> 12) & 0x3ff
    hw2 = 0xD000 | j1 << 13 | j2 << 11 | (imm >> 1) & 0x7ff
    return struct.pack("<HH", hw1, hw2)


# boot menu: "bl hook" replaces 'adds r0,r0,#2; str r0,[sp,#0x58]' in boot0's boot1 loader (see bootmenu/hook.S)
MENU_CALL = 0x8030
MENU_CALL_ORIG = bytes.fromhex("801c1690")
MENU_KEYS = {"0": 0x01, "7": 0x10, "3": 0x11}     # boot0 scans rows/cols 0-1 only; * = boot ROM download mode


def menu_hook(hook_addr, key_code, first, count):
    import armasm, os
    code, syms = armasm.assemble(os.path.join(os.path.dirname(os.path.abspath(__file__)), "bootmenu", "hook.S"))
    code = bytearray(code)
    p = syms["params"]
    if struct.unpack_from("<I", code, p)[0] != 0x1048:
        raise ValueError("hook.S params layout changed")
    struct.pack_into("<III", code, p + 4, key_code, first, count)
    return bytes(code), thumb_bl(MENU_CALL, hook_addr | 0)


def build(stock, key, patches, version=0xffffffff, menu=None):
    """menu = (key code, first block, block count) adds the boot-menu hook: with that key held at power-on,
    boot0 loads blocks first..first+count-1 instead of boot1 (to 0x80100000, entry 0x80100200)."""
    size = struct.unpack_from("<I", stock, 0x30)[0]
    data = bytearray(stock[HDR:HDR + size])
    applied = []
    for name in patches:
        off, orig, new, desc = PATCHES[name]
        o = off - HDR
        if bytes(data[o:o + len(orig)]) != orig:
            raise ValueError(f"patch {name}: unexpected bytes at {off:#x} - different boot0, refusing")
        data[o:o + len(new)] = new
        applied.append(desc)
    if menu:
        if "skip-boot1-verify" not in patches:
            raise ValueError("the boot menu needs skip-boot1-verify (the payload is not signed)")
        o = MENU_CALL - BASE - HDR
        if bytes(data[o:o + 4]) != MENU_CALL_ORIG:
            raise ValueError(f"boot menu: unexpected bytes at {MENU_CALL:#x} - different boot0, refusing")
        data += b"\0" * (-len(data) % 4)
        hook_addr = BASE + HDR + len(data)
        code, bl = menu_hook(hook_addr, *menu)
        data += code
        data[o:o + 4] = bl
        applied.append(f"boot menu: key code {menu[0]:#04x} -> blocks {menu[1]}..{menu[1] + menu[2] - 1} "
                       f"(hook at {hook_addr:#x}, called from {MENU_CALL:#x})")
    new_size = len(data)
    hdr = bytearray(stock[:HDR])
    struct.pack_into("<I", hdr, 0x30, new_size)
    sh = bytearray(stock[HDR + size:HDR + size + 0x60])
    if struct.unpack_from("<Q", sh, 0x10)[0] != size:
        raise ValueError("sign header layout unexpected")
    struct.pack_into("<Q", sh, 0x10, new_size)
    cert_off = HDR + new_size + 0x60
    cert = sign_type0(hashlib.sha256(bytes(data)).digest(), version, key)
    struct.pack_into("<QQ", sh, 0x20, len(cert), 0)
    struct.pack_into("<Q", sh, 0x28, cert_off)
    img = bytes(hdr) + bytes(data) + bytes(sh) + cert
    if len(img) > LOAD_LIMIT:
        raise ValueError(f"image is {len(img):#x} bytes, the boot ROM loads only {LOAD_LIMIT:#x}")
    return img, applied


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("image"); c.add_argument("--efuse-hash")
    b = sub.add_parser("build"); b.add_argument("stock"); b.add_argument("key"); b.add_argument("out")
    b.add_argument("--patch", action="append", default=[], choices=sorted(PATCHES))
    b.add_argument("--menu-key", choices=sorted(MENU_KEYS), help="add the boot menu hook with this key")
    b.add_argument("--menu-block", type=int, default=605); b.add_argument("--menu-count", type=int, default=1)
    a = ap.parse_args()
    if a.cmd == "check":
        ok, why = brom_check(open(a.image, "rb").read(), bytes.fromhex(a.efuse_hash) if a.efuse_hash else None)
        print(("ACCEPTED: " if ok else "REJECTED: ") + why)
        sys.exit(0 if ok else 1)
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_private_key(open(a.key, "rb").read(), password=None)
    menu = (MENU_KEYS[a.menu_key], a.menu_block, a.menu_count) if a.menu_key else None
    img, applied = build(open(a.stock, "rb").read(), key, a.patch, menu=menu)
    open(a.out, "wb").write(img)
    for d in applied:
        print("patched:", d)
    ok, why = brom_check(img)
    print(f"wrote {a.out} ({len(img):#x} bytes); boot ROM model: {'ACCEPTED' if ok else 'REJECTED'} - {why}")


if __name__ == "__main__":
    main()
