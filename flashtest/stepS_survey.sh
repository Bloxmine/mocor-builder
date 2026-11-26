#!/bin/bash
# READ ONLY: state of the resource partition (blocks 445..499 hold data), compared with the backup.
. "$(dirname "$0")/common.sh"
banner "Survey (read only)"
cd "$ROOT/spreadtrum_flash_ilya"
mkdir -p "$FT/survey"; rm -f "$FT"/survey/*
args=()
for b in $(seq 445 499); do args+=(blk_size 0x840 read_flash 0xf0000001 $((b*135168)) 0x21000 "$FT/survey/$b.bin"); done
"$SPD" --verbose 0 --wait 300 fdl "$LOADER" 0x6200 timeout 30000 "${args[@]}" 2>&1 | grep -v "^dump_flash" || true
python3 -I - "$FT/survey" "$FT/orig_mmires_192blocks.bin" <<"PY"
import os, sys
d, orig = sys.argv[1], open(sys.argv[2], "rb").read()
B = 135168
same, blank, other = [], [], []
for b in range(445, 500):
    p = os.path.join(d, f"{b}.bin")
    if not os.path.exists(p): other.append(f"{b}:missing"); continue
    x = open(p, "rb").read(); o = orig[(b - 445) * B:(b - 444) * B]
    if x == o: same.append(b)
    elif x.count(255) == len(x): blank.append(b)
    else:
        pages = [i for i in range(64) if x[i*2112:(i+1)*2112] != o[i*2112:(i+1)*2112]]
        other.append(f"{b}: {len(pages)} pages differ (first {pages[:5]}), blank pages {sum(x[i*2112:(i+1)*2112].count(255)==2112 for i in range(64))}")
print(f"identical to backup: {len(same)} blocks; blank: {blank}; different: {other or 'none'}")
PY
