# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Third-party battery percentage display and non-InfoLITHIUM caution suppression."""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused, a64_bl

RECIPE = {
    "feature": "third-party-battery",
    "version": 2,
    "build": "4b7c2e91f05a4d6398e1b7c2a4d60f35",
}

FILES = ["appFw.so"]

# Default variant ("fm_20"): 12 translator_battery_* sites + 8 auth_state==4 caution sites (ldrb -> mov #0)
EXPECTED_PCT_IMMS = [0x1A0, 0x48, 0x1A0, 0x48, 0x48, 0xB0, 0x48, 0xB0, 0x48, 0x48, 0x48, 0xB0]
EXPECTED_CTN_REGS = [0, 20, 20, 20, 20, 20, 20, 20]

# Strict layout profiles. Every profile pins exact LDRB immediates, register targets,
# replacement immediate (0 = clear NG flag, 1 = accepted caution), and context guard indices.
VARIANTS = {
    "fm_20": {
        "pct_imms": EXPECTED_PCT_IMMS,
        "pct_ctx_idxs": (0, 2, 4),
        "ctn_regs": EXPECTED_CTN_REGS,
        "ctn_mode": "cmp4_mov0",
    },
    "fm_20_48": {
        # ILCE-1 / ILCE-9M3: same 12+8 layout, using/sub read #0x48 instead of #0x1a0
        "pct_imms": [0x48, 0x48, 0x48, 0x48, 0x48, 0xB0, 0x48, 0xB0, 0x48, 0x48, 0x48, 0xB0],
        "pct_ctx_idxs": (0, 2, 4),
        "ctn_regs": [0, 20, 20, 20, 20, 20, 20, 20],
        "ctn_mode": "cmp4_mov0",
    },
    "a6700_14": {
        # ILCE-6700: 10 translator sites (#0x24 / #0x50) + 4 accepted-caution reads (-> mov #1)
        "pct_imms": [0x24, 0x24, 0x24, 0x24, 0x24, 0x50, 0x24, 0x50, 0x24, 0x24],
        "pct_ctx_idxs": (0, 2, 4),
        "ctn_regs": [0, 0, 22, 28],
        "ctn_mode": "accepted_mov1",
    },
    "fx3_6": {
        # ILME-FX3 / FX3A / FX30: 2 translator sites (#0x24) + 4 accepted-caution reads (-> mov #1)
        "pct_imms": [0x24, 0x24],
        "pct_ctx_idxs": (0, 1),
        "ctn_regs": [0, 0, 22, 26],
        "ctn_mode": "accepted_mov1",
    },
}


def _variant(i):
    name = i.get("variant", "fm_20")
    if name not in VARIANTS:
        raise Refused("unsupported inputs.variant: %r" % (name,))
    return name, VARIANTS[name]


def _hex_val(val, label):
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("%s must be a 0x... hex string" % label)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("%s is not valid hex: %s" % (label, e))


def _hex_list(i, key, expected_len):
    items = i.get(key)
    if not isinstance(items, list) or len(items) != expected_len:
        raise Refused("inputs.%s must be a list of %d hex strings" % (key, expected_len))
    return [_hex_val(x, "%s[%d]" % (key, idx)) for idx, x in enumerate(items)]


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _mov_w_imm(ldrb_bytes, imm):
    w = struct.unpack_from("<I", ldrb_bytes, 0)[0]
    if (w & 0xFFC00000) != 0x39400000 or (w & 0x1F) == 31:
        raise Refused("expected ldrb wD, [xN, #imm], got %#x" % w)
    return struct.pack("<I", 0x52800000 | ((imm & 0xFFFF) << 5) | (w & 0x1F))


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    _vname, v = _variant(i)
    check_flag = _hex_val(i.get("check_flag"), "inputs.check_flag")
    pct_sites = _hex_list(i, "pct_sites", len(v["pct_imms"]))
    ctn_sites = _hex_list(i, "ctn_sites", len(v["ctn_regs"]))

    if check_flag + 16 > elf.seg0_end:
        raise Refused("check_flag (%#x) is outside first load segment" % check_flag)

    spans = [(0, 16, "elf_header"), (check_flag, 16, "check_flag")]

    for idx, (va, exp_imm) in enumerate(zip(pct_sites, v["pct_imms"])):
        if va < 16 or va + 4 > elf.seg0_end:
            raise Refused("pct_sites[%d] (%#x) out of range" % (idx, va))
        w = elf.u32(va)
        imm = (w >> 10) & 0xFFF
        if (w & 0xFFC00000) != 0x39400000 or imm != exp_imm or (w & 0x1F) == 31:
            raise Refused("pct_sites[%d] (%#x): expected ldrb wD, [xN, #%#x], got %#x" % (idx, va, exp_imm, w))
        spans.append((va, 4, "pct_%d" % idx))

    for idx in v["pct_ctx_idxs"]:
        spans.append((pct_sites[idx] - 16, 16, "pct_ctx_%d" % idx))

    mode = v["ctn_mode"]
    for idx, (va, exp_reg) in enumerate(zip(ctn_sites, v["ctn_regs"])):
        if va < 40 or va + 8 > elf.seg0_end:
            raise Refused("ctn_sites[%d] (%#x) out of range" % (idx, va))
        if a64_bl(elf.u32(va - 4), va - 4) != check_flag:
            raise Refused("ctn_sites[%d] - 4 (%#x) does not BL to check_flag %#x" % (idx, va - 4, check_flag))
        w = elf.u32(va)
        if w != (0x39400000 | exp_reg):
            raise Refused("ctn_sites[%d] (%#x): expected ldrb w%d, [x0], got %#x" % (idx, va, exp_reg, w))
        if mode == "cmp4_mov0":
            has_cmp4 = any((elf.u32(va - k) & 0xFFFFFC1F) == 0x7100101F for k in range(8, 44, 4))
            if not has_cmp4:
                raise Refused("ctn_sites[%d] (%#x): no cmp wN, #4 guard within 40 bytes" % (idx, va))
            spans.append((va - 4, 4, "ctn_bl_%d" % idx))
            spans.append((va, 4, "ctn_%d" % idx))
        else:
            # accepted_mov1: ctn[0,1] branch on cbnz w0, +0x2c; ctn[2,3] follow an earlier ldrb wR, [x0]; cbz wR
            if idx < 2:
                if elf.u32(va + 4) != 0x35000160:
                    raise Refused("ctn_sites[%d] + 4 (%#x): expected cbnz w0, +0x2c, got %#x" % (idx, va + 4, elf.u32(va + 4)))
                spans.append((va - 4, 4, "ctn_bl_%d" % idx))
                spans.append((va, 4, "ctn_%d" % idx))
                spans.append((va + 4, 4, "ctn_post_%d" % idx))
            else:
                has_cbz = any(
                    elf.u32(va - k) == (0x39400000 | exp_reg)
                    and (elf.u32(va - k + 4) & 0xFF00001F) == (0x34000000 | exp_reg)
                    for k in range(12, 28, 4)
                )
                if not has_cbz:
                    raise Refused("ctn_sites[%d] (%#x): no prior ldrb w%d, [x0]; cbz w%d guard" % (idx, va, exp_reg, exp_reg))
                spans.append((va - 4, 4, "ctn_bl_%d" % idx))
                spans.append((va, 4, "ctn_%d" % idx))

    _non_overlapping(spans)


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write_mov(read, va, imm):
    old = read("appFw.so", va, 4)
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": old.hex(),
        "new": _mov_w_imm(old, imm).hex(),
    }


def modules(i, read):
    _vname, v = _variant(i)
    check_flag = _hex_val(i.get("check_flag"), "inputs.check_flag")
    pct_sites = _hex_list(i, "pct_sites", len(v["pct_imms"]))
    ctn_sites = _hex_list(i, "ctn_sites", len(v["ctn_regs"]))
    ctn_imm = 0 if v["ctn_mode"] == "cmp4_mov0" else 1

    ops = [
        _guard(read, 0, 16),
        _guard(read, check_flag, 16),
    ]
    for idx in v["pct_ctx_idxs"]:
        ops.append(_guard(read, pct_sites[idx] - 16, 16))
    for va in pct_sites:
        ops.append(_write_mov(read, va, 0))
    for idx, va in enumerate(ctn_sites):
        ops.append(_guard(read, va - 4, 4))
        ops.append(_write_mov(read, va, ctn_imm))
        if v["ctn_mode"] == "accepted_mov1" and idx < 2:
            ops.append(_guard(read, va + 4, 4))

    return [{"name": i["design"], "kind": "app-code", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
