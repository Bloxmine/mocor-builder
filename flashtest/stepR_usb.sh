#!/bin/bash
# mocor recovery, test over USB: builds it and runs it from RAM. Nothing is written to flash.
# Phone fully off (battery out and back in), USB unplugged; when spd_dump waits: hold * and plug in USB.
# spd_dump ends with "timeout reached" after ~15 s: expected (the menu does not answer over USB).
# The menu keeps running; to leave it choose "Reboot system now" or take the battery out.
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 -I "$ROOT/tools/build_recovery.py" "$ROOT/flashtest/recovery"
echo "=== mocor recovery over USB ==="
echo "Phone fully off (battery out and back in), USB unplugged. When spd_dump waits: hold * and plug in USB."
cd "$ROOT/spreadtrum_flash_ilya"
./spd_dump --verbose 0 --wait 300 fdl "$ROOT/loaders/t117_fdl1.bin" 0x6200 fdl "$ROOT/flashtest/recovery/payload.bin" 0x80100000 || true
echo "(a timeout above is expected) - the menu should now be on the phone's screen"
