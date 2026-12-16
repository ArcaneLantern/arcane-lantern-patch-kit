# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The words of the four rows, made from the body's own Sony tables (pp.py calls these; nothing here reads a file).

The curve rows replace the outputs of Sony's S-Log3 source table (number 31, variant 6: 129 outputs at the table's own breakpoints, then
twelve division codes, the flags word, the maximum and minimum output). 18% grey's place on the table's input scale is read back from
Sony's own S-Log3 outputs (S-Log3's published formula), so each curve keeps the camera's exposure: grey stays grey.
  Log R   RED's published Log3G10:   code = 1023 * 0.224282 * log10(155.975327 * (L + 0.01) + 1)
  Log A4  ARRI's published LogC4:    code = 1023 * ((log2(a L + 64) - 6) / 14 * b + c), a = (2^18 - 16) / 117.45, b = 928 / 1023, c = 95 / 1023
The colour rows replace the 13 rows (one per white-balance breakpoint) of Sony's S-Gamut3 table: each row is Sony's own matrix for that
breakpoint, followed by the published conversion from S-Gamut3 to the new primaries (both white points D65):
  Wide Gamut R    REDWideGamutRGB      Wide Gamut A4   ARRI Wide Gamut 4
A row is six Q10 numbers (the off-diagonals; each diagonal is 1 minus its row's two)."""

import math
import struct

import numpy as np

N_OUT, TABLE_BYTES, OFF_DIV, OFF_FLAGS, OFF_MAX = 129, 0x23C, 516, 536, 544
CURVE_BYTES = OFF_MAX + 8                          # the span the block switches: outputs .. minimum (552 bytes)
TOP = 112128                                       # the largest output a table holds: code 940 = 64 + 112128 / 128
FLAGS_SLOG3_V6 = bytes.fromhex("1000011f06000000")  # +536: the flags word (table number 31) and the variant 6
GAMUT_ROWS, GAMUT_BYTES = 13, 13 * 12


def breakpoints(div):
    """The 129 input breakpoints the firmware makes from 12 division codes: [0, 0x20) and then each octave up to 0x10000 is cut into
    2**code intervals, until 128 intervals are used; the last breakpoint is capped at 0xffff."""
    xs, lo, width = [0], 0, 0x20
    for code in div:
        n = 1 << code
        for k in range(1, n + 1):
            if len(xs) == N_OUT:
                break
            xs.append(min(lo + width * k // n, 0xFFFF))
        lo, width = lo + width, lo + width
        if len(xs) == N_OUT:
            break
    return xs


def fields(raw):
    return {"outputs": list(struct.unpack_from("<%dI" % N_OUT, raw, 0)), "div": list(raw[OFF_DIV:OFF_DIV + 12]),
            "number": raw[OFF_FLAGS + 3], "max": struct.unpack_from("<I", raw, OFF_MAX)[0], "min": struct.unpack_from("<I", raw, OFF_MAX + 4)[0]}


def x18(raw):
    """18% grey's input on the table's scale: S-Log3's published formula read backwards from Sony's own outputs 55..119."""
    t = fields(raw)
    xs, ys = breakpoints(t["div"]), t["outputs"]
    ratios = []
    for k in range(55, 120):
        code_s = 64.0 + ys[k] / 128.0
        lin = (10.0 ** ((code_s - 420.0) / 261.5)) * 0.19 - 0.01
        if lin > 0.02:
            ratios.append(xs[k] / (lin / 0.18))
    return float(np.median(ratios)), xs, t


def log3g10(L):
    a, b, c, g = 0.224282, 155.975327, 0.01, 15.1927
    if L < -c:
        return (L + c) * g
    return a * math.log10((L + c) * b + 1.0)


LC4_A = (2.0 ** 18 - 16.0) / 117.45
LC4_B = (1023.0 - 95.0) / 1023.0
LC4_C = 95.0 / 1023.0
LC4_S = (7.0 * math.log(2.0) * 2.0 ** (7.0 - 14.0 * LC4_C / LC4_B)) / (LC4_A * LC4_B)
LC4_T = (2.0 ** (14.0 * (-LC4_C / LC4_B) + 6.0) - 64.0) / LC4_A


def logc4(x):
    if x >= LC4_T:
        return (math.log2(LC4_A * x + 64.0) - 6.0) / 14.0 * LC4_B + LC4_C
    return (x - LC4_T) / LC4_S


def _curve(raw, outputs):
    assert len(raw) >= CURVE_BYTES and all(b >= a for a, b in zip(outputs, outputs[1:])), "a curve's outputs must rise"
    new = bytearray(raw[:CURVE_BYTES])
    struct.pack_into("<%dI" % N_OUT, new, 0, *outputs)
    struct.pack_into("<II", new, OFF_MAX, outputs[-1], outputs[0])
    return bytes(new)


def log_r(raw):
    """Sony's S-Log3 table (at least its first 552 bytes) with Log R's outputs, maximum and minimum."""
    g, xs, _t = x18(raw)
    out = []
    for x in xs:
        code = 1023.0 * log3g10(0.18 * (x / g))
        out.append(max(0, min(int(round((code - 64.0) * 128.0)), TOP)))
    return _curve(raw, out)


def log_a4(raw):
    g, xs, _t = x18(raw)
    out = []
    for x in xs:
        code = 1023.0 * logc4(0.18 * x / g)
        out.append(max(0, min(int(round((code - 64.0) * 128.0)), TOP)))
    assert 0 < out[0] and out[-1] < TOP, "no LogC4 output clipped by the table's range"
    return _curve(raw, out)


def _rgb_to_xyz(primaries, wp=(0.3127, 0.3290)):
    m = np.array([[x / y, 1.0, (1.0 - x - y) / y] for x, y in primaries], dtype=float).T
    w = np.array([wp[0] / wp[1], 1.0, (1.0 - wp[0] - wp[1]) / wp[1]], dtype=float)
    return m * np.linalg.solve(m, w)


XYZ_SG3 = _rgb_to_xyz([(0.730, 0.280), (0.140, 0.855), (0.100, -0.050)])
XYZ_SG3C = _rgb_to_xyz([(0.766, 0.275), (0.225, 0.800), (0.089, -0.087)])
XYZ_RWG = _rgb_to_xyz([(0.780308, 0.304253), (0.121595, 1.493994), (0.095612, -0.084589)])
XYZ_AWG4 = _rgb_to_xyz([(0.7347, 0.2653), (0.1424, 0.8576), (0.0991, -0.0308)])
M_SG3_TO_RWG = np.linalg.inv(XYZ_RWG) @ XYZ_SG3
M_SG3C_TO_RWG = np.linalg.inv(XYZ_RWG) @ XYZ_SG3C
M_SG3_TO_AWG4 = np.linalg.inv(XYZ_AWG4) @ XYZ_SG3


def raw6_to_mat(v):
    return np.array([
        [1024 + v[0] + v[1], -v[0], -v[1]],
        [-v[2], 1024 + v[2] + v[3], -v[3]],
        [-v[4], -v[5], 1024 + v[4] + v[5]],
    ], dtype=float) / 1024.0


def mat_to_raw6(m):
    return tuple(int(round(-m[r, c] * 1024.0)) for r, c in ((0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1)))


def best_raw6(m):
    """Per row, the floor / ceil choice of its two stored numbers that gives the smallest worst error over the row's three entries."""
    raw = []
    for r, (c1, c2) in ((0, (1, 2)), (1, (0, 2)), (2, (0, 1))):
        v1, v2 = -m[r, c1] * 1024.0, -m[r, c2] * 1024.0
        best = None
        for a in (math.floor(v1), math.ceil(v1)):
            for b in (math.floor(v2), math.ceil(v2)):
                e = max(abs(a - v1), abs(b - v2), abs((a + b) - (v1 + v2)))
                key = (round(e, 12), abs(a - v1) + abs(b - v2))
                if best is None or key < best[0]:
                    best = (key, int(a), int(b))
        raw += [best[1], best[2]]
    return tuple(raw)


def _rows(table):
    assert len(table) == GAMUT_BYTES
    return [struct.unpack_from("<6h", table, 12 * k) for k in range(GAMUT_ROWS)]


def wide_gamut_r(table, from_cine=False):
    """Sony's S-Gamut3 table (or S-Gamut3.Cine's, from_cine) followed by the conversion to REDWideGamutRGB, row by row."""
    conv = M_SG3C_TO_RWG if from_cine else M_SG3_TO_RWG
    out = b"".join(struct.pack("<6h", *mat_to_raw6(conv @ raw6_to_mat(v))) for v in _rows(table))
    assert all(-32768 <= v < 32768 for row in _rows(out) for v in row)
    return out


def wide_gamut_a4(table):
    out, worst = bytearray(), 0.0
    for v in _rows(table):
        want = M_SG3_TO_AWG4 @ raw6_to_mat(v)
        raw = best_raw6(want)
        assert all(-32768 <= x < 32768 for x in raw)
        worst = max(worst, float(np.abs(raw6_to_mat(raw) - want).max()))
        out += struct.pack("<6h", *raw)
    assert worst <= 1.0 / 1024, "Q10 rounding only"
    return bytes(out)


def slot_check(sg3c, sg3):
    """The two slots ARE S-Gamut3.Cine and S-Gamut3: each S-Gamut3 row equals the S-Gamut3.Cine row converted by the published primaries
    (the camera's own matrices for the same breakpoint); the worst entry difference."""
    conv = np.linalg.inv(XYZ_SG3) @ XYZ_SG3C
    return max(float(np.abs(conv @ raw6_to_mat(c) - raw6_to_mat(s)).max()) for c, s in zip(_rows(sg3c), _rows(sg3)))
