#!/bin/bash
# Build the boot-chain blocks from YOUR dump with YOUR key (offline, writes nothing to the phone):
#   boot0 (blocks 0+1, re-signed with keys/boot0_rsa2048.pem), boot1 (block 2), kernel (block 214),
# plus the original blocks for the undo, and the one-letter MMI test block (330).
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KEY="$ROOT/keys/boot0_rsa2048.pem"
[ -f "$KEY" ] || { mkdir -p "$ROOT/keys"; chmod 700 "$ROOT/keys"; openssl genrsa -out "$KEY" 2048; chmod 600 "$KEY"; }
rm -rf "$ROOT/flashtest/boot"
python3 -I "$ROOT/tools/unlock_chain.py" "$ROOT/dump/nand_raw.bin" "$KEY" "$ROOT/flashtest/boot"
python3 -I - "$ROOT" <<"PY"
import sys, struct; root = sys.argv[1]; sys.path.insert(0, root + "/tools"); import nand_ecc
nand = open(root + "/dump/nand_raw.bin", "rb").read()
mmi = bytearray(nand[0x27a0000:0x27a0000 + 0x1000000])
off = 0x1aad69; s = b"MMIMAINMENU_GetMenuIdByIndex"
assert mmi[off:off + len(s)] == s
mmi[off + len(s) - 1] = ord("X")          # harmless: a debug-log function name
blk = 330; o = (blk - 317) * 0x20000; data = mmi[o:o + 0x20000]
with open(root + "/flashtest/boot/mmitest_block330.bin", "wb") as f:
    for p in range(0, 0x20000, 2048):
        pg = bytes(data[p:p + 2048]); f.write(pg + nand_ecc.spare_for_page(pg))
print("MMI test block 330 (one harmless letter changed) ready")
PY
