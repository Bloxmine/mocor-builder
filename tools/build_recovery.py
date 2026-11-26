#!/usr/bin/env python3
"""Build mocor recovery (recovery/), the boot menu that the custom boot0 starts when 0 is held at power-on.

Output (OUT_DIR, default flashtest/recovery/):
  payload.bin                 the image (DHTB header, linked at 0x80100000, entry +0x200) with data blobs:
                                PINM  pinmap.bin  (your firmware's pin table, made by fphelper_t117)
                                KEYM  keymap.bin  (your firmware's keypad map, made by fphelper_t117)
                                SDBT  fpdoom's sdboot_t117.bin, DRAM init skipped ("Run from SD card")
                              The same file runs over USB: spd_dump fdl t117_fdl1.bin 0x6200 fdl payload.bin 0x80100000
  payload_block605.bin ...    raw NAND blocks for flashing (see flashtest/stepR*)

The blobs are your phone's data and are never committed (flashtest/recovery/ is gitignored).

usage: python3 -I tools/build_recovery.py [OUT_DIR] [--pinmap F] [--keymap F] [--sdboot F] [--block 605]
"""
import argparse, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "recovery")
sys.path.insert(0, HERE)
import boot_payload, unlock_chain  # noqa: E402

BASE = 0x80100000
CFLAGS = ["--target=armv7a-none-eabi", "-mcpu=cortex-a7", "-mthumb", "-mfloat-abi=soft", "-Os",
          "-ffreestanding", "-fno-builtin", "-nostdlib", "-mno-unaligned-access", "-ffunction-sections",
          "-fdata-sections", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter"]


def tool(name):
    p = shutil.which(name)
    if not p:
        raise SystemExit(f"need {name} (clang/lld/llvm)")
    return p


def compile_image():
    with tempfile.TemporaryDirectory() as td:
        objs = []
        for f in ("start.S", "hw.c", "main.c", "init.c", "nand.c", "sd.c", "fp/sdio.c", "fp/microfat.c", "fp/fatfile.c"):
            o = os.path.join(td, f + ".o")
            o = os.path.join(td, f.replace("/", "_") + ".o")
            extra = ["-I", os.path.join(SRC, "fp"), "-DFAT_WRITE=1", "-DSDIO_VERBOSE=0", "-DLIBC_SDIO=3"] \
                if f.startswith("fp/") or f in ("sd.c", "init.c") else []
            if f.startswith("fp/"):
                extra += ["-Wno-sign-compare", "-Wno-unused-parameter", "-Wno-unused-function", "-Wno-pedantic",
                          "-Wno-unused-variable", "-Wno-implicit-fallthrough"]
            subprocess.run([tool("clang")] + CFLAGS + extra + ["-c", os.path.join(SRC, f), "-o", o], check=True)
            objs.append(o)
        elf = os.path.join(td, "recovery.elf")
        subprocess.run([tool("ld.lld"), "-T", os.path.join(SRC, "recovery.ld"), "--gc-sections",
                        "-o", elf] + objs, check=True)
        raw = os.path.join(td, "recovery.bin")
        subprocess.run([tool("llvm-objcopy"), "-O", "binary", "-j", ".text", elf, raw], check=True)
        syms = {}
        for line in subprocess.run([tool("llvm-nm"), elf], check=True, capture_output=True, text=True).stdout.splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        img = open(raw, "rb").read()
    if syms.get("_start") != BASE or syms.get("blob_table") != BASE + 0x100 or img[:4] != b"DHTB":
        raise SystemExit("recovery image layout unexpected")
    if syms["_image_end"] - BASE != len(img):
        raise SystemExit("objcopy size mismatch")
    if syms["_bss_start"] < BASE + 0x200000:
        raise SystemExit("BSS too close to the image")
    return bytearray(img)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", default=os.path.join(ROOT, "flashtest", "recovery"))
    ap.add_argument("--pinmap", default=os.path.join(ROOT, "research", "fphelper", "pinmap.bin"))
    ap.add_argument("--keymap", default=os.path.join(ROOT, "research", "fphelper", "keymap.bin"))
    ap.add_argument("--sdboot", default=os.path.join(ROOT, "fpdoom-release", "sdboot_t117.bin"))
    ap.add_argument("--block", type=int, default=605)
    a = ap.parse_args()

    img = compile_image()
    code_size = len(img)
    blobs = []
    for tag, path in (("PINM", a.pinmap), ("KEYM", a.keymap), ("SDBT", a.sdboot)):
        if not os.path.exists(path):
            print(f"warning: {path} missing - '{tag}' left out")
            continue
        data = bytearray(open(path, "rb").read())
        if tag == "SDBT":
            off, orig, new = boot_payload.SDBOOT_SDRAM
            if data[off:off + len(orig)] != orig:
                raise SystemExit("sdboot_t117.bin: unexpected bytes at the DRAM init call (different version)")
            data[off:off + len(new)] = new
        if tag == "KEYM" and len(data) != 128:
            raise SystemExit("keymap.bin must be 64 x int16")
        img += b"\0" * (-len(img) % 16)
        blobs.append((tag, len(img), len(data)))
        img += data
    img += b"\0" * (-len(img) % 16)
    if len(blobs) > (0x100 - 8) // 12:
        raise SystemExit("too many blobs")
    table = struct.pack("<4sI", b"MRCV", len(blobs)) + b"".join(
        struct.pack("<4sII", t.encode(), o, n) for t, o, n in blobs)
    img[0x100:0x100 + len(table)] = table
    struct.pack_into("<I", img, 0x30, len(img) - 0x200)

    n = -(-len(img) // boot_payload.BLOCK)
    if a.block < boot_payload.FIRST or a.block + n - 1 > boot_payload.LAST:
        raise SystemExit(f"needs {n} block(s) from {a.block}: outside {boot_payload.FIRST}..{boot_payload.LAST}")
    if os.path.isdir(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)
    open(os.path.join(a.out, "payload.bin"), "wb").write(img)
    padded = bytes(img) + b"\xff" * (n * boot_payload.BLOCK - len(img))
    for i in range(n):
        open(os.path.join(a.out, f"payload_block{a.block + i}.bin"), "wb").write(
            unlock_chain.pages(padded[i * boot_payload.BLOCK:(i + 1) * boot_payload.BLOCK]))
    print(f"recovery: code {code_size:#x} bytes, blobs: " + ", ".join(f"{t} {s:#x}" for t, _, s in blobs))
    print(f"payload {len(img):#x} bytes -> {n} block(s) {a.block}..{a.block + n - 1} in {a.out}/")
    if n != 1:
        print(f"NOTE: boot0 loads 1 block; rebuild boot0 with --menu-count {n} (stepM_prepare.sh)")


if __name__ == "__main__":
    main()
