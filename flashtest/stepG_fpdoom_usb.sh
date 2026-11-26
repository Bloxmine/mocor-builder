#!/bin/bash
# Run an fpdoom program on the phone over USB (download mode, only the * key). Nothing is written to flash;
# the program runs from RAM until you take the battery out.
#
#   ./stepG_fpdoom_usb.sh            -> Retris (Tetris, needs no data files)
#   ./stepG_fpdoom_usb.sh doom       -> Doom (put doom1.wad in fpdoom-workdir/ first)
#   ./stepG_fpdoom_usb.sh wolf3d     -> Wolfenstein 3D (needs its data files in fpdoom-workdir/)
#
# Needs: fpdoom-release/ (prebuilt_fix19.7z unpacked), research/fphelper/{pinmap,keymap}.bin,
#        fpdoom/libc_server/libc_server (build once: cd fpdoom/libc_server && make)
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="${1:-retris}"
# Display settings for the Nokia 235 4G: same ST7789P3 panel family as the Nokia 3210 4G in fpdoom's list
# The 235 reports panel id 0x8181b3 (YH7789P3), which fpdoom's UMS9117 list lacks; the 3210's config
# (0x8888b6, ST7789P3) works (Retris verified 2026-11-26). Override with: FPARGS="..." ./stepG_fpdoom_usb.sh
read -r -a HW <<< "${FPARGS:---spi_mode 1 --lcd 0x8888b6 --bl_extra rgbw=0x14}"
case "$APP" in
  doom)   BIN=fpdoom.bin;  ARGS=("${HW[@]}" --bright 50 --rotate 3 doom) ;;
  retris) BIN=retris.bin;  ARGS=("${HW[@]}" --bright 50 retris) ;;
  wolf3d) BIN=wolf3d.bin;  ARGS=("${HW[@]}" --bright 50 --rotate 3 wolf3d) ;;
  *)      BIN="$APP.bin";  ARGS=("${HW[@]}" --bright 50 --rotate 3 "$APP") ;;
esac
FP="$ROOT/fpdoom-release/usb_t117/$BIN"
SRV="$ROOT/fpdoom/libc_server/libc_server"
WD="$ROOT/fpdoom-workdir"
[ -f "$FP" ] || { echo "missing $FP (unpack prebuilt_fix19.7z into fpdoom-release/)"; exit 1; }
[ -x "$SRV" ] || { echo "build libc_server first: cd $ROOT/fpdoom/libc_server && make"; exit 1; }
mkdir -p "$WD"
cp -n "$ROOT/research/fphelper/pinmap.bin" "$ROOT/research/fphelper/keymap.bin" "$WD/"
echo "=== fpdoom over USB: $APP ==="
echo "Phone fully off (battery out and back in), USB unplugged. When spd_dump waits: hold * and plug in USB."
cd "$ROOT/spreadtrum_flash_ilya"
./spd_dump --verbose 0 --wait 300 fdl "$ROOT/loaders/t117_fdl1.bin" 0x6200 fdl "$FP" 0x801M
echo "program loaded; starting libc_server (keep the cable in; Ctrl+C to stop)"
cd "$WD"
"$SRV" -- "${ARGS[@]}"
