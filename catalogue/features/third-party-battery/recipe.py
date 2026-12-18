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
    "version": 1,
    "build": "f3a81e4290c54d7ba619e8f02d34c567",
}

FILES = ["appFw.so"]

# Expected LDRB unsigned-offset immediates for the 12 translator_battery_* sites:
#   using (0x1a0, 0x48), sub (0x1a0, 0x48), total_amount (0x48, 0xb0, 0x48, 0xb0, 0x48, 0x48, 0x48, 0xb0)
EXPECTED_PCT_IMMS = [0x1A0, 0x48, 0x1A0, 0x48, 0x48, 0xB0, 0x48, 0xB0, 0x48, 0x48, 0x48, 0xB0]
EXPECTED_CTN_REGS = [0, 20, 20, 20, 20, 20, 20, 20]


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


def _mov_w_zero(ldrb_bytes):
    w = struct.unpack_from("<I", ldrb_bytes, 0)[0]
    if (w & 0xFFC00000) != 0x39400000 or (w & 0x1F) == 31:
        raise Refused("expected ldrb wD, [xN, #imm], got %#x" % w)
    return struct.pack("<I", 0x52800000 | (w & 0x1F))


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    check_flag = _hex_val(i.get("check_flag"), "inputs.check_flag")
    pct_sites = _hex_list(i, "pct_sites", len(EXPECTED_PCT_IMMS))
    ctn_sites = _hex_list(i, "ctn_sites", len(EXPECTED_CTN_REGS))

    if check_flag + 16 > elf.seg0_end:
        raise Refused("check_flag (%#x) is outside first load segment" % check_flag)

    spans = [(0, 16, "elf_header"), (check_flag, 16, "check_flag")]

    for idx, (va, exp_imm) in enumerate(zip(pct_sites, EXPECTED_PCT_IMMS)):
        if va < 16 or va + 4 > elf.seg0_end:
            raise Refused("pct_sites[%d] (%#x) out of range" % (idx, va))
        w = elf.u32(va)
        imm = (w >> 10) & 0xFFF
        if (w & 0xFFC00000) != 0x39400000 or imm != exp_imm or (w & 0x1F) == 31:
            raise Refused("pct_sites[%d] (%#x): expected ldrb wD, [xN, #%#x], got %#x" % (idx, va, exp_imm, w))
        spans.append((va, 4, "pct_%d" % idx))

    for idx in (0, 2, 4):
        spans.append((pct_sites[idx] - 16, 16, "pct_ctx_%d" % idx))

    for idx, (va, exp_reg) in enumerate(zip(ctn_sites, EXPECTED_CTN_REGS)):
        if va < 40 or va + 4 > elf.seg0_end:
            raise Refused("ctn_sites[%d] (%#x) out of range" % (idx, va))
        if a64_bl(elf.u32(va - 4), va - 4) != check_flag:
            raise Refused("ctn_sites[%d] - 4 (%#x) does not BL to check_flag %#x" % (idx, va - 4, check_flag))
        w = elf.u32(va)
        if w != (0x39400000 | exp_reg):
            raise Refused("ctn_sites[%d] (%#x): expected ldrb w%d, [x0], got %#x" % (idx, va, exp_reg, w))
        has_cmp4 = any((elf.u32(va - k) & 0xFFFFFC1F) == 0x7100101F for k in range(8, 44, 4))
        if not has_cmp4:
            raise Refused("ctn_sites[%d] (%#x): no cmp wN, #4 guard within 40 bytes" % (idx, va))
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


def _write_mov0(read, va):
    old = read("appFw.so", va, 4)
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": old.hex(),
        "new": _mov_w_zero(old).hex(),
    }


def modules(i, read):
    check_flag = _hex_val(i.get("check_flag"), "inputs.check_flag")
    pct_sites = _hex_list(i, "pct_sites", len(EXPECTED_PCT_IMMS))
    ctn_sites = _hex_list(i, "ctn_sites", len(EXPECTED_CTN_REGS))

    ops = [
        _guard(read, 0, 16),
        _guard(read, check_flag, 16),
        _guard(read, pct_sites[0] - 16, 16),
        _guard(read, pct_sites[2] - 16, 16),
        _guard(read, pct_sites[4] - 16, 16),
    ]
    for va in pct_sites:
        ops.append(_write_mov0(read, va))
    for va in ctn_sites:
        ops.append(_guard(read, va - 4, 4))
        ops.append(_write_mov0(read, va))

    return [{"name": i["design"], "kind": "app-code", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
