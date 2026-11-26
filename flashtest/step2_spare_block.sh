#!/bin/bash
# Step 2 - FIRST WRITE, on block 636: the last block of the resource partition, which is unused padding.
# Erase it, check it reads back blank, write its original content back, check it is identical again.
. "$(dirname "$0")/common.sh"
banner "Step 2: erase + rewrite unused block 636"
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT/rb2_erased.bin" "$FT/rb2.bin"
"$SPD" --verbose 1 --wait 300 fdl "$LOADER" 0x6200 timeout 10000 \
  erase_flash 0xf300027c 1 \
  blk_size 0x840 read_flash 0xf0000001 0x51fc000 0x21000 "$FT/rb2_erased.bin" \
  blk_size 0x840 write_data 0xf2009f00 0 0x21000 "$FT/orig_block636.bin" \
  blk_size 0x840 read_flash 0xf0000001 0x51fc000 0x21000 "$FT/rb2.bin"
python3 -I "$FT/verify.py" "$FT/rb2_erased.bin" --erased
python3 -I "$FT/verify.py" "$FT/rb2.bin" "$FT/orig_block636.bin"
echo "(no boot needed after this step - the phone's data is unchanged)"
