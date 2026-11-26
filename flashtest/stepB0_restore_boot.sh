#!/bin/bash
# Undo for the boot-chain tests: original boot0 (0, 1), boot1 (2), kernel (214) and MMI (330) from your dump.
. "$(dirname "$0")/common.sh"
exec "$FT/boot_write.sh" "Restore the original boot chain" 0 "$FT/boot/orig_boot0_block0.bin" 1 "$FT/boot/orig_boot0_block1.bin" 2 "$FT/boot/orig_boot1_block2.bin" 214 "$FT/boot/orig_kernel_block214.bin" 330 "$FT/orig_mmi_block330.bin"
