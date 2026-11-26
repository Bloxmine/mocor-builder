#!/bin/bash
# Undo for the boot menu: write back the custom boot0 WITHOUT the hook (the one stepB1 installed).
# (Fully stock: ./stepB0_restore_boot.sh)
. "$(dirname "$0")/common.sh"
[ -f "$FT/boot/boot0_block0.bin" ] || { echo "missing $FT/boot/boot0_block0.bin - run ./stepB_prepare.sh first"; exit 1; }
exec "$FT/boot_write.sh" "Remove the boot menu (custom boot0 without the hook)" 0 "$FT/boot/boot0_block0.bin" 1 "$FT/boot/boot0_block1.bin"
