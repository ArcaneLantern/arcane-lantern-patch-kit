# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
"""Allow Focus Magnifier during Bright Monitoring via feature_manager or handler branch."""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import catalib
from catalib import Elf, Refused, a64_add_imm, a64_adrp, a64_bl

RECIPE = {
    "feature": "brightmag",
    "version": 2,
    "build": "8a3d5f1c7b924e08a6c4d1e9f0b23874",  # placeholder; maintainers assign at merge
}

FILES = ["appFw.so"]

ONE_U32 = struct.pack("<I", 1)
ZERO_U32 = struct.pack("<I", 0)
CALLER_CBNZ = 0x35000080  # cbnz w0, +0x10
GETTER_LDR  = 0xB8617800  # ldr w0, [x0, x1, lsl #2]
ARM64_RET   = 0xD65F03C0  # ret

# code_branch variant (FX3/FX3A/FX30):
#   site - 8: bl is_focus_magnification_active
#   site - 4: tst w0, #0xff
#   site:     b.ne +0x18  -> nop
#   site + 4: ldr x0, [x20]; ldr x1, [x0, #0x10]; mov x0, x20; blr x1
CB_TST_W0_FF  = 0x72001C1F
CB_BNE_PLUS18 = struct.pack("<I", 0x540000C1)
CB_NOP        = struct.pack("<I", 0xD503201F)
CB_POST16     = bytes.fromhex("800240f9010840f9e00314aa20003fd6")
CB_HELPER_PROLOGUE = bytes.fromhex("fd7bbca9fd030091010040b9f35301a9")


def _hex(i, key):
    val = i.get(key)
    if not isinstance(val, str) or not val.startswith("0x"):
        raise Refused("inputs.%s must be a 0x... hex string" % key)
    try:
        return int(val, 16)
    except ValueError as e:
        raise Refused("inputs.%s is not valid hex: %s" % (key, e))


def _non_overlapping(spans):
    ordered = sorted(spans, key=lambda s: s[0])
    for (s0, n0, k0), (s1, n1, k1) in zip(ordered, ordered[1:]):
        if s0 + n0 > s1:
            raise Refused("%s (%#x+%d) overlaps %s (%#x)" % (k0, s0, n0, k1, s1))


def _verify_code_branch(i, elf):
    helper = _hex(i, "helper")
    site = _hex(i, "site")

    if helper < 16 or helper + 16 > elf.seg0_end:
        raise Refused("helper (%#x) is outside the first load segment" % helper)
    if site < 24 or site + 20 > elf.seg0_end:
        raise Refused("site (%#x) is outside the first load segment" % site)

    if elf.at(helper, 16) != CB_HELPER_PROLOGUE:
        raise Refused("helper (%#x) prologue does not match is_focus_magnification_active" % helper)
    if a64_bl(elf.u32(site - 8), site - 8) != helper:
        raise Refused("site - 8 (%#x) does not BL to helper (%#x)" % (site - 8, helper))
    if elf.u32(site - 4) != CB_TST_W0_FF:
        raise Refused("site - 4 (%#x) is not tst w0, #0xff: %#x" % (site - 4, elf.u32(site - 4)))
    if elf.at(site, 4) != CB_BNE_PLUS18:
        raise Refused("site (%#x) is not b.ne +0x18: %s" % (site, elf.at(site, 4).hex()))
    if elf.at(site + 4, 16) != CB_POST16:
        raise Refused("site + 4 (%#x) post-guard mismatch" % (site + 4))

    _non_overlapping(
        [
            (0, 16, "elf_header"),
            (helper, 16, "helper"),
            (site - 8, 8, "pre_site"),
            (site, 4, "site"),
            (site + 4, 16, "post_site"),
        ]
    )


def _verify_fm_rodata(i, elf):
    feat_idx = i.get("feature_index")
    if not isinstance(feat_idx, int) or feat_idx < 0:
        raise Refused("inputs.feature_index must be a non-negative integer")

    getter = _hex(i, "getter")
    caller = _hex(i, "caller")
    table = _hex(i, "table")
    site = _hex(i, "site")

    for va, size, name in [
        (getter, 24, "getter"),
        (caller, 8, "caller"),
        (table, (feat_idx + 2) * 4, "table"),
        (site, 4, "site"),
    ]:
        if va + size > elf.seg0_end:
            raise Refused("%s (%#x) is outside the first load segment" % (name, va))

    if site != table + feat_idx * 4:
        raise Refused("site %#x != table %#x + 4 * feature_index (%d)" % (site, table, feat_idx))

    # Verify getter: adrp x0; ldrsw x1, [x0, #imm]; adrp x0, page; add x0, x0, off; ldr w0, [x0, x1, lsl #2]; ret
    a0 = a64_adrp(elf.u32(getter), getter)
    if a0 is None or a0[0] != 0:
        raise Refused("getter + 0x00 (%#x) is not adrp x0" % getter)
    ldrsw = elf.u32(getter + 4)
    if (ldrsw & 0xFFC003FF) != 0xB9800001:
        raise Refused("getter + 0x04 (%#x) is not ldrsw x1, [x0, #imm]: %#x" % (getter + 4, ldrsw))
    a1 = a64_adrp(elf.u32(getter + 8), getter + 8)
    add = a64_add_imm(elf.u32(getter + 12))
    if a1 is None or a1[0] != 0 or add is None or add[:2] != (0, 0) or a1[1] + add[2] != table:
        raise Refused("getter + 0x08..0x10 does not resolve to table %#x" % table)
    if elf.u32(getter + 16) != GETTER_LDR or elf.u32(getter + 20) != ARM64_RET:
        raise Refused("getter + 0x10..0x18 does not match ldr/ret")

    # Verify caller: bl getter; cbnz w0, +0x10
    if a64_bl(elf.u32(caller), caller) != getter:
        raise Refused("caller (%#x) does not BL to getter (%#x)" % (caller, getter))
    if elf.u32(caller + 4) != CALLER_CBNZ:
        raise Refused("caller + 4 (%#x) is not cbnz w0, +0x10: %#x" % (caller + 4, elf.u32(caller + 4)))

    if elf.at(site, 4) != ONE_U32:
        raise Refused("stock value at %#x is %r, expected 1" % (site, elf.u32(site)))

    _non_overlapping(
        [
            (0, 16, "elf_header"),
            (getter, 24, "getter"),
            (caller, 8, "caller"),
            (table, feat_idx * 4, "table_prefix"),
            (site, 4, "site"),
            (site + 4, 4, "table_next"),
        ]
    )


def verify(i, data):
    elf = Elf(data["appFw.so"])
    if not elf.first_is_flat:
        raise Refused("first PT_LOAD does not map the file header at 0")

    mode = i.get("mode", "fm_rodata")
    if mode == "code_branch":
        _verify_code_branch(i, elf)
    elif mode == "fm_rodata":
        _verify_fm_rodata(i, elf)
    else:
        raise Refused("unsupported inputs.mode: %r" % (mode,))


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
    mode = i.get("mode", "fm_rodata")
    if mode == "code_branch":
        helper = _hex(i, "helper")
        site = _hex(i, "site")
        ops = [
            _guard(read, 0, 16),
            _guard(read, helper, 16),
            _guard(read, site - 8, 8),
            _write(read, site, CB_NOP),
            _guard(read, site + 4, 16),
        ]
        return [{"name": i["design"], "kind": "app-code", "ops": ops}]

    feat_idx = i["feature_index"]
    getter = _hex(i, "getter")
    caller = _hex(i, "caller")
    table = _hex(i, "table")
    site = _hex(i, "site")

    ops = [
        _guard(read, 0, 16),
        _guard(read, getter, 24),
        _guard(read, caller, 8),
    ]
    if feat_idx > 0:
        ops.append(_guard(read, table, feat_idx * 4))
    ops.extend(
        [
            _write(read, site, ZERO_U32),
            _guard(read, site + 4, 4),
        ]
    )
    return [{"name": i["design"], "kind": "patchset", "ops": ops}]


if __name__ == "__main__":
    raise SystemExit(catalib.recipe_main(sys.modules[__name__]))
