#!/bin/bash
# Boot-chain test 1: write the custom boot0 (HMD code, boot1 check skipped, signed with YOUR key) to BOTH
# boot0 copies. If the phone then boots normally, the boot ROM accepted a boot0 signed with our own key.
# Undo: ./stepB0_restore_boot.sh
. "$(dirname "$0")/common.sh"
exec "$FT/boot_write.sh" "Boot-chain test 1: custom boot0 (blocks 0 and 1)" 0 "$FT/boot/boot0_block0.bin" 1 "$FT/boot/boot0_block1.bin"
