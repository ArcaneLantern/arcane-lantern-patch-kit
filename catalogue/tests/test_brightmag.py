# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple

"""Unit tests for the brightmag recipe (standard library only, synthetic ELFs)."""

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CATALOGUE / "tools"))

import catalib  # noqa: E402


def _load_recipe():
    path = CATALOGUE / "features" / "brightmag" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_brightmag", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_elf(size=0x5000):
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    return buf


def _enc_bl(pc, target):
    return struct.pack("<I", 0x94000000 | (((target - pc) >> 2) & 0x3FFFFFF))


def _enc_adrp(rd, pc, page):
    imm = (page - (pc & ~0xFFF)) >> 12
    return struct.pack("<I", 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd)


def _enc_add_imm(rd, rn, imm12):
    return struct.pack("<I", 0x91000000 | ((imm12 & 0xFFF) << 10) | (rn << 5) | rd)


def _elf_reader(buf):
    elf = catalib.Elf(bytes(buf))
    return lambda name, va, n: elf.at(va, n)


def _recorded_reader(ops):
    known = {}
    for op in ops:
        addr = int(op["addr"], 16)
        raw = bytes.fromhex(op["bytes"] if op["op"] == "guard" else op["old"])
        known[(op["file"], addr, len(raw))] = raw
    return lambda name, va, n: known[(name, va, n)]


class TestBrightmagRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _build_fixture(self):
        buf = _make_elf(0x5000)
        getter, caller, table, feat_idx = 0x1000, 0x1200, 0x3120, 16
        site = table + feat_idx * 4
        buf[getter : getter + 4] = _enc_adrp(0, getter, 0x4000)
        struct.pack_into("<I", buf, getter + 4, 0xB9800001 | (4 << 10))
        buf[getter + 8 : getter + 12] = _enc_adrp(0, getter + 8, table & ~0xFFF)
        buf[getter + 12 : getter + 16] = _enc_add_imm(0, 0, table & 0xFFF)
        struct.pack_into("<II", buf, getter + 16, self.mod.GETTER_LDR, self.mod.ARM64_RET)
        buf[caller : caller + 4] = _enc_bl(caller, getter)
        struct.pack_into("<I", buf, caller + 4, self.mod.CALLER_CBNZ)
        struct.pack_into("<I", buf, site, 1)
        inp = {"design": "brightmag_test_v1", "feature_index": feat_idx, "getter": hex(getter),
               "caller": hex(caller), "table": hex(table), "site": hex(site)}
        return buf, inp

    def test_valid_verify_and_recorded_roundtrip(self):
        buf, inp = self._build_fixture()
        self.mod.verify(inp, {"appFw.so": bytes(buf)})
        mods = self.mod.modules(inp, _elf_reader(buf))
        self.assertEqual(mods[0]["kind"], "patchset")
        self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))

    def test_refuses_zero_stock_or_wrong_site(self):
        buf, inp = self._build_fixture()
        bad = bytearray(buf)
        struct.pack_into("<I", bad, int(inp["site"], 16), 0)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})
        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, site=hex(int(inp["site"], 16) + 4)), {"appFw.so": bytes(buf)})

    def _build_code_branch_fixture(self):
        buf = _make_elf(0x4000)
        helper, site = 0x1000, 0x1208
        buf[helper : helper + 16] = self.mod.CB_HELPER_PROLOGUE
        buf[site - 8 : site - 4] = _enc_bl(site - 8, helper)
        struct.pack_into("<I", buf, site - 4, self.mod.CB_TST_W0_FF)
        buf[site : site + 4] = self.mod.CB_BNE_PLUS18
        buf[site + 4 : site + 20] = self.mod.CB_POST16
        return buf, {"design": "brightmag_cb_test_v1", "mode": "code_branch", "helper": hex(helper), "site": hex(site)}

    def test_code_branch_verify_and_recorded_roundtrip(self):
        buf, inp = self._build_code_branch_fixture()
        self.mod.verify(inp, {"appFw.so": bytes(buf)})
        mods = self.mod.modules(inp, _elf_reader(buf))
        self.assertEqual(mods[0]["kind"], "app-code")
        self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))

    def test_code_branch_refuses_bad_helper_or_post_guard(self):
        buf, inp = self._build_code_branch_fixture()
        bad = bytearray(buf)
        bad[0x1000] ^= 0xFF
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})
        bad2 = bytearray(buf)
        bad2[0x120C] ^= 0xFF
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad2)})
        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, mode="bogus"), {"appFw.so": bytes(buf)})


if __name__ == "__main__":
    unittest.main()
