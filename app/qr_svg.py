#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Zero-dependency pure-Python ISO/IEC 18004 QR Code (Byte mode, ECC Level M, Versions 1..10)
to crisp SVG renderer. Guarantees instant offline QR generation on both Windows & Linux VPS
with zero reliance on third-party external QR image APIs.
"""
from __future__ import annotations

# Version capacities (Version 1..10, ECC Level M): (total_codewords, ec_per_block, group1_blocks, group1_data, group2_blocks, group2_data)
_VER_M = {
    1: (26, 10, 1, 16, 0, 0),
    2: (44, 16, 1, 28, 0, 0),
    3: (70, 26, 1, 44, 0, 0),
    4: (100, 18, 2, 32, 0, 0),
    5: (134, 24, 2, 43, 0, 0),
    6: (172, 16, 4, 27, 0, 0),
    7: (196, 18, 4, 31, 0, 0),
    8: (242, 22, 2, 38, 2, 39),
    9: (292, 22, 3, 36, 2, 37),
    10: (346, 26, 4, 43, 1, 44),
    11: (404, 30, 1, 50, 4, 51),
    12: (466, 22, 6, 36, 2, 37),
}

_ALIGN = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
    11: [6, 30, 54],
    12: [6, 32, 58],
}

# GF(256) tables (primitive poly 0x11D)
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_gen_poly(deg: int) -> list[int]:
    poly = [1]
    for i in range(deg):
        nxt = [0] * (len(poly) + 1)
        a = _EXP[i]
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, a)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_gen_poly(ec_len)
    rem = data + [0] * ec_len
    for i in range(len(data)):
        coef = rem[i]
        if coef != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], coef)
    return rem[len(data):]


def _pick_version(byte_len: int) -> int:
    for ver in range(1, 13):
        _, _, g1b, g1d, g2b, g2d = _VER_M[ver]
        cap_bytes = g1b * g1d + g2b * g2d
        count_bits = 8 if ver < 10 else 16
        # 4 mode bits + count_bits + data bits <= cap_bytes * 8
        if 4 + count_bits + byte_len * 8 <= cap_bytes * 8:
            return ver
    raise ValueError(f"QR payload too long ({byte_len} bytes, max supported ~287)")


def _encode_data_codewords(payload: bytes, ver: int) -> list[int]:
    _, _, g1b, g1d, g2b, g2d = _VER_M[ver]
    cap_bytes = g1b * g1d + g2b * g2d
    bits: list[int] = []

    def push(val: int, nbits: int) -> None:
        for i in range(nbits - 1, -1, -1):
            bits.append((val >> i) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload), 8 if ver < 10 else 16)
    for b in payload:
        push(b, 8)

    max_bits = cap_bytes * 8
    term = min(4, max_bits - len(bits))
    push(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)

    out = []
    for i in range(0, len(bits), 8):
        v = 0
        for j in range(8):
            v = (v << 1) | bits[i + j]
        out.append(v)

    pad_seq = (0xEC, 0x11)
    pi = 0
    while len(out) < cap_bytes:
        out.append(pad_seq[pi & 1])
        pi += 1
    return out


def _build_codewords(payload: bytes, ver: int) -> list[int]:
    _, ec_len, g1b, g1d, g2b, g2d = _VER_M[ver]
    raw = _encode_data_codewords(payload, ver)
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    idx = 0
    for _ in range(g1b):
        blk = raw[idx : idx + g1d]
        idx += g1d
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))
    for _ in range(g2b):
        blk = raw[idx : idx + g2d]
        idx += g2d
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))

    out: list[int] = []
    max_d = max(len(b) for b in data_blocks)
    for i in range(max_d):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for blk in ec_blocks:
            out.append(blk[i])
    return out


def _format_bits(ecc_bits: int, mask: int) -> int:
    data = (ecc_bits << 3) | mask
    rem = data << 10
    poly = 0x537
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= poly << (i - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(ver: int) -> int:
    rem = ver << 12
    poly = 0x1F25
    for i in range(17, 11, -1):
        if rem & (1 << i):
            rem ^= poly << (i - 12)
    return (ver << 12) | rem


def make_qr_matrix(text: str, force_mask: int | None = None) -> list[list[bool]]:
    payload = text.encode("utf-8")
    ver = _pick_version(len(payload))
    size = ver * 4 + 17
    mat: list[list[bool | None]] = [[None] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            is_func[r][c] = True

    # Finder patterns + separators
    for fr, fc in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, in_outer and (on_border or in_center))

    # Timing patterns
    for i in range(8, size - 8):
        set_func(6, i, i % 2 == 0)
        set_func(i, 6, i % 2 == 0)

    # Alignment patterns (skip only the 3 corners overlapping finder patterns)
    centers = _ALIGN[ver]
    for ar in centers:
        for ac in centers:
            if (ar == 6 and ac == 6) or (ar == 6 and ac == centers[-1]) or (ar == centers[-1] and ac == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = max(abs(dr), abs(dc)) != 1
                    set_func(ar + dr, ac + dc, val)

    # Dark module & reserve format info
    set_func(size - 8, 8, True)
    for i in range(9):
        if i != 6:
            is_func[8][i] = True
            is_func[i][8] = True
    for i in range(8):
        is_func[8][size - 1 - i] = True
        is_func[size - 1 - i][8] = True

    # Reserve & write version info for ver >= 7
    if ver >= 7:
        vbits = _version_bits(ver)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            a = size - 11 + (i % 3)
            b = i // 3
            set_func(a, b, bit)
            set_func(b, a, bit)

    # Place data bits in zigzag
    codewords = _build_codewords(payload, ver)
    bit_stream = []
    for cw in codewords:
        for i in range(7, -1, -1):
            bit_stream.append(bool((cw >> i) & 1))

    bi = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    mat[r][c] = bit_stream[bi] if bi < len(bit_stream) else False
                    bi += 1
        upward = not upward
        col -= 2

    # Choose best mask (0..7) using penalty score (simple run + 2x2 + balance)
    def apply_mask(mask: int) -> list[list[bool]]:
        out = [[bool(mat[r][c]) for c in range(size)] for r in range(size)]
        for r in range(size):
            for c in range(size):
                if is_func[r][c]:
                    continue
                inv = (
                    (r + c) % 2 == 0 if mask == 0 else
                    r % 2 == 0 if mask == 1 else
                    c % 3 == 0 if mask == 2 else
                    (r + c) % 3 == 0 if mask == 3 else
                    ((r // 2) + (c // 3)) % 2 == 0 if mask == 4 else
                    ((r * c) % 2 + (r * c) % 3) == 0 if mask == 5 else
                    (((r * c) % 2 + (r * c) % 3) % 2) == 0 if mask == 6 else
                    (((r + c) % 2 + (r * c) % 3) % 2) == 0
                )
                if inv:
                    out[r][c] = not out[r][c]
        # Write format bits (ECC M = 0b00)
        fb = _format_bits(0b00, mask)
        for i in range(6):
            out[8][i] = bool((fb >> (14 - i)) & 1)
        out[8][7] = bool((fb >> 8) & 1)
        out[8][8] = bool((fb >> 7) & 1)
        out[7][8] = bool((fb >> 6) & 1)
        for i in range(6):
            out[5 - i][8] = bool((fb >> (5 - i)) & 1)
        for i in range(8):
            out[8][size - 1 - i] = bool((fb >> i) & 1)
        for i in range(7):
            out[size - 1 - i][8] = bool((fb >> (14 - i)) & 1)
        return out

    def penalty(grid: list[list[bool]]) -> int:
        p = 0
        # 2x2 blocks
        for r in range(size - 1):
            for c in range(size - 1):
                v = grid[r][c]
                if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                    p += 3
        # Horizontal & vertical runs
        for r in range(size):
            run = 1
            for c in range(1, size):
                if grid[r][c] == grid[r][c - 1]:
                    run += 1
                    if run == 5:
                        p += 3
                    elif run > 5:
                        p += 1
                else:
                    run = 1
        for c in range(size):
            run = 1
            for r in range(1, size):
                if grid[r][c] == grid[r - 1][c]:
                    run += 1
                    if run == 5:
                        p += 3
                    elif run > 5:
                        p += 1
                else:
                    run = 1
        dark = sum(1 for row in grid for x in row if x)
        ratio = abs((dark * 100 // (size * size)) - 50) // 5
        return p + ratio * 10

    if force_mask is not None:
        return apply_mask(force_mask)
    best_grid = None
    best_pen = 10**9
    for m in range(8):
        g = apply_mask(m)
        pen = penalty(g)
        if pen < best_pen:
            best_pen = pen
            best_grid = g
    return best_grid  # type: ignore[return-value]


def render_qr_svg(text: str, border: int = 3, fg: str = "#12161c", bg: str = "#ffffff") -> str:
    grid = make_qr_matrix(text)
    n = len(grid)
    dim = n + border * 2
    rects = []
    for r in range(n):
        c = 0
        while c < n:
            if grid[r][c]:
                start = c
                while c < n and grid[r][c]:
                    c += 1
                rects.append(f'<rect x="{start + border}" y="{r + border}" width="{c - start}" height="1"/>')
            else:
                c += 1
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim}" fill="{bg}"/>'
        f'<g fill="{fg}">{"".join(rects)}</g></svg>'
    )
