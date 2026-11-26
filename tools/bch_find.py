#!/usr/bin/env python3
"""Identify the NAND controller's BCH code from a raw dump (main + OOB).

The spare of each 1 KiB sector holds 21 parity bytes (168 bits) -> BCH over GF(2^14), t=12.
Encoding is linear, so for two sectors: parity(a) ^ parity(b) == rem((a ^ b) * x^168, g).
That cancels constant terms (tag bytes, inversions). We search the primitive polynomial and bit order.

usage: python3 -I tools/bch_find.py dump/nand_raw.bin dump/nand_raw.oob
"""
import sys

M, T = 14, 12
N = (1 << M) - 1
PB = M * T  # 168 parity bits


def is_primitive(p):
    # order of x modulo p must be 2^14-1 = 3*43*127
    def mulmod(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            b >>= 1
            a <<= 1
            if a >> M & 1:
                a ^= p
        return r

    def powx(e):
        r, base = 1, 2
        while e:
            if e & 1:
                r = mulmod(r, base)
            base = mulmod(base, base)
            e >>= 1
        return r
    if powx(N) != 1:
        return False
    return all(powx(N // q) != 1 for q in (3, 43, 127))


def generator(p):
    exp = [0] * (2 * N)
    x = 1
    for i in range(N):
        exp[i] = x
        x <<= 1
        if x >> M & 1:
            x ^= p
    for i in range(N, 2 * N):
        exp[i] = exp[i - N]
    log = {exp[i]: i for i in range(N)}

    def pmul_gf(a, b):  # polys with GF(2^14) coeffs, as lists low->high
        r = [0] * (len(a) + len(b) - 1)
        for i, ca in enumerate(a):
            if ca:
                for j, cb in enumerate(b):
                    if cb:
                        r[i + j] ^= exp[log[ca] + log[cb]]
        return r
    g = 1  # binary poly as int
    done = set()
    for i in range(1, 2 * T, 2):
        if i in done:
            continue
        conj, k = [], i
        while k not in conj:
            conj.append(k)
            k = k * 2 % N
        done.update(conj)
        mp = [1]
        for c in conj:
            mp = pmul_gf(mp, [exp[c], 1])
        mpi = sum(1 << d for d, c in enumerate(mp) if c)  # coefficients are 0/1
        # multiply binary polys
        r, a = 0, mpi
        b = g
        while b:
            if b & 1:
                r ^= a
            a <<= 1
            b >>= 1
        g = r
    return g


def rem(v, g, gd):
    while v.bit_length() > gd:
        v ^= g << (v.bit_length() - gd - 1)
    return v


def rev8(b):
    return bytes(int(f"{x:08b}"[::-1], 2) for x in b)


def main():
    main_, oob = open(sys.argv[1], "rb").read(), open(sys.argv[2], "rb").read()
    # two data sectors from static partitions (tag d4 40 ff)
    pa, pb = 0x37a0000 // 2048 + 5, 0x19a0000 // 2048 + 77
    da = main_[pa * 2048:pa * 2048 + 1024]
    db = main_[pb * 2048:pb * 2048 + 1024]
    xa = oob[pa * 64 + 4:pa * 64 + 25]
    xb = oob[pb * 64 + 4:pb * 64 + 25]
    dx = bytes(a ^ b for a, b in zip(da, db))
    px = bytes(a ^ b for a, b in zip(xa, xb))
    targets = {
        "parity msb": int.from_bytes(px, "big"),
        "parity bitrev bytes": int.from_bytes(rev8(px), "big"),
        "parity reversed": int.from_bytes(px[::-1], "big"),
        "parity rev+bitrev": int.from_bytes(rev8(px[::-1]), "big"),
    }
    datas = {"data msb": dx, "data bitrev": rev8(dx), "data reversed": dx[::-1],
             "data rev+bitrev": rev8(dx[::-1])}
    cands = [p for p in range(1 << M | 1, 1 << (M + 1), 2) if is_primitive(p)]
    print(len(cands), "primitive polynomials of degree 14", flush=True)
    for p in cands:
        g = generator(p)
        gd = g.bit_length() - 1
        if gd != PB:
            continue
        for dn, d in datas.items():
            r = rem(int.from_bytes(d, "big") << PB, g, gd)
            for tn, tv in targets.items():
                if r == tv:
                    print(f"MATCH: primitive poly {p:#x}, g degree {gd}, {dn}, {tn}")
                    return
    print("no match")


if __name__ == "__main__":
    main()
