#!/bin/bash
# Boot menu, install: payload (block 605+) and boot0 with the menu hook (blocks 0 and 1), then read-back.
# Normal power-on is unchanged. Hold 0 while powering on -> the payload runs (fpdoom from the SD card).
# Undo: ./stepM0_remove_bootmenu.sh (the custom boot0 without the hook; the payload block may stay)
. "$(dirname "$0")/common.sh"
D="$FT/bootmenu"
[ -f "$D/boot0_block0.bin" ] || { echo "run ./stepM_prepare.sh first"; exit 1; }
args=()
for f in "$D"/payload_block*.bin; do b=${f##*payload_block}; args+=("${b%.bin}" "$f"); done
exec "$FT/boot_write.sh" "Boot menu: payload + boot0 with the key-0 hook" "${args[@]}" \
     0 "$D/boot0_block0.bin" 1 "$D/boot0_block1.bin"
