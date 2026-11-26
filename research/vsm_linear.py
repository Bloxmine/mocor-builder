"""Learn (over GF(2)) the two linear functions VSM/NANDC put in the spare of FTL sectors:
  check(ext)  -> spare[1:3]      (2 bytes over the 4 ext bytes spare[3],[25],[26],[27])
  const(info) -> BCH parity XOR parity(data)   (info = spare[1,2,3,25,26,27])
and predict them for a new (SN, vBlk, slot)."""
import sys, pickle
sys.path.insert(0, 'tools'); import nand_ecc

def solve(rows, nin):
    basis = []
    for x, y in rows:
        x |= 1 << nin
        for bx, by in basis:
            if x ^ bx < x: x ^= bx; y ^= by
        if x: basis.append((x, y)); basis.sort(key=lambda t: -t[0])
        elif y: raise ValueError("inconsistent: not linear")
    return basis

def predict(basis, x, nin):
    x |= 1 << nin; y = 0
    for bx, by in basis:
        if x ^ bx < x: x ^= bx; y ^= by
    return y if x == 0 else None

def samples(d, oob):
    for pg in range(125 * 64, 205 * 64):
        for sc in range(2):
            sp = oob[pg * 64 + sc * 32:pg * 64 + sc * 32 + 32]
            if sp[1:4] == b'\xff\xff\xff': continue
            data = d[pg * 2048 + sc * 1024:pg * 2048 + (sc + 1) * 1024]
            yield sp, data

def ext_x(sp): return int.from_bytes(bytes([sp[3], sp[25], sp[26], sp[27]]), 'little')
def info_x(sp): return int.from_bytes(bytes([sp[1], sp[2], sp[3], sp[25], sp[26], sp[27]]), 'little')
def const_y(sp, data): return int.from_bytes(bytes(a ^ b for a, b in zip(sp[4:25], nand_ecc.parity(data))), 'big')

def learn(d, oob):
    S = list(samples(d, oob))
    rows1 = [(ext_x(sp), sp[1] | sp[2] << 8) for sp, _ in S]
    rows2 = [(info_x(sp), const_y(sp, data)) for sp, data in S]
    return S, solve(rows1, 32), solve(rows2, 48), rows1, rows2

if __name__ == "__main__":
    d = open('dump/nand_raw.bin', 'rb').read(); oob = open('dump/nand_raw.oob', 'rb').read()
    S, b1, b2, rows1, rows2 = learn(d, oob)
    print(len(S), 'sectors; rank check', len(b1), 'rank const', len(b2))
    # cross-validation: fit on even samples, predict odd
    for name, rows, nin in (('check', rows1, 32), ('const', rows2, 48)):
        b = solve(rows[0::2], nin); ok = bad = miss = 0
        for x, y in rows[1::2]:
            p = predict(b, x, nin)
            if p is None: miss += 1
            elif p == y: ok += 1
            else: bad += 1
        print(f'{name}: half->half predicted ok {ok}, wrong {bad}, outside span {miss}')
    sn, vblk, slot = 1, 30, 91
    ext = sn | (((vblk << 11) | slot) << 7) | 0x80000000
    chk = predict(b1, ext, 32)
    eb = ext.to_bytes(4, 'little')
    print('target ext', eb.hex(), 'check', None if chk is None else chk.to_bytes(2, 'little').hex())
    if chk is not None:
        info = bytes([chk & 0xff, chk >> 8, eb[0], eb[1], eb[2], eb[3]])
        K = predict(b2, int.from_bytes(info, 'little'), 48)
        print('target parity constant', None if K is None else K.to_bytes(21, 'big').hex())
    pickle.dump((b1, b2), open('research/vsm_linear.pkl', 'wb'))
