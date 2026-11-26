#!/usr/bin/env python3
"""Assemble a small position-independent ARM/Thumb .S file to raw bytes with clang + llvm-objcopy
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
    with tempfile.TemporaryDirectory() as td:
        obj, raw = os.path.join(td, "a.o"), os.path.join(td, "a.bin")
        subprocess.run([clang, "--target=armv7a-none-eabi", "-mcpu=cortex-a7", "-c", src, "-o", obj], check=True)
        subprocess.run([objcopy, "-O", "binary", "-j", ".text", obj, raw], check=True)
        syms = {}
        for line in subprocess.run([nm, obj], check=True, capture_output=True, text=True).stdout.splitlines():
            parts = line.split()
            if len(parts) == 3:
                syms[parts[2]] = int(parts[0], 16)
        return open(raw, "rb").read(), syms
