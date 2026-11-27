#!/bin/bash
# App SDK M1, step 2: put the hello app at 0x88c00000 (NAND block 413, blank) and point the main menu's
# Air Strike entry at it (blocks 330 and 367: four handler words). Run ./stepA1_read_mmi.sh first.
# (Block 413 is factory-blank, like every unused block of the partition: 0xff data with its ECC.)
# Expected: choosing Air Strike opens a window titled HELLO with "Back" on the right softkey; the red key
# returns to the home screen. If selecting it crashes instead, the appended code isn't paged in - undo
# with ./stepA0_undo_sdk.sh. Nothing changes at boot, so the phone keeps booting either way.
. "$(dirname "$0")/common.sh"
for b in 330 366 367 413; do [ -f "$FT/sdk/cur_$b.bin" ] || { echo "run ./stepA1_read_mmi.sh first"; exit 1; }; done
python3 -I "$ROOT/tools/build_sdk_m1.py" || exit 1
for f in new_413 new_330 new_367 src_413 src_330 src_367; do
  [ "$(stat -c %s "$FT/sdk/$f.bin")" = 135168 ] || { echo "bad size: $f.bin"; exit 1; }
done
banner "App SDK M1: write the hello app (block 413) and the Air Strike menu entry (blocks 330, 367)"
echo "Order: 413 (app) first, then 330, then 367. Stopping half-way is harmless: the menu only uses the"
echo "new handler once block 367 is written, and the app block is unreferenced until then."
read -r -p "Write MMI blocks 413, 330, 367? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/sdk/rb_*.bin
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 write_data $((0xf2000000 | (413 * 64))) 0 0x21000 "$FT/sdk/new_413.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((413 * 0x21000)) 0x21000 "$FT/sdk/rb_413.bin" \
  blk_size 0x840 write_data $((0xf2000000 | (330 * 64))) 0 0x21000 "$FT/sdk/new_330.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((330 * 0x21000)) 0x21000 "$FT/sdk/rb_330.bin" \
  blk_size 0x840 write_data $((0xf2000000 | (367 * 64))) 0 0x21000 "$FT/sdk/new_367.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((367 * 0x21000)) 0x21000 "$FT/sdk/rb_367.bin" || true
ok=1
python3 -I "$FT/verify.py" "$FT/sdk/rb_413.bin" "$FT/sdk/new_413.bin" || ok=0
python3 -I "$FT/verify.py" "$FT/sdk/rb_330.bin" "$FT/sdk/new_330.bin" || ok=0
python3 -I "$FT/verify.py" "$FT/sdk/rb_367.bin" "$FT/sdk/new_367.bin" || ok=0
[ $ok = 1 ] && { done_msg; echo "Then open the menu and choose Air Strike."; } \
  || echo "NOT all blocks verified - do not boot; run the script again, or ./stepA0_undo_sdk.sh, or paste the output"
