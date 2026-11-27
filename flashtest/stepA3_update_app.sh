#!/bin/bash
# App SDK: write a new build of the app into block 413 only (the menu entry already points at it,
# from ./stepA2_sdk_hello.sh). Undo of everything stays ./stepA0_undo_sdk.sh.
. "$(dirname "$0")/common.sh"
[ -f "$FT/sdk/src_413.bin" ] || { echo "run ./stepA1_read_mmi.sh and ./stepA2_sdk_hello.sh first"; exit 1; }
python3 -I "$ROOT/tools/build_sdk_m1.py" --app-only || exit 1
[ "$(stat -c %s "$FT/sdk/new_413.bin")" = 135168 ] || { echo "bad size: new_413.bin"; exit 1; }
banner "App SDK: update the app (MMI block 413 only)"
read -r -p "Write MMI block 413? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT/sdk/rb_413.bin"
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 write_data $((0xf2000000 | (413 * 64))) 0 0x21000 "$FT/sdk/new_413.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((413 * 0x21000)) 0x21000 "$FT/sdk/rb_413.bin" || true
python3 -I "$FT/verify.py" "$FT/sdk/rb_413.bin" "$FT/sdk/new_413.bin" && { done_msg; echo "Then open Air Strike."; } \
  || echo "NOT verified - do not boot; run the script again, or ./stepA0_undo_sdk.sh"
