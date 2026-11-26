#!/bin/bash
# internal: write (block, file) pairs with the boot-chain loader and verify each by read-back
#   boot_write.sh "title" BLOCK FILE [BLOCK FILE ...]
. "$(dirname "$0")/common.sh"
LOADER="$ROOT/loaders/t117_fdl1_boot.bin"
[ -f "$LOADER" ] || { echo "run ./step0b_build_boot_loader.sh first"; exit 1; }
TITLE="$1"; shift
args=(); blocks=(); files=()
while [ $# -ge 2 ]; do
  b=$1; f=$2; shift 2
  [ "$(stat -c %s "$f" 2>/dev/null)" = 135168 ] || { echo "bad block file $f"; exit 1; }
  blocks+=("$b"); files+=("$f")
  args+=(blk_size 0x840 write_data "$(printf '0x%x' $((0xf2000000 + b * 64)))" 0 0x21000 "$f"
         blk_size 0x840 read_flash 0xf0000001 "$(printf '0x%x' $((b * 135168)))" 0x21000 "$FT/boot/rb_$b.bin")
done
banner "$TITLE"
read -r -p "Write block(s) ${blocks[*]}? Type yes: " ok; [ "$ok" = yes ] || exit 1
cd "$ROOT/spreadtrum_flash_ilya"
rm -f "$FT"/boot/rb_*.bin
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 "${args[@]}" 2>&1 | grep -v "^dump_flash" || true
ok=1
for i in "${!blocks[@]}"; do
  echo "block ${blocks[$i]}:"; python3 -I "$FT/verify.py" "$FT/boot/rb_${blocks[$i]}.bin" "${files[$i]}" || ok=0
done
[ $ok = 1 ] && done_msg || echo "NOT all blocks verified - do not boot; run the restore script, or paste the output"
