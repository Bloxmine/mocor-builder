#!/bin/bash
# Boot menu diagnostic: rewrite ONLY the payload block (605) with a version that flashes the screen backlight
# 3 times (then stays lit) before starting fpdoom's SD loader. boot0 is not touched.
# Then: hold 0 + power on.  Flashes -> the key works and the payload runs (the problem is later: SD loader).
#                           No flashes, normal boot -> boot0 did not see the key.
# Back to the normal payload: ./stepM_prepare.sh && ./stepM1_bootmenu.sh (or leave it; it is harmless)
. "$(dirname "$0")/common.sh"
D="$FT/bootmenu-diag"; rm -rf "$D"
python3 -I "$ROOT/tools/boot_payload.py" --iram "$ROOT/fpdoom-release/sdboot_t117.bin" --blink 3 "$D"
exec "$FT/boot_write.sh" "Boot menu diagnostic: blinking payload (block 605 only)" 605 "$D/payload_block605.bin"
