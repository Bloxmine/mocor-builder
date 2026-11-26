#!/bin/bash
# usage: ./step4_theme.sh [theme name]   (default: s40-wall-e-into-the-starry-night)
# Write a built theme's resource partition (MMIRes). Undo = step3_restore_original.sh
. "$(dirname "$0")/common.sh"
THEME="${1:-s40-wall-e-into-the-starry-night}"
SRC="$ROOT/themes/$THEME/build/mmires_pages.bin"
[ -f "$SRC" ] || { echo "no build for theme '$THEME' (build it in Theme Studio first)"; exit 1; }
SIZE=$(stat -c %s "$SRC"); BLK=135168
[ $((SIZE % BLK)) = 0 ] && [ $((SIZE / BLK)) -le 192 ] || { echo "unexpected size $SIZE"; exit 1; }
HEX=$(printf '0x%x' "$SIZE")
banner "Step 4: write theme '$THEME' ($((SIZE / BLK)) blocks of the resource partition)"
read -r -p "Write $((SIZE / BLK)) block(s) starting at block 445? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT/rb_step4_theme.bin"
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 write_data 0xf2006f40 0 "$HEX" "$SRC" \
  blk_size 0x840 read_flash 0xf0000001 0x395d000 "$HEX" "$FT/rb_step4_theme.bin" 2>&1 | grep -v "^dump_flash: 0xf0000001+0x[0-9a-f]*, target: 0x840" || true
python3 -I "$FT/verify.py" "$FT/rb_step4_theme.bin" "$SRC" && done_msg
