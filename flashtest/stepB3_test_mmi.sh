#!/bin/bash
# Boot-chain test 3: the one-letter MMI change that boot-looped before (block 330). If the phone now boots,
# the chain is open: unsigned code runs. Undo: ./stepU_undo_mmi.sh (normal loader) or this block's original.
. "$(dirname "$0")/common.sh"
exec "$FT/boot_write.sh" "Boot-chain test 3: modified MMI app (block 330)" 330 "$FT/boot/mmitest_block330.bin"
