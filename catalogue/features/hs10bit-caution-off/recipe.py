# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Suppress the XAVC HS 4:2:2 10-bit playback environment caution popup."""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused

RECIPE = {
    "feature": "hs10bit-caution-off",
    "version": 1,
    "build": "9e42b701d83c485ba1f37709226b5c10",
}

FILES = ["appFw.so"]


def _sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def _hex_val(val, label):
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("%s must be a 0x... hex string" % label)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("%s is not valid hex: %s" % (label, e))


def _hex_list(i, key):
    items = i.get(key)
    if not isinstance(items, list) or not items:
        raise Refused("inputs.%s must be a non-empty list" % key)
    return [_hex_val(x, "%s[%d]" % (key, idx)) for idx, x in enumerate(items)]


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _branch_target(word, pc):
    if (word & 0xFF000000) == 0x37000000:  # tbnz
        return pc + (_sext((word >> 5) & 0x3FFF, 14) << 2)
    if (word & 0xFF00001F) == 0x54000001:  # b.ne
        return pc + (_sext((word >> 5) & 0x7FFFF, 19) << 2)
    return None


def _encode_b(pc, target):
    delta = (target - pc) >> 2
    if (target - pc) & 3 or not (-(1 << 25) <= delta < (1 << 25)):
        raise Refused("branch %#x -> %#x out of A64 B range" % (pc, target))
    return struct.pack("<I", 0x14000000 | (delta & 0x3FFFFFF))


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    hs_id = _hex_val(i.get("hs_id"), "inputs.hs_id")
    no_id = _hex_val(i.get("no_caution_id"), "inputs.no_caution_id")
    if not (0 < hs_id < 0x10000 and 0 < no_id < 0x10000 and hs_id != no_id):
        raise Refused("invalid hs_id / no_caution_id: %#x / %#x" % (hs_id, no_id))

    branches = i.get("branches")
    if not isinstance(branches, list) or not branches:
        raise Refused("inputs.branches must be a non-empty list")

    getters = _hex_list(i, "getters")
    option_rows = _hex_list(i, "option_rows")

    spans = [(0, 16, "elf_header")]
    mov_w0_hs = 0x52800000 | (hs_id << 5)

    for idx, br in enumerate(branches):
        if not isinstance(br, dict):
            raise Refused("branches[%d] must be a dict" % idx)
        at = _hex_val(br.get("at"), "branches[%d].at" % idx)
        target = _hex_val(br.get("target"), "branches[%d].target" % idx)
        if at + 8 > elf.seg0_end:
            raise Refused("branches[%d] (%#x) outside first load segment" % (idx, at))
        _encode_b(at, target)
        if _branch_target(elf.u32(at), at) != target:
            raise Refused("branches[%d] (%#x) is not tbnz/b.ne to %#x" % (idx, at, target))
        if elf.u32(at + 4) != mov_w0_hs:
            raise Refused("branches[%d] + 4 (%#x) is not mov w0, #%#x" % (idx, at + 4, hs_id))
        spans.append((at, 4, "branch_%d" % idx))
        spans.append((at + 4, 4, "branch_post_%d" % idx))

    for idx, va in enumerate(getters):
        if va + 4 > elf.seg0_end:
            raise Refused("getters[%d] (%#x) outside first load segment" % (idx, va))
        w = elf.u32(va)
        if (w & ~0x1F) != mov_w0_hs or (w & 0x1F) == 31:
            raise Refused("getters[%d] (%#x): expected mov wD, #%#x, got %#x" % (idx, va, hs_id, w))
        spans.append((va, 4, "getter_%d" % idx))

    for idx, va in enumerate(option_rows):
        if elf.u32(va) != hs_id:
            raise Refused("option_rows[%d] (%#x) != %#x" % (idx, va, hs_id))
        if elf.u32(va - 4) != 0xFFFFFFFF or elf.u32(va - 12) != 0xFFFFFFFF:
            raise Refused("option_rows[%d] (%#x) does not match menu option-row layout" % (idx, va))
        spans.append((va - 12, 12, "opt_guard_%d" % idx))
        spans.append((va, 4, "opt_%d" % idx))

    _non_overlapping(spans)


def _guard(read, va, n):
    return {
        "op": "guard",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "bytes": read("appFw.so", va, n).hex(),
    }


def _write(read, va, new_bytes):
    return {
        "op": "write",
        "space": "app",
        "file": "appFw.so",
        "addr": hex(va),
        "old": read("appFw.so", va, len(new_bytes)).hex(),
        "new": new_bytes.hex(),
    }


def modules(i, read):
    no_id = _hex_val(i.get("no_caution_id"), "inputs.no_caution_id")
    branches = i["branches"]
    getters = _hex_list(i, "getters")
    option_rows = _hex_list(i, "option_rows")

    ops = [_guard(read, 0, 16)]

    for idx, br in enumerate(branches):
        at = _hex_val(br["at"], "branches[%d].at" % idx)
        target = _hex_val(br["target"], "branches[%d].target" % idx)
        ops.append(_write(read, at, _encode_b(at, target)))
        ops.append(_guard(read, at + 4, 4))

    for va in getters:
        old = read("appFw.so", va, 4)
        w = struct.unpack_from("<I", old, 0)[0]
        new_w = struct.pack("<I", 0x52800000 | (no_id << 5) | (w & 0x1F))
        ops.append(
            {
                "op": "write",
                "space": "app",
                "file": "appFw.so",
                "addr": hex(va),
                "old": old.hex(),
                "new": new_w.hex(),
            }
        )

    no_u32 = struct.pack("<I", no_id)
    for va in option_rows:
        ops.append(_guard(read, va - 12, 12))
        ops.append(_write(read, va, no_u32))

    return [{"name": i["design"], "kind": "app-code", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
