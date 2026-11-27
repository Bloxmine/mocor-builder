#!/bin/bash
# App SDK M1, step 1 (read only): read the MMI app blocks the M1 patch touches - 330, 366, 367 (main-menu
# tables) and 413 (where the app goes) - so the patch is built from what is on the phone now.
# Then: python3 -I tools/build_sdk_m1.py, and ./stepA2_sdk_hello.sh to write.
. "$(dirname "$0")/common.sh"
mkdir -p "$FT/sdk"
banner "App SDK M1: read MMI blocks 330, 366, 367, 413 (nothing is written)"
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/sdk/cur_*.bin
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 read_flash 0xf0000001 $((330 * 0x21000)) 0x21000 "$FT/sdk/cur_330.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((366 * 0x21000)) 0x21000 "$FT/sdk/cur_366.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((367 * 0x21000)) 0x21000 "$FT/sdk/cur_367.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((413 * 0x21000)) 0x21000 "$FT/sdk/cur_413.bin" || true
for b in 330 366 367 413; do
  [ "$(stat -c %s "$FT/sdk/cur_$b.bin" 2>/dev/null)" = 135168 ] || { echo "block $b was not read completely - run this again"; exit 1; }
done
echo
if [ -f "$FT/sdk/src_330.bin" ]; then
  echo "SDK already installed: build mods in Theme Studio (Mods tab) or with tools/build_mmi_mods.py, then ./stepA4_mods.sh"
else
  python3 -I "$ROOT/tools/build_sdk_m1.py" --check
fi
done_msg
