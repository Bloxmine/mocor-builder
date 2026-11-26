#!/bin/bash
# Build the BOOT-CHAIN loader variant: like t117_fdl1_write.bin, but it may also write boot0/boot1
# (blocks 0..2) and the kernel (blocks 205..316). Only used by the stepB* scripts.
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/loader/t117_fdl"
make clean
make CC="clang --target=armv7a-none-eabi -fuse-ld=lld -Wno-unused-command-line-argument" OBJCOPY=llvm-objcopy \
     EXTRA_CFLAGS="-DNAND_CFG_B0=0 -DWITH_NAND_WRITE=1 -DWITH_BOOT_WRITE=1"
cp t117_fdl1.bin "$ROOT"/loaders/t117_fdl1_boot.bin
make clean >/dev/null
ls -la "$ROOT"/loaders/t117_fdl1_boot.bin
echo "OK: boot-chain loader built"
