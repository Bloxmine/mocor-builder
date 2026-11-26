"""Find how the NANDC folds the spare 'info' bytes into the BCH parity of FTL sectors.
K(sector) = stored parity XOR parity(data) depends only on the info bytes; test placements."""
import sys, itertools
sys.path.insert(0, 'tools'); import nand_ecc
from bch_find import rem
d = open('dump/nand_raw.bin', 'rb').read(); oob = open('dump/nand_raw.oob', 'rb').read()
G = nand_ecc.G
samples = []
for pg in range(125 * 64, 205 * 64, 5):
    for sc in range(2):
        sp = oob[pg * 64 + sc * 32:pg * 64 + sc * 32 + 32]
        if sp[1:4] == b'\xff\xff\xff': continue
        data = d[pg * 2048 + sc * 1024:pg * 2048 + (sc + 1) * 1024]
        K = int.from_bytes(bytes(a ^ b for a, b in zip(sp[4:25], nand_ecc.parity(data))), 'big')
        samples.append((sp, K))
samples = samples[:40]
R = {}
def r(p):
    if p not in R: R[p] = rem(1 << (p + 168), G, 168)
    return R[p]
static = {0: 0xff, 1: 0xd4, 2: 0x40, 3: 0xff, 25: 0xff, 26: 0xff, 27: 0xff}
idx = [1, 2, 3, 25, 26, 27]
hits = []
for n in (1, 2, 3, 4):
    for order in itertools.permutations(idx, n):
        for shift in range(1016, 1040):
            for rev in (0, 1):
                for xs in (0, 1):
                    good = True
                    for sp, K in samples:
                        acc = 0
                        for k, i in enumerate(order):
                            byte = sp[i] ^ (static[i] if xs else 0)
                            for b in range(8):
                                if byte >> b & 1:
                                    acc ^= r(8 * (shift + k) + ((7 - b) if rev else b))
                        if acc != K: good = False; break
                    if good: hits.append((order, shift, rev, xs))
print(len(samples), 'samples; hits:', hits[:10])
