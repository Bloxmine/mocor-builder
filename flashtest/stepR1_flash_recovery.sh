#!/bin/bash
# mocor recovery, install: writes it as the boot-menu payload (block 605) and reads it back.
# Needs the boot0 with the key-0 hook (stepM1). Then: hold 0 while powering on.
# Back to the fpdoom-only payload: ./stepM_prepare.sh && ./stepM1_bootmenu.sh
. "$(dirname "$0")/common.sh"
python3 -I "$ROOT/tools/build_recovery.py" "$FT/recovery"
[ "$(ls "$FT"/recovery/payload_block*.bin | wc -l)" = 1 ] || { echo "payload needs more than 1 block: rebuild boot0 first"; exit 1; }
exec "$FT/boot_write.sh" "mocor recovery -> boot-menu payload (block 605)" 605 "$FT/recovery/payload_block605.bin"
