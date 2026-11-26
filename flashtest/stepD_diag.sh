#!/bin/bash
# Diagnostics: chip ID + registers, one erase attempt on the UNUSED block 636, registers again,
# and a read-back of block 636. Only block 636 can be touched (it holds no data).
. "$(dirname "$0")/common.sh"
banner "Diagnostics"
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/diag_*.bin "$FT/rbD.bin"
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  read_flash 0xf4000000 0 0x100 "$FT/diag_before.bin" \
  read_flash 0xf4000001 636 0x100 "$FT/diag_erase.bin" \
  blk_size 0x840 read_flash 0xf0000001 0x51fc000 0x21000 "$FT/rbD.bin"
python3 -I "$FT/decode_diag.py" "$FT/diag_before.bin" "$FT/diag_erase.bin"
python3 -I "$FT/verify.py" "$FT/rbD.bin" --erased || python3 -I "$FT/verify.py" "$FT/rbD.bin" "$FT/orig_block636.bin" || true
