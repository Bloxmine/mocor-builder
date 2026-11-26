#!/bin/bash
# Step 1 - READ ONLY. Proves the new loader starts and reads correctly. Writes nothing.
. "$(dirname "$0")/common.sh"
banner "Step 1: read-only check of the write loader"
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT/rb1.bin"
"$SPD" --verbose 1 --wait 300 fdl "$LOADER" 0x6200 \
  blk_size 0x840 read_flash 0xf0000001 0x51fc000 0x21000 "$FT/rb1.bin"
python3 -I "$FT/verify.py" "$FT/rb1.bin" "$FT/orig_block636.bin"
