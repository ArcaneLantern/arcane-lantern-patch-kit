# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the community appFw.so recipes (synthetic ELFs only, no firmware files needed)."""

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

TESTS_DIR = Path(__file__).resolve().parent
CATALOGUE = TESTS_DIR.parent
sys.path.insert(0, str(CATALOGUE / "tools"))

import catalib  # noqa: E402


def _load_recipe(feature_id):
    path = CATALOGUE / "features" / feature_id / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_" + feature_id.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_elf(size=0x4000):
    """Minimal flat 64-bit little-endian AArch64 ELF with one PT_LOAD at file offset 0 / vaddr 0."""
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    return buf


def _enc_bl(pc, target):
    delta = (target - pc) >> 2
    return struct.pack("<I", 0x94000000 | (delta & 0x3FFFFFF))


def _enc_adrp(rd, pc, page):
    imm = (page - (pc & ~0xFFF)) >> 12
    immlo = imm & 3
    immhi = (imm >> 2) & 0x7FFFF
    return struct.pack("<I", 0x90000000 | (immlo << 29) | (immhi << 5) | rd)


def _enc_add_imm(rd, rn, imm12):
    return struct.pack("<I", 0x91000000 | ((imm12 & 0xFFF) << 10) | (rn << 5) | rd)


def _enc_tbnz(rt, bit, pc, target):
    delta = (target - pc) >> 2
    b5 = (bit >> 5) & 1
    b40 = bit & 0x1F
    return struct.pack("<I", 0x37000000 | (b5 << 31) | (b40 << 19) | ((delta & 0x3FFF) << 5) | rt)


def _enc_bne(pc, target):
    delta = (target - pc) >> 2
    return struct.pack("<I", 0x54000001 | ((delta & 0x7FFFF) << 5))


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


class TestCardspeedOffRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe("cardspeed-off")

    def _build_fixture(self):
        buf = _make_elf(0x4000)
        imap = 0x1000
        s1, s2 = 0x1200, 0x1230
        buf[imap : imap + 56] = self.mod.INHIBIT_MAP_HEAD + self.mod.INHIBIT_MAP_OLD + self.mod.INHIBIT_MAP_TAIL
        for bl, st_off in [(s1, 0x38), (s2, 0x3C)]:
            buf[bl : bl + 4] = _enc_bl(bl, imap)
            struct.pack_into("<I", buf, bl + 4, 0xB9000280 | ((st_off // 4) << 10))
            buf[bl + 8 : bl + 20] = self.mod.SLOT_OLD
        inp = {"design": "cardspeed_test_v1", "inhibit_map": hex(imap), "slot1_bl": hex(s1), "slot2_bl": hex(s2)}
        return buf, inp

    def test_valid_verify_and_recorded_roundtrip(self):
        buf, inp = self._build_fixture()
        self.mod.verify(inp, {"appFw.so": bytes(buf)})
        mods = self.mod.modules(inp, _elf_reader(buf))
        self.assertEqual(mods[0]["kind"], "app-code")
        mods_rec = self.mod.modules(inp, _recorded_reader(mods[0]["ops"]))
        self.assertEqual(mods, mods_rec)

    def test_refuses_corrupt_inhibit_map_and_bad_bl(self):
        buf, inp = self._build_fixture()
        bad = bytearray(buf)
        bad[0x1000] ^= 0xFF
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        bad2 = bytearray(buf)
        bad2[0x1200 : 0x1204] = _enc_bl(0x1200, 0x1100)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad2)})

        bad_inp = dict(inp, slot2_bl=hex(0x1204))
        with self.assertRaises(catalib.Refused):
            self.mod.verify(bad_inp, {"appFw.so": bytes(buf)})


class TestBrightmagRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe("brightmag")

    def _build_fixture(self):
        buf = _make_elf(0x5000)
        getter = 0x1000
        caller = 0x1200
        table = 0x3120
        feat_idx = 16
        site = table + feat_idx * 4

        buf[getter : getter + 4] = _enc_adrp(0, getter, 0x4000)
        struct.pack_into("<I", buf, getter + 4, 0xB9800001 | (4 << 10))
        buf[getter + 8 : getter + 12] = _enc_adrp(0, getter + 8, table & ~0xFFF)
        buf[getter + 12 : getter + 16] = _enc_add_imm(0, 0, table & 0xFFF)
        struct.pack_into("<II", buf, getter + 16, self.mod.GETTER_LDR, self.mod.ARM64_RET)

        buf[caller : caller + 4] = _enc_bl(caller, getter)
        struct.pack_into("<I", buf, caller + 4, self.mod.CALLER_CBNZ)
        struct.pack_into("<I", buf, site, 1)

        inp = {
            "design": "brightmag_test_v1",
            "feature_index": feat_idx,
            "getter": hex(getter),
            "caller": hex(caller),
            "table": hex(table),
            "site": hex(site),
        }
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

        bad_inp = dict(inp, site=hex(int(inp["site"], 16) + 4))
        with self.assertRaises(catalib.Refused):
            self.mod.verify(bad_inp, {"appFw.so": bytes(buf)})

    def _build_code_branch_fixture(self):
        buf = _make_elf(0x4000)
        helper = 0x1000
        site = 0x1208
        buf[helper : helper + 16] = self.mod.CB_HELPER_PROLOGUE
        buf[site - 8 : site - 4] = _enc_bl(site - 8, helper)
        struct.pack_into("<I", buf, site - 4, self.mod.CB_TST_W0_FF)
        buf[site : site + 4] = self.mod.CB_BNE_PLUS18
        buf[site + 4 : site + 20] = self.mod.CB_POST16
        inp = {
            "design": "brightmag_cb_test_v1",
            "mode": "code_branch",
            "helper": hex(helper),
            "site": hex(site),
        }
        return buf, inp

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

        bad_inp = dict(inp, mode="bogus")
        with self.assertRaises(catalib.Refused):
            self.mod.verify(bad_inp, {"appFw.so": bytes(buf)})


class TestThirdPartyBatteryRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe("third-party-battery")

    def _build_fixture(self):
        buf = _make_elf(0x4000)
        check_flag = 0x1000
        pct_addrs = [0x1100 + 0x20 * k for k in range(12)]
        for va, imm in zip(pct_addrs, self.mod.EXPECTED_PCT_IMMS):
            struct.pack_into("<I", buf, va, 0x39400000 | (imm << 10) | (3 << 5) | 21)

        ctn_addrs = [0x2000 + 0x40 * k for k in range(8)]
        for va, reg in zip(ctn_addrs, self.mod.EXPECTED_CTN_REGS):
            struct.pack_into("<I", buf, va - 16, 0x7100101F)  # cmp w0, #4
            buf[va - 4 : va] = _enc_bl(va - 4, check_flag)
            struct.pack_into("<I", buf, va, 0x39400000 | reg)

        inp = {
            "design": "battpct_test_v1",
            "check_flag": hex(check_flag),
            "pct_sites": [hex(x) for x in pct_addrs],
            "ctn_sites": [hex(x) for x in ctn_addrs],
        }
        return buf, inp

    def test_valid_verify_and_recorded_roundtrip(self):
        buf, inp = self._build_fixture()
        self.mod.verify(inp, {"appFw.so": bytes(buf)})
        mods = self.mod.modules(inp, _elf_reader(buf))
        self.assertEqual(mods[0]["kind"], "app-code")
        self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))

    def test_refuses_missing_cmp4_or_wrong_pct_imm(self):
        buf, inp = self._build_fixture()
        bad = bytearray(buf)
        struct.pack_into("<I", bad, 0x2000 - 16, 0xD503201F)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        bad2 = bytearray(buf)
        struct.pack_into("<I", bad2, 0x1100, 0x39400000 | (0x48 << 10) | 21)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad2)})

    def _build_variant_fixture(self, variant):
        v = self.mod.VARIANTS[variant]
        buf = _make_elf(0x4000)
        check_flag = 0x1000
        pct_addrs = [0x1100 + 0x20 * k for k in range(len(v["pct_imms"]))]
        for va, imm in zip(pct_addrs, v["pct_imms"]):
            struct.pack_into("<I", buf, va, 0x39400000 | (imm << 10) | (20 << 5) | 0)

        ctn_addrs = [0x2000 + 0x40 * k for k in range(len(v["ctn_regs"]))]
        for idx, (va, reg) in enumerate(zip(ctn_addrs, v["ctn_regs"])):
            if v["ctn_mode"] == "cmp4_mov0":
                struct.pack_into("<I", buf, va - 16, 0x7100101F)
            else:
                if idx < 2:
                    struct.pack_into("<I", buf, va + 4, 0x35000160)
                else:
                    struct.pack_into("<I", buf, va - 16, 0x39400000 | reg)
                    struct.pack_into("<I", buf, va - 12, 0x340000A0 | reg)
            buf[va - 4 : va] = _enc_bl(va - 4, check_flag)
            struct.pack_into("<I", buf, va, 0x39400000 | reg)

        inp = {
            "design": "battpct_%s_t" % variant,
            "variant": variant,
            "check_flag": hex(check_flag),
            "pct_sites": [hex(x) for x in pct_addrs],
            "ctn_sites": [hex(x) for x in ctn_addrs],
        }
        return buf, inp

    def test_variants_roundtrip_and_refuse_bad_guards(self):
        for variant in ("fm_20_48", "a6700_14", "fx3_6"):
            buf, inp = self._build_variant_fixture(variant)
            self.mod.verify(inp, {"appFw.so": bytes(buf)})
            mods = self.mod.modules(inp, _elf_reader(buf))
            self.assertEqual(mods[0]["kind"], "app-code")
            self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))

        buf, inp = self._build_variant_fixture("fx3_6")
        bad = bytearray(buf)
        struct.pack_into("<I", bad, 0x2004, 0xD503201F)  # missing cbnz w0, +0x2c
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        bad2 = bytearray(buf)
        struct.pack_into("<I", bad2, 0x2080 - 12, 0xD503201F)  # missing cbz w22
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad2)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, variant="unknown"), {"appFw.so": bytes(buf)})


class TestHs10bitCautionOffRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe("hs10bit-caution-off")

    def _build_fixture(self):
        buf = _make_elf(0x4000)
        hs_id, no_id = 0x44A, 0x4B7
        mov_w0_hs = 0x52800000 | (hs_id << 5)

        b1, t1 = 0x1000, 0x1050
        b2, t2 = 0x1100, 0x1160
        buf[b1 : b1 + 4] = _enc_tbnz(1, 0, b1, t1)
        struct.pack_into("<I", buf, b1 + 4, mov_w0_hs)
        buf[b2 : b2 + 4] = _enc_bne(b2, t2)
        struct.pack_into("<I", buf, b2 + 4, mov_w0_hs)

        g1 = 0x1200
        struct.pack_into("<I", buf, g1, mov_w0_hs | 20)

        opt = 0x2040
        struct.pack_into("<4I", buf, opt - 12, 0xFFFFFFFF, 0x1234, 0xFFFFFFFF, hs_id)

        inp = {
            "design": "hs10bit_test_v1",
            "hs_id": hex(hs_id),
            "no_caution_id": hex(no_id),
            "branches": [{"at": hex(b1), "target": hex(t1)}, {"at": hex(b2), "target": hex(t2)}],
            "getters": [hex(g1)],
            "option_rows": [hex(opt)],
        }
        return buf, inp

    def test_valid_verify_and_recorded_roundtrip(self):
        buf, inp = self._build_fixture()
        self.mod.verify(inp, {"appFw.so": bytes(buf)})
        mods = self.mod.modules(inp, _elf_reader(buf))
        self.assertEqual(mods[0]["kind"], "app-code")
        self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))

    def test_refuses_bad_option_row_or_branch_target(self):
        buf, inp = self._build_fixture()
        bad = bytearray(buf)
        struct.pack_into("<I", bad, 0x2040 - 4, 0)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        bad_inp = dict(inp, branches=[{"at": "0x1000", "target": "0x1060"}, inp["branches"][1]])
        with self.assertRaises(catalib.Refused):
            self.mod.verify(bad_inp, {"appFw.so": bytes(buf)})


if __name__ == "__main__":
    unittest.main()
