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
case "$APP" in
  doom)   BIN=fpdoom.bin;  ARGS=(--bright 50 --rotate 3 doom) ;;
  retris) BIN=retris.bin;  ARGS=(--bright 50 retris) ;;
  wolf3d) BIN=wolf3d.bin;  ARGS=(--bright 50 --rotate 3 wolf3d) ;;
  *)      BIN="$APP.bin";  ARGS=(--bright 50 --rotate 3 "$APP") ;;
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
./spd_dump --verbose 1 --wait 300 fdl "$ROOT/loaders/t117_fdl1.bin" 0x6200 fdl "$FP" 0x801M
echo "program loaded; starting libc_server (keep the cable in; Ctrl+C to stop)"
cd "$WD"
"$SRV" -- "${ARGS[@]}"
