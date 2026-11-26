#!/bin/bash
# READ ONLY: read the current NV/FTL area (blocks 125..204, raw pages with spare) for tools/nv_menu.py.
. "$(dirname "$0")/common.sh"
banner "Read the NV area (read only)"
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT/nv/ftl_now.bin"
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 \
  blk_size 0x840 read_flash 0xf0000001 0x101d000 0xa50000 "$FT/nv/ftl_now.bin" 2>&1 | grep -v "^dump_flash" || true
[ "$(stat -c %s "$FT/nv/ftl_now.bin" 2>/dev/null)" = 10813440 ] && echo "NV area read OK ($FT/nv/ftl_now.bin)" || echo "read incomplete - NOT OK"
