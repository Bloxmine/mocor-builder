#!/bin/bash
# Write the main menu through the phone's own NV settings (items 0xca0 + 0x2a8): one appended page per item,
# built from the FRESH read of stepN1_read_nv.sh. Nothing is erased; the loader refuses non-blank pages.
#   ./stepN2_nv_menu.sh                     -> menu from the Wall-E theme's menu.json
#   ./stepN2_nv_menu.sh --stock             -> stock menu (undo)
#   ./stepN2_nv_menu.sh path/to/menu.json   -> any layout (Theme Studio writes themes/<name>/menu.json)
#   ./stepN2_nv_menu.sh --add 0x1c          -> the current menu plus one entry (0x1c = Air Strike)
#   ./stepN2_nv_menu.sh --remove 0x1c       -> the current menu minus that entry
. "$(dirname "$0")/common.sh"
DUMP="$FT/nv/ftl_now.bin"
[ -f "$DUMP" ] || { echo "run ./stepN1_read_nv.sh first (and don't boot the phone in between)"; exit 1; }
rm -rf "$FT/nv/out"
if [ "$1" = "--stock" ]; then ARGS=(--stock)
elif [ "$1" = "--add" ] || [ "$1" = "--remove" ]; then ARGS=("$1" "$2")	# the current menu +/- one entry
else ARGS=(--layout "${1:-$ROOT/themes/s40-wall-e-into-the-starry-night/menu.json}"); fi
python3 -I "$ROOT/tools/nv_menu.py" "$DUMP" "${ARGS[@]}" --out "$FT/nv/out" || exit 1
mapfile -t LINES < <(python3 -I -c "
import json
for p in json.load(open('$FT/nv/out/nv_append.json'))['pages']:
    print(hex(p['write_addr']), hex(p['raw_offset']), p['file'])")
banner "Write the menu settings (${#LINES[@]} NV pages, appended, nothing erased)"
read -r -p "Append these ${#LINES[@]} NV pages? Type yes: " ok; [ "$ok" = yes ] || exit 1
args=(); i=0
for l in "${LINES[@]}"; do
  read -r addr raw file <<< "$l"
  args+=(blk_size 0x840 write_data "$addr" 0 0x840 "$file" blk_size 0x840 read_flash 0xf0000001 "$raw" 0x840 "$FT/nv/rb_$i.bin")
  i=$((i+1))
done
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/nv/rb_*.bin
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 "${args[@]}" || true
ok=1
python3 -I - "$FT" <<"PY" || ok=0
import json, subprocess, sys
ft = sys.argv[1]
pages = json.load(open(f"{ft}/nv/out/nv_append.json"))["pages"]
bad = 0
for i, p in enumerate(pages):
    print(f"item {p['item']} (block {p['block']} page {p['page_in_block']}):")
    bad |= subprocess.run([sys.executable, "-I", f"{ft}/verify.py", f"{ft}/nv/rb_{i}.bin", p["file"]]).returncode
sys.exit(1 if bad else 0)
PY
[ $ok = 1 ] && { rm -f "$DUMP"; done_msg; } || echo "not all pages verified - do not boot, paste the output"
