#!/usr/bin/env python3
"""Build an SDK app into an .APP package (sdk/include/sdk.h describes the format and the rules).

  python3 -I tools/build_app.py sdk/apps/hello OUT.APP
  python3 -I tools/build_app.py --all DIR        every app in sdk/apps -> DIR/<NAME>.APP
                                                 (DIR = the APPS folder on the memory card)
  python3 -I tools/build_app.py --wasm sdk/apps/demo OUT.wasm
                                                 the same sources for the browser simulator
                                                 (sdk/sim/host.c provides the API; Theme Studio runs it)

The app is compiled with -fropi and linked twice, at two different base addresses; the two images must be
byte-identical, which proves the code runs wherever the loader puts it. Writable data is refused. The
header records the code size, the entry point (app_main, placed first) and a CRC-32 the loader checks.

An optional app.json next to the sources describes the app: {"api": 1} selects the API version (0 = text
window, the default; 1 = canvas window with events; 2 = v1 + ticks, text width, blit, files; 3 = v2 +
network; 4 = v3 + TLS - see sdk/include/sdk.h).
"""
import json, os, struct, subprocess, sys, tempfile, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAGIC, HDR, MAX_API = 0x50504153, 32, 4
CFLAGS = ["-std=c11", "--target=armv7a-none-eabi", "-mcpu=cortex-a7", "-mthumb", "-mfloat-abi=soft", "-Os",
          "-ffreestanding", "-fno-builtin", "-nostdlib", "-fropi", "-mno-unaligned-access", "-ffunction-sections",
          "-Wall", "-Wextra", "-Werror", "-I", os.path.join(ROOT, "sdk", "include")]
LD = ("SECTIONS { . = %s; .text : { *(.text.app_main) *(.text .text.*) *(.rodata .rodata.*) }"
      " .data : { *(.data .data.* .bss .bss.* COMMON) }"
      " /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) } }\n")


def link(objs, base, td):
    lds, elf, binf = (os.path.join(td, "%s.%s" % (n, base)) for n in ("l.ld", "a.elf", "a.bin"))
    open(lds, "w").write(LD % base)
    subprocess.run(["ld.lld", "-T", lds, "-e", "app_main", "-o", elf] + objs, check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", "-j", ".text", elf, binf], check=True)
    sizes = subprocess.run(["llvm-size", "-A", elf], check=True, capture_output=True, text=True).stdout
    syms = {}
    for line in subprocess.run(["llvm-nm", elf], check=True, capture_output=True, text=True).stdout.splitlines():
        p = line.split()
        if len(p) == 3:
            syms[p[2]] = int(p[0], 16)
    return open(binf, "rb").read(), sizes, syms


WASM_CFLAGS = ["-std=c11", "--target=wasm32", "-O2", "-ffreestanding", "-fno-builtin", "-nostdlib",
               "-Wall", "-Wextra", "-Werror", "-I", os.path.join(ROOT, "sdk", "include")]


def app_api(src):
    mj = os.path.join(src, "app.json")
    api = json.load(open(mj)).get("api", 0) if os.path.exists(mj) else 0
    if not (isinstance(api, int) and 0 <= api <= MAX_API):
        raise SystemExit("%s: api must be 0..%d" % (mj, MAX_API))
    return api


def build_wasm(src, out):
    """Compile the app with sdk/sim/host.c for wasm32; exports sim_start / sim_event / sim_has_handler."""
    cs = sorted(os.path.join(src, f) for f in os.listdir(src) if f.endswith(".c"))
    cs.append(os.path.join(ROOT, "sdk", "sim", "host.c"))
    with tempfile.TemporaryDirectory() as td:
        objs = []
        for c in cs:
            o = os.path.join(td, os.path.basename(c) + ".wo")
            subprocess.run(["clang"] + WASM_CFLAGS + ["-c", c, "-o", o], check=True)
            objs.append(o)
        subprocess.run(["wasm-ld", "--no-entry", "--export-dynamic", "-z", "stack-size=65536",
                        "--initial-memory=1048576", "-o", out] + objs, check=True)
    print("%s: API v%d, browser build %d bytes -> %s" % (os.path.basename(src.rstrip("/")), app_api(src),
                                                         os.path.getsize(out), out))


def main():
    if sys.argv[1] == "--wasm":
        return build_wasm(sys.argv[2], sys.argv[3])
    if sys.argv[1] == "--all":
        apps = os.path.join(ROOT, "sdk", "apps")
        os.makedirs(sys.argv[2], exist_ok=True)
        for name in sorted(os.listdir(apps)):
            if os.path.isdir(os.path.join(apps, name)):
                build(os.path.join(apps, name), os.path.join(sys.argv[2], name.upper()[:8] + ".APP"))
        return
    build(sys.argv[1], sys.argv[2])


def build(src, out):
    api = app_api(src)
    cs = sorted(os.path.join(src, f) for f in os.listdir(src) if f.endswith(".c"))
    with tempfile.TemporaryDirectory() as td:
        objs = []
        for c in cs:
            o = os.path.join(td, os.path.basename(c) + ".o")
            subprocess.run(["clang"] + CFLAGS + ["-c", c, "-o", o], check=True)
            objs.append(o)
        a, sizes, syms = link(objs, "0x0", td)
        b, _, _ = link(objs, "0x81234560", td)
    for line in sizes.splitlines():
        if line.startswith(".data") and int(line.split()[1]):
            raise SystemExit("the app has writable data (.data/.bss): not allowed - use api->alloc")
    if a != b:
        raise SystemExit("the app is not position independent (its bytes depend on the load address) - "
                         "avoid static tables of pointers")
    if syms.get("app_main") != 0:
        raise SystemExit("app_main must come first")
    hdr = struct.pack("<IHHIII12x", MAGIC, HDR, api, len(a), 1, zlib.crc32(a) & 0xffffffff)
    open(out, "wb").write(hdr + a)
    print("%s: API v%d, %d bytes of code, position independent (checked), crc32 %08x -> %s"
          % (os.path.basename(src.rstrip("/")), api, len(a), zlib.crc32(a) & 0xffffffff, out))


if __name__ == "__main__":
    main()
