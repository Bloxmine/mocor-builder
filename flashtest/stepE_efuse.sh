#!/bin/bash
# READ ONLY: dump the eFuses and evaluate the secure-boot test used by boot ROM, boot0, boot1 and kernel.
. "$(dirname "$0")/common.sh"
banner "eFuse dump (read only)"
cd "$ROOT/spreadtrum_flash_ilya"
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 read_efuse - | tee "$FT/efuse.txt"
python3 -I - "$FT/efuse.txt" <<"PY"
import re, sys
t = open(sys.argv[1]).read()
for title in ("double", "raw"):
    m = re.search(r"efuse data \(%s\):\n((?:0x[0-9a-f]+:.*\n)+)" % title, t)
    if not m: continue
    w = [int(x, 16) for line in m.group(1).splitlines() for x in line.split()[1:]]
    b0, b1 = w[0], w[1]
    if b1 & 2:
        sec = (b0 >> 22) == 0x3ff and (b1 & 0x3f) == 0x3f
        rule = "block1 bit1 set: block0[31:22] and block1[5:0] all ones"
    else:
        sec = ((b0 >> 6) & 0xffff) == 0xffff
        rule = "block1 bit1 clear: block0[21:6] all ones"
    print(f"{title:6s}: block0={b0:08x} block1={b1:08x} -> {rule} -> secure boot {'ON' if sec else 'OFF'}")
PY
