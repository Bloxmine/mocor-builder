#!/bin/bash
# Write fpdoom's SD-card bootloader (sdboot_t117.bin) to the start of a microSD card, keeping the card's
# partition table. The Nokia 235 4G's boot ROM loads it at power-on when * 7 0 are held (see NOTES.md).
#
# usage: sudo tools/sdcard_boot.sh /dev/sdX [path/to/sdboot_t117.bin]
#
# Safety: refuses non-removable devices and partitions (use the whole card, e.g. /dev/sdb, not /dev/sdb1),
# refuses if the first partition starts before sector 32, backs up the first 64 sectors, asks before writing.
set -euo pipefail
DEV="${1:-}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BOOT="${2:-$ROOT/fpdoom-release/sdboot_t117.bin}"
[ -n "$DEV" ] && [ -b "$DEV" ] || { echo "usage: sudo $0 /dev/sdX   (the whole card, not a partition)"; exit 1; }
[ -f "$BOOT" ] || { echo "missing $BOOT"; exit 1; }
NAME="$(basename "$DEV")"
[ -e "/sys/block/$NAME" ] || { echo "$DEV is a partition or not a disk - give the whole card (e.g. /dev/sdb)"; exit 1; }
REM="$(cat "/sys/block/$NAME/removable" 2>/dev/null || echo 0)"
case "$NAME" in mmcblk*) REM=1;; esac      # built-in card readers report removable=0 but are cards
[ "$REM" = 1 ] || { echo "$DEV is not a removable device - refusing"; exit 1; }
SIZE=$(stat -c %s "$BOOT"); SECTORS=$(( (SIZE + 511) / 512 ))
echo "Device:"; lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINTS,MODEL "$DEV"
FIRST=$(python3 -I - "$DEV" <<'PY'
import struct, sys
mbr = open(sys.argv[1], "rb").read(512)
if mbr[510:512] != b"\x55\xaa": print(-1); raise SystemExit
starts = [struct.unpack_from("<I", mbr, 446 + 16 * i + 8)[0] for i in range(4) if mbr[446 + 16 * i + 4]]
print(min(starts) if starts else -1)
PY
)
[ "$FIRST" -ge 32 ] || { echo "no MBR partition table, or the first partition starts at sector $FIRST (need >= 32): refusing"; exit 1; }
echo "bootloader: $SIZE bytes = $SECTORS sectors; first partition starts at sector $FIRST - OK"
read -r -p "Write the bootloader to $DEV? Everything on the card stays, except the sectors before its first partition. Type yes: " ok
[ "$ok" = yes ] || exit 1
BK="$ROOT/research/sd_first64_$(date +%Y%m%d_%H%M%S)_$NAME.bin"
dd if="$DEV" of="$BK" bs=512 count=64 status=none && echo "backup of the first 64 sectors: $BK"
TMP="$(mktemp)"; trap 'rm -f "$TMP"' EXIT
cp "$BOOT" "$TMP"
dd if="$BK" of="$TMP" bs=1 skip=440 seek=440 count=72 conv=notrunc status=none     # keep the partition table
dd if="$TMP" of="$DEV" bs=512 conv=fsync status=none
cmp -n "$SIZE" "$TMP" "$DEV" && echo "written and verified. Now copy the files (see the instructions)."
