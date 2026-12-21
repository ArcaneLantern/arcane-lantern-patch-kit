# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple

"""Unit tests for the third-party-battery-pct recipe (standard library only, synthetic ELFs)."""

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
    path = CATALOGUE / "features" / "third-party-battery-pct" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_third_party_battery_pct", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_elf(size=0x4000):
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    return buf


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


class TestThirdPartyBatteryPctRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _build_fixture(self, variant="pct_12"):
        v = self.mod.VARIANTS[variant]
        buf = _make_elf(0x4000)
        addrs = [0x1100 + 0x20 * k for k in range(len(v["pct_imms"]))]
        for k, (va, imm) in enumerate(zip(addrs, v["pct_imms"])):
            reg = 21 if k % 2 == 0 else 0
            struct.pack_into("<I", buf, va, 0x39400000 | (imm << 10) | (3 << 5) | reg)
        inp = {"design": "battpct_only_%s_t" % variant, "variant": variant, "pct_sites": [hex(x) for x in addrs]}
        return buf, inp

    def test_all_variants_roundtrip_and_encode_mov_zero(self):
        for variant in ("pct_12", "pct_12_48", "pct_10", "pct_2"):
            buf, inp = self._build_fixture(variant)
            self.mod.verify(inp, {"appFw.so": bytes(buf)})
            mods = self.mod.modules(inp, _elf_reader(buf))
            self.assertEqual(mods[0]["kind"], "app-code")
            self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))
            writes = [op for op in mods[0]["ops"] if op["op"] == "write"]
            self.assertEqual(len(writes), len(self.mod.VARIANTS[variant]["pct_imms"]))
            for k, w in enumerate(writes):
                exp_reg = 21 if k % 2 == 0 else 0
                self.assertEqual(w["new"], struct.pack("<I", 0x52800000 | exp_reg).hex())

    def test_refuses_bad_imm_overlap_and_unknown_variant(self):
        buf, inp = self._build_fixture("pct_12")
        bad = bytearray(buf)
        struct.pack_into("<I", bad, 0x1100, 0x39400000 | (0x48 << 10) | 21)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        overlap = dict(inp, pct_sites=["0x1100", "0x1102"] + inp["pct_sites"][2:])
        struct.pack_into("<I", buf, 0x1102, 0x39400000 | (0x48 << 10) | 0)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(overlap, {"appFw.so": bytes(buf)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, variant="unknown"), {"appFw.so": bytes(buf)})


if __name__ == "__main__":
    unittest.main()
