# shared settings for the step scripts (sourced, not run)
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FT=$ROOT/flashtest
LOADER=$ROOT/loaders/t117_fdl1_write.bin
SPD=$ROOT/spreadtrum_flash_ilya/spd_dump
[ -f "$LOADER" ] || { echo "write loader missing: run ./step0_build_loader.sh first"; exit 1; }
banner() { echo; echo "=== $1 ==="; echo "First power the phone fully off: USB unplugged, battery out and back in."; echo "Then, when spd_dump says it is waiting: hold * and plug in USB (battery stays in)."; echo; }
done_msg() { echo; echo "Now unplug USB. To boot: take the battery out and back in (to reset), then power on normally (no * key)."; }
