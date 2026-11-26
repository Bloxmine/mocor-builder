#!/usr/bin/env python3
"""Assemble a small position-independent ARM/Thumb .S file to raw bytes with clang + ld.lld + llvm-objcopy
(the same tools that build the loader). Returns the .text section and the symbol table."""
import os, shutil, subprocess, tempfile


def _tool(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    raise SystemExit(f"need one of {', '.join(names)} (clang/llvm) to assemble the boot-menu code")


def assemble(src):
    clang = _tool("clang")
    objcopy = _tool("llvm-objcopy")
    nm = _tool("llvm-nm")
    lld = _tool("ld.lld")
    with tempfile.TemporaryDirectory() as td:
        obj, raw = os.path.join(td, "a.o"), os.path.join(td, "a.bin")
        subprocess.run([clang, "--target=armv7a-none-eabi", "-mcpu=cortex-a7", "-c", src, "-o", obj], check=True)
        # link (at address 0) so that branches between labels are resolved; the code is position-independent
        elf = os.path.join(td, "a.elf")
        subprocess.run([lld, "--image-base=0", "-Ttext=0", "-e", "0", obj, "-o", elf], check=True)
        subprocess.run([objcopy, "-O", "binary", "-j", ".text", elf, raw], check=True)
        syms = {}
        for line in subprocess.run([nm, elf], check=True, capture_output=True, text=True).stdout.splitlines():
            parts = line.split()
            if len(parts) == 3:
                syms[parts[2]] = int(parts[0], 16)
        return open(raw, "rb").read(), syms
