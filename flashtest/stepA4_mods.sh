#!/bin/bash
# App SDK mods: write the App manager (block 413) and the main-menu rows chosen in Theme Studio's Mods tab
# (blocks 330 / 366 / 367), as built by tools/build_mmi_mods.py into flashtest/sdk/mods/ (plan.json).
# Before building: ./stepA1_read_mmi.sh (a fresh read, so the build knows what the phone holds).
# Undo of everything: ./stepA0_undo_sdk.sh (pre-SDK blocks; the App manager and all redirects go).
. "$(dirname "$0")/common.sh"
M="$FT/sdk/mods"
[ -f "$M/plan.json" ] || { echo "no mods built yet: Theme Studio, Mods tab, Build (or tools/build_mmi_mods.py)"; exit 1; }
BLOCKS=$(python3 -I -c "import json; print(' '.join(str(b) for b in json.load(open('$M/plan.json'))['blocks']))")
for b in $BLOCKS; do [ "$(stat -c %s "$M/new_$b.bin")" = 135168 ] || { echo "bad size: new_$b.bin"; exit 1; }; done
banner "App SDK mods: write MMI blocks $BLOCKS"
python3 -I -c "import json; p=json.load(open('$M/plan.json')); print('menu entries -> apps:', p['redirects'] or 'none')"
echo "Order: 413 (App manager + launchers) first, then the menu blocks."
read -r -p "Write MMI blocks $BLOCKS? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$M"/rb_*.bin
ARGS=()
for b in $BLOCKS; do
  ARGS+=(blk_size 0x840 write_data $((0xf2000000 | (b * 64))) 0 0x21000 "$M/new_$b.bin"
         blk_size 0x840 read_flash 0xf0000001 $((b * 0x21000)) 0x21000 "$M/rb_$b.bin")
done
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 "${ARGS[@]}" || true
ok=1
for b in $BLOCKS; do python3 -I "$FT/verify.py" "$M/rb_$b.bin" "$M/new_$b.bin" || ok=0; done
if [ $ok = 1 ]; then
  for b in $BLOCKS; do [ "$b" = 413 ] || cp "$M/new_$b.bin" "$M/applied_$b.bin"; done
  done_msg
else
  echo "NOT all blocks verified - do not boot; run the script again, or ./stepA0_undo_sdk.sh"
fi
