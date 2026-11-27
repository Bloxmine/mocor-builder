#!/usr/bin/env python3
"""Recover the SC2720 analog-codec register/bit map from the MOCOR kernel image.

The codec driver in the firmware is built from tiny read-modify-write stubs, one per bit or field,
each going through adi_phy.c's locked analog-die accessors:

    push {r4,lr}; ldr r4,=<reg>; mov r0,r4; bl ADI_read(reg)
    orr|bic|and r1, r0, #<mask>
    mov r0,r4; pop.w {r4,lr}; b.w ADI_write(reg,val)

so (register, operation, mask) can be recovered mechanically. A stub that reaches ADI_write SETs,
CLEARs or MASKs; one that returns after the `and` is a bit TEST.

ADI_read  = 0x80c82ae4  (locked wrapper, asserts ADI_IS_Analogdie_reg(addr), adi_phy.c:102)
ADI_write = 0x80c82b10  (adi_phy.c:146)

Needs llvm-objcopy and llvm-objdump. The disassembly is Thumb-2: only the vector table and early
startup in this image are ARM.

usage: python3 -I research/codecmap.py [extracted/partitions/10_ps_kernel.bin]
"""
import collections, os, re, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import litpool  # noqa: E402

ADI_READ, ADI_WRITE = 0x80C82AE4, 0x80C82B10
BASE = litpool.BASE_KERNEL
ADI_LO, ADI_HI = 0x40608000, 0x40609000

# Only regions ANCHORED by an audio source-file or audio identifier string are used. Picking a window
# because it is dense in 0x40608xxx accesses is not enough: the block at file 0x01c400, which looks
# just as dense, references diag.c and bounds-checks its argument to 6000..9700 (millivolts), so it is
# a charger/ADC path, not audio. Re-derive this list with:
#   python3 -I research/litpool.py <image> --anchor 'aud|codec|vbc|apm|dai'
# and keep only genuine audio hits - the NAS "msg_codec" paths and wl1c_gapManager/dmwggapmanage are
# false positives of that regex.
BLOCKS = ((0x000B00, 0x001000, "vbc (sprd_vbc_switch_arm_ctl)"),
          (0x02E100, 0x02E400, "_sprd_codec_ap_dc_calibration"),
          (0x02FB00, 0x030900, "sprd_codec_state_v0 (SC2720)"),
          (0x0EB900, 0x0EC300, "audio"),
          (0x253F00, 0x254A00, "audio_api.c / AUDIO_Get_PhoneInfo"))
KIND = {"orr": "SET", "bic": "CLEAR", "and": "MASK", "eor": "TOGGLE"}


def disasm(path, off, length, td, base=BASE):
    """(vaddr, mnemonic) for a slice of the image, disassembled as Thumb-2 (base: the image's load address)."""
    raw, obj = os.path.join(td, "slice.bin"), os.path.join(td, "slice.o")
    with open(path, "rb") as f:
        f.seek(off)
        open(raw, "wb").write(f.read(length))
    subprocess.run(["llvm-objcopy", "-I", "binary", "-O", "elf32-littlearm", raw, obj], check=True)
    out = subprocess.run(["llvm-objdump", "-D", "--triple=thumbv7a-none-eabi", "--no-show-raw-insn",
                          "--section=.data", "--adjust-vma=%d" % (base + off), obj],
                         check=True, capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        m = re.match(r"^([0-9a-f]{8}):\s+(.*?)(?:\s+@.*)?$", line.strip())
        if m:
            rows.append((int(m.group(1), 16), m.group(2).strip()))
    return rows


def main():
    img = sys.argv[1] if len(sys.argv) > 1 else "extracted/partitions/10_ps_kernel.bin"
    d, w = litpool.load(img)
    lit = dict(litpool.all_literals(d, w))		# file offset of the LDR -> constant loaded
    found = []
    with tempfile.TemporaryDirectory() as td:
        for lo, hi, name in BLOCKS:
            rows = disasm(img, lo, hi - lo, td)
            for i, (va, ins) in enumerate(rows):
                if not re.match(r"ldr\s+r\d+,\s*\[pc", ins):
                    continue
                reg = lit.get(va - BASE)
                if reg is None or not ADI_LO <= reg < ADI_HI:
                    continue
                op, rd, wr = None, False, False
                for _, t in rows[i + 1:i + 40]:
                    if t.startswith("push"):		# next function: this stub only read
                        break
                    rd |= ("%x" % ADI_READ) in t
                    if ("%x" % ADI_WRITE) in t:
                        wr = True
                        break
                    m = re.match(r"(orr|bic|and|eor)\s+r\d+,\s*r0,\s*#(0x[0-9a-f]+|\d+)", t)
                    if m and op is None:
                        op = (m.group(1), int(m.group(2), 0))
                if rd:
                    found.append((reg, op, wr, name, va))

    print("%-12s %-16s %-30s %s" % ("register", "operation", "block", "stub"))
    bits = collections.Counter()
    for reg, op, wr, name, va in sorted(found, key=lambda t: (t[0], t[4])):
        o = "%-6s %#x" % (KIND[op[0]] if wr else "TEST", op[1]) if op else \
            ("write value" if wr else "read")
        print("  %#010x  %-16s %-30s @%#010x" % (reg, o, name, va))
        bits[reg] += 1
    print("\n%d accessor stubs over %d distinct registers" % (len(found), len(bits)))
    for r, k in sorted(bits.items()):
        print("   %#010x  %d" % (r, k))


if __name__ == "__main__":
    main()
