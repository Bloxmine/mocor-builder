#!/bin/bash
# Build the write-capable loader (raw NAND, on-die ECC off, writes limited to blocks 317..636).
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/loader/t117_fdl"
make clean
make CC="clang --target=armv7a-none-eabi -fuse-ld=lld -Wno-unused-command-line-argument" OBJCOPY=llvm-objcopy \
     EXTRA_CFLAGS="-DNAND_CFG_B0=0 -DWITH_NAND_WRITE=1"
cp t117_fdl1.bin "$ROOT"/loaders/t117_fdl1_write.bin
ls -la "$ROOT"/loaders/t117_fdl1_write.bin
echo "OK: loader built"
