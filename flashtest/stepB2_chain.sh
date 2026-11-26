#!/bin/bash
# Boot-chain test 2: boot1 skips the kernel check (block 2), the kernel skips the app check (block 214).
# Only after test 1 booted. Undo: ./stepB0_restore_boot.sh
. "$(dirname "$0")/common.sh"
exec "$FT/boot_write.sh" "Boot-chain test 2: boot1 + kernel patches (blocks 2 and 214)" 2 "$FT/boot/boot1_block2.bin" 214 "$FT/boot/kernel_block214.bin"
