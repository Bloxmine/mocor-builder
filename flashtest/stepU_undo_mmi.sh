#!/bin/bash
# Put every MMI app block we ever changed back to the original (from the backup). Safe to run any time.
. "$(dirname "$0")/common.sh"
S330="$FT/orig_mmi_block330.bin"; [ "$(stat -c %s "$S330")" = 135168 ] || { echo "bad size: $S330"; exit 1; }
S358="$FT/orig_mmi_block358.bin"; [ "$(stat -c %s "$S358")" = 135168 ] || { echo "bad size: $S358"; exit 1; }
S366="$FT/orig_mmi_block366.bin"; [ "$(stat -c %s "$S366")" = 135168 ] || { echo "bad size: $S366"; exit 1; }
S367="$FT/orig_mmi_block367.bin"; [ "$(stat -c %s "$S367")" = 135168 ] || { echo "bad size: $S367"; exit 1; }
S408="$FT/orig_mmi_block408.bin"; [ "$(stat -c %s "$S408")" = 135168 ] || { echo "bad size: $S408"; exit 1; }
banner "Undo: original MMI app blocks 330, 358, 366, 367, 408"
read -r -p "Write MMI app blocks 330, 358, 366, 367, 408? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/rb_mmi_*.bin
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 write_data 0xf2005280 0 0x21000 "$S330" \
  blk_size 0x840 read_flash 0xf0000001 0x2a8a000 0x21000 "$FT/rb_mmi_330.bin" \
  blk_size 0x840 write_data 0xf2005980 0 0x21000 "$S358" \
  blk_size 0x840 read_flash 0xf0000001 0x2e26000 0x21000 "$FT/rb_mmi_358.bin" \
  blk_size 0x840 write_data 0xf2005b80 0 0x21000 "$S366" \
  blk_size 0x840 read_flash 0xf0000001 0x2f2e000 0x21000 "$FT/rb_mmi_366.bin" \
  blk_size 0x840 write_data 0xf2005bc0 0 0x21000 "$S367" \
  blk_size 0x840 read_flash 0xf0000001 0x2f4f000 0x21000 "$FT/rb_mmi_367.bin" \
  blk_size 0x840 write_data 0xf2006600 0 0x21000 "$S408" \
  blk_size 0x840 read_flash 0xf0000001 0x3498000 0x21000 "$FT/rb_mmi_408.bin" || true
ok=1
python3 -I "$FT/verify.py" "$FT/rb_mmi_330.bin" "$S330" || ok=0
python3 -I "$FT/verify.py" "$FT/rb_mmi_358.bin" "$S358" || ok=0
python3 -I "$FT/verify.py" "$FT/rb_mmi_366.bin" "$S366" || ok=0
python3 -I "$FT/verify.py" "$FT/rb_mmi_367.bin" "$S367" || ok=0
python3 -I "$FT/verify.py" "$FT/rb_mmi_408.bin" "$S408" || ok=0
[ $ok = 1 ] && done_msg || echo "NOT all blocks verified - do not boot; run the script again or paste the output"
