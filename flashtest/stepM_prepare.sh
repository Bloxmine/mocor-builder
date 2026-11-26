#!/bin/bash
# Boot menu, offline build (writes nothing to the phone):
#   payload  (block 605+)  fpdoom's SD-card bootloader, run from flash: loads fpbin_t117/fpmain.bin from the SD card
#   boot0    (blocks 0, 1) the custom boot0 (as stepB1) plus the boot-menu hook: key 0 held at power-on
#                          -> load the payload instead of boot1
# usage: ./stepM_prepare.sh [PAYLOAD_IMAGE]   (default: fpdoom-release/sdboot_t117.bin, an IRAM image)
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KEY="$ROOT/keys/boot0_rsa2048.pem"; OUT="$ROOT/flashtest/bootmenu"
IMG="${1:-$ROOT/fpdoom-release/sdboot_t117.bin}"
[ -f "$KEY" ] || { echo "missing $KEY (run ./stepB_prepare.sh first - it is the key your phone's boot0 is signed with)"; exit 1; }
[ -f "$IMG" ] || { echo "missing $IMG"; exit 1; }
rm -rf "$OUT"; mkdir -p "$OUT"
python3 -I "$ROOT/tools/boot_payload.py" --iram "$IMG" "$OUT"
N=$(ls "$OUT"/payload_block*.bin | wc -l)
python3 -I "$ROOT/tools/unlock_chain.py" "$ROOT/dump/nand_raw.bin" "$KEY" "$OUT" --stage boot0 \
    --menu-key 0 --menu-block 605 --menu-count "$N"
echo "ready in $OUT - next: ./stepM1_bootmenu.sh"
