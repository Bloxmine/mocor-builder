#!/bin/bash
# Undo App SDK M1: blocks 330 and 367 back to exactly what they held before (sdk/src_*.bin, written by
# tools/build_sdk_m1.py), and block 413 erased again (an all-0xff write: the loader erases, then programs
# nothing). Safe to run any time after a build.
. "$(dirname "$0")/common.sh"
for f in src_330 src_367; do
  [ "$(stat -c %s "$FT/sdk/$f.bin" 2>/dev/null)" = 135168 ] || { echo "missing $f.bin: nothing to undo"; exit 1; }
done
python3 -I -c "open('$FT/sdk/erased.bin','wb').write(b'\xff' * 135168)"
banner "Undo App SDK M1: blocks 330, 367 as before; block 413 erased"
read -r -p "Write MMI blocks 367, 330, 413? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/sdk/rbu_*.bin
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 write_data $((0xf2000000 | (367 * 64))) 0 0x21000 "$FT/sdk/src_367.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((367 * 0x21000)) 0x21000 "$FT/sdk/rbu_367.bin" \
  blk_size 0x840 write_data $((0xf2000000 | (330 * 64))) 0 0x21000 "$FT/sdk/src_330.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((330 * 0x21000)) 0x21000 "$FT/sdk/rbu_330.bin" \
  blk_size 0x840 write_data $((0xf2000000 | (413 * 64))) 0 0x21000 "$FT/sdk/erased.bin" \
  blk_size 0x840 read_flash 0xf0000001 $((413 * 0x21000)) 0x21000 "$FT/sdk/rbu_413.bin" || true
ok=1
python3 -I "$FT/verify.py" "$FT/sdk/rbu_367.bin" "$FT/sdk/src_367.bin" || ok=0
python3 -I "$FT/verify.py" "$FT/sdk/rbu_330.bin" "$FT/sdk/src_330.bin" || ok=0
python3 -I "$FT/verify.py" "$FT/sdk/rbu_413.bin" --erased || ok=0
[ $ok = 1 ] && done_msg || echo "NOT all blocks verified - do not boot; run the script again or paste the output"
